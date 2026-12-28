import base64
from datetime import datetime, timedelta
from io import BytesIO
import json
import math
import os
import tempfile
import xml.etree.ElementTree as ET
import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from PIL import Image
import planetary_computer
import pystac_client
import rasterio
from rasterio.mask import mask
import requests
from scipy.spatial import Delaunay
from shapely.geometry import Point, Polygon
from skimage.feature import peak_local_max
from skimage.filters import gaussian
import streamlit as st
import streamlit.components.v1 as components

# ==============================================================================
# SINCRONIZACIÓN CON NUBE GITHUB
# ==============================================================================
def _url_nube(repo, archivo="base_datos_pruebas_agropalma.json"):
    return "https://api." + "github.com" + "/repos/" + f"{repo}/contents/{archivo}"

def cargar_desde_nube(token, repo):
    if not token:
        return None
    headers = {"Authorization": f"token {token}", "Accept": "application/vnd.github.v3+json"}
    try:
        r = requests.get(_url_nube(repo), headers=headers, timeout=12)
        if r.status_code == 200:
            data = r.json()
            raw = (
                base64.b64decode(data["content"]).decode("utf-8")
                if data.get("content")
                else requests.get(data["download_url"], headers=headers, timeout=12).text
            )
            return json.loads(raw)
    except Exception:
        pass
    return None

def guardar_en_nube(token, repo, payload_dict):
    if not token:
        return False, "Falta GITHUB_TOKEN en Secrets"
    headers = {"Authorization": f"token {token}", "Accept": "application/vnd.github.v3+json"}
    sha = None
    try:
        r_get = requests.get(_url_nube(repo), headers=headers, timeout=10)
        if r_get.status_code == 200:
            sha = r_get.json().get("sha")
    except Exception:
        pass

    b64 = base64.b64encode(json.dumps(payload_dict, ensure_ascii=False).encode("utf-8")).decode("utf-8")
    body = {"message": f"Sync VitaCampo {payload_dict.get('actualizado', '')}", "content": b64}
    if sha:
        body["sha"] = sha
    try:
        r_put = requests.put(_url_nube(repo), headers=headers, json=body, timeout=20)
        if r_put.status_code in [200, 201]:
            return True, "Sincronizado"
        return False, f"Error HTTP {r_put.status_code}"
    except Exception as e:
        return False, str(e)

# ==============================================================================
# LECTOR ROBUSTO DE POLÍGONOS KML (TODAS LAS CARPETAS) Y GEOJSON -> EPSG:2202
# ==============================================================================
def leer_poligonos_regven(archivo_texto, nombre_defecto="Lote 1"):
    filas = []
    es_kml = "<kml" in archivo_texto.lower() or "<placemark" in archivo_texto.lower()

    # 1. Lector XML directo para KML (recorre TODAS las carpetas y Placemarks sin perder ninguno)
    if es_kml:
        try:
            root = ET.fromstring(archivo_texto)
            for idx, pm in enumerate(root.findall(".//{*}Placemark")):
                nom_el = pm.find("{*}name")
                nom = nom_el.text.strip() if (nom_el is not None and nom_el.text) else f"{nombre_defecto} - Lote {idx + 1}"
                for poly_el in pm.findall(".//{*}Polygon"):
                    coords_el = poly_el.find(".//{*}outerBoundaryIs//{*}coordinates")
                    if coords_el is None:
                        coords_el = poly_el.find(".//{*}coordinates")
                    if coords_el is not None and coords_el.text:
                        pts = []
                        for token in coords_el.text.strip().split():
                            partes = token.split(",")
                            if len(partes) >= 2:
                                try:
                                    pts.append((float(partes[0]), float(partes[1])))
                                except ValueError:
                                    continue
                        if len(pts) >= 3:
                            filas.append({"Name": nom, "geometry": Polygon(pts)})
        except Exception:
            filas = []

    if filas:
        gdf = gpd.GeoDataFrame(filas, crs="EPSG:4326")
    else:
        # 2. Respaldo con GeoPandas (para GeoJSON o KML complejos)
        tmp_path = None
        try:
            sufijo = ".kml" if es_kml else ".geojson"
            with tempfile.NamedTemporaryFile(delete=False, suffix=sufijo, mode="w", encoding="utf-8") as tmp:
                tmp.write(archivo_texto)
                tmp_path = tmp.name
            gdf = gpd.read_file(tmp_path)
        except Exception:
            return gpd.GeoDataFrame()
        finally:
            if tmp_path and os.path.exists(tmp_path):
                os.remove(tmp_path)

    if gdf.empty:
        return gpd.GeoDataFrame()

    if gdf.crs is None:
        gdf = gdf.set_crs(epsg=4326)
    else:
        gdf = gdf.to_crs(epsg=4326)

    gdf = gdf[gdf.geometry.geom_type.isin(["Polygon", "MultiPolygon"])].copy()
    if gdf.empty:
        return gpd.GeoDataFrame()

    gdf["geometry"] = gdf["geometry"].buffer(0)

    # Normalizar nombres únicos por lote
    col_nom = next((c for c in ["Name", "name", "LOTE", "lote", "Nombre", "nombre"] if c in gdf.columns), None)
    nombres_limpios = []
    vistos = {}
    for i, row in gdf.iterrows():
        raw_n = str(row[col_nom]).strip() if (col_nom and pd.notna(row[col_nom]) and str(row[col_nom]).strip()) else f"{nombre_defecto} {len(nombres_limpios) + 1}"
        if raw_n in vistos:
            vistos[raw_n] += 1
            raw_n = f"{raw_n} ({vistos[raw_n]})"
        else:
            vistos[raw_n] = 1
        nombres_limpios.append(raw_n)

    gdf["Name"] = nombres_limpios
    gdf_regven = gdf.to_crs(epsg=2202)
    gdf["Ha"] = (gdf_regven.geometry.area / 10000.0).round(2)
    centroides_wgs = gdf_regven.geometry.centroid.to_crs(epsg=4326)
    gdf["lat"] = centroides_wgs.y
    gdf["lon"] = centroides_wgs.x
    return gdf[["Name", "Ha", "lat", "lon", "geometry"]]

