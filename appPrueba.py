import base64
from datetime import datetime
from io import BytesIO
import json
import math
import os
import tempfile
import xml.etree.ElementTree as ET
import folium
from folium.plugins import LocateControl
import geopandas as gpd
import numpy as np
import pandas as pd
from PIL import Image
import requests
from scipy.spatial import Delaunay
from shapely.geometry import Point, Polygon
from skimage.feature import peak_local_max
from skimage.filters import gaussian
import streamlit as st
from streamlit_folium import st_folium

st.set_page_config(
    page_title="*AgroPalma Pro — Ing. Andrux Porras · QGIS REGVEN 19N",
    page_icon="🌴",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# --- ESTILO VISUAL QGIS DESKTOP (TEMA CLARO UNIFORME + CURSOR DE PRECISIÓN) ---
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

    /* Cursor de cruz milimétrica QGIS sobre el mapa */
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
    [data-testid="stFileUploader"] section span,
    label, .stMarkdown p {
        color: #1e1e1e !important;
    }
    div[data-baseweb="select"] > div,
    div[data-baseweb="input"] > div {
        background-color: #ffffff !important;
        color: #111827 !important;
        border: 1px solid #bdbdbd !important;
        border-radius: 3px !important;
    }

    /* Pestañas estilo QGIS */
    button[data-baseweb="tab"] {
        background-color: #e6e6e6 !important;
        color: #1e1e1e !important;
        border: 1px solid #c4c4c4 !important;
        border-bottom: none !important;
        border-radius: 4px 4px 0 0 !important;
        padding: 5px 12px !important;
        font-weight: 600 !important;
        font-size: 12px !important;
    }
    button[data-baseweb="tab"][aria-selected="true"] {
        background-color: #ffffff !important;
        color: #0b4f8a !important;
        border-top: 2px solid #0d6efd !important;
    }

    /* Botones estilo escritorio QGIS */
    div.stButton > button[kind="secondary"] {
        background-color: #f8f9fa !important;
        color: #1e1e1e !important;
        border: 1px solid #c8c8c8 !important;
        border-radius: 3px !important;
        padding: 4px 8px !important;
        font-size: 12px !important;
        font-weight: 600 !important;
    }
    div.stButton > button[kind="secondary"]:hover {
        background-color: #e2ecf8 !important;
        border: 1px solid #2b7de9 !important;
        color: #0b4f8a !important;
    }
    div.stButton > button[kind="primary"] {
        background-color: #0d6efd !important;
        color: #ffffff !important;
        border: 1px solid #0a58ca !important;
        border-radius: 3px !important;
        padding: 4px 10px !important;
        font-size: 12px !important;
        font-weight: 700 !important;
    }

    /* Paneles acoplables QGIS */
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
        padding: 8px;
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
    </style>
    """,
    unsafe_allow_html=True,
)

# --- SINCRONIZACIÓN CON GITHUB ---
GH_TOKEN = st.secrets.get("GITHUB_TOKEN", "").strip()
GH_REPO = st.secrets.get("GITHUB_REPO", "andruxporras170-tech/agropalma-pro").strip()
ARCHIVO_NUBE = "base_datos_conteo_agropalma.json"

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
    body = {"message": f"Conteo AgroPalma {payload['actualizado']}", "content": b64}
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

# --- LOGO OFICIAL (logo.jpeg EN REPOSITORIO) ---
def obtener_ruta_logo():
    for nombre in ["logo.jpeg", "logo.jpg", "logo_agropalma.png", "logo.png"]:
        if os.path.exists(nombre):
            return nombre
    return None

# --- LECTURA DE POLÍGONOS KML / GEOJSON (ÁREA EN REGVEN UTM 19N - EPSG:2202) ---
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

# --- CALIBRACIÓN DE MALLA CON 4 PUNTOS ANCLA EN EPSG:2202 ---
def calibrar_con_4_anclas(anclas_latlon, dist_base=9.0, ang_base=11.5):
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

# --- MOTOR DE MALLA TRIANGULAR AL TRESBOLILLO Y DETECCIÓN IA (EPSG:2202) ---
def generar_malla_tresbolillo(geom_poly, lote_nombre, dist_m=9.0, angulo_deg=11.5, ancla_latlon=None):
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

def conteo_ia_con_fallas(geom_poly, lote_nombre, dist_m=9.0, angulo_deg=11.5, sensibilidad=0.45, ancla_latlon=None):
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

    gdf_nodos = gpd.GeoDataFrame(
        geometry=[Point(n["lon"], n["lat"]) for n in nodos], crs="EPSG:4326"
    ).to_crs(epsg=2202)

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
    st.session_state.dist_calibrada = 9.0
    st.session_state.ang_calibrado = 11.5
    st.session_state.init_ok = True

if "ver_nodos" not in st.session_state:
    st.session_state.ver_nodos = True
if "solo_fallas" not in st.session_state:
    st.session_state.solo_fallas = False
if "ver_malla" not in st.session_state:
    st.session_state.ver_malla = True
if "ver_etiquetas" not in st.session_state:
    st.session_state.ver_etiquetas = False
if "ver_tabla_atributos" not in st.session_state:
    st.session_state.ver_tabla_atributos = False

# --- 1. ENCABEZADO CON LOGO OFICIAL (logo.jpeg) ---
head_logo, head_info = st.columns([1.4, 3.6])
with head_logo:
    c_img, c_txt = st.columns([0.85, 2.35])
    ruta_logo = obtener_ruta_logo()
    with c_img:
        if ruta_logo:
            st.image(ruta_logo, width=52)
        else:
            st.markdown("<div style='font-size:30px; text-align:center;'>🌴</div>", unsafe_allow_html=True)
    with c_txt:
        st.markdown(
            "<div style='font-size:11px; line-height:1.2; color:#0b4f8a; padding-top:4px;'>"
            "<b>ING. ANDRUX PORRAS</b><br>"
            "<span style='color:#334155;'>Sanidad Vegetal & Precisión GIS</span><br>"
            "<span style='color:#64748b; font-size:10px;'>REGVEN 19N · EPSG:2202</span></div>",
            unsafe_allow_html=True,
        )

with head_info:
    st.markdown(
        "<div style='text-align:right; padding-top:10px; color:#0b4f8a; font-size:13px; font-weight:700;'>"
        "*AgroPalma Pro — QGIS Desktop (REGVEN UTM Zona 19N · EPSG:2202)</div>",
        unsafe_allow_html=True,
    )

# Contexto activo
lotes_disponibles = list(st.session_state.lotes_kml.keys()) or sorted(list(set(p["lote"] for p in st.session_state.palmas)))
lote_act = st.session_state.get("combo_lote_activo", lotes_disponibles[0] if lotes_disponibles else "Sin Lote")
if lotes_disponibles and lote_act not in lotes_disponibles:
    lote_act = lotes_disponibles[0]
palmas_lote = [p for p in st.session_state.palmas if p["lote"] == lote_act]

# --- 2. PESTAÑAS NATIVAS INSTANTÁNEAS ESTILO QGIS ---
tab_malla_ia, tab_capa, tab_edit, tab_ver, tab_proy = st.tabs([
    "🕸️ Malla 4 Anclas & IA (Principal)",
    "🗂️ Capa (Cargar KML / QGIS)",
    "✏️ Edición Manual",
    "👁️ Ver & Simbología",
    "📁 Proyecto & Exportar",
])

# PESTAÑA 1: MALLA CON 4 ANCLAS + CONTEO IA
with tab_malla_ia:
    st.markdown('<div class="qgis-dock-body">', unsafe_allow_html=True)
    m1, m2, m3, m4, m5 = st.columns([1.5, 1.3, 0.9, 0.9, 1.2])

    with m1:
        st.markdown(f"**🎯 Anclas de Esquina: `{len(st.session_state.anclas_4)}/4`**")
        if st.session_state.nuevo_punto is not None:
            lat_c, lon_c = st.session_state.nuevo_punto
            pt_u = gpd.GeoSeries([Point(lon_c, lat_c)], crs="EPSG:4326").to_crs(epsg=2202).iloc[0]
            st.caption(f"Mira lista: `E:{pt_u.x:.1f} N:{pt_u.y:.1f}`")
            if len(st.session_state.anclas_4) < 4:
                if st.button(f"➕ Fijar Ancla #{len(st.session_state.anclas_4) + 1}", type="primary", use_container_width=True):
                    st.session_state.anclas_4.append(tuple(st.session_state.nuevo_punto))
                    st.session_state.nuevo_punto = None
                    st.rerun()
        else:
            st.caption("Haz clic en un cogollo del mapa para activar la mira.")

    with m2:
        st.markdown("**📐 Calibración y Limpieza**")
        if st.session_state.anclas_4:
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
            if st.button("🧹 Limpiar Anclas", use_container_width=True):
                st.session_state.anclas_4 = []
                st.rerun()
        else:
            st.caption("Marca al menos 2 anclas para auto-calibrar distancia y ángulo.")

    with m3:
        dist_m = st.slider("Distancia (m):", 7.5, 10.5, float(st.session_state.dist_calibrada), 0.05)
        st.session_state.dist_calibrada = dist_m

    with m4:
        ang_m = st.slider("Ángulo (°):", -45.0, 45.0, float(st.session_state.ang_calibrado), 0.1)
        st.session_state.ang_calibrado = ang_m

    with m5:
        sens_ia = st.slider("Sensibilidad IA:", 0.15, 0.90, 0.45, 0.02)
        ancla_activa = (
            st.session_state.anclas_4[0]
            if st.session_state.anclas_4
            else ((palmas_lote[0]["lat"], palmas_lote[0]["lon"]) if palmas_lote else None)
        )
        if st.button("🚀 Conteo IA + Fallas", type="primary", use_container_width=True):
            if lote_act in st.session_state.lotes_kml:
                geom_p = gpd.read_file(st.session_state.lotes_kml[lote_act]["geojson"]).geometry.iloc[0]
                with st.spinner("Detectando cogollos y fallas en EPSG:2202..."):
                    res = conteo_ia_con_fallas(geom_p, lote_act, dist_m, ang_m, sens_ia, ancla_activa)
                    st.session_state.palmas = [p for p in st.session_state.palmas if p["lote"] != lote_act] + res
                    st.rerun()
        if st.button("📐 Solo Malla Vacía", use_container_width=True):
            if lote_act in st.session_state.lotes_kml:
                geom_p = gpd.read_file(st.session_state.lotes_kml[lote_act]["geojson"]).geometry.iloc[0]
                res = generar_malla_tresbolillo(geom_p, lote_act, dist_m, ang_m, ancla_activa)
                st.session_state.palmas = [p for p in st.session_state.palmas if p["lote"] != lote_act] + res
                st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)

# PESTAÑA 2: CAPA (CARGAR KML O GEOJSON)
with tab_capa:
    st.markdown('<div class="qgis-dock-body">', unsafe_allow_html=True)
    c1, c2, c3 = st.columns([1.4, 1.4, 1.0])
    with c1:
        up_poly = st.file_uploader("1. Polígono del lote (.kml / .geojson)", type=["kml", "geojson", "json"], key="up_poly")
        if up_poly and st.button("📥 Cargar Polígono", type="primary", use_container_width=True):
            txt = up_poly.getvalue().decode("utf-8", errors="ignore")
            nom_base = os.path.splitext(up_poly.name)[0]
            gdf_p = leer_poligonos(txt, nom_base)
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
                st.success(f"✅ {len(gdf_p)} lote(s) cargados.")
                st.rerun()
            else:
                st.error("No se encontraron polígonos válidos.")

    with c2:
        up_pts = st.file_uploader("2. Importar puntos de QGIS (.geojson)", type=["geojson", "json"], key="up_pts")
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
                        "lat": round(float(r_wgs.geometry.y), 7),
                        "lon": round(float(r_wgs.geometry.x), 7),
                        "este_x": round(float(r_utm.geometry.x), 3),
                        "norte_y": round(float(r_utm.geometry.y), 3),
                    }
                )
            st.session_state.palmas.extend(nuevas_q)
            st.success(f"✅ {len(nuevas_q)} puntos importados.")
            st.rerun()

    with c3:
        st.markdown("**🧹 Gestión de Capas**")
        if st.button("Borrar Palmas del Lote", use_container_width=True):
            st.session_state.palmas = [p for p in st.session_state.palmas if p["lote"] != lote_act]
            st.rerun()
        if st.button("Eliminar Lote Activo", use_container_width=True):
            if lote_act in st.session_state.lotes_kml:
                del st.session_state.lotes_kml[lote_act]
                st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)

# PESTAÑA 3: EDICIÓN MANUAL
with tab_edit:
    st.markdown('<div class="qgis-dock-body">', unsafe_allow_html=True)
    if st.session_state.idx_seleccionado is not None and 0 <= st.session_state.idx_seleccionado < len(st.session_state.palmas):
        p_sel = st.session_state.palmas[st.session_state.idx_seleccionado]
        st.info(f"Palma seleccionada: **{p_sel['id']}** (Estado actual: **{p_sel['estado']}**)")
        c_e1, c_e2, c_e3, c_e4 = st.columns(4)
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
        with c_e4:
            if st.button("🗑️ Eliminar punto", use_container_width=True):
                st.session_state.palmas.pop(st.session_state.idx_seleccionado)
                st.session_state.idx_seleccionado = None
                st.rerun()

    elif st.session_state.nuevo_punto is not None:
        lat_n, lon_n = st.session_state.nuevo_punto
        pt_utm_n = gpd.GeoSeries([Point(lon_n, lat_n)], crs="EPSG:4326").to_crs(epsg=2202).iloc[0]
        st.success(f"➕ Nuevo punto REGVEN 19N: E {pt_utm_n.x:.2f} m, N {pt_utm_n.y:.2f} m")
        ce1, ce2, ce3, ce4 = st.columns([1, 1, 1.2, 1.2])
        lin_in = ce1.number_input("Línea:", min_value=1, value=1)
        num_in = ce2.number_input("Palma #:", min_value=1, value=len(palmas_lote) + 1)
        est_in = ce3.selectbox("Estado:", ["Sana", "Falla", "Resiembra"])
        with ce4:
            st.write("")
            if st.button("Guardar Punto", type="primary", use_container_width=True):
                st.session_state.palmas.append(
                    {
                        "id": f"L{lin_in}-P{num_in}",
                        "lote": lote_act,
                        "linea": int(lin_in),
                        "palma": int(num_in),
                        "estado": est_in,
                        "origen": "Manual",
                        "lat": round(lat_n, 7),
                        "lon": round(lon_n, 7),
                        "este_x": round(float(pt_utm_n.x), 3),
                        "norte_y": round(float(pt_utm_n.y), 3),
                    }
                )
                st.session_state.nuevo_punto = None
                st.rerun()
    else:
        st.write("👆 Toca una palma en el mapa para cambiar su estado o toca un claro para agregar una.")
    st.markdown("</div>", unsafe_allow_html=True)

# PESTAÑA 4: VER & SIMBOLOGÍA
with tab_ver:
    st.markdown('<div class="qgis-dock-body">', unsafe_allow_html=True)
    v1, v2, v3, v4, v5 = st.columns(5)
    st.session_state.ver_nodos = v1.checkbox("🟢 Puntos sobre cogollos", value=st.session_state.ver_nodos)
    st.session_state.solo_fallas = v2.checkbox("🔴 Solo fallas ('malas')", value=st.session_state.solo_fallas)
    st.session_state.ver_malla = v3.checkbox("🕸️ Malla triangular", value=st.session_state.ver_malla)
    st.session_state.ver_etiquetas = v4.checkbox("🏷️ Etiquetas L-P", value=st.session_state.ver_etiquetas)
    st.session_state.ver_tabla_atributos = v5.checkbox("📋 Tabla de Atributos", value=st.session_state.ver_tabla_atributos)
    st.markdown("</div>", unsafe_allow_html=True)

# PESTAÑA 5: PROYECTO & EXPORTAR
with tab_proy:
    st.markdown('<div class="qgis-dock-body">', unsafe_allow_html=True)
    p1, p2, p3, p4 = st.columns(4)
    if p1.button("🆕 Nuevo Proyecto", use_container_width=True):
        st.session_state.lotes_kml = {}
        st.session_state.palmas = []
        st.session_state.anclas_4 = []
        st.rerun()
    if p2.button("☁️ Guardar en Nube GitHub", type="primary", use_container_width=True):
        if guardar_nube():
            st.success(f"✅ Guardado ({st.session_state.ultima_sync})")
    if palmas_lote:
        df_out = pd.DataFrame(palmas_lote)
        gdf_utm_exp = gpd.GeoDataFrame(
            df_out, geometry=[Point(xy) for xy in zip(df_out["lon"], df_out["lat"])], crs="EPSG:4326"
        ).to_crs(epsg=2202)
        gdf_utm_exp["Este_X"] = gdf_utm_exp.geometry.x.round(3)
        gdf_utm_exp["Norte_Y"] = gdf_utm_exp.geometry.y.round(3)

        p3.download_button(
            "🗺️ Descargar GeoJSON (EPSG:2202)",
            gdf_utm_exp.to_json().encode("utf-8"),
            f"{lote_act}_REGVEN_19N.geojson",
            use_container_width=True,
        )
        p4.download_button(
            "📊 Descargar CSV (Este/Norte)",
            gdf_utm_exp.drop(columns="geometry").to_csv(index=False).encode("utf-8"),
            f"{lote_act}_conteo_REGVEN19N.csv",
            use_container_width=True,
        )
    else:
        p3.caption("Genera palmas para exportar GeoJSON")
        p4.caption("Genera palmas para exportar CSV")
    st.markdown("</div>", unsafe_allow_html=True)

# --- 3. DISTRIBUCIÓN PRINCIPAL QGIS: PANEL IZQUIERDO (CAPAS + ESTADÍSTICAS) + LIENZO ---
col_docks, col_canvas = st.columns([1.05, 2.95])

with col_docks:
    st.markdown('<div class="qgis-dock-header">🗂️ Capas del Proyecto</div>', unsafe_allow_html=True)
    st.markdown('<div class="qgis-dock-body">', unsafe_allow_html=True)

    if lotes_disponibles:
        lote_act = st.selectbox("Lote activo:", lotes_disponibles, key="combo_lote_activo")
    else:
        lote_act = "Sin Lote"
        st.info("Sube un KML en la pestaña **🗂️ Capa**.")

    palmas_lote = [p for p in st.session_state.palmas if p["lote"] == lote_act]

    chk1, chk2 = st.columns(2)
    ver_poligonos = chk1.checkbox("☑️ Lotes KML", value=True)
    mostrar_todos_lotes = chk2.checkbox("☑️ Todos lotes", value=True)
    st.markdown("</div>", unsafe_allow_html=True)

    # Estadísticas en tiempo real
    sanas = len([p for p in palmas_lote if p["estado"] == "Sana"])
    resiembras = len([p for p in palmas_lote if p["estado"] == "Resiembra"])
    fallas = len([p for p in palmas_lote if p["estado"] == "Falla"])
    total_pos = len(palmas_lote)
    pct_falla = round((fallas / total_pos) * 100, 1) if total_pos > 0 else 0.0

    info_lote = st.session_state.lotes_kml.get(lote_act, {})
    ha_act = info_lote.get("ha", round(total_pos / 143.0, 2))
    perim_act = info_lote.get("perimetro_m", 0.0)
    densidad = round((sanas + resiembras) / ha_act, 1) if ha_act > 0 else 0.0

    st.markdown(f'<div class="qgis-dock-header">Σ Estadísticas · {lote_act}</div>', unsafe_allow_html=True)
    st.markdown(
        f"""
        <div class="qgis-dock-body" style="padding:0;">
            <table class="qgis-stats-table">
                <thead>
                    <tr><th>Parámetro</th><th>Valor</th></tr>
                </thead>
                <tbody>
                    <tr><td>Área (EPSG:2202)</td><td><b>{ha_act} ha</b></td></tr>
                    <tr><td>Perímetro</td><td>{perim_act} m</td></tr>
                    <tr><td>Posiciones Malla</td><td>{total_pos:,}</td></tr>
                    <tr><td>Palmas Activas</td><td><b style="color:#15803d;">{sanas + resiembras:,}</b> ({densidad} p/ha)</td></tr>
                    <tr><td>Fallas / Malas</td><td><b style="color:#dc2626;">{fallas:,} ({pct_falla}%)</b></td></tr>
                    <tr><td>Resiembras</td><td><b style="color:#ca8a04;">{resiembras:,}</b></td></tr>
                </tbody>
            </table>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if palmas_lote:
        df_fallas = pd.DataFrame(palmas_lote)
        df_fallas = df_fallas[df_fallas["estado"] == "Falla"].groupby("linea").size().reset_index(name="Fallas")
        if not df_fallas.empty:
            st.markdown('<div class="qgis-dock-header">⚠️ Fallas por Línea</div>', unsafe_allow_html=True)
            st.dataframe(df_fallas, hide_index=True, use_container_width=True, height=160)

# --- 4. LIENZO CENTRAL DEL MAPA (CLIC DIRECTO SIN BLOQUEOS DEL POLÍGONO) ---
with col_canvas:
    if lote_act in st.session_state.lotes_kml:
        centro = [st.session_state.lotes_kml[lote_act]["lat"], st.session_state.lotes_kml[lote_act]["lon"]]
    elif palmas_lote:
        centro = [palmas_lote[0]["lat"], palmas_lote[0]["lon"]]
    else:
        centro = [8.9115, -71.6512]

    utm_x_ref = info_lote.get("utm_x", 237011.0)
    utm_y_ref = info_lote.get("utm_y", 994445.0)

    m = folium.Map(location=centro, zoom_start=18, max_zoom=21, tiles=None)
    host_sat = "mt1." + "google.com"
    folium.TileLayer(
        tiles=f"https://{host_sat}/vt/lyrs=s&x={{x}}&y={{y}}&z={{z}}",
        attr="Google Satellite",
        max_zoom=21,
        max_native_zoom=18,
    ).add_to(m)

    LocateControl(auto_start=False, flyTo=True, strings={"title": "Centrar en GPS"}).add_to(m)

    if ver_poligonos and st.session_state.lotes_kml:
        lotes_a_dibujar = st.session_state.lotes_kml.items() if mostrar_todos_lotes else [(lote_act, info_lote)]
        for nom_l, datos_l in lotes_a_dibujar:
            if not datos_l:
                continue
            es_activo = (nom_l == lote_act)
            geo_layer = folium.GeoJson(
                datos_l["geojson"],
                interactive=False,
                style_function=lambda _, act=es_activo: {
                    "color": "#ff1e1e" if act else "#b91c1c",
                    "weight": 2.6 if act else 1.5,
                    "fillColor": "#ff1e1e",
                    "fillOpacity": 0.03 if act else 0.0,
                },
            ).add_to(m)
            if es_activo and not st.session_state.anclas_4 and st.session_state.nuevo_punto is None:
                m.fit_bounds(geo_layer.get_bounds())

    if st.session_state.ver_malla and 3 <= len(palmas_lote) <= 2500:
        for p1, p2, _ in construir_segmentos_malla(palmas_lote, max_m=12.5):
            folium.PolyLine([p1, p2], color="#38bdf8", weight=1, opacity=0.45, interactive=False).add_to(m)

    if st.session_state.ver_nodos and palmas_lote:
        for p in palmas_lote:
            if st.session_state.solo_fallas and p["estado"] != "Falla":
                continue
            col_p = {"Sana": "#00e676", "Falla": "#ff1744", "Resiembra": "#facc15"}.get(p["estado"], "#00e676")
            folium.CircleMarker(
                location=[p["lat"], p["lon"]],
                radius=4.5,
                color="#111111",
                weight=0.8,
                fill=True,
                fill_color=col_p,
                fill_opacity=0.95,
                tooltip=f"{p['id']} · {p['estado']}",
            ).add_to(m)
            if st.session_state.ver_etiquetas:
                folium.Marker(
                    location=[p["lat"], p["lon"]],
                    icon=folium.DivIcon(
                        html=f"<div style='font-size:9px; color:#fff; text-shadow:1px 1px 2px #000;'>{p['id']}</div>"
                    ),
                ).add_to(m)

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
        folium.CircleMarker(location=[nlat, nlon], radius=11, color="#facc15", weight=2, fill=False, interactive=False).add_to(m)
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

    res_mapa = st_folium(m, height=640, use_container_width=True, key="qgis_map_canvas")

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

# --- 5. TABLA DE ATRIBUTOS OPCIONAL (DESDE PESTAÑA VER) ---
if st.session_state.ver_tabla_atributos and palmas_lote:
    st.markdown(f'<div class="qgis-dock-header">📋 Tabla de Atributos — {lote_act} (Total: {len(palmas_lote)} objetos)</div>', unsafe_allow_html=True)
    st.dataframe(pd.DataFrame(palmas_lote), use_container_width=True, height=220)

# --- 6. BARRA DE ESTADO INFERIOR QGIS ---
if st.session_state.nuevo_punto is not None:
    pt_st = gpd.GeoSeries([Point(st.session_state.nuevo_punto[1], st.session_state.nuevo_punto[0])], crs="EPSG:4326").to_crs(epsg=2202).iloc[0]
    coord_texto = f"{pt_st.x:.1f}  {pt_st.y:.1f}"
else:
    coord_texto = f"{utm_x_ref:.1f}  {utm_y_ref:.1f}"

st.markdown(
    f"""
    <div class="qgis-statusbar">
        <span>🔍 Ing. Andrux Porras · <b>{lote_act}</b></span>
        <span>Coordenada <span class="qgis-status-box">{coord_texto}</span></span>
        <span>Escala <span class="qgis-status-box">1:2,257</span></span>
        <span>Amplificador <span class="qgis-status-box">100%</span></span>
        <span>Rotación <span class="qgis-status-box">0,0 °</span></span>
        <span>☑️ Representar</span>
        <span class="qgis-epsg-badge">🌐 EPSG:2202</span>
    </div>
    """,
    unsafe_allow_html=True,
)
