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
def contar_palmas_desde_kml_puntos(kml_texto, finca_destino, lote_destino, geom_lote=None):
    gdf_pts = leer_kml_completo(kml_texto, solo_poligonos=False)
    if gdf_pts.empty:
        return []
    gdf_pts = gdf_pts[gdf_pts.geometry.geom_type == "Point"].copy()
    if geom_lote is not None:
        gdf_pts = gdf_pts[gdf_pts.geometry.within(geom_lote)].copy()
    if gdf_pts.empty:
        return []
    gdf_pts["x"] = gdf_pts.geometry.x
    gdf_pts["y"] = gdf_pts.geometry.y
    gdf_pts = gdf_pts.sort_values(by=["x", "y"]).reset_index(drop=True)
    nuevas, linea_idx, palma_idx, x_ref = [], 1, 1, gdf_pts.loc[0, "x"]
    for _, r in gdf_pts.iterrows():
        if abs(r["x"] - x_ref) > 0.000045:
            linea_idx += 1
            palma_idx = 1
            x_ref = r["x"]
        nuevas.append({
            "Codigo": f"{linea_idx}·{palma_idx}", "Finca": finca_destino, "Lote": lote_destino,
            "Linea": linea_idx, "Numero": str(palma_idx), "Estado": "Sana", "Caso": "",
            "Origen": "KML Puntos", "Lat": round(float(r["y"]), 7), "Lon": round(float(r["x"]), 7),
            "Fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
        })
        palma_idx += 1
    return nuevas

def generar_conteo_tresbolillo_kml(geom_poligono, finca_destino, lote_destino, distancia_m=9.0):
    gdf_poly = gpd.GeoDataFrame([{"geometry": geom_poligono}], crs="EPSG:4326").to_crs(epsg=32618)
    poly_utm = gdf_poly.geometry.iloc[0]
    minx, miny, maxx, maxy = poly_utm.bounds
    dx, dy = distancia_m * math.sqrt(3) / 2.0, distancia_m
    puntos_validos, linea_num = [], 1
    x = minx + dx / 2.0
    while x <= maxx:
        offset_y = (dy / 2.0) if (linea_num % 2 == 0) else 0.0
        y = miny + offset_y
        palmas_en_linea = []
        while y <= maxy:
            pt = Point(x, y)
            if poly_utm.contains(pt):
                palmas_en_linea.append(pt)
            y += dy
        if palmas_en_linea:
            gdf_linea = gpd.GeoDataFrame(geometry=palmas_en_linea, crs="EPSG:32618").to_crs(epsg=4326)
            for idx_p, pt_wgs in enumerate(gdf_linea.geometry, start=1):
                puntos_validos.append({
                    "Codigo": f"{linea_num}·{idx_p}", "Finca": finca_destino, "Lote": lote_destino,
                    "Linea": linea_num, "Numero": str(idx_p), "Estado": "Sana", "Caso": "",
                    "Origen": "KML Tresbolillo", "Lat": round(float(pt_wgs.y), 7), "Lon": round(float(pt_wgs.x), 7),
                    "Fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
                })
            linea_num += 1
        x += dx
    return puntos_validos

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
# VISTA 2: OPERACIÓN DE LOTE (ESTILO VITA CAMPO)
# ==============================================================================
fincas_disp = list(st.session_state.fincas_db.keys()) or sorted(list(set(p["Finca"] for p in st.session_state.palmas_db)))
idx_finca_def = fincas_disp.index(st.session_state.get("finca_activa")) if st.session_state.get("finca_activa") in fincas_disp else 0

# Barra Superior Estilo Breadcrumb: Fincas > FINCA > Lote
col_b1, col_b2, col_b3 = st.columns([0.9, 1.2, 2.9])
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
        "<div class='top-nav' style='margin-bottom:0;'>"
        f"<div class='nav-crumb'>🌴 Fincas &nbsp;›&nbsp; <span>{finca_sel.upper()} LOTES</span> &nbsp;›&nbsp; {lote_sel} ({ha_lote} ha)</div>"
        f"<div style='font-size:12px; color:#e0d4fc;'>"
        f"🌡️ <b>{clima_d['t_act']}°</b> ({clima_d['t_min']}-{clima_d['t_max']}°) &nbsp;|&nbsp; "
        f"☀️ UV <b>{clima_d['uv_act']}</b> &nbsp;|&nbsp; "
        f"👤 Ing. Andrux Porras"
        "</div></div>",
        unsafe_allow_html=True,
    )