# ==============================================================================
# CALIBRACIÓN 4 ANCLAS, MALLA AL TRESBOLILLO E IA COGOLLOS (EPSG:2202)
# ==============================================================================
def calibrar_con_4_anclas(anclas_latlon, dist_base=8.85, ang_base=11.5):
    pts_utm = gpd.GeoSeries([Point(lon, lat) for lat, lon in anclas_latlon], crs="EPSG:4326").to_crs(epsg=2202)
    coords = np.array([(p.x, p.y) for p in pts_utm])
    if len(coords) < 2:
        return dist_base, ang_base, anclas_latlon[0]

    mejor_error = float("inf")
    mejor_dist, mejor_ang = dist_base, ang_base
    ox, oy = coords[0, 0], coords[0, 1]

    for d_test in np.linspace(max(7.5, dist_base - 0.6), min(10.5, dist_base + 0.6), 61):
        dx, dy = d_test * math.sqrt(3) / 2.0, d_test
        for a_test in np.linspace(ang_base - 12.0, ang_base + 12.0, 241):
            rad = math.radians(-a_test)
            cos_a, sin_a = math.cos(rad), math.sin(rad)
            err_total = 0.0
            for k in range(1, len(coords)):
                vx, vy = coords[k, 0] - ox, coords[k, 1] - oy
                lx, ly = vx * cos_a - vy * sin_a, vx * sin_a + vy * cos_a
                col_idx = round(lx / dx)
                offset_y = (dy / 2.0) if (col_idx % 2 != 0) else 0.0
                row_idx = round((ly - offset_y) / dy)
                err_total += (lx - col_idx * dx) ** 2 + (ly - (row_idx * dy + offset_y)) ** 2
            if err_total < mejor_error:
                mejor_error = err_total
                mejor_dist, mejor_ang = round(float(d_test), 2), round(float(a_test), 2)

    return mejor_dist, mejor_ang, anclas_latlon[0]

