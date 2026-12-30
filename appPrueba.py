import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from io import BytesIO
import json
import math
import os
import tempfile
import time
import xml.etree.ElementTree as ET

import folium
from folium.plugins import LocateControl
import geopandas as gpd
import numpy as np
import pandas as pd
from PIL import Image
import rasterio
import requests
from scipy.spatial import Delaunay
from shapely.geometry import Point, Polygon
import streamlit as st
from streamlit_folium import st_folium

try:
    from ultralytics import YOLO
    YOLO_DISPONIBLE = True
except Exception:
    YOLO_DISPONIBLE = False

st.set_page_config(
    page_title="AgroPalma Pro · Auditoría YOLOv8 + Malla + Altimetría",
    page_icon="🌴",
    layout="wide",
    initial_sidebar_state="collapsed",
)

if os.path.exists("logo_agropalma.png"):
    try:
        st.logo("logo_agropalma.png", size="large")
    except Exception:
        pass

# --- ESTILO VISUAL OSCURO DE ALTO CONTRASTE PARA CAMPO ---
st.markdown(
    """
    <style>
    html, body, .stApp {
        background-color: #0f111a;
        color: #f0f2f6;
        font-family: 'Inter', sans-serif;
    }
    header[data-testid="stHeader"] { background: transparent; height: 0px; }
    .block-container { padding-top: 0.6rem; padding-bottom: 0.6rem; max-width: 99%; }
    .kpi-box {
        background: linear-gradient(135deg, #181c2c 0%, #20263b 100%);
        border: 1px solid #2e3654; border-radius: 14px; padding: 12px 16px; margin-bottom: 10px;
    }
    .kpi-title { font-size: 11px; font-weight: 700; color: #8c98be; text-transform: uppercase; letter-spacing: 0.6px; }
    .kpi-val { font-size: 32px; font-weight: 800; color: #ffffff; line-height: 1.1; margin-top: 4px; }
    .kpi-badge-ok { color: #00e676; font-size: 13px; font-weight: 700; }
    .kpi-badge-bad { color: #ff1744; font-size: 13px; font-weight: 700; }
    div.stButton > button[kind="primary"] {
        background-color: #00e676 !important; color: #0a140f !important;
        font-weight: 800 !important; border: none !important; border-radius: 10px !important;
    }
    div.stButton > button[kind="secondary"] {
        background-color: #1c2235 !important; color: #e2e8f0 !important;
        border: 1px solid #333d5c !important; border-radius: 10px !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# --- SINCRONIZACIÓN AISLADA CON GITHUB (ENTORNO DE PRUEBAS) ---
GH_TOKEN = st.secrets.get("GITHUB_TOKEN", "").strip()
GH_REPO = st.secrets.get("GITHUB_REPO", "andruxporras170-tech/agropalma-pro").strip()
OPENTOPO_KEY = st.secrets.get("OPENTOPO_KEY", "").strip()
ARCHIVO_NUBE = "base_datos_conteo_PRUEBA.json"


def url_nube():
    return "https://api." + "github.com" + "/repos/" + f"{GH_REPO}/contents/{ARCHIVO_NUBE}"


def cargar_nube():
    if not GH_TOKEN:
        return None
    headers = {"Authorization": f"token {GH_TOKEN}", "Accept": "application/vnd.github.v3+json"}
    try:
        r = requests.get(url_nube(), headers=headers, timeout=12)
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


def guardar_nube():
    if not GH_TOKEN:
        st.warning("⚠️ Configura GITHUB_TOKEN en Secrets para guardar en la nube.")
        return False
    headers = {"Authorization": f"token {GH_TOKEN}", "Accept": "application/vnd.github.v3+json"}
    sha = None
    try:
        r_get = requests.get(url_nube(), headers=headers, timeout=10)
        if r_get.status_code == 200:
            sha = r_get.json().get("sha")
    except Exception:
        pass

    payload = {
        "actualizado": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "lotes_kml": st.session_state.lotes_kml,
        "palmas": st.session_state.palmas,
    }
    b64 = base64.b64encode(json.dumps(payload, ensure_ascii=False).encode("utf-8")).decode("utf-8")
    body = {"message": f"Prueba AgroPalma YOLOv8 + DEM {payload['actualizado']}", "content": b64}
    if sha:
        body["sha"] = sha
    try:
        r_put = requests.put(url_nube(), headers=headers, json=body, timeout=20)
        if r_put.status_code in [200, 201]:
            st.session_state.ultima_sync = payload["actualizado"]
            return True
        st.error(f"Error GitHub ({r_put.status_code})")
    except Exception as e:
        st.error(f"Error de red: {e}")
    return False


# --- CARGA EN CACHÉ DEL MODELO YOLOV8 ---
@st.cache_resource
def cargar_modelo_yolo(ruta_modelo="detector_palmas.pt"):
    if not YOLO_DISPONIBLE:
        return None
    for candidata in [ruta_modelo, "detector_palmas.pt", "best.pt", "detector_palma.pt"]:
        if candidata and os.path.exists(candidata):
            return YOLO(candidata)
    return None


# --- LECTURA DE POLÍGONOS KML / GEOJSON (TODOS LOS LOTES EN REGVEN 19N - EPSG:2202) ---
def leer_poligonos(archivo_texto, nombre_defecto="Lote 1"):
    tmp_path = None
    gdf = gpd.GeoDataFrame()
    try:
        sufijo = ".kml" if "<kml" in archivo_texto.lower() else ".geojson"
        with tempfile.NamedTemporaryFile(delete=False, suffix=sufijo, mode="w", encoding="utf-8") as tmp:
            tmp.write(archivo_texto)
            tmp_path = tmp.name
        gdf = gpd.read_file(tmp_path)
    except Exception:
        try:
            root = ET.fromstring(archivo_texto)
            filas = []
            for idx, pm in enumerate(root.findall(".//{*}Placemark")):
                nom = pm.find("{*}name")
                coords = pm.find(".//{*}coordinates")
                if coords is not None and coords.text:
                    pts = [
                        (float(p.split(",")[0]), float(p.split(",")[1]))
                        for p in coords.text.strip().split()
                        if len(p.split(",")) >= 2
                    ]
                    if len(pts) >= 3:
                        filas.append(
                            {
                                "Name": (nom.text or f"Lote {idx+1}").strip() if nom is not None else f"Lote {idx+1}",
                                "geometry": Polygon(pts),
                            }
                        )
            gdf = gpd.GeoDataFrame(filas, crs="EPSG:4326")
        except Exception:
            return gpd.GeoDataFrame()
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)

    if gdf.empty:
        return gpd.GeoDataFrame()
    gdf = gdf.to_crs(epsg=4326)
    gdf = gdf[gdf.geometry.geom_type.isin(["Polygon", "MultiPolygon"])].copy()
    if gdf.empty:
        return gpd.GeoDataFrame()
    gdf["geometry"] = gdf["geometry"].buffer(0)
    if "Name" not in gdf.columns:
        gdf["Name"] = [f"{nombre_defecto} ({i+1})" if len(gdf) > 1 else nombre_defecto for i in range(len(gdf))]
    else:
        gdf["Name"] = gdf["Name"].fillna(nombre_defecto).astype(str).str.strip()

    gdf_regven = gdf.to_crs(epsg=2202)
    gdf["Ha"] = (gdf_regven.geometry.area / 10000.0).round(2)
    centroides_wgs = gdf_regven.geometry.centroid.to_crs(epsg=4326)
    gdf["lat"] = centroides_wgs.y
    gdf["lon"] = centroides_wgs.x
    return gdf[["Name", "Ha", "lat", "lon", "geometry"]]


# --- CALIBRACIÓN DE MALLA CON 4 PUNTOS ANCLA EN EPSG:2202 ---
def calibrar_con_4_anclas(anclas_latlon, dist_base=8.82, ang_base=11.5):
    pts_utm = gpd.GeoSeries(
        [Point(lon, lat) for lat, lon in anclas_latlon], crs="EPSG:4326"
    ).to_crs(epsg=2202)
    coords = np.array([(p.x, p.y) for p in pts_utm])

    if len(coords) < 2:
        return dist_base, ang_base, anclas_latlon[0]

    mejor_error = float("inf")
    mejor_dist = dist_base
    mejor_ang = ang_base
    ox, oy = coords[0, 0], coords[0, 1]

    angulos_prueba = np.linspace(ang_base - 12.0, ang_base + 12.0, 241)
    dists_prueba = np.linspace(max(7.5, dist_base - 0.6), min(10.5, dist_base + 0.6), 61)

    for d_test in dists_prueba:
        dx = d_test * math.sqrt(3) / 2.0
        dy = d_test
        for a_test in angulos_prueba:
            rad = math.radians(-a_test)
            cos_a, sin_a = math.cos(rad), math.sin(rad)
            err_total = 0.0
            for k in range(1, len(coords)):
                vx = coords[k, 0] - ox
                vy = coords[k, 1] - oy
                lx = vx * cos_a - vy * sin_a
                ly = vx * sin_a + vy * cos_a

                col_idx = round(lx / dx)
                offset_y = (dy / 2.0) if (col_idx % 2 != 0) else 0.0
                row_idx = round((ly - offset_y) / dy)

                lx_snap = col_idx * dx
                ly_snap = row_idx * dy + offset_y
                err_total += (lx - lx_snap) ** 2 + (ly - ly_snap) ** 2

            if err_total < mejor_error:
                mejor_error = err_total
                mejor_dist = round(float(d_test), 2)
                mejor_ang = round(float(a_test), 2)

    return mejor_dist, mejor_ang, anclas_latlon[0]


# --- MOTOR DE MALLA TRIANGULAR AL TRESBOLILLO (EPSG:2202) ---
def generar_malla_tresbolillo(geom_poly, lote_nombre, dist_m=8.82, angulo_deg=11.5, ancla_latlon=None):
    gdf_utm = gpd.GeoDataFrame([{"geometry": geom_poly}], crs="EPSG:4326").to_crs(epsg=2202)
    poly_utm = gdf_utm.geometry.iloc[0]
    minx, miny, maxx, maxy = poly_utm.bounds

    dx = dist_m * math.sqrt(3) / 2.0
    dy = dist_m

    if ancla_latlon:
        pt_a = gpd.GeoSeries([Point(ancla_latlon[1], ancla_latlon[0])], crs="EPSG:4326").to_crs(epsg=2202).iloc[0]
        ox, oy = pt_a.x, pt_a.y
    else:
        ox, oy = minx + dx / 2.0, miny

    rad = math.radians(angulo_deg)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    radio = math.hypot(maxx - minx, maxy - miny) + dist_m * 2
    n_cols = int(radio / dx) + 2
    n_rows = int(radio / dy) + 2

    puntos = []
    linea = 1
    for i in range(-n_cols, n_cols + 1):
        lx = i * dx
        offset_y = (dy / 2.0) if (i % 2 != 0) else 0.0
        pts_linea = []
        for j in range(-n_rows, n_rows + 1):
            ly = j * dy + offset_y
            rx = ox + (lx * cos_a - ly * sin_a)
            ry = oy + (lx * sin_a + ly * cos_a)
            pt = Point(rx, ry)
            if poly_utm.contains(pt):
                pts_linea.append(pt)

        if pts_linea:
            gdf_l = gpd.GeoDataFrame(geometry=pts_linea, crs="EPSG:2202").to_crs(epsg=4326)
            for idx_p, (pt_wgs, pt_m) in enumerate(zip(gdf_l.geometry, pts_linea), start=1):
                puntos.append(
                    {
                        "id": f"L{linea}-P{idx_p}",
                        "lote": lote_nombre,
                        "linea": linea,
                        "palma": idx_p,
                        "estado": "Sana",
                        "origen": "Malla",
                        "indice_gli": 0.0,
                        "vigor_rgb": "Sin Calcular",
                        "elevacion_m": None,
                        "relieve": "Sin Calcular",
                        "lat": round(float(pt_wgs.y), 7),
                        "lon": round(float(pt_wgs.x), 7),
                        "este_x": round(float(pt_m.x), 3),
                        "norte_y": round(float(pt_m.y), 3),
                    }
                )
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


def _descargar_mosaico_satelite_robusto(geom_poly):
    minx, miny, maxx, maxy = geom_poly.bounds
    zoom = 19
    x_min, y_max = _deg2num(miny, minx, zoom)
    x_max, y_min = _deg2num(maxy, maxx, zoom)
    if (x_max - x_min + 1) * (y_max - y_min + 1) > 144:
        zoom = 18
        x_min, y_max = _deg2num(miny, minx, zoom)
        x_max, y_min = _deg2num(maxy, maxx, zoom)

    cols, rows = x_max - x_min + 1, y_max - y_min + 1
    lienzo = Image.new("RGB", (cols * 256, rows * 256))
    servidores = ["google.com", "google.com", "google.com", "google.com"]
    tareas = [
        (ix, iy, tx, ty)
        for ix, tx in enumerate(range(x_min, x_max + 1))
        for iy, ty in enumerate(range(y_min, y_max + 1))
    ]

    def bajar_tile(item):
        ix, iy, tx, ty = item
        for intento in range(3):
            srv = servidores[(tx + ty + intento) % 4]
            try:
                r = requests.get(
                    f"https://{srv}/vt/lyrs=s&x={tx}&y={ty}&z={zoom}",
                    headers={"User-Agent": "Mozilla/5.0"},
                    timeout=8,
                )
                if r.status_code == 200:
                    return ix, iy, Image.open(BytesIO(r.content)).convert("RGB")
            except Exception:
                continue
        return ix, iy, None

    with ThreadPoolExecutor(max_workers=12) as ex:
        for ix, iy, tile_img in ex.map(bajar_tile, tareas):
            if tile_img is not None:
                lienzo.paste(tile_img, (ix * 256, iy * 256))

    lat_n, lon_w = _num2deg(x_min, y_min, zoom)
    lat_s, lon_e = _num2deg(x_max + 1, y_max + 1, zoom)
    return lienzo, (lon_w, lat_s, lon_e, lat_n), zoom


def calcular_gli_en_arr(arr_rgb, px, py, radio_px=6):
    h, w, _ = arr_rgb.shape
    x0, x1 = max(0, int(px - radio_px)), min(w, int(px + radio_px))
    y0, y1 = max(0, int(py - radio_px)), min(h, int(py + radio_px))
    patch = arr_rgb[y0:y1, x0:x1].astype(np.float32)
    if patch.size == 0 or np.mean(patch) < 5.0:
        return 0.0, "Sin Dato"
    R, G, B = patch[:, :, 0], patch[:, :, 1], patch[:, :, 2]
    denom = 2.0 * G + R + B
    gli = np.where(denom > 0, (2.0 * G - R - B) / denom, 0.0)
    score = round(float(np.nanmean(gli)), 4)
    cat = "Vigor Alto" if score > 0.12 else ("Vigor Medio" if score > 0.05 else "Alerta Baja")
    return score, cat


# --- ALTIMETRÍA RÁPIDA: OPENTOPOGRAPHY (DEM COP30) + OPENTOPODATA ---
@st.cache_data(show_spinner="Consultando altimetría 30m del lote...")
def obtener_altimetria_lote(minx, miny, maxx, maxy, lats, lons, api_key=""):
    url_otopo = "https://portal." + "opentopography" + ".org/API/globaldem"
    if api_key.strip():
        try:
            margen = 0.002
            params = {
                "demtype": "COP30",
                "south": miny - margen,
                "north": maxy + margen,
                "west": minx - margen,
                "east": maxx + margen,
                "outputFormat": "GTiff",
                "API_Key": api_key.strip(),
            }
            r = requests.get(url_otopo, params=params, timeout=30)
            if r.status_code == 200 and len(r.content) > 500:
                with tempfile.NamedTemporaryFile(delete=False, suffix=".tif") as tmp:
                    tmp.write(r.content)
                    tmp_path = tmp.name
                try:
                    with rasterio.open(tmp_path) as src:
                        coords = list(zip(lons, lats))
                        vals = [round(float(v[0]), 2) for v in src.sample(coords)]
                    return vals, "OpenTopography (COP30)"
                finally:
                    if os.path.exists(tmp_path):
                        os.remove(tmp_path)
        except Exception:
            pass

    elevaciones = []
    url_odata = "https://api." + "opentopodata" + ".org/v1/srtm30m"
    for i in range(0, len(lats), 100):
        b_lat, b_lon = lats[i:i + 100], lons[i:i + 100]
        locs = "|".join([f"{la:.6f},{lo:.6f}" for la, lo in zip(b_lat, b_lon)])
        try:
            r = requests.get(url_odata, params={"locations": locs}, timeout=15).json()
            if r.get("status") == "OK":
                elevaciones.extend([round(float(res["elevation"]), 2) for res in r["results"]])
            else:
                elevaciones.extend([np.nan] * len(b_lat))
        except Exception:
            elevaciones.extend([np.nan] * len(b_lat))
        if i + 100 < len(lats):
            time.sleep(1.1)
    return elevaciones, "OpenTopoData (SRTM30m)"


# --- AUDITORÍA DE YOLOV8 + VIGOR GLI + ALTIMETRÍA ENCIMA DE LA MALLA FIJA ---
def auditar_malla_completa(nodos_malla, geom_poly, modelo_yolo, dist_m=8.82, conf_yolo=0.20, ruta_tif=None, api_topo=""):
    if not nodos_malla:
        return []

    pts_ia_utm = np.empty((0, 2))
    transform_tif = None
    crs_tif = None
    bounds_wgs = None

    if ruta_tif and os.path.exists(ruta_tif):
        with rasterio.open(ruta_tif) as src:
            arr = np.moveaxis(src.read([1, 2, 3]), 0, -1).astype(np.uint8)
            transform_tif = src.transform
            crs_tif = src.crs if src.crs is not None else "EPSG:2202"
            m_px = float(abs(src.res[0]))
    else:
        lienzo, bounds_wgs, zoom = _descargar_mosaico_satelite_robusto(geom_poly)
        arr = np.asarray(lienzo, dtype=np.uint8)
        lon_w, lat_s, lon_e, lat_n = bounds_wgs
        m_px = (156543.03392 * math.cos(math.radians((lat_n + lat_s) / 2.0))) / (2 ** zoom)

    alto, ancho, _ = arr.shape
    radio_gli_px = max(3, int(round(4.2 / m_px)))

    # 1. Detectar copas con YOLOv8 (imgsz=1280)
    pts_detectados = []
    if modelo_yolo is not None:
        tile_size = 640
        overlap = 96
        for y in range(0, alto, tile_size - overlap):
            for x in range(0, ancho, tile_size - overlap):
                w = min(tile_size, ancho - x)
                h = min(tile_size, alto - y)
                if w < 80 or h < 80:
                    continue
                recorte = arr[y:y+h, x:x+w]
                if np.mean(recorte) < 5.0:
                    continue
                preds = modelo_yolo.predict(recorte, conf=conf_yolo, imgsz=1280, verbose=False)[0]
                for box in preds.boxes:
                    cx_l, cy_l, _, _ = box.xywh[0].cpu().numpy()
                    px_g = x + float(cx_l)
                    py_g = y + float(cy_l)
                    if transform_tif is not None:
                        cx_geo, cy_geo = rasterio.transform.xy(transform_tif, py_g, px_g)
                        pts_detectados.append(Point(cx_geo, cy_geo))
                    else:
                        lon_w, lat_s, lon_e, lat_n = bounds_wgs
                        lon = lon_w + (px_g / ancho) * (lon_e - lon_w)
                        lat = lat_n - (py_g / alto) * (lat_n - lat_s)
                        pts_detectados.append(Point(lon, lat))

        if pts_detectados:
            crs_origen = crs_tif if transform_tif is not None else "EPSG:4326"
            gdf_det = gpd.GeoDataFrame(geometry=pts_detectados, crs=crs_origen).to_crs(epsg=2202)
            pts_ia_utm = np.array([(g.x, g.y) for g in gdf_det.geometry])

    # 2. Auditar cada punto exacto de la malla (SIN mover sus coordenadas)
    gdf_nodos = gpd.GeoDataFrame(
        geometry=[Point(n["lon"], n["lat"]) for n in nodos_malla], crs="EPSG:4326"
    ).to_crs(epsg=2202)

    if transform_tif is not None:
        gdf_nodos_tif = gdf_nodos.to_crs(crs_tif)

    radio_auditoria = dist_m * 0.48

    for idx, row_n in gdf_nodos.iterrows():
        if transform_tif is not None:
            pt_t = gdf_nodos_tif.geometry.iloc[idx]
            py_n, px_n = rasterio.transform.rowcol(transform_tif, pt_t.x, pt_t.y)
        else:
            lon_w, lat_s, lon_e, lat_n = bounds_wgs
            px_n = int(((nodos_malla[idx]["lon"] - lon_w) / (lon_e - lon_w)) * ancho)
            py_n = int(((lat_n - nodos_malla[idx]["lat"]) / (lat_n - lat_s)) * alto)

        gli_val, vigor_cat = calcular_gli_en_arr(arr, px_n, py_n, radio_gli_px)
        nodos_malla[idx]["indice_gli"] = gli_val
        nodos_malla[idx]["vigor_rgb"] = vigor_cat

        if nodos_malla[idx]["estado"] == "Resiembra":
            continue

        if len(pts_ia_utm) > 0:
            dists = np.hypot(pts_ia_utm[:, 0] - row_n.geometry.x, pts_ia_utm[:, 1] - row_n.geometry.y)
            if float(np.min(dists)) <= radio_auditoria:
                nodos_malla[idx]["estado"] = "Sana"
                nodos_malla[idx]["origen"] = "Malla + YOLOv8"
            else:
                nodos_malla[idx]["estado"] = "Falla"
                nodos_malla[idx]["origen"] = "Falla (YOLOv8)"
        else:
            nodos_malla[idx]["estado"] = "Falla"
            nodos_malla[idx]["origen"] = "Falla (YOLOv8)"

    # 3. Altimetría sobre los puntos de la malla
    minx, miny, maxx, maxy = geom_poly.bounds
    lats_tup = tuple(round(n["lat"], 6) for n in nodos_malla)
    lons_tup = tuple(round(n["lon"], 6) for n in nodos_malla)
    elevs, _ = obtener_altimetria_lote(minx, miny, maxx, maxy, lats_tup, lons_tup, api_topo)

    valid_elevs = [e for e in elevs if e is not None and not np.isnan(e)]
    cota_baja = float(np.percentile(valid_elevs, 25)) if valid_elevs else None

    for idx, el in enumerate(elevs):
        if el is not None and not np.isnan(el):
            nodos_malla[idx]["elevacion_m"] = float(el)
            nodos_malla[idx]["relieve"] = "Zona Baja (Drenaje)" if (cota_baja is not None and el <= cota_baja) else "Cota Normal/Alta"
        else:
            nodos_malla[idx]["elevacion_m"] = None
            nodos_malla[idx]["relieve"] = "Sin Dato"

    return nodos_malla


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
                segs.append(([coords[a, 1], coords[a, 0]], [coords[b, 1], coords[b, 0]], round(d, 1)))
    return segs


# --- INICIALIZACIÓN DE ESTADO ---
if "init_ok" not in st.session_state:
    nube = cargar_nube()
    st.session_state.lotes_kml = nube.get("lotes_kml", {}) if nube else {}
    st.session_state.palmas = nube.get("palmas", []) if nube else []
    st.session_state.ultima_sync = nube.get("actualizado", "Local") if nube else "Local"
    st.session_state.ultimo_clic = None
    st.session_state.idx_seleccionado = None
    st.session_state.nuevo_punto = None
    st.session_state.anclas_4 = []
    st.session_state.dist_calibrada = 8.82
    st.session_state.ang_calibrado = 11.5
    st.session_state.ruta_pt_subido = None
    st.session_state.ruta_tif_subido = None
    st.session_state.init_ok = True

# --- INTERFAZ PRINCIPAL (2 COLUMNAS: CONTROLES + VISOR) ---
col_panel, col_mapa = st.columns([1.15, 2.85])

with col_panel:
    st.markdown("### 🌴 AgroPalma · YOLOv8 & Malla")

    modelo_yolo = cargar_modelo_yolo(st.session_state.ruta_pt_subido or "detector_palmas.pt")

    with st.expander("🧠 Archivos del Lote, Modelo (.pt) y Satélite (.tif)", expanded=not bool(st.session_state.lotes_kml)):
        if modelo_yolo is not None:
            st.success("✅ Modelo YOLOv8 (`detector_palmas.pt`) activo.")
        else:
            st.warning("⚠️ Sube `detector_palmas.pt` aquí si no está en el repo.")
            up_pt = st.file_uploader("Cargar pesos entrenados (.pt)", type=["pt"], key="up_pt")
            if up_pt:
                tmp_pt = os.path.join(tempfile.gettempdir(), "detector_palmas_tmp.pt")
                with open(tmp_pt, "wb") as f:
                    f.write(up_pt.getvalue())
                st.session_state.ruta_pt_subido = tmp_pt
                st.rerun()

        up_poly = st.file_uploader("1. Polígono del lote (.kml / .geojson)", type=["kml", "geojson", "json"], key="up_poly")
        if up_poly and st.button("📥 Cargar Polígono(s)", type="primary", use_container_width=True):
            txt = up_poly.getvalue().decode("utf-8", errors="ignore")
            nom_base = os.path.splitext(up_poly.name)[0]
            gdf_p = leer_poligonos(txt, nom_base)
            if not gdf_p.empty:
                for _, row in gdf_p.iterrows():
                    st.session_state.lotes_kml[row["Name"]] = {
                        "ha": float(row["Ha"]),
                        "lat": float(row["lat"]),
                        "lon": float(row["lon"]),
                        "geojson": gpd.GeoSeries([row.geometry]).to_json(),
                    }
                st.success(f"✅ {len(gdf_p)} lote(s) cargados.")
                st.rerun()
            else:
                st.error("No se encontraron polígonos válidos.")

        up_tif = st.file_uploader("2. Imagen QGIS / Dron (.tif) [Opcional]", type=["tif", "tiff"], key="up_tif")
        if up_tif:
            tmp_tif = os.path.join(tempfile.gettempdir(), up_tif.name)
            with open(tmp_tif, "wb") as f:
                f.write(up_tif.getvalue())
            st.session_state.ruta_tif_subido = tmp_tif
            st.info(f"🛰️ Imagen lista: `{up_tif.name}`")

        up_pts = st.file_uploader("3. Importar puntos de QGIS (.geojson)", type=["geojson", "json"], key="up_pts")
        if up_pts and st.button("📥 Importar Puntos QGIS", use_container_width=True):
            gdf_q = gpd.read_file(BytesIO(up_pts.getvalue()))
            if gdf_q.crs is None:
                gdf_q = gdf_q.set_crs(epsg=2202)
            gdf_q_utm = gdf_q.to_crs(epsg=2202)
            gdf_q_wgs = gdf_q.to_crs(epsg=4326)
            mask_pt = gdf_q_wgs.geometry.geom_type == "Point"
            gdf_q_utm = gdf_q_utm[mask_pt]
            gdf_q_wgs = gdf_q_wgs[mask_pt]

            lote_dest = list(st.session_state.lotes_kml.keys())[0] if st.session_state.lotes_kml else "Lote 1"
            nuevas_q = []
            for idx, (r_wgs, r_utm) in enumerate(zip(gdf_q_wgs.itertuples(), gdf_q_utm.itertuples())):
                est_raw = str(getattr(r_wgs, "estado", "Sana")).strip()
                est = "Falla" if est_raw.lower() in ["mala", "falla", "vacio", "vacío"] else est_raw
                lin = int(getattr(r_wgs, "linea", 1))
                num = int(getattr(r_wgs, "palma", idx + 1))
                nuevas_q.append(
                    {
                        "id": f"L{lin}-P{num}",
                        "lote": lote_dest,
                        "linea": lin,
                        "palma": num,
                        "estado": est,
                        "origen": "QGIS",
                        "indice_gli": round(float(getattr(r_wgs, "indice_gli", 0.0)), 4),
                        "vigor_rgb": str(getattr(r_wgs, "vigor_rgb", "Sin Calcular")),
                        "elevacion_m": getattr(r_wgs, "elevacion_m", None),
                        "relieve": str(getattr(r_wgs, "relieve", "Sin Calcular")),
                        "lat": round(float(r_wgs.geometry.y), 7),
                        "lon": round(float(r_wgs.geometry.x), 7),
                        "este_x": round(float(r_utm.geometry.x), 3),
                        "norte_y": round(float(r_utm.geometry.y), 3),
                    }
                )
            st.session_state.palmas.extend(nuevas_q)
            st.success(f"✅ {len(nuevas_q)} puntos importados.")
            st.rerun()

    lotes_disponibles = list(st.session_state.lotes_kml.keys()) or sorted(list(set(p["lote"] for p in st.session_state.palmas)))
    if not lotes_disponibles:
        st.info("Sube tu archivo KML (como DELIRIO LOTES.kml) o GeoJSON para iniciar.")
        st.stop()

    lote_act = st.selectbox("Lote activo:", lotes_disponibles)
    palmas_lote = [p for p in st.session_state.palmas if p["lote"] == lote_act]

    sanas = len([p for p in palmas_lote if p["estado"] == "Sana"])
    resiembras = len([p for p in palmas_lote if p["estado"] == "Resiembra"])
    fallas = len([p for p in palmas_lote if p["estado"] == "Falla"])
    total_pos = len(palmas_lote)
    pct_falla = round((fallas / total_pos) * 100, 1) if total_pos > 0 else 0.0
    ha_act = st.session_state.lotes_kml[lote_act]["ha"] if lote_act in st.session_state.lotes_kml else round(total_pos / 143.0, 2)
    densidad = round((sanas + resiembras) / ha_act, 1) if ha_act > 0 else 0.0

    st.markdown(
        f"""
        <div class='kpi-box'>
            <div class='kpi-title'>{lote_act} · {ha_act} HA · {densidad} PALMAS/HA · REGVEN 19N</div>
            <div class='kpi-val'>{sanas + resiembras:,} <span class='kpi-badge-ok'>activas</span></div>
            <div class='kpi-badge-bad' style='margin-top:4px;'>⚠️ {fallas} fallas ({pct_falla}%) · {resiembras} resiembras</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tab_gen, tab_edit, tab_exp = st.tabs(["🤖 Malla & YOLOv8", "✏️ Editar", "📤 Exportar"])

    with tab_gen:
        st.markdown(f"**🎯 Paso 1: Calibrar Malla con 4 Anclas ({len(st.session_state.anclas_4)}/4)**")
        if st.session_state.nuevo_punto is not None and len(st.session_state.anclas_4) < 4:
            if st.button(f"➕ Fijar Cogollo Ancla #{len(st.session_state.anclas_4) + 1}", use_container_width=True):
                st.session_state.anclas_4.append(tuple(st.session_state.nuevo_punto))
                st.session_state.nuevo_punto = None
                st.rerun()

        if st.session_state.anclas_4:
            c_a1, c_a2 = st.columns([2, 1])
            with c_a1:
                if st.button("📌 Ajustar Malla con Anclas", type="primary", use_container_width=True):
                    if lote_act in st.session_state.lotes_kml:
                        d_opt, a_opt, ancla_0 = calibrar_con_4_anclas(
                            st.session_state.anclas_4,
                            st.session_state.dist_calibrada,
                            st.session_state.ang_calibrado,
                        )
                        st.session_state.dist_calibrada = d_opt
                        st.session_state.ang_calibrado = a_opt
                        geom_p = gpd.read_file(st.session_state.lotes_kml[lote_act]["geojson"]).geometry.iloc[0]
                        res = generar_malla_tresbolillo(geom_p, lote_act, d_opt, a_opt, ancla_latlon=ancla_0)
                        st.session_state.palmas = [p for p in st.session_state.palmas if p["lote"] != lote_act] + res
                        st.rerun()
            with c_a2:
                if st.button("🧹 Limpiar", use_container_width=True):
                    st.session_state.anclas_4 = []
                    st.rerun()

        st.divider()
        dist_m = st.slider("Distancia entre palmas (m):", 7.5, 10.5, float(st.session_state.dist_calibrada), 0.05)
        ang_m = st.slider("Ángulo de rotación (°):", -45.0, 45.0, float(st.session_state.ang_calibrado), 0.1)
        conf_yolo = st.slider("Sensibilidad YOLOv8 (confianza mín.):", 0.10, 0.75, 0.20, 0.05)

        ancla_activa = (
            st.session_state.anclas_4[0]
            if st.session_state.anclas_4
            else ((palmas_lote[0]["lat"], palmas_lote[0]["lon"]) if palmas_lote else None)
        )

        st.markdown("**🤖 Paso 2: Auditar encima de los puntos de la malla**")
        c_b1, c_b2 = st.columns(2)
        with c_b1:
            if st.button("🔍 Auditar YOLOv8 + GLI + DEM", type="primary", use_container_width=True):
                if lote_act in st.session_state.lotes_kml:
                    geom_p = gpd.read_file(st.session_state.lotes_kml[lote_act]["geojson"]).geometry.iloc[0]
                    base_malla = palmas_lote if palmas_lote else generar_malla_tresbolillo(geom_p, lote_act, dist_m, ang_m, ancla_activa)
                    with st.spinner("Auditando puntos de malla con YOLOv8, Vigor GLI y Altimetría..."):
                        res_auditado = auditar_malla_completa(
                            base_malla, geom_p, modelo_yolo, dist_m, conf_yolo, st.session_state.ruta_tif_subido, OPENTOPO_KEY
                        )
                        st.session_state.palmas = [p for p in st.session_state.palmas if p["lote"] != lote_act] + res_auditado
                        st.rerun()
        with c_b2:
            if st.button("📐 Generar Malla Limpia", use_container_width=True):
                if lote_act in st.session_state.lotes_kml:
                    geom_p = gpd.read_file(st.session_state.lotes_kml[lote_act]["geojson"]).geometry.iloc[0]
                    res = generar_malla_tresbolillo(geom_p, lote_act, dist_m, ang_m, ancla_activa)
                    st.session_state.palmas = [p for p in st.session_state.palmas if p["lote"] != lote_act] + res
                    st.rerun()

        st.divider()
        modo_color = st.radio(
            "Colorear puntos por:",
            ["Auditoría YOLOv8 (Sana/Falla)", "Vigor RGB (Índice GLI)", "Altimetría (Relieve DEM)"],
        )
        ver_nodos = st.toggle("🟢 Mostrar puntos encima de los cogollos", value=True)
        solo_fallas = st.toggle("🔴 Ver SOLO fallas en mapa", value=False)
        ver_malla = st.toggle("🕸️ Mostrar líneas de malla triangular", value=True)
        ver_etiquetas = st.toggle("🏷️ Mostrar etiquetas L-P", value=False)

    with tab_edit:
        st.caption("Toca una palma en el mapa para cambiar su estado o toca un claro para agregar una.")
        if st.session_state.idx_seleccionado is not None and 0 <= st.session_state.idx_seleccionado < len(st.session_state.palmas):
            p_sel = st.session_state.palmas[st.session_state.idx_seleccionado]
            st.info(
                f"Seleccionada: **{p_sel['id']}** · Estado: **{p_sel['estado']}** · GLI: **{p_sel.get('indice_gli', 0)}** · Cota: **{p_sel.get('elevacion_m', 'N/A')} m**"
            )
            c_e1, c_e2, c_e3 = st.columns(3)
            with c_e1:
                if st.button("🟢 Sana", use_container_width=True):
                    st.session_state.palmas[st.session_state.idx_seleccionado]["estado"] = "Sana"
                    st.session_state.idx_seleccionado = None
                    st.rerun()
            with c_e2:
                if st.button("🔴 Falla", use_container_width=True):
                    st.session_state.palmas[st.session_state.idx_seleccionado]["estado"] = "Falla"
                    st.session_state.idx_seleccionado = None
                    st.rerun()
            with c_e3:
                if st.button("🟡 Resiembra", use_container_width=True):
                    st.session_state.palmas[st.session_state.idx_seleccionado]["estado"] = "Resiembra"
                    st.session_state.idx_seleccionado = None
                    st.rerun()
            if st.button("🗑️ Eliminar punto", use_container_width=True):
                st.session_state.palmas.pop(st.session_state.idx_seleccionado)
                st.session_state.idx_seleccionado = None
                st.rerun()

        if st.session_state.nuevo_punto is not None:
            lat_n, lon_n = st.session_state.nuevo_punto
            pt_utm_n = gpd.GeoSeries([Point(lon_n, lat_n)], crs="EPSG:4326").to_crs(epsg=2202).iloc[0]
            st.success(f"➕ Nuevo punto REGVEN 19N: E {pt_utm_n.x:.2f} m, N {pt_utm_n.y:.2f} m")
            lin_in = st.number_input("Línea:", min_value=1, value=1)
            num_in = st.number_input("Palma #:", min_value=1, value=len(palmas_lote) + 1)
            est_in = st.selectbox("Estado:", ["Sana", "Falla", "Resiembra"])
            if st.button("Guardar Punto", type="primary", use_container_width=True):
                st.session_state.palmas.append(
                    {
                        "id": f"L{lin_in}-P{num_in}",
                        "lote": lote_act,
                        "linea": int(lin_in),
                        "palma": int(num_in),
                        "estado": est_in,
                        "origen": "Manual",
                        "indice_gli": 0.0,
                        "vigor_rgb": "Manual",
                        "elevacion_m": None,
                        "relieve": "Manual",
                        "lat": round(lat_n, 7),
                        "lon": round(lon_n, 7),
                        "este_x": round(float(pt_utm_n.x), 3),
                        "norte_y": round(float(pt_utm_n.y), 3),
                    }
                )
                st.session_state.nuevo_punto = None
                st.rerun()

    with tab_exp:
        if st.button("☁️ Guardar Pruebas en GitHub", type="primary", use_container_width=True):
            if guardar_nube():
                st.toast("✅ Guardado en GitHub (Pruebas)")
        st.caption(f"Última sincronización: {st.session_state.ultima_sync}")

        if palmas_lote:
            df_out = pd.DataFrame(palmas_lote)
            gdf_utm_exp = gpd.GeoDataFrame(
                df_out, geometry=[Point(xy) for xy in zip(df_out["lon"], df_out["lat"])], crs="EPSG:4326"
            ).to_crs(epsg=2202)
            gdf_utm_exp["Este_X"] = gdf_utm_exp.geometry.x.round(3)
            gdf_utm_exp["Norte_Y"] = gdf_utm_exp.geometry.y.round(3)

            st.download_button(
                "🗺️ Descargar QGIS REGVEN 19N (EPSG:2202)",
                gdf_utm_exp.to_json().encode("utf-8"),
                f"{lote_act}_REGVEN_19N.geojson",
                use_container_width=True,
            )
            st.download_button(
                "📊 Descargar Excel / CSV (Vigor + Altimetría + UTM)",
                gdf_utm_exp.drop(columns="geometry").to_csv(index=False).encode("utf-8"),
                f"{lote_act}_auditoria_REGVEN19N.csv",
                use_container_width=True,
            )

            df_fallas = df_out[df_out["estado"] == "Falla"].groupby("linea").size().reset_index(name="Fallas")
            if not df_fallas.empty:
                st.markdown("**Fallas por línea:**")
                st.dataframe(df_fallas, hide_index=True, use_container_width=True, height=180)

# --- VISOR LEAFLET (MAPA SATELITAL DE ALTA RESOLUCIÓN) ---
with col_mapa:
    if lote_act in st.session_state.lotes_kml:
        centro = [st.session_state.lotes_kml[lote_act]["lat"], st.session_state.lotes_kml[lote_act]["lon"]]
    elif palmas_lote:
        centro = [palmas_lote[0]["lat"], palmas_lote[0]["lon"]]
    else:
        centro = [8.9, -71.9]

    m = folium.Map(location=centro, zoom_start=18, max_zoom=21)
    host_g = "mt1." + "google.com"
    folium.TileLayer(
        tiles=f"https://{host_g}/vt/lyrs=s&x={{x}}&y={{y}}&z={{z}}", attr="Google Satellite", max_zoom=21
    ).add_to(m)
    LocateControl(auto_start=False).add_to(m)

    if lote_act in st.session_state.lotes_kml:
        folium.GeoJson(
            st.session_state.lotes_kml[lote_act]["geojson"],
            style_function=lambda x: {"fillColor": "#00e676", "color": "#00e676", "weight": 2.5, "fillOpacity": 0.04},
        ).add_to(m)

    if ver_malla and len(palmas_lote) >= 3:
        for pa, pb, dm in construir_segmentos_malla(palmas_lote, max_m=dist_m * 1.35):
            folium.PolyLine([pa, pb], color="#00e5ff", weight=1.0, opacity=0.45).add_to(m)

    if ver_nodos or solo_fallas:
        for p in palmas_lote:
            if solo_fallas and p["estado"] != "Falla":
                continue

            if "Vigor RGB" in modo_color:
                vig = p.get("vigor_rgb", "")
                if vig == "Vigor Alto":
                    color_relleno, color_borde, radio_pt = "#00e676", "#000000", 4.5
                elif vig == "Vigor Medio":
                    color_relleno, color_borde, radio_pt = "#ffea00", "#000000", 5.0
                else:
                    color_relleno, color_borde, radio_pt = "#ff1744", "#ffffff", 5.5
            elif "Altimetría" in modo_color:
                rel = p.get("relieve", "")
                if "Baja" in rel:
                    color_relleno, color_borde, radio_pt = "#2979ff", "#ffffff", 5.5
                elif "Normal" in rel:
                    color_relleno, color_borde, radio_pt = "#00e676", "#000000", 4.5
                else:
                    color_relleno, color_borde, radio_pt = "#9e9e9e", "#000000", 4.0
            else:
                if p["estado"] == "Falla":
                    color_relleno, color_borde, radio_pt = "#ff1744", "#ffffff", 6.0
                elif p["estado"] == "Resiembra":
                    color_relleno, color_borde, radio_pt = "#ffea00", "#000000", 5.0
                else:
                    color_relleno, color_borde, radio_pt = "#00e676", "#000000", 4.5

            coord_txt = f" | E:{p.get('este_x', '')} N:{p.get('norte_y', '')}" if p.get("este_x") else ""
            gli_txt = f" | GLI:{p.get('indice_gli', '')}" if p.get("indice_gli") else ""
            cota_txt = f" | Cota:{p.get('elevacion_m')}m ({p.get('relieve')})" if p.get("elevacion_m") is not None else ""
            folium.CircleMarker(
                location=[p["lat"], p["lon"]],
                radius=radio_pt,
                color=color_borde,
                weight=1.3,
                fill=True,
                fill_color=color_relleno,
                fill_opacity=1.0,
                tooltip=f"{p['id']} · {p['estado']}{gli_txt}{cota_txt}{coord_txt}",
            ).add_to(m)

            if ver_etiquetas:
                folium.Marker(
                    location=[p["lat"], p["lon"]],
                    icon=folium.DivIcon(
                        html=f"<div style='font-size:9px; font-weight:800; color:#fff; text-shadow:1px 1px 2px #000;'>{p['id']}</div>"
                    ),
                ).add_to(m)

    for idx_a, pt_anc in enumerate(st.session_state.anclas_4, start=1):
        folium.Marker(
            location=list(pt_anc),
            icon=folium.DivIcon(
                html=f"<div style='background:#ff6d00; color:#fff; border:2px solid #fff; border-radius:50%; width:22px; height:22px; text-align:center; font-weight:800; font-size:12px; line-height:18px;'>{idx_a}</div>"
            ),
            tooltip=f"Cogollo Ancla #{idx_a}",
        ).add_to(m)

    if st.session_state.nuevo_punto:
        folium.Marker(st.session_state.nuevo_punto, icon=folium.Icon(color="orange", icon="plus")).add_to(m)

    map_data = st_folium(m, width=1150, height=710, returned_objects=["last_clicked"], key="visor_conteo_prueba")

    if map_data and map_data.get("last_clicked"):
        clic = (round(map_data["last_clicked"]["lat"], 7), round(map_data["last_clicked"]["lng"], 7))
        if clic != st.session_state.ultimo_clic:
            st.session_state.ultimo_clic = clic
            encontrado = None
            for idx_g, item in enumerate(st.session_state.palmas):
                if item["lote"] == lote_act:
                    d_m = math.hypot(
                        (item["lat"] - clic[0]) * 111320.0,
                        (item["lon"] - clic[1]) * 111320.0 * math.cos(math.radians(clic[0])),
                    )
                    if d_m <= 3.0:
                        encontrado = idx_g
                        break
            if encontrado is not None:
                st.session_state.idx_seleccionado = encontrado
                st.session_state.nuevo_punto = None
            else:
                st.session_state.nuevo_punto = list(clic)
                st.session_state.idx_seleccionado = None
            st.rerun()
