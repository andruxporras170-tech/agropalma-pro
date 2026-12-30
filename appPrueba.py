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
from PIL import Image, ImageDraw
import requests
from scipy.spatial import Delaunay
from shapely.geometry import Point, Polygon
from skimage.feature import peak_local_max
from skimage.filters import gaussian
import streamlit as st
from streamlit_folium import st_folium

try:
    from fpdf import FPDF
    FPDF_DISPONIBLE = True
except Exception:
    FPDF_DISPONIBLE = False

st.set_page_config(
    page_title="*AgroPalma Pro — Ing. Andrux Porras · QGIS REGVEN 19N",
    page_icon="🌴",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# --- LOGO OFICIAL COMO FONDO MARCA DE AGUA EN TODOS LOS TABLEROS ---
def obtener_ruta_logo():
    for nombre in ["logo.jpeg", "logo.jpg", "logo_agropalma.png", "logo.png"]:
        if os.path.exists(nombre):
            return nombre
    return None

def obtener_logo_base64():
    ruta = obtener_ruta_logo()
    if ruta:
        with open(ruta, "rb") as f:
            return base64.b64encode(f.read()).decode("utf-8")
    return ""

_logo_b64 = obtener_logo_base64()
_fondo_css = (
    f"""
    background-image: linear-gradient(rgba(236, 240, 245, 0.88), rgba(236, 240, 245, 0.88)),
                      url("data:image/jpeg;base64,{_logo_b64}") !important;
    background-repeat: no-repeat !important;
    background-position: center center !important;
    background-size: 480px auto !important;
    background-attachment: fixed !important;
    """
    if _logo_b64
    else "background-color: #ecf0f5 !important;"
)

_fondo_tablero_css = (
    f"""
    background-color: #ffffff !important;
    background-image: linear-gradient(rgba(255, 255, 255, 0.87), rgba(255, 255, 255, 0.87)),
                      url("data:image/jpeg;base64,{_logo_b64}") !important;
    background-repeat: no-repeat !important;
    background-position: center center !important;
    background-size: 200px auto !important;
    """
    if _logo_b64
    else "background-color: #ffffff !important;"
)

st.markdown(
    f"""
    <style>
    html, body, .stApp, [data-testid="stAppViewContainer"] {{
        {_fondo_css}
        color: #111827 !important;
        font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
        font-size: 11.5px;
    }}
    header[data-testid="stHeader"] {{ background: transparent !important; height: 0px; }}
    .block-container {{ padding: 0.25rem 0.5rem 0.2rem 0.5rem; max-width: 100%; }}

    /* Cursor de cruz milimétrica QGIS sobre el mapa */
    .folium-map, .leaflet-container, .leaflet-grab {{
        cursor: crosshair !important;
    }}

    /* Forzar contraste legible en todos los textos, sliders y etiquetas */
    label, label p, .stMarkdown p, [data-testid="stWidgetLabel"] p,
    [data-testid="stSlider"] label, [data-testid="stCheckbox"] label p {{
        color: #111827 !important;
        font-weight: 600 !important;
        font-size: 11.5px !important;
    }}

    [data-testid="stFileUploader"] section {{
        background-color: rgba(255, 255, 255, 0.95) !important;
        border: 1px dashed #9ca3af !important;
        color: #1f2937 !important;
        padding: 4px !important;
    }}
    div[data-baseweb="select"] > div,
    div[data-baseweb="input"] > div {{
        background-color: #ffffff !important;
        color: #111827 !important;
        border: 1px solid #bdbdbd !important;
        border-radius: 3px !important;
        min-height: 28px !important;
    }}

    /* Botones y desplegables superiores estilo escritorio QGIS */
    div.stButton > button[kind="secondary"],
    div[data-testid="stPopover"] > button {{
        background-color: #ffffff !important;
        color: #111827 !important;
        border: 1px solid #b8c0cc !important;
        border-radius: 3px !important;
        padding: 3px 8px !important;
        font-size: 11.5px !important;
        font-weight: 700 !important;
        min-height: 28px !important;
    }}
    div[data-testid="stPopover"] > button p {{
        color: #111827 !important;
        font-weight: 700 !important;
    }}
    div.stButton > button[kind="secondary"]:hover,
    div[data-testid="stPopover"] > button:hover {{
        background-color: #e2ecf8 !important;
        border: 1px solid #2b7de9 !important;
        color: #0b4f8a !important;
    }}
    div.stButton > button[kind="primary"] {{
        background-color: #0d6efd !important;
        color: #ffffff !important;
        border: 1px solid #0a58ca !important;
        border-radius: 3px !important;
        padding: 3px 8px !important;
        font-size: 11.5px !important;
        font-weight: 700 !important;
        min-height: 28px !important;
    }}
    div.stButton > button[kind="primary"] p {{
        color: #ffffff !important;
    }}

    /* Expanders laterales con marca de agua completa y sin bordes negros */
    div[data-testid="stExpander"],
    div[data-testid="stExpander"] > details,
    div[data-testid="stExpanderDetails"] {{
        {_fondo_tablero_css}
        border-color: #bcbcbc !important;
        border-radius: 2px !important;
        margin-bottom: 4px !important;
    }}
    div[data-testid="stExpander"] summary {{
        background: linear-gradient(180deg, #e8e8e8 0%, #dcdcdc 100%) !important;
        padding: 3px 8px !important;
        font-weight: 700 !important;
        color: #111827 !important;
    }}
    div[data-testid="stExpander"] summary p {{
        color: #111827 !important;
        font-weight: 700 !important;
    }}

    /* Tabla de Estadísticas transparente para dejar ver el logo detrás */
    .qgis-stats-table {{
        width: 100%;
        border-collapse: collapse;
        font-size: 11px;
        background: transparent;
    }}
    .qgis-stats-table td {{
        background-color: rgba(255, 255, 255, 0.72);
        border: 1px solid #d4d4d4;
        padding: 2px 5px;
        color: #111827;
    }}

    /* Barra de estado inferior QGIS */
    .qgis-statusbar {{
        background-color: rgba(240, 240, 240, 0.95);
        border: 1px solid #c4c4c4;
        padding: 3px 10px;
        margin-top: 2px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        font-size: 11px;
        color: #111827;
    }}
    .qgis-status-box {{
        background-color: #ffffff;
        border: 1px solid #b8b8b8;
        padding: 1px 6px;
        font-family: 'Consolas', monospace;
        font-size: 11px;
        color: #111827;
    }}
    .qgis-epsg-badge {{
        background-color: #e4eef8;
        border: 1px solid #8eb4d9;
        padding: 1px 6px;
        font-weight: 700;
        color: #0b4f8a;
    }}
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

# --- EXPORTACIÓN DE MAPA CON LEYENDA Y LOGO EN PDF ---
def generar_pdf_mapa_qgis(lote_nombre, info_lote, palmas_lista):
    if not FPDF_DISPONIBLE:
        return b""
    geom_wgs = gpd.read_file(BytesIO(info_lote["geojson"].encode("utf-8"))).geometry.iloc[0]
    minx, miny, maxx, maxy = geom_wgs.bounds
    pad_x = (maxx - minx) * 0.15
    pad_y = (maxy - miny) * 0.15
    b_minx, b_miny, b_maxx, b_maxy = minx - pad_x, miny - pad_y, maxx + pad_x, maxy + pad_y

    zoom = 18
    x_min, y_max = _deg2num(b_miny, b_minx, zoom)
    x_max, y_min = _deg2num(b_maxy, b_maxx, zoom)
    if (x_max - x_min + 1) * (y_max - y_min + 1) > 49:
        zoom = 17
        x_min, y_max = _deg2num(b_miny, b_minx, zoom)
        x_max, y_min = _deg2num(b_maxy, b_maxx, zoom)

    cols, rows = x_max - x_min + 1, y_max - y_min + 1
    lienzo = Image.new("RGB", (cols * 256, rows * 256), (25, 35, 30))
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

    lat_n, lon_w = _num2deg(x_min, y_min, zoom)
    lat_s, lon_e = _num2deg(x_max + 1, y_max + 1, zoom)
    w_img, h_img = lienzo.size

    def wgs_a_px(lon, lat):
        px = ((lon - lon_w) / (lon_e - lon_w)) * w_img
        py = ((lat_n - lat) / (lat_n - lat_s)) * h_img
        return px, py

    draw = ImageDraw.Draw(lienzo)
    polis = [geom_wgs] if geom_wgs.geom_type == "Polygon" else list(geom_wgs.geoms)
    for poly in polis:
        pts_px = [wgs_a_px(x, y) for x, y in poly.exterior.coords]
        draw.line(pts_px, fill=(255, 30, 30), width=5)

    radio_pt = max(4, int(w_img / 260))
    for p in palmas_lista:
        px, py = wgs_a_px(p["lon"], p["lat"])
        color_rgb = {"Sana": (0, 230, 118), "Falla": (255, 23, 68), "Resiembra": (250, 204, 21)}.get(
            p["estado"], (0, 230, 118)
        )
        draw.ellipse(
            [px - radio_pt, py - radio_pt, px + radio_pt, py + radio_pt],
            fill=color_rgb,
            outline=(15, 15, 15),
            width=1,
        )

    x0, y1 = wgs_a_px(b_minx, b_miny)
    x1, y0 = wgs_a_px(b_maxx, b_maxy)
    crop_box = (max(0, int(x0)), max(0, int(y0)), min(w_img, int(x1)), min(h_img, int(y1)))
    mapa_recortado = lienzo.crop(crop_box)

    tmp_mapa = os.path.join(tempfile.gettempdir(), "qgis_mapa_export.jpg")
    mapa_recortado.save(tmp_mapa, format="JPEG", quality=92)

    pdf = FPDF(orientation="L", unit="mm", format="Letter")
    pdf.set_auto_page_break(auto=False)
    pdf.add_page()

    pdf.set_draw_color(40, 40, 40)
    pdf.set_line_width(0.6)
    pdf.rect(8, 8, 263, 200)

    ruta_logo = obtener_ruta_logo()
    if ruta_logo:
        pdf.image(ruta_logo, x=11, y=10, w=20)

    pdf.set_xy(34, 11)
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_text_color(11, 79, 138)
    pdf.cell(160, 6, "ING. ANDRUX PORRAS - AUDITORIA SATELITAL DE PALMA DE ACEITE", ln=True)

    pdf.set_x(34)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(60, 60, 60)
    fecha_hoy = datetime.now().strftime("%d/%m/%Y %H:%M")
    pdf.cell(160, 5, f"Lote: {lote_nombre} | Proyeccion: REGVEN UTM Zona 19N (EPSG:2202) | Fecha: {fecha_hoy}", ln=True)
    pdf.line(8, 31, 271, 31)

    pdf.rect(11, 34, 178, 170)
    pdf.image(tmp_mapa, x=11.5, y=34.5, w=177, h=169)

    pdf.set_fill_color(255, 255, 255)
    pdf.rect(177, 36, 10, 14, style="FD")
    pdf.set_xy(177, 37)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(0, 0, 0)
    pdf.cell(10, 5, "N", align="C", ln=True)
    pdf.set_x(177)
    pdf.cell(10, 5, "^", align="C")

    x_panel = 192
    w_panel = 76

    pdf.set_fill_color(242, 244, 248)
    pdf.rect(x_panel, 34, w_panel, 44, style="FD")
    pdf.set_xy(x_panel + 2, 35)
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_text_color(11, 79, 138)
    pdf.cell(w_panel - 4, 5, "LEYENDA CARTOGRAFICA", ln=True)

    sanas = len([p for p in palmas_lista if p["estado"] == "Sana"])
    fallas = len([p for p in palmas_lista if p["estado"] == "Falla"])
    resiembras = len([p for p in palmas_lista if p["estado"] == "Resiembra"])
    total_pos = len(palmas_lista)
    pct_falla = round((fallas / total_pos) * 100, 1) if total_pos > 0 else 0.0
    ha_act = info_lote.get("ha", round(total_pos / 143.0, 2))
    perim_act = info_lote.get("perimetro_m", 0.0)
    densidad = round((sanas + resiembras) / ha_act, 1) if ha_act > 0 else 0.0

    items_leyenda = [
        ((255, 30, 30), f"Poligono Lote {lote_nombre} ({ha_act} ha)"),
        ((0, 230, 118), f"Palma Sana ({sanas:,})"),
        ((255, 23, 68), f"Falla / Punto Vacio ({fallas:,})"),
        ((250, 204, 21), f"Resiembra ({resiembras:,})"),
    ]
    y_ley = 42
    for rgb, texto_ley in items_leyenda:
        pdf.set_fill_color(*rgb)
        pdf.rect(x_panel + 4, y_ley + 1, 4, 4, style="FD")
        pdf.set_xy(x_panel + 10, y_ley)
        pdf.set_font("Helvetica", "", 8.5)
        pdf.set_text_color(20, 20, 20)
        pdf.cell(w_panel - 12, 5.5, texto_ley)
        y_ley += 7.5

    pdf.set_fill_color(255, 255, 255)
    pdf.rect(x_panel, 81, w_panel, 50, style="FD")
    pdf.set_xy(x_panel + 2, 82)
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_text_color(11, 79, 138)
    pdf.cell(w_panel - 4, 5, "RESUMEN TECNICO (EPSG:2202)", ln=True)

    filas_stats = [
        ("Area Neta:", f"{ha_act} ha"),
        ("Perimetro:", f"{perim_act} m"),
        ("Posiciones Malla:", f"{total_pos:,}"),
        ("Palmas Activas:", f"{sanas + resiembras:,} ({densidad} p/ha)"),
        ("Porcentaje Falla:", f"{pct_falla} %"),
        ("Centroide UTM:", f"E {info_lote.get('utm_x', 0)} | N {info_lote.get('utm_y', 0)}"),
    ]
    y_st = 89
    for k_st, v_st in filas_stats:
        pdf.set_xy(x_panel + 3, y_st)
        pdf.set_font("Helvetica", "B", 8)
        pdf.set_text_color(60, 60, 60)
        pdf.cell(32, 5, k_st)
        pdf.set_font("Helvetica", "", 8)
        pdf.set_text_color(10, 10, 10)
        pdf.cell(40, 5, v_st)
        y_st += 6.2

    pdf.rect(x_panel, 134, w_panel, 70, style="FD")
    pdf.set_xy(x_panel + 2, 135)
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_text_color(185, 28, 28)
    pdf.cell(w_panel - 4, 5, "FALLAS DETECTADAS POR LINEA", ln=True)

    if palmas_lista:
        df_f = pd.DataFrame(palmas_lista)
        df_f = df_f[df_f["estado"] == "Falla"].groupby("linea").size().reset_index(name="Fallas")
        y_fl = 142
        pdf.set_font("Helvetica", "", 8)
        pdf.set_text_color(30, 30, 30)
        for _, row_f in df_f.head(11).iterrows():
            pdf.set_xy(x_panel + 4, y_fl)
            pdf.cell(w_panel - 8, 5, f"Linea {int(row_f['linea'])}: {int(row_f['Fallas'])} fallas")
            y_fl += 5.2

    return bytes(pdf.output())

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

# Contexto activo
lotes_disponibles = list(st.session_state.lotes_kml.keys()) or sorted(list(set(p["lote"] for p in st.session_state.palmas)))
lote_act = st.session_state.get("combo_lote_activo", lotes_disponibles[0] if lotes_disponibles else "Sin Lote")
if lotes_disponibles and lote_act not in lotes_disponibles:
    lote_act = lotes_disponibles[0]
palmas_lote = [p for p in st.session_state.palmas if p["lote"] == lote_act]

# --- 1. BARRA SUPERIOR COMPACTA (LOGO + MENÚS FLOTANTES POPOVER) ---
top_logo, top_m1, top_m2, top_m3, top_m4, top_title = st.columns([1.45, 0.85, 0.80, 0.80, 0.85, 1.25])

with top_logo:
    c_img, c_txt = st.columns([0.75, 2.25])
    ruta_logo = obtener_ruta_logo()
    with c_img:
        if ruta_logo:
            st.image(ruta_logo, width=42)
        else:
            st.markdown("🌴")
    with c_txt:
        st.markdown(
            "<div style='font-size:10.5px; line-height:1.15; color:#0b4f8a;'>"
            "<b>ING. ANDRUX PORRAS</b><br>"
            "<span style='color:#334155;'>Sanidad Vegetal & GIS</span></div>",
            unsafe_allow_html=True,
        )

# DESPLEGABLE SUPERIOR 1: PROYECTO & EXPORTAR (PDF + GEOJSON + CSV)
with top_m1:
    with st.popover("📁 Proyecto", use_container_width=True):
        if st.button("🆕 Nuevo Proyecto", use_container_width=True):
            st.session_state.lotes_kml = {}
            st.session_state.palmas = []
            st.session_state.anclas_4 = []
            st.rerun()
        if st.button("☁️ Guardar Nube GitHub", type="primary", use_container_width=True):
            if guardar_nube():
                st.success(f"✅ Guardado ({st.session_state.ultima_sync})")

        if lote_act in st.session_state.lotes_kml:
            if FPDF_DISPONIBLE:
                if st.button("🖨️ Preparar Plano PDF (QGIS)", use_container_width=True):
                    with st.spinner("Generando plano cartográfico PDF..."):
                        st.session_state["pdf_listo"] = generar_pdf_mapa_qgis(
                            lote_act, st.session_state.lotes_kml[lote_act], palmas_lote
                        )
                if st.session_state.get("pdf_listo"):
                    st.download_button(
                        "📥 Descargar Plano PDF",
                        data=st.session_state["pdf_listo"],
                        file_name=f"Plano_QGIS_{lote_act}_EPSG2202.pdf",
                        mime="application/pdf",
                        type="primary",
                        use_container_width=True,
                    )
            else:
                st.caption("Agrega `fpdf2` a requirements.txt para habilitar PDF.")

        if palmas_lote:
            df_out = pd.DataFrame(palmas_lote)
            gdf_utm_exp = gpd.GeoDataFrame(
                df_out, geometry=[Point(xy) for xy in zip(df_out["lon"], df_out["lat"])], crs="EPSG:4326"
            ).to_crs(epsg=2202)
            gdf_utm_exp["Este_X"] = gdf_utm_exp.geometry.x.round(3)
            gdf_utm_exp["Norte_Y"] = gdf_utm_exp.geometry.y.round(3)
            st.download_button(
                "🗺️ Exportar GeoJSON (2202)",
                gdf_utm_exp.to_json().encode("utf-8"),
                f"{lote_act}_REGVEN_19N.geojson",
                use_container_width=True,
            )
            st.download_button(
                "📊 Exportar CSV (Este/Norte)",
                gdf_utm_exp.drop(columns="geometry").to_csv(index=False).encode("utf-8"),
                f"{lote_act}_conteo_REGVEN19N.csv",
                use_container_width=True,
            )

# DESPLEGABLE SUPERIOR 2: CAPA
with top_m2:
    with st.popover("🗂️ Capa", use_container_width=True):
        up_poly = st.file_uploader("Polígono (.kml / .geojson)", type=["kml", "geojson", "json"], key="up_poly")
        if up_poly and st.button("📥 Cargar Polígono", type="primary", use_container_width=True):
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

        up_pts = st.file_uploader("Importar puntos QGIS (.geojson)", type=["geojson", "json"], key="up_pts")
        if up_pts and st.button("📥 Importar Puntos", use_container_width=True):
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
                nuevas_q.append({
                    "id": f"L{lin}-P{num}", "lote": lote_dest, "linea": lin, "palma": num,
                    "estado": est, "origen": "QGIS",
                    "lat": round(float(r_wgs.geometry.y), 7), "lon": round(float(r_wgs.geometry.x), 7),
                    "este_x": round(float(r_utm.geometry.x), 3), "norte_y": round(float(r_utm.geometry.y), 3),
                })
            st.session_state.palmas.extend(nuevas_q)
            st.rerun()

# DESPLEGABLE SUPERIOR 3: VER & SIMBOLOGÍA
with top_m3:
    with st.popover("👁️ Ver", use_container_width=True):
        st.session_state.ver_nodos = st.checkbox("🟢 Puntos sobre cogollos", value=st.session_state.ver_nodos)
        st.session_state.solo_fallas = st.checkbox("🔴 Solo fallas ('malas')", value=st.session_state.solo_fallas)
        st.session_state.ver_malla = st.checkbox("🕸️ Malla triangular", value=st.session_state.ver_malla)
        st.session_state.ver_etiquetas = st.checkbox("🏷️ Etiquetas L-P", value=st.session_state.ver_etiquetas)
        st.session_state.ver_tabla_atributos = st.checkbox("📋 Tabla de Atributos", value=st.session_state.ver_tabla_atributos)

# DESPLEGABLE SUPERIOR 4: VECTORIAL
with top_m4:
    with st.popover("📐 Vectorial", use_container_width=True):
        if st.button("🧹 Borrar Palmas del Lote", use_container_width=True):
            st.session_state.palmas = [p for p in st.session_state.palmas if p["lote"] != lote_act]
            st.rerun()
        if st.button("🗑️ Eliminar Lote Activo", use_container_width=True):
            if lote_act in st.session_state.lotes_kml:
                del st.session_state.lotes_kml[lote_act]
                st.rerun()

with top_title:
    st.markdown(
        "<div style='text-align:right; padding-top:4px; color:#0b4f8a; font-size:11.5px; font-weight:700;'>"
        "*AgroPalma Pro · EPSG:2202</div>",
        unsafe_allow_html=True,
    )

# --- 2. DISTRIBUCIÓN PRINCIPAL EN UNA SOLA PANTALLA ---
col_docks, col_canvas = st.columns([1.05, 2.95])

with col_docks:
    with st.expander("🗂️ Capas del Proyecto", expanded=True):
        if lotes_disponibles:
            lote_act = st.selectbox("Lote activo:", lotes_disponibles, key="combo_lote_activo")
        else:
            lote_act = "Sin Lote"
            st.info("Sube tu `.kml` en **🗂️ Capa** arriba.")

        palmas_lote = [p for p in st.session_state.palmas if p["lote"] == lote_act]
        chk1, chk2 = st.columns(2)
        ver_poligonos = chk1.checkbox("☑️ Lotes KML", value=True)
        mostrar_todos_lotes = chk2.checkbox("☑️ Todos lotes", value=True)

    with st.expander(f"🕸️ Malla 4 Anclas ({len(st.session_state.anclas_4)}/4) & IA", expanded=True):
        if st.session_state.nuevo_punto is not None and len(st.session_state.anclas_4) < 4:
            lat_c, lon_c = st.session_state.nuevo_punto
            pt_u = gpd.GeoSeries([Point(lon_c, lat_c)], crs="EPSG:4326").to_crs(epsg=2202).iloc[0]
            st.caption(f"🎯 Mira: `E:{pt_u.x:.1f} N:{pt_u.y:.1f}`")
            if st.button(f"➕ Fijar Ancla #{len(st.session_state.anclas_4) + 1}", type="primary", use_container_width=True):
                st.session_state.anclas_4.append(tuple(st.session_state.nuevo_punto))
                st.session_state.nuevo_punto = None
                st.rerun()
        else:
            st.caption("Haz clic en un cogollo del mapa para fijar ancla.")

        if st.session_state.anclas_4:
            ca1, ca2 = st.columns([2, 1])
            with ca1:
                if st.button("📌 Ajustar Malla", type="primary", use_container_width=True):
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
            with ca2:
                if st.button("🧹", help="Limpiar anclas", use_container_width=True):
                    st.session_state.anclas_4 = []
                    st.rerun()

        dist_m = st.slider("Distancia (m):", 7.5, 10.5, float(st.session_state.dist_calibrada), 0.05)
        ang_m = st.slider("Ángulo (°):", -45.0, 45.0, float(st.session_state.ang_calibrado), 0.1)
        sens_ia = st.slider("Sensibilidad IA:", 0.15, 0.90, 0.45, 0.02)
        st.session_state.dist_calibrada = dist_m
        st.session_state.ang_calibrado = ang_m

        ancla_activa = (
            st.session_state.anclas_4[0]
            if st.session_state.anclas_4
            else ((palmas_lote[0]["lat"], palmas_lote[0]["lon"]) if palmas_lote else None)
        )

        cb1, cb2 = st.columns(2)
        with cb1:
            if st.button("🚀 IA + Fallas", type="primary", use_container_width=True):
                if lote_act in st.session_state.lotes_kml:
                    geom_p = gpd.read_file(st.session_state.lotes_kml[lote_act]["geojson"]).geometry.iloc[0]
                    with st.spinner("Auditando en EPSG:2202..."):
                        res = conteo_ia_con_fallas(geom_p, lote_act, dist_m, ang_m, sens_ia, ancla_activa)
                        st.session_state.palmas = [p for p in st.session_state.palmas if p["lote"] != lote_act] + res
                        st.rerun()
        with cb2:
            if st.button("📐 Solo Malla", use_container_width=True):
                if lote_act in st.session_state.lotes_kml:
                    geom_p = gpd.read_file(st.session_state.lotes_kml[lote_act]["geojson"]).geometry.iloc[0]
                    res = generar_malla_tresbolillo(geom_p, lote_act, dist_m, ang_m, ancla_activa)
                    st.session_state.palmas = [p for p in st.session_state.palmas if p["lote"] != lote_act] + res
                    st.rerun()

    edit_abierto = (st.session_state.idx_seleccionado is not None) or (st.session_state.nuevo_punto is not None and len(palmas_lote) > 0)
    with st.expander("✏️ Edición Manual de Palmas", expanded=edit_abierto):
        if st.session_state.idx_seleccionado is not None and 0 <= st.session_state.idx_seleccionado < len(st.session_state.palmas):
            p_sel = st.session_state.palmas[st.session_state.idx_seleccionado]
            st.info(f"**{p_sel['id']}** ({p_sel['estado']})")
            ce1, ce2, ce3, ce4 = st.columns(4)
            if ce1.button("🟢", help="Sana", use_container_width=True):
                st.session_state.palmas[st.session_state.idx_seleccionado]["estado"] = "Sana"
                st.session_state.idx_seleccionado = None
                st.rerun()
            if ce2.button("🔴", help="Falla", use_container_width=True):
                st.session_state.palmas[st.session_state.idx_seleccionado]["estado"] = "Falla"
                st.session_state.idx_seleccionado = None
                st.rerun()
            if ce3.button("🟡", help="Resiembra", use_container_width=True):
                st.session_state.palmas[st.session_state.idx_seleccionado]["estado"] = "Resiembra"
                st.session_state.idx_seleccionado = None
                st.rerun()
            if ce4.button("🗑️", help="Eliminar", use_container_width=True):
                st.session_state.palmas.pop(st.session_state.idx_seleccionado)
                st.session_state.idx_seleccionado = None
                st.rerun()

        elif st.session_state.nuevo_punto is not None:
            lat_n, lon_n = st.session_state.nuevo_punto
            pt_utm_n = gpd.GeoSeries([Point(lon_n, lat_n)], crs="EPSG:4326").to_crs(epsg=2202).iloc[0]
            st.caption(f"➕ E:{pt_utm_n.x:.1f} N:{pt_utm_n.y:.1f}")
            ci1, ci2 = st.columns(2)
            lin_in = ci1.number_input("Línea:", min_value=1, value=1)
            num_in = ci2.number_input("Palma #:", min_value=1, value=len(palmas_lote) + 1)
            est_in = st.selectbox("Estado:", ["Sana", "Falla", "Resiembra"])
            if st.button("Guardar Punto", type="primary", use_container_width=True):
                st.session_state.palmas.append({
                    "id": f"L{lin_in}-P{num_in}", "lote": lote_act,
                    "linea": int(lin_in), "palma": int(num_in),
                    "estado": est_in, "origen": "Manual",
                    "lat": round(lat_n, 7), "lon": round(lon_n, 7),
                    "este_x": round(float(pt_utm_n.x), 3), "norte_y": round(float(pt_utm_n.y), 3),
                })
                st.session_state.nuevo_punto = None
                st.rerun()
        else:
            st.caption("Toca una palma o claro en el mapa para editar.")

    sanas = len([p for p in palmas_lote if p["estado"] == "Sana"])
    resiembras = len([p for p in palmas_lote if p["estado"] == "Resiembra"])
    fallas = len([p for p in palmas_lote if p["estado"] == "Falla"])
    total_pos = len(palmas_lote)
    pct_falla = round((fallas / total_pos) * 100, 1) if total_pos > 0 else 0.0

    info_lote = st.session_state.lotes_kml.get(lote_act, {})
    ha_act = info_lote.get("ha", round(total_pos / 143.0, 2))
    perim_act = info_lote.get("perimetro_m", 0.0)
    densidad = round((sanas + resiembras) / ha_act, 1) if ha_act > 0 else 0.0

    with st.expander(f"Σ Estadísticas · {lote_act}", expanded=True):
        tabla_html = (
            f'<table class="qgis-stats-table"><tbody>'
            f'<tr><td>Área (EPSG:2202)</td><td><b>{ha_act} ha</b> ({perim_act} m)</td></tr>'
            f'<tr><td>Posiciones Malla</td><td>{total_pos:,}</td></tr>'
            f'<tr><td>Palmas Activas</td><td><b style="color:#15803d;">{sanas + resiembras:,}</b> ({densidad} p/ha)</td></tr>'
            f'<tr><td>Fallas / Malas</td><td><b style="color:#dc2626;">{fallas:,} ({pct_falla}%)</b></td></tr>'
            f'<tr><td>Resiembras</td><td><b style="color:#ca8a04;">{resiembras:,}</b></td></tr>'
            f'</tbody></table>'
        )
        st.markdown(tabla_html, unsafe_allow_html=True)

# --- 3. LIENZO CENTRAL DEL MAPA ---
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

    res_mapa = st_folium(m, height=580, use_container_width=True, key="qgis_map_canvas")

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

# --- 4. TABLA DE ATRIBUTOS OPCIONAL ---
if st.session_state.ver_tabla_atributos and palmas_lote:
    st.dataframe(pd.DataFrame(palmas_lote), use_container_width=True, height=180)

# --- 5. BARRA DE ESTADO INFERIOR QGIS ---
if st.session_state.nuevo_punto is not None:
    pt_st = gpd.GeoSeries([Point(st.session_state.nuevo_punto[1], st.session_state.nuevo_punto[0])], crs="EPSG:4326").to_crs(epsg=2202).iloc[0]
    coord_texto = f"{pt_st.x:.1f}  {pt_st.y:.1f}"
else:
    coord_texto = f"{utm_x_ref:.1f}  {utm_y_ref:.1f}"

barra_html = (
    f'<div class="qgis-statusbar">'
    f'<span>🔍 Ing. Andrux Porras · <b>{lote_act}</b></span>'
    f'<span>Coordenada <span class="qgis-status-box">{coord_texto}</span></span>'
    f'<span>Escala <span class="qgis-status-box">1:2,257</span></span>'
    f'<span>Amplificador <span class="qgis-status-box">100%</span></span>'
    f'<span>Rotación <span class="qgis-status-box">0,0 °</span></span>'
    f'<span>☑️ Representar</span>'
    f'<span class="qgis-epsg-badge">🌐 EPSG:2202</span>'
    f'</div>'
)
st.markdown(barra_html, unsafe_allow_html=True)