def generar_malla_tresbolillo(geom_poly, lote_nombre, dist_m=8.85, angulo_deg=11.5, ancla_latlon=None):
    poly_utm = gpd.GeoDataFrame([{"geometry": geom_poly}], crs="EPSG:4326").to_crs(epsg=2202).geometry.iloc[0]
    minx, miny, maxx, maxy = poly_utm.bounds
    dx, dy = dist_m * math.sqrt(3) / 2.0, dist_m

    if ancla_latlon:
        pt_a = gpd.GeoSeries([Point(ancla_latlon[1], ancla_latlon[0])], crs="EPSG:4326").to_crs(epsg=2202).iloc[0]
        ox, oy = pt_a.x, pt_a.y
    else:
        ox, oy = minx + dx / 2.0, miny

    rad = math.radians(angulo_deg)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    radio = math.hypot(maxx - minx, maxy - miny) + dist_m * 2
    n_cols, n_rows = int(radio / dx) + 2, int(radio / dy) + 2

    puntos, linea = [], 1
    for i in range(-n_cols, n_cols + 1):
        lx = i * dx
        offset_y = (dy / 2.0) if (i % 2 != 0) else 0.0
        pts_linea = []
        for j in range(-n_rows, n_rows + 1):
            ly = j * dy + offset_y
            pt = Point(ox + (lx * cos_a - ly * sin_a), oy + (lx * sin_a + ly * cos_a))
            if poly_utm.contains(pt):
                pts_linea.append(pt)
        if pts_linea:
            gdf_l = gpd.GeoDataFrame(geometry=pts_linea, crs="EPSG:2202").to_crs(epsg=4326)
            for idx_p, (pt_wgs, pt_m) in enumerate(zip(gdf_l.geometry, pts_linea), start=1):
                puntos.append({
                    "id": f"L{linea}-P{idx_p}", "lote": lote_nombre, "linea": linea, "palma": idx_p,
                    "estado": "Sana", "caso": "", "origen": "Malla",
                    "lat": round(float(pt_wgs.y), 7), "lon": round(float(pt_wgs.x), 7),
                    "este_x": round(float(pt_m.x), 3), "norte_y": round(float(pt_m.y), 3),
                })
            linea += 1
    return puntos

def _deg2num(lat_deg, lon_deg, zoom):
    lat_rad = math.radians(lat_deg)
    n = 2.0 ** zoom
    return int((lon_deg + 180.0) / 360.0 * n), int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)

def _num2deg(xtile, ytile, zoom):
    n = 2.0 ** zoom
    lon_deg = xtile / n * 360.0 - 180.0
    lat_rad = math.atan(math.sinh(math.pi * (1 - 2 * ytile / n)))
    return math.degrees(lat_rad), lon_deg

