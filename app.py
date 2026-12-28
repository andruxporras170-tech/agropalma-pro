import base64
from datetime import datetime, timedelta
from io import BytesIO
import json
import math
import os
import tempfile
import xml.etree.ElementTree as ET
import folium
from folium.plugins import LocateControl, MeasureControl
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
    iframe[title="streamlit_folium.st_folium"] {
        touch-action: none !important;
    }
    header[data-testid="stHeader"] { background: transparent; height: 0px; }
    .block-container { padding-top: 0.5rem; padding-bottom: 0.6rem; max-width: 99%; }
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
    .linea-pill {
        background: #281642; border: 1px solid #4a2a7a; border-radius: 10px;
        padding: 7px; text-align: center; font-weight: 800; font-size: 15px; color: #ffffff;
    }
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
    "punto_pendiente": None,
    "palma_editando_idx": None,
    "ultimo_clic": None,
    "foco_mapa": None,
    "lote_previo": None,
    "sw_puntos": True,
    "sw_numeros": False,
    "sw_satelite": False,
    "ver_malla_guia": True,
    "ver_metros_malla": True,
    "ver_track_mapa": True,
    "indice_sat": "NDVI (Vigor)",
    "anio_sat": "Última limpia",
    "filtro_linea": "Todas",
    "track_activo": False,
    "track_puntos": [],
}
for k_def, v_def in defaults.items():
    if k_def not in st.session_state:
        st.session_state[k_def] = v_def

def restar_linea():
    if st.session_state.linea_actual > 1:
        st.session_state.linea_actual -= 1

def sumar_linea():
    st.session_state.linea_actual += 1

def guardar_palma(finca, lote, linea, num, estado, caso, lat, lon):
    st.session_state.palmas_db.append({
        "Codigo": f"{linea}·{num}", "Finca": finca, "Lote": lote,
        "Linea": linea, "Numero": str(num), "Estado": estado, "Caso": caso,
        "Origen": "Agregada", "Lat": round(lat, 7), "Lon": round(lon, 7),
        "Fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
    })
    st.session_state.punto_pendiente = None

def desplazar_palma_metros(idx_db, d_norte_m, d_este_m):
    p_obj = st.session_state.palmas_db[idx_db]
    lat_act = float(p_obj["Lat"])
    lon_act = float(p_obj["Lon"])
    d_lat = d_norte_m / 111320.0
    d_lon = d_este_m / (111320.0 * math.cos(math.radians(lat_act)))
    p_obj["Lat"] = round(lat_act + d_lat, 7)
    p_obj["Lon"] = round(lon_act + d_lon, 7)
    p_obj["Fecha"] = datetime.now().strftime("%Y-%m-%d %H:%M")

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
# VISTA 2: OPERACIÓN DE LOTE (EDICIÓN DE PUNTOS, CENTRADO Y METROS EN MALLA)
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
    st.session_state.punto_pendiente = None
    st.session_state.palma_editando_idx = None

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