col_izq, col_der = st.columns([1.15, 2.85])

# ==============================================================================
# PANEL IZQUIERDO: MENÚ TÁCTIL VITA CAMPO
# ==============================================================================
with col_izq:
    # Fila superior: Fincas | Recorrer | Tablero | Más
    n1, n2, n3, n4 = st.columns(4)
    if n1.button("🌴\nFincas", use_container_width=True):
        st.session_state.vista_app = "Fincas"
        st.rerun()
    if n2.button("〰️\nRecorrer", use_container_width=True):
        st.session_state.accion_activa = "Track"
    if n3.button("⊞\nTablero", use_container_width=True):
        st.session_state.accion_activa = "Tablero"
    if n4.button("•••\nMás", use_container_width=True):
        st.session_state.accion_activa = "Mas"

    # Tarjeta Conteo a Pie + Fallas + Sync
    fallas_count = len([p for p in palmas_lote if p["Estado"] == "Falla"])
    sanas_count = len([p for p in palmas_lote if p["Estado"] == "Sana"])
    casos_act_count = len([p for p in palmas_lote if p.get("Caso")])

    c_ct1, c_ct2 = st.columns([2.2, 1])
    with c_ct1:
        st.markdown(
            "<div class='card-conteo'>"
            f"<div class='conteo-header'><span>CONTEO A PIE · {ha_lote} HA</span><span>☁️ {st.session_state.ultima_sync.split(' ')[-1] if st.session_state.ultima_sync else 'Listo'}</span></div>"
            f"<div class='conteo-num'>{len(palmas_lote):,}<span class='conteo-sub'>palmas marcadas</span></div>"
            f"<div class='fallas-tag'>✕ {fallas_count} fallas · ✓ {sanas_count} sanas</div>"
            "</div>",
            unsafe_allow_html=True,
        )
    with c_ct2:
        if st.button("☁️ Sync", type="primary", use_container_width=True):
            if guardar_en_nube():
                st.toast("✅ Respaldado en nube")
        if st.button("⛶ Ver", use_container_width=True):
            st.session_state.accion_activa = "Conteo"

    # Alerta Hídrica / Estado Agronómico
    if clima_d["balance_15"] < -15:
        st.markdown(
            "<div class='alert-card'>"
            "<strong>🔴 Necesita atención &nbsp;·&nbsp; HOY</strong><br>"
            f"Salió mucha más agua de la que llovió ({clima_d['lluvia_15']} vs {clima_d['et0_15']} mm): "
            f"<strong>posible estrés hídrico ({clima_d['balance_15']} mm)</strong>."
            "</div>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            "<div class='ok-card'>"
            "<strong>🟢 Estado Hídrico Estable &nbsp;·&nbsp; HOY</strong><br>"
            f"Balance 15 días: +{clima_d['balance_15']} mm · Labores al día."
            "</div>",
            unsafe_allow_html=True,
        )

    # Grupo 1: Sanidad y Plantación
    st.markdown("<div class='sec-label'>Sanidad &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; Plantación</div>", unsafe_allow_html=True)
    g1_1, g1_2, g1_3, g1_4 = st.columns(4)
    if g1_1.button("🩹\nCasos", use_container_width=True):
        st.session_state.accion_activa = "Casos"
    if g1_2.button("🐞\nPlagas", use_container_width=True):
        st.session_state.accion_activa = "Plagas"
    if g1_3.button("🗺️\nMapa plagas", use_container_width=True):
        st.session_state.accion_activa = "MapaPlagas"
    if g1_4.button("✳️\nConteo", use_container_width=True):
        st.session_state.accion_activa = "Conteo"

    # Grupo 2: Mapas, Producción y Clima
    st.markdown(f"<div class='sec-label'>Mapas (pH {suelo_d['pH']}) &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; Clima & Satélite</div>", unsafe_allow_html=True)
    g2_1, g2_2, g2_3, g2_4 = st.columns(4)
    if g2_1.button("🌱\nSuelo", use_container_width=True):
        st.session_state.accion_activa = "Suelo"
    if g2_2.button("🛰️\nSatélite", use_container_width=True):
        st.session_state.accion_activa = "Satelite"
    if g2_3.button("🧩\nAmbientes", use_container_width=True):
        st.session_state.accion_activa = "Ambientes"
    if g2_4.button("🌦️\nClima", use_container_width=True):
        st.session_state.accion_activa = "Clima"

    # --- SUBPANEL DINÁMICO SEGÚN BOTÓN PRESIONADO ---
    act = st.session_state.accion_activa
    sw_puntos = True
    sw_numeros = False
    filtro_linea = "Todas"
    sw_satelite = act in ["Satelite", "Ambientes"]
    indice_sat = "Ambientes de Manejo (3 Zonas)" if act == "Ambientes" else "NDVI (Vigor)"
    anio_sat = "Última limpia"
    geomapa_datos = None

    if act == "Conteo":
        st.markdown("**✳️ Opciones de Conteo y Visualización**")
        sw_puntos = st.toggle("Puntos de palmas", value=True)
        sw_numeros = st.toggle("Etiquetas línea·palma", value=False)
        lineas_disp = sorted(list(set(p["Linea"] for p in palmas_lote)))
        filtro_linea = st.selectbox("Filtrar línea:", ["Todas"] + [f"Línea {l}" for l in lineas_disp])
        with st.expander("⚡ Conteo Automático KML / Tresbolillo"):
            dist_s = st.number_input("Distancia siembra (m):", 6.0, 12.0, 9.0, 0.5)
            if geom_lote_act is not None and st.button("Generar Malla Tresbolillo", type="primary", use_container_width=True):
                st.session_state.palmas_db.extend(generar_conteo_tresbolillo_kml(geom_lote_act, finca_sel, lote_sel, dist_s))
                st.rerun()
            up_k_pts = st.file_uploader("Importar KML de puntos:", type=["kml"], key="k_pts_lote")
            if up_k_pts and st.button("Extraer Palmas KML", use_container_width=True):
                txt_k = up_k_pts.getvalue().decode("utf-8", errors="ignore")
                st.session_state.palmas_db.extend(contar_palmas_desde_kml_puntos(txt_k, finca_sel, lote_sel, geom_lote_act))
                st.rerun()

    elif act in ["Casos", "Plagas"]:
        st.markdown("**🐞 Registro Rápido de Sanidad**")
        plaga_sel = st.selectbox("Seleccionar novedad:", ["Pudrición Cogollo (PC)", "Rata (RAT)", "Flecha", "Anillo Rojo", "Defoliador", "Marchitez Sorpresiva"])
        if st.button("+ Registrar Novedad en Lote", type="primary", use_container_width=True):
            st.session_state.casos_sanidad.append({
                "Fecha": datetime.now().strftime("%d/%m/%Y %H:%M"),
                "Finca": finca_sel, "Lote": lote_sel, "Evento": plaga_sel,
            })
            st.success(f"Registrado: {plaga_sel}")

    elif act == "MapaPlagas":
        st.markdown("**🗺️ Mapa de Calor de Plagas y Fallas (IDW)**")
        radio_interp = st.slider("Radio de influencia (m):", 15, 120, 45, 5)
        if len(palmas_lote) >= 3:
            vals_l = [1.0 if (p.get("Caso") or p.get("Estado") == "Falla") else 0.0 for p in palmas_lote]
            geomapa_datos = {
                "lats": [p["Lat"] for p in palmas_lote],
                "lons": [p["Lon"] for p in palmas_lote],
                "vals": vals_l,
                "var": "Incidencia Fitosanitaria / Fallas",
                "radio": float(radio_interp),
            }
        else:
            st.info("Marca al menos 3 palmas para generar el mapa de calor.")

    elif act in ["Satelite", "Ambientes"]:
        st.markdown("**🛰️ Vigor del Satélite (Sentinel-2)**")
        indice_sat = st.selectbox(
            "Índice espectral:",
            ["NDVI (Vigor)", "NDRE (Clorofila / N)", "NDWI (Estrés Hídrico)", "Ambientes de Manejo (3 Zonas)"],
            index=3 if act == "Ambientes" else 0,
        )
        anio_sat = st.selectbox("Imagen:", ["Última limpia", "2025", "2024"])

    elif act == "Suelo":
        st.markdown("**🌱 Suelo · Textura y Química (0 a 30 cm)**")
        st.info(
            f"• **pH:** {suelo_d['pH']} · **CIC:** {suelo_d['CIC']} cmol(+)/kg\n"
            f"• **Materia Orgánica:** {suelo_d['MO']}% (CO: {suelo_d['CO']} g/kg)\n"
            f"• **Textura:** Arcilla {suelo_d['Arcilla']}% · Arena {suelo_d['Arena']}% · Limo {suelo_d['Limo']}%"
        )

    elif act == "Track":
        st.markdown("**〰️ Recorrido / Track GPS en Campo**")
        c_tr1, c_tr2 = st.columns(2)
        if c_tr1.button("▶️ Iniciar Track" if not st.session_state.track_activo else "⏹️ Finalizar Track", type="primary", use_container_width=True):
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
        if c_tr2.button("📍 Marcar Vértice", use_container_width=True, disabled=not st.session_state.track_activo):
            st.session_state.track_puntos.append(st.session_state.punto_pendiente or centro_lote)
            st.toast("Vértice añadido al track")
        st.caption(f"Puntos en track actual: {len(st.session_state.track_puntos)} · Tracks guardados: {len(st.session_state.tracks_db)}")

    elif act == "Mas":
        st.markdown("**📤 Exportar e Importar Datos**")
        if st.session_state.palmas_db:
            df_exp = pd.DataFrame(st.session_state.palmas_db)
            st.download_button("🌴 Exportar VitaIA (.csv)", exportar_formato_vitaia(df_exp).encode("utf-8"), f"VitaIA_{finca_sel}.csv", "text/csv", use_container_width=True)
            st.download_button("🌍 Exportar Google Earth (.kml)", exportar_a_kml(df_exp, finca_sel).encode("utf-8"), f"Censo_{finca_sel}.kml", "text/csv", use_container_width=True)
            st.download_button("🗺️ Exportar QGIS (.geojson)", exportar_a_geojson(df_exp).encode("utf-8"), f"Censo_{finca_sel}.geojson", "application/json", use_container_width=True)