def conteo_ia_con_fallas(geom_poly, lote_nombre, dist_m=8.85, angulo_deg=11.5, sensibilidad=0.45, ancla_latlon=None):
    minx, miny, maxx, maxy = geom_poly.bounds
    zoom = 19
    x_min, y_max = _deg2num(miny, minx, zoom)
    x_max, y_min = _deg2num(maxy, maxx, zoom)
    if (x_max - x_min + 1) * (y_max - y_min + 1) > 64:
        zoom = 18
        x_min, y_max = _deg2num(miny, minx, zoom)
        x_max, y_min = _deg2num(maxy, maxx, zoom)

    cols, rows = x_max - x_min + 1, y_max - y_min + 1
    lienzo = Image.new("RGB", (cols * 256, rows * 256))
    host_g = "mt1." + "google.com"
    for ix, tx in enumerate(range(x_min, x_max + 1)):
        for iy, ty in enumerate(range(y_min, y_max + 1)):
            try:
                r = requests.get(
                    f"https://{host_g}/vt/lyrs=s&x={tx}&y={ty}&z={zoom}",
                    headers={"User-Agent": "Mozilla/5.0"},
                    timeout=6,
                )
                if r.status_code == 200:
                    lienzo.paste(Image.open(BytesIO(r.content)).convert("RGB"), (ix * 256, iy * 256))
            except Exception:
                pass

    arr = np.asarray(lienzo, dtype=np.float32) / 255.0
    exg = 2.0 * arr[:, :, 1] - arr[:, :, 0] - arr[:, :, 2]
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    score = 0.65 * exg + 0.35 * lum

    lat_n, lon_w = _num2deg(x_min, y_min, zoom)
    lat_s, lon_e = _num2deg(x_max + 1, y_max + 1, zoom)
    m_px = (156543.03392 * math.cos(math.radians((lat_n + lat_s) / 2.0))) / (2 ** zoom)

    resp_dog = gaussian(score, sigma=max(1.2, (dist_m * 0.22) / m_px)) - 0.5 * gaussian(
        score, sigma=max(3.5, (dist_m * 0.55) / m_px)
    )
    v_min, v_max = float(np.percentile(resp_dog, 10)), float(np.percentile(resp_dog, 99))
    umbral = v_min + (1.0 - sensibilidad) * 0.45 * (v_max - v_min)

    picos = peak_local_max(resp_dog, min_distance=max(4, int(round((dist_m * 0.7) / m_px))), threshold_abs=umbral)
    alto, ancho = resp_dog.shape

    pts_ia = []
    for py, px in picos:
        lon = lon_w + (px / ancho) * (lon_e - lon_w)
        lat = lat_n - (py / alto) * (lat_n - lat_s)
        if geom_poly.contains(Point(lon, lat)):
            pts_ia.append(Point(lon, lat))

    nodos = generar_malla_tresbolillo(geom_poly, lote_nombre, dist_m, angulo_deg, ancla_latlon)
    if not nodos:
        return []

    gdf_nodos = gpd.GeoDataFrame(geometry=[Point(n["lon"], n["lat"]) for n in nodos], crs="EPSG:4326").to_crs(epsg=2202)
    if pts_ia:
        gdf_ia = gpd.GeoDataFrame(geometry=pts_ia, crs="EPSG:4326").to_crs(epsg=2202)
        coords_ia = np.array([(g.x, g.y) for g in gdf_ia.geometry])
    else:
        coords_ia = np.empty((0, 2))

    radio_match = dist_m * 0.55
    for idx, row_n in gdf_nodos.iterrows():
        if len(coords_ia) > 0:
            dists = np.hypot(coords_ia[:, 0] - row_n.geometry.x, coords_ia[:, 1] - row_n.geometry.y)
            idx_min = int(np.argmin(dists))
            if dists[idx_min] <= radio_match:
                pt_regven = gdf_ia.geometry.iloc[idx_min]
                pt_wgs = gpd.GeoSeries([pt_regven], crs="EPSG:2202").to_crs(epsg=4326).iloc[0]
                nodos[idx]["lat"] = round(float(pt_wgs.y), 7)
                nodos[idx]["lon"] = round(float(pt_wgs.x), 7)
                nodos[idx]["este_x"] = round(float(pt_regven.x), 3)
                nodos[idx]["norte_y"] = round(float(pt_regven.y), 3)
                nodos[idx]["estado"] = "Sana"
                nodos[idx]["origen"] = "IA + Malla"
            else:
                nodos[idx]["estado"] = "Falla"
                nodos[idx]["origen"] = "Falla IA"
        else:
            nodos[idx]["estado"] = "Falla"
    return nodos

def construir_segmentos_malla(palmas_lista, max_m=12.5):
    if len(palmas_lista) < 3:
        return []
    coords = np.array([[p["lon"], p["lat"]] for p in palmas_lista])
    try:
        tri = Delaunay(coords)
    except Exception:
        return []
    lat_m = float(np.mean(coords[:, 1]))
    m_lat, m_lon = 111320.0, 111320.0 * math.cos(math.radians(lat_m))
    segs, vistos = [], set()
    for s in tri.simplices:
        for i in range(3):
            a, b = int(s[i]), int(s[(i + 1) % 3])
            par = tuple(sorted((a, b)))
            if par in vistos:
                continue
            vistos.add(par)
            d = math.hypot((coords[a, 0] - coords[b, 0]) * m_lon, (coords[a, 1] - coords[b, 1]) * m_lat)
            if d <= max_m:
                segs.append(([coords[a, 1], coords[a, 0]], [coords[b, 1], coords[b, 0]]))
    return segs

# ==============================================================================
# SATÉLITE SENTINEL-2 (NDVI), SUELO (SOILGRIDS) Y CLIMA
# ==============================================================================
@st.cache_data(ttl=1800, show_spinner=False)
def obtener_clima_lote(lat, lon):
    host_c = "api." + "open-meteo.com"
    url = (
        f"https://{host_c}/v1/forecast?latitude={round(lat, 5)}&longitude={round(lon, 5)}"
        "&current=temperature_2m&daily=temperature_2m_min,temperature_2m_max,precipitation_sum"
        "&past_days=15&forecast_days=3&timezone=auto"
    )
    try:
        r = requests.get(url, timeout=8).json()
        t_act = round(r["current"]["temperature_2m"])
        t_min = round(r["daily"]["temperature_2m_min"][15])
        t_max = round(r["daily"]["temperature_2m_max"][15])
        lluv = round(sum(filter(None, r["daily"]["precipitation_sum"][:15])), 1)
        return {"t_act": t_act, "t_min": t_min, "t_max": t_max, "lluvia_15": lluv}
    except Exception:
        return {"t_act": 30, "t_min": 24, "t_max": 34, "lluvia_15": 32.0}

