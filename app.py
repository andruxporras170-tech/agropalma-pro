import base64
from datetime import datetime, timedelta
from io import BytesIO
import json
import math
import os
import tempfile
import xml.etree.ElementTree as ET
import folium
from folium.plugins import LocateControl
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
from streamlit_folium import st_folium

st.set_page_config(
    page_title="AgroPalma Campo · Conteo IA de Precisión",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# --- ESTILO VISUAL OSCURO PREMIUM Y BLOQUEO TÁCTIL MÓVIL ---
st.markdown(
    """
    <style>
    html, body, .stApp {
        background-color: #130921;
        color: #ffffff;
        font-family: 'Inter', sans-serif;
        overscroll-behavior-y: contain !important;
        touch-action: manipulation !important;
    }
    header[data-testid="stHeader"] { background: transparent; height: 0px; }
    .block-container { padding-top: 0.45rem; padding-bottom: 0.5rem; max-width: 99%; }
    .top-nav {
        background: #1b0e2e; border: 1px solid #2e1a4d; padding: 8px 14px;
        border-radius: 14px; margin-bottom: 10px; display: flex;
        align-items: center; justify-content: space-between;
    }
    .nav-crumb { font-size: 14px; font-weight: 700; color: #e0d4fc; }
    .nav-crumb span { color: #1de9b6; }
    .card-conteo {
        background: linear-gradient(145deg, #1b0e2e 0%, #24133d 100%);
        border: 1px solid #2e1a4d; border-radius: 16px; padding: 12px 16px; margin-bottom: 10px;
    }
    .conteo-header {
        display: flex; justify-content: space-between; align-items: center;
        font-size: 11px; color: #a58fd1; font-weight: 700; letter-spacing: 0.5px;
    }
    .conteo-num { font-size: 36px; font-weight: 800; color: #ffffff; line-height: 1.05; margin-top: 4px; }
    .conteo-sub { font-size: 14px; color: #cbb6f5; font-weight: 600; margin-left: 6px; }
    .fallas-tag { font-size: 12px; color: #ff5252; font-weight: 700; margin-top: 4px; }
    .alert-card {
        background: #2b1224; border: 1px solid #ff5252; border-radius: 14px;
        padding: 10px 14px; margin-bottom: 10px; color: #ffcdd2; font-size: 12.5px;
    }
    .ok-card {
        background: #102a22; border: 1px solid #1de9b6; border-radius: 14px;
        padding: 10px 14px; margin-bottom: 10px; color: #b9f6ca; font-size: 12.5px;
    }
    .sec-label {
        font-size: 11.5px; font-weight: 700; color: #b388ff; letter-spacing: 0.4px;
        margin: 8px 0 6px 0; text-transform: uppercase;
    }
    .finca-card {
        background: #1c0f30; border-radius: 14px; padding: 12px 14px;
        margin-bottom: 10px; border: 1px solid #2d184a;
    }
    .finca-title { font-weight: 800; font-size: 14px; letter-spacing: 0.4px; color: #ffffff; }
    .finca-sub { font-size: 11.5px; color: #9e86c9; margin-bottom: 6px; }
    div.stButton > button[kind="primary"] {
        background-color: #1de9b6 !important; color: #0b1915 !important;
        font-weight: 800 !important; border: none !important; border-radius: 12px !important;
    }
    div.stButton > button[kind="primary"]:hover {
        background-color: #00bfa5 !important; color: #000000 !important;
    }
    div.stButton > button[kind="secondary"] {
        background-color: #211238 !important; color: #e0d4fc !important;
        border: 1px solid #3a2063 !important; border-radius: 12px !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# --- CONEXIÓN A NUBE GITHUB ---
GH_TOKEN = st.secrets.get("GITHUB_TOKEN", "").strip()
GH_REPO = st.secrets.get("GITHUB_REPO", "andruxporras170-tech/agropalma-pro").strip()
ARCHIVO_NUBE = "base_datos_agropalma.json"

def url_nube():
    return "https://api." + "github.com" + "/repos/" + f"{GH_REPO}/contents/{ARCHIVO_NUBE}"

def cargar_desde_nube():
    if not GH_TOKEN:
        return None
    headers = {
        "Authorization": f"token {GH_TOKEN}",
        "Accept": "application/vnd.github.v3+json",
    }
    try:
        r = requests.get(url_nube(), headers=headers, timeout=15)
        if r.status_code == 200:
            data_json = r.json()
            if data_json.get("content"):
                contenido_str = base64.b64decode(data_json["content"]).decode("utf-8")
            elif data_json.get("download_url"):
                contenido_str = requests.get(data_json["download_url"], headers=headers, timeout=15).text
            else:
                return None
            return json.loads(contenido_str)
    except Exception:
        pass
    return None

def guardar_en_nube():
    if not GH_TOKEN:
        st.error("⚠️ Falta GITHUB_TOKEN en Settings > Secrets de Streamlit.")
        return False
    headers = {
        "Authorization": f"token {GH_TOKEN}",
        "Accept": "application/vnd.github.v3+json",
    }
    sha = None
    try:
        r_get = requests.get(url_nube(), headers=headers, timeout=10)
        if r_get.status_code == 200:
            sha = r_get.json().get("sha")
    except Exception as e:
        st.error(f"Error consultando nube: {e}")
        return False

    payload_datos = {
        "ultima_actualizacion": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
        "fincas_db": st.session_state.fincas_db,
        "palmas_db": st.session_state.palmas_db,
        "casos_sanidad": st.session_state.casos_sanidad,
        "tracks_db": st.session_state.tracks_db,
        "linea_actual": st.session_state.linea_actual,
    }
    contenido_str = json.dumps(payload_datos, ensure_ascii=False)
    contenido_b64 = base64.b64encode(contenido_str.encode("utf-8")).decode("utf-8")
    body = {
        "message": f"Sync AgroPalma ({datetime.now().strftime('%d/%m %H:%M')})",
        "content": contenido_b64,
    }
    if sha:
        body["sha"] = sha
    try:
        r_put = requests.put(url_nube(), headers=headers, json=body, timeout=25)
        if r_put.status_code in [200, 201]:
            st.session_state.ultima_sync = payload_datos["ultima_actualizacion"]
            return True
        else:
            st.error(f"❌ GitHub rechazó el guardado ({r_put.status_code}): {r_put.json().get('message', '')}")
            return False
    except Exception as e:
        st.error(f"❌ Error de red al guardar en nube: {e}")
        return False

# --- LECTOR Y GENERADOR DE KML BLINDADO ---
def leer_kml_completo(kml_texto, solo_poligonos=True):
    if not kml_texto or "<kml" not in kml_texto.lower():
        return gpd.GeoDataFrame()
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".kml", mode="w", encoding="utf-8") as tmp:
            tmp.write(kml_texto)
            tmp_path = tmp.name
        gdf = gpd.read_file(tmp_path, driver="KML")
    except Exception:
        try:
            root = ET.fromstring(kml_texto)
            ns = {"kml": "http://opengis.net"}
            placemarks = root.findall(".//kml:Placemark", ns) or root.findall(".//{*}Placemark")
            filas = []
            for idx, pm in enumerate(placemarks):
                nom_el = pm.find("kml:name", ns) or pm.find("{*}name")
                coords_el = pm.find(".//kml:coordinates", ns) or pm.find(".//{*}coordinates")
                if coords_el is not None and coords_el.text:
                    pts = []
                    for par in coords_el.text.strip().split():
                        partes = par.split(",")
                        if len(partes) >= 2:
                            pts.append((float(partes[0]), float(partes[1])))
                    if len(pts) == 1:
                        filas.append({
                            "Name": (nom_el.text or f"Palma {idx+1}").strip() if nom_el is not None else f"Palma {idx+1}",
                            "geometry": Point(pts[0]),
                        })
                    elif len(pts) >= 3:
                        filas.append({
                            "Name": (nom_el.text or f"Lote {idx+1}").strip() if nom_el is not None else f"Lote {idx+1}",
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
    if solo_poligonos:
        gdf = gdf[gdf.geometry.geom_type.isin(["Polygon", "MultiPolygon"])].copy()
    if gdf.empty:
        return gpd.GeoDataFrame()
    gdf["geometry"] = gdf["geometry"].buffer(0)
    gdf = gdf[~gdf.geometry.is_empty].copy()
    if gdf.empty:
        return gpd.GeoDataFrame()
    if "Name" not in gdf.columns:
        gdf["Name"] = [f"Lote {i+1}" for i in range(len(gdf))]
    else:
        gdf["Name"] = (
            gdf["Name"]
            .fillna("Lote")
            .astype(str)
            .str.replace("\u200b", "", regex=False)
            .str.strip()
        )
    gdf_limpio = gpd.GeoDataFrame(
        {"Name": gdf["Name"].values},
        geometry=gdf.geometry.values,
        crs="EPSG:4326",
    )
    gdf_limpio["Ha"] = (gdf_limpio.to_crs(epsg=3857).geometry.area / 10000).round(2)
    gdf_limpio["lat"] = gdf_limpio.geometry.centroid.y
    gdf_limpio["lon"] = gdf_limpio.geometry.centroid.x
    return gdf_limpio

# --- SUELO, SATÉLITE SENTINEL-2 Y CLIMA ---
@st.cache_data(show_spinner=False)
def obtener_suelo_completo(lat, lon):
    host_sg = "rest." + "isric.org"
    url = (
        f"https://{host_sg}/soilgrids/v2.0/properties/query"
        f"?lon={lon}&lat={lat}&property=phh2o&property=cec&property=soc&property=clay&property=sand&property=silt"
        "&depth=0-30cm&value=mean"
    )
    try:
        layers = requests.get(url, timeout=8).json().get("properties", {}).get("layers", [])
        d = {l["name"]: l["depths"][0]["values"]["mean"] for l in layers if l["depths"][0]["values"]["mean"] is not None}
        ph = round(d.get("phh2o", 58) / 10.0, 1)
        cic = round(d.get("cec", 145) / 10.0, 1)
        co_g_kg = d.get("soc", 180) / 10.0
        mo_pct = round((co_g_kg / 10.0) * 1.724, 2)
        arcilla = round(d.get("clay", 310) / 10.0, 1)
        arena = round(d.get("sand", 390) / 10.0, 1)
        limo = round(d.get("silt", 300) / 10.0, 1)
        return {"pH": ph, "CIC": cic, "MO": mo_pct, "CO": round(co_g_kg, 1), "Arcilla": arcilla, "Arena": arena, "Limo": limo}
    except Exception:
        return {"pH": 5.8, "CIC": 14.5, "MO": 3.10, "CO": 18.0, "Arcilla": 31.0, "Arena": 39.0, "Limo": 30.0}

@st.cache_data(show_spinner=False)
def obtener_capa_satelital_precision(bounds_wgs84, geom_wgs84_json, anio, indice="NDVI (Vigor)"):
    host_mpc = "planetarycomputer." + "microsoft.com"
    catalog = pystac_client.Client.open(f"https://{host_mpc}/api/stac/v1", modifier=planetary_computer.sign_inplace)
    rango = (
        f"{(datetime.now() - timedelta(days=150)).strftime('%Y-%m-%d')}/{datetime.now().strftime('%Y-%m-%d')}"
        if anio == "Última limpia"
        else f"{anio}-01-01/{anio}-12-31"
    )
    items = list(catalog.search(collections=["sentinel-2-l2a"], bbox=bounds_wgs84, datetime=rango, query={"eo:cloud_cover": {"lt": 15}}).items())
    if not items:
        return None, None, {}
    mejor = sorted(items, key=lambda x: x.properties["eo:cloud_cover"])[0]
    gdf_clip = gpd.read_file(geom_wgs84_json)

    def leer(b):
        with rasterio.open(mejor.assets[b].href) as src:
            out, _ = mask(src, gdf_clip.to_crs(src.crs).geometry, crop=True)
            return out[0].astype("float32")

    b8 = leer("B08")
    b4 = leer("B04")
    mascara_nube = b4 > 1800
    ndvi = np.where(((b8 + b4) == 0) | mascara_nube, np.nan, (b8 - b4) / (b8 + b4))

    if indice == "NDRE (Clorofila / N)":
        b5 = leer("B05")
        matriz = np.where(((b8 + b5) == 0) | mascara_nube, np.nan, (b8 - b5) / (b8 + b5))
        cmap_sel, vmin, vmax = "YlGn", 0.15, 0.65
    elif indice == "NDWI (Estrés Hídrico)":
        b11 = leer("B11")
        if b11.shape != b8.shape:
            b11 = np.repeat(np.repeat(b11, 2, axis=0), 2, axis=1)[: b8.shape[0], : b8.shape[1]]
        matriz = np.where(((b8 + b11) == 0) | mascara_nube, np.nan, (b8 - b11) / (b8 + b11))
        cmap_sel, vmin, vmax = "RdYlBu", -0.2, 0.5
    elif indice == "Ambientes de Manejo (3 Zonas)":
        validos = ndvi[~np.isnan(ndvi)]
        if len(validos) > 10:
            p33, p66 = np.percentile(validos, [33, 66])
            matriz = np.where(np.isnan(ndvi), np.nan, np.where(ndvi < p33, 1.0, np.where(ndvi < p66, 2.0, 3.0)))
        else:
            matriz = ndvi
        cmap_sel, vmin, vmax = "RdYlGn", 1.0, 3.0
    else:
        matriz = ndvi
        cmap_sel, vmin, vmax = "RdYlGn", 0.25, 0.85

    valid_vals = matriz[~np.isnan(matriz)]
    stats = {
        "media": round(float(np.mean(valid_vals)), 3) if len(valid_vals) else 0.0,
        "min": round(float(np.min(valid_vals)), 3) if len(valid_vals) else 0.0,
        "max": round(float(np.max(valid_vals)), 3) if len(valid_vals) else 0.0,
    }
    fig, ax = plt.subplots(figsize=(6, 6), dpi=150)
    ax.axis("off")
    ax.imshow(matriz, cmap=cmap_sel, vmin=vmin, vmax=vmax)
    buf = BytesIO()
    plt.savefig(buf, format="png", bbox_inches="tight", pad_inches=0, transparent=True)
    plt.close(fig)
    return f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('utf-8')}", mejor.datetime.strftime("%d/%m/%Y"), stats

@st.cache_data(ttl=1800, show_spinner=False)
def obtener_clima_y_pronostico_semanal(lat, lon):
    host_clima = "api." + "open-meteo.com"
    url = (
        f"https://{host_clima}/v1/forecast?latitude={round(lat, 5)}&longitude={round(lon, 5)}"
        "&current=temperature_2m,relative_humidity_2m,uv_index,wind_speed_10m"
        "&daily=temperature_2m_min,temperature_2m_max,precipitation_sum,et0_fao_evapotranspiration,uv_index_max,precipitation_probability_max"
        "&past_days=15&forecast_days=8&timezone=auto"
    )
    dias_es = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
    try:
        rc = requests.get(url, timeout=8).json()
        curr = rc["current"]
        daily = rc["daily"]
        t_act = round(curr["temperature_2m"])
        uv_act = round(curr.get("uv_index", 0), 1)
        lluvia_15 = round(sum(filter(None, daily["precipitation_sum"][:15])), 1)
        et0_15 = round(sum(filter(None, daily["et0_fao_evapotranspiration"][:15])), 1)
        balance_15 = round(lluvia_15 - et0_15, 1)
        t_min_hoy = round(daily["temperature_2m_min"][15])
        t_max_hoy = round(daily["temperature_2m_max"][15])

        pronostico = []
        for i in range(15, min(22, len(daily["time"]))):
            dt_obj = datetime.strptime(daily["time"][i], "%Y-%m-%d")
            idx_sem = dt_obj.weekday()
            lluv_d = round(daily["precipitation_sum"][i] or 0.0, 1)
            prob_d = int(daily["precipitation_probability_max"][i] or 0)
            uv_d = round(daily["uv_index_max"][i] or 0.0, 1)
            ventana = "✅ Óptima" if (lluv_d < 3.0 and prob_d < 45) else "⚠️ Lluvia"
            pronostico.append({
                "orden_sem": idx_sem,
                "Día": dias_es[idx_sem],
                "Fecha": dt_obj.strftime("%d/%m"),
                "Mín (°C)": round(daily["temperature_2m_min"][i]),
                "Máx (°C)": round(daily["temperature_2m_max"][i]),
                "Lluvia (mm)": lluv_d,
                "Rayos UV": uv_d,
                "Aplicación Foliar": ventana,
            })
        return {
            "t_act": t_act, "t_min": t_min_hoy, "t_max": t_max_hoy, "uv_act": uv_act,
            "lluvia_15": lluvia_15, "et0_15": et0_15, "balance_15": balance_15,
            "semana": sorted(pronostico, key=lambda x: x["orden_sem"]),
        }
    except Exception:
        return {
            "t_act": 31, "t_min": 24, "t_max": 31, "uv_act": 7.3,
            "lluvia_15": 28.5, "et0_15": 62.4, "balance_15": -33.9, "semana": [],
        }
# --- IA DE COGOLLOS (DoG), MALLA TRIANGULAR EQUILÁTERA Y EXPORTACIÓN KML ---
def _deg2num(lat_deg, lon_deg, zoom):
    lat_rad = math.radians(lat_deg)
    n = 2.0 ** zoom
    xtile = int((lon_deg + 180.0) / 360.0 * n)
    ytile = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
    return xtile, ytile

def _num2deg(xtile, ytile, zoom):
    n = 2.0 ** zoom
    lon_deg = xtile / n * 360.0 - 180.0
    lat_rad = math.atan(math.sinh(math.pi * (1 - 2 * ytile / n)))
    return math.degrees(lat_rad), lon_deg

def generar_conteo_tresbolillo_kml(geom_poligono, finca_destino, lote_destino, distancia_m=9.0, ancla_latlon=None, angulo_deg=0.0):
    gdf_poly = gpd.GeoDataFrame([{"geometry": geom_poligono}], crs="EPSG:4326").to_crs(epsg=32618)
    poly_utm = gdf_poly.geometry.iloc[0]
    minx, miny, maxx, maxy = poly_utm.bounds
    dx = distancia_m * math.sqrt(3) / 2.0
    dy = distancia_m

    if ancla_latlon:
        pt_ancla = gpd.GeoSeries([Point(ancla_latlon[1], ancla_latlon[0])], crs="EPSG:4326").to_crs(epsg=32618).iloc[0]
        ox, oy = pt_ancla.x, pt_ancla.y
    else:
        ox, oy = minx + dx / 2.0, miny

    rad = math.radians(angulo_deg)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    radio_busqueda = math.hypot(maxx - minx, maxy - miny) + distancia_m * 2
    n_cols = int(radio_busqueda / dx) + 2
    n_rows = int(radio_busqueda / dy) + 2

    puntos_validos = []
    linea_num = 1
    for i in range(-n_cols, n_cols + 1):
        lx = i * dx
        offset_y = (dy / 2.0) if (i % 2 != 0) else 0.0
        palmas_en_linea = []
        for j in range(-n_rows, n_rows + 1):
            ly = j * dy + offset_y
            rx = ox + (lx * cos_a - ly * sin_a)
            ry = oy + (lx * sin_a + ly * cos_a)
            pt = Point(rx, ry)
            if poly_utm.contains(pt):
                palmas_en_linea.append(pt)

        if palmas_en_linea:
            gdf_linea = gpd.GeoDataFrame(geometry=palmas_en_linea, crs="EPSG:32618").to_crs(epsg=4326)
            for idx_p, pt_wgs in enumerate(gdf_linea.geometry, start=1):
                puntos_validos.append({
                    "Codigo": f"{linea_num}·{idx_p}",
                    "Finca": finca_destino,
                    "Lote": lote_destino,
                    "Linea": linea_num,
                    "Numero": str(idx_p),
                    "Estado": "Sana",
                    "Caso": "",
                    "Origen": "Malla Tresbolillo",
                    "Lat": round(float(pt_wgs.y), 7),
                    "Lon": round(float(pt_wgs.x), 7),
                    "Fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
                })
            linea_num += 1
    return puntos_validos

def detectar_cogollos_ia_satelite(
    geom_poligono,
    finca_destino,
    lote_destino,
    dist_min_m=7.0,
    sensibilidad=0.58,
    dist_malla_m=9.0,
    ancla_latlon=None,
    angulo_deg=0.0,
    detectar_fallas_malla=False,
    zoom=19,
):
    minx, miny, maxx, maxy = geom_poligono.bounds
    x_min, y_max = _deg2num(miny, minx, zoom)
    x_max, y_min = _deg2num(maxy, maxx, zoom)

    if (x_max - x_min + 1) * (y_max - y_min + 1) > 64:
        zoom = 18
        x_min, y_max = _deg2num(miny, minx, zoom)
        x_max, y_min = _deg2num(maxy, maxx, zoom)

    cols = x_max - x_min + 1
    rows = y_max - y_min + 1
    lienzo = Image.new("RGB", (cols * 256, rows * 256))
    host_g = "mt1." + "google.com"
    headers = {"User-Agent": "Mozilla/5.0"}

    for ix, tx in enumerate(range(x_min, x_max + 1)):
        for iy, ty in enumerate(range(y_min, y_max + 1)):
            url_t = f"https://{host_g}/vt/lyrs=s&x={tx}&y={ty}&z={zoom}"
            try:
                resp = requests.get(url_t, headers=headers, timeout=6)
                if resp.status_code == 200:
                    lienzo.paste(Image.open(BytesIO(resp.content)).convert("RGB"), (ix * 256, iy * 256))
            except Exception:
                pass

    arr = np.asarray(lienzo, dtype=np.float32) / 255.0
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]

    exg = 2.0 * g - r - b
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    copa_score = 0.65 * exg + 0.35 * lum

    lat_norte, lon_oeste = _num2deg(x_min, y_min, zoom)
    lat_sur, lon_este = _num2deg(x_max + 1, y_max + 1, zoom)
    lat_media = (lat_norte + lat_sur) / 2.0
    m_por_px = (156543.03392 * math.cos(math.radians(lat_media))) / (2 ** zoom)

    sigma_centro = max(1.2, (dist_malla_m * 0.22) / m_por_px)
    sigma_fondo = max(3.5, (dist_malla_m * 0.55) / m_por_px)
    respuesta_cogollo = gaussian(copa_score, sigma=sigma_centro) - 0.5 * gaussian(copa_score, sigma=sigma_fondo)

    min_dist_px = max(4, int(round(dist_min_m / m_por_px)))
    v_min, v_max = float(np.percentile(respuesta_cogollo, 10)), float(np.percentile(respuesta_cogollo, 99))
    umbral = v_min + (1.0 - sensibilidad) * 0.45 * (v_max - v_min)

    picos = peak_local_max(respuesta_cogollo, min_distance=min_dist_px, threshold_abs=umbral)
    alto_px, ancho_px = respuesta_cogollo.shape

    pts_detectados, valores_pico = [], []
    for py, px in picos:
        lon = lon_oeste + (px / ancho_px) * (lon_este - lon_oeste)
        lat = lat_norte - (py / alto_px) * (lat_norte - lat_sur)
        if geom_poligono.contains(Point(lon, lat)):
            y0, y1 = max(0, py - 2), min(alto_px, py + 3)
            x0, x1 = max(0, px - 2), min(ancho_px, px + 3)
            vigor_copa = float(np.mean(exg[y0:y1, x0:x1]))
            pts_detectados.append((lon, lat, vigor_copa))
            valores_pico.append(vigor_copa)

    umbral_joven = float(np.percentile(valores_pico, 18)) if len(valores_pico) > 5 else 0.0
    fecha_hoy = datetime.now().strftime("%Y-%m-%d %H:%M")

    if not detectar_fallas_malla:
        if not pts_detectados:
            return []
        pts_detectados.sort(key=lambda c: (round(c[0], 4), c[1]))
        nuevas, linea_idx, palma_idx, x_ref = [], 1, 1, pts_detectados[0][0]
        for lon, lat, vig in pts_detectados:
            if abs(lon - x_ref) > 0.000045:
                linea_idx += 1
                palma_idx = 1
                x_ref = lon
            nuevas.append({
                "Codigo": f"{linea_idx}·{palma_idx}",
                "Finca": finca_destino,
                "Lote": lote_destino,
                "Linea": linea_idx,
                "Numero": str(palma_idx),
                "Estado": "Palma Joven" if vig < umbral_joven else "Sana",
                "Caso": "",
                "Origen": "IA Cogollo",
                "Lat": round(float(lat), 7),
                "Lon": round(float(lon), 7),
                "Fecha": fecha_hoy,
            })
            palma_idx += 1
        return nuevas

    nodos_malla = generar_conteo_tresbolillo_kml(
        geom_poligono, finca_destino, lote_destino, dist_malla_m, ancla_latlon, angulo_deg
    )
    if not nodos_malla:
        return []

    gdf_nodos = gpd.GeoDataFrame(
        nodos_malla,
        geometry=[Point(n["Lon"], n["Lat"]) for n in nodos_malla],
        crs="EPSG:4326",
    ).to_crs(epsg=32618)

    if pts_detectados:
        gdf_ia = gpd.GeoDataFrame(
            {"vigor": [p[2] for p in pts_detectados]},
            geometry=[Point(p[0], p[1]) for p in pts_detectados],
            crs="EPSG:4326",
        ).to_crs(epsg=32618)
        coords_ia = np.array([(g.x, g.y) for g in gdf_ia.geometry])
        vigores_ia = gdf_ia["vigor"].values
    else:
        coords_ia = np.empty((0, 2))
        vigores_ia = np.array([])

    radio_match = dist_malla_m * 0.55
    resultado = []
    for idx_n, row_n in gdf_nodos.iterrows():
        nodo_dict = nodos_malla[idx_n].copy()
        if len(coords_ia) > 0:
            dists = np.hypot(coords_ia[:, 0] - row_n.geometry.x, coords_ia[:, 1] - row_n.geometry.y)
            idx_min = int(np.argmin(dists))
            if dists[idx_min] <= radio_match:
                pt_wgs = gpd.GeoSeries([gdf_ia.geometry.iloc[idx_min]], crs="EPSG:32618").to_crs(epsg=4326).iloc[0]
                nodo_dict["Lat"] = round(float(pt_wgs.y), 7)
                nodo_dict["Lon"] = round(float(pt_wgs.x), 7)
                nodo_dict["Estado"] = "Palma Joven" if vigores_ia[idx_min] < umbral_joven else "Sana"
            else:
                nodo_dict["Estado"] = "Falla"
        else:
            nodo_dict["Estado"] = "Falla"
        nodo_dict["Fecha"] = fecha_hoy
        resultado.append(nodo_dict)
    return resultado

def importar_csv_vitaia(df_csv, incluir_quitadas=False):
    nuevas_palmas, nuevos_casos = [], []
    for _, r in df_csv.iterrows():
        origen = str(r.get("origen", "")).strip()
        if not incluir_quitadas and origen.lower() == "quitada":
            continue
        linea = int(r.get("linea", 1))
        palma_num = str(r.get("palma", "")).strip()
        estado_raw = str(r.get("estado", "Sana")).strip()
        caso_raw = str(r.get("caso", "")).strip()
        if caso_raw == "nan":
            caso_raw = ""
        finca_csv = str(r.get("finca", "Finca")).replace("LOTES", "").strip()
        lote_csv = str(r.get("lote", "Lote 1")).strip()
        lat, lon = round(float(r["latitude"]), 7), round(float(r["longitude"]), 7)
        fecha_rev = str(r.get("ultima_revision", "")) or datetime.now().strftime("%Y-%m-%d %H:%M")
        nuevas_palmas.append({
            "Codigo": f"{linea}·{palma_num}", "Finca": finca_csv, "Lote": lote_csv,
            "Linea": linea, "Numero": palma_num, "Estado": estado_raw, "Caso": caso_raw,
            "Origen": origen, "Lat": lat, "Lon": lon, "Fecha": fecha_rev,
        })
        if caso_raw:
            nuevos_casos.append({"Fecha": fecha_rev, "Finca": finca_csv, "Lote": lote_csv, "Evento": f"{caso_raw} (Palma L{linea}·{palma_num})"})
    return nuevas_palmas, nuevos_casos

def exportar_formato_vitaia(df_puntos):
    filas_v = []
    for idx, r in df_puntos.iterrows():
        est = r["Estado"]
        cod_v = "SANA" if est == "Sana" else ("FALLA" if est == "Falla" else ("RESI" if est in ["Resiembra", "Palma Joven"] else "CONF"))
        caso_v = r.get("Caso", "")
        filas_v.append({
            "longitude": r["Lon"], "latitude": r["Lat"], "id": idx + 1, "linea": r["Linea"], "palma": r["Numero"],
            "codigo": cod_v, "estado": est, "cuenta_labor": "No" if est in ["Falla", "Por confirmar"] else "Sí",
            "origen": r.get("Origen", "Agregada"), "revision": "Con novedad" if caso_v else "Sin revisar",
            "caso": caso_v, "seguimiento": "Abierto" if caso_v else "", "ultima_revision": r["Fecha"],
            "inventario": "", "finca": r["Finca"], "lote": r["Lote"],
        })
    return pd.DataFrame(filas_v).to_csv(index=False)

def exportar_a_kml(df_puntos, nombre_finca):
    placemarks = [
        f"<Placemark><name>L{r['Codigo']} ({r['Estado']})</name><Point><coordinates>{r['Lon']},{r['Lat']},0</coordinates></Point></Placemark>"
        for _, r in df_puntos.iterrows()
    ]
    return f"<?xml version='1.0' encoding='UTF-8'?><kml xmlns='http://opengis.net'><Document><name>Censo_{nombre_finca}</name>{''.join(placemarks)}</Document></kml>"

def exportar_a_geojson(df_puntos):
    return gpd.GeoDataFrame(
        df_puntos, geometry=[Point(xy) for xy in zip(df_puntos["Lon"], df_puntos["Lat"])], crs="EPSG:4326"
    ).to_json()

# --- ESTADO DE SESIÓN INICIAL ---
if "nube_cargada" not in st.session_state:
    datos_nube = cargar_desde_nube()
    if datos_nube:
        raw_fincas = datos_nube.get("fincas_db", {})
        st.session_state.fincas_db = {k: v for k, v in raw_fincas.items() if isinstance(v, str) and "<kml" in v.lower()}
        st.session_state.palmas_db = datos_nube.get("palmas_db", [])
        st.session_state.casos_sanidad = datos_nube.get("casos_sanidad", [])
        st.session_state.tracks_db = datos_nube.get("tracks_db", [])
        st.session_state.linea_actual = datos_nube.get("linea_actual", 1)
        st.session_state.ultima_sync = datos_nube.get("ultima_actualizacion", "")
    else:
        st.session_state.fincas_db = {}
        st.session_state.palmas_db = []
        st.session_state.casos_sanidad = []
        st.session_state.tracks_db = []
        st.session_state.linea_actual = 1
        st.session_state.ultima_sync = "Sin sincronizar"
    st.session_state.nube_cargada = True

defaults = {
    "vista_app": "Lote" if (st.session_state.fincas_db or st.session_state.palmas_db) else "Fincas",
    "panel_derecho": None,
    "foco_mapa": None,
    "lote_previo": None,
    "sw_puntos": True,
    "sw_numeros": False,
    "sw_satelite": False,
    "ver_malla_guia": True,
    "ver_metros_malla": True,
    "indice_sat": "NDVI (Vigor)",
    "anio_sat": "Última limpia",
    "filtro_linea": "Todas",
}
for k_def, v_def in defaults.items():
    if k_def not in st.session_state:
        st.session_state[k_def] = v_def

PALETA_FINCAS = ["#1de9b6", "#ffab00", "#00e5ff", "#d500f9", "#76ff03"]

# ==============================================================================
# VISTA 1: FINCAS DE ANDRUX
# ==============================================================================
if st.session_state.vista_app == "Fincas" or (not st.session_state.fincas_db and not st.session_state.palmas_db):
    col_izq, col_der = st.columns([1.05, 2.95])
    with col_izq:
        resumen_fincas, todos_gdfs = [], []
        for idx_f, (nom, kml_str) in enumerate(st.session_state.fincas_db.items()):
            gdf_f = leer_kml_completo(kml_str)
            if not gdf_f.empty:
                color_f = PALETA_FINCAS[idx_f % len(PALETA_FINCAS)]
                gdf_f["Finca"], gdf_f["Color"] = nom, color_f
                todos_gdfs.append(gdf_f)
                p_finca = len([p for p in st.session_state.palmas_db if p["Finca"].upper() == nom.upper()])
                resumen_fincas.append({
                    "Finca": nom, "Lotes": len(gdf_f), "ListaLotes": gdf_f["Name"].tolist(),
                    "Hectáreas": round(gdf_f["Ha"].sum(), 2), "Palmas": p_finca,
                    "lat": gdf_f["lat"].mean(), "lon": gdf_f["lon"].mean(),
                    "color": color_f, "primer_lote": gdf_f["Name"].iloc[0],
                })
        if resumen_fincas:
            df_f = pd.DataFrame(resumen_fincas)
            st.markdown("### Fincas de Andrux")
            st.caption(f"{len(df_f)} fincas · {df_f['Lotes'].sum()} lotes · {df_f['Hectáreas'].sum():.1f} ha · Toca un lote en el mapa")

            if st.session_state.lote_previo and "_" in st.session_state.lote_previo:
                f_prev, l_prev = st.session_state.lote_previo.split("_", 1)
                if st.button(f"Seguir en {f_prev} › {l_prev}", type="primary", use_container_width=True):
                    st.session_state.finca_activa = f_prev
                    st.session_state.lote_activo = l_prev
                    st.session_state.vista_app = "Lote"
                    st.rerun()

            for idx_rf, rf in df_f.iterrows():
                st.markdown(
                    f"<div class='finca-card' style='border-left: 5px solid {rf['color']}; margin-bottom:4px;'>"
                    f"<div class='finca-title'>{rf['Finca'].upper()}</div>"
                    f"<div class='finca-sub'>{rf['Lotes']} lotes · {rf['Hectáreas']} ha · {rf['Palmas']:,} palmas</div>"
                    "</div>",
                    unsafe_allow_html=True,
                )
                c_sel_l, c_btn_l = st.columns([1.6, 1.0])
                lote_elegido = c_sel_l.selectbox(f"Lote {rf['Finca']}", rf["ListaLotes"], key=f"sel_l_{idx_rf}", label_visibility="collapsed")
                if c_btn_l.button("Entrar ›", key=f"btn_e_{idx_rf}", use_container_width=True):
                    st.session_state.finca_activa = rf["Finca"]
                    st.session_state.lote_activo = lote_elegido
                    st.session_state.lote_previo = f"{rf['Finca']}_{lote_elegido}"
                    st.session_state.vista_app = "Lote"
                    st.rerun()

        with st.expander("➕ Nuevo lote / Importar KML o VitaIA", expanded=not bool(resumen_fincas)):
            up_kml = st.file_uploader("Subir polígonos (.kml)", type=["kml"], accept_multiple_files=True)
            if up_kml and st.button("📥 Guardar KML en Nube", type="primary", use_container_width=True):
                for f in up_kml:
                    contenido_kml = f.getvalue().decode("utf-8", errors="ignore")
                    if "<kml" in contenido_kml.lower():
                        nom = f.name.replace(".kml", "").replace(".KML", "").replace("LOTES", "").strip()
                        st.session_state.fincas_db[nom] = contenido_kml
                if guardar_en_nube():
                    st.rerun()
            up_vita = st.file_uploader("Subir censo VitaIA (.csv)", type=["csv"], accept_multiple_files=True)
            if up_vita and st.button("📥 Importar CSV VitaIA", use_container_width=True):
                for fv in up_vita:
                    p_n, c_n = importar_csv_vitaia(pd.read_csv(fv))
                    st.session_state.palmas_db.extend(p_n)
                    st.session_state.casos_sanidad.extend(c_n)
                if guardar_en_nube():
                    st.rerun()

    with col_der:
        if resumen_fincas:
            df_f = pd.DataFrame(resumen_fincas)
            mapa_g = folium.Map(location=[df_f["lat"].mean(), df_f["lon"].mean()], zoom_start=13, max_zoom=21)
            host_g = "mt1." + "google.com"
            folium.TileLayer(tiles=f"https://{host_g}/vt/lyrs=s&x={{x}}&y={{y}}&z={{z}}", attr="Google", max_zoom=21).add_to(mapa_g)
            LocateControl(auto_start=False, flyTo=True, locateOptions={"enableHighAccuracy": True, "maxZoom": 18}).add_to(mapa_g)
            for gdf_item in todos_gdfs:
                col_poly = gdf_item["Color"].iloc[0]
                folium.GeoJson(
                    gdf_item[["Finca", "Name", "Ha", "geometry"]],
                    style_function=lambda x, c=col_poly: {"fillColor": c, "color": c, "weight": 2.2, "fillOpacity": 0.22},
                    highlight_function=lambda x: {"fillColor": "#00e5ff", "color": "#ffffff", "weight": 3.5, "fillOpacity": 0.32},
                    tooltip=folium.GeoJsonTooltip(fields=["Finca", "Name", "Ha"], aliases=["Finca:", "Lote:", "Ha:"]),
                ).add_to(mapa_g)

            out_mapa_g = st_folium(
                mapa_g,
                width=1150,
                height=680,
                returned_objects=["last_clicked"],
                key="mapa_fincas_vista",
            )
            if out_mapa_g and out_mapa_g.get("last_clicked"):
                pt_clic = Point(out_mapa_g["last_clicked"]["lng"], out_mapa_g["last_clicked"]["lat"])
                for gdf_item in todos_gdfs:
                    coincide = gdf_item[gdf_item.geometry.contains(pt_clic)]
                    if not coincide.empty:
                        fila_clic = coincide.iloc[0]
                        st.session_state.finca_activa = fila_clic["Finca"]
                        st.session_state.lote_activo = fila_clic["Name"]
                        st.session_state.lote_previo = f"{fila_clic['Finca']}_{fila_clic['Name']}"
                        st.session_state.vista_app = "Lote"
                        st.rerun()
    st.stop()

# ==============================================================================
# VISTA 2: OPERACIÓN DE LOTE (VISOR LEAFLET NATIVO FLUIDO EN CANVAS)
# ==============================================================================
fincas_disp = list(st.session_state.fincas_db.keys()) or sorted(list(set(p["Finca"] for p in st.session_state.palmas_db)))
idx_finca_def = fincas_disp.index(st.session_state.get("finca_activa")) if st.session_state.get("finca_activa") in fincas_disp else 0

col_b1, col_b2, col_b3 = st.columns([0.95, 1.15, 2.9])
with col_b1:
    finca_sel = st.selectbox("Finca", fincas_disp, index=idx_finca_def, label_visibility="collapsed")
    st.session_state.finca_activa = finca_sel
with col_b2:
    tiene_kml = finca_sel in st.session_state.fincas_db
    if tiene_kml:
        gdf_lotes = leer_kml_completo(st.session_state.fincas_db[finca_sel])
        lista_lotes = gdf_lotes["Name"].tolist() if not gdf_lotes.empty else []
    else:
        gdf_lotes = gpd.GeoDataFrame()
        lista_lotes = sorted(list(set(p["Lote"] for p in st.session_state.palmas_db if p["Finca"] == finca_sel)))
    idx_lote_def = lista_lotes.index(st.session_state.get("lote_activo")) if st.session_state.get("lote_activo") in lista_lotes else 0
    lote_sel = st.selectbox("Lote", lista_lotes, index=idx_lote_def, label_visibility="collapsed")
    st.session_state.lote_activo = lote_sel

palmas_lote_indices = [
    idx for idx, p in enumerate(st.session_state.palmas_db)
    if p["Finca"].upper() == finca_sel.upper()
    and (p["Lote"].upper() == lote_sel.upper() or p["Lote"].upper().replace("LOTE ", "") == lote_sel.upper().replace("LOTE ", ""))
]
palmas_lote = [st.session_state.palmas_db[i] for i in palmas_lote_indices]

if st.session_state.lote_previo != f"{finca_sel}_{lote_sel}":
    st.session_state.lote_previo = f"{finca_sel}_{lote_sel}"
    if tiene_kml and not gdf_lotes.empty:
        fila_l = gdf_lotes[gdf_lotes["Name"] == lote_sel].iloc[0]
        st.session_state.foco_mapa = [fila_l["lat"], fila_l["lon"]]
    elif palmas_lote:
        st.session_state.foco_mapa = [np.mean([p["Lat"] for p in palmas_lote]), np.mean([p["Lon"] for p in palmas_lote])]

if tiene_kml and not gdf_lotes.empty:
    gdf_lote_act = gdf_lotes[gdf_lotes["Name"] == lote_sel].iloc[0]
    geom_lote_act = gdf_lote_act.geometry
    centro_lote = st.session_state.foco_mapa or [gdf_lote_act["lat"], gdf_lote_act["lon"]]
    ha_lote = gdf_lote_act["Ha"]
else:
    geom_lote_act = None
    centro_lote = st.session_state.foco_mapa or ([palmas_lote[0]["Lat"], palmas_lote[0]["Lon"]] if palmas_lote else [8.9, -71.9])
    ha_lote = round(len(palmas_lote) / 143.0, 2)

clima_d = obtener_clima_y_pronostico_semanal(centro_lote[0], centro_lote[1])
suelo_d = obtener_suelo_completo(round(centro_lote[0], 4), round(centro_lote[1], 4))

with col_b3:
    st.markdown(
        "<div class='top-nav' style='margin-bottom:0; padding:6px 12px;'>"
        f"<div class='nav-crumb'>🌴 Fincas &nbsp;›&nbsp; <span>{finca_sel.upper()}</span> &nbsp;›&nbsp; {lote_sel} ({ha_lote} ha)</div>"
        f"<div style='font-size:12px; color:#e0d4fc;'>"
        f"🌡️ <b>{clima_d['t_act']}°</b> ({clima_d['t_min']}-{clima_d['t_max']}°) &nbsp;|&nbsp; "
        f"☀️ UV <b>{clima_d['uv_act']}</b> &nbsp;|&nbsp; "
        f"🧪 pH <b>{suelo_d['pH']}</b> &nbsp;|&nbsp; "
        f"☁️ {st.session_state.ultima_sync.split(' ')[-1] if st.session_state.ultima_sync else 'Listo'}"
        "</div></div>",
        unsafe_allow_html=True,
    )

tiene_panel_der = st.session_state.panel_derecho is not None
if tiene_panel_der:
    col_izq, col_mapa, col_der_panel = st.columns([1.05, 2.15, 1.15])
else:
    col_izq, col_mapa = st.columns([1.05, 2.95])
    col_der_panel = None

# --- LATERAL IZQUIERDO ---
with col_izq:
    n1, n2, n3, n4 = st.columns(4)
    if n1.button("🌴\nFincas", use_container_width=True):
        st.session_state.vista_app = "Fincas"
        st.rerun()
    if n2.button("🤖\nConteo IA", use_container_width=True):
        st.session_state.panel_derecho = "Conteo" if st.session_state.panel_derecho != "Conteo" else None
        st.rerun()
    if n3.button("⊞\nTablero", use_container_width=True):
        st.session_state.panel_derecho = "Tablero" if st.session_state.panel_derecho != "Tablero" else None
        st.rerun()
    if n4.button("🗂️\nCapas", use_container_width=True):
        st.session_state.panel_derecho = "Capas" if st.session_state.panel_derecho != "Capas" else None
        st.rerun()

    sanas_count = len([p for p in palmas_lote if p["Estado"] == "Sana"])
    joven_count = len([p for p in palmas_lote if p["Estado"] in ["Palma Joven", "Resiembra"]])
    fallas_count = len([p for p in palmas_lote if p["Estado"] == "Falla"])

    st.markdown(
        "<div class='card-conteo'>"
        f"<div class='conteo-header'><span>CONTEO IA & MALLA · {ha_lote} HA</span><span>✓ {sanas_count:,} sanas</span></div>"
        f"<div class='conteo-num'>{len(palmas_lote):,}<span class='conteo-sub'>puestos</span></div>"
        f"<div class='fallas-tag'>🟡 {joven_count:,} jóvenes · 🔴 {fallas_count:,} fallas</div>"
        "</div>",
        unsafe_allow_html=True,
    )

    if clima_d["balance_15"] < -15:
        st.markdown(
            "<div class='alert-card'>"
            f"<strong>🔴 Estrés hídrico ({clima_d['balance_15']} mm)</strong><br>"
            f"Lluvia 15d: {clima_d['lluvia_15']} vs ET₀: {clima_d['et0_15']} mm."
            "</div>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            "<div class='ok-card'>"
            f"<strong>🟢 Balance Hídrico (+{clima_d['balance_15']} mm)</strong><br>"
            f"Lluvia 15d: {clima_d['lluvia_15']} vs ET₀: {clima_d['et0_15']} mm."
            "</div>",
            unsafe_allow_html=True,
        )

    st.markdown("<div class='sec-label'>Herramientas de Lote</div>", unsafe_allow_html=True)
    g1, g2, g3, g4 = st.columns(4)
    if g1.button("🐞\nSanidad", use_container_width=True):
        st.session_state.panel_derecho = "Sanidad" if st.session_state.panel_derecho != "Sanidad" else None
        st.rerun()
    if g2.button("🛰️\nSatélite", use_container_width=True):
        st.session_state.panel_derecho = "Satelite" if st.session_state.panel_derecho != "Satelite" else None
        st.rerun()
    if g3.button("🌱\nSuelo", use_container_width=True):
        st.session_state.panel_derecho = "Suelo" if st.session_state.panel_derecho != "Suelo" else None
        st.rerun()
    if g4.button("🌦️\nClima", use_container_width=True):
        st.session_state.panel_derecho = "Clima" if st.session_state.panel_derecho != "Clima" else None
        st.rerun()

    cs1, cs2 = st.columns(2)
    if cs1.button("☁️ Guardar", type="primary", use_container_width=True):
        if guardar_en_nube():
            st.toast("✅ Sincronizado en GitHub")
    if cs2.button("🌍 Export KML", use_container_width=True):
        st.session_state.panel_derecho = "Exportar" if st.session_state.panel_derecho != "Exportar" else None
        st.rerun()

    # Sincronización rápida de cambios hechos en vivo en el visor Leaflet
    with st.expander("📥 Aplicar cambios del mapa a la nube"):
        st.caption("Cuando muevas puntos o marques multipuntos en el mapa, pulsa 'Copiar Cambios' en la barra inferior del mapa y pégalo aquí:")
        json_sync = st.text_area("Pegar paquete de cambios:", height=65, label_visibility="collapsed", key="box_sync_js")
        if st.button("✅ Integrar Cambios a Base de Datos", use_container_width=True) and json_sync.strip():
            try:
                paquete = json.loads(json_sync.strip())
                for item_ed in paquete.get("editados", []):
                    idx_d = item_ed["idx"]
                    if 0 <= idx_d < len(st.session_state.palmas_db):
                        st.session_state.palmas_db[idx_d]["Lat"] = round(float(item_ed["lat"]), 7)
                        st.session_state.palmas_db[idx_d]["Lon"] = round(float(item_ed["lon"]), 7)
                        st.session_state.palmas_db[idx_d]["Estado"] = item_ed["est"]
                        st.session_state.palmas_db[idx_d]["Fecha"] = datetime.now().strftime("%Y-%m-%d %H:%M")
                nuevos_js = paquete.get("nuevos", [])
                if nuevos_js:
                    lin_act = st.session_state.linea_actual
                    num_base = len([p for p in palmas_lote if p["Linea"] == lin_act]) + 1
                    for i_n, pt_n in enumerate(nuevos_js):
                        st.session_state.palmas_db.append({
                            "Codigo": f"{lin_act}·{num_base + i_n}",
                            "Finca": finca_sel,
                            "Lote": lote_sel,
                            "Linea": lin_act,
                            "Numero": str(num_base + i_n),
                            "Estado": pt_n.get("est", "Sana"),
                            "Caso": "",
                            "Origen": "Multipunto",
                            "Lat": round(float(pt_n["lat"]), 7),
                            "Lon": round(float(pt_n["lon"]), 7),
                            "Fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
                        })
                st.toast(f"✅ Actualizados {len(paquete.get('editados', []))} puntos y {len(nuevos_js)} nuevos")
                st.rerun()
            except Exception as e:
                st.error(f"Formato inválido: {e}")

# --- LATERAL DERECHO DESPLEGABLE ---
if col_der_panel is not None:
    with col_der_panel:
        with st.container(border=True):
            p_act = st.session_state.panel_derecho
            ch1, ch2 = st.columns([3.2, 1])
            ch1.markdown(f"**{p_act}**")
            if ch2.button("✕", key="cerrar_panel_der", use_container_width=True):
                st.session_state.panel_derecho = None
                st.rerun()

            if p_act == "Capas":
                st.session_state.sw_puntos = st.toggle("🌴 Puntos de palmas", value=st.session_state.sw_puntos)
                st.session_state.ver_malla_guia = st.toggle("📐 Malla triangular equilátera", value=st.session_state.ver_malla_guia)
                st.session_state.ver_metros_malla = st.toggle("📏 Mostrar metros entre puntos", value=st.session_state.ver_metros_malla)
                st.session_state.sw_numeros = st.toggle("🔢 Etiquetas línea·palma", value=st.session_state.sw_numeros)
                lineas_disp = sorted(list(set(p["Linea"] for p in palmas_lote)))
                st.session_state.filtro_linea = st.selectbox("Filtrar línea:", ["Todas"] + [f"Línea {l}" for l in lineas_disp])

            elif p_act == "Tablero":
                st.metric("🟢 Palmas Sanas", f"{sanas_count:,}")
                st.metric("🟡 Palmas Jóvenes", f"{joven_count:,}")
                st.metric("🔴 Fallas", f"{fallas_count:,}")
                if palmas_lote:
                    st.bar_chart(pd.DataFrame(palmas_lote).groupby("Estado").size(), color="#1de9b6")

            elif p_act == "Conteo":
                st.session_state.ver_malla_guia = st.toggle("📐 Malla triangular equilátera", value=st.session_state.ver_malla_guia)
                st.session_state.ver_metros_malla = st.toggle("📏 Mostrar metros entre puntos", value=st.session_state.ver_metros_malla)
                reemplazar_ant = st.checkbox("Reemplazar conteo anterior del lote", value=True)
                c_m1, c_m2 = st.columns(2)
                dist_malla = c_m1.number_input("Marco (m):", 6.0, 12.0, 9.0, 0.1)
                ang_malla = c_m2.number_input("Ángulo (°):", -90, 90, 0, 1)
                sens_ia = st.slider("Sensibilidad IA (Cogollos):", 0.15, 0.85, 0.58, 0.05)

                if geom_lote_act is not None and st.button("🤖 Contar Cogollos con IA", type="primary", use_container_width=True):
                    with st.spinner("Detectando cogollos y calculando malla triangular..."):
                        if reemplazar_ant:
                            st.session_state.palmas_db = [
                                p for p in st.session_state.palmas_db
                                if not (p["Finca"].upper() == finca_sel.upper() and p["Lote"].upper() == lote_sel.upper())
                            ]
                        nuevos_ia = detectar_cogollos_ia_satelite(
                            geom_lote_act,
                            finca_sel,
                            lote_sel,
                            dist_min_m=round(dist_malla * 0.78, 1),
                            sensibilidad=sens_ia,
                            dist_malla_m=dist_malla,
                            angulo_deg=ang_malla,
                            detectar_fallas_malla=False,
                        )
                        st.session_state.palmas_db.extend(nuevos_ia)
                        st.rerun()

                if palmas_lote:
                    df_lote_kml = pd.DataFrame(palmas_lote)
                    st.download_button(
                        f"🌍 Descargar KML ({len(palmas_lote):,} puntos)",
                        exportar_a_kml(df_lote_kml, f"{finca_sel}_{lote_sel}").encode("utf-8"),
                        f"Malla_Palmas_{finca_sel}_{lote_sel}.kml",
                        "application/vnd.google-earth.kml+xml",
                        use_container_width=True,
                    )

            elif p_act == "Sanidad":
                plaga_sel = st.selectbox("Novedad:", ["Pudrición Cogollo (PC)", "Rata (RAT)", "Flecha", "Anillo Rojo", "Defoliador"])
                if st.button("+ Registrar en Lote", type="primary", use_container_width=True):
                    st.session_state.casos_sanidad.append({
                        "Fecha": datetime.now().strftime("%d/%m/%Y %H:%M"),
                        "Finca": finca_sel, "Lote": lote_sel, "Evento": plaga_sel,
                    })
                    st.success("Registrado")

            elif p_act == "Satelite":
                st.session_state.sw_satelite = st.toggle("Activar Sentinel-2", value=True)
                st.session_state.indice_sat = st.selectbox("Índice:", ["NDVI (Vigor)", "NDRE (Clorofila / N)", "NDWI (Estrés Hídrico)", "Ambientes de Manejo (3 Zonas)"])
                st.session_state.anio_sat = st.selectbox("Imagen:", ["Última limpia", "2025", "2024"])

            elif p_act == "Suelo":
                st.write(f"• **pH:** {suelo_d['pH']} · **CIC:** {suelo_d['CIC']}")
                st.write(f"• **Mat. Orgánica:** {suelo_d['MO']}%")
                st.write(f"• **Arcilla:** {suelo_d['Arcilla']}% · **Arena:** {suelo_d['Arena']}%")

            elif p_act == "Clima":
                for d_inf in clima_d["semana"]:
                    st.markdown(
                        f"<div style='background:#211238; padding:6px 8px; border-radius:8px; margin-bottom:4px; font-size:11.5px;'>"
                        f"<b>{d_inf['Día']} ({d_inf['Fecha']})</b> · {d_inf['Mín (°C)']}°/{d_inf['Máx (°C)']}° · 🌧️ {d_inf['Lluvia (mm)']} mm"
                        f"</div>",
                        unsafe_allow_html=True,
                    )

            elif p_act == "Exportar":
                if st.session_state.palmas_db:
                    df_exp = pd.DataFrame(st.session_state.palmas_db)
                    st.download_button("🌍 Google Earth (.kml)", exportar_a_kml(df_exp, finca_sel).encode("utf-8"), f"Censo_{finca_sel}.kml", "application/vnd.google-earth.kml+xml", use_container_width=True)
                    st.download_button("🌴 VitaIA (.csv)", exportar_formato_vitaia(df_exp).encode("utf-8"), f"VitaIA_{finca_sel}.csv", "text/csv", use_container_width=True)
                    st.download_button("🗺️ QGIS (.geojson)", exportar_a_geojson(df_exp).encode("utf-8"), f"Censo_{finca_sel}.geojson", "application/json", use_container_width=True)

# --- MAPA CENTRAL NATIVO DE ALTO RENDIMIENTO (CERO CONGELAMIENTO) ---
with col_mapa:
    centro_vista = centro_lote
    zoom_vista = 18

    pts_js = []
    for idx_db_p, p in zip(palmas_lote_indices, palmas_lote):
        if st.session_state.filtro_linea != "Todas" and f"Línea {p['Linea']}" != st.session_state.filtro_linea:
            continue
        pts_js.append({
            "idx": idx_db_p,
            "cod": p["Codigo"],
            "lin": p["Linea"],
            "num": p["Numero"],
            "est": p["Estado"],
            "caso": p.get("Caso", ""),
            "lat": float(p["Lat"]),
            "lon": float(p["Lon"]),
        })

    aristas_js = []
    if st.session_state.ver_malla_guia and len(pts_js) >= 4:
        pts_arr = np.array([[p["lon"], p["lat"]] for p in pts_js])
        try:
            tri = Delaunay(pts_arr)
            aristas_set = set()
            for simplex in tri.simplices:
                for i in range(3):
                    a, b = sorted((int(simplex[i]), int(simplex[(i + 1) % 3])))
                    aristas_set.add((a, b))
            lat_ref = float(np.mean(pts_arr[:, 1]))
            m_lat = 111320.0
            m_lon = 111320.0 * math.cos(math.radians(lat_ref))
            for a, b in aristas_set:
                dist_m = math.hypot((pts_arr[a, 0] - pts_arr[b, 0]) * m_lon, (pts_arr[a, 1] - pts_arr[b, 1]) * m_lat)
                if 5.5 <= dist_m <= 12.5:
                    aristas_js.append({
                        "p1": [float(pts_arr[a, 1]), float(pts_arr[a, 0])],
                        "p2": [float(pts_arr[b, 1]), float(pts_arr[b, 0])],
                        "d": round(dist_m, 1),
                    })
        except Exception:
            pass

    polis_js = []
    if tiene_kml and not gdf_lotes.empty:
        for _, row_l in gdf_lotes.iterrows():
            geom_g = row_l.geometry
            if geom_g.geom_type == "Polygon":
                coords_p = [[[c[1], c[0]] for c in geom_g.exterior.coords]]
            elif geom_g.geom_type == "MultiPolygon":
                coords_p = [[[c[1], c[0]] for c in g.exterior.coords] for g in geom_g.geoms]
            else:
                coords_p = []
            polis_js.append({
                "name": row_l["Name"],
                "ha": row_l["Ha"],
                "activo": bool(row_l["Name"] == lote_sel),
                "coords": coords_p,
            })

        host_sat = "mt1." + "google.com"
    cdn_leaf = "https://cdnjs." + "cloudflare.com"
    html_mapa_fluido = f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no" />
      <link rel="stylesheet" href="{cdn_leaf}/leaflet.min.css" />
      <script src="{cdn_leaf}/leaflet.min.js"></script>
      <style>
        body {{ margin:0; padding:0; background:#130921; font-family: 'Inter', sans-serif; overflow:hidden; }}
        #map {{ width:100%; height:640px; border-radius:16px; }}

        .toolbar-float {{
          position:absolute; top:12px; left:54px; z-index:1000;
          display:flex; gap:6px; background:rgba(27,14,46,0.92);
          padding:6px 10px; border-radius:12px; border:1px solid #3a2063; flex-wrap:wrap;
        }}
        .btn-tool {{
          background:#24133d; color:#e0d4fc; border:1px solid #4a2a7a;
          padding:6px 10px; border-radius:8px; font-size:12px; font-weight:700; cursor:pointer;
        }}
        .btn-tool.active {{ background:#1de9b6; color:#0b1915; border-color:#1de9b6; }}
        .edit-popup {{
          position:absolute; bottom:16px; left:50%; transform:translateX(-50%);
          z-index:1000; background:#1b0e2e; color:#fff; border:1px solid #1de9b6;
          padding:10px 14px; border-radius:14px; display:none; gap:8px; align-items:center;
          box-shadow:0 8px 24px rgba(0,0,0,0.65); flex-wrap:wrap; width:92%; max-width:600px;
        }}
        .btn-est {{ border:none; padding:6px 10px; border-radius:8px; font-weight:800; font-size:12px; cursor:pointer; }}
        .dist-lbl {{
          font-size:9px; color:#00e5ff; background:rgba(19,9,33,0.75);
          padding:1px 3px; border-radius:4px; font-weight:700; white-space:nowrap;
        }}
      </style>
    </head>
    <body>
      <div class="toolbar-float">
        <button id="btnNavegar" class="btn-tool active" onclick="setModo('editar')">👆 Editar / Centrar</button>
        <button id="btnMulti" class="btn-tool" onclick="setModo('multipunto')">➕ Multipunto Cogollos</button>
        <button id="btnGPS" class="btn-tool" onclick="ubicarGPS()">📍 Mi GPS</button>
        <button id="btnCopiar" class="btn-tool" style="border-color:#00e5ff; color:#00e5ff;" onclick="copiarPaquete()">📋 Copiar Cambios (0)</button>
      </div>

      <div id="editBar" class="edit-popup">
        <span id="lblPalma" style="font-weight:800; font-size:13px; color:#1de9b6;">Palma</span>
        <span style="font-size:11px; color:#cbb6f5;">(Arrastra el punto blanco al cogollo)</span>
        <button class="btn-est" style="background:#1de9b6; color:#000;" onclick="cambiarEstado('Sana')">🟢 Sana</button>
        <button class="btn-est" style="background:#ffea00; color:#000;" onclick="cambiarEstado('Palma Joven')">🟡 Joven</button>
        <button class="btn-est" style="background:#ff1744; color:#fff;" onclick="cambiarEstado('Falla')">🔴 Falla</button>
        <button class="btn-est" style="background:#ffab00; color:#000;" onclick="cambiarEstado('Por confirmar')">🟠 Confirmar</button>
        <button class="btn-est" style="background:#3a2063; color:#fff;" onclick="cerrarEdit()">✕</button>
      </div>

      <div id="map"></div>

      <script>
        const puntosData = {json.dumps(pts_js)};
        const aristasData = {json.dumps(aristas_js)};
        const polisData = {json.dumps(polis_js)};
        const verMetros = {json.dumps(bool(st.session_state.ver_metros_malla))};
        const swPuntos = {json.dumps(bool(st.session_state.sw_puntos))};

        const map = L.map('map', {{ preferCanvas: true, maxZoom: 21 }}).setView([{centro_vista[0]}, {centro_vista[1]}], {zoom_vista});
        L.tileLayer('https://{host_sat}/vt/lyrs=s&x={{x}}&y={{y}}&z={{z}}', {{ maxZoom: 21 }}).addTo(map);

        polisData.forEach(p => {{
          L.polygon(p.coords, {{
            color: p.activo ? '#1de9b6' : '#b388ff',
            weight: p.activo ? 3 : 1.5,
            fillColor: p.activo ? '#1de9b6' : '#7c4dff',
            fillOpacity: p.activo ? 0.08 : 0.03
          }}).addTo(map);
        }});

        aristasData.forEach(a => {{
          L.polyline([a.p1, a.p2], {{ color: '#00e5ff', weight: 1.1, opacity: 0.48 }}).addTo(map);
          if (verMetros && aristasData.length <= 450) {{
            const mid = [(a.p1[0] + a.p2[0]) / 2, (a.p1[1] + a.p2[1]) / 2];
            L.marker(mid, {{
              interactive: false,
              icon: L.divIcon({{ className: '', html: `<span class="dist-lbl">${{a.d}}m</span>` }})
            }}).addTo(map);
          }}
        }});

        const colorEstado = (est, caso) => {{
          if (caso) return '#ff1744';
          if (est === 'Sana') return '#00e5ff';
          if (est === 'Palma Joven' || est === 'Resiembra') return '#ffea00';
          if (est === 'Falla') return '#ff1744';
          return '#ffab00';
        }};

        let modoActual = 'editar';
        let markerArrastre = null;
        let palmaSeleccionada = null;
        let editadosMap = {{}};
        let nuevosPuntos = [];

        function actualizarContador() {{
          const total = Object.keys(editadosMap).length + nuevosPuntos.length;
          document.getElementById('btnCopiar').innerText = `📋 Copiar Cambios (${{total}})`;
        }}

        if (swPuntos) {{
          puntosData.forEach(pt => {{
            const cm = L.circleMarker([pt.lat, pt.lon], {{
              radius: 4.5,
              color: colorEstado(pt.est, pt.caso),
              fillColor: colorEstado(pt.est, pt.caso),
              fillOpacity: 0.92,
              weight: 1.5
            }}).addTo(map);

            cm.on('click', (e) => {{
              L.DomEvent.stopPropagation(e);
              seleccionarPalma(pt, cm);
            }});
          }});
        }}

        function setModo(m) {{
          modoActual = m;
          document.getElementById('btnNavegar').classList.toggle('active', m === 'editar');
          document.getElementById('btnMulti').classList.toggle('active', m === 'multipunto');
          if (m === 'multipunto') cerrarEdit();
        }}

        function seleccionarPalma(pt, cm) {{
          palmaSeleccionada = {{ pt, cm }};
          document.getElementById('lblPalma').innerText = `L${{pt.cod}} · ${{pt.est}}`;
          document.getElementById('editBar').style.display = 'flex';

          if (markerArrastre) map.removeLayer(markerArrastre);
          markerArrastre = L.marker([pt.lat, pt.lon], {{
            draggable: true,
            icon: L.divIcon({{
              className: '',
              html: '<div style="width:18px;height:18px;border-radius:50%;background:#fff;border:3px solid #1de9b6;box-shadow:0 0 8px #000;"></div>',
              iconSize: [18, 18],
              iconAnchor: [9, 9]
            }})
          }}).addTo(map);

          markerArrastre.on('dragend', () => {{
            const pos = markerArrastre.getLatLng();
            pt.lat = Number(pos.lat.toFixed(7));
            pt.lon = Number(pos.lng.toFixed(7));
            cm.setLatLng(pos);
            editadosMap[pt.idx] = pt;
            actualizarContador();
          }});
        }}

        function cambiarEstado(nuevoEst) {{
          if (!palmaSeleccionada) return;
          const {{ pt, cm }} = palmaSeleccionada;
          pt.est = nuevoEst;
          const c = colorEstado(nuevoEst, '');
          cm.setStyle({{ color: c, fillColor: c }});
          document.getElementById('lblPalma').innerText = `L${{pt.cod}} · ${{pt.est}}`;
          editadosMap[pt.idx] = pt;
          actualizarContador();
        }}

        function cerrarEdit() {{
          document.getElementById('editBar').style.display = 'none';
          if (markerArrastre) {{ map.removeLayer(markerArrastre); markerArrastre = null; }}
          palmaSeleccionada = null;
        }}

        map.on('click', (e) => {{
          if (modoActual !== 'multipunto') return;
          const lat = Number(e.latlng.lat.toFixed(7));
          const lon = Number(e.latlng.lng.toFixed(7));
          nuevosPuntos.push({{ lat, lon, est: 'Sana' }});
          L.circleMarker([lat, lon], {{
            radius: 5, color: '#1de9b6', fillColor: '#1de9b6', fillOpacity: 0.95
          }}).addTo(map);
          actualizarContador();
        }});

        function ubicarGPS() {{
          map.locate({{ setView: true, maxZoom: 19, enableHighAccuracy: true }});
        }}
        map.on('locationfound', (e) => {{
          L.circleMarker(e.latlng, {{ radius: 7, color: '#ffffff', fillColor: '#2979ff', fillOpacity: 1 }}).addTo(map);
        }});

        function copiarPaquete() {{
          const payload = JSON.stringify({{ editados: Object.values(editadosMap), nuevos: nuevosPuntos }});
          navigator.clipboard.writeText(payload).then(() => {{
            alert('✅ Cambios copiados. Pégalos en el panel izquierdo ("Aplicar cambios del mapa a la nube") para guardarlos.');
          }}).catch(() => {{
            prompt('Copia este texto (Ctrl+C) y pégalo en el panel izquierdo:', payload);
          }});
        }}
      </script>
    </body>
    </html>
    """
    components.html(html_mapa_fluido, height=650, scrolling=False)