tiene_panel_der = (
    (st.session_state.panel_derecho is not None)
    or (st.session_state.punto_pendiente is not None)
    or (st.session_state.palma_editando_idx is not None)
)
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
    if n2.button("〰️\nTrack", use_container_width=True):
        st.session_state.palma_editando_idx = None
        st.session_state.panel_derecho = "Track" if st.session_state.panel_derecho != "Track" else None
        st.rerun()
    if n3.button("⊞\nTablero", use_container_width=True):
        st.session_state.palma_editando_idx = None
        st.session_state.panel_derecho = "Tablero" if st.session_state.panel_derecho != "Tablero" else None
        st.rerun()
    if n4.button("🗂️\nCapas", use_container_width=True):
        st.session_state.palma_editando_idx = None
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
    g1, g2, g3 = st.columns(3)
    if g1.button("🤖\nConteo IA", use_container_width=True):
        st.session_state.palma_editando_idx = None
        st.session_state.panel_derecho = "Conteo" if st.session_state.panel_derecho != "Conteo" else None
        st.rerun()
    if g2.button("🐞\nSanidad", use_container_width=True):
        st.session_state.palma_editando_idx = None
        st.session_state.panel_derecho = "Sanidad" if st.session_state.panel_derecho != "Sanidad" else None
        st.rerun()
    if g3.button("🛰️\nSatélite", use_container_width=True):
        st.session_state.palma_editando_idx = None
        st.session_state.panel_derecho = "Satelite" if st.session_state.panel_derecho != "Satelite" else None
        st.rerun()

    g4, g5 = st.columns(2)
    if g4.button("🌱\nSuelo", use_container_width=True):
        st.session_state.palma_editando_idx = None
        st.session_state.panel_derecho = "Suelo" if st.session_state.panel_derecho != "Suelo" else None
        st.rerun()
    if g5.button("🌦️\nClima", use_container_width=True):
        st.session_state.palma_editando_idx = None
        st.session_state.panel_derecho = "Clima" if st.session_state.panel_derecho != "Clima" else None
        st.rerun()

    cs1, cs2 = st.columns(2)
    if cs1.button("☁️ Guardar", type="primary", use_container_width=True):
        if guardar_en_nube():
            st.toast("✅ Sincronizado en GitHub")
    if cs2.button("🌍 Export KML", use_container_width=True):
        st.session_state.palma_editando_idx = None
        st.session_state.panel_derecho = "Exportar" if st.session_state.panel_derecho != "Exportar" else None
        st.rerun()