@st.cache_data(show_spinner=False)
def obtener_suelo_lote(lat, lon):
    host_sg = "rest." + "isric.org"
    url = (
        f"https://{host_sg}/soilgrids/v2.0/properties/query"
        f"?lon={lon}&lat={lat}&property=phh2o&property=clay&property=sand&property=silt&depth=0-30cm&value=mean"
    )
    try:
        layers = requests.get(url, timeout=8).json().get("properties", {}).get("layers", [])
        d = {l["name"]: l["depths"][0]["values"]["mean"] for l in layers if l["depths"][0]["values"]["mean"] is not None}
        return {
            "pH": round(d.get("phh2o", 58) / 10.0, 1),
            "Arcilla": round(d.get("clay", 320) / 10.0, 1),
            "Arena": round(d.get("sand", 380) / 10.0, 1),
            "Limo": round(d.get("silt", 300) / 10.0, 1),
        }
    except Exception:
        return {"pH": 5.8, "Arcilla": 32.0, "Arena": 38.0, "Limo": 30.0}

@st.cache_data(show_spinner=False)
def obtener_ndvi_sentinel(bounds_wgs84, geom_wgs84_json):
    try:
        host_mpc = "planetarycomputer." + "microsoft.com"
        catalog = pystac_client.Client.open(f"https://{host_mpc}/api/stac/v1", modifier=planetary_computer.sign_inplace)
        rango = f"{(datetime.now() - timedelta(days=150)).strftime('%Y-%m-%d')}/{datetime.now().strftime('%Y-%m-%d')}"
        items = list(catalog.search(collections=["sentinel-2-l2a"], bbox=bounds_wgs84, datetime=rango, query={"eo:cloud_cover": {"lt": 15}}).items())
        if not items:
            return None, "Sin imagen limpia"
        mejor = sorted(items, key=lambda x: x.properties["eo:cloud_cover"])[0]
        gdf_clip = gpd.read_file(geom_wgs84_json)
        with rasterio.open(mejor.assets["B08"].href) as s8:
            b8, _ = mask(s8, gdf_clip.to_crs(s8.crs).geometry, crop=True)
            b8 = b8[0].astype("float32")
        with rasterio.open(mejor.assets["B04"].href) as s4:
            b4, _ = mask(s4, gdf_clip.to_crs(s4.crs).geometry, crop=True)
            b4 = b4[0].astype("float32")
        ndvi = np.where(((b8 + b4) == 0) | (b4 > 1800), np.nan, (b8 - b4) / (b8 + b4))
        fig, ax = plt.subplots(figsize=(5, 5), dpi=140)
        ax.axis("off")
        ax.imshow(ndvi, cmap="RdYlGn", vmin=0.25, vmax=0.85)
        buf = BytesIO()
        plt.savefig(buf, format="png", bbox_inches="tight", pad_inches=0, transparent=True)
        plt.close(fig)
        return f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('utf-8')}", mejor.datetime.strftime("%d/%m/%Y")
    except Exception:
        return None, "Error Sentinel"

