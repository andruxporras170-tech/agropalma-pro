import base64
from datetime import datetime, timedelta
from io import BytesIO
import json
import math
import os
import tempfile
import xml.etree.ElementTree as ET
import folium
from folium.plugins import Draw, LocateControl, MeasureControl
import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import planetary_computer
import pystac_client
import rasterio
from rasterio.mask import mask
import requests
from shapely.geometry import LineString, Point, Polygon
import streamlit as st
from streamlit_folium import st_folium

st.set_page_config(
    page_title="AgroPalma Campo · Agricultura de Precisión",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# --- ESTILO VISUAL OSCURO PREMIUM (ESTILO VITA CAMPO) ---
st.markdown(
    """
    <style>
    .stApp { background-color: #130921; color: #ffffff; font-family: 'Inter', sans-serif; }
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
    .conteo-num { font-size: 40px; font-weight: 800; color: #ffffff; line-height: 1.05; margin-top: 4px; }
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
    .finca-sub { font-size: 11.5px; color: #9e86c9; margin-bottom: 8px; }
    .lote-row { display: flex; align-items: center; gap: 10px; background: #24143d; padding: 8px 10px; border-radius: 10px; }
    .tablero-box {
        background: #190d2b; border: 1px solid #351d59; border-radius: 16px;
        padding: 14px 16px; margin-bottom: 10px;
    }
    .stat-tile {
        background: #22123b; border: 1px solid #3a2063; border-radius: 12px;
        padding: 10px 12px; text-align: left;
    }
    .stat-num { font-size: 22px; font-weight: 800; color: #40c4ff; }
    .stat-lbl { font-size: 11.5px; color: #b39ddb; }
    .dia-card {
        background: #1d1033; border: 1px solid #3b2063; border-radius: 12px;
        padding: 8px; text-align: center;
    }
    .bottom-sheet {
        background: #1b0e2e; border: 1.5px solid #2e1a4d; border-radius: 16px;
        padding: 12px 16px; margin-top: 6px;
    }
    .linea-pill {
        background: #281642; border: 1px solid #4a2a7a; border-radius: 10px;
        padding: 7px; text-align: center; font-weight: 800; font-size: 15px; color: #ffffff;
    }
    .legend-bar {
        background: #161b26; border: 1px solid #303a4f; border-radius: 10px;
        padding: 8px 12px; margin-top: 6px; color: #ffffff; font-size: 12px;
    }
    .legend-grad {
        height: 10px; border-radius: 5px; margin: 5px 0;
        background: linear-gradient(90deg, #1e88e5 0%, #43a047 30%, #fdd835 60%, #fb8c00 80%, #e53935 100%);
    }
    .update-banner {
        background: #1e1136; border: 1px solid #4527a0; border-radius: 14px;
        padding: 8px 14px; margin-top: 8px; display: flex; align-items: center;
        justify-content: space-between; font-size: 12.5px; color: #e0d4fc;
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
VERSION_APP = "1.4.0 · Campo Pro"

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
        "notas_db": st.session_state.notas_db,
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

def gdf_a_kml_texto(gdf, nombre_doc="Finca"):
    placemarks = []
    for idx, row in gdf.iterrows():
        geom = row.geometry
        if geom is None or geom.is_empty:
            continue
        poly = geom.geoms[0] if geom.geom_type == "MultiPolygon" else geom
        if poly.geom_type != "Polygon":
            continue
        coords_str = " ".join([f"{c[0]},{c[1]},0" for c in poly.exterior.coords])
        nombre_lote = str(row.get("Name", f"Lote {idx+1}"))
        placemarks.append(
            "<Placemark>"
            f"<name>{nombre_lote}</name>"
            f"<Polygon><outerBoundaryIs><LinearRing><coordinates>{coords_str}</coordinates></LinearRing></outerBoundaryIs></Polygon>"
            "</Placemark>"
        )
    return (
        "<?xml version='1.0' encoding='UTF-8'?>"
        "<kml xmlns='http://opengis.net'>"
        f"<Document><name>{nombre_doc}</name>{''.join(placemarks)}</Document>"
        "</kml>"
    )

def generar_svg_poligono(geom, color="#1de9b6"):
    try:
        if geom is None or geom.is_empty:
            return "🌴"
        minx, miny, maxx, maxy = geom.bounds
        w = max(maxx - minx, 1e-6)
        h = max(maxy - miny, 1e-6)
        poly = geom.geoms[0] if geom.geom_type == "MultiPolygon" else geom
        coords = list(poly.exterior.coords)
        pts_svg = " ".join(
            [f"{round(((c[0] - minx) / w) * 30 + 4, 1)},{round((1 - (c[1] - miny) / h) * 30 + 4, 1)}" for c in coords]
        )
        return f"<svg width='38' height='38' viewBox='0 0 38 38'><polygon points='{pts_svg}' fill='{color}22' stroke='{color}' stroke-width='2.2'/></svg>"
    except Exception:
        return "🌴"

# --- AGRICULTURA DE PRECISIÓN: SUELO COMPLETO (pH, CIC, MO, TEXTURA) ---
@st.cache_data(show_spinner=False)
def obtener_suelo_completo(lat, lon):
    host_sg = "rest." + "isric.org"
    url = (
        f"https://{host_sg}/soilgrids/v2.0/properties/query"
        f"?lon={lon}&lat={lat}&property=phh2o&property=cec&property=soc&property=clay&property=sand&property=silt&property=bdod"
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
        da = round(d.get("bdod", 132) / 100.0, 2)
        return {
            "pH": ph, "CIC": cic, "MO": mo_pct, "CO": round(co_g_kg, 1),
            "Arcilla": arcilla, "Arena": arena, "Limo": limo, "DA": da,
        }
    except Exception:
        return {
            "pH": 5.8, "CIC": 14.5, "MO": 3.10, "CO": 18.0,
            "Arcilla": 31.0, "Arena": 39.0, "Limo": 30.0, "DA": 1.32,
        }

# --- AGRICULTURA DE PRECISIÓN: SATÉLITE SENTINEL-2 ---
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
# --- AGROMETEOROLOGÍA: CLIMA ACTUAL, UV Y PRONÓSTICO LUNES A DOMINGO ---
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
        hum_act = round(curr.get("relative_humidity_2m", 78))
        uv_act = round(curr.get("uv_index", 0), 1)
        viento_act = round(curr.get("wind_speed_10m", 8), 1)
        lluvia_15 = round(sum(filter(None, daily["precipitation_sum"][:15])), 1)
        et0_15 = round(sum(filter(None, daily["et0_fao_evapotranspiration"][:15])), 1)
        balance_15 = round(lluvia_15 - et0_15, 1)
        t_min_hoy = round(daily["temperature_2m_min"][15])
        t_max_hoy = round(daily["temperature_2m_max"][15])
        uv_max_hoy = round(daily["uv_index_max"][15], 1)

        pronostico = []
        for i in range(15, min(22, len(daily["time"]))):
            dt_obj = datetime.strptime(daily["time"][i], "%Y-%m-%d")
            idx_sem = dt_obj.weekday()
            lluv_d = round(daily["precipitation_sum"][i] or 0.0, 1)
            prob_d = int(daily["precipitation_probability_max"][i] or 0)
            uv_d = round(daily["uv_index_max"][i] or 0.0, 1)
            tmin_d = round(daily["temperature_2m_min"][i])
            tmax_d = round(daily["temperature_2m_max"][i])
            et0_d = round(daily["et0_fao_evapotranspiration"][i] or 0.0, 1)
            ventana = "✅ Óptima aplicación" if (lluv_d < 3.0 and prob_d < 45) else "⚠️ Riesgo lavado lluvia"
            pronostico.append({
                "orden_sem": idx_sem,
                "Día": dias_es[idx_sem],
                "Fecha": dt_obj.strftime("%d/%m"),
                "Mín (°C)": tmin_d,
                "Máx (°C)": tmax_d,
                "Lluvia (mm)": lluv_d,
                "Prob (%)": prob_d,
                "ET₀ (mm)": et0_d,
                "Rayos UV": uv_d,
                "Aplicación Foliar": ventana,
            })
        pronostico_lun_dom = sorted(pronostico, key=lambda x: x["orden_sem"])
        return {
            "t_act": t_act, "t_min": t_min_hoy, "t_max": t_max_hoy,
            "hum": hum_act, "uv_act": uv_act, "uv_max": uv_max_hoy,
            "viento": viento_act, "lluvia_15": lluvia_15, "et0_15": et0_15,
            "balance_15": balance_15, "semana": pronostico_lun_dom,
        }
    except Exception:
        return {
            "t_act": 30, "t_min": 24, "t_max": 34, "hum": 80,
            "uv_act": 6.5, "uv_max": 9.5, "viento": 7.0,
            "lluvia_15": 35.0, "et0_15": 52.0, "balance_15": -17.0, "semana": [],
        }

# --- INTERPOLADOR ESPACIAL IDW ---
@st.cache_data(show_spinner=False)
def generar_raster_interpolado(lats, lons, vals, radio_m=45.0, potencia=2.0):
    lats = np.array(lats, dtype=float)
    lons = np.array(lons, dtype=float)
    vals = np.array(vals, dtype=float)
    lat_m = np.mean(lats)
    m_per_deg_lat = 111320.0
    m_per_deg_lon = 111320.0 * math.cos(math.radians(lat_m))
    pad_lat = (radio_m * 1.15) / m_per_deg_lat
    pad_lon = (radio_m * 1.15) / m_per_deg_lon
    min_lat, max_lat = float(np.min(lats) - pad_lat), float(np.max(lats) + pad_lat)
    min_lon, max_lon = float(np.min(lons) - pad_lon), float(np.max(lons) + pad_lon)

    nx, ny = 180, 180
    grid_lon = np.linspace(min_lon, max_lon, nx)
    grid_lat = np.linspace(max_lat, min_lat, ny)
    gx, gy = np.meshgrid(grid_lon, grid_lat)
    dx = (gx[:, :, None] - lons[None, None, :]) * m_per_deg_lon
    dy = (gy[:, :, None] - lats[None, None, :]) * m_per_deg_lat
    dist = np.sqrt(dx**2 + dy**2)
    min_dist = np.min(dist, axis=2)
    mascara_fuera = min_dist > radio_m

    dist_safe = np.maximum(dist, 0.5)
    pesos = np.where(dist <= radio_m * 2.5, 1.0 / (dist_safe**potencia), 0.0)
    suma_pesos = np.sum(pesos, axis=2)
    interp = np.where(suma_pesos > 0, np.sum(pesos * vals[None, None, :], axis=2) / np.maximum(suma_pesos, 1e-12), np.nan)
    interp = np.where(mascara_fuera, np.nan, interp)

    vmin, vmax = float(np.nanmin(vals)), float(np.nanmax(vals))
    if math.isclose(vmin, vmax):
        vmax = vmin + 1.0
    fig, ax = plt.subplots(figsize=(6, 6), dpi=160)
    ax.axis("off")
    ax.imshow(interp, cmap="Spectral_r", vmin=vmin, vmax=vmax, aspect="auto")
    buf = BytesIO()
    plt.savefig(buf, format="png", bbox_inches="tight", pad_inches=0, transparent=True)
    plt.close(fig)
    return (
        f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('utf-8')}",
        [[min_lat, min_lon], [max_lat, max_lon]],
        vmin,
        vmax,
    )

# --- CONTEO Y EXPORTACIÓN GIS ---
from PIL import Image
from skimage.feature import peak_local_max
from skimage.filters import gaussian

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
    lat_deg = math.degrees(lat_rad)
    return lat_deg, lon_deg

def detectar_cogollos_ia_satelite(
    geom_poligono,
    finca_destino,
    lote_destino,
    dist_min_m=6.8,
    sensibilidad=0.38,
    dist_malla_m=8.8,
    ancla_latlon=None,
    angulo_deg=0.0,
    detectar_fallas_malla=True,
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
                    tile_img = Image.open(BytesIO(resp.content)).convert("RGB")
                    lienzo.paste(tile_img, (ix * 256, iy * 256))
            except Exception:
                pass

    arr = np.asarray(lienzo, dtype=np.float32) / 255.0
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]

    exg = 2.0 * g - r - b
    vigor = gaussian(exg, sigma=1.8)

    lat_norte, lon_oeste = _num2deg(x_min, y_min, zoom)
    lat_sur, lon_este = _num2deg(x_max + 1, y_max + 1, zoom)

    lat_media = (lat_norte + lat_sur) / 2.0
    m_por_px = (156543.03392 * math.cos(math.radians(lat_media))) / (2 ** zoom)
    min_dist_px = max(3, int(round(dist_min_m / m_por_px)))

    v_min, v_max = float(np.percentile(vigor, 5)), float(np.percentile(vigor, 99))
    umbral = v_min + sensibilidad * (v_max - v_min)

    picos = peak_local_max(vigor, min_distance=min_dist_px, threshold_abs=umbral)
    alto_px, ancho_px = vigor.shape

    pts_detectados = []
    valores_pico = []
    for py, px in picos:
        lon = lon_oeste + (px / ancho_px) * (lon_este - lon_oeste)
        lat = lat_norte - (py / alto_px) * (lat_norte - lat_sur)
        pt = Point(lon, lat)
        if geom_poligono.contains(pt):
            # Evaluar radio de copa (ventana 3x3 alrededor del cogollo)
            y0, y1 = max(0, py - 2), min(alto_px, py + 3)
            x0, x1 = max(0, px - 2), min(ancho_px, px + 3)
            intensidad_copa = float(np.mean(vigor[y0:y1, x0:x1]))
            pts_detectados.append((lon, lat, intensidad_copa))
            valores_pico.append(intensidad_copa)

    umbral_joven = float(np.percentile(valores_pico, 22)) if len(valores_pico) > 5 else umbral
    fecha_hoy = datetime.now().strftime("%Y-%m-%d %H:%M")

    # Si se activa la malla teórica, empareja cada nodo con la IA para hallar Sanas, Jóvenes y Fallas
    if detectar_fallas_malla:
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

        radio_match = dist_malla_m * 0.52
        resultado = []
        for idx_n, row_n in gdf_nodos.iterrows():
            nodo_dict = nodos_malla[idx_n].copy()
            if len(coords_ia) > 0:
                dists = np.hypot(coords_ia[:, 0] - row_n.geometry.x, coords_ia[:, 1] - row_n.geometry.y)
                idx_min = int(np.argmin(dists))
                if dists[idx_min] <= radio_match:
                    # Ajusta la coordenada exacta al cogollo detectado por la IA
                    pt_wgs = gpd.GeoSeries([gdf_ia.geometry.iloc[idx_min]], crs="EPSG:32618").to_crs(epsg=4326).iloc[0]
                    nodo_dict["Lat"] = round(float(pt_wgs.y), 7)
                    nodo_dict["Lon"] = round(float(pt_wgs.x), 7)
                    if vigores_ia[idx_min] < umbral_joven:
                        nodo_dict["Estado"] = "Palma Joven"
                        nodo_dict["Origen"] = "IA + Malla (Joven)"
                    else:
                        nodo_dict["Estado"] = "Sana"
                        nodo_dict["Origen"] = "IA + Malla (Sana)"
                else:
                    nodo_dict["Estado"] = "Falla"
                    nodo_dict["Origen"] = "IA + Malla (Falla)"
            else:
                nodo_dict["Estado"] = "Falla"
                nodo_dict["Origen"] = "IA + Malla (Falla)"
            nodo_dict["Fecha"] = fecha_hoy
            resultado.append(nodo_dict)
        return resultado

    # Solo detección libre sin malla
    if not pts_detectados:
        return []
    pts_detectados.sort(key=lambda c: (round(c[0], 4), c[1]))
    nuevas, linea_idx, palma_idx, x_ref = [], 1, 1, pts_detectados[0][0]
    for lon, lat, vig in pts_detectados:
        if abs(lon - x_ref) > 0.000045:
            linea_idx += 1
            palma_idx = 1
            x_ref = lon
        est_p = "Palma Joven" if vig < umbral_joven else "Sana"
        nuevas.append({
            "Codigo": f"{linea_idx}·{palma_idx}",
            "Finca": finca_destino,
            "Lote": lote_destino,
            "Linea": linea_idx,
            "Numero": str(palma_idx),
            "Estado": est_p,
            "Caso": "",
            "Origen": "IA Cogollos",
            "Lat": round(float(lat), 7),
            "Lon": round(float(lon), 7),
            "Fecha": fecha_hoy,
        })
        palma_idx += 1
    return nuevas

            except Exception:
                pass

    arr = np.asarray(lienzo, dtype=np.float32) / 255.0
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]

    # Índice Excess Green (ExG) + Luminancia del cogollo central
    exg = 2.0 * g - r - b
    vigor = gaussian(exg, sigma=1.8)

    lat_norte, lon_oeste = _num2deg(x_min, y_min, zoom)
    lat_sur, lon_este = _num2deg(x_max + 1, y_max + 1, zoom)

    # Resolución en metros por píxel
    lat_media = (lat_norte + lat_sur) / 2.0
    m_por_px = (156543.03392 * math.cos(math.radians(lat_media))) / (2 ** zoom)
    min_dist_px = max(3, int(round(dist_min_m / m_por_px)))

    v_min, v_max = float(np.percentile(vigor, 5)), float(np.percentile(vigor, 99))
    umbral = v_min + sensibilidad * (v_max - v_min)

    picos = peak_local_max(vigor, min_distance=min_dist_px, threshold_abs=umbral)
    alto_px, ancho_px = vigor.shape

    pts_detectados = []
    for py, px in picos:
        lon = lon_oeste + (px / ancho_px) * (lon_este - lon_oeste)
        lat = lat_norte - (py / alto_px) * (lat_norte - lat_sur)
        pt = Point(lon, lat)
        if geom_poligono.contains(pt):
            pts_detectados.append((lon, lat))

    if not pts_detectados:
        return []

    # Ordenar por líneas de siembra (oeste a este) y numerar
    pts_detectados.sort(key=lambda c: (round(c[0], 4), c[1]))
    nuevas, linea_idx, palma_idx, x_ref = [], 1, 1, pts_detectados[0][0]
    for lon, lat in pts_detectados:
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
            "Estado": "Sana",
            "Caso": "",
            "Origen": "IA Cogollos",
            "Lat": round(float(lat), 7),
            "Lon": round(float(lon), 7),
            "Fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
        })
        palma_idx += 1
    return nuevas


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
        fecha_rev = str(r.get("ultima_revision", ""))
        if fecha_rev == "nan" or not fecha_rev:
            fecha_rev = datetime.now().strftime("%Y-%m-%d %H:%M")
        nuevas_palmas.append({
            "Codigo": f"{linea}·{palma_num}", "Finca": finca_csv, "Lote": lote_csv,
            "Linea": linea, "Numero": palma_num, "Estado": estado_raw, "Caso": caso_raw,
            "Origen": origen, "Lat": lat, "Lon": lon, "Fecha": fecha_rev,
        })
        if caso_raw:
            nuevos_casos.append({
                "Fecha": fecha_rev, "Finca": finca_csv, "Lote": lote_csv,
                "Evento": f"{caso_raw} (Palma L{linea}·{palma_num})",
            })
    return nuevas_palmas, nuevos_casos

def exportar_formato_vitaia(df_puntos):
    filas_v = []
    for idx, r in df_puntos.iterrows():
        est = r["Estado"]
        cod_v = "SANA" if est == "Sana" else ("FALLA" if est == "Falla" else ("RESI" if est == "Resiembra" else "CONF"))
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
        st.session_state.notas_db = datos_nube.get("notas_db", [])
        st.session_state.linea_actual = datos_nube.get("linea_actual", 1)
        st.session_state.ultima_sync = datos_nube.get("ultima_actualizacion", "")
    else:
        st.session_state.fincas_db = {}
        st.session_state.palmas_db = []
        st.session_state.casos_sanidad = []
        st.session_state.tracks_db = []
        st.session_state.notas_db = []
        st.session_state.linea_actual = 1
        st.session_state.ultima_sync = "Sin sincronizar"
    st.session_state.nube_cargada = True

defaults = {
    "vista_app": "Lote" if (st.session_state.fincas_db or st.session_state.palmas_db) else "Fincas",
    "accion_activa": "Conteo",
    "punto_pendiente": None,
    "ultimo_clic": None,
    "foco_mapa": None,
    "lote_previo": None,
    "df_geomapa": None,
    "track_activo": False,
    "track_puntos": [],
    "ver_track_mapa": True,
    "ver_capas_panel": False,
    "banner_actualizacion": True,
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
    if caso:
        st.session_state.casos_sanidad.append({
            "Fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "Finca": finca, "Lote": lote,
            "Evento": f"{caso} (Palma L{linea}·{num})",
        })
    st.session_state.foco_mapa = [lat, lon]
    st.session_state.punto_pendiente = None

PALETA_FINCAS = ["#1de9b6", "#ffab00", "#00e5ff", "#d500f9", "#76ff03"]
# ==============================================================================
# VISTA 1: FINCAS DE ANDRUX (CON SELECCIÓN DIRECTA DE LOTES Y GPS)
# ==============================================================================
if st.session_state.vista_app == "Fincas" or (not st.session_state.fincas_db and not st.session_state.palmas_db):
    st.markdown(
        "<div class='top-nav'>"
        "<div class='nav-crumb'>🌴 <span>AgroPalma Campo</span> &nbsp;›&nbsp; Fincas</div>"
        f"<div style='font-size:12px; color:#9e86c9;'>☁️ Sincronizado: {st.session_state.ultima_sync}</div>"
        "</div>",
        unsafe_allow_html=True,
    )
    col_izq, col_der = st.columns([1.15, 2.85])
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
                    "Finca": nom,
                    "Lotes": len(gdf_f),
                    "ListaLotes": gdf_f["Name"].tolist(),
                    "Hectáreas": round(gdf_f["Ha"].sum(), 2),
                    "Palmas": p_finca,
                    "lat": gdf_f["lat"].mean(),
                    "lon": gdf_f["lon"].mean(),
                    "color": color_f,
                    "primer_lote": gdf_f["Name"].iloc[0],
                    "svg": generar_svg_poligono(gdf_f.geometry.iloc[0], color_f),
                })

        if resumen_fincas:
            df_f = pd.DataFrame(resumen_fincas)
            st.markdown("### Fincas de Andrux")
            st.caption(f"{len(df_f)} fincas · {df_f['Lotes'].sum()} lotes · {df_f['Hectáreas'].sum():.1f} ha")

            # Botón rápido para volver al último lote abierto
            if st.session_state.lote_previo and "_" in st.session_state.lote_previo:
                f_prev, l_prev = st.session_state.lote_previo.split("_", 1)
                if st.button(f"Seguir en {f_prev} › {l_prev}", type="primary", use_container_width=True):
                    st.session_state.finca_activa = f_prev
                    st.session_state.lote_activo = l_prev
                    st.session_state.vista_app = "Lote"
                    st.rerun()

            # Tarjetas interactivas por finca con selector de lote
            for idx_rf, rf in df_f.iterrows():
                st.markdown(
                    f"<div class='finca-card' style='border-left: 5px solid {rf['color']}; margin-bottom:4px;'>"
                    f"<div class='finca-title'>{rf['Finca'].upper()}</div>"
                    f"<div class='finca-sub'>{rf['Lotes']} {'lote' if rf['Lotes']==1 else 'lotes'} · {rf['Hectáreas']} ha · {rf['Palmas']:,} palmas</div>"
                    "</div>",
                    unsafe_allow_html=True,
                )
                c_sel_l, c_btn_l = st.columns([1.6, 1.0])
                with c_sel_l:
                    lote_elegido = st.selectbox(
                        f"Lote de {rf['Finca']}",
                        rf["ListaLotes"],
                        key=f"sel_lote_inicio_{idx_rf}",
                        label_visibility="collapsed",
                    )
                with c_btn_l:
                    if st.button("Entrar ›", key=f"btn_entrar_{idx_rf}", use_container_width=True):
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
                    st.success("✅ Fincas guardadas")
                    st.rerun()
            up_vita = st.file_uploader("Subir censo VitaIA (.csv)", type=["csv"], accept_multiple_files=True)
            if up_vita and st.button("📥 Importar CSV VitaIA", use_container_width=True):
                for fv in up_vita:
                    p_n, c_n = importar_csv_vitaia(pd.read_csv(fv))
                    st.session_state.palmas_db.extend(p_n)
                    st.session_state.casos_sanidad.extend(c_n)
                if guardar_en_nube():
                    st.success("✅ Palmas importadas")
                    st.rerun()

    with col_der:
        if resumen_fincas:
            df_f = pd.DataFrame(resumen_fincas)
            mapa_g = folium.Map(location=[df_f["lat"].mean(), df_f["lon"].mean()], zoom_start=13, max_zoom=21)
            host_g = "mt1." + "google.com"
            folium.TileLayer(
                tiles=f"https://{host_g}/vt/lyrs=s&x={{x}}&y={{y}}&z={{z}}",
                attr="Google Satellite",
                max_zoom=21,
            ).add_to(mapa_g)

            # Botón GPS en el mapa general (requiere permiso de ubicación en el navegador)
            LocateControl(
                auto_start=False,
                flyTo=True,
                keepCurrentZoomLevel=False,
                locateOptions={"enableHighAccuracy": True, "maxZoom": 18},
                strings={"title": "Activar mi ubicación GPS"},
            ).add_to(mapa_g)

            for gdf_item in todos_gdfs:
                col_poly = gdf_item["Color"].iloc[0]
                folium.GeoJson(
                    gdf_item[["Finca", "Name", "Ha", "geometry"]],
                    style_function=lambda x, c=col_poly: {"fillColor": c, "color": c, "weight": 2.2, "fillOpacity": 0.22},
                    tooltip=folium.GeoJsonTooltip(fields=["Finca", "Name", "Ha"], aliases=["Finca:", "Lote:", "Ha:"]),
                ).add_to(mapa_g)

            st_folium(mapa_g, width=1150, height=680, key="mapa_fincas_vista")
    st.stop()
# ==============================================================================
# VISTA 2: OPERACIÓN DE LOTE (PANTALLA ÚNICA SIN SCROLL + PANELES LATERALES)
# ==============================================================================
st.markdown(
    """
    <style>
    .block-container {
        padding-top: 0.35rem !important;
        padding-bottom: 0.2rem !important;
        max-height: 100vh !important;
        overflow-y: hidden !important;
    }
    iframe[title="streamlit_folium.st_folium"] {
        height: 82vh !important;
        border-radius: 14px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

fincas_disp = list(st.session_state.fincas_db.keys()) or sorted(list(set(p["Finca"] for p in st.session_state.palmas_db)))
idx_finca_def = fincas_disp.index(st.session_state.get("finca_activa")) if st.session_state.get("finca_activa") in fincas_disp else 0

# Barra Superior Compacta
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

palmas_lote = [
    p for p in st.session_state.palmas_db
    if p["Finca"].upper() == finca_sel.upper()
    and (p["Lote"].upper() == lote_sel.upper() or p["Lote"].upper().replace("LOTE ", "") == lote_sel.upper().replace("LOTE ", ""))
]

if st.session_state.lote_previo != f"{finca_sel}_{lote_sel}":
    st.session_state.lote_previo = f"{finca_sel}_{lote_sel}"
    if tiene_kml and not gdf_lotes.empty:
        fila_l = gdf_lotes[gdf_lotes["Name"] == lote_sel].iloc[0]
        st.session_state.foco_mapa = [fila_l["lat"], fila_l["lon"]]
    elif palmas_lote:
        st.session_state.foco_mapa = [np.mean([p["Lat"] for p in palmas_lote]), np.mean([p["Lon"] for p in palmas_lote])]
    st.session_state.punto_pendiente = None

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

# Distribución dinámica: Izquierda fija | Mapa Central | Panel Lateral Derecho (si está abierto)
if "panel_derecho" not in st.session_state:
    st.session_state.panel_derecho = None
if "sw_puntos" not in st.session_state:
    st.session_state.sw_puntos = True
if "sw_numeros" not in st.session_state:
    st.session_state.sw_numeros = False
if "sw_satelite" not in st.session_state:
    st.session_state.sw_satelite = False
if "indice_sat" not in st.session_state:
    st.session_state.indice_sat = "NDVI (Vigor)"
if "anio_sat" not in st.session_state:
    st.session_state.anio_sat = "Última limpia"
if "filtro_linea" not in st.session_state:
    st.session_state.filtro_linea = "Todas"

tiene_panel_der = (st.session_state.panel_derecho is not None) or (st.session_state.punto_pendiente is not None)

if tiene_panel_der:
    col_izq, col_mapa, col_der_panel = st.columns([1.05, 2.15, 1.15])
else:
    col_izq, col_mapa = st.columns([1.05, 3.30])
    col_der_panel = None

# ==============================================================================
# LATERAL IZQUIERDO: RESUMEN COMPACTO Y ACCESOS RÁPIDOS
# ==============================================================================
with col_izq:
    n1, n2, n3, n4 = st.columns(4)
    if n1.button("🌴\nFincas", use_container_width=True):
        st.session_state.vista_app = "Fincas"
        st.rerun()
    if n2.button("〰️\nTrack", use_container_width=True):
        st.session_state.panel_derecho = "Track" if st.session_state.panel_derecho != "Track" else None
        st.rerun()
    if n3.button("⊞\nTablero", use_container_width=True):
        st.session_state.panel_derecho = "Tablero" if st.session_state.panel_derecho != "Tablero" else None
        st.rerun()
    if n4.button("🗂️\nCapas", use_container_width=True):
        st.session_state.panel_derecho = "Capas" if st.session_state.panel_derecho != "Capas" else None
        st.rerun()

    fallas_count = len([p for p in palmas_lote if p["Estado"] == "Falla"])
    sanas_count = len([p for p in palmas_lote if p["Estado"] == "Sana"])
    casos_act_count = len([p for p in palmas_lote if p.get("Caso")])

    st.markdown(
        "<div class='card-conteo' style='padding:10px 14px; margin-bottom:8px;'>"
        f"<div class='conteo-header'><span>CONTEO A PIE · {ha_lote} HA</span><span>✓ {sanas_count} sanas</span></div>"
        f"<div class='conteo-num' style='font-size:34px;'>{len(palmas_lote):,}<span class='conteo-sub'>palmas</span></div>"
        f"<div class='fallas-tag'>✕ {fallas_count} fallas · 🩹 {casos_act_count} casos</div>"
        "</div>",
        unsafe_allow_html=True,
    )

    if clima_d["balance_15"] < -15:
        st.markdown(
            "<div class='alert-card' style='padding:8px 12px; margin-bottom:8px;'>"
            f"<strong>🔴 Estrés hídrico ({clima_d['balance_15']} mm)</strong><br>"
            f"Lluvia 15d: {clima_d['lluvia_15']} vs ET₀: {clima_d['et0_15']} mm."
            "</div>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            "<div class='ok-card' style='padding:8px 12px; margin-bottom:8px;'>"
            f"<strong>🟢 Balance Hídrico (+{clima_d['balance_15']} mm)</strong><br>"
            f"Lluvia 15d: {clima_d['lluvia_15']} vs ET₀: {clima_d['et0_15']} mm."
            "</div>",
            unsafe_allow_html=True,
        )

    st.markdown("<div class='sec-label'>Herramientas de Lote</div>", unsafe_allow_html=True)
    g1, g2, g3 = st.columns(3)
    if g1.button("✳️\nConteo", use_container_width=True):
        st.session_state.panel_derecho = "Conteo" if st.session_state.panel_derecho != "Conteo" else None
        st.rerun()
    if g2.button("🐞\nSanidad", use_container_width=True):
        st.session_state.panel_derecho = "Sanidad" if st.session_state.panel_derecho != "Sanidad" else None
        st.rerun()
    if g3.button("🗺️\nPlagas IDW", use_container_width=True):
        st.session_state.panel_derecho = "MapaPlagas" if st.session_state.panel_derecho != "MapaPlagas" else None
        st.rerun()

    g4, g5, g6 = st.columns(3)
    if g4.button("🛰️\nSatélite", use_container_width=True):
        st.session_state.panel_derecho = "Satelite" if st.session_state.panel_derecho != "Satelite" else None
        st.rerun()
    if g5.button("🌱\nSuelo", use_container_width=True):
        st.session_state.panel_derecho = "Suelo" if st.session_state.panel_derecho != "Suelo" else None
        st.rerun()
    if g6.button("🌦️\nClima", use_container_width=True):
        st.session_state.panel_derecho = "Clima" if st.session_state.panel_derecho != "Clima" else None
        st.rerun()

    st.markdown("<div style='margin-top:6px;'></div>", unsafe_allow_html=True)
    cs1, cs2 = st.columns(2)
    if cs1.button("☁️ Guardar", type="primary", use_container_width=True):
        if guardar_en_nube():
            st.toast("✅ Sincronizado en GitHub")
    if cs2.button("📤 Exportar", use_container_width=True):
        st.session_state.panel_derecho = "Exportar" if st.session_state.panel_derecho != "Exportar" else None
        st.rerun()

# ==============================================================================
# LATERAL DERECHO DESPLEGABLE (OPCIONES, TABLERO, CAPAS, REGISTRO DE PALMA)
# ==============================================================================
geomapa_datos = None
if col_der_panel is not None:
    with col_der_panel:
        with st.container(height=610, border=True):
            # Si tocó un punto en el mapa, prioriza el registro rápido de palma
            if st.session_state.punto_pendiente:
                lat_n, lon_n = st.session_state.punto_pendiente
                palmas_en_linea = [p for p in palmas_lote if p["Linea"] == st.session_state.linea_actual]
                sig_num = len(palmas_en_linea) + 1

                c_hd1, c_hd2 = st.columns([3, 1])
                c_hd1.markdown("**🌴 Marcar Palma**")
                if c_hd2.button("✕", key="cerrar_pt", use_container_width=True):
                    st.session_state.punto_pendiente = None
                    st.rerun()

                st.caption(f"📍 {lat_n}, {lon_n}")
                cb1, cb2, cb3 = st.columns([0.8, 1.6, 0.8])
                cb1.button("➖", on_click=restar_linea, use_container_width=True)
                cb2.markdown(f"<div class='linea-pill'>L{st.session_state.linea_actual} · #{sig_num}</div>", unsafe_allow_html=True)
                cb3.button("➕", on_click=sumar_linea, use_container_width=True)

                est_sel = st.selectbox("Estado", ["Sana", "Falla", "Resiembra", "Por confirmar"])
                caso_sel = st.selectbox("Novedad / Plaga", ["", "PC", "Rata", "Flecha", "Anillo Rojo", "Defoliador"])

                if st.button("✅ Guardar Palma", type="primary", use_container_width=True):
                    guardar_palma(finca_sel, lote_sel, st.session_state.linea_actual, sig_num, est_sel, caso_sel, lat_n, lon_n)
                    st.rerun()

            # Paneles laterales según botón elegido
                elif st.session_state.panel_derecho:
                p_act = st.session_state.panel_derecho
                ch1, ch2 = st.columns([3.2, 1])
                ch1.markdown(f"**{p_act}**")
                if ch2.button("✕", key="cerrar_panel_der", use_container_width=True):
                    st.session_state.panel_derecho = None
                    st.rerun()

                if p_act == "Capas":
                    st.session_state.sw_puntos = st.toggle("🌴 Puntos de palmas", value=st.session_state.sw_puntos)
                    st.session_state.sw_numeros = st.toggle("🔢 Etiquetas línea·palma", value=st.session_state.sw_numeros)
                    st.session_state.sw_satelite = st.toggle("🛰️ Vigor del satélite", value=st.session_state.sw_satelite)
                    st.session_state.ver_track_mapa = st.toggle("〰️ Canales / Tracks GPS", value=st.session_state.ver_track_mapa)
                    lineas_disp = sorted(list(set(p["Linea"] for p in palmas_lote)))
                    st.session_state.filtro_linea = st.selectbox("Filtrar línea:", ["Todas"] + [f"Línea {l}" for l in lineas_disp])

                elif p_act == "Tablero":
                    t1, t2 = st.tabs(["Novedades", "Líneas"])
                    with t1:
                        st.metric("Palmas en pie", f"{sanas_count:,}")
                        st.metric("Fallas", f"{fallas_count:,}")
                        st.metric("Casos activos", f"{casos_act_count:,}")
                        st.progress(min(fallas_count / max(len(palmas_lote), 1), 1.0), text=f"Incidencia fallas: {round((fallas_count / max(len(palmas_lote), 1)) * 100, 1)}%")
                    with t2:
                        if palmas_lote:
                            st.bar_chart(pd.DataFrame(palmas_lote).groupby("Linea").size(), color="#1de9b6")
                        else:
                            st.info("Sin palmas registradas.")

                   elif p_act == "Conteo":
                    st.session_state.ver_malla_guia = st.toggle("📐 Mostrar líneas de malla guía", value=st.session_state.get("ver_malla_guia", True))
                    reemplazar_ant = st.checkbox("Reemplazar conteo anterior del lote", value=True)

                    ancla_actual = st.session_state.punto_pendiente or st.session_state.ultimo_clic
                    if ancla_actual:
                        st.caption(f"🎯 Cogollo ancla: {ancla_actual[0]}, {ancla_actual[1]}")
                    else:
                        st.caption("💡 Toca un cogollo en el mapa para anclar la malla.")

                    c_m1, c_m2 = st.columns(2)
                    dist_malla = c_m1.number_input("Marco (m):", 6.0, 12.0, 8.8, 0.1)
                    ang_malla = c_m2.number_input("Ángulo (°):", -90, 90, 0, 1)

                    sens_ia = st.slider("Sensibilidad IA (Sana vs Falla):", 0.15, 0.75, 0.36, 0.04)
                    usar_malla_ia = st.checkbox("Cruzar IA con malla (detectar Fallas y Jóvenes)", value=True)

                    if geom_lote_act is not None and st.button("🤖 Clasificar Sanas, Jóvenes y Fallas", type="primary", use_container_width=True):
                        with st.spinner("Ejecutando IA y cruzando malla tresbolillo..."):
                            if reemplazar_ant:
                                st.session_state.palmas_db = [
                                    p for p in st.session_state.palmas_db
                                    if not (p["Finca"].upper() == finca_sel.upper() and p["Lote"].upper() == lote_sel.upper())
                                ]
                            nuevos_ia = detectar_cogollos_ia_satelite(
                                geom_lote_act,
                                finca_sel,
                                lote_sel,
                                dist_min_m=round(dist_malla * 0.75, 1),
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

                elif p_act == "MapaPlagas":
                    radio_interp = st.slider("Radio IDW (m):", 15, 120, 45, 5)
                    if len(palmas_lote) >= 3:
                        vals_l = [1.0 if (p.get("Caso") or p.get("Estado") == "Falla") else 0.0 for p in palmas_lote]
                        geomapa_datos = {
                            "lats": [p["Lat"] for p in palmas_lote],
                            "lons": [p["Lon"] for p in palmas_lote],
                            "vals": vals_l,
                            "var": "Incidencia Plagas/Fallas",
                            "radio": float(radio_interp),
                        }
                    else:
                        st.info("Requiere al menos 3 palmas en el lote.")

                elif p_act == "Satelite":
                    st.session_state.sw_satelite = st.toggle("Activar Sentinel-2", value=True)
                    st.session_state.indice_sat = st.selectbox(
                        "Índice:",
                        ["NDVI (Vigor)", "NDRE (Clorofila / N)", "NDWI (Estrés Hídrico)", "Ambientes de Manejo (3 Zonas)"],
                    )
                    st.session_state.anio_sat = st.selectbox("Imagen:", ["Última limpia", "2025", "2024"])

                elif p_act == "Suelo":
                    st.markdown("**Edafología (0–30 cm)**")
                    st.write(f"• **pH:** {suelo_d['pH']}")
                    st.write(f"• **CIC:** {suelo_d['CIC']} cmol(+)/kg")
                    st.write(f"• **Mat. Orgánica:** {suelo_d['MO']}%")
                    st.write(f"• **Arcilla:** {suelo_d['Arcilla']}% · **Arena:** {suelo_d['Arena']}% · **Limo:** {suelo_d['Limo']}%")

                elif p_act == "Clima":
                    st.markdown("**Pronóstico Lunes a Domingo**")
                    for d_inf in clima_d["semana"]:
                        st.markdown(
                            f"<div style='background:#211238; padding:6px 8px; border-radius:8px; margin-bottom:4px; font-size:11.5px;'>"
                            f"<b>{d_inf['Día']} ({d_inf['Fecha']})</b> · {d_inf['Mín (°C)']}°/{d_inf['Máx (°C)']}°<br>"
                            f"🌧️ {d_inf['Lluvia (mm)']} mm · ☀️ UV {d_inf['Rayos UV']} · {d_inf['Aplicación Foliar']}"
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
                    st.caption(f"Vértices grabados: {len(st.session_state.track_puntos)}")

                elif p_act == "Exportar":
                    if st.session_state.palmas_db:
                        df_exp = pd.DataFrame(st.session_state.palmas_db)
                        st.download_button("🌴 VitaIA (.csv)", exportar_formato_vitaia(df_exp).encode("utf-8"), f"VitaIA_{finca_sel}.csv", "text/csv", use_container_width=True)
                        st.download_button("🌍 Google Earth (.kml)", exportar_a_kml(df_exp, finca_sel).encode("utf-8"), f"Censo_{finca_sel}.kml", "text/csv", use_container_width=True)
                        st.download_button("🗺️ QGIS (.geojson)", exportar_a_geojson(df_exp).encode("utf-8"), f"Censo_{finca_sel}.geojson", "application/json", use_container_width=True)

# ==============================================================================
# MAPA CENTRAL (SIEMPRE EN PANTALLA COMPLETA SIN SCROLL)
# ==============================================================================
    # Dibujar líneas guía de malla tresbolillo para ubicación en campo
    if st.session_state.get("ver_malla_guia", True) and palmas_lote:
        df_m = pd.DataFrame(palmas_lote)
        for _, grp_l in df_m.groupby("Linea"):
            if len(grp_l) >= 2:
                grp_ord = grp_l.sort_values(by="Lat")
                coords_linea = list(zip(grp_ord["Lat"], grp_ord["Lon"]))
                folium.PolyLine(
                    coords_linea,
                    color="#00e5ff",
                    weight=1.2,
                    opacity=0.45,
                    dash_array="4, 4",
                ).add_to(mapa)

    if st.session_state.sw_puntos and palmas_lote:
        colores_est = {
            "Sana": "#1de9b6",          # Verde menta: Palma Sana
            "Palma Joven": "#ffea00",   # Amarillo: Palma Joven / Resiembra
            "Resiembra": "#ffab00",     # Ámbar: Resiembra manual
            "Falla": "#ff1744",         # Rojo: Falla / Puesto vacío
            "Por confirmar": "#00e5ff",
        }

    if st.session_state.sw_puntos and palmas_lote:
        colores_est = {"Sana": "#1de9b6", "Falla": "#ff5252", "Resiembra": "#ffab00", "Por confirmar": "#00e5ff"}
        for p in palmas_lote:
            if st.session_state.filtro_linea != "Todas" and f"Línea {p['Linea']}" != st.session_state.filtro_linea:
                continue
            col_p = "#ff1744" if p.get("Caso") else colores_est.get(p["Estado"], "#1de9b6")
            folium.CircleMarker(
                location=[p["Lat"], p["Lon"]], radius=4.5, color=col_p, fill=True,
                fill_color=col_p, fill_opacity=0.92,
                tooltip=f"L{p['Codigo']} · {p['Estado']}",
            ).add_to(mapa)
            if st.session_state.sw_numeros:
                folium.Marker(
                    location=[p["Lat"], p["Lon"]],
                    icon=folium.DivIcon(html=f"<div style='font-size:9px; color:#fff; font-weight:bold; text-shadow:1px 1px 2px #000;'>{p['Codigo']}</div>"),
                ).add_to(mapa)

    if st.session_state.punto_pendiente:
        folium.Marker(location=st.session_state.punto_pendiente, icon=folium.Icon(color="green", icon="plus", prefix="fa")).add_to(mapa)

    out_mapa = st_folium(mapa, width=1200, height=620, key="mapa_operativo_lote")

    if out_mapa and out_mapa.get("last_clicked"):
        clic_actual = [round(out_mapa["last_clicked"]["lat"], 7), round(out_mapa["last_clicked"]["lng"], 7)]
        if clic_actual != st.session_state.ultimo_clic:
            st.session_state.ultimo_clic = clic_actual
            st.session_state.punto_pendiente = clic_actual
            if st.session_state.track_activo:
                st.session_state.track_puntos.append(clic_actual)
            st.rerun()