# --- LATERAL DERECHO DESPLEGABLE (EDICIÓN DE PALMA, CENTRADO Y PANELES) ---
if col_der_panel is not None:
    with col_der_panel:
        with st.container(border=True):
            # 1. Editor de palma existente (al tocar un punto ya marcado)
            if st.session_state.palma_editando_idx is not None and 0 <= st.session_state.palma_editando_idx < len(st.session_state.palmas_db):
                idx_ed = st.session_state.palma_editando_idx
                p_ed = st.session_state.palmas_db[idx_ed]

                ce1, ce2 = st.columns([3.2, 1])
                ce1.markdown(f"**✏️ Editar Palma L{p_ed['Codigo']}**")
                if ce2.button("✕", key="cerrar_ed_palma", use_container_width=True):
                    st.session_state.palma_editando_idx = None
                    st.session_state.punto_pendiente = None
                    st.rerun()

                st.caption(f"📍 {p_ed['Lat']}, {p_ed['Lon']}")

                # Controles finos para centrar el punto en el cogollo (pasos de 0.5 m)
                st.markdown("**🎯 Centrar en Cogollo (±0.5 m):**")
                cm_n1, cm_n2, cm_n3 = st.columns(3)
                if cm_n2.button("⬆️ N", key="mv_n", use_container_width=True):
                    desplazar_palma_metros(idx_ed, 0.5, 0.0)
                    st.rerun()
                cm_m1, cm_m2, cm_m3 = st.columns(3)
                if cm_m1.button("⬅️ O", key="mv_o", use_container_width=True):
                    desplazar_palma_metros(idx_ed, 0.0, -0.5)
                    st.rerun()
                if cm_m3.button("➡️ E", key="mv_e", use_container_width=True):
                    desplazar_palma_metros(idx_ed, 0.0, 0.5)
                    st.rerun()
                cm_s1, cm_s2, cm_s3 = st.columns(3)
                if cm_s2.button("⬇️ S", key="mv_s", use_container_width=True):
                    desplazar_palma_metros(idx_ed, -0.5, 0.0)
                    st.rerun()

                # Si hizo otro clic cerca para reubicar directamente el punto
                if st.session_state.punto_pendiente:
                    n_lat, n_lon = st.session_state.punto_pendiente
                    if st.button(f"📌 Mover punto a clic ({n_lat}, {n_lon})", use_container_width=True):
                        p_ed["Lat"], p_ed["Lon"] = n_lat, n_lon
                        p_ed["Fecha"] = datetime.now().strftime("%Y-%m-%d %H:%M")
                        st.session_state.punto_pendiente = None
                        st.rerun()

                estados_lista = ["Sana", "Palma Joven", "Falla", "Resiembra", "Por confirmar"]
                idx_est_act = estados_lista.index(p_ed["Estado"]) if p_ed["Estado"] in estados_lista else 0
                nuevo_est = st.selectbox("Estado:", estados_lista, index=idx_est_act, key="ed_est_sel")

                casos_lista = ["", "PC", "Rata", "Flecha", "Anillo Rojo", "Defoliador"]
                idx_caso_act = casos_lista.index(p_ed.get("Caso", "")) if p_ed.get("Caso", "") in casos_lista else 0
                nuevo_caso = st.selectbox("Novedad / Plaga:", casos_lista, index=idx_caso_act, key="ed_caso_sel")

                c_sv1, c_sv2 = st.columns([1.6, 1])
                if c_sv1.button("✅ Aplicar", type="primary", use_container_width=True):
                    p_ed["Estado"] = nuevo_est
                    p_ed["Caso"] = nuevo_caso
                    p_ed["Fecha"] = datetime.now().strftime("%Y-%m-%d %H:%M")
                    st.session_state.palma_editando_idx = None
                    st.session_state.punto_pendiente = None
                    st.rerun()
                if c_sv2.button("🗑️ Borrar", use_container_width=True):
                    st.session_state.palmas_db.pop(idx_ed)
                    st.session_state.palma_editando_idx = None
                    st.session_state.punto_pendiente = None
                    st.rerun()

            # 2. Agregar nueva palma al tocar un espacio vacío
            elif st.session_state.punto_pendiente:
                lat_n, lon_n = st.session_state.punto_pendiente
                palmas_en_linea = [p for p in palmas_lote if p["Linea"] == st.session_state.linea_actual]
                sig_num = len(palmas_en_linea) + 1

                c_hd1, c_hd2 = st.columns([3, 1])
                c_hd1.markdown("**🌴 Nueva Palma**")
                if c_hd2.button("✕", key="cerrar_pt", use_container_width=True):
                    st.session_state.punto_pendiente = None
                    st.rerun()

                st.caption(f"📍 {lat_n}, {lon_n}")
                cb1, cb2, cb3 = st.columns([0.8, 1.6, 0.8])
                cb1.button("➖", on_click=restar_linea, use_container_width=True)
                cb2.markdown(f"<div class='linea-pill'>L{st.session_state.linea_actual} · #{sig_num}</div>", unsafe_allow_html=True)
                cb3.button("➕", on_click=sumar_linea, use_container_width=True)

                est_sel = st.selectbox("Estado", ["Sana", "Palma Joven", "Falla", "Resiembra", "Por confirmar"])
                caso_sel = st.selectbox("Novedad / Plaga", ["", "PC", "Rata", "Flecha", "Anillo Rojo", "Defoliador"])

                if st.button("✅ Guardar Palma", type="primary", use_container_width=True):
                    guardar_palma(finca_sel, lote_sel, st.session_state.linea_actual, sig_num, est_sel, caso_sel, lat_n, lon_n)
                    st.rerun()

            # 3. Herramientas laterales
            elif st.session_state.panel_derecho:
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
                    st.session_state.sw_satelite = st.toggle("🛰️ Vigor del satélite", value=st.session_state.sw_satelite)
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
                    ancla_actual = st.session_state.punto_pendiente or st.session_state.ultimo_clic
                    if ancla_actual:
                        st.caption(f"🎯 Cogollo ancla: {ancla_actual[0]}, {ancla_actual[1]}")
                    else:
                        st.caption("💡 Toca un cogollo en el mapa para anclar la malla.")

                    c_m1, c_m2 = st.columns(2)
                    dist_malla = c_m1.number_input("Marco (m):", 6.0, 12.0, 9.0, 0.1)
                    ang_malla = c_m2.number_input("Ángulo (°):", -90, 90, 0, 1)
                    sens_ia = st.slider("Sensibilidad IA (Cogollos):", 0.15, 0.85, 0.58, 0.05)
                    usar_malla_ia = st.checkbox("Forzar malla teórica (requiere cogollo ancla y ángulo)", value=False)

                    if geom_lote_act is not None and st.button("🤖 Contar Cogollos y Malla", type="primary", use_container_width=True):
                        with st.spinner("Detectando cogollos y midiendo triángulos..."):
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
                                ancla_latlon=ancla_actual,
                                angulo_deg=ang_malla,
                                detectar_fallas_malla=usar_malla_ia,
                            )
                            st.session_state.palmas_db.extend(nuevos_ia)
                            st.session_state.punto_pendiente = None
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

                elif p_act == "Track":
                    if st.button("▶️ Iniciar Track" if not st.session_state.track_activo else "⏹️ Guardar Track", type="primary", use_container_width=True):
                        if not st.session_state.track_activo:
                            st.session_state.track_activo = True
                            st.session_state.track_puntos = [centro_lote]
                        else:
                            if len(st.session_state.track_puntos) >= 2:
                                st.session_state.tracks_db.append({
                                    "Fecha": datetime.now().strftime("%d/%m %H:%M"),
                                    "Finca": finca_sel, "Lote": lote_sel,
                                    "Puntos": st.session_state.track_puntos,
                                })
                            st.session_state.track_activo = False
                        st.rerun()

                elif p_act == "Exportar":
                    if st.session_state.palmas_db:
                        df_exp = pd.DataFrame(st.session_state.palmas_db)
                        st.download_button("🌍 Google Earth (.kml)", exportar_a_kml(df_exp, finca_sel).encode("utf-8"), f"Censo_{finca_sel}.kml", "application/vnd.google-earth.kml+xml", use_container_width=True)
                        st.download_button("🌴 VitaIA (.csv)", exportar_formato_vitaia(df_exp).encode("utf-8"), f"VitaIA_{finca_sel}.csv", "text/csv", use_container_width=True)
                        st.download_button("🗺️ QGIS (.geojson)", exportar_a_geojson(df_exp).encode("utf-8"), f"Censo_{finca_sel}.geojson", "application/json", use_container_width=True)