# ==============================================================================
# COLUMNA DERECHA: TABLERO DEL LOTE, PANEL CAPAS Y MAPA INTERACTIVO
# ==============================================================================
with col_der:
    # --- PANEL TABLERO DEL LOTE (COMO CAPTURA 1) ---
    if st.session_state.accion_activa == "Tablero":
        st.markdown("<div class='tablero-box'>", unsafe_allow_html=True)
        ct_top1, ct_top2 = st.columns([4, 1])
        ct_top1.markdown(f"### ⊞ Tablero del lote · {lote_sel}")
        if ct_top2.button("✕ Cerrar", use_container_width=True):
            st.session_state.accion_activa = "Conteo"
            st.rerun()

        tab_nov, tab_zon, tab_cli = st.tabs(["Novedades", "Zonas", "Clima"])

        with tab_nov:
            st.caption(f"● Con lo que hay en este equipo (respaldado: {st.session_state.ultima_sync}).")
            st.markdown(
                f"<div class='alert-card'><strong>{fallas_count} fallas detectadas</strong> en el lote ({ha_lote} ha) · "
                f"{round((fallas_count / max(len(palmas_lote), 1)) * 100, 1)}% de incidencia.</div>",
                unsafe_allow_html=True,
            )
            st1, st2, st3 = st.columns(3)
            st1.markdown(f"<div class='stat-tile'><div class='stat-num'>{fallas_count + casos_act_count}</div><div class='stat-lbl'>palmas con novedad</div></div>", unsafe_allow_html=True)
            st2.markdown(f"<div class='stat-tile'><div class='stat-num'>{casos_act_count}</div><div class='stat-lbl'>casos activos</div></div>", unsafe_allow_html=True)
            st3.markdown(f"<div class='stat-tile'><div class='stat-num'>{sanas_count}</div><div class='stat-lbl'>palmas en pie</div></div>", unsafe_allow_html=True)

            st.markdown("**POR CÓDIGO Y ESTADO DEL CASO**")
            st.progress(min(fallas_count / max(len(palmas_lote), 1), 1.0), text=f"🔴 Falla: {fallas_count} puestos vacíos")

            st.markdown("**POR PERSONA Y DÍA · últimos 14 días**")
            cp1, cp2 = st.columns([3, 1])
            cp1.markdown(f"**Ing. Andrux Porras** — Revisiones: {len(palmas_lote)} · Con novedad: {fallas_count + casos_act_count}")
            if cp2.button("Ver track 〰️", use_container_width=True):
                st.session_state.ver_track_mapa = True
                st.session_state.accion_activa = "Conteo"
                st.rerun()

        with tab_zon:
            if palmas_lote:
                df_z = pd.DataFrame(palmas_lote)
                st.bar_chart(df_z.groupby("Linea").size(), color="#1de9b6")
            else:
                st.info("No hay palmas marcadas para agrupar por zonas/líneas.")

        with tab_cli:
            st.write(f"**Lluvia últimos 15 días:** {clima_d['lluvia_15']} mm | **Evapotranspiración (ET₀):** {clima_d['et0_15']} mm")
            if clima_d["semana"]:
                cols_s = st.columns(len(clima_d["semana"]))
                for idx_d, d_inf in enumerate(clima_d["semana"]):
                    with cols_s[idx_d]:
                        st.markdown(
                            "<div class='dia-card'>"
                            f"<div style='font-weight:800; color:#1de9b6; font-size:11px;'>{d_inf['Día']}</div>"
                            f"<div style='font-size:12px; font-weight:700;'>{d_inf['Mín (°C)']}°/{d_inf['Máx (°C)']}°</div>"
                            f"<div style='font-size:10.5px;'>🌧️ {d_inf['Lluvia (mm)']} mm</div>"
                            f"<div style='font-size:10px; color:#ffab00;'>☀️ UV {d_inf['Rayos UV']}</div>"
                            "</div>",
                            unsafe_allow_html=True,
                        )
        st.markdown("</div>", unsafe_allow_html=True)

    # --- BARRA DE HERRAMIENTAS DEL MAPA (CAPAS, TRACK, NOTAS) ---
    cm1, cm2, cm3, cm4 = st.columns([1.2, 1.2, 1.2, 1.4])
    if cm1.button("🗂️ Capas", use_container_width=True):
        st.session_state.ver_capas_panel = not st.session_state.ver_capas_panel
    if cm2.button("〰️ Track GPS", use_container_width=True):
        st.session_state.accion_activa = "Track"
        st.rerun()
    if cm3.button("📝 + Nota", use_container_width=True):
        st.session_state.notas_db.append({
            "Finca": finca_sel, "Lote": lote_sel,
            "Lat": centro_lote[0], "Lon": centro_lote[1],
            "Texto": f"Nota de campo ({datetime.now().strftime('%H:%M')})",
        })
        st.toast("📝 Nota añadida en el centro del lote")
    if cm4.button("🌦️ Ver Clima Semanal", use_container_width=True):
        st.session_state.accion_activa = "Clima"
        st.rerun()

    # Cajón desplegable de Capas (como panel derecho de Captura 1)
    if st.session_state.ver_capas_panel:
        with st.container(border=True):
            st.markdown("#### 🗂️ Capas del Mapa")
            cp_a, cp_b, cp_c = st.columns(3)
            sw_satelite = cp_a.toggle("🛰️ Vigor del satélite", value=sw_satelite)
            sw_puntos = cp_b.toggle("🌴 Puntos de palmas", value=sw_puntos)
            st.session_state.ver_track_mapa = cp_c.toggle("〰️ Canales / Tracks", value=st.session_state.ver_track_mapa)

    # --- MAPA SATELITAL INTERACTIVO ---
    mapa = folium.Map(location=centro_lote, zoom_start=17, max_zoom=21)
    host_g = "mt1." + "google.com"
    folium.TileLayer(
        tiles=f"https://{host_g}/vt/lyrs=s&x={{x}}&y={{y}}&z={{z}}",
        attr="Google Satellite", max_zoom=21,
    ).add_to(mapa)

    LocateControl(auto_start=False, flyTo=True, keepCurrentZoomLevel=True, strings={"title": "Mi ubicación"}).add_to(mapa)
    MeasureControl(position="topleft", primary_length_unit="meters", primary_area_unit="hectares").add_to(mapa)
    Draw(export=False, position="topleft").add_to(mapa)

    # Polígonos de lotes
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
                tooltip=f"{row_l['Name']} ({row_l['Ha']} ha)",
            ).add_to(mapa)

    # Capa Sentinel-2
    stats_sat, fecha_sat = None, None
    if sw_satelite and geom_lote_act is not None:
        with st.spinner("Cargando imagen satelital..."):
            bounds_l = list(geom_lote_act.bounds)
            geom_json = gpd.GeoSeries([geom_lote_act], crs="EPSG:4326").to_json()
            img_sat, fecha_sat, stats_sat = obtener_capa_satelital_precision(bounds_l, geom_json, anio_sat, indice_sat)
            if img_sat:
                folium.raster_layers.ImageOverlay(
                    image=img_sat,
                    bounds=[[bounds_l[1], bounds_l[0]], [bounds_l[3], bounds_l[2]]],
                    opacity=0.72,
                ).add_to(mapa)

    # Capa IDW Mapa de Plagas
    if geomapa_datos:
        img_idw, b_idw, vmin_i, vmax_i = generar_raster_interpolado(
            geomapa_datos["lats"], geomapa_datos["lons"], geomapa_datos["vals"], radio_m=geomapa_datos["radio"]
        )
        folium.raster_layers.ImageOverlay(image=img_idw, bounds=b_idw, opacity=0.75).add_to(mapa)

    # Tracks / Recorridos GPS en el mapa
    if st.session_state.ver_track_mapa:
        for tr in st.session_state.tracks_db:
            if tr["Finca"].upper() == finca_sel.upper() and len(tr["Puntos"]) >= 2:
                folium.PolyLine(tr["Puntos"], color="#00e5ff", weight=4, tooltip=f"Track {tr['Fecha']}").add_to(mapa)
        if len(st.session_state.track_puntos) >= 2:
            folium.PolyLine(st.session_state.track_puntos, color="#ffab00", weight=4, dash_array="6").add_to(mapa)

    # Notas de campo
    for nt in st.session_state.notas_db:
        if nt["Finca"].upper() == finca_sel.upper():
            folium.Marker(
                location=[nt["Lat"], nt["Lon"]],
                icon=folium.Icon(color="purple", icon="sticky-note", prefix="fa"),
                tooltip=nt["Texto"],
            ).add_to(mapa)

    # Puntos de palmas
    if sw_puntos and palmas_lote:
        colores_est = {"Sana": "#1de9b6", "Falla": "#ff5252", "Resiembra": "#ffab00", "Por confirmar": "#00e5ff"}
        for p in palmas_lote:
            if filtro_linea != "Todas" and f"Línea {p['Linea']}" != filtro_linea:
                continue
            col_p = "#ff1744" if p.get("Caso") else colores_est.get(p["Estado"], "#1de9b6")
            folium.CircleMarker(
                location=[p["Lat"], p["Lon"]], radius=4.5, color=col_p, fill=True,
                fill_color=col_p, fill_opacity=0.92,
                tooltip=f"L{p['Codigo']} · {p['Estado']} {('(' + p['Caso'] + ')') if p.get('Caso') else ''}",
            ).add_to(mapa)
            if sw_numeros:
                folium.Marker(
                    location=[p["Lat"], p["Lon"]],
                    icon=folium.DivIcon(html=f"<div style='font-size:9px; color:#fff; font-weight:bold; text-shadow:1px 1px 2px #000;'>{p['Codigo']}</div>"),
                ).add_to(mapa)

    if st.session_state.punto_pendiente:
        folium.Marker(location=st.session_state.punto_pendiente, icon=folium.Icon(color="green", icon="plus", prefix="fa")).add_to(mapa)

    out_mapa = st_folium(mapa, width=1150, height=530, key="mapa_operativo_lote")

    # Registro táctil al tocar el mapa
    if out_mapa and out_mapa.get("last_clicked"):
        clic_actual = [round(out_mapa["last_clicked"]["lat"], 7), round(out_mapa["last_clicked"]["lng"], 7)]
        if clic_actual != st.session_state.ultimo_clic:
            st.session_state.ultimo_clic = clic_actual
            st.session_state.punto_pendiente = clic_actual
            if st.session_state.track_activo:
                st.session_state.track_puntos.append(clic_actual)
            st.rerun()

    if stats_sat:
        st.markdown(
            "<div class='legend-bar'>"
            f"🛰️ <b>{indice_sat}</b> ({fecha_sat}) &nbsp;|&nbsp; Mín: <b>{stats_sat['min']}</b> · Media: <b>{stats_sat['media']}</b> · Máx: <b>{stats_sat['max']}</b>"
            "<div class='legend-grad'></div></div>",
            unsafe_allow_html=True,
        )

    # Panel inferior rápido para marcar palma
    if st.session_state.punto_pendiente:
        lat_n, lon_n = st.session_state.punto_pendiente
        palmas_en_linea = [p for p in palmas_lote if p["Linea"] == st.session_state.linea_actual]
        sig_num = len(palmas_en_linea) + 1

        st.markdown("<div class='bottom-sheet'>", unsafe_allow_html=True)
        st.markdown(f"**🌴 Marcar Palma en ({lat_n}, {lon_n})**")
        cb1, cb2, cb3, cb4, cb5 = st.columns([0.6, 1.1, 0.6, 1.3, 1.4])
        cb1.button("➖", on_click=restar_linea, use_container_width=True)
        cb2.markdown(f"<div class='linea-pill'>Línea {st.session_state.linea_actual} · #{sig_num}</div>", unsafe_allow_html=True)
        cb3.button("➕", on_click=sumar_linea, use_container_width=True)
        est_sel = cb4.selectbox("Estado", ["Sana", "Falla", "Resiembra", "Por confirmar"], label_visibility="collapsed")
        caso_sel = cb5.selectbox("Caso", ["", "PC", "Rata", "Flecha", "Anillo Rojo", "Defoliador"], label_visibility="collapsed")

        cg1, cg2 = st.columns([2, 1])
        if cg1.button("✅ Guardar Palma", type="primary", use_container_width=True):
            guardar_palma(finca_sel, lote_sel, st.session_state.linea_actual, sig_num, est_sel, caso_sel, lat_n, lon_n)
            st.rerun()
        if cg2.button("✖️ Cancelar", use_container_width=True):
            st.session_state.punto_pendiente = None
            st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)

    # Pronóstico semanal si se activó el botón Clima
    if st.session_state.accion_activa == "Clima" and clima_d["semana"]:
        st.markdown("#### 📅 Pronóstico Semanal y Ventana de Aplicación (Lunes a Domingo)")
        cols_sem = st.columns(len(clima_d["semana"]))
        for idx_d, dia_info in enumerate(clima_d["semana"]):
            with cols_sem[idx_d]:
                st.markdown(
                    "<div class='dia-card'>"
                    f"<div style='font-weight:800; color:#1de9b6; font-size:12px;'>{dia_info['Día']}</div>"
                    f"<div style='font-size:10px; color:#9e86c9;'>{dia_info['Fecha']}</div>"
                    f"<div style='font-size:13px; font-weight:700; margin:4px 0;'>{dia_info['Mín (°C)']}° / {dia_info['Máx (°C)']}°</div>"
                    f"<div style='font-size:11px;'>🌧️ {dia_info['Lluvia (mm)']} mm ({dia_info['Prob (%)']}%)</div>"
                    f"<div style='font-size:10.5px; color:#ffab00;'>☀️ UV {dia_info['Rayos UV']}</div>"
                    f"<div style='font-size:10px; margin-top:4px;'>{dia_info['Aplicación Foliar']}</div>"
                    "</div>",
                    unsafe_allow_html=True,
                )

    # Banner inferior de actualización (como Captura 2)
    if st.session_state.banner_actualizacion:
        bu1, bu2, bu3 = st.columns([3.2, 0.9, 0.9])
        bu1.markdown(
            f"<div class='update-banner'><span>🔄 <b>Nueva versión</b> · {VERSION_APP}</span>"
            f"<span style='color:#9e86c9;'>Última sync: {st.session_state.ultima_sync}</span></div>",
            unsafe_allow_html=True,
        )
        if bu2.button("Más tarde", use_container_width=True):
            st.session_state.banner_actualizacion = False
            st.rerun()
        if bu3.button("Actualizar", type="primary", use_container_width=True):
            datos_ref = cargar_desde_nube()
            if datos_ref:
                st.session_state.palmas_db = datos_ref.get("palmas_db", st.session_state.palmas_db)
                st.session_state.casos_sanidad = datos_ref.get("casos_sanidad", st.session_state.casos_sanidad)
                st.session_state.tracks_db = datos_ref.get("tracks_db", st.session_state.tracks_db)
                st.session_state.ultima_sync = datos_ref.get("ultima_actualizacion", "")
            st.toast("✅ App y datos actualizados")
            st.rerun()