# ==============================================================================
# VISOR GPS AVATAR + LÁMPARA + TRACK + CANALES Y NOTAS
# ==============================================================================
def render_visor_campo_avanzado(
    centro_lat,
    centro_lon,
    palmas_lote,
    poly_geojson_str=None,
    solo_fallas=False,
    grabando_track=False,
    canales_lista=None,
    notas_lista=None,
    mapa_base="Satélite",
):
    puntos_js = []
    for p in palmas_lote:
        if solo_fallas and p["estado"] != "Falla":
            continue
        color = "#ff1744" if p["estado"] == "Falla" else ("#ffea00" if p["estado"] == "Resiembra" else "#1de9b6")
        puntos_js.append({
            "lat": p["lat"], "lon": p["lon"], "id": p["id"],
            "estado": p["estado"], "caso": p.get("caso", ""),
            "color": color, "radio": 6.5 if p["estado"] == "Falla" else 4.5,
        })

    puntos_json = json.dumps(puntos_js)
    canales_json = json.dumps(canales_lista or [])
    notas_json = json.dumps(notas_lista or [])
    poly_js = poly_geojson_str if poly_geojson_str else "null"
    track_js = "true" if grabando_track else "false"

    leaflet_css = "https://unpkg.com" + "/leaflet@1.9.4/dist/leaflet.css"
    leaflet_js = "https://unpkg.com" + "/leaflet@1.9.4/dist/leaflet.js"
    if mapa_base == "Híbrido":
        tile_url = "https://mt1." + "google.com" + "/vt/lyrs=y&x={x}&y={y}&z={z}"
    elif mapa_base == "Oscuro":
        tile_url = "https://basemaps." + "cartocdn.com" + "/dark_all/{z}/{x}/{y}{r}.png"
    else:
        tile_url = "https://mt1." + "google.com" + "/vt/lyrs=s&x={x}&y={y}&z={z}"

    html_gps = f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="utf-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0">
      <link rel="stylesheet" href="{leaflet_css}" />
      <script src="{leaflet_js}"></script>
      <style>
        html, body {{ margin: 0; padding: 0; width: 100%; height: 100%; background: #130921; font-family: sans-serif; overflow: hidden; }}
        #map {{ position: absolute; top: 0; bottom: 0; left: 0; right: 0; width: 100%; height: 675px; border-radius: 16px; border: 1px solid #2e1a4d; }}
        .hud-gps {{
          position: absolute; top: 12px; right: 12px; z-index: 1000;
          background: rgba(27, 14, 46, 0.94); border: 1px solid #1de9b6;
          color: #e6dcfa; padding: 10px 14px; border-radius: 14px;
          font-size: 12px; backdrop-filter: blur(4px); min-width: 235px;
        }}
        .radar-falla {{
          margin-top: 6px; padding-top: 6px; border-top: 1px solid #3c2263;
          color: #ffab40; font-weight: 700;
        }}
        .track-badge {{
          margin-top: 6px; padding: 4px 8px; border-radius: 8px;
          background: rgba(29, 233, 182, 0.14); border: 1px solid #1de9b6;
          color: #1de9b6; font-weight: 800; font-size: 11px;
        }}
        .btn-row {{ display: flex; gap: 6px; margin-top: 8px; }}
        .btn-hud {{
          flex: 1; background: #1de9b6; color: #0a1c17; border: none; border-radius: 8px;
          padding: 6px 8px; font-weight: 800; cursor: pointer; font-size: 11px;
        }}
        .btn-hud-sec {{
          background: #23133b; color: #e6dcfa; border: 1px solid #4a2b7a; border-radius: 8px;
          padding: 6px 8px; font-weight: 700; cursor: pointer; font-size: 11px;
        }}
        .avatar-wrap {{
          position: relative; width: 92px; height: 92px;
          display: flex; align-items: center; justify-content: center;
        }}
        .lampara-cono {{
          position: absolute; top: 0; left: 0; width: 92px; height: 92px;
          transform-origin: 46px 46px;
          transition: transform 0.12s ease-out;
          pointer-events: none;
        }}
        .avatar-centro {{
          position: relative; z-index: 2; width: 22px; height: 22px;
          background: #00e5ff; border: 3px solid #ffffff; border-radius: 50%;
          box-shadow: 0 0 12px #00e5ff, 0 0 24px rgba(0, 229, 255, 0.85);
        }}
      </style>
    </head>
    <body>
      <div class="hud-gps">
        <div>🧭 <b>Rumbo:</b> <span id="txt-rumbo">0°</span> · <b>GPS:</b> <span id="txt-acc">Buscando...</span></div>
        <div class="radar-falla" id="txt-radar">🎯 Falla cercana: calculando...</div>
        <div class="track-badge" id="txt-track" style="display:{'block' if grabando_track else 'none'};">
          〰️ Track en vivo: <span id="txt-track-m">0.0</span> m
        </div>
        <div class="btn-row">
          <button class="btn-hud" onclick="activarBrujula()">🔦 Brújula</button>
          <button class="btn-hud-sec" onclick="centrarEnMi()">📍 Centrar</button>
          <button class="btn-hud-sec" onclick="limpiarTrack()">🧹 Track</button>
        </div>
      </div>
      <div id="map"></div>

      <script>
        window.onload = function() {{
          const map = L.map('map', {{ maxZoom: 21 }}).setView([{centro_lat}, {centro_lon}], 18);
          L.tileLayer('{tile_url}', {{ maxZoom: 21, attribution: 'AgroPalma' }}).addTo(map);

          const polyData = {poly_js};
          if (polyData) {{
            const capaPoly = L.geoJSON(polyData, {{
              style: {{ color: '#1de9b6', weight: 2.5, fillColor: '#1de9b6', fillOpacity: 0.04 }}
            }}).addTo(map);
            map.fitBounds(capaPoly.getBounds());
          }}

          const canales = {canales_json};
          canales.forEach(c => {{
            L.polyline(c.coords, {{ color: '#00b0ff', weight: 3.5, dashArray: '8, 4' }})
              .bindTooltip(`💧 ${{c.nombre}} (${{c.metros}} m)`).addTo(map);
          }});

          const notas = {notas_json};
          notas.forEach(n => {{
            L.marker([n.lat, n.lon]).bindPopup(`📝 <b>Nota:</b> ${{n.texto}}`).addTo(map);
          }});

          const puntos = {puntos_json};
          const fallas = puntos.filter(p => p.estado === 'Falla');

          puntos.forEach(p => {{
            const extra = p.caso ? `<br>Caso: <b>${{p.caso}}</b>` : '';
            L.circleMarker([p.lat, p.lon], {{
              radius: p.radio,
              color: p.estado === 'Falla' ? '#ffffff' : '#000000',
              weight: 1.3,
              fillColor: p.color,
              fillOpacity: 1.0
            }}).bindPopup(`<b>${{p.id}}</b><br>Estado: ${{p.estado}}${{extra}}`).addTo(map);
          }});

          const avatarHtml = `
            <div class="avatar-wrap">
              <svg id="cono-luz" class="lampara-cono" viewBox="0 0 92 92">
                <defs>
                  <radialGradient id="hazGrad" cx="50%" cy="50%" r="50%">
                    <stop offset="0%" stop-color="#00e5ff" stop-opacity="0.90" />
                    <stop offset="65%" stop-color="#00e5ff" stop-opacity="0.35" />
                    <stop offset="100%" stop-color="#00e5ff" stop-opacity="0.0" />
                  </radialGradient>
                </defs>
                <path d="M46,46 L14,4 A46,46 0 0,1 78,4 Z" fill="url(#hazGrad)" />
                <line x1="46" y1="46" x2="46" y2="5" stroke="#ffffff" stroke-width="2" stroke-dasharray="3,2" opacity="0.95"/>
              </svg>
              <div class="avatar-centro"></div>
            </div>
          `;

          const avatarIcon = L.divIcon({{
            html: avatarHtml, className: '', iconSize: [92, 92], iconAnchor: [46, 46]
          }});

          let posActual = [{centro_lat}, {centro_lon}];
          let markerUsuario = L.marker(posActual, {{ icon: avatarIcon, zIndexOffset: 1000 }}).addTo(map);
          let circuloPrecision = null;
          let lineaGuia = null;

          const grabandoTrack = {track_js};
          let rutaCoords = [];
          let distanciaTrack = 0.0;
          let polyTrack = L.polyline([], {{ color: '#1de9b6', weight: 4, opacity: 0.95 }}).addTo(map);

          function distanciaMetros(lat1, lon1, lat2, lon2) {{
            const R = 6371000;
            const dLat = (lat2 - lat1) * Math.PI / 180;
            const dLon = (lon2 - lon1) * Math.PI / 180;
            const a = Math.sin(dLat/2) * Math.sin(dLat/2) +
                      Math.cos(lat1 * Math.PI / 180) * Math.cos(lat2 * Math.PI / 180) *
                      Math.sin(dLon/2) * Math.sin(dLon/2);
            return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
          }}

          function actualizarRadarFalla(lat, lon) {{
            if (fallas.length === 0) {{
              document.getElementById('txt-radar').innerText = '✅ Sin fallas pendientes';
              if (lineaGuia) {{ map.removeLayer(lineaGuia); lineaGuia = null; }}
              return;
            }}
            let masCercana = null;
            let minDist = Infinity;
            fallas.forEach(f => {{
              const d = distanciaMetros(lat, lon, f.lat, f.lon);
              if (d < minDist) {{ minDist = d; masCercana = f; }}
            }});
            if (masCercana) {{
              document.getElementById('txt-radar').innerText = `🎯 ${{masCercana.id}} a ${{minDist.toFixed(1)}} m`;
              const coordsLinea = [[lat, lon], [masCercana.lat, masCercana.lon]];
              if (!lineaGuia) {{
                lineaGuia = L.polyline(coordsLinea, {{
                  color: '#ff9100', weight: 2.5, dashArray: '6, 6', opacity: 0.9
                }}).addTo(map);
              }} else {{
                lineaGuia.setLatLngs(coordsLinea);
              }}
            }}
          }}

          actualizarRadarFalla(posActual[0], posActual[1]);

          window.centrarEnMi = function() {{ map.setView(posActual, 20); }};
          window.limpiarTrack = function() {{
            rutaCoords = []; distanciaTrack = 0.0; polyTrack.setLatLngs([]);
            document.getElementById('txt-track-m').innerText = '0.0';
          }};

          window.actualizarRotacion = function(grados) {{
            const deg = Math.round(grados);
            document.getElementById('txt-rumbo').innerText = deg + '°';
            const cono = document.getElementById('cono-luz');
            if (cono) {{ cono.style.transform = `rotate(${{deg}}deg)`; }}
          }};

          if ('geolocation' in navigator) {{
            navigator.geolocation.watchPosition(
              (pos) => {{
                const lat = pos.coords.latitude;
                const lon = pos.coords.longitude;
                const acc = Math.round(pos.coords.accuracy);
                const nuevoPt = [lat, lon];
                document.getElementById('txt-acc').innerText = acc + ' m';

                if (grabandoTrack) {{
                  if (rutaCoords.length === 0) {{
                    rutaCoords.push(nuevoPt);
                  }} else {{
                    const ult = rutaCoords[rutaCoords.length - 1];
                    const paso = distanciaMetros(ult[0], ult[1], lat, lon);
                    if (paso >= 1.5 && paso < 80.0) {{
                      distanciaTrack += paso;
                      rutaCoords.push(nuevoPt);
                      polyTrack.setLatLngs(rutaCoords);
                      document.getElementById('txt-track-m').innerText = distanciaTrack.toFixed(1);
                    }}
                  }}
                }}

                posActual = nuevoPt;
                markerUsuario.setLatLng(posActual);
                actualizarRadarFalla(lat, lon);

                if (!circuloPrecision) {{
                  circuloPrecision = L.circle(posActual, {{
                    radius: acc, color: '#00e5ff', weight: 1, fillColor: '#00e5ff', fillOpacity: 0.08
                  }}).addTo(map);
                }} else {{
                  circuloPrecision.setLatLng(posActual);
                  circuloPrecision.setRadius(acc);
                }}

                if (pos.coords.heading !== null && !isNaN(pos.coords.heading)) {{
                  window.actualizarRotacion(pos.coords.heading);
                }}
              }},
              (err) => {{ document.getElementById('txt-acc').innerText = 'Vista previa (sin GPS)'; }},
              {{ enableHighAccuracy: true, maximumAge: 1000, timeout: 10000 }}
            );
          }}

          function manejarOrientacion(event) {{
            let heading = null;
            if (event.webkitCompassHeading !== undefined) {{ heading = event.webkitCompassHeading; }}
            else if (event.alpha !== null) {{ heading = 360 - event.alpha; }}
            if (heading !== null && !isNaN(heading)) {{ window.actualizarRotacion(heading); }}
          }}

          window.activarBrujula = function() {{
            if (typeof DeviceOrientationEvent !== 'undefined' && typeof DeviceOrientationEvent.requestPermission === 'function') {{
              DeviceOrientationEvent.requestPermission()
                .then(state => {{ if (state === 'granted') {{ window.addEventListener('deviceorientation', manejarOrientacion, true); }} }})
                .catch(console.error);
            }} else {{
              window.addEventListener('deviceorientationabsolute', manejarOrientacion, true);
              window.addEventListener('deviceorientation', manejarOrientacion, true);
            }}
          }};
        }};
      </script>
    </body>
    </html>
    """
    components.html(html_gps, height=685)