# --- MAPA CENTRAL UNIFICADO ---
with col_mapa:
    # Si hay una palma en edición, centrar suavemente en ella
    if st.session_state.palma_editando_idx is not None and 0 <= st.session_state.palma_editando_idx < len(st.session_state.palmas_db):
        p_foco = st.session_state.palmas_db[st.session_state.palma_editando_idx]
        centro_vista = [p_foco["Lat"], p_foco["Lon"]]
        zoom_vista = 20
    else:
        centro_vista = centro_lote
        zoom_vista = 17

    mapa = folium.Map(location=centro_vista, zoom_start=zoom_vista, max_zoom=21)
    host_g = "mt1." + "google.com"
    folium.TileLayer(tiles=f"https://{host_g}/vt/lyrs=s&x={{x}}&y={{y}}&z={{z}}", attr="Google", max_zoom=21).add_to(mapa)

    LocateControl(auto_start=False, flyTo=True, locateOptions={"enableHighAccuracy": True, "maxZoom": 19}).add_to(mapa)
    MeasureControl(position="topleft", primary_length_unit="meters", primary_area_unit="hectares").add_to(mapa)

    if tiene_kml and not gdf_lotes.empty:
        for _, row_l in gdf_lotes.iterrows():
            es_activo = row_l["Name"] == lote_sel
            folium.GeoJson(
                row_l.geometry,
                style_function=lambda x, act=es_activo: {
                    "fillColor": "#1de9b6" if act else "#7c4dff",
                    "color": "#1de9b6" if act else "#b388ff",
                    "weight": 3 if act else 1.5,
                    "fillOpacity": 0.10 if act else 0.04,
                },
                highlight_function=lambda x: {
                    "fillColor": "#00e5ff",
                    "color": "#ffffff",
                    "weight": 3.5,
                    "fillOpacity": 0.28,
                },
                tooltip=f"Clic para seleccionar: {row_l['Name']} ({row_l['Ha']} ha)",
            ).add_to(mapa)

    if st.session_state.sw_satelite and geom_lote_act is not None:
        bounds_l = list(geom_lote_act.bounds)
        geom_json = gpd.GeoSeries([geom_lote_act], crs="EPSG:4326").to_json()
        img_sat, fecha_sat, stats_sat = obtener_capa_satelital_precision(
            bounds_l, geom_json, st.session_state.anio_sat, st.session_state.indice_sat
        )
        if img_sat:
            folium.raster_layers.ImageOverlay(
                image=img_sat,
                bounds=[[bounds_l[1], bounds_l[0]], [bounds_l[3], bounds_l[2]]],
                opacity=0.72,
            ).add_to(mapa)

    if st.session_state.ver_track_mapa:
        for tr in st.session_state.tracks_db:
            if tr["Finca"].upper() == finca_sel.upper() and len(tr["Puntos"]) >= 2:
                folium.PolyLine(tr["Puntos"], color="#00e5ff", weight=4).add_to(mapa)
        if len(st.session_state.track_puntos) >= 2:
            folium.PolyLine(st.session_state.track_puntos, color="#ffab00", weight=4, dash_array="6").add_to(mapa)

    # Malla triangular equilátera + etiquetas de metros entre puntos
    if st.session_state.ver_malla_guia and len(palmas_lote) >= 4:
        pts_arr = np.array([[p["Lon"], p["Lat"]] for p in palmas_lote])
        try:
            tri = Delaunay(pts_arr)
            aristas = set()
            for simplex in tri.simplices:
                for i in range(3):
                    a, b = sorted((int(simplex[i]), int(simplex[(i + 1) % 3])))
                    aristas.add((a, b))

            lat_ref = float(np.mean(pts_arr[:, 1]))
            m_lat = 111320.0
            m_lon = 111320.0 * math.cos(math.radians(lat_ref))
            segmentos_tri = []
            etiquetas_dist = []

            for a, b in aristas:
                dx_m = (pts_arr[a, 0] - pts_arr[b, 0]) * m_lon
                dy_m = (pts_arr[a, 1] - pts_arr[b, 1]) * m_lat
                dist_m = math.hypot(dx_m, dy_m)
                if 5.5 <= dist_m <= 12.5:
                    p1_ll = [float(pts_arr[a, 1]), float(pts_arr[a, 0])]
                    p2_ll = [float(pts_arr[b, 1]), float(pts_arr[b, 0])]
                    segmentos_tri.append([p1_ll, p2_ll])

                    if st.session_state.ver_metros_malla:
                        mid_lat = (p1_ll[0] + p2_ll[0]) / 2.0
                        mid_lon = (p1_ll[1] + p2_ll[1]) / 2.0
                        etiquetas_dist.append((mid_lat, mid_lon, round(dist_m, 1)))

            if segmentos_tri:
                folium.PolyLine(
                    segmentos_tri,
                    color="#00e5ff",
                    weight=1.1,
                    opacity=0.50,
                ).add_to(mapa)

            # Mostrar medidas en metros (máximo 250 etiquetas más cercanas al centro para mantener fluidez)
            if st.session_state.ver_metros_malla and etiquetas_dist:
                etiquetas_dist.sort(key=lambda e: math.hypot(e[0] - centro_vista[0], e[1] - centro_vista[1]))
                for m_lat_p, m_lon_p, d_val in etiquetas_dist[:250]:
                    folium.Marker(
                        location=[m_lat_p, m_lon_p],
                        icon=folium.DivIcon(
                            html=(
                                "<div style='font-size:8.5px; color:#00e5ff; background:rgba(19,9,33,0.72); "
                                "padding:1px 3px; border-radius:4px; white-space:nowrap; font-weight:700;'>"
                                f"{d_val}m</div>"
                            )
                        ),
                    ).add_to(mapa)
        except Exception:
            pass

    if st.session_state.sw_puntos and palmas_lote:
        colores_est = {
            "Sana": "#1de9b6",          # Verde: Palma Sana
            "Palma Joven": "#ffea00",   # Amarillo: Palma Joven
            "Resiembra": "#ffab00",     # Ámbar: Resiembra
            "Falla": "#ff1744",         # Rojo: Falla / Puesto vacío
            "Por confirmar": "#00e5ff",
        }
        for idx_db_p, p in zip(palmas_lote_indices, palmas_lote):
            if st.session_state.filtro_linea != "Todas" and f"Línea {p['Linea']}" != st.session_state.filtro_linea:
                continue
            es_editada = (st.session_state.palma_editando_idx == idx_db_p)
            col_p = "#ffffff" if es_editada else ("#ff1744" if p.get("Caso") else colores_est.get(p["Estado"], "#1de9b6"))
                        folium.CircleMarker(
                location=[p["Lat"], p["Lon"]],
                radius=7.5 if es_editada else 4.5,
                color="#00e5ff" if es_editada else col_p,
                weight=3 if es_editada else 1.5,
                fill=True,
                fill_color=col_p,
                fill_opacity=0.95,
                tooltip=f"Clic para editar/centrar: L{p['Codigo']} · {p['Estado']}",
            ).add_to(mapa)
            if st.session_state.sw_numeros:
                folium.Marker(
                    location=[p["Lat"], p["Lon"]],
                    icon=folium.DivIcon(html=f"<div style='font-size:9px; color:#fff; font-weight:bold; text-shadow:1px 1px 2px #000;'>{p['Codigo']}</div>"),
                ).add_to(mapa)

    if st.session_state.punto_pendiente:
        folium.Marker(location=st.session_state.punto_pendiente, icon=folium.Icon(color="green", icon="plus", prefix="fa")).add_to(mapa)

    out_mapa = st_folium(
        mapa,
        width=1150,
        height=680,
        returned_objects=["last_clicked"],
        key="mapa_operativo_lote",
    )

    if out_mapa and out_mapa.get("last_clicked"):
        clic_actual = [round(out_mapa["last_clicked"]["lat"], 7), round(out_mapa["last_clicked"]["lng"], 7)]
        if clic_actual != st.session_state.ultimo_clic:
            st.session_state.ultimo_clic = clic_actual
            pt_clic_lote = Point(clic_actual[1], clic_actual[0])

            # 1. Verificar si tocó otro lote vecino para cambiar de lote
            cambio_lote = False
            if tiene_kml and not gdf_lotes.empty and (geom_lote_act is None or not geom_lote_act.contains(pt_clic_lote)):
                otro_lote = gdf_lotes[gdf_lotes.geometry.contains(pt_clic_lote)]
                if not otro_lote.empty:
                    nuevo_nombre_lote = otro_lote.iloc[0]["Name"]
                    if nuevo_nombre_lote != lote_sel:
                        st.session_state.lote_activo = nuevo_nombre_lote
                        st.session_state.lote_previo = f"{finca_sel}_{nuevo_nombre_lote}"
                        st.session_state.punto_pendiente = None
                        st.session_state.palma_editando_idx = None
                        cambio_lote = True

            if not cambio_lote:
                # 2. Si ya está editando una palma, guardar el nuevo clic como destino para re-centrarla
                if st.session_state.palma_editando_idx is not None:
                    st.session_state.punto_pendiente = clic_actual
                else:
                    # 3. Buscar si tocó una palma existente (radio <= 3.6 metros) para editarla/centrarla
                    idx_cercano = None
                    dist_min_clic = 999.0
                    m_lat_c = 111320.0
                    m_lon_c = 111320.0 * math.cos(math.radians(clic_actual[0]))
                    for idx_db_p, p in zip(palmas_lote_indices, palmas_lote):
                        d_m = math.hypot((p["Lat"] - clic_actual[0]) * m_lat_c, (p["Lon"] - clic_actual[1]) * m_lon_c)
                        if d_m < dist_min_clic:
                            dist_min_clic = d_m
                            idx_cercano = idx_db_p

                    if idx_cercano is not None and dist_min_clic <= 3.6:
                        st.session_state.palma_editando_idx = idx_cercano
                        st.session_state.punto_pendiente = None
                    else:
                        st.session_state.punto_pendiente = clic_actual
                        if st.session_state.track_activo:
                            st.session_state.track_puntos.append(clic_actual)
            st.rerun()
