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
from scipy.spatial import Delaunay, cKDTree
from shapely.geometry import Point, Polygon
import streamlit as st
from streamlit_folium import st_folium

try:
    from ultralytics import YOLO
    YOLO_DISPONIBLE = True
except Exception:
    YOLO_DISPONIBLE = False

st.set_page_config(
    page_title="*AgroPalma Pro — QGIS Desktop GIS (EPSG:2202)",
    page_icon="🌍",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# --- ESTILO VISUAL IDÉNTICO A QGIS DESKTOP (TEMA CLARO UNIFORME) ---
st.markdown(
    """
    <style>
    html, body, .stApp {
        background-color: #f0f0f0 !important;
        color: #1e1e1e !important;
        font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
        font-size: 12px;
    }
    header[data-testid="stHeader"] { background: transparent; height: 0px; }
    .block-container { padding: 0.35rem 0.6rem; max-width: 100%; }

    /* Cursor de cruz milimétrica QGIS sobre el lienzo */
    .folium-map, .leaflet-container, .leaflet-grab {
        cursor: crosshair !important;
    }

    /* Forzar tema claro en widgets de Streamlit */
    [data-testid="stFileUploader"] section {
        background-color: #ffffff !important;
        border: 1px dashed #9ca3af !important;
        color: #1f2937 !important;
    }
    [data-testid="stFileUploader"] section small,
    [data-testid="stFileUploader"] section span {
        color: #374151 !important;
    }
    div[data-baseweb="select"] > div,
    div[data-baseweb="input"] > div {
        background-color: #ffffff !important;
        color: #111827 !important;
        border: 1px solid #bdbdbd !important;
        border-radius: 3px !important;
    }

    /* Botones de barra de menú superior estilo QGIS */
    .menu-bar-wrap div.stButton > button {
        background-color: #f5f6f7 !important;
        color: #1e1e1e !important;
        border: 1px solid transparent !important;
        border-radius: 2px !important;
        padding: 2px 6px !important;
        font-size: 12px !important;
        font-weight: 500 !important;
        min-height: 26px !important;
    }
    .menu-bar-wrap div.stButton > button:hover {
        background-color: #e2ecf8 !important;
        border: 1px solid #99c2f0 !important;
    }

    /* Paneles laterales acoplables (Dock Widgets) */
    .qgis-dock-header {
        background: linear-gradient(180deg, #e8e8e8 0%, #dcdcdc 100%);
        border: 1px solid #bcbcbc;
        border-bottom: none;
        padding: 4px 8px;
        font-weight: 700;
        font-size: 11.5px;
        color: #1f1f1f;
        margin-top: 4px;
    }
    .qgis-dock-body {
        background-color: #ffffff;
        border: 1px solid #bcbcbc;
        padding: 6px 8px;
        margin-bottom: 4px;
    }

    /* Tabla de Estadísticas estilo QGIS */
    .qgis-stats-table {
        width: 100%;
        border-collapse: collapse;
        font-size: 11.5px;
        background: #ffffff;
    }
    .qgis-stats-table th {
        background-color: #f3f3f3;
        border: 1px solid #d4d4d4;
        padding: 3px 6px;
        text-align: left;
        font-weight: 600;
        color: #333;
    }
    .qgis-stats-table td {
        border: 1px solid #e2e2e2;
        padding: 3px 6px;
        color: #111;
    }

    /* Barra de estado inferior QGIS */
    .qgis-statusbar {
        background-color: #f0f0f0;
        border: 1px solid #c4c4c4;
        padding: 4px 10px;
        margin-top: 4px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        font-size: 11.5px;
        color: #222;
    }
    .qgis-status-box {
        background-color: #ffffff;
        border: 1px solid #b8b8b8;
        padding: 1px 8px;
        font-family: 'Consolas', monospace;
        font-size: 11.5px;
    }
    .qgis-epsg-badge {
        background-color: #e4eef8;
        border: 1px solid #8eb4d9;
        padding: 1px 8px;
        font-weight: 700;
        color: #0b4f8a;
    }

    /* Botones de acción primaria */
    div.stButton > button[kind="primary"] {
        background-color: #2b7de9 !important;
        color: #ffffff !important;
        border: 1px solid #1c62bd !important;
        border-radius: 3px !important;
        padding: 0.25rem 0.6rem !important;
        font-size: 12px !important;
        font-weight: 600 !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# --- SINCRONIZACIÓN CON GITHUB ---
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
        st.warning("⚠️ Configura GITHUB_TOKEN en Secrets para guardar en GitHub.")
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
    body = {"message": f"QGIS AgroPalma {payload['actualizado']}", "content": b64}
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


# --- CATÁLOGO DE IMÁGENES SATELITALES HISTÓRICAS (2018 - 2026) ---
@st.cache_data(ttl=86400, show_spinner=False)
def obtener_capas_satelitales_2018_2026():
    url_google = "https://mt1." + "google.com" + "/vt/lyrs=s&x={x}&y={y}&z={z}"
    url_esri_actual = "https://server." + "arcgisonline.com" + "/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"

    respaldo = {
        "Google Satellite (2026 Actual)": url_google,
        "Esri World Imagery (2026 Actual)": url_esri_actual,
        "Esri Wayback (2023-01-11)": "https://wayback.maptiles." + "arcgis.com" + "/arcgis/rest/services/World_Imagery/WMTS/1.0.0/default028mm/MapServer/tile/41468/{z}/{y}/{x}",
        "Esri Wayback (2022-01-12)": "https://wayback.maptiles." + "arcgis.com" + "/arcgis/rest/services/World_Imagery/WMTS/1.0.0/default028mm/MapServer/tile/42663/{z}/{y}/{x}",
        "Esri Wayback (2021-01-13)": "https://wayback.maptiles." + "arcgis.com" + "/arcgis/rest/services/World_Imagery/WMTS/1.0.0/default028mm/MapServer/tile/29848/{z}/{y}/{x}",
        "Esri Wayback (2020-01-08)": "https://wayback.maptiles." + "arcgis.com" + "/arcgis/rest/services/World_Imagery/WMTS/1.0.0/default028mm/MapServer/tile/23001/{z}/{y}/{x}",
        "Esri Wayback (2019-01-09)": "https://wayback.maptiles." + "arcgis.com" + "/arcgis/rest/services/World_Imagery/WMTS/1.0.0/default028mm/MapServer/tile/13161/{z}/{y}/{x}",
        "Esri Wayback (2018-01-08)": "https://wayback.maptiles." + "arcgis.com" + "/arcgis/rest/services/World_Imagery/WMTS/1.0.0/default028mm/MapServer/tile/13939/{z}/{y}/{x}",
    }
    try:
        r = requests.get(
            "https://s3-us-west-2." + "amazonaws.com" + "/arcgis.com",
            timeout=8,
        )
        if r.status_code == 200:
            cfg = r.json()
            capas = {
                "Google Satellite (2026 Actual)": url_google,
                "Esri World Imagery (2026 Actual)": url_esri_actual,
            }
            por_anio = {}
            for _, info in cfg.items():
                titulo = info.get("itemTitle", "")
                url_raw = info.get("itemURL", "")
                if "Wayback " in titulo and "{level}" in url_raw:
                    fecha_str = titulo.split("Wayback ")[1].replace(")", "").strip()
                    anio = fecha_str[:4]
                    if anio.isdigit() and 2018 <= int(anio) <= 2026:
                        url_xyz = (
                            url_raw.replace("{level}", "{z}")
                            .replace("{row}", "{y}")
                            .replace("{col}", "{x}")
                        )
                        por_anio.setdefault(anio, []).append((fecha_str, url_xyz))

            for anio in sorted(por_anio.keys(), reverse=True):
                items = sorted(por_anio[anio], key=lambda x: x[0], reverse=True)
                elegidas = [items[0]]
                if len(items) > 4:
                    elegidas.append(items[len(items) // 2])
                for fecha_str, u_xyz in elegidas:
                    capas[f"{anio} · Esri Wayback ({fecha_str})"] = u_xyz

            if len(capas) > 2:
                return capas
    except Exception:
        pass
    return respaldo


# --- CARGA EN CACHÉ DEL MODELO YOLOV8 ---
@st.cache_resource
def cargar_modelo_yolo(ruta_modelo="detector_palmas.pt"):
    if not YOLO_DISPONIBLE:
        return None
    for candidata in [ruta_modelo, "detector_palmas.pt", "best.pt", "detector_palma.pt"]:
        if candidata and os.path.exists(candidata):
            return YOLO(candidata)
    return None


# --- LECTURA DE POLÍGONOS KML / GEOJSON (REGVEN 19N - EPSG:2202) ---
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
    gdf["Perimetro_m"] = gdf_regven.geometry.length.round(1)
    centroides_utm = gdf_regven.geometry.centroid
    gdf["utm_x"] = centroides_utm.x.round(1)
    gdf["utm_y"] = centroides_utm.y.round(1)
    centroides_wgs = centroides_utm.to_crs(epsg=4326)
    gdf["lat"] = centroides_wgs.y
    gdf["lon"] = centroides_wgs.x
    return gdf[["Name", "Ha", "Perimetro_m", "utm_x", "utm_y", "lat", "lon", "geometry"]]


# --- CALIBRACIÓN DE MALLA CON 4 PUNTOS ANCLA EN EPSG:2202 (INTACTA) ---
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


# --- MOTOR DE MALLA TRIANGULAR AL TRESBOLILLO (EPSG:2202) (INTACTO) ---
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


def _descargar_mosaico_satelite_robusto(geom_poly, url_template=None):
    minx, miny, maxx, maxy = geom_poly.bounds
    zoom = 19
    x_min, y_max = _deg2num(miny, minx, zoom)
    x_max, y_min = _deg2num(maxy, maxx, zoom)
    if (x_max - x_min + 1) * (y_max - y_min + 1) > 196:
        zoom = 18
        x_min, y_max = _deg2num(miny, minx, zoom)
        x_max, y_min = _deg2num(maxy, maxx, zoom)

    cols, rows = x_max - x_min + 1, y_max - y_min + 1
    lienzo = Image.new("RGB", (cols * 256, rows * 256))
    servidores_google = ["google.com", "google.com", "google.com", "google.com"]
    tareas = [
        (ix, iy, tx, ty)
        for ix, tx in enumerate(range(x_min, x_max + 1))
        for iy, ty in enumerate(range(y_min, y_max + 1))
    ]

    def bajar_tile(item):
        ix, iy, tx, ty = item
        for intento in range(3):
            try:
                if url_template and "google.com" not in url_template:
                    tile_url = url_template.format(x=tx, y=ty, z=zoom)
                else:
                    srv = servidores_google[(tx + ty + intento) % 4]
                    tile_url = f"https://{srv}/vt/lyrs=s&x={tx}&y={ty}&z={zoom}"
                r = requests.get(tile_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
                if r.status_code == 200:
                    return ix, iy, Image.open(BytesIO(r.content)).convert("RGB")
            except Exception:
                continue
        return ix, iy, None

    with ThreadPoolExecutor(max_workers=16) as ex:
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


# --- ALTIMETRÍA MEJORADA (OPENTOPOGRAPHY COP30 + OPENTOPODATA PARALELO + INTERPOLACIÓN) ---
@st.cache_data(show_spinner="Consultando modelo digital de elevación (DEM 30m)...")
def obtener_altimetria_lote(minx, miny, maxx, maxy, lats, lons, api_key=""):
    n_pts = len(lats)
    if n_pts == 0:
        return [], "Sin Puntos"

    url_otopo = "https://portal." + "opentopography" + ".org/API/globaldem"
    if api_key.strip():
        try:
            margen = 0.0025
            params = {
                "demtype": "COP30",
                "south": miny - margen,
                "north": maxy + margen,
                "west": minx - margen,
                "east": maxx + margen,
                "outputFormat": "GTiff",
                "API_Key": api_key.strip(),
            }
            r = requests.get(url_otopo, params=params, timeout=25)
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

    lotes_idx = [(i, lats[i:i + 100], lons[i:i + 100]) for i in range(0, n_pts, 100)]
    url_odata = "https://api." + "opentopodata" + ".org/v1/srtm30m"

    def consultar_bloque(bloque):
        idx_ini, b_lat, b_lon = bloque
        locs = "|".join([f"{la:.6f},{lo:.6f}" for la, lo in zip(b_lat, b_lon)])
        for intento in range(3):
            try:
                r = requests.get(
                    url_odata,
                    params={"locations": locs, "interpolation": "bilinear"},
                    timeout=15,
                )
                if r.status_code == 200:
                    js = r.json()
                    if js.get("status") == "OK":
                        res_vals = [
                            round(float(res["elevation"]), 2) if res.get("elevation") is not None else np.nan
                            for res in js["results"]
                        ]
                        return idx_ini, res_vals
                time.sleep(0.8 * (intento + 1))
            except Exception:
                time.sleep(0.8 * (intento + 1))
        return idx_ini, [np.nan] * len(b_lat)

    elevaciones = np.full(n_pts, np.nan, dtype=float)
    with ThreadPoolExecutor(max_workers=3) as ex:
        for idx_ini, vals in ex.map(consultar_bloque, lotes_idx):
            elevaciones[idx_ini:idx_ini + len(vals)] = vals

    valid_mask = ~np.isnan(elevaciones)
    if np.any(valid_mask) and not np.all(valid_mask):
        pts_all = np.column_stack([lats, lons])
        tree = cKDTree(pts_all[valid_mask])
        _, nn_idx = tree.query(pts_all[~valid_mask], k=1)
        elevaciones[~valid_mask] = elevaciones[valid_mask][nn_idx]

    lista_final = [None if np.isnan(v) else round(float(v), 2) for v in elevaciones]
    return lista_final, "OpenTopoData (SRTM30m Bilineal)"


# --- FILTRO NMS ESPACIAL PARA ELIMINAR DETECCIONES DUPLICADAS DE YOLOV8 ---
def filtrar_duplicados_yolo_utm(pts_utm, confs, dist_min_m=4.2):
    if len(pts_utm) == 0:
        return np.empty((0, 2))
    orden = np.argsort(-np.array(confs))
    pts_ord = pts_utm[orden]
    seleccionados = []
    for pt in pts_ord:
        if not seleccionados:
            seleccionados.append(pt)
        else:
            dists = np.hypot(np.array(seleccionados)[:, 0] - pt[0], np.array(seleccionados)[:, 1] - pt[1])
            if np.min(dists) >= dist_min_m:
                seleccionados.append(pt)
    return np.array(seleccionados)


# --- AUDITORÍA MEJORADA DE YOLOV8 + VIGOR GLI + ALTIMETRÍA ---
def auditar_malla_completa(
    nodos_malla, geom_poly, modelo_yolo, dist_m=8.82, conf_yolo=0.18, ruta_tif=None, api_topo="", url_sat_activa=None
):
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
        lienzo, bounds_wgs, zoom = _descargar_mosaico_satelite_robusto(geom_poly, url_template=url_sat_activa)
        arr = np.asarray(lienzo, dtype=np.uint8)
        lon_w, lat_s, lon_e, lat_n = bounds_wgs
        m_px = (156543.03392 * math.cos(math.radians((lat_n + lat_s) / 2.0))) / (2 ** zoom)

    alto, ancho, _ = arr.shape
    radio_gli_px = max(3, int(round(4.2 / m_px)))

    pts_detectados = []
    confs_detectadas = []
    if modelo_yolo is not None:
        tile_size = 640
        overlap = 140
        for y in range(0, alto, tile_size - overlap):
            for x in range(0, ancho, tile_size - overlap):
                w = min(tile_size, ancho - x)
                h = min(tile_size, alto - y)
                if w < 64 or h < 64:
                    continue
                recorte = arr[y:y + h, x:x + w]
                if np.mean(recorte) < 5.0:
                    continue
                preds = modelo_yolo.predict(recorte, conf=conf_yolo, iou=0.45, imgsz=1280, verbose=False)[0]
                for box in preds.boxes:
                    cx_l, cy_l, _, _ = box.xywh[0].cpu().numpy()
                    cf = float(box.conf[0].cpu().numpy())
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
                    confs_detectadas.append(cf)

        if pts_detectados:
            crs_origen = crs_tif if transform_tif is not None else "EPSG:4326"
            gdf_det = gpd.GeoDataFrame(geometry=pts_detectados, crs=crs_origen).to_crs(epsg=2202)
            raw_utm = np.array([(g.x, g.y) for g in gdf_det.geometry])
            pts_ia_utm = filtrar_duplicados_yolo_utm(raw_utm, confs_detectadas, dist_min_m=dist_m * 0.45)

    gdf_nodos = gpd.GeoDataFrame(
        geometry=[Point(n["lon"], n["lat"]) for n in nodos_malla], crs="EPSG:4326"
    ).to_crs(epsg=2202)

    if transform_tif is not None:
        gdf_nodos_tif = gdf_nodos.to_crs(crs_tif)

    radio_auditoria = dist_m * 0.52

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

    minx, miny, maxx, maxy = geom_poly.bounds
    lats_tup = tuple(round(n["lat"], 6) for n in nodos_malla)
    lons_tup = tuple(round(n["lon"], 6) for n in nodos_malla)
    elevs, _ = obtener_altimetria_lote(minx, miny, maxx, maxy, lats_tup, lons_tup, api_topo)

    valid_elevs = [e for e in elevs if e is not None and not np.isnan(e)]
    cota_baja = float(np.percentile(valid_elevs, 25)) if valid_elevs else None

    for idx, el in enumerate(elevs):
        if el is not None and not np.isnan(el):
            nodos_malla[idx]["elevacion_m"] = float(el)
            nodos_malla[idx]["relieve"] = (
                "Zona Baja (Drenaje)" if (cota_baja is not None and el <= cota_baja) else "Cota Normal/Alta"
            )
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
    st.session_state.menu_activo = "Capa"
    st.session_state.ver_tabla_atributos = False
    st.session_state.init_ok = True

# --- BARRA DE MENÚ SUPERIOR FUNCIONAL ESTILO QGIS ---
st.markdown('<div class="menu-bar-wrap">', unsafe_allow_html=True)
m_cols = st.columns([0.8, 0.8, 0.7, 0.7, 0.9, 0.8, 0.8, 0.9, 2.6])
menus_qgis = [
    ("Proyecto", "Proyecto"),
    ("Edición", "Edición"),
    ("Ver", "Ver"),
    ("Capa", "Capa"),
    ("Vectorial", "Vectorial"),
    ("Ráster", "Ráster"),
    ("Malla", "Malla"),
    ("Procesos", "Procesos"),
]
for idx_m, (label_m, key_m) in enumerate(menus_qgis):
    if m_cols[idx_m].button(label_m, key=f"btn_menu_{key_m}", use_container_width=True):
        st.session_state.menu_activo = None if st.session_state.menu_activo == key_m else key_m
m_cols[8].markdown(
    "<div style='text-align:right; padding-top:4px; color:#0b4f8a; font-weight:700;'>*AgroPalma Pro — QGIS Desktop (EPSG:2202)</div>",
    unsafe_allow_html=True,
)
st.markdown("</div>", unsafe_allow_html=True)

# Cargar catálogo de imágenes satelitales 2018 - 2026
capas_sat = obtener_capas_satelitales_2018_2026()
nombres_capas = list(capas_sat.keys())
capa_sat_activa = st.session_state.get("selector_anio_sat", nombres_capas[0])
if capa_sat_activa not in capas_sat:
    capa_sat_activa = nombres_capas[0]

# --- BARRA DE HERRAMIENTAS SUPERIOR (TOOLBAR QGIS) ---
tb1, tb2, tb3, tb4, tb5 = st.columns([1.9, 1.3, 1.0, 1.1, 0.9])
with tb1:
    capa_sat_sel = st.selectbox(
        "Satélite 2018-2026",
        nombres_capas,
        index=nombres_capas.index(capa_sat_activa),
        key="selector_anio_sat",
        label_visibility="collapsed",
    )
with tb2:
    simbologia_capa = st.selectbox(
        "Simbología",
        ["Simbología: Estado (YOLOv8)", "Simbología: Vigor GLI", "Simbología: Altimetría DEM"],
        label_visibility="collapsed",
    )
with tb3:
    if st.button("💾 Guardar Proyecto", use_container_width=True):
        if guardar_nube():
            st.toast("✅ Proyecto guardado en GitHub")
with tb4:
    mostrar_todos_lotes = st.checkbox("Ver todos los lotes", value=True)
with tb5:
    zoom_qgis = st.selectbox("Zoom", [15, 16, 17, 18, 19, 20], index=3, label_visibility="collapsed")

# --- PANEL DESPLEGABLE DE LA PESTAÑA SUPERIOR ACTIVA ---
lotes_disponibles = list(st.session_state.lotes_kml.keys()) or sorted(list(set(p["lote"] for p in st.session_state.palmas)))
lote_act = lotes_disponibles[0] if lotes_disponibles else "Sin Lote"
palmas_lote = [p for p in st.session_state.palmas if p["lote"] == lote_act]

if st.session_state.menu_activo:
    st.markdown(f'<div class="qgis-dock-header">📂 Menú Activo: {st.session_state.menu_activo}</div>', unsafe_allow_html=True)
    st.markdown('<div class="qgis-dock-body">', unsafe_allow_html=True)

    if st.session_state.menu_activo == "Proyecto":
        p1, p2, p3, p4 = st.columns(4)
        if p1.button("🆕 Nuevo Proyecto (Limpiar)", use_container_width=True):
            st.session_state.lotes_kml = {}
            st.session_state.palmas = []
            st.session_state.anclas_4 = []
            st.rerun()
        if p2.button("☁️ Sincronizar con GitHub", type="primary", use_container_width=True):
            if guardar_nube():
                st.success("✅ Guardado en GitHub")
        if palmas_lote:
            df_p = pd.DataFrame(palmas_lote)
            p3.download_button("📄 Exportar CSV", df_p.to_csv(index=False).encode("utf-8"), f"QGIS_{lote_act}.csv", "text/csv", use_container_width=True)
            gdf_p = gpd.GeoDataFrame(df_p, geometry=[Point(p["lon"], p["lat"]) for p in palmas_lote], crs="EPSG:4326").to_crs(epsg=2202)
            p4.download_button("🌍 Exportar GeoJSON (2202)", gdf_p.to_json().encode("utf-8"), f"QGIS_{lote_act}_2202.geojson", "application/geo+json", use_container_width=True)

    elif st.session_state.menu_activo == "Edición":
        st.caption("Haz clic sobre cualquier palma del mapa para seleccionarla y editar su estado.")
        if st.session_state.idx_seleccionado is not None and 0 <= st.session_state.idx_seleccionado < len(st.session_state.palmas):
            p_sel = st.session_state.palmas[st.session_state.idx_seleccionado]
            st.info(f"Objeto seleccionado: **{p_sel['id']}** ({p_sel['estado']}) | GLI: `{p_sel['indice_gli']}` | Cota: `{p_sel['elevacion_m']} m`")
            e1, e2, e3, e4 = st.columns(4)
            if e1.button("✅ Marcar Sana", use_container_width=True):
                st.session_state.palmas[st.session_state.idx_seleccionado]["estado"] = "Sana"
                st.rerun()
            if e2.button("❌ Marcar Falla", use_container_width=True):
                st.session_state.palmas[st.session_state.idx_seleccionado]["estado"] = "Falla"
                st.rerun()
            if e3.button("🌱 Marcar Resiembra", use_container_width=True):
                st.session_state.palmas[st.session_state.idx_seleccionado]["estado"] = "Resiembra"
                st.rerun()
            if e4.button("🗑️ Eliminar Objeto", use_container_width=True):
                st.session_state.palmas.pop(st.session_state.idx_seleccionado)
                st.session_state.idx_seleccionado = None
                st.rerun()
        else:
            st.write("Ningún objeto seleccionado actualmente en el lienzo.")

    elif st.session_state.menu_activo == "Ver":
        v1, v2, v3 = st.columns(3)
        st.session_state.ver_tabla_atributos = v1.checkbox("📋 Mostrar Tabla de Atributos debajo del mapa", value=st.session_state.ver_tabla_atributos)
        if v2.button("🔄 Recargar Lienzo Satelital", use_container_width=True):
            st.rerun()
        v3.caption(f"Última sincronización: {st.session_state.ultima_sync}")

    elif st.session_state.menu_activo in ["Capa", "Vectorial", "Ráster"]:
        c1, c2, c3 = st.columns(3)
        with c1:
            up_poly = st.file_uploader("1. Añadir Capa Vectorial (.kml / .geojson)", type=["kml", "geojson", "json"], key="up_poly_menu")
            if up_poly and st.button("➕ Cargar Polígono(s) al Mapa", type="primary", use_container_width=True):
                txt = up_poly.getvalue().decode("utf-8", errors="ignore")
                gdf_p = leer_poligonos(txt, os.path.splitext(up_poly.name)[0])
                if not gdf_p.empty:
                    for _, row in gdf_p.iterrows():
                        st.session_state.lotes_kml[row["Name"]] = {
                            "ha": float(row["Ha"]),
                            "perimetro_m": float(row["Perimetro_m"]),
                            "utm_x": float(row["utm_x"]),
                            "utm_y": float(row["utm_y"]),
                            "lat": float(row["lat"]),
                            "lon": float(row["lon"]),
                            "geojson": gpd.GeoSeries([row.geometry]).to_json(),
                        }
                    st.rerun()
        with c2:
            up_pt = st.file_uploader("2. Cargar Modelo YOLOv8 (.pt)", type=["pt"], key="up_pt_menu")
            if up_pt:
                tmp_pt = os.path.join(tempfile.gettempdir(), "detector_palmas_tmp.pt")
                with open(tmp_pt, "wb") as f:
                    f.write(up_pt.getvalue())
                st.session_state.ruta_pt_subido = tmp_pt
                st.rerun()
        with c3:
            up_tif = st.file_uploader("3. Añadir Capa Ráster (.tif)", type=["tif", "tiff"], key="up_tif_menu")
            if up_tif:
                tmp_tif = os.path.join(tempfile.gettempdir(), up_tif.name)
                with open(tmp_tif, "wb") as f:
                    f.write(up_tif.getvalue())
                st.session_state.ruta_tif_subido = tmp_tif
                st.rerun()

    elif st.session_state.menu_activo in ["Malla", "Procesos"]:
        st.caption("Usa el panel izquierdo **DetectorPalmas · Malla 4 Anclas** para calibrar y ejecutar YOLOv8 + DEM.")

    st.markdown("</div>", unsafe_allow_html=True)

# --- DISTRIBUCIÓN PRINCIPAL QGIS: PANEL IZQUIERDO (DOCKS) + LIENZO SIEMPRE VISIBLE ---
col_docks, col_canvas = st.columns([1.18, 2.82])
modelo_yolo = cargar_modelo_yolo(st.session_state.ruta_pt_subido or "detector_palmas.pt")

with col_docks:
    # 1. DOCK: CAPAS
    st.markdown('<div class="qgis-dock-header">🗂️ Capas</div>', unsafe_allow_html=True)
    st.markdown('<div class="qgis-dock-body">', unsafe_allow_html=True)

    if lotes_disponibles:
        lote_act = st.selectbox("Capa Vectorial Activa:", lotes_disponibles)
    else:
        lote_act = "Sin Lote"
        st.warning("Usa el menú **Capa** arriba para subir tu `.kml`")

    palmas_lote = [p for p in st.session_state.palmas if p["lote"] == lote_act]

    chk1, chk2 = st.columns(2)
    ver_poligonos = chk1.checkbox("☑️ DELIRIO LOTES", value=True)
    ver_palmas = chk1.checkbox("☑️ Palmas YOLOv8", value=True)
    ver_malla = chk2.checkbox("☑️ Malla Tresbolillo", value=True)
    ver_satelite = chk2.checkbox("☑️ Imagen Satelital", value=True)
    st.markdown("</div>", unsafe_allow_html=True)

    # 2. DOCK: PROCESOS DE MALLA (4 ANCLAS) & DETECTOR PALMAS YOLOV8
    st.markdown(
        f'<div class="qgis-dock-header">⚙️ DetectorPalmas · Malla 4 Anclas ({len(st.session_state.anclas_4)}/4) & IA</div>',
        unsafe_allow_html=True,
    )
    st.markdown('<div class="qgis-dock-body">', unsafe_allow_html=True)

    if st.session_state.nuevo_punto is not None:
        lat_c, lon_c = st.session_state.nuevo_punto
        pt_u = gpd.GeoSeries([Point(lon_c, lat_c)], crs="EPSG:4326").to_crs(epsg=2202).iloc[0]
        st.caption(f"🎯 Mira activa: `E: {pt_u.x:.2f} | N: {pt_u.y:.2f}`")
        if len(st.session_state.anclas_4) < 4:
            if st.button(f"➕ Fijar Ancla #{len(st.session_state.anclas_4) + 1}", type="primary", use_container_width=True):
                st.session_state.anclas_4.append(st.session_state.nuevo_punto)
                st.session_state.nuevo_punto = None
                if len(st.session_state.anclas_4) >= 2:
                    d_cal, a_cal, _ = calibrar_con_4_anclas(
                        st.session_state.anclas_4,
                        st.session_state.dist_calibrada,
                        st.session_state.ang_calibrado,
                    )
                    st.session_state.dist_calibrada = d_cal
                    st.session_state.ang_calibrado = a_cal
                st.rerun()
    else:
        st.caption("Haz clic con la cruz (+) en el mapa sobre 4 cogollos para calibrar.")

    ca1, ca2 = st.columns(2)
    with ca1:
        if st.button("Limpiar Anclas", use_container_width=True):
            st.session_state.anclas_4 = []
            st.rerun()
    with ca2:
        st.caption(f"📐 `{st.session_state.dist_calibrada} m` | `{st.session_state.ang_calibrado}°`")

    cd1, cd2 = st.columns(2)
    dist_m = cd1.number_input("Distancia (m)", 7.0, 11.0, float(st.session_state.dist_calibrada), 0.05)
    ang_deg = cd2.number_input("Azimut (°)", -90.0, 90.0, float(st.session_state.ang_calibrado), 0.5)
    conf_yolo = st.slider("Umbral Confianza YOLOv8", 0.10, 0.65, 0.18, 0.02)

    if st.button("▶ Ejecutar Malla + Auditoría YOLOv8 & DEM", type="primary", use_container_width=True):
        if lote_act not in st.session_state.lotes_kml:
            st.error("Primero añade un polígono .kml en el menú Capa.")
        else:
            geom_lote = gpd.read_file(BytesIO(st.session_state.lotes_kml[lote_act]["geojson"].encode("utf-8"))).geometry.iloc[0]
            ancla_0 = st.session_state.anclas_4[0] if st.session_state.anclas_4 else None
            with st.spinner("Generando malla tresbolillo en EPSG:2202..."):
                nodos = generar_malla_tresbolillo(geom_lote, lote_act, dist_m, ang_deg, ancla_0)
            with st.spinner("Ejecutando detección YOLOv8, Vigor GLI y Altimetría SRTM30m..."):
                nodos_auditados = auditar_malla_completa(
                    nodos,
                    geom_lote,
                    modelo_yolo,
                    dist_m=dist_m,
                    conf_yolo=conf_yolo,
                    ruta_tif=st.session_state.ruta_tif_subido,
                    api_topo=OPENTOPO_KEY,
                    url_sat_activa=capas_sat[capa_sat_sel],
                )
            st.session_state.palmas = [p for p in st.session_state.palmas if p["lote"] != lote_act] + nodos_auditados
            st.rerun()

    st.markdown("</div>", unsafe_allow_html=True)

    # 3. DOCK: ESTADÍSTICAS
    sanas = len([p for p in palmas_lote if p["estado"] == "Sana"])
    resiembras = len([p for p in palmas_lote if p["estado"] == "Resiembra"])
    fallas = len([p for p in palmas_lote if p["estado"] == "Falla"])
    total_pos = len(palmas_lote)
    pct_falla = round((fallas / total_pos) * 100, 1) if total_pos > 0 else 0.0

    info_lote = st.session_state.lotes_kml.get(lote_act, {})
    ha_act = info_lote.get("ha", round(total_pos / 143.0, 2))
    perim_act = info_lote.get("perimetro_m", 0.0)
    densidad = round((sanas + resiembras) / ha_act, 1) if ha_act > 0 else 0.0
    elevs_ok = [p["elevacion_m"] for p in palmas_lote if p.get("elevacion_m") is not None]
    cota_media = round(float(np.mean(elevs_ok)), 1) if elevs_ok else "—"

    st.markdown(f'<div class="qgis-dock-header">Σ Estadísticas · {lote_act}</div>', unsafe_allow_html=True)
    st.markdown(
        f"""
        <div class="qgis-dock-body" style="padding:0;">
            <table class="qgis-stats-table">
                <thead>
                    <tr><th>Estadística</th><th>Valor</th></tr>
                </thead>
                <tbody>
                    <tr><td>Área (EPSG:2202)</td><td><b>{ha_act} ha</b></td></tr>
                    <tr><td>Perímetro</td><td>{perim_act} m</td></tr>
                    <tr><td>Posiciones Totales</td><td>{total_pos:,}</td></tr>
                    <tr><td>Palmas Activas</td><td><b style="color:#15803d;">{sanas + resiembras:,}</b> ({densidad} p/ha)</td></tr>
                    <tr><td>Fallas (YOLOv8)</td><td><b style="color:#dc2626;">{fallas:,} ({pct_falla}%)</b></td></tr>
                    <tr><td>Cota Media (DEM)</td><td>{cota_media} m s.n.m.</td></tr>
                </tbody>
            </table>
        </div>
        """,
        unsafe_allow_html=True,
    )

# --- LIENZO CENTRAL DEL MAPA (QGIS MAP CANVAS SIEMPRE VISIBLE) ---
with col_canvas:
    lat_ref = info_lote.get("lat", 8.9115)
    lon_ref = info_lote.get("lon", -71.6512)
    utm_x_ref = info_lote.get("utm_x", 237011.0)
    utm_y_ref = info_lote.get("utm_y", 994445.0)

    m = folium.Map(location=[lat_ref, lon_ref], zoom_start=zoom_qgis, max_zoom=22, tiles=None)

    if ver_satelite:
        folium.TileLayer(
            tiles=capas_sat[capa_sat_sel],
            attr="Google / Esri Wayback",
            name=f"Activa: {capa_sat_sel}",
            max_zoom=22,
            max_native_zoom=19,
            show=True,
        ).add_to(m)

    for nombre_c, url_c in capas_sat.items():
        if nombre_c == capa_sat_sel:
            continue
        folium.TileLayer(
            tiles=url_c,
            attr="Esri World Imagery Wayback",
            name=nombre_c,
            max_zoom=22,
            max_native_zoom=19,
            show=False,
        ).add_to(m)

    LocateControl(auto_start=False, flyTo=True, strings={"title": "Centrar en GPS"}).add_to(m)

    if ver_poligonos and st.session_state.lotes_kml:
        lotes_a_dibujar = st.session_state.lotes_kml.items() if mostrar_todos_lotes else [(lote_act, info_lote)]
        for nom_l, datos_l in lotes_a_dibujar:
            if not datos_l:
                continue
            es_activo = (nom_l == lote_act)
            folium.GeoJson(
                datos_l["geojson"],
                name=f"Lote: {nom_l}",
                tooltip=f"{nom_l} ({datos_l.get('ha', 0)} ha)",
                style_function=lambda _, act=es_activo: {
                    "color": "#ff1e1e" if act else "#b91c1c",
                    "weight": 2.6 if act else 1.5,
                    "fillColor": "#ff1e1e",
                    "fillOpacity": 0.04 if act else 0.0,
                },
            ).add_to(m)

    if ver_malla and 3 <= len(palmas_lote) <= 2500:
        fg_malla = folium.FeatureGroup(name="Malla Tresbolillo", show=True)
        for p1, p2, _ in construir_segmentos_malla(palmas_lote, max_m=12.5):
            folium.PolyLine([p1, p2], color="#38bdf8", weight=1, opacity=0.45).add_to(fg_malla)
        fg_malla.add_to(m)

    if ver_palmas and palmas_lote:
        fg_palmas = folium.FeatureGroup(name="Palmas Auditadas", show=True)
        elevs_v = [p["elevacion_m"] for p in palmas_lote if p.get("elevacion_m") is not None]
        e_min = min(elevs_v) if elevs_v else 0.0
        e_max = max(elevs_v) if elevs_v else 1.0

        for p in palmas_lote:
            if "Vigor GLI" in simbologia_capa:
                gli = p.get("indice_gli", 0.0)
                col_p = "#22c55e" if gli > 0.12 else ("#eab308" if gli > 0.05 else "#ef4444")
            elif "Altimetría DEM" in simbologia_capa:
                el = p.get("elevacion_m")
                if el is None:
                    col_p = "#94a3b8"
                else:
                    ratio = (el - e_min) / max(0.1, (e_max - e_min))
                    col_p = "#0284c7" if ratio < 0.30 else ("#16a34a" if ratio < 0.70 else "#ea580c")
            else:
                col_p = {"Sana": "#00e676", "Falla": "#ff1744", "Resiembra": "#facc15"}.get(p["estado"], "#00e676")

            tip = f"{p['id']} | {p['estado']} | GLI: {p['indice_gli']} | Cota: {p['elevacion_m']}m"
            folium.CircleMarker(
                location=[p["lat"], p["lon"]],
                radius=4.0,
                color="#111111",
                weight=0.8,
                fill=True,
                fill_color=col_p,
                fill_opacity=0.95,
                tooltip=tip,
            ).add_to(fg_palmas)
        fg_palmas.add_to(m)

    for idx_a, (alat, alon) in enumerate(st.session_state.anclas_4, start=1):
        folium.CircleMarker(
            location=[alat, alon],
            radius=7,
            color="#7c3aed",
            weight=2.5,
            fill=True,
            fill_color="#ffffff",
            fill_opacity=1.0,
            tooltip=f"Ancla #{idx_a}",
        ).add_to(m)

    if st.session_state.nuevo_punto is not None:
        nlat, nlon = st.session_state.nuevo_punto
        folium.CircleMarker(location=[nlat, nlon], radius=11, color="#facc15", weight=2, fill=False).add_to(m)
        folium.CircleMarker(
            location=[nlat, nlon],
            radius=2.5,
            color="#ff1744",
            weight=2,
            fill=True,
            fill_color="#ff1744",
            fill_opacity=1.0,
            tooltip="Punto seleccionado",
        ).add_to(m)

    folium.LayerControl(collapsed=True, position="topright").add_to(m)
    res_mapa = st_folium(m, height=660, use_container_width=True, key="qgis_map_canvas")

    if res_mapa and res_mapa.get("last_clicked"):
        clic = res_mapa["last_clicked"]
        coord_clic = (clic["lat"], clic["lng"])
        if coord_clic != st.session_state.ultimo_clic:
            st.session_state.ultimo_clic = coord_clic
            if len(st.session_state.anclas_4) < 4 and len(palmas_lote) == 0:
                st.session_state.nuevo_punto = coord_clic
                st.session_state.idx_seleccionado = None
            else:
                mejor_idx = None
                mejor_dist = 0.000032
                for i, p in enumerate(st.session_state.palmas):
                    if p["lote"] != lote_act:
                        continue
                    d_deg = math.hypot(p["lat"] - coord_clic[0], p["lon"] - coord_clic[1])
                    if d_deg < mejor_dist:
                        mejor_dist = d_deg
                        mejor_idx = i
                if mejor_idx is not None:
                    st.session_state.idx_seleccionado = mejor_idx
                    st.session_state.nuevo_punto = None
                else:
                    st.session_state.nuevo_punto = coord_clic
                    st.session_state.idx_seleccionado = None
            st.rerun()

# --- TABLA DE ATRIBUTOS OPCIONAL (DESDE MENÚ VER) ---
if st.session_state.ver_tabla_atributos and palmas_lote:
    st.markdown(f'<div class="qgis-dock-header">📋 Tabla de Atributos — {lote_act} (Total: {len(palmas_lote)} objetos)</div>', unsafe_allow_html=True)
    st.dataframe(pd.DataFrame(palmas_lote), use_container_width=True, height=220)

# --- BARRA DE ESTADO INFERIOR IDÉNTICA A QGIS ---
if st.session_state.nuevo_punto is not None:
    pt_st = gpd.GeoSeries([Point(st.session_state.nuevo_punto[1], st.session_state.nuevo_punto[0])], crs="EPSG:4326").to_crs(epsg=2202).iloc[0]
    coord_texto = f"{pt_st.x:.1f}  {pt_st.y:.1f}"
else:
    coord_texto = f"{utm_x_ref:.1f}  {utm_y_ref:.1f}"

escala_aprox = int(591657550 / (2 ** zoom_qgis))

st.markdown(
    f"""
    <div class="qgis-statusbar">
        <span>🔍 Escriba para localizar (Ctrl+K) · <b>{lote_act}</b></span>
        <span>Coordenada <span class="qgis-status-box">{coord_texto}</span></span>
        <span>Escala <span class="qgis-status-box">1:{escala_aprox:,}</span></span>
        <span>Amplificador <span class="qgis-status-box">100%</span></span>
        <span>Rotación <span class="qgis-status-box">0,0 °</span></span>
        <span>☑️ Representar</span>
        <span class="qgis-epsg-badge">🌐 EPSG:2202</span>
    </div>
    """,
    unsafe_allow_html=True,
)
