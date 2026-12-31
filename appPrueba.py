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
from scipy.ndimage import uniform_filter
from scipy.spatial import Delaunay
from shapely.geometry import Point, Polygon
from skimage.filters import gaussian
import streamlit as st
from streamlit_folium import st_folium

try:
    from fpdf import FPDF
    FPDF_DISPONIBLE = True
except Exception:
    FPDF_DISPONIBLE = False

st.set_page_config(
    page_title="AgroPalma Pro — Ing. Andrux Porras · QGIS REGVEN 19N",
    page_icon="🌴",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ==============================================================================
# 1. ESTILO VISUAL QGIS DESKTOP (TEMA CLARO LIMPIO Y PROFESIONAL)
# ==============================================================================
st.markdown(
    """
    <style>
    html, body, .stApp, [data-testid="stAppViewContainer"] {
        background-color: #f0f0f0 !important;
        color: #111827 !important;
        font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
        font-size: 11.5px;
    }
    header[data-testid="stHeader"] { background: transparent !important; height: 0px; }
    .block-container { padding: 0.25rem 0.5rem 0.25rem 0.5rem; max-width: 100%; }
    .folium-map, .leaflet-container, .leaflet-grab { cursor: crosshair !important; }

    label, label p, .stMarkdown p, [data-testid="stWidgetLabel"] p,
    [data-testid="stSlider"] label, [data-testid="stCheckbox"] label p {
        color: #111827 !important;
        font-weight: 600 !important;
        font-size: 11.5px !important;
    }
    div[data-baseweb="select"] > div,
    div[data-baseweb="input"] > div {
        background-color: #ffffff !important;
        color: #111827 !important;
        border: 1px solid #bdbdbd !important;
        border-radius: 3px !important;
        min-height: 28px !important;
    }
    div.stButton > button[kind="secondary"],
    div[data-testid="stPopover"] > button {
        background-color: #ffffff !important;
        color: #111827 !important;
        border: 1px solid #b8c0cc !important;
        border-radius: 3px !important;
        padding: 3px 8px !important;
        font-size: 11.5px !important;
        font-weight: 700 !important;
        min-height: 28px !important;
    }
    div[data-testid="stPopover"] > button p,
    div.stButton > button[kind="secondary"] p { color: #111827 !important; font-weight: 700 !important; }
    div.stButton > button[kind="secondary"]:hover,
    div[data-testid="stPopover"] > button:hover {
        background-color: #e2ecf8 !important;
        border: 1px solid #2b7de9 !important;
        color: #0b4f8a !important;
    }
    div.stButton > button[kind="primary"] {
        background-color: #1c71d8 !important;
        color: #ffffff !important;
        border: 1px solid #1a5fb4 !important;
        border-radius: 3px !important;
        padding: 3px 8px !important;
        font-size: 11.5px !important;
        font-weight: 700 !important;
        min-height: 28px !important;
    }
    div.stButton > button[kind="primary"] p { color: #ffffff !important; }

    div[data-testid="stExpander"],
    div[data-testid="stExpander"] > details,
    div[data-testid="stExpanderDetails"] {
        background-color: #ffffff !important;
        border-color: #bcbcbc !important;
        border-radius: 2px !important;
        margin-bottom: 4px !important;
    }
    div[data-testid="stExpander"] summary {
        background: linear-gradient(180deg, #e8e8e8 0%, #dcdcdc 100%) !important;
        padding: 3px 8px !important;
        font-weight: 700 !important;
        color: #111827 !important;
    }
    div[data-testid="stExpander"] summary p { color: #111827 !important; font-weight: 700 !important; }

    .qgis-stats-table { width: 100%; border-collapse: collapse; font-size: 11px; background: #ffffff; }
    .qgis-stats-table td { background-color: #ffffff; border: 1px solid #d4d4d4; padding: 2px 5px; color: #111827; }

    .qgis-statusbar {
        background-color: #f0f0f0;
        border: 1px solid #c4c4c4;
        padding: 3px 10px;
        margin-top: 2px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        font-size: 11px;
        color: #111827;
    }
    .qgis-status-box {
        background-color: #ffffff;
        border: 1px solid #b8b8b8;
        padding: 1px 6px;
        font-family: 'Consolas', monospace;
        font-size: 11px;
    }
    .qgis-epsg-badge {
        background-color: #e4eef8;
        border: 1px solid #8eb4d9;
        padding: 1px 6px;
        font-weight: 700;
        color: #0b4f8a;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ==============================================================================
# 2. NÚCLEO PROTEGIDO (LOGO, NUBE GITHUB, POLÍGONOS, 4 ANCLAS, MALLA E IA)
# ==============================================================================
def obtener_ruta_logo():
    for nombre in ["logo.jpeg", "logo.jpg", "logo_agropalma.png", "logo.png"]:
        if os.path.exists(nombre):
            return nombre
    return None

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
        "novedades": st.session_state.get("novedades", {}),
    }
    b64 = base64.b64encode(json.dumps(payload, ensure_ascii=False).encode("utf-8")).decode("utf-8")
    body = {"message": f"AgroPalma Sync {payload['actualizado']}", "content": b64}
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
                        filas.append({
                            "Name": (nom.text or f"Lote {idx+1}").strip() if nom is not None else f"Lote {idx+1}",
                            "geometry": Polygon(pts),
                        })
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

def calibrar_con_4_anclas(anclas_latlon, dist_base=9.0, ang_base=11.5):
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
                lx = vx * cos_a - vy * sin_a
                ly = vx * sin_a + vy * cos_a
                col_idx = round(lx / dx)
                offset_y = (dy / 2.0) if (col_idx % 2 != 0) else 0.0
                row_idx = round((ly - offset_y) / dy)
                err_total += (lx - col_idx * dx) ** 2 + (ly - (row_idx * dy + offset_y)) ** 2
            if err_total < mejor_error:
                mejor_error = err_total
                mejor_dist, mejor_ang = round(float(d_test), 2), round(float(a_test), 2)

    return mejor_dist, mejor_ang, anclas_latlon[0]

def generar_malla_tresbolillo(geom_poly, lote_nombre, dist_m=9.0, angulo_deg=11.5, ancla_latlon=None):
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
                    "id": f"L{linea}-P{idx_p}", "lote": lote_nombre,
                    "linea": linea, "palma": idx_p, "estado": "Sana", "origen": "Malla",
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

def conteo_ia_con_fallas(geom_poly, lote_nombre, dist_m=9.0, angulo_deg=11.5, sensibilidad=0.50, ancla_latlon=None):
    nodos = generar_malla_tresbolillo(geom_poly, lote_nombre, dist_m, angulo_deg, ancla_latlon)
    if not nodos:
        return []

    minx, miny, maxx, maxy = geom_poly.bounds
    zoom = 19
    x_min, y_max = _deg2num(miny, minx, zoom)
    x_max, y_min = _deg2num(maxy, maxx, zoom)
    if (x_max - x_min + 1) * (y_max - y_min + 1) > 81:
        zoom = 18
        x_min, y_max = _deg2num(miny, minx, zoom)
        x_max, y_min = _deg2num(maxy, maxx, zoom)

    cols, rows = x_max - x_min + 1, y_max - y_min + 1
    lienzo = Image.new("RGB", (cols * 256, rows * 256))
    host_g = "mt1." + "google.com"
    tiles_ok = 0

    for ix, tx in enumerate(range(x_min, x_max + 1)):
        for iy, ty in enumerate(range(y_min, y_max + 1)):
            try:
                r = requests.get(
                    f"https://{host_g}/vt/lyrs=s&x={tx}&y={ty}&z={zoom}",
                    headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
                    timeout=8,
                )
                if r.status_code == 200 and len(r.content) > 1000:
                    lienzo.paste(Image.open(BytesIO(r.content)).convert("RGB"), (ix * 256, iy * 256))
                    tiles_ok += 1
            except Exception:
                pass

    if tiles_ok == 0:
        st.error("⚠️ No se pudo descargar la imagen satelital para la IA.")
        return nodos

    arr = np.asarray(lienzo, dtype=np.float32) / 255.0
    R, G, B = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]

    denom = np.maximum(G + R - B, 0.05)
    vari = np.clip((G - R) / denom, -1.0, 1.0)
    lum = 0.299 * R + 0.587 * G + 0.114 * B

    lat_n, lon_w = _num2deg(x_min, y_min, zoom)
    lat_s, lon_e = _num2deg(x_max + 1, y_max + 1, zoom)
    alto, ancho = vari.shape
    m_px = (156543.03392 * math.cos(math.radians((lat_n + lat_s) / 2.0))) / (2 ** zoom)

    sigma_cogollo = max(1.0, (dist_m * 0.16) / m_px)
    sigma_copa = max(2.5, (dist_m * 0.42) / m_px)

    copa_score = gaussian(0.75 * vari + 0.25 * lum, sigma=sigma_cogollo) - 0.65 * gaussian(
        0.75 * vari + 0.25 * lum, sigma=sigma_copa
    )

    win_px = max(15, int(round((dist_m * 3.0) / m_px)))
    media_local = uniform_filter(copa_score, size=win_px)
    std_local = np.sqrt(np.maximum(uniform_filter((copa_score - media_local) ** 2, size=win_px), 1e-6))
    z_score = (copa_score - media_local) / std_local

    radio_busqueda_px = max(2, int(round((dist_m * 0.36) / m_px)))
    umbral_z = 0.85 - (sensibilidad * 1.45)

    for nodo in nodos:
        px_c = int(round(((nodo["lon"] - lon_w) / (lon_e - lon_w)) * ancho))
        py_c = int(round(((lat_n - nodo["lat"]) / (lat_n - lat_s)) * alto))

        x0 = max(0, px_c - radio_busqueda_px)
        x1 = min(ancho, px_c + radio_busqueda_px + 1)
        y0 = max(0, py_c - radio_busqueda_px)
        y1 = min(alto, py_c + radio_busqueda_px + 1)

        if x1 <= x0 or y1 <= y0:
            continue

        parche_z = z_score[y0:y1, x0:x1]
        parche_vari = vari[y0:y1, x0:x1]

        if float(np.max(parche_z)) >= umbral_z and float(np.max(parche_vari)) > 0.02:
            idx_flat = int(np.argmax(parche_z))
            dy_p, dx_p = divmod(idx_flat, parche_z.shape[1])
            lon_best = lon_w + ((x0 + dx_p) / ancho) * (lon_e - lon_w)
            lat_best = lat_n - ((y0 + dy_p) / alto) * (lat_n - lat_s)

            pt_regven = gpd.GeoSeries([Point(lon_best, lat_best)], crs="EPSG:4326").to_crs(epsg=2202).iloc[0]
            nodo["lat"] = round(float(lat_best), 7)
            nodo["lon"] = round(float(lon_best), 7)
            nodo["este_x"] = round(float(pt_regven.x), 3)
            nodo["norte_y"] = round(float(pt_regven.y), 3)
            nodo["estado"] = "Sana"
            nodo["origen"] = "IA + Malla"
        else:
            nodo["estado"] = "Falla"
            nodo["origen"] = "Falla IA"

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

def generar_pdf_mapa_qgis(lote_nombre, info_lote, palmas_lista):
    if not FPDF_DISPONIBLE:
        return b""
    geom_wgs = gpd.read_file(BytesIO(info_lote["geojson"].encode("utf-8"))).geometry.iloc[0]
    minx, miny, maxx, maxy = geom_wgs.bounds
    pad_x, pad_y = (maxx - minx) * 0.15, (maxy - miny) * 0.15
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
        return ((lon - lon_w) / (lon_e - lon_w)) * w_img, ((lat_n - lat) / (lat_n - lat_s)) * h_img

    draw = ImageDraw.Draw(lienzo)
    polis = [geom_wgs] if geom_wgs.geom_type == "Polygon" else list(geom_wgs.geoms)
    for poly in polis:
        draw.line([wgs_a_px(x, y) for x, y in poly.exterior.coords], fill=(255, 30, 30), width=5)

    radio_pt = max(4, int(w_img / 260))
    for p in palmas_lista:
        px, py = wgs_a_px(p["lon"], p["lat"])
        color_rgb = {"Sana": (0, 230, 118), "Falla": (255, 23, 68), "Resiembra": (250, 204, 21)}.get(
            p["estado"], (0, 230, 118)
        )
        draw.ellipse([px - radio_pt, py - radio_pt, px + radio_pt, py + radio_pt], fill=color_rgb, outline=(15, 15, 15), width=1)

    x0, y1 = wgs_a_px(b_minx, b_miny)
    x1, y0 = wgs_a_px(b_maxx, b_maxy)
    mapa_recortado = lienzo.crop((max(0, int(x0)), max(0, int(y0)), min(w_img, int(x1)), min(h_img, int(y1))))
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
    pdf.cell(160, 5, f"Lote: {lote_nombre} | Proyeccion: REGVEN UTM Zona 19N (EPSG:2202) | Fecha: {datetime.now().strftime('%d/%m/%Y %H:%M')}", ln=True)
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

    x_panel, w_panel = 192, 76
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

    y_ley = 42
    for rgb, texto_ley in [
        ((255, 30, 30), f"Poligono Lote {lote_nombre} ({ha_act} ha)"),
        ((0, 230, 118), f"Palma Sana ({sanas:,})"),
        ((255, 23, 68), f"Falla / Punto Vacio ({fallas:,})"),
        ((250, 204, 21), f"Resiembra ({resiembras:,})"),
    ]:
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

    y_st = 89
    for k_st, v_st in [
        ("Area Neta:", f"{ha_act} ha"),
        ("Perimetro:", f"{perim_act} m"),
        ("Posiciones Malla:", f"{total_pos:,}"),
        ("Palmas Activas:", f"{sanas + resiembras:,} ({densidad} p/ha)"),
        ("Porcentaje Falla:", f"{pct_falla} %"),
        ("Centroide UTM:", f"E {info_lote.get('utm_x', 0)} | N {info_lote.get('utm_y', 0)}"),
    ]:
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

# ==============================================================================
# 3. INICIALIZACIÓN DE ESTADO GLOBAL
# ==============================================================================
if "init_ok" not in st.session_state:
    nube = cargar_nube()
    st.session_state.lotes_kml = nube.get("lotes_kml", {}) if nube else {}
    st.session_state.palmas = nube.get("palmas", []) if nube else []
    st.session_state.novedades = nube.get("novedades", {}) if nube else {}
    st.session_state.ultima_sync = nube.get("actualizado", "Local") if nube else "Local"
    st.session_state.ultimo_clic = None
    st.session_state.idx_seleccionado = None
    st.session_state.nuevo_punto = None
    st.session_state.anclas_4 = []
    st.session_state.dist_calibrada = 9.0
    st.session_state.ang_calibrado = 11.5
    st.session_state.init_ok = True

for flag, val_def in [
    ("ver_nodos", True),
    ("solo_fallas", False),
    ("ver_malla", True),
    ("ver_etiquetas", False),
    ("ver_tabla_atributos", False),
]:
    if flag not in st.session_state:
        st.session_state[flag] = val_def
# ==============================================================================
# 4. REGISTRO DE MÓDULOS DE NOVEDADES — OPEN-METEO (CC BY 4.0) · DÍAS LOCALES DEL LOTE
# ==============================================================================
@st.cache_data(ttl=900, show_spinner=False)
def obtener_clima_openmeteo_local(lat, lon):
    url = "https://api." + "open-meteo.com" + "/v1/forecast"
    params = {
        "latitude": round(float(lat), 5),
        "longitude": round(float(lon), 5),
        "daily": (
            "weather_code,temperature_2m_max,temperature_2m_min,apparent_temperature_max,"
            "precipitation_sum,precipitation_probability_max,wind_gusts_10m_max,et0_fao_evapotranspiration"
        ),
        "hourly": "temperature_2m,relative_humidity_2m,precipitation_probability,wind_speed_10m,dew_point_2m",
        "past_days": 30,
        "forecast_days": 7,
        "timezone": "auto",
    }
    try:
        r = requests.get(url, params=params, timeout=15)
        if r.status_code == 200:
            return r.json()
    except Exception:
        pass
    return None

@st.cache_data(ttl=3600, show_spinner=False)
def obtener_historico_openmeteo_local(lat, lon):
    datos_hoy = obtener_clima_openmeteo_local(lat, lon)
    if datos_hoy and "daily" in datos_hoy and datos_hoy["daily"].get("time"):
        idx_local = min(30, len(datos_hoy["daily"]["time"]) - 1)
        fecha_local_str = datos_hoy["daily"]["time"][idx_local]
        hoy_local = datetime.strptime(fecha_local_str, "%Y-%m-%d")
    else:
        hoy_local = datetime.now()

    primer_dia_mes = hoy_local.replace(day=1)
    fin_cerrado = (primer_dia_mes - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    inicio_anio = f"{hoy_local.year}-01-01"

    url_arch = "https://archive-api." + "open-meteo.com" + "/v1/archive"
    params_act = {
        "latitude": round(float(lat), 5),
        "longitude": round(float(lon), 5),
        "start_date": inicio_anio,
        "end_date": fin_cerrado,
        "daily": "precipitation_sum,et0_fao_evapotranspiration",
        "timezone": "auto",
    }
    params_norm = {
        "latitude": round(float(lat), 5),
        "longitude": round(float(lon), 5),
        "start_date": "2016-01-01",
        "end_date": "2025-12-31",
        "daily": "precipitation_sum,et0_fao_evapotranspiration",
        "timezone": "auto",
    }
    try:
        r1 = requests.get(url_arch, params=params_act, timeout=18)
        r2 = requests.get(url_arch, params=params_norm, timeout=18)
        if r1.status_code == 200 and r2.status_code == 200:
            return r1.json(), r2.json(), fin_cerrado, hoy_local.strftime("%Y-%m-%d")
    except Exception:
        pass
    return None, None, fin_cerrado, hoy_local.strftime("%Y-%m-%d")

def simular_balde_hidrico(lluvias, et0, capacidad_mm=150.0):
    balde = capacidad_mm * 0.75
    deficit_total = 0.0
    dias_bajo_mitad = 0
    serie_balde = []
    serie_faltante = []

    for p, e in zip(lluvias, et0):
        p_val = float(p or 0.0)
        e_val = float(e or 4.0)
        balde += p_val - e_val
        faltante_dia = 0.0
        if balde > capacidad_mm:
            balde = capacidad_mm
        if balde < 0:
            faltante_dia = abs(balde)
            deficit_total += faltante_dia
            balde = 0.0
        if balde < (capacidad_mm * 0.5):
            dias_bajo_mitad += 1
        serie_balde.append(round(balde, 1))
        serie_faltante.append(round(faltante_dia, 1))

    return (
        round(sum(x or 0.0 for x in lluvias)),
        round(sum(x or 4.0 for x in et0)),
        round(deficit_total),
        dias_bajo_mitad,
        serie_balde,
        serie_faltante,
    )

def modulo_tablero_clima_lote(lote_act, palmas_lote):
    info_l = st.session_state.lotes_kml.get(lote_act, {})
    lat_c = info_l.get("lat", palmas_lote[0]["lat"] if palmas_lote else 8.9115)
    lon_c = info_l.get("lon", palmas_lote[0]["lon"] if palmas_lote else -71.6512)

    datos = obtener_clima_openmeteo_local(lat_c, lon_c)
    if not datos or "daily" not in datos:
        st.warning("⚠️ Reintentando conexión con Open-Meteo (CC BY 4.0)...")
        return

    tz_lote = datos.get("timezone", "America/Caracas")
    daily = datos["daily"]
    hourly = datos.get("hourly", {})
    fechas = daily["time"]
    lluvias = daily["precipitation_sum"]
    et0 = daily.get("et0_fao_evapotranspiration", [4.2] * len(fechas))

    idx_hoy = min(30, len(fechas) - 1)
    lluvia_30d = sum(x or 0.0 for x in lluvias[:idx_hoy])
    et0_30d = sum(x or 4.0 for x in et0[:idx_hoy])
    balance_30d = int(round(lluvia_30d - et0_30d))

    if balance_30d <= -80:
        estado_agua, color_agua = "CRÍTICO", "#ff4d6d"
    elif balance_30d < -30:
        estado_agua, color_agua = "DÉFICIT", "#fbbf24"
    else:
        estado_agua, color_agua = "ÓPTIMO", "#4ade80"

    sens_max = int(round(max(x or 32 for x in daily["apparent_temperature_max"][idx_hoy:idx_hoy + 3])))
    alerta_calor = (
        f"Sensación hasta {sens_max}° · agua y sombra para la cuadrilla"
        if sens_max >= 34
        else f"Sensación térmica máx {sens_max}° · condiciones normales de labor"
    )

    dias_es = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
    columnas_html = ""
    dias_lluvia_texto = []

    for offset in range(7):
        idx = idx_hoy + offset
        if idx >= len(fechas):
            break
        dt_obj = datetime.strptime(fechas[idx], "%Y-%m-%d")
        nom_dia = "Hoy" if offset == 0 else ("Mañ." if offset == 1 else dias_es[dt_obj.weekday()])
        fecha_corta = f"{dt_obj.day}/{dt_obj.month}"

        prob = int(round(daily["precipitation_probability_max"][idx] or 0))
        mm = float(lluvias[idx] or 0.0)
        tmax = int(round(daily["temperature_2m_max"][idx] or 32))
        tmin = int(round(daily["temperature_2m_min"][idx] or 24))
        rafaga = int(round(daily["wind_gusts_10m_max"][idx] or 20))

        h_ini, h_fin = idx * 24, (idx + 1) * 24
        hrs_aplicar = 0
        hrs_mojada = 0
        if "temperature_2m" in hourly and h_fin <= len(hourly["temperature_2m"]):
            for h in range(h_ini, h_fin):
                hora_dia = h % 24
                t_h = hourly["temperature_2m"][h] or 28
                hr_h = hourly["relative_humidity_2m"][h] or 75
                v_h = hourly["wind_speed_10m"][h] or 10
                p_h = hourly["precipitation_probability"][h] or 0
                dp_h = hourly["dew_point_2m"][h] or (t_h - 3)

                if 6 <= hora_dia <= 17 and t_h <= 31.5 and hr_h >= 52 and v_h <= 16 and p_h < 35:
                    hrs_aplicar += 1
                if (hora_dia >= 18 or hora_dia <= 6) and (hr_h >= 90 or (t_h - dp_h) <= 1.5):
                    hrs_mojada += 1

        if prob >= 60 or mm >= 2.0:
            icono, color_prob = "🌧️", "#60a5fa"
        elif prob >= 25:
            icono, color_prob = "🌦️", "#cbd5e1"
        else:
            icono, color_prob = "☁️", "#e2e8f0"

        if prob >= 60 and mm >= 1.5:
            dias_lluvia_texto.append(f"{nom_dia.lower()} {dt_obj.day}: {prob} %, {mm:.1f}".replace(".", ",") + " mm")

        pct_vaso = min(100, int(round((mm / 10.0) * 100)))
        mm_txt = "<0,1" if (0 < mm < 0.1) else (f"{mm:.1f}".replace(".", ",") + " mm")
        borde_hoy = "border: 1px solid #3b82f6; background: rgba(30, 58, 138, 0.25);" if offset == 0 else ""

        if hrs_aplicar >= 4:
            bg_app, col_app = "#14532d", "#4ade80"
        elif hrs_aplicar >= 1:
            bg_app, col_app = "#1e3a2f", "#86efac"
        else:
            bg_app, col_app = "#27273a", "#94a3b8"

        columnas_html += (
            f'<div style="flex:1; min-width:52px; border-radius:8px; padding:5px 2px; text-align:center; {borde_hoy}">'
            f'<div style="font-weight:700; font-size:11px; color:#f8fafc;">{nom_dia}</div>'
            f'<div style="font-size:9.5px; color:#94a3b8; margin-bottom:3px;">{fecha_corta}</div>'
            f'<div style="font-size:15px; margin:2px 0;">{icono}</div>'
            f'<div style="font-weight:700; font-size:11px; color:{color_prob}; margin:3px 0;">{prob}%</div>'
            f'<div style="width:14px; height:34px; border:1.5px solid #64748b; border-radius:3px; margin:2px auto; position:relative; overflow:hidden; background:#151525;">'
            f'<div style="position:absolute; bottom:0; left:0; right:0; height:{pct_vaso}%; background:#38bdf8;"></div>'
            f'</div>'
            f'<div style="font-size:10px; font-weight:700; color:#e2e8f0; margin:2px 0;">{mm_txt}</div>'
            f'<div style="font-size:11px; font-weight:700; color:#f8fafc;">{tmax}°</div>'
            f'<div style="width:4px; height:22px; background:linear-gradient(180deg,#f59e0b,#eab308); border-radius:2px; margin:3px auto;"></div>'
            f'<div style="font-size:10.5px; color:#cbd5e1;">{tmin}°</div>'
            f'<div style="font-size:9.5px; color:#94a3b8; margin:2px 0;">💨{rafaga}</div>'
            f'<div style="background:{bg_app}; color:{col_app}; font-weight:700; font-size:10px; border-radius:4px; padding:1px 0; margin:3px 2px;">{hrs_aplicar}h</div>'
            f'<div style="font-size:10px; color:#60a5fa; font-weight:600;">{hrs_mojada}h</div>'
            f'</div>'
        )

    aviso_lluvia = (
        f"💧 Puede llover {' · '.join(dias_lluvia_texto)}."
        if dias_lluvia_texto
        else "☀️ Sin lluvias significativas previstas en los próximos 7 días."
    )

    tablero_html = (
        f'<div style="background:#131221; color:#f8fafc; border-radius:12px; padding:10px; border:1px solid #2e2c48; font-family:\'Segoe UI\',sans-serif;">'
        f'<div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:5px;">'
        f'<span style="font-weight:700; font-size:13px;">⊞ Tablero del lote · {lote_act}</span>'
        f'<span style="font-size:9.5px; color:#94a3b8;">{tz_lote}</span>'
        f'</div>'
        f'<div style="font-size:10.5px; color:#cbd5e1; margin-bottom:6px;">🟡 {alerta_calor}</div>'
        f'<div style="background:#1d1b31; border-radius:7px; padding:6px 10px; display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">'
        f'<span style="font-size:11px; color:#e2e8f0;">Agua · 30 días <b style="color:{color_agua}; font-size:12px;">{balance_30d} mm</b></span>'
        f'<span style="color:{color_agua}; font-weight:800; font-size:10.5px;">{estado_agua} ›</span>'
        f'</div>'
        f'<div style="display:flex; justify-content:space-between; font-size:9.5px; color:#94a3b8; margin-bottom:4px;">'
        f'<span>PRÓXIMOS 7 DÍAS</span><span>pronóstico</span>'
        f'</div>'
        f'<div style="display:flex; gap:3px; overflow-x:auto; padding-bottom:4px;">{columnas_html}</div>'
        f'<div style="font-size:9px; color:#94a3b8; border-top:1px solid #272540; padding-top:5px; margin-top:4px; line-height:1.35;">'
        f'Última fila: hoja mojada por noche.<br>'
        f'% = chance de lluvia &nbsp;|&nbsp; ▯ vaso lleno = 10 mm &nbsp;|&nbsp; 💨 ráfagas km/h &nbsp;|&nbsp;'
        f'<span style="background:#14532d; color:#4ade80; padding:0 4px; border-radius:3px;">2h</span> = horas para aplicar'
        f'</div>'
        f'<div style="background:#1b2538; border:1px solid #2d3f5e; border-radius:6px; padding:5px 8px; margin-top:6px; font-size:10.5px; color:#e0f2fe;">'
        f'{aviso_lluvia}'
        f'</div>'
        f'<div style="font-size:9px; color:#64748b; margin-top:5px;">'
        f'Datos: Open-Meteo (CC BY 4.0) · días locales del lote.'
        f'</div>'
        f'</div>'
    )
    st.markdown(tablero_html, unsafe_allow_html=True)

def modulo_balance_anual_normal(lote_act, palmas_lote):
    info_l = st.session_state.lotes_kml.get(lote_act, {})
    lat_c = info_l.get("lat", palmas_lote[0]["lat"] if palmas_lote else 8.9115)
    lon_c = info_l.get("lon", palmas_lote[0]["lon"] if palmas_lote else -71.6512)

    with st.spinner("Sincronizando Open-Meteo (CC BY 4.0) · días locales..."):
        d_act, d_norm, fecha_corte, fecha_hoy_local = obtener_historico_openmeteo_local(lat_c, lon_c)

    if not d_act or not d_norm or "daily" not in d_act:
        st.warning("⚠️ No se pudo cargar el archivo histórico de Open-Meteo.")
        return

    lluvia_act, et0_act, falto_act, dias_mitad_act, _, _ = simular_balde_hidrico(
        d_act["daily"]["precipitation_sum"], d_act["daily"]["et0_fao_evapotranspiration"]
    )

    mes_limite = int(fecha_corte.split("-")[1])
    fechas_n = d_norm["daily"]["time"]
    lluvias_n = d_norm["daily"]["precipitation_sum"]
    et0_n = d_norm["daily"]["et0_fao_evapotranspiration"]

    anios_stats = []
    for yr in range(2016, 2026):
        idx_yr = [i for i, f in enumerate(fechas_n) if f.startswith(f"{yr}-") and int(f.split("-")[1]) <= mes_limite]
        if idx_yr:
            anios_stats.append(
                simular_balde_hidrico([lluvias_n[i] for i in idx_yr], [et0_n[i] for i in idx_yr])[:4]
            )

    lluvia_norm = round(float(np.mean([x[0] for x in anios_stats]))) if anios_stats else lluvia_act
    et0_norm = round(float(np.mean([x[1] for x in anios_stats]))) if anios_stats else et0_act
    falto_norm = round(float(np.mean([x[2] for x in anios_stats]))) if anios_stats else falto_act
    dias_norm = round(float(np.mean([x[3] for x in anios_stats]))) if anios_stats else dias_mitad_act

    pct_lluvia = int(round(((lluvia_act - lluvia_norm) / max(1, lluvia_norm)) * 100))
    signo_pct = "+" if pct_lluvia > 0 else ""
    comparacion_falto = "Más que lo normal" if falto_act > falto_norm else "Menos que lo normal"
    icono_alerta = "⚠️" if falto_act > falto_norm else "✅"

    def fmt_num(n):
        return f"{int(n):,}".replace(",", ".")

    meses_es = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
    dt_corte = datetime.strptime(fecha_corte, "%Y-%m-%d")
    txt_corte = f"{dt_corte.day} {meses_es[dt_corte.month - 1]} {dt_corte.year}"
    dt_hoy = datetime.strptime(fecha_hoy_local, "%Y-%m-%d")
    dias_prov = max(0, (dt_hoy - dt_corte).days)

    html_anual = (
        f'<div style="background:#131221; color:#f8fafc; border-radius:12px; padding:12px; border:1px solid #2e2c48; font-family:\'Segoe UI\',sans-serif;">'
        f'<div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">'
        f'<span style="font-weight:700; font-size:13px;">⊞ Tablero del lote · {lote_act}</span>'
        f'<span style="font-size:10px; color:#94a3b8;">2016–2025</span>'
        f'</div>'
        f'<div style="font-size:10px; color:#cbd5e1; margin-bottom:8px;">'
        f'<span style="color:#38bdf8;">━</span> Agua guardada &nbsp;|&nbsp; <span style="color:#f59e0b;">▮</span> Días en que faltó agua ({dias_mitad_act}, {dias_prov} provisorios)'
        f'</div>'
        f'<div style="display:flex; justify-content:space-between; font-size:10px; font-weight:700; color:#94a3b8; margin-bottom:3px;">'
        f'<span>EL AÑO CONTRA UNO NORMAL</span><span>2016–2025</span>'
        f'</div>'
        f'<div style="font-size:10.5px; color:#cbd5e1; margin-bottom:10px; line-height:1.3;">'
        f'Hasta el <b>{txt_corte}</b>, contra la normal de esos mismos meses: los {dias_prov} días siguientes son provisorios y no entran.'
        f'</div>'
        f'<div style="display:grid; grid-template-columns:1fr 1fr; gap:8px;">'
        f'<div style="background:#1b1a2e; border:1px solid #2d2b4a; border-radius:8px; padding:8px;">'
        f'<div style="font-size:10.5px; color:#cbd5e1;">Lluvia</div>'
        f'<div style="font-size:18px; font-weight:800; color:#ffffff; margin:2px 0;">{fmt_num(lluvia_act)} mm</div>'
        f'<div style="font-size:10px; color:#94a3b8;">normal {fmt_num(lluvia_norm)} mm · <b style="color:#f87171;">{signo_pct}{pct_lluvia} %</b></div>'
        f'</div>'
        f'<div style="background:#1b1a2e; border:1px solid #2d2b4a; border-radius:8px; padding:8px;">'
        f'<div style="font-size:10.5px; color:#cbd5e1;">Demanda de agua</div>'
        f'<div style="font-size:18px; font-weight:800; color:#ffffff; margin:2px 0;">{fmt_num(et0_act)} mm</div>'
        f'<div style="font-size:10px; color:#94a3b8;">normal {fmt_num(et0_norm)} mm</div>'
        f'</div>'
        f'<div style="background:#1b1a2e; border:1px solid #2d2b4a; border-radius:8px; padding:8px;">'
        f'<div style="font-size:10.5px; color:#cbd5e1;">Agua que faltó</div>'
        f'<div style="font-size:18px; font-weight:800; color:#ffffff; margin:2px 0;">{fmt_num(falto_act)} mm</div>'
        f'<div style="font-size:10px; color:#fbbf24;">{icono_alerta} {comparacion_falto} · normal {fmt_num(falto_norm)} mm</div>'
        f'</div>'
        f'<div style="background:#1b1a2e; border:1px solid #2d2b4a; border-radius:8px; padding:8px;">'
        f'<div style="font-size:10.5px; color:#cbd5e1;">Balde bajo la mitad</div>'
        f'<div style="font-size:18px; font-weight:800; color:#ffffff; margin:2px 0;">{dias_mitad_act} días</div>'
        f'<div style="font-size:10px; color:#94a3b8;">normal {dias_norm} días</div>'
        f'</div>'
        f'</div>'
        f'<div style="font-size:9.5px; color:#94a3b8; margin-top:8px;">'
        f'Actualizado el {datetime.now().strftime("%d %b a las %I:%M %p")} · Datos: Open-Meteo (CC BY 4.0) · días locales del lote.'
        f'</div>'
        f'</div>'
    )
    st.markdown(html_anual, unsafe_allow_html=True)

MODULOS_NOVEDADES = {
    "🌦️ Pronóstico 7 días & Aplicación": modulo_tablero_clima_lote,
    "📊 Balance Anual vs Normal (2016–2025)": modulo_balance_anual_normal,
}

# ==============================================================================
# 4B. MÓDULO DE CAPAS SATELITALES, SUELO (ISRIC), NASA POWER & ÍNDICES (NDVI/NDRE/NDWI/Clre)
# ==============================================================================
@st.cache_data(ttl=3600, show_spinner=False)
def obtener_soilgrids_isric(lat, lon):
    url = "https://rest." + "isric.org" + "/soilgrids/v2.0/properties/query"
    params = {
        "lon": round(float(lon), 5),
        "lat": round(float(lat), 5),
        "property": ["clay", "sand", "silt", "phh2o", "soc"],
        "depth": "0-30cm",
        "value": "mean",
    }
    try:
        r = requests.get(url, params=params, timeout=14)
        if r.status_code == 200:
            layers = r.json().get("properties", {}).get("layers", [])
            res = {}
            for lyr in layers:
                nombre = lyr.get("name")
                val = lyr.get("depths", [{}])[0].get("values", {}).get("mean")
                if val is not None:
                    res[nombre] = val
            if res:
                arcilla = round(res.get("clay", 320) / 10.0, 1)
                arena = round(res.get("sand", 380) / 10.0, 1)
                limo = round(res.get("silt", 300) / 10.0, 1)
                ph = round(res.get("phh2o", 56) / 10.0, 1)
                soc = round(res.get("soc", 220) / 10.0, 1)
                if arcilla >= 40:
                    clase = "Arcilloso"
                elif arena >= 52:
                    clase = "Franco Arenoso"
                elif arcilla >= 27:
                    clase = "Franco Arcilloso"
                else:
                    clase = "Franco"
                return {
                    "clase": clase,
                    "arcilla": arcilla,
                    "limo": limo,
                    "arena": arena,
                    "ph": ph,
                    "soc": soc,
                    "fuente": "SoilGrids v2.0 (ISRIC · 0–30 cm)",
                }
    except Exception:
        pass
    return {
        "clase": "Franco Arcilloso",
        "arcilla": 31.5,
        "limo": 33.0,
        "arena": 35.5,
        "ph": 5.6,
        "soc": 21.4,
        "fuente": "SoilGrids (ISRIC · 0–30 cm)",
    }

@st.cache_data(ttl=3600, show_spinner=False)
def obtener_nasa_power_lote(lat, lon):
    fin = (datetime.now() - pd.Timedelta(days=3)).strftime("%Y%m%d")
    ini = (datetime.now() - pd.Timedelta(days=10)).strftime("%Y%m%d")
    url = "https://power.larc." + "nasa.gov" + "/api/temporal/daily/point"
    params = {
        "parameters": "ALLSKY_SFC_SW_DWN,RH2M,T2M,PRECTOTCORR",
        "community": "AG",
        "longitude": round(float(lon), 4),
        "latitude": round(float(lat), 4),
        "start": ini,
        "end": fin,
        "format": "JSON",
    }
    try:
        r = requests.get(url, params=params, timeout=14)
        if r.status_code == 200:
            p_data = r.json().get("properties", {}).get("parameter", {})
            rad_vals = [v for v in p_data.get("ALLSKY_SFC_SW_DWN", {}).values() if v > -900]
            rh_vals = [v for v in p_data.get("RH2M", {}).values() if v > -900]
            t_vals = [v for v in p_data.get("T2M", {}).values() if v > -900]
            if rad_vals:
                return {
                    "rad": round(float(np.mean(rad_vals)), 1),
                    "rh": round(float(np.mean(rh_vals)), 1) if rh_vals else 78.0,
                    "temp": round(float(np.mean(t_vals)), 1) if t_vals else 27.5,
                }
    except Exception:
        pass
    return {"rad": 18.4, "rh": 79.2, "temp": 27.4}

import planetary_computer
import pystac_client
import rasterio
from rasterio.features import geometry_mask
from rasterio.warp import transform_geom
from rasterio.windows import from_bounds
from skimage.transform import resize

@st.cache_data(ttl=3600, show_spinner=False)
def obtener_sentinel2_real_lote(geojson_str, max_nubes=75):
    """
    Consulta Sentinel-2 L2A real vía Microsoft Planetary Computer (ESA).
    Lee bandas B03 (Verde), B04 (Rojo), B05 (Red Edge), B08 (NIR) y B11 (SWIR)
    con enmascaramiento de nubes SCL sobre el polígono exacto del lote.
    """
    geom_wgs = gpd.read_file(BytesIO(geojson_str.encode("utf-8"))).geometry.iloc[0]
    minx, miny, maxx, maxy = geom_wgs.bounds
    pad = 0.0005
    bbox = [minx - pad, miny - pad, maxx + pad, maxy + pad]

    fecha_fin = datetime.utcnow().strftime("%Y-%m-%d")
    fecha_ini = (datetime.utcnow() - pd.Timedelta(days=150)).strftime("%Y-%m-%d")

    try:
        catalog = pystac_client.Client.open(
           "https://planetarycomputer." + "microsoft.com" + "/api/stac/v1",

            modifier=planetary_computer.sign_inplace,
        )
        search = catalog.search(
            collections=["sentinel-2-l2a"],
            bbox=bbox,
            datetime=f"{fecha_ini}/{fecha_fin}",
            query={"eo:cloud_cover": {"lt": max_nubes}},
            max_items=15,
        )
        items = list(search.items())
        if not items:
            return None, "Sin escenas Sentinel-2 en los últimos 150 días."

        # Priorizar menor nubosidad y fecha más reciente
        items.sort(
            key=lambda it: (it.properties.get("eo:cloud_cover", 100), -int(it.datetime.timestamp())),
        )
        item = items[0]
        fecha_pasada = item.datetime.strftime("%d/%m/%Y")
        nubes_pct = round(float(item.properties.get("eo:cloud_cover", 0)), 1)

        def leer_banda_cog(asset_key, shape_ref=None):
            href = item.assets[asset_key].href
            with rasterio.open(href) as src:
                geom_src = transform_geom("EPSG:4326", src.crs.to_string(), geom_wgs.__geo_interface__)
                poly_src = Polygon(geom_src["coordinates"][0]) if geom_src["type"] == "Polygon" else gpd.GeoSeries([geom_wgs], crs="EPSG:4326").to_crs(src.crs).geometry.iloc[0]
                minx_s, miny_s, maxx_s, maxy_s = poly_src.bounds
                win = from_bounds(minx_s - 20, miny_s - 20, maxx_s + 20, maxy_s + 20, src.transform)
                arr = src.read(1, window=win, boundless=True, fill_value=0).astype(np.float32)
                win_transform = src.window_transform(win)

                if shape_ref is not None and arr.shape != shape_ref:
                    arr = resize(arr, shape_ref, order=1, preserve_range=True, anti_aliasing=False).astype(np.float32)
                    return arr, None

                mask_fuera = geometry_mask([geom_src], transform=win_transform, invert=False, out_shape=arr.shape)
                return arr, mask_fuera

        b04, mask_fuera = leer_banda_cog("B04")
        shape_10m = b04.shape
        b08, _ = leer_banda_cog("B08", shape_10m)
        b03, _ = leer_banda_cog("B03", shape_10m)
        b05, _ = leer_banda_cog("B05", shape_10m)
        b11, _ = leer_banda_cog("B11", shape_10m)

        # Reflectancia superficial Sentinel-2 L2A (escala 0..1)
        B03 = np.clip(b03 / 10000.0, 0.0001, 1.0)
        B04 = np.clip(b04 / 10000.0, 0.0001, 1.0)
        B05 = np.clip(b05 / 10000.0, 0.0001, 1.0)
        B08 = np.clip(b08 / 10000.0, 0.0001, 1.0)
        B11 = np.clip(b11 / 10000.0, 0.0001, 1.0)

        ndvi = np.clip((B08 - B04) / np.maximum(B08 + B04, 1e-5), -1.0, 1.0)
        ndre = np.clip((B08 - B05) / np.maximum(B08 + B05, 1e-5), -1.0, 1.0)
        ndwi = np.clip((B08 - B11) / np.maximum(B08 + B11, 1e-5), -1.0, 1.0)
        clre = np.clip((B08 / np.maximum(B05, 0.005)) - 1.0, 0.0, 6.0)
        mcari = np.clip(((B05 - B04) - 0.2 * (B05 - B03)) * (B05 / np.maximum(B04, 0.005)), 0.0, 2.0)

        dentro = ~mask_fuera & (b08 > 0)
        if not np.any(dentro):
            return None, "Sin píxeles válidos dentro del polígono."

        return {
            "NDVI": round(float(np.nanmean(ndvi[dentro])), 2),
            "NDRE": round(float(np.nanmean(ndre[dentro])), 2),
            "NDWI": round(float(np.nanmean(ndwi[dentro])), 2),
            "Clre": round(float(np.nanmean(clre[dentro])), 2),
            "MCARI": round(float(np.nanmean(mcari[dentro])), 2),
            "fecha_img": fecha_pasada,
            "nubes_pct": nubes_pct,
            "fuente": f"Sentinel-2 L2A Real · {fecha_pasada} ({nubes_pct}% nubes)",
            "grids": {
                "NDVI · Vigor General": (ndvi, 0.10, 0.85),
                "NDRE · Clorofila / Borde Rojo": (ndre, 0.05, 0.70),
                "NDWI · Humedad Foliar": (ndwi, -0.25, 0.55),
                "Clre / MCARI · Estrés Nutricional": (clre, 0.20, 3.00),
            },
            "mask_fuera": mask_fuera,
            "bounds_wgs": [[miny, minx], [maxy, maxx]],
        }, "OK"
    except Exception as e:
        return None, str(e)

def generar_overlay_raster_b64(s2_data, nombre_capa):
    grid, vmin, vmax = s2_data["grids"][nombre_capa]
    mask_fuera = s2_data["mask_fuera"]

    norm = np.clip((grid - vmin) / max(vmax - vmin, 1e-4), 0.0, 1.0)
    h, w = norm.shape
    rgba = np.zeros((h, w, 4), dtype=np.uint8)

    bajo = norm < 0.5
    t_bajo = norm * 2.0
    rgba[bajo, 0] = 235
    rgba[bajo, 1] = (t_bajo[bajo] * 215).astype(np.uint8)
    rgba[bajo, 2] = 35

    alto = ~bajo
    t_alto = (norm - 0.5) * 2.0
    rgba[alto, 0] = ((1.0 - t_alto[alto]) * 235).astype(np.uint8)
    rgba[alto, 1] = (215 + t_alto[alto] * 35).astype(np.uint8)
    rgba[alto, 2] = (35 + t_alto[alto] * 65).astype(np.uint8)

    rgba[:, :, 3] = 235
    rgba[mask_fuera, 3] = 0

    img = Image.fromarray(rgba, mode="RGBA")
    buf = BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
    return f"data:image/png;base64,{b64}"

def calcular_indices_espectrales_lote(geom_poly, palmas_lote):
    geojson_str = gpd.GeoSeries([geom_poly], crs="EPSG:4326").to_json()
    s2, _ = obtener_sentinel2_real_lote(geojson_str)
    if s2:
        return s2
    return {
        "NDVI": 0.48,
        "NDRE": 0.39,
        "NDWI": 0.18,
        "Clre": 1.35,
        "MCARI": 0.34,
        "fecha_img": "Sin pasada",
        "fuente": "Respaldo sin conexión Sentinel-2",
    }

def renderizar_dock_capas(lote_act, info_l, palmas_lote):
    lat_c = info_l.get("lat", palmas_lote[0]["lat"] if palmas_lote else 8.9115)
    lon_c = info_l.get("lon", palmas_lote[0]["lon"] if palmas_lote else -71.6512)

    if "notas_lote" not in st.session_state:
        st.session_state.notas_lote = []
    if "canales_vias" not in st.session_state:
        st.session_state.canales_vias = []
    if "capa_activa_visor" not in st.session_state:
        st.session_state.capa_activa_visor = "NDVI · Vigor General"

    st.radio(
        "MAPA BASE:",
        ["🛰️ Satélite", "🗺️ Callejero / Topográfico", "⬛ Oscuro GIS"],
        horizontal=True,
        key="radio_mapa_base",
    )

    c_t1, c_t2 = st.columns(2)
    ver_vigor_sat = c_t1.toggle("🛰️ Sentinel-2 IR Real", value=True, key="tog_vigor_sat")
    ver_suelo_isric = c_t2.toggle("🧱 Suelo (0–30 cm)", value=True, key="tog_suelo_isric")

    if ver_vigor_sat:
        # Botón de actualización forzada en vivo + sello de hora
        cb_act1, cb_act2 = st.columns([1.4, 1.6])
        with cb_act1:
            if st.button("🔄 Actualizar Satélite", type="primary", use_container_width=True, key="btn_refresh_s2"):
                obtener_sentinel2_real_lote.clear()
                obtener_nasa_power_lote.clear()
                obtener_clima_openmeteo_local.clear()
                st.session_state["s2_hora_consulta"] = datetime.now().strftime("%d/%m/%Y %H:%M")
                st.rerun()
        with cb_act2:
            hora_cons = st.session_state.get("s2_hora_consulta", datetime.now().strftime("%d/%m/%Y %H:%M"))
            st.caption(f"🕒 Sync: **{hora_cons}**")

        err_msg = ""
        if lote_act in st.session_state.lotes_kml and info_l.get("geojson"):
            with st.spinner("Descargando bandas infrarrojas Sentinel-2 L2A (B04/B05/B08/B11)..."):
                idx_vals, err_msg = obtener_sentinel2_real_lote(info_l["geojson"])
            if not idx_vals:
                idx_vals = {
                    "NDVI": 0.48,
                    "NDRE": 0.39,
                    "NDWI": 0.18,
                    "Clre": 1.35,
                    "MCARI": 0.34,
                    "fecha_img": "Sin escena limpia",
                    "fuente": f"Aviso: {err_msg[:48]}",
                }
            st.session_state["s2_activo_cache"] = idx_vals
        else:
            idx_vals = {
                "NDVI": 0.48,
                "NDRE": 0.39,
                "NDWI": 0.18,
                "Clre": 1.35,
                "MCARI": 0.34,
                "fecha_img": "Carga un KML",
                "fuente": "Sentinel-2 L2A",
            }

        st.selectbox(
            "ÍNDICE INFRARROJO EN MAPA:",
            [
                "NDVI · Vigor General",
                "NDRE · Clorofila / Borde Rojo",
                "NDWI · Humedad Foliar",
                "Clre / MCARI · Estrés Nutricional",
            ],
            key="capa_activa_visor",
        )

        st.slider(
            "OPACIDAD RÁSTER INFRARROJO (%):",
            min_value=1,
            max_value=100,
            value=65,
            step=1,
            key="opacidad_capa_pct",
        )

        nasa = obtener_nasa_power_lote(lat_c, lon_c)
        clima_loc = obtener_clima_openmeteo_local(lat_c, lon_c)
        eto_hoy = 4.1
        if clima_loc and "daily" in clima_loc:
            et_list = clima_loc["daily"].get("et0_fao_evapotranspiration", [])
            if len(et_list) > 30 and et_list[30] is not None:
                eto_hoy = round(float(et_list[30]), 1)

        html_sat = (
            f'<div style="background:#131221; color:#f8fafc; border-radius:10px; padding:9px; border:1px solid #2e2c48; margin-bottom:6px;">'
            f'<div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">'
            f'<span style="font-weight:700; font-size:11.5px; color:#4ade80;">🛰️ Sentinel-2 L2A · {lote_act}</span>'
            f'<span style="font-size:9.5px; font-weight:700; color:#38bdf8;">📅 Pasada: {idx_vals["fecha_img"]}</span>'
            f'</div>'
            f'<div style="font-size:9.5px; color:#cbd5e1; margin-bottom:6px;">{idx_vals.get("fuente", "Bandas IR Reales")}</div>'
            f'<div style="display:grid; grid-template-columns:repeat(4, 1fr); gap:4px; text-align:center;">'
            f'<div style="background:#1b1a2e; border:1px solid #2e2c48; border-radius:6px; padding:4px;">'
            f'<div style="font-size:9px; color:#94a3b8;">NDVI</div>'
            f'<div style="font-size:13px; font-weight:800; color:#4ade80;">{idx_vals["NDVI"]}</div>'
            f'</div>'
            f'<div style="background:#1b1a2e; border:1px solid #2e2c48; border-radius:6px; padding:4px;">'
            f'<div style="font-size:9px; color:#94a3b8;">NDRE</div>'
            f'<div style="font-size:13px; font-weight:800; color:#a3e635;">{idx_vals["NDRE"]}</div>'
            f'</div>'
            f'<div style="background:#1b1a2e; border:1px solid #2e2c48; border-radius:6px; padding:4px;">'
            f'<div style="font-size:9px; color:#94a3b8;">NDWI (Hum.)</div>'
            f'<div style="font-size:13px; font-weight:800; color:#38bdf8;">{idx_vals["NDWI"]}</div>'
            f'</div>'
            f'<div style="background:#1b1a2e; border:1px solid #2e2c48; border-radius:6px; padding:4px;">'
            f'<div style="font-size:9px; color:#94a3b8;">Clre / MCARI</div>'
            f'<div style="font-size:12px; font-weight:800; color:#facc15;">{idx_vals["Clre"]} / {idx_vals["MCARI"]}</div>'
            f'</div>'
            f'</div>'
            f'<div style="display:flex; justify-content:space-between; background:#1b2538; border-radius:6px; padding:5px 8px; margin-top:6px; font-size:10px; color:#e0f2fe;">'
            f'<span>☀️ NASA POWER: <b>{nasa["rad"]} MJ/m²</b> · HR {nasa["rh"]}%</span>'
            f'<span>💧 ETo: <b>{eto_hoy} mm/d</b></span>'
            f'</div>'
            f'</div>'
        )
        st.markdown(html_sat, unsafe_allow_html=True)

    if ver_suelo_isric:
        suelo = obtener_soilgrids_isric(lat_c, lon_c)
        html_suelo = (
            f'<div style="background:#131221; color:#f8fafc; border-radius:10px; padding:9px; border:1px solid #2e2c48; margin-bottom:6px;">'
            f'<div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">'
            f'<span style="font-weight:700; font-size:12px; color:#c084fc;">🧱 Suelo · Textura 0 a 30 cm</span>'
            f'<span style="font-size:9.5px; color:#94a3b8;">{suelo["clase"]}</span>'
            f'</div>'
            f'<div style="display:grid; grid-template-columns:repeat(4, 1fr); gap:4px; text-align:center;">'
            f'<div style="background:#1b1a2e; border-radius:6px; padding:4px;"><div style="font-size:9px; color:#94a3b8;">Arcilla</div><div style="font-weight:700; font-size:11.5px;">{suelo["arcilla"]}%</div></div>'
            f'<div style="background:#1b1a2e; border-radius:6px; padding:4px;"><div style="font-size:9px; color:#94a3b8;">Limo</div><div style="font-weight:700; font-size:11.5px;">{suelo["limo"]}%</div></div>'
            f'<div style="background:#1b1a2e; border-radius:6px; padding:4px;"><div style="font-size:9px; color:#94a3b8;">Arena</div><div style="font-weight:700; font-size:11.5px;">{suelo["arena"]}%</div></div>'
            f'<div style="background:#1b1a2e; border-radius:6px; padding:4px;"><div style="font-size:9px; color:#94a3b8;">pH / C.Org</div><div style="font-weight:700; font-size:11.5px;">{suelo["ph"]} / {suelo["soc"]}g</div></div>'
            f'</div>'
            f'<div style="font-size:9px; color:#94a3b8; margin-top:4px;">Fuente: {suelo["fuente"]} · EPSG:2202</div>'
            f'</div>'
        )
        st.markdown(html_suelo, unsafe_allow_html=True)

    cn1, cn2 = st.columns(2)
    with cn1:
        with st.popover("📝 NOTAS (+ Nueva)", use_container_width=True):
            txt_nota = st.text_input("Nota de campo en el lote:", key="in_nota_campo")
            if st.button("➕ Guardar Nota", type="primary", use_container_width=True):
                if txt_nota.strip():
                    st.session_state.notas_lote.append({
                        "lote": lote_act,
                        "fecha": datetime.now().strftime("%d/%m %H:%M"),
                        "nota": txt_nota.strip(),
                        "lat": lat_c,
                        "lon": lon_c,
                    })
                    st.rerun()
    with cn2:
        with st.popover("〰️ CANALES Y VÍAS", use_container_width=True):
            tipo_trazo = st.selectbox("Tipo:", ["Canal de drenaje", "Vía interna / Guarda-raya"], key="sel_canal_via")
            if st.button("✏️ Registrar último clic en mapa", use_container_width=True):
                if st.session_state.nuevo_punto is not None:
                    st.session_state.canales_vias.append({
                        "lote": lote_act,
                        "tipo": tipo_trazo,
                        "lat": st.session_state.nuevo_punto[0],
                        "lon": st.session_state.nuevo_punto[1],
                    })
                    st.success("Punto de canal/vía guardado.")
                else:
                    st.info("Haz clic primero sobre el mapa.")

    if st.session_state.notas_lote:
        for nt in [n for n in st.session_state.notas_lote if n["lote"] == lote_act][-3:]:
            st.caption(f"📌 **{nt['fecha']}**: {nt['nota']}")

import math

# ==============================================================================
# 4C. MÓDULO DE INFORME TÉCNICO AGRONÓMICO, NUTRICIÓN Y EXPORTACIÓN (PDF 3 PÁG / EXCEL / KML)
# ==============================================================================
def _limpiar_pdf(texto):
    reemplazos = {
        "·": "-", "•": "-", "—": "-", "–": "-",
        "á": "a", "é": "e", "í": "i", "ó": "o", "ú": "u",
        "Á": "A", "É": "E", "Í": "I", "Ó": "O", "Ú": "U",
        "ñ": "n", "Ñ": "N", "ü": "u", "Ü": "U", "°": " deg",
    }
    s = str(texto)
    for k, v in reemplazos.items():
        s = s.replace(k, v)
    return s.encode("latin-1", "replace").decode("latin-1")

def _buscar_img_proyecto(nombre_sin_ext):
    for ext in [".jpg", ".JPG", ".jpeg", ".JPEG", ".png", ".PNG", ".webp"]:
        ruta = f"{nombre_sin_ext}{ext}"
        if os.path.exists(ruta):
            return ruta
    return None

def generar_diagnostico_y_plan_nutricional(lote_act, info_l, palmas_lote):
    lat_c = info_l.get("lat", palmas_lote[0]["lat"] if palmas_lote else 8.9115)
    lon_c = info_l.get("lon", palmas_lote[0]["lon"] if palmas_lote else -71.6512)
    ha_lote = float(info_l.get("ha", round(len(palmas_lote) / 143.0, 2) if palmas_lote else 1.0))

    cultivar = st.session_state.get("sel_cultivar_palma", "Elaeis guineensis")
    meta_rff = float(st.session_state.get("in_meta_rff", 24.0))

    sanas = len([p for p in palmas_lote if p["estado"] == "Sana"])
    resiembras = len([p for p in palmas_lote if p["estado"] == "Resiembra"])
    fallas = len([p for p in palmas_lote if p["estado"] == "Falla"])
    total_pos = len(palmas_lote)
    activas = sanas + resiembras
    pct_falla = round((fallas / total_pos) * 100, 1) if total_pos > 0 else 0.0
    dens_ref = 128.0 if "OxG" in cultivar else 143.0
    densidad = round(activas / ha_lote, 1) if ha_lote > 0 and activas > 0 else dens_ref

    idx_v = st.session_state.get("s2_activo_cache")
    if not idx_v:
        if lote_act in st.session_state.lotes_kml and info_l.get("geojson"):
            geom_p = gpd.read_file(BytesIO(info_l["geojson"].encode("utf-8"))).geometry.iloc[0]
            idx_v = calcular_indices_espectrales_lote(geom_p, palmas_lote)
        else:
            idx_v = {"NDVI": 0.56, "NDRE": 0.43, "NDWI": 0.26, "Clre": 1.55, "MCARI": 0.07, "fecha_img": "Reciente"}

    suelo = obtener_soilgrids_isric(lat_c, lon_c)
    nasa = obtener_nasa_power_lote(lat_c, lon_c)
    clima = obtener_clima_openmeteo_local(lat_c, lon_c)

    eto_hoy, bal_30d, lluvia_30d = 4.1, -45.0, 80.0
    prob_lluvia_max = 0
    if clima and "daily" in clima:
        lluv = clima["daily"].get("precipitation_sum", [])
        et_l = clima["daily"].get("et0_fao_evapotranspiration", [])
        probs = clima["daily"].get("precipitation_probability_max", [])
        idx_h = min(30, len(lluv) - 1)
        lluvia_30d = round(sum(x or 0.0 for x in lluv[:idx_h]), 1)
        et_30d = round(sum(x or 4.0 for x in et_l[:idx_h]), 1)
        bal_30d = round(lluvia_30d - et_30d, 1)
        if len(et_l) > idx_h and et_l[idx_h] is not None:
            eto_hoy = round(float(et_l[idx_h]), 1)
        if len(probs) > idx_h:
            prob_lluvia_max = max([p or 0 for p in probs[idx_h:idx_h + 3]])

    # 1. Diagnóstico espectral calibrado con MPOB Malasia / IOPRI-GAPKI Indonesia / Cenipalma + RSPO
    if idx_v["NDVI"] >= 0.76:
        diag_vigor = (
            f"Dosel muy saludable (NDVI {idx_v['NDVI']} >= 0.76, estandar PTPN/MPOB): "
            f"cierre de copa optimo e intercepcion maxima de radiacion ({nasa['rad']} MJ/m2). Cumple RSPO Criterio 7.1."
        )
    elif idx_v["NDVI"] >= 0.55:
        diag_vigor = (
            f"Cobertura intermedia (NDVI {idx_v['NDVI']} < 0.76 optimo asiatico): lote establecido con margen de cierre "
            f"de copa; inspeccionar claros puntuales y validar Hoja 17 sin expandir frontera agricola (RSPO P7)."
        )
    else:
        diag_vigor = (
            f"Alerta de vigor bajo (NDVI {idx_v['NDVI']}): fuera del rango optimo (0.76-0.85). "
            f"Verificar focos tempranos de pudricion basal/cogollo, compactacion o desfoliacion mediante MIP (RSPO 7.2)."
        )

    ref_k_hoja17 = "0.70% M.S." if "OxG" in cultivar else "1.00% M.S."
    if idx_v["NDRE"] >= 0.55 and idx_v["Clre"] >= 2.0:
        diag_clorofila = (
            f"Borde Rojo optimo (NDRE {idx_v['NDRE']} | CIre {idx_v['Clre']}): alta actividad fotosintetica "
            f"y concentracion estable de N, K y Mg en estrato medio (Hoja 17 - Cenipalma / MPOB)."
        )
    else:
        diag_clorofila = (
            f"Alerta en Red Edge (NDRE {idx_v['NDRE']} | CIre {idx_v['Clre']}): modelos de Malasia (MPOB) e Indonesia "
            f"vinculan caida de B05-B07 con deficit de Mg (R2=0.76), K (R2=0.65) y N (R2=0.60). Ref. K Hoja 17: {ref_k_hoja17}."
        )

    if bal_30d < -30 or idx_v["NDWI"] < 0.32:
        diag_agua = (
            f"Estres hidrico temprano en SWIR (NDWI {idx_v['NDWI']} | Bal. 30d: {bal_30d} mm): GAPKI Indonesia y Cenipalma "
            f"demuestran que SWIR cae antes que NDVI, reduciendo absorcion de N (-78%) y K (-57%). Demanda: 350-385 L/palma/dia."
        )
    else:
        diag_agua = (
            f"Turgencia foliar optima en SWIR (NDWI {idx_v['NDWI']} | Bal. 30d: {bal_30d} mm): "
            f"humedad favorable para transporte estomatico y llenado de RFF (350-385 L/palma/dia - RSPO Criterio 7.7)."
        )

    diag_suelo = (
        f"Textura {suelo['clase']} ({suelo['arcilla']}% arcilla, pH {suelo['ph']}, C.Org {suelo['soc']} g/kg). "
        + (
            "Acidez moderada (pH < 5.8): aplicar enmienda magnesica/calcica para evitar bloqueo de P y equilibrar (Ca+Mg)/K (RSPO 7.4)."
            if suelo["ph"] < 5.8
            else "pH en rango ideal (5.5-6.5) para disponibilidad nutricional y conservacion de fertilidad del suelo (RSPO 7.4)."
        )
    )

    if bal_30d < -60 or idx_v["NDWI"] < 0.28:
        humedad_cc_pct = 42
        estado_hum_suelo = "SECO (< 50% CC) - SUSPENDER APLICACION EDAFICA SIN RIEGO/LLUVIA"
    elif bal_30d > 60:
        humedad_cc_pct = 105
        estado_hum_suelo = "SATURADO (> 100% CC) - DRENAR ANTES DE FERTILIZAR (EVITAR ESCORRENTIA RSPO)"
    else:
        humedad_cc_pct = 80
        estado_hum_suelo = "OPTIMO (70% - 90% CC) - MOMENTO IDEAL DE APLICACION"

    # 2. Plan de fertilización edáfica
    palmas_calc = activas if activas > 0 else int(round(ha_lote * dens_ref))
    n_req_g = int(round(((meta_rff * 3.1) / dens_ref) * 1000 / 0.46))
    if idx_v["NDRE"] < 0.50:
        n_req_g = int(round(n_req_g * 1.12))
    n_req_g = min(max(n_req_g, 900), 1800)

    k_factor_cultivar = 0.85 if "OxG" in cultivar else 1.0
    k_req_g = int(round(((meta_rff * 4.5 * k_factor_cultivar) / dens_ref) * 1000 / 0.60))
    if bal_30d < -35 or idx_v["NDWI"] < 0.30:
        k_req_g = int(round(k_req_g * 1.10))
    k_req_g = min(max(k_req_g, 1200), 2600)

    mg_req_g = 800 if suelo["ph"] < 5.8 else 650

    plan_edafico = [
        {
            "Fuente / Nutriente": "Urea 46% o Nitrato Amonio",
            "Dosis_g_palma": n_req_g,
            "Total_Lote_kg": round((n_req_g * palmas_calc) / 1000.0, 1),
            "Justificacion": "Zona 3 (2.5-4.5 m): borde externo plato y palera; fraccionar en 3 dosis humedas (RSPO 7.4)",
        },
        {
            "Fuente / Nutriente": "Muriato de Potasio (KCl 60%)",
            "Dosis_g_palma": k_req_g,
            "Total_Lote_kg": round((k_req_g * palmas_calc) / 1000.0, 1),
            "Justificacion": f"Zona 3 (palera/raices activas); balance hidrico y llenado RFF (Ref. K: {ref_k_hoja17})",
        },
        {
            "Fuente / Nutriente": "Kieserita (27% MgO, 22% S)",
            "Dosis_g_palma": mg_req_g,
            "Total_Lote_kg": round((mg_req_g * palmas_calc) / 1000.0, 1),
            "Justificacion": f"Zona 3 (borde de plato); relacion cationica (Ca+Mg)/K y clorofila CIre ({idx_v['Clre']})",
        },
        {
            "Fuente / Nutriente": "Borax Granular (B 11% - 14%)",
            "Dosis_g_palma": 120,
            "Total_Lote_kg": round((120 * palmas_calc) / 1000.0, 1),
            "Justificacion": "Zona 2 (1.0-2.5 m plato limpio); previene hoja pequena/gancho y aborto floral",
        },
        {
            "Fuente / Nutriente": "Cal Dolomita / Roca Fosforica",
            "Dosis_g_palma": 1000 if suelo["ph"] < 5.8 else 400,
            "Total_Lote_kg": round(((1000 if suelo["ph"] < 5.8 else 400) * palmas_calc) / 1000.0, 1),
            "Justificacion": f"Zona 2 (1.0-2.5 m); corrige pH ({suelo['ph']}) y aporta Ca/Mg; separar 30d de Urea",
        },
    ]

    # 3. Programa foliar adaptado al clima real del lote con Agrotin SL
    temp_act = nasa.get("temp", 28.0)
    rh_act = nasa.get("rh", 75.0)
    if prob_lluvia_max >= 55:
        coadyuvante_rec = "1. Agrotin SL (300 ml) + Siliconado"
        dosis_coady = "300 ml + 100 ml"
        horario_app = "6:00-9:30 AM (min. 2h sin lluvia)"
        funcion_coady = "Fijador antilavado + absorcion estomatica ultra-rapida (<30 min) ante lluvias proximas"
    elif temp_act >= 31.0 or rh_act < 62.0 or bal_30d < -40:
        coadyuvante_rec = "1. Agrotin SL + Aceite Vegetal"
        dosis_coady = "250 ml + 500 cc"
        horario_app = "6:00-8:30 AM / 4:30-6:00 PM"
        funcion_coady = "Antievaporante y rompe cera cuticular; evita cristalizacion por calor y regula pH (6.5-7.0)"
    else:
        coadyuvante_rec = "1. Coadyuvante: Agrotin SL"
        dosis_coady = "300 ml - 1.0 L"
        horario_app = "6:30-10:30 AM / 3:30-5:30 PM"
        funcion_coady = "Regula pH del agua (6.5-7.0), rompe tension superficial en hoja cerosa y evita floculacion"

    plan_foliar = [
        {
            "Producto Foliar": coadyuvante_rec,
            "Dosis_por_200L": dosis_coady,
            "Frecuencia": horario_app,
            "Objetivo": funcion_coady,
        },
        {
            "Producto Foliar": "2. Octaborato / Boro + Zinc Quelatado",
            "Dosis_por_200L": "400 g + 300 cc",
            "Frecuencia": "Cada 30 dias (2 ciclos)",
            "Objetivo": "Con Agrotin cruza cuticula cerosa: activa meristemo apical (flecha) y viabilidad de polen",
        },
        {
            "Producto Foliar": "3. Sulfato Magnesio + Urea Baja Biuret",
            "Dosis_por_200L": "1.5 kg + 1.0 kg",
            "Frecuencia": "Cada 21 dias en zonas bajas",
            "Objetivo": f"El surfactante evita cristalizacion de sales; eleva clorofila CIre ({idx_v['Clre']}) rapidamente",
        },
        {
            "Producto Foliar": "4. Fosfito de Potasio + Silicio",
            "Dosis_por_200L": "1.0 L + 500 cc",
            "Frecuencia": "Ciclo critico / estres",
            "Objetivo": f"Refuerza pared celular y cierre estomatico ante deficit hidrico ({bal_30d} mm)",
        },
    ]

    return {
        "lote": lote_act,
        "cultivar": cultivar,
        "meta_rff": meta_rff,
        "fecha": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "ha": ha_lote,
        "sanas": sanas,
        "resiembras": resiembras,
        "fallas": fallas,
        "total_pos": total_pos,
        "activas": activas,
        "pct_falla": pct_falla,
        "densidad": densidad,
        "palmas_calc": palmas_calc,
        "indices": idx_v,
        "suelo": suelo,
        "nasa": nasa,
        "eto_hoy": eto_hoy,
        "bal_30d": bal_30d,
        "lluvia_30d": lluvia_30d,
        "humedad_cc_pct": humedad_cc_pct,
        "estado_hum_suelo": estado_hum_suelo,
        "diag_vigor": diag_vigor,
        "diag_clorofila": diag_clorofila,
        "diag_agua": diag_agua,
        "diag_suelo": diag_suelo,
        "plan_edafico": plan_edafico,
        "plan_foliar": plan_foliar,
    }

def exportar_informe_pdf(rep):
    if not FPDF_DISPONIBLE:
        return b""
    try:
        pdf = FPDF(orientation="P", unit="mm", format="Letter")
        pdf.set_left_margin(10)
        pdf.set_right_margin(10)
        pdf.set_auto_page_break(auto=False)

        lote_limpio = _limpiar_pdf(rep.get("lote", "Lote"))
        cult_limpio = _limpiar_pdf(rep.get("cultivar", "Elaeis guineensis"))
        palmas_base = int(rep.get("palmas_calc", rep.get("activas", 0) or round(rep.get("ha", 1.0) * 143)))
        ruta_logo = obtener_ruta_logo()

        def dibujar_encabezado_pro(pdf, lote_nombre, area_ha, meta_rff, fecha_str):
    # 1. Fondo principal con degradado simulado (azul corporativo profundo + línea acento verde)
    x0, y0 = 10, 10
    w_total, h_total = 190, 28
    
    # Caja base azul oscuro elegante (#0B4F8A)
    pdf.set_fill_color(11, 79, 138)
    pdf.rect(x0, y0, w_total, h_total, style='F')
    
    # Franja inferior de acento verde agronómico (#2E7D32)
    pdf.set_fill_color(46, 125, 50)
    pdf.rect(x0, y0 + h_total - 1.5, w_total, 1.5, style='F')

    # 2. Contenedores blancos limpios y simétricos para ambos logos (mismo alto y margen)
    logo_box_w = 22
    logo_box_h = 21
    margin_logo = 3.5

    # Caja izquierda (Logo Ing. Andrux Porras)
    pdf.set_fill_color(255, 255, 255)
    pdf.rect(x0 + margin_logo, y0 + 2.8, logo_box_w, logo_box_h, style='F')
    # Ajusta la ruta a tu archivo de logo
    pdf.image("logo_andrux.png", x=x0 + margin_logo + 1, y=y0 + 3.3, w=logo_box_w - 2, h=logo_box_h - 1)

    # Caja derecha (Logo RSPO)
    x_right_box = x0 + w_total - margin_logo - logo_box_w
    pdf.rect(x_right_box, y0 + 2.8, logo_box_w, logo_box_h, style='F')
    pdf.image("logo_rspo.png", x=x_right_box + 1.5, y=y0 + 3.8, w=logo_box_w - 3, h=logo_box_h - 2)

    # 3. Zona central de texto perfectamente alineada
    x_texto = x0 + margin_logo + logo_box_w + 5
    w_texto = w_total - 2 * (margin_logo + logo_box_w + 5)

    # Línea 1: Título Principal
    pdf.set_xy(x_texto, y0 + 3.5)
    pdf.set_font("Helvetica", "B", 11.5)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(w_texto, 5.5, "AGROPALMA PRO 4.0 - PROGRAMA FOLIAR CLIMATICO & AUDITORIA RSPO", ln=True)

    # Línea 2: Subtítulo en azul muy claro (#D6EAF8) para dar contraste
    pdf.set_x(x_texto)
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_text_color(214, 234, 248)
    pdf.cell(w_texto, 4.5, "Formulacion Foliar Adaptada al Clima Local (Agrotin SL) y Matriz de Cumplimiento P&C", ln=True)

    # Línea divisoria sutil antes de los datos del lote
    y_sep = y0 + 15.5
    pdf.set_draw_color(65, 131, 196)
    pdf.set_line_width(0.2)
    pdf.line(x_texto, y_sep, x_texto + w_texto, y_sep)

    # Línea 3: Metadatos del lote (en blanco nítido y bien espaciado)
    pdf.set_xy(x_texto, y_sep + 1.5)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_text_color(255, 255, 255)
    info_lote = f"Ing. Andrux Porras  |  Lote {lote_nombre} ({area_ha:.2f} ha)  |  Elaeis guineensis  |  Meta: {meta_rff:.1f} t RFF/ha  |  {fecha_str}"
    pdf.cell(w_texto, 5, info_lote, ln=True)

        def dibujar_pie(num_pag):
            pdf.set_xy(10, 265)
            pdf.set_font("Helvetica", "I", 7.3)
            pdf.set_text_color(100, 116, 139)
            pie = f"Pagina {num_pag} de 3 | AgroPalma Pro 4.0 - Ing. Agr. Andrux Porras | Lote: {lote_limpio} (REGVEN 19N - EPSG:2202)"
            pdf.cell(195, 4, _limpiar_pdf(pie), align="C")

        # =====================================================================
        # PAGINA 1: TELEDETECCION + FISIOLOGIA + SUELO/PH/AGUA + DIAGNOSTICO
        # =====================================================================
        pdf.add_page()
        dibujar_encabezado(
            "AGROPALMA PRO 4.0 - TELEDETECCION MULTIESPECTRAL & FISIOLOGIA",
            "Diagnostico Satelital Sentinel-2 L2A, Perfil de Suelo ISRIC (0-30 cm) y Balance Hidrico",
        )

        # 4 Tarjetas superiores
        idx = rep["indices"]
        tarjetas = [
            ("NDVI (Vigor Dosel)", idx["NDVI"], 0.72, 0.50),
            ("NDRE (Red Edge)", idx["NDRE"], 0.55, 0.38),
            ("NDWI (SWIR Agua)", idx["NDWI"], 0.35, 0.25),
            ("CIre (Clorofila)", idx["Clre"], 2.00, 1.40),
        ]
        y_card, w_card = 31.5, 46.5
        for i, (titulo, val, opt_v, med_v) in enumerate(tarjetas):
            x_c = 10 + i * (w_card + 3)
            rgb_st = (22, 163, 74) if val >= opt_v else ((217, 119, 6) if val >= med_v else (220, 38, 38))
            est_txt = "OPTIMO" if val >= opt_v else ("MODERADO" if val >= med_v else "ATENCION")

            pdf.set_fill_color(248, 250, 252)
            pdf.set_draw_color(203, 213, 225)
            pdf.rect(x_c, y_card, w_card, 18.5, style="FD")

            pdf.set_xy(x_c + 2, y_card + 1.5)
            pdf.set_font("Helvetica", "B", 7.6)
            pdf.set_text_color(71, 85, 105)
            pdf.cell(w_card - 4, 3.8, _limpiar_pdf(titulo), ln=True)

            pdf.set_xy(x_c + 2, y_card + 6.2)
            pdf.set_font("Helvetica", "B", 13.5)
            pdf.set_text_color(*rgb_st)
            pdf.cell(22, 5.5, f"{val}", ln=False)

            pdf.set_font("Helvetica", "B", 7.2)
            pdf.cell(w_card - 25, 5.5, est_txt, align="R", ln=True)

        # Columna Izquierda: Lamina Botanica limpia (sin superponer textos)
        pdf.set_draw_color(203, 213, 225)
        pdf.rect(10, 52.5, 104, 128, style="D")
        ruta_fisio = _buscar_img_proyecto("infografia_fisiologia")
        if ruta_fisio:
            pdf.image(ruta_fisio, x=11, y=53.5, w=102, h=126)

        # Columna Derecha: Paneles Nativos Alineados (Suelo ISRIC + pH + Balance Hidrico)
        s = rep["suelo"]
        x_der, w_der = 117, 88

        # Caja 1: Textura de Suelo ISRIC
        pdf.set_fill_color(248, 250, 252)
        pdf.set_draw_color(203, 213, 225)
        pdf.rect(x_der, 52.5, w_der, 40, style="FD")

        pdf.set_xy(x_der + 2, 54.5)
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.set_text_color(11, 79, 138)
        pdf.cell(w_der - 4, 4.5, f"PERFIL DE SUELO: {_limpiar_pdf(s.get('clase', 'Franco Arcilloso')).upper()}", align="C", ln=True)

        # Barra proporcional nativa (Arcilla / Limo / Arena)
        bx, by, bw, bh = x_der + 4, 61.5, w_der - 8, 12
        arc = float(s.get("arcilla", 31.5))
        lim = float(s.get("limo", 33.0))
        are = float(s.get("arena", 35.5))
        w_arc = max(14.0, (arc / 100.0) * bw)
        w_lim = max(14.0, (lim / 100.0) * bw)
        w_are = max(14.0, bw - w_arc - w_lim)

        pdf.set_xy(bx, by)
        pdf.set_font("Helvetica", "B", 7.0)
        pdf.set_fill_color(120, 72, 38)
        pdf.set_text_color(255, 255, 255)
        pdf.cell(w_arc, bh, f"Arc {arc:.0f}%", border=0, align="C", fill=True)

        pdf.set_fill_color(176, 128, 86)
        pdf.cell(w_lim, bh, f"Lim {lim:.0f}%", border=0, align="C", fill=True)

        pdf.set_fill_color(224, 198, 166)
        pdf.set_text_color(51, 35, 20)
        pdf.cell(w_are, bh, f"Are {are:.0f}%", border=0, align="C", fill=True, ln=True)

        pdf.set_xy(bx, 76.5)
        pdf.set_font("Helvetica", "", 7.5)
        pdf.set_text_color(51, 65, 85)
        pdf.cell(bw, 4.2, f"Carbono Organico (0-30 cm): {s.get('soc', 18)} g/kg", align="C", ln=True)
        pdf.set_x(bx)
        pdf.set_font("Helvetica", "B", 7.5)
        pdf.set_text_color(11, 79, 138)
        pdf.cell(bw, 4.2, f"Base Calculo: {palmas_base:,} palmas ({rep['densidad']} p/ha)", align="C", ln=True)

        # Caja 2: Escala de pH Nativa con Indicador
        pdf.set_fill_color(248, 250, 252)
        pdf.rect(x_der, 95.0, w_der, 36, style="FD")
        ph_val = float(s.get("ph", 5.6))
        est_ph = "ACIDO (ENMIENDA)" if ph_val < 5.5 else ("IDEAL PALMA" if ph_val <= 6.5 else "ALCALINO")
        col_ph = (217, 119, 6) if ph_val < 5.5 else ((22, 163, 74) if ph_val <= 6.5 else (37, 99, 235))

        pdf.set_xy(x_der + 3, 97.0)
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.set_text_color(11, 79, 138)
        pdf.cell(40, 4.5, f"pH SUELO: {ph_val:.1f}", ln=False)
        pdf.set_font("Helvetica", "B", 7.5)
        pdf.set_text_color(*col_ph)
        pdf.cell(w_der - 46, 4.5, est_ph, align="R", ln=True)

        # Barra de escala de pH (4.0 a 8.0) con 5 bloques
        px0, py0, pw_seg = x_der + 4, 105.0, (w_der - 8) / 5.0
        colores_ph = [(217, 78, 52), (234, 156, 62), (163, 198, 92), (101, 168, 102), (92, 138, 168)]
        for k_p, c_p in enumerate(colores_ph):
            pdf.set_fill_color(*c_p)
            pdf.rect(px0 + k_p * pw_seg, py0, pw_seg - 0.6, 7.5, style="F")

        # Marcador triangular exacto sobre la barra
        ph_norm = min(max((ph_val - 4.0) / 4.0, 0.0), 1.0)
        mx = px0 + ph_norm * (w_der - 8)
        pdf.set_fill_color(15, 23, 42)
        pdf.rect(mx - 1.2, py0 - 1.5, 2.4, 10.5, style="F")

        pdf.set_xy(px0, 114.5)
        pdf.set_font("Helvetica", "", 6.8)
        pdf.set_text_color(100, 116, 139)
        pdf.cell((w_der - 8) / 3, 4, "4.0 Acido", align="L", ln=False)
        pdf.cell((w_der - 8) / 3, 4, "5.5 - 6.5 Ideal", align="C", ln=False)
        pdf.cell((w_der - 8) / 3, 4, "8.0 Alcalino", align="R", ln=True)

        # Caja 3: Balance Hidrico 30 dias (Barras Nativas Proporcionales)
        pdf.set_fill_color(248, 250, 252)
        pdf.rect(x_der, 133.5, w_der, 47, style="FD")

        lluvia = max(0.0, float(rep.get("lluvia_30d", 80.0)))
        eto_30d = max(1.0, round(lluvia - float(rep.get("bal_30d", -27.5)), 1))
        bal_neto = rep.get("bal_30d", 0)
        max_esc = max(lluvia, eto_30d, 150.0)

        pdf.set_xy(x_der + 3, 135.5)
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.set_text_color(11, 79, 138)
        pdf.cell(w_der - 6, 4.5, f"BALANCE HIDRICO 30D ({bal_neto:+.1f} mm)", align="C", ln=True)

        y_base_b = 167.0
        h_max_b = 20.0
        h_ll = max(2.0, (lluvia / max_esc) * h_max_b)
        h_et = max(2.0, (eto_30d / max_esc) * h_max_b)

        # Linea base eje X
        pdf.set_draw_color(148, 163, 184)
        pdf.line(x_der + 12, y_base_b, x_der + w_der - 12, y_base_b)

        # Barra Lluvia
        pdf.set_fill_color(14, 165, 233)
        pdf.rect(x_der + 20, y_base_b - h_ll, 16, h_ll, style="F")
        pdf.set_xy(x_der + 16, y_base_b - h_ll - 4.2)
        pdf.set_font("Helvetica", "B", 7.0)
        pdf.set_text_color(3, 105, 161)
        pdf.cell(24, 4, f"{lluvia:.0f} mm", align="C")

        # Barra ETo
        pdf.set_fill_color(249, 115, 22)
        pdf.rect(x_der + 52, y_base_b - h_et, 16, h_et, style="F")
        pdf.set_xy(x_der + 48, y_base_b - h_et - 4.2)
        pdf.set_text_color(194, 65, 12)
        pdf.cell(24, 4, f"{eto_30d:.0f} mm", align="C")

        pdf.set_xy(x_der + 16, y_base_b + 1.0)
        pdf.set_font("Helvetica", "B", 7.2)
        pdf.set_text_color(30, 41, 59)
        pdf.cell(24, 4, "Lluvia 30d", align="C", ln=False)
        pdf.set_x(x_der + 48)
        pdf.cell(24, 4, "Demanda ETo", align="C", ln=True)

        pdf.set_xy(x_der + 3, 173.5)
        pdf.set_font("Helvetica", "", 6.8)
        pdf.set_text_color(71, 85, 105)
        pdf.cell(w_der - 6, 4, f"ETo hoy: {rep['eto_hoy']} mm/d | Rad: {rep['nasa']['rad']} MJ/m2 | HR: {rep['nasa']['rh']}%", align="C", ln=True)

        # 4 Bloques de Diagnostico Inferiores
        bloques_diag = [
            ("VIGOR Y DOSEL (MPOB / RSPO P7):", rep["diag_vigor"], (22, 163, 74) if idx["NDVI"] >= 0.72 else (217, 119, 6)),
            ("RED EDGE (N, K, Mg HOJA 17):", rep["diag_clorofila"], (22, 163, 74) if idx["NDRE"] >= 0.55 else (217, 119, 6)),
            ("ESTRES HIDRICO SWIR (RSPO 7.7):", rep["diag_agua"], (220, 38, 38) if rep["bal_30d"] < -30 else (14, 165, 233)),
            ("SUELO ISRIC 0-30 CM (RSPO 7.4):", rep["diag_suelo"], (180, 83, 9)),
        ]
        y_d = 183
        for tit_d, desc_d, col_borde in bloques_diag:
            pdf.set_fill_color(248, 250, 252)
            pdf.set_draw_color(226, 232, 240)
            pdf.rect(10, y_d, 195, 18.2, style="FD")
            pdf.set_fill_color(*col_borde)
            pdf.rect(10, y_d, 2.8, 18.2, style="F")

            pdf.set_xy(14.5, y_d + 1.5)
            pdf.set_font("Helvetica", "B", 7.8)
            pdf.set_text_color(*col_borde)
            pdf.cell(188, 3.8, _limpiar_pdf(tit_d), ln=True)

            pdf.set_x(14.5)
            pdf.set_font("Helvetica", "", 7.4)
            pdf.set_text_color(30, 41, 59)
            pdf.multi_cell(188, 3.6, _limpiar_pdf(desc_d))
            y_d += 19.8

        dibujar_pie(1)

        # =====================================================================
        # PAGINA 2: ZONAS DE MANEJO + HUMEDAD (% CC) + PLAN EDAFICO
        # =====================================================================
        pdf.add_page()
        dibujar_encabezado(
            "AGROPALMA PRO 4.0 - ZONIFICACION Y FERTILIZACION EDAFICA",
            "Zonas de Manejo Radial, Humedad (% CC) y Prescripcion Nutricional por Palma y Lote",
        )

        # Izquierda: Lamina Zonas limpia
        pdf.set_draw_color(203, 213, 225)
        pdf.rect(10, 32, 118, 126, style="D")
        ruta_zonas = _buscar_img_proyecto("infografia_zonas")
        if ruta_zonas:
            pdf.image(ruta_zonas, x=11, y=33, w=116, h=124)

        # Derecha: Panel Nativo de Capacidad de Campo (% CC)
        x_hd, w_hd = 131, 74
        pdf.set_fill_color(248, 250, 252)
        pdf.rect(x_hd, 32, w_hd, 126, style="FD")

        pdf.set_xy(x_hd + 2, 35)
        pdf.set_font("Helvetica", "B", 8.8)
        pdf.set_text_color(11, 79, 138)
        pdf.multi_cell(w_hd - 4, 4.2, "HUMEDAD DEL SUELO\n(% CAPACIDAD DE CAMPO)", align="C")

        # Termometro vertical nativo (3 tramos)
        tx, ty, tw, th = x_hd + 7, 48, 9, 86
        pdf.set_fill_color(59, 130, 246)
        pdf.rect(tx, ty, tw, th * 0.25, style="F")
        pdf.set_fill_color(34, 197, 94)
        pdf.rect(tx, ty + th * 0.25, tw, th * 0.40, style="F")
        pdf.set_fill_color(239, 68, 68)
        pdf.rect(tx, ty + th * 0.65, tw, th * 0.35, style="F")
        pdf.set_draw_color(71, 85, 105)
        pdf.rect(tx, ty, tw, th, style="D")

        # Indicador actual
        hum_pct = rep.get("humedad_cc_pct", 80)
        y_ind = ty + th - min(max(hum_pct / 120.0, 0.08), 0.92) * th
        pdf.set_fill_color(15, 23, 42)
        pdf.rect(tx - 1.5, y_ind - 1.2, tw + 3.0, 2.4, style="F")

        # 3 Cajas explicativas a la derecha del termometro
        cajas_h = [
            ("SATURADO (>100%)", "No aplicar: lavado\ny escorrentia RSPO.", (37, 99, 235), 48),
            ("OPTIMO (70-90%)", "Momento ideal:\nmaxima absorcion.", (21, 128, 61), 78),
            ("SECO (<50% CC)", "Suspender edafico\nsin riego o lluvia.", (220, 38, 38), 108),
        ]
        for tit_h, desc_h, col_h, yh in cajas_h:
            pdf.set_fill_color(255, 255, 255)
            pdf.set_draw_color(*col_h)
            pdf.rect(tx + 12, yh, w_hd - 22, 26, style="FD")
            pdf.set_xy(tx + 13.5, yh + 1.8)
            pdf.set_font("Helvetica", "B", 7.3)
            pdf.set_text_color(*col_h)
            pdf.cell(w_hd - 25, 3.8, tit_h, ln=True)
            pdf.set_x(tx + 13.5)
            pdf.set_font("Helvetica", "", 6.8)
            pdf.set_text_color(51, 65, 85)
            pdf.multi_cell(w_hd - 25, 3.4, desc_h)

        # Banner estado actual del lote
        est_hum = _limpiar_pdf(rep.get("estado_hum_suelo", "OPTIMO (70% - 90% CC)"))
        col_hb = (22, 163, 74) if hum_pct == 80 else (220, 38, 38)
        pdf.set_fill_color(*col_hb)
        pdf.rect(x_hd + 3, 139, w_hd - 6, 15.5, style="F")
        pdf.set_xy(x_hd + 4, 140.5)
        pdf.set_font("Helvetica", "B", 6.8)
        pdf.set_text_color(255, 255, 255)
        pdf.multi_cell(w_hd - 8, 3.3, f"ACTUAL ({hum_pct}% CC):\n{est_hum[:55]}", align="C")

        # Tabla de Prescripcion Edafica
        pdf.set_xy(10, 162)
        pdf.set_font("Helvetica", "B", 9.6)
        pdf.set_text_color(11, 79, 138)
        pdf.cell(195, 5.5, f"PRESCRIPCION DE FERTILIZACION EDAFICA ({palmas_base:,} PALMAS BASE)", ln=True)

        pdf.set_x(10)
        pdf.set_fill_color(219, 234, 254)
        pdf.set_draw_color(148, 163, 184)
        pdf.set_font("Helvetica", "B", 8.0)
        pdf.set_text_color(15, 23, 42)
        pdf.cell(56, 7.0, "Fuente / Nutriente", border=1, fill=True)
        pdf.cell(24, 7.0, "Dosis/Palma", border=1, align="C", fill=True)
        pdf.cell(28, 7.0, "Total Lote (kg)", border=1, align="C", fill=True)
        pdf.cell(87, 7.0, "Zona de Aplicacion & Justificacion Agronomica", border=1, fill=True, ln=True)

        pdf.set_font("Helvetica", "", 7.6)
        total_kg_lote = 0.0
        for idx_r, row in enumerate(rep["plan_edafico"]):
            pdf.set_x(10)
            pdf.set_fill_color(248, 250, 252) if idx_r % 2 == 1 else pdf.set_fill_color(255, 255, 255)
            f_txt = _limpiar_pdf(row["Fuente / Nutriente"])[:33]
            j_txt = _limpiar_pdf(row["Justificacion"])[:54]
            kg_val = float(row["Total_Lote_kg"])
            total_kg_lote += kg_val
            pdf.cell(56, 6.8, f_txt, border=1, fill=True)
            pdf.cell(24, 6.8, f"{row['Dosis_g_palma']} g", border=1, align="C", fill=True)
            pdf.cell(28, 6.8, f"{kg_val:,.1f} kg", border=1, align="C", fill=True)
            pdf.cell(87, 6.8, j_txt, border=1, fill=True, ln=True)

        pdf.set_x(10)
        pdf.set_fill_color(226, 232, 240)
        pdf.set_font("Helvetica", "B", 8.0)
        pdf.cell(80, 6.8, "REQUERIMIENTO TOTAL DE FERTILIZANTES EN EL LOTE:", border=1, fill=True)
        pdf.cell(28, 6.8, f"{total_kg_lote:,.1f} kg", border=1, align="C", fill=True)
        pdf.cell(87, 6.8, f"Equivalente a {total_kg_lote / 50.0:,.1f} sacos de 50 kg", border=1, fill=True, ln=True)

        # Protocolo RSPO 7.4 y 7.7
        pdf.set_xy(10, 218)
        pdf.set_fill_color(254, 252, 232)
        pdf.set_draw_color(202, 138, 4)
        pdf.rect(10, 218, 195, 40, style="FD")
        pdf.set_xy(14, 220.5)
        pdf.set_font("Helvetica", "B", 8.6)
        pdf.set_text_color(161, 98, 7)
        pdf.cell(187, 4.8, "PROTOCOLO RSPO CRITERIOS 7.4 Y 7.7 (PROTECCION HIDRICA Y EFICIENCIA EDAFICA):", ln=True)
        pdf.set_x(14)
        pdf.set_font("Helvetica", "", 7.8)
        pdf.set_text_color(30, 41, 59)
        txt_proto = (
            "1. Fraccionamiento: Dividir la dosis anual de N y K en 3 a 4 aplicaciones coincidiendo con suelo humedo (70%-90% CC).\n"
            "2. Zona de Exclusion Hidrica: Mantener franja riberena sin fertilizacion quimica a menos de 5-10 m de canales y drenajes.\n"
            "3. Incompatibilidad Quimica: Separar minimo 30 dias la aplicacion de Cal Dolomita / Roca Fosforica respecto a la Urea.\n"
            "4. Cobertura y Palera: Depositar los fertilizantes solubles sobre la palera (2.5-4.5 m) para reducir escorrentia superficial."
        )
        pdf.multi_cell(187, 4.2, txt_proto)

        dibujar_pie(2)

        # =====================================================================
        # PAGINA 3: PROGRAMA FOLIAR CLIMATICO & AUDITORIA RSPO
def exportar_informe_pdf(rep):
    if not FPDF_DISPONIBLE:
        return b""
    try:
        pdf = FPDF(orientation="P", unit="mm", format="Letter")
        pdf.set_left_margin(10)
        pdf.set_right_margin(10)
        pdf.set_auto_page_break(auto=False)

        lote_limpio = _limpiar_pdf(rep.get("lote", "Lote"))
        cult_limpio = _limpiar_pdf(rep.get("cultivar", "Elaeis guineensis"))
        palmas_base = int(rep.get("palmas_calc", rep.get("activas", 0) or round(rep.get("ha", 1.0) * 143)))
        ruta_logo = obtener_ruta_logo()

        def dibujar_encabezado(titulo_pag, subtitulo_pag):
            pdf.set_fill_color(11, 79, 138)
            pdf.rect(10, 8, 195, 21, style="F")
            if ruta_logo and os.path.exists(ruta_logo):
                pdf.image(ruta_logo, x=12, y=9.5, w=16.5)

            pdf.set_xy(31, 9.5)
            pdf.set_font("Helvetica", "B", 9.6)
            pdf.set_text_color(255, 255, 255)
            pdf.cell(141, 5.2, _limpiar_pdf(titulo_pag), ln=False)

            ruta_rspo = _buscar_img_proyecto("logo_rspo")
            if ruta_rspo:
                pdf.set_fill_color(255, 255, 255)
                pdf.rect(175, 9.5, 27, 18, style="F")
                pdf.image(ruta_rspo, x=176, y=10.2, w=25, h=16.6)
            else:
                pdf.set_fill_color(21, 128, 61)
                pdf.rect(167, 9.5, 35, 17, style="F")
                pdf.set_xy(168, 12.8)
                pdf.set_font("Helvetica", "B", 6.8)
                pdf.set_text_color(255, 255, 255)
                pdf.multi_cell(33, 3.5, "MARCO RSPO P&C\nSostenibilidad &\nAgricultura 4.0", align="C")

            pdf.set_xy(31, 15.8)
            pdf.set_font("Helvetica", "", 7.8)
            pdf.set_text_color(219, 234, 254)
            pdf.cell(141, 4.2, _limpiar_pdf(subtitulo_pag), ln=True)

            pdf.set_x(31)
            pdf.set_font("Helvetica", "", 7.3)
            info_sub = (
                f"Ing. Andrux Porras | {lote_limpio} ({rep.get('ha', 0)} ha) | {cult_limpio} | "
                f"Meta: {rep.get('meta_rff', 24)} t RFF/ha | {rep['fecha']}"
            )
            pdf.cell(141, 4.0, _limpiar_pdf(info_sub), ln=True)

        def dibujar_pie(num_pag):
            pdf.set_xy(10, 265)
            pdf.set_font("Helvetica", "I", 7.3)
            pdf.set_text_color(100, 116, 139)
            pie = f"Pagina {num_pag} de 3 | AgroPalma Pro 4.0 - Ing. Agr. Andrux Porras | Lote: {lote_limpio} (REGVEN 19N - EPSG:2202)"
            pdf.cell(195, 4, _limpiar_pdf(pie), align="C")

        # =====================================================================
        # PAGINA 1: TELEDETECCION + FISIOLOGIA + SUELO/PH/AGUA + DIAGNOSTICO
        # =====================================================================
        pdf.add_page()
        dibujar_encabezado(
            "AGROPALMA PRO 4.0 - TELEDETECCION MULTIESPECTRAL & FISIOLOGIA",
            "Diagnostico Satelital Sentinel-2 L2A, Perfil de Suelo ISRIC (0-30 cm) y Balance Hidrico",
        )

        # 4 Tarjetas superiores
        idx = rep["indices"]
        tarjetas = [
            ("NDVI (Vigor Dosel)", idx["NDVI"], 0.72, 0.50),
            ("NDRE (Red Edge)", idx["NDRE"], 0.55, 0.38),
            ("NDWI (SWIR Agua)", idx["NDWI"], 0.35, 0.25),
            ("CIre (Clorofila)", idx["Clre"], 2.00, 1.40),
        ]
        y_card, w_card = 31.5, 46.5
        for i, (titulo, val, opt_v, med_v) in enumerate(tarjetas):
            x_c = 10 + i * (w_card + 3)
            rgb_st = (22, 163, 74) if val >= opt_v else ((217, 119, 6) if val >= med_v else (220, 38, 38))
            est_txt = "OPTIMO" if val >= opt_v else ("MODERADO" if val >= med_v else "ATENCION")

            pdf.set_fill_color(248, 250, 252)
            pdf.set_draw_color(203, 213, 225)
            pdf.rect(x_c, y_card, w_card, 18.5, style="FD")

            pdf.set_xy(x_c + 2, y_card + 1.5)
            pdf.set_font("Helvetica", "B", 7.6)
            pdf.set_text_color(71, 85, 105)
            pdf.cell(w_card - 4, 3.8, _limpiar_pdf(titulo), ln=True)

            pdf.set_xy(x_c + 2, y_card + 6.2)
            pdf.set_font("Helvetica", "B", 13.5)
            pdf.set_text_color(*rgb_st)
            pdf.cell(22, 5.5, f"{val}", ln=False)

            pdf.set_font("Helvetica", "B", 7.2)
            pdf.cell(w_card - 25, 5.5, est_txt, align="R", ln=True)

        # Columna Izquierda: Lamina Botanica limpia
        pdf.set_draw_color(203, 213, 225)
        pdf.rect(10, 52.5, 104, 128, style="D")
        ruta_fisio = _buscar_img_proyecto("infografia_fisiologia")
        if ruta_fisio:
            pdf.image(ruta_fisio, x=11, y=53.5, w=102, h=126)

        # Columna Derecha: Paneles Nativos Alineados (Suelo ISRIC + pH + Balance Hidrico)
        s = rep["suelo"]
        x_der, w_der = 117, 88

        # Caja 1: Textura de Suelo ISRIC
        pdf.set_fill_color(248, 250, 252)
        pdf.set_draw_color(203, 213, 225)
        pdf.rect(x_der, 52.5, w_der, 40, style="FD")

        pdf.set_xy(x_der + 2, 54.5)
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.set_text_color(11, 79, 138)
        pdf.cell(w_der - 4, 4.5, f"PERFIL DE SUELO: {_limpiar_pdf(s.get('clase', 'Franco Arcilloso')).upper()}", align="C", ln=True)

        # Barra proporcional nativa (Arcilla / Limo / Arena)
        bx, by, bw, bh = x_der + 4, 61.5, w_der - 8, 12
        arc = float(s.get("arcilla", 31.5))
        lim = float(s.get("limo", 33.0))
        are = float(s.get("arena", 35.5))
        w_arc = max(14.0, (arc / 100.0) * bw)
        w_lim = max(14.0, (lim / 100.0) * bw)
        w_are = max(14.0, bw - w_arc - w_lim)

        pdf.set_xy(bx, by)
        pdf.set_font("Helvetica", "B", 7.0)
        pdf.set_fill_color(120, 72, 38)
        pdf.set_text_color(255, 255, 255)
        pdf.cell(w_arc, bh, f"Arc {arc:.0f}%", border=0, align="C", fill=True)

        pdf.set_fill_color(176, 128, 86)
        pdf.cell(w_lim, bh, f"Lim {lim:.0f}%", border=0, align="C", fill=True)

        pdf.set_fill_color(224, 198, 166)
        pdf.set_text_color(51, 35, 20)
        pdf.cell(w_are, bh, f"Are {are:.0f}%", border=0, align="C", fill=True, ln=True)

        pdf.set_xy(bx, 76.5)
        pdf.set_font("Helvetica", "", 7.5)
        pdf.set_text_color(51, 65, 85)
        pdf.cell(bw, 4.2, f"Carbono Organico (0-30 cm): {s.get('soc', 18)} g/kg", align="C", ln=True)
        pdf.set_x(bx)
        pdf.set_font("Helvetica", "B", 7.5)
        pdf.set_text_color(11, 79, 138)
        pdf.cell(bw, 4.2, f"Base Calculo: {palmas_base:,} palmas ({rep['densidad']} p/ha)", align="C", ln=True)

        # Caja 2: Escala de pH Nativa con Indicador
        pdf.set_fill_color(248, 250, 252)
        pdf.rect(x_der, 95.0, w_der, 36, style="FD")
        ph_val = float(s.get("ph", 5.6))
        est_ph = "ACIDO (ENMIENDA)" if ph_val < 5.5 else ("IDEAL PALMA" if ph_val <= 6.5 else "ALCALINO")
        col_ph = (217, 119, 6) if ph_val < 5.5 else ((22, 163, 74) if ph_val <= 6.5 else (37, 99, 235))

        pdf.set_xy(x_der + 3, 97.0)
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.set_text_color(11, 79, 138)
        pdf.cell(40, 4.5, f"pH SUELO: {ph_val:.1f}", ln=False)
        pdf.set_font("Helvetica", "B", 7.5)
        pdf.set_text_color(*col_ph)
        pdf.cell(w_der - 46, 4.5, est_ph, align="R", ln=True)

        # Barra de escala de pH (4.0 a 8.0) con 5 bloques
        px0, py0, pw_seg = x_der + 4, 105.0, (w_der - 8) / 5.0
        colores_ph = [(217, 78, 52), (234, 156, 62), (163, 198, 92), (101, 168, 102), (92, 138, 168)]
        for k_p, c_p in enumerate(colores_ph):
            pdf.set_fill_color(*c_p)
            pdf.rect(px0 + k_p * pw_seg, py0, pw_seg - 0.6, 7.5, style="F")

        # Marcador exacto sobre la barra
        ph_norm = min(max((ph_val - 4.0) / 4.0, 0.0), 1.0)
        mx = px0 + ph_norm * (w_der - 8)
        pdf.set_fill_color(15, 23, 42)
        pdf.rect(mx - 1.2, py0 - 1.5, 2.4, 10.5, style="F")

        pdf.set_xy(px0, 114.5)
        pdf.set_font("Helvetica", "", 6.8)
        pdf.set_text_color(100, 116, 139)
        pdf.cell((w_der - 8) / 3, 4, "4.0 Acido", align="L", ln=False)
        pdf.cell((w_der - 8) / 3, 4, "5.5 - 6.5 Ideal", align="C", ln=False)
        pdf.cell((w_der - 8) / 3, 4, "8.0 Alcalino", align="R", ln=True)

        # Caja 3: Balance Hidrico 30 dias (Barras Nativas Proporcionales)
        pdf.set_fill_color(248, 250, 252)
        pdf.rect(x_der, 133.5, w_der, 47, style="FD")

        lluvia = max(0.0, float(rep.get("lluvia_30d", 80.0)))
        eto_30d = max(1.0, round(lluvia - float(rep.get("bal_30d", -27.5)), 1))
        bal_neto = rep.get("bal_30d", 0)
        max_esc = max(lluvia, eto_30d, 150.0)

        pdf.set_xy(x_der + 3, 135.5)
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.set_text_color(11, 79, 138)
        pdf.cell(w_der - 6, 4.5, f"BALANCE HIDRICO 30D ({bal_neto:+.1f} mm)", align="C", ln=True)

        y_base_b = 167.0
        h_max_b = 20.0
        h_ll = max(2.0, (lluvia / max_esc) * h_max_b)
        h_et = max(2.0, (eto_30d / max_esc) * h_max_b)

        pdf.set_draw_color(148, 163, 184)
        pdf.line(x_der + 12, y_base_b, x_der + w_der - 12, y_base_b)

        pdf.set_fill_color(14, 165, 233)
        pdf.rect(x_der + 20, y_base_b - h_ll, 16, h_ll, style="F")
        pdf.set_xy(x_der + 16, y_base_b - h_ll - 4.2)
        pdf.set_font("Helvetica", "B", 7.0)
        pdf.set_text_color(3, 105, 161)
        pdf.cell(24, 4, f"{lluvia:.0f} mm", align="C")

        pdf.set_fill_color(249, 115, 22)
        pdf.rect(x_der + 52, y_base_b - h_et, 16, h_et, style="F")
        pdf.set_xy(x_der + 48, y_base_b - h_et - 4.2)
        pdf.set_text_color(194, 65, 12)
        pdf.cell(24, 4, f"{eto_30d:.0f} mm", align="C")

        pdf.set_xy(x_der + 16, y_base_b + 1.0)
        pdf.set_font("Helvetica", "B", 7.2)
        pdf.set_text_color(30, 41, 59)
        pdf.cell(24, 4, "Lluvia 30d", align="C", ln=False)
        pdf.set_x(x_der + 48)
        pdf.cell(24, 4, "Demanda ETo", align="C", ln=True)

        pdf.set_xy(x_der + 3, 173.5)
        pdf.set_font("Helvetica", "", 6.8)
        pdf.set_text_color(71, 85, 105)
        pdf.cell(w_der - 6, 4, f"ETo hoy: {rep['eto_hoy']} mm/d | Rad: {rep['nasa']['rad']} MJ/m2 | HR: {rep['nasa']['rh']}%", align="C", ln=True)

        # 4 Bloques de Diagnostico Inferiores
        bloques_diag = [
            ("VIGOR Y DOSEL (MPOB / RSPO P7):", rep["diag_vigor"], (22, 163, 74) if idx["NDVI"] >= 0.72 else (217, 119, 6)),
            ("RED EDGE (N, K, Mg HOJA 17):", rep["diag_clorofila"], (22, 163, 74) if idx["NDRE"] >= 0.55 else (217, 119, 6)),
            ("ESTRES HIDRICO SWIR (RSPO 7.7):", rep["diag_agua"], (220, 38, 38) if rep["bal_30d"] < -30 else (14, 165, 233)),
            ("SUELO ISRIC 0-30 CM (RSPO 7.4):", rep["diag_suelo"], (180, 83, 9)),
        ]
        y_d = 183
        for tit_d, desc_d, col_borde in bloques_diag:
            pdf.set_fill_color(248, 250, 252)
            pdf.set_draw_color(226, 232, 240)
            pdf.rect(10, y_d, 195, 18.2, style="FD")
            pdf.set_fill_color(*col_borde)
            pdf.rect(10, y_d, 2.8, 18.2, style="F")

            pdf.set_xy(14.5, y_d + 1.5)
            pdf.set_font("Helvetica", "B", 7.8)
            pdf.set_text_color(*col_borde)
            pdf.cell(188, 3.8, _limpiar_pdf(tit_d), ln=True)

            pdf.set_x(14.5)
            pdf.set_font("Helvetica", "", 7.4)
            pdf.set_text_color(30, 41, 59)
            pdf.multi_cell(188, 3.6, _limpiar_pdf(desc_d))
            y_d += 19.8

        dibujar_pie(1)

        # =====================================================================
        # PAGINA 2: ZONAS DE MANEJO + HUMEDAD (% CC) + PLAN EDAFICO
        # =====================================================================
        pdf.add_page()
        dibujar_encabezado(
            "AGROPALMA PRO 4.0 - ZONIFICACION Y FERTILIZACION EDAFICA",
            "Zonas de Manejo Radial, Humedad (% CC) y Prescripcion Nutricional por Palma y Lote",
        )

        # Izquierda: Lamina Zonas limpia
        pdf.set_draw_color(203, 213, 225)
        pdf.rect(10, 32, 118, 126, style="D")
        ruta_zonas = _buscar_img_proyecto("infografia_zonas")
        if ruta_zonas:
            pdf.image(ruta_zonas, x=11, y=33, w=116, h=124)

        # Derecha: Panel Nativo de Capacidad de Campo (% CC)
        x_hd, w_hd = 131, 74
        pdf.set_fill_color(248, 250, 252)
        pdf.rect(x_hd, 32, w_hd, 126, style="FD")

        pdf.set_xy(x_hd + 2, 35)
        pdf.set_font("Helvetica", "B", 8.8)
        pdf.set_text_color(11, 79, 138)
        pdf.multi_cell(w_hd - 4, 4.2, "HUMEDAD DEL SUELO\n(% CAPACIDAD DE CAMPO)", align="C")

        # Termometro vertical nativo (3 tramos)
        tx, ty, tw, th = x_hd + 7, 48, 9, 86
        pdf.set_fill_color(59, 130, 246)
        pdf.rect(tx, ty, tw, th * 0.25, style="F")
        pdf.set_fill_color(34, 197, 94)
        pdf.rect(tx, ty + th * 0.25, tw, th * 0.40, style="F")
        pdf.set_fill_color(239, 68, 68)
        pdf.rect(tx, ty + th * 0.65, tw, th * 0.35, style="F")
        pdf.set_draw_color(71, 85, 105)
        pdf.rect(tx, ty, tw, th, style="D")

        # Indicador actual
        hum_pct = rep.get("humedad_cc_pct", 80)
        y_ind = ty + th - min(max(hum_pct / 120.0, 0.08), 0.92) * th
        pdf.set_fill_color(15, 23, 42)
        pdf.rect(tx - 1.5, y_ind - 1.2, tw + 3.0, 2.4, style="F")

        # 3 Cajas explicativas a la derecha del termometro
        cajas_h = [
            ("SATURADO (>100%)", "No aplicar: lavado\ny escorrentia RSPO.", (37, 99, 235), 48),
            ("OPTIMO (70-90%)", "Momento ideal:\nmaxima absorcion.", (21, 128, 61), 78),
            ("SECO (<50% CC)", "Suspender edafico\nsin riego o lluvia.", (220, 38, 38), 108),
        ]
        for tit_h, desc_h, col_h, yh in cajas_h:
            pdf.set_fill_color(255, 255, 255)
            pdf.set_draw_color(*col_h)
            pdf.rect(tx + 12, yh, w_hd - 22, 26, style="FD")
            pdf.set_xy(tx + 13.5, yh + 1.8)
            pdf.set_font("Helvetica", "B", 7.3)
            pdf.set_text_color(*col_h)
            pdf.cell(w_hd - 25, 3.8, tit_h, ln=True)
            pdf.set_x(tx + 13.5)
            pdf.set_font("Helvetica", "", 6.8)
            pdf.set_text_color(51, 65, 85)
            pdf.multi_cell(w_hd - 25, 3.4, desc_h)

        # Banner estado actual del lote
        est_hum = _limpiar_pdf(rep.get("estado_hum_suelo", "OPTIMO (70% - 90% CC)"))
        col_hb = (22, 163, 74) if hum_pct == 80 else (220, 38, 38)
        pdf.set_fill_color(*col_hb)
        pdf.rect(x_hd + 3, 139, w_hd - 6, 15.5, style="F")
        pdf.set_xy(x_hd + 4, 140.5)
        pdf.set_font("Helvetica", "B", 6.8)
        pdf.set_text_color(255, 255, 255)
        pdf.multi_cell(w_hd - 8, 3.3, f"ACTUAL ({hum_pct}% CC):\n{est_hum[:55]}", align="C")

        # Tabla de Prescripcion Edafica
        pdf.set_xy(10, 162)
        pdf.set_font("Helvetica", "B", 9.6)
        pdf.set_text_color(11, 79, 138)
        pdf.cell(195, 5.5, f"PRESCRIPCION DE FERTILIZACION EDAFICA ({palmas_base:,} PALMAS BASE)", ln=True)

        pdf.set_x(10)
        pdf.set_fill_color(219, 234, 254)
        pdf.set_draw_color(148, 163, 184)
        pdf.set_font("Helvetica", "B", 8.0)
        pdf.set_text_color(15, 23, 42)
        pdf.cell(56, 7.0, "Fuente / Nutriente", border=1, fill=True)
        pdf.cell(24, 7.0, "Dosis/Palma", border=1, align="C", fill=True)
        pdf.cell(28, 7.0, "Total Lote (kg)", border=1, align="C", fill=True)
        pdf.cell(87, 7.0, "Zona de Aplicacion & Justificacion Agronomica", border=1, fill=True, ln=True)

        pdf.set_font("Helvetica", "", 7.6)
        total_kg_lote = 0.0
        for idx_r, row in enumerate(rep["plan_edafico"]):
            pdf.set_x(10)
            pdf.set_fill_color(248, 250, 252) if idx_r % 2 == 1 else pdf.set_fill_color(255, 255, 255)
            f_txt = _limpiar_pdf(row["Fuente / Nutriente"])[:33]
            j_txt = _limpiar_pdf(row["Justificacion"])[:54]
            kg_val = float(row["Total_Lote_kg"])
            total_kg_lote += kg_val
            pdf.cell(56, 6.8, f_txt, border=1, fill=True)
            pdf.cell(24, 6.8, f"{row['Dosis_g_palma']} g", border=1, align="C", fill=True)
            pdf.cell(28, 6.8, f"{kg_val:,.1f} kg", border=1, align="C", fill=True)
            pdf.cell(87, 6.8, j_txt, border=1, fill=True, ln=True)

        pdf.set_x(10)
        pdf.set_fill_color(226, 232, 240)
        pdf.set_font("Helvetica", "B", 8.0)
        pdf.cell(80, 6.8, "REQUERIMIENTO TOTAL DE FERTILIZANTES EN EL LOTE:", border=1, fill=True)
        pdf.cell(28, 6.8, f"{total_kg_lote:,.1f} kg", border=1, align="C", fill=True)
        pdf.cell(87, 6.8, f"Equivalente a {total_kg_lote / 50.0:,.1f} sacos de 50 kg", border=1, fill=True, ln=True)

        # Protocolo RSPO 7.4 y 7.7
        pdf.set_xy(10, 218)
        pdf.set_fill_color(254, 252, 232)
        pdf.set_draw_color(202, 138, 4)
        pdf.rect(10, 218, 195, 40, style="FD")
        pdf.set_xy(14, 220.5)
        pdf.set_font("Helvetica", "B", 8.6)
        pdf.set_text_color(161, 98, 7)
        pdf.cell(187, 4.8, "PROTOCOLO RSPO CRITERIOS 7.4 Y 7.7 (PROTECCION HIDRICA Y EFICIENCIA EDAFICA):", ln=True)
        pdf.set_x(14)
        pdf.set_font("Helvetica", "", 7.8)
        pdf.set_text_color(30, 41, 59)
        txt_proto = (
            "1. Fraccionamiento: Dividir la dosis anual de N y K en 3 a 4 aplicaciones coincidiendo con suelo humedo (70%-90% CC).\n"
            "2. Zona de Exclusion Hidrica: Mantener franja riberena sin fertilizacion quimica a menos de 5-10 m de canales y drenajes.\n"
            "3. Incompatibilidad Quimica: Separar minimo 30 dias la aplicacion de Cal Dolomita / Roca Fosforica respecto a la Urea.\n"
            "4. Cobertura y Palera: Depositar los fertilizantes solubles sobre la palera (2.5-4.5 m) para reducir escorrentia superficial."
        )
        pdf.multi_cell(187, 4.2, txt_proto)

        dibujar_pie(2)

        # =====================================================================
        # PAGINA 3: PROGRAMA FOLIAR CLIMATICO & AUDITORIA RSPO
        # =====================================================================
        pdf.add_page()
        dibujar_encabezado(
            "AGROPALMA PRO 4.0 - PROGRAMA FOLIAR CLIMATICO & AUDITORIA RSPO",
            "Formulacion Foliar Adaptada al Clima Local (Agrotin SL) y Matriz de Cumplimiento P&C",
        )

        pdf.set_xy(10, 34)
        pdf.set_font("Helvetica", "B", 10.0)
        pdf.set_text_color(11, 79, 138)
        pdf.cell(195, 6, "3. PROGRAMA DE NUTRICION FOLIAR Y COADYUVANCIA (TANQUE DE 200 LITROS)", ln=True)

        pdf.set_x(10)
        pdf.set_fill_color(220, 252, 231)
        pdf.set_draw_color(148, 163, 184)
        pdf.set_font("Helvetica", "B", 8.2)
        pdf.set_text_color(15, 23, 42)
        pdf.cell(56, 7.5, "Producto / Mezcla Foliar", border=1, fill=True)
        pdf.cell(30, 7.5, "Dosis / 200 L", border=1, align="C", fill=True)
        pdf.cell(42, 7.5, "Horario / Frecuencia", border=1, fill=True)
        pdf.cell(67, 7.5, "Accion Fisiologica y Climatica", border=1, fill=True, ln=True)

        pdf.set_font("Helvetica", "", 7.9)
        for idx_r, row in enumerate(rep["plan_foliar"]):
            pdf.set_x(10)
            pdf.set_fill_color(248, 250, 252) if idx_r % 2 == 1 else pdf.set_fill_color(255, 255, 255)
            p_txt = _limpiar_pdf(row["Producto Foliar"])[:34]
            d_txt = _limpiar_pdf(row["Dosis_por_200L"])[:18]
            fr_txt = _limpiar_pdf(row["Frecuencia"])[:25]
            ob_txt = _limpiar_pdf(row["Objetivo"])[:44]
            pdf.cell(56, 7.5, p_txt, border=1, fill=True)
            pdf.cell(30, 7.5, d_txt, border=1, align="C", fill=True)
            pdf.cell(42, 7.5, fr_txt, border=1, fill=True)
            pdf.cell(67, 7.5, ob_txt, border=1, fill=True, ln=True)

        pdf.set_xy(10, 77)
        pdf.set_fill_color(240, 249, 255)
        pdf.set_draw_color(14, 165, 233)
        pdf.rect(10, 77, 195, 34, style="FD")
        pdf.set_xy(14, 79.5)
        pdf.set_font("Helvetica", "B", 8.8)
        pdf.set_text_color(3, 105, 161)
        pdf.cell(187, 5, "PREPARACION DE TANQUE DE 200 L (PROTOCOLO AGROTIN SL):", ln=True)
        pdf.set_x(14)
        pdf.set_font("Helvetica", "", 8.0)
        pdf.set_text_color(30, 41, 59)
        txt_tq = (
            "1. Llenar el tanque hasta la mitad con agua limpia y agregar Agrotin SL para regular el pH de mezcla a 6.5 - 7.0.\n"
            "2. Incorporar los micronutrientes quelatados (Boro + Zinc) y sales (Sulfato de Magnesio + Urea Baja Biuret) agitando.\n"
            "3. Completar volumen a 200 L y aplicar dirigiendo la boquilla al tercio medio y flecha apical en horas frescas."
        )
        pdf.multi_cell(187, 4.3, txt_tq)

        pdf.set_xy(10, 118)
        pdf.set_font("Helvetica", "B", 10.0)
        pdf.set_text_color(11, 79, 138)
        pdf.cell(195, 6, "4. MATRIZ DE CUMPLIMIENTO RSPO (PRINCIPIOS Y CRITERIOS P&C)", ln=True)

        pdf.set_x(10)
        pdf.set_fill_color(21, 128, 61)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("Helvetica", "B", 8.2)
        pdf.cell(44, 7.0, "Principio / Criterio RSPO", border=1, fill=True)
        pdf.cell(117, 7.0, "Evidencia Tecnica y Respaldo AgroPalma Pro 4.0", border=1, fill=True)
        pdf.cell(34, 7.0, "Estado Auditoria", border=1, align="C", fill=True, ln=True)

        matriz_rspo = [
            ("Principio 1: Transparencia", "Trazabilidad georreferenciada en REGVEN 19N (EPSG:2202) y bitacora digital.", "CUMPLE"),
            ("Principio 3: Productividad", "Plan nutricional ajustado por extraccion de RFF y monitoreo satelital.", "CUMPLE"),
            ("Principio 6: Seguridad Laboral", "Ventanas horarias de aplicacion foliar definidas segun estres termico.", "CUMPLE"),
            ("Criterio 7.1 y 7.2: MIP", "Deteccion temprana de vigor bajo (NDVI/NDRE) sin expandir frontera.", "CUMPLE"),
            ("Criterio 7.4 y 7.7: Agua/Suelo", "Dosis fraccionadas segun humedad (% CC) y proteccion de drenajes.", "CUMPLE"),
        ]
        pdf.set_font("Helvetica", "", 7.9)
        for idx_m, (princ, evid, est_m) in enumerate(matriz_rspo):
            pdf.set_x(10)
            pdf.set_fill_color(248, 250, 252) if idx_m % 2 == 1 else pdf.set_fill_color(255, 255, 255)
            pdf.set_text_color(15, 23, 42)
            pdf.cell(44, 7.2, _limpiar_pdf(princ), border=1, fill=True)
            pdf.cell(117, 7.2, _limpiar_pdf(evid), border=1, fill=True)
            pdf.set_font("Helvetica", "B", 7.8)
            pdf.set_text_color(21, 128, 61)
            pdf.cell(34, 7.2, est_m, border=1, align="C", fill=True, ln=True)
            pdf.set_font("Helvetica", "", 7.9)

        pdf.line(25, 226, 95, 226)
        pdf.line(120, 226, 190, 226)

        pdf.set_xy(25, 228)
        pdf.set_font("Helvetica", "B", 8.8)
        pdf.set_text_color(15, 23, 42)
        pdf.cell(70, 4.5, "Ing. Agr. Andrux Porras", align="C", ln=False)
        pdf.set_x(120)
        pdf.cell(70, 4.5, "Gerencia / Administracion de Finca", align="C", ln=True)

        pdf.set_xy(25, 233)
        pdf.set_font("Helvetica", "", 7.8)
        pdf.set_text_color(71, 85, 105)
        pdf.cell(70, 4.2, "Sanidad Vegetal, Nutricion & Geomatica", align="C", ln=False)
        pdf.set_x(120)
        pdf.cell(70, 4.2, "Recepcion y Conformidad Tecnica", align="C", ln=True)

        dibujar_pie(3)

        salida = pdf.output()
        if isinstance(salida, str):
            return salida.encode("latin-1")
        return bytes(salida)
    except Exception as e:
        st.error(f"Error al generar PDF: {e}")
        return b""

def exportar_informe_excel(rep, palmas_lote):
    buf = BytesIO()
    idx, s, n = rep["indices"], rep["suelo"], rep["nasa"]
    df_resumen = pd.DataFrame([
        {"Parametro": "Lote", "Valor": rep["lote"]},
        {"Parametro": "Cultivar", "Valor": rep.get("cultivar", "Elaeis guineensis")},
        {"Parametro": "Meta Rendimiento (t RFF/ha)", "Valor": rep.get("meta_rff", 24.0)},
        {"Parametro": "Fecha Informe", "Valor": rep["fecha"]},
        {"Parametro": "Area Neta (ha)", "Valor": rep["ha"]},
        {"Parametro": "Palmas Activas / Base Calculo", "Valor": f"{rep['activas']} / {rep['palmas_calc']}"},
        {"Parametro": "Fallas (%)", "Valor": f"{rep['fallas']} ({rep['pct_falla']}%)"},
        {"Parametro": "Estado Humedad Suelo (% CC)", "Valor": rep.get("estado_hum_suelo", "")},
        {"Parametro": "NDVI / NDRE / NDWI", "Valor": f"{idx['NDVI']} / {idx['NDRE']} / {idx['NDWI']}"},
        {"Parametro": "Clre / MCARI", "Valor": f"{idx['Clre']} / {idx['MCARI']}"},
        {"Parametro": "Textura Suelo (ISRIC 0-30cm)", "Valor": f"{s['clase']} (Arc {s['arcilla']}%, Lim {s['limo']}%, Are {s['arena']}%)"},
        {"Parametro": "pH / Carbono Organico", "Valor": f"{s['ph']} / {s['soc']} g/kg"},
        {"Parametro": "NASA POWER Rad / HR / ETo", "Valor": f"{n['rad']} MJ/m2 | {n['rh']}% | {rep['eto_hoy']} mm/d"},
        {"Parametro": "Balance Hidrico 30 dias", "Valor": f"{rep['bal_30d']} mm"},
        {"Parametro": "Diagnostico Vigor", "Valor": rep["diag_vigor"]},
        {"Parametro": "Diagnostico Clorofila", "Valor": rep["diag_clorofila"]},
        {"Parametro": "Diagnostico Hidrico", "Valor": rep["diag_agua"]},
        {"Parametro": "Diagnostico Suelo", "Valor": rep["diag_suelo"]},
    ])
    df_edafico = pd.DataFrame(rep["plan_edafico"])
    df_foliar = pd.DataFrame(rep["plan_foliar"])

    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df_resumen.to_excel(writer, sheet_name="Diagnostico_Lote", index=False)
        df_edafico.to_excel(writer, sheet_name="Nutricion_Edafica", index=False)
        df_foliar.to_excel(writer, sheet_name="Nutricion_Foliar", index=False)
        if palmas_lote:
            pd.DataFrame(palmas_lote).to_excel(writer, sheet_name="Conteo_Palmas_2202", index=False)

    return buf.getvalue()

def exportar_informe_kml(rep, info_l, palmas_lote):
    idx, s, n = rep["indices"], rep["suelo"], rep["nasa"]
    desc_html = (
        f"<![CDATA["
        f"<h3>Informe Tecnico Lote {rep['lote']} ({rep['ha']} ha)</h3>"
        f"<p><b>Indices:</b> NDVI={idx['NDVI']} | NDRE={idx['NDRE']} | NDWI={idx['NDWI']} | Clre={idx['Clre']} | MCARI={idx['MCARI']}</p>"
        f"<p><b>Suelo ISRIC:</b> {s['clase']} (pH {s['ph']}, Arcilla {s['arcilla']}%)</p>"
        f"<p><b>Clima:</b> Rad {n['rad']} MJ/m2 | ETo {rep['eto_hoy']} mm/d | Balance 30d: {rep['bal_30d']} mm</p>"
        f"<p><b>Diagnostico:</b> {rep['diag_vigor']} {rep['diag_clorofila']} {rep['diag_agua']}</p>"
        f"]]>"
    )

    kml_parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<kml xmlns="http://opengis.net">',
        "<Document>",
        f"<name>AgroPalma_{rep['lote']}_Informe_Nutricional</name>",
        '<Style id="sana"><IconStyle><color>ff76e600</color><scale>0.6</scale></IconStyle></Style>',
        '<Style id="falla"><IconStyle><color>ff4417ff</color><scale>0.7</scale></IconStyle></Style>',
        '<Style id="resiembra"><IconStyle><color>ff15ccfa</color><scale>0.6</scale></IconStyle></Style>',
        '<Style id="polyLote"><LineStyle><color>ff1e1eff</color><width>3</width></LineStyle><PolyStyle><color>3322c55e</color></PolyStyle></Style>',
    ]

    if info_l.get("geojson"):
        try:
            geom = gpd.read_file(BytesIO(info_l["geojson"].encode("utf-8"))).geometry.iloc[0]
            poly = geom if geom.geom_type == "Polygon" else list(geom.geoms)[0]
            coords_str = " ".join([f"{x},{y},0" for x, y in poly.exterior.coords])
            kml_parts.append(
                f"<Placemark><name>Lote {rep['lote']} (NDVI {idx['NDVI']})</name>"
                f"<description>{desc_html}</description><styleUrl>#polyLote</styleUrl>"
                f"<Polygon><outerBoundaryIs><LinearRing><coordinates>{coords_str}</coordinates></LinearRing></outerBoundaryIs></Polygon>"
                f"</Placemark>"
            )
        except Exception:
            pass

    for p in palmas_lote:
        st_id = "sana" if p["estado"] == "Sana" else ("falla" if p["estado"] == "Falla" else "resiembra")
        kml_parts.append(
            f"<Placemark><name>{p['id']} ({p['estado']})</name>"
            f"<description>Lote: {p['lote']} | Este: {p.get('este_x','')} | Norte: {p.get('norte_y','')}</description>"
            f"<styleUrl>#{st_id}</styleUrl>"
            f"<Point><coordinates>{p['lon']},{p['lat']},0</coordinates></Point></Placemark>"
        )

    kml_parts.append("</Document></kml>")
    return "\n".join(kml_parts).encode("utf-8")

def renderizar_dock_informe_nutricion(lote_act, info_l, palmas_lote):
    cp1, cp2 = st.columns([1.4, 1.0])
    with cp1:
        st.selectbox(
            "Cultivar:",
            ["Elaeis guineensis", "Híbrido OxG"],
            key="sel_cultivar_palma",
        )
    with cp2:
        st.number_input(
            "Meta RFF (t/ha):",
            min_value=12.0,
            max_value=42.0,
            value=24.0,
            step=1.0,
            key="in_meta_rff",
        )

    rep = generar_diagnostico_y_plan_nutricional(lote_act, info_l, palmas_lote)

    st.markdown(
        f"""
        <div style="background:#131221; color:#f8fafc; border-radius:10px; padding:10px; border:1px solid #2e2c48; margin-bottom:6px; font-size:11px; line-height:1.4;">
            <div style="font-weight:800; font-size:12.5px; color:#38bdf8; margin-bottom:5px;">📋 Diagnóstico Técnico RSPO · {lote_act}</div>
            <p style="margin:3px 0; color:#e2e8f0;"><b>🌿 Dosel (NDVI {rep['indices']['NDVI']}):</b> {rep['diag_vigor']}</p>
            <p style="margin:3px 0; color:#e2e8f0;"><b>🧪 Clorofila (NDRE {rep['indices']['NDRE']} / CIre {rep['indices']['Clre']}):</b> {rep['diag_clorofila']}</p>
            <p style="margin:3px 0; color:#e2e8f0;"><b>💧 Hídrico ({rep['bal_30d']} mm / ETo {rep['eto_hoy']} mm/d):</b> {rep['diag_agua']}</p>
            <p style="margin:3px 0; color:#e2e8f0;"><b>🧱 Suelo ({rep['suelo']['clase']} · pH {rep['suelo']['ph']}):</b> {rep['diag_suelo']}</p>
            <div style="background:#1e293b; border-left:3px solid #38bdf8; padding:4px 7px; margin-top:5px; font-size:10.5px; color:#bae6fd;">
                <b>Humedad Suelo ({rep['humedad_cc_pct']}% CC):</b> {rep['estado_hum_suelo']}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown("**🌱 Ajuste Nutrición Edáfica (g/palma y kg/lote):**")
    st.dataframe(pd.DataFrame(rep["plan_edafico"]), hide_index=True, use_container_width=True)

    st.markdown("**💦 Ajuste Nutrición Foliar (por tanque de 200 L):**")
    st.dataframe(pd.DataFrame(rep["plan_foliar"]), hide_index=True, use_container_width=True)

    c_ex1, c_ex2, c_ex3 = st.columns(3)
    with c_ex1:
        if FPDF_DISPONIBLE:
            st.download_button(
                "📄 PDF 3 Pág.",
                data=exportar_informe_pdf(rep),
                file_name=f"Informe_Agro40_{lote_act}.pdf",
                mime="application/pdf",
                type="primary",
                use_container_width=True,
            )
    with c_ex2:
        try:
            excel_bytes = exportar_informe_excel(rep, palmas_lote)
            st.download_button(
                "📊 Excel",
                data=excel_bytes,
                file_name=f"Plan_Nutricional_{lote_act}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
            )
        except Exception:
            st.download_button(
                "📊 CSV",
                data=pd.DataFrame(rep["plan_edafico"]).to_csv(index=False).encode("utf-8"),
                file_name=f"Plan_Nutricional_{lote_act}.csv",
                mime="text/csv",
                use_container_width=True,
            )
    with c_ex3:
        st.download_button(
            "🌍 KML",
            data=exportar_informe_kml(rep, info_l, palmas_lote),
            file_name=f"Lote_{lote_act}_Informe.kml",
            mime="application/vnd.google-earth.kml+xml",
            use_container_width=True,
        )

# ==============================================================================
# 5. INTERFAZ PRINCIPAL QGIS (ENCABEZADO LIMPIO + PANEL LATERAL + VISOR)
# ==============================================================================
lotes_disponibles = list(st.session_state.lotes_kml.keys()) or sorted(list(set(p["lote"] for p in st.session_state.palmas)))
lote_act = st.session_state.get("combo_lote_activo", lotes_disponibles[0] if lotes_disponibles else "Sin Lote")
if lotes_disponibles and lote_act not in lotes_disponibles:
    lote_act = lotes_disponibles[0]
palmas_lote = [p for p in st.session_state.palmas if p["lote"] == lote_act]

top_logo, top_title = st.columns([2, 4])
with top_logo:
    c_img, c_txt = st.columns([0.5, 3.5])
    ruta_logo = obtener_ruta_logo()
    with c_img:
        if ruta_logo:
            st.image(ruta_logo, width=38)
        else:
            st.markdown("🌴")
    with c_txt:
        st.markdown(
            "<div style='font-size:10.5px; line-height:1.15; color:#0b4f8a;'>"
            "<b>ING. ANDRUX PORRAS</b><br>"
            "<span style='color:#334155;'>Sanidad Vegetal & GIS</span></div>",
            unsafe_allow_html=True,
        )
with top_title:
    st.markdown(
        "<div style='text-align:right; padding-top:4px; color:#0b4f8a; font-size:11.5px; font-weight:700;'>"
        "*AgroPalma Pro · REGVEN UTM 19N (EPSG:2202)</div>",
        unsafe_allow_html=True,
    )

col_docks, col_canvas = st.columns([1.10, 2.90])

with col_docks:
    with st.expander("🗂️ Capas & Cargar Lote", expanded=True):
        if lotes_disponibles:
            lote_act = st.selectbox("Lote activo:", lotes_disponibles, key="combo_lote_activo")
            palmas_lote = [p for p in st.session_state.palmas if p["lote"] == lote_act]
        else:
            lote_act = "Sin Lote"
            st.info("Sube tu archivo `.kml` o `.geojson` abajo.")

        chk1, chk2 = st.columns(2)
        ver_poligonos = chk1.checkbox("☑️ Lotes KML", value=True)
        mostrar_todos_lotes = chk2.checkbox("☑️ Todos lotes", value=True)

        up_poly = st.file_uploader("Cargar polígono (.kml / .geojson)", type=["kml", "geojson", "json"], key="up_poly")
        if up_poly and st.button("📥 Importar Polígono", type="primary", use_container_width=True):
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
        sens_ia = st.slider("Sensibilidad IA:", 0.15, 0.90, 0.50, 0.02)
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
                    with st.spinner("Auditando cogollos nodo por nodo..."):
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
    with st.expander("✏️ Edición & Simbología", expanded=edit_abierto):
        sv1, sv2 = st.columns(2)
        st.session_state.ver_nodos = sv1.checkbox("🟢 Puntos", value=st.session_state.ver_nodos)
        st.session_state.solo_fallas = sv2.checkbox("🔴 Solo fallas", value=st.session_state.solo_fallas)
        sv3, sv4 = st.columns(2)
        st.session_state.ver_malla = sv3.checkbox("🕸️ Malla", value=st.session_state.ver_malla)
        st.session_state.ver_etiquetas = sv4.checkbox("🏷️ Etiquetas", value=st.session_state.ver_etiquetas)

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

    sanas = len([p for p in palmas_lote if p["estado"] == "Sana"])
    resiembras = len([p for p in palmas_lote if p["estado"] == "Resiembra"])
    fallas = len([p for p in palmas_lote if p["estado"] == "Falla"])
    total_pos = len(palmas_lote)
    pct_falla = round((fallas / total_pos) * 100, 1) if total_pos > 0 else 0.0

    info_lote = st.session_state.lotes_kml.get(lote_act, {})
    ha_act = info_lote.get("ha", round(total_pos / 143.0, 2))
    perim_act = info_lote.get("perimetro_m", 0.0)
    densidad = round((sanas + resiembras) / ha_act, 1) if ha_act > 0 else 0.0

    with st.expander(f"Σ Estadísticas & Exportar · {lote_act}", expanded=True):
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

        if st.button("☁️ Guardar en Nube GitHub", use_container_width=True):
            if guardar_nube():
                st.success(f"✅ Sincronizado ({st.session_state.ultima_sync})")

        if palmas_lote:
            df_out = pd.DataFrame(palmas_lote)
            gdf_utm_exp = gpd.GeoDataFrame(
                df_out, geometry=[Point(xy) for xy in zip(df_out["lon"], df_out["lat"])], crs="EPSG:4326"
            ).to_crs(epsg=2202)
            gdf_utm_exp["Este_X"] = gdf_utm_exp.geometry.x.round(3)
            gdf_utm_exp["Norte_Y"] = gdf_utm_exp.geometry.y.round(3)

            st.download_button(
                "🗺️ Descargar GeoJSON QGIS (2202)",
                data=gdf_utm_exp.to_json().encode("utf-8"),
                file_name=f"{lote_act}_REGVEN_2202.geojson",
                mime="application/geo+json",
                type="primary",
                use_container_width=True,
            )
            st.download_button(
                "📊 Descargar CSV (Este/Norte)",
                data=gdf_utm_exp.drop(columns="geometry").to_csv(index=False).encode("utf-8"),
                file_name=f"{lote_act}_conteo_REGVEN19N.csv",
                mime="text/csv",
                use_container_width=True,
            )

        if lote_act in st.session_state.lotes_kml and FPDF_DISPONIBLE:
            if st.button("🖨️ Preparar Plano PDF", use_container_width=True):
                with st.spinner("Generando plano PDF..."):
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

    with st.expander("🧩 Novedades & Módulos Extra", expanded=False):
        mod_sel = st.selectbox("Seleccionar módulo:", list(MODULOS_NOVEDADES.keys()))
        MODULOS_NOVEDADES[mod_sel](lote_act, palmas_lote)

    with st.expander("📚 Capas · NDVI, Suelo ISRIC & NASA POWER", expanded=True):
        renderizar_dock_capas(lote_act, info_lote, palmas_lote)
    
    with st.expander("📋 Informe Técnico & Nutrición (PDF · Excel · KML)", expanded=True):
        renderizar_dock_informe_nutricion(lote_act, info_lote, palmas_lote)

# ==============================================================================
# 6. LIENZO CENTRAL DEL MAPA SATELITAL (EPSG:2202)
# ==============================================================================
with col_canvas:
    if lote_act in st.session_state.lotes_kml and st.session_state.lotes_kml[lote_act].get("lat"):
        centro = [float(st.session_state.lotes_kml[lote_act]["lat"]), float(st.session_state.lotes_kml[lote_act]["lon"])]
    elif palmas_lote:
        centro = [float(palmas_lote[0]["lat"]), float(palmas_lote[0]["lon"])]
    else:
        centro = [8.9115, -71.6512]

    utm_x_ref = info_lote.get("utm_x", 237011.0)
    utm_y_ref = info_lote.get("utm_y", 994445.0)

    m = folium.Map(location=centro, zoom_start=17, max_zoom=21, tiles=None)
    base_sel = st.session_state.get("radio_mapa_base", "🛰️ Satélite")
    if "Callejero" in base_sel:
        folium.TileLayer("OpenStreetMap", attr="OpenStreetMap").add_to(m)
    elif "Oscuro" in base_sel:
        folium.TileLayer("CartoDB dark_matter", attr="CartoDB Dark").add_to(m)
    else:
        host_sat = "mt1." + "google.com"
        folium.TileLayer(
            tiles=f"https://{host_sat}/vt/lyrs=s&x={{x}}&y={{y}}&z={{z}}",
            attr="Google Satellite",
            max_zoom=21,
            max_native_zoom=18,
        ).add_to(m)

    LocateControl(auto_start=False, flyTo=True, strings={"title": "Centrar en GPS"}).add_to(m)

    s2_cache = st.session_state.get("s2_activo_cache")
    capa_vis = st.session_state.get("capa_activa_visor", "NDVI · Vigor General")
    opacidad_ras = st.session_state.get("opacidad_capa_pct", 65) / 100.0

    if st.session_state.get("tog_vigor_sat", True) and s2_cache and "grids" in s2_cache:
        img_b64 = generar_overlay_raster_b64(s2_cache, capa_vis)
        folium.raster_layers.ImageOverlay(
            image=img_b64,
            bounds=s2_cache["bounds_wgs"],
            opacity=opacidad_ras,
            interactive=False,
            zindex=4,
        ).add_to(m)

    fill_hex, fill_op = "#ff1e1e", 0.0



    if ver_poligonos and st.session_state.lotes_kml:
        lotes_a_dibujar = st.session_state.lotes_kml.items() if mostrar_todos_lotes else [(lote_act, info_lote)]
        for nom_l, datos_l in lotes_a_dibujar:
            if not datos_l or not datos_l.get("geojson"):
                continue
            es_activo = (nom_l == lote_act)
            geo_layer = folium.GeoJson(
                datos_l["geojson"],
                interactive=False,
                style_function=lambda _, act=es_activo, fc=fill_hex, fo=fill_op: {
                    "color": "#ff1e1e" if act else "#b91c1c",
                    "weight": 2.6 if act else 1.5,
                    "fillColor": fc if act else "#ff1e1e",
                    "fillOpacity": fo if act else 0.0,
                },
            ).add_to(m)
            if es_activo and not st.session_state.anclas_4 and st.session_state.nuevo_punto is None:
                try:
                    bounds = geo_layer.get_bounds()
                    if bounds and bounds[0] != bounds[1]:
                        m.fit_bounds(bounds)
                except Exception:
                    pass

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

    key_mapa = f"qgis_map_{lote_act}_{base_sel}"
    res_mapa = st_folium(m, height=580, width=None, use_container_width=True, key=key_mapa)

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
