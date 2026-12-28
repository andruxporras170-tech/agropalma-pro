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
from shapely.geometry import Point, Polygon, shape
import streamlit as st
from streamlit_folium import st_folium

st.set_page_config(
    page_title="AgroPalma Pro · Agricultura de Precisión",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# --- ESTILO VISUAL OSCURO PREMIUM ---
st.markdown(
    """
<style>
    .stApp { background-color: #130921; color: #ffffff; font-family: 'Inter', sans-serif; }
    header[data-testid="stHeader"] { background: transparent; height: 0px; }
    .block-container { padding-top: 0.6rem; padding-bottom: 0.8rem; max-width: 99%; }
    
    .top-nav {
        background: #1b0e2e; border-bottom: 1px solid #2e1a4d;
        padding: 8px 14px; border-radius: 12px; margin-bottom: 10px;
        display: flex; align-items: center; justify-content: space-between;
    }
    .nav-crumb { font-size: 14px; font-weight: 600; color: #e0d4fc; }
    .nav-crumb span { color: #1de9b6; }

    .card-conteo {
        background: linear-gradient(145deg, #1b0e2e 0%, #24133d 100%);
        border: 1px solid #2e1a4d; border-radius: 16px;
        padding: 12px 16px; margin-bottom: 10px;
    }
    .conteo-header {
        display: flex; justify-content: space-between; align-items: center;
        font-size: 11px; color: #a58fd1; font-weight: 700; letter-spacing: 0.5px;
    }
    .conteo-num {
        font-size: 42px; font-weight: 800; color: #1de9b6; line-height: 1.05; margin-top: 4px;
    }
    .conteo-sub { font-size: 15px; color: #ffffff; font-weight: 600; margin-left: 4px; }

    .menu-box {
        background: #190d2b; border: 1.5px solid #5e35b1;
        box-shadow: 0 0 12px rgba(124, 77, 255, 0.25);
        border-radius: 14px; padding: 8px; margin-bottom: 10px;
    }

    .alert-card {
        background: #2b1224; border: 1px solid #ff5252; border-radius: 14px;
        padding: 10px 14px; margin-bottom: 10px; color: #ffcdd2; font-size: 12.5px;
    }
    .ok-card {
        background: #102a22; border: 1px solid #1de9b6; border-radius: 14px;
        padding: 10px 14px; margin-bottom: 10px; color: #b9f6ca; font-size: 12.5px;
    }

    .finca-card {
        background: #1c0f30; border-radius: 14px;
        padding: 12px 14px; margin-bottom: 10px;
        border: 1px solid #2d184a;
    }
    .finca-title { font-weight: 800; font-size: 14px; letter-spacing: 0.4px; color: #ffffff; }
    .finca-sub { font-size: 11.5px; color: #9e86c9; margin-bottom: 8px; }
    .lote-row {
        display: flex; align-items: center; gap: 10px;
        background: #24143d; padding: 8px 10px; border-radius: 10px;
    }

    .kpi-grid {
        display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 6px; margin-bottom: 10px;
    }
    .kpi-mini {
        background: #1e1033; border: 1px solid #321b54; border-radius: 12px;
        padding: 8px 10px;
    }
    .kpi-label { font-size: 11px; color: #a58fd1; }
    .kpi-val { font-size: 13px; font-weight: 700; color: #ffffff; margin-top: 2px; }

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

    div.stButton > button[kind="primary"] {
        background-color: #1de9b6 !important; color: #0b1915 !important;
        font-weight: 800 !important; border: none !important; border-radius: 12px !important;
    }
    div.stButton > button[kind="primary"]:hover {
        background-color: #00bfa5 !important; color: #000000 !important;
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
    ph = round(d.get("phh2o", 56) / 10.0, 1)
    cic = round(d.get("cec", 145) / 10.0, 1)
    co_g_kg = d.get("soc", 180) / 10.0
    mo_pct = round((co_g_kg / 10.0) * 1.724, 2)
    arcilla = round(d.get("clay", 310) / 10.0, 1)
    arena = round(d.get("sand", 390) / 10.0, 1)
    limo = round(d.get("silt", 300) / 10.0, 1)
    da = round(d.get("bdod", 132) / 100.0, 2)
    return {
        "pH": ph,
        "CIC": cic,
        "MO": mo_pct,
        "CO": round(co_g_kg, 1),
        "Arcilla": arcilla,
        "Arena": arena,
        "Limo": limo,
        "DA": da,
    }
  except Exception:
    return {
        "pH": 5.6,
        "CIC": 14.5,
        "MO": 3.10,
        "CO": 18.0,
        "Arcilla": 31.0,
        "Arena": 39.0,
        "Limo": 30.0,
        "DA": 1.32,
    }

# --- AGRICULTURA DE PRECISIÓN: SATÉLITE SENTINEL-2 ---
@st.cache_data(show_spinner=False)
def obtener_capa_satelital_precision(bounds_wgs84, geom_wgs84_json, anio, indice="NDVI (Vigor)"):
  host_mpc = "planetarycomputer." + "microsoft.com"
  catalog = pystac_client.Client.open(f"https://{host_mpc}/api/stac/v1", modifier=planetary_computer.sign_inplace)
  rango = (
      f"{(datetime.now() - timedelta(days=150)).strftime('%Y-%m-%d')}/{datetime.now().strftime('%Y-%m-%d')}"
      if anio == "Última limpia" else f"{anio}-01-01/{anio}-12-31"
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
        "hum": hum_act, "uv_act": uv_act, "uv_max": uv_max_hoy, "viento": viento_act,
        "lluvia_15": lluvia_15, "et0_15": et0_15, "balance_15": balance_15,
        "semana": pronostico_lun_dom,
    }
  except Exception:
    return {
        "t_act": 27, "t_min": 24, "t_max": 32, "hum": 80, "uv_act": 6.5, "uv_max": 9.5, "viento": 7.0,
        "lluvia_15": 35.0, "et0_15": 52.0, "balance_15": -17.0,
        "semana": [],
    }
# --- INTERPOLADOR ESPACIAL IDW + VALIDACIÓN CRUZADA ---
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
  pesos = 1.0 / (dist_safe**potencia)
  pesos = np.where(dist <= radio_m * 2.5, pesos, 0.0)
  suma_pesos = np.sum(pesos, axis=2)

  interp = np.where(suma_pesos > 0, np.sum(pesos * vals[None, None, :], axis=2) / np.maximum(suma_pesos, 1e-12), np.nan)
  interp = np.where(mascara_fuera, np.nan, interp)

  dx_pt = (lons[:, None] - lons[None, :]) * m_per_deg_lon
  dy_pt = (lats[:, None] - lats[None, :]) * m_per_deg_lat
  d_pt = np.sqrt(dx_pt**2 + dy_pt**2)
  np.fill_diagonal(d_pt, np.inf)
  w_pt = np.where(d_pt <= radio_m * 2.5, 1.0 / (np.maximum(d_pt, 0.5) ** potencia), 0.0)
  s_w = np.sum(w_pt, axis=1)
  valid_cv = s_w > 0
  if np.any(valid_cv):
    pred_cv = np.sum(w_pt[valid_cv] * vals[None, :], axis=1) / s_w[valid_cv]
    errores = pred_cv - vals[valid_cv]
    rmse = float(np.sqrt(np.mean(errores**2)))
    mae = float(np.mean(np.abs(errores)))
  else:
    rmse, mae = 0.0, 0.0

  vmin = float(np.nanmin(vals))
  vmax = float(np.nanmax(vals))
  if math.isclose(vmin, vmax):
    vmax = vmin + 1.0

  fig, ax = plt.subplots(figsize=(6, 6), dpi=160)
  ax.axis("off")
  ax.imshow(interp, cmap="Spectral_r", vmin=vmin, vmax=vmax, aspect="auto")
  buf = BytesIO()
  plt.savefig(buf, format="png", bbox_inches="tight", pad_inches=0, transparent=True)
  plt.close(fig)

  img_b64 = f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('utf-8')}"
  bounds = [[min_lat, min_lon], [max_lat, max_lon]]
  return img_b64, bounds, vmin, vmax, rmse, mae

# --- CONTEO AUTOMÁTICO DE PALMAS DESDE KML ---
def contar_palmas_desde_kml_puntos(kml_texto, finca_destino, lote_destino, geom_lote=None):
  gdf_pts = leer_kml_completo(kml_texto, solo_poligonos=False)
  if gdf_pts.empty:
    return []
  gdf_pts = gdf_pts[gdf_pts.geometry.geom_type == "Point"].copy()
  if gdf_pts.empty:
    return []

  if geom_lote is not None:
    gdf_pts = gdf_pts[gdf_pts.geometry.within(geom_lote)].copy()
  if gdf_pts.empty:
    return []

  gdf_pts["x"] = gdf_pts.geometry.x
  gdf_pts["y"] = gdf_pts.geometry.y
  gdf_pts = gdf_pts.sort_values(by=["x", "y"]).reset_index(drop=True)

  nuevas = []
  linea_idx = 1
  palma_idx = 1
  x_ref = gdf_pts.loc[0, "x"]
  umbral_linea = 0.000045

  for _, r in gdf_pts.iterrows():
    if abs(r["x"] - x_ref) > umbral_linea:
      linea_idx += 1
      palma_idx = 1
      x_ref = r["x"]
    nuevas.append({
        "Codigo": f"{linea_idx}·{palma_idx}",
        "Finca": finca_destino,
        "Lote": lote_destino,
        "Linea": linea_idx,
        "Numero": str(palma_idx),
        "Estado": "Sana",
        "Caso": "",
        "Origen": "KML Puntos",
        "Lat": round(float(r["y"]), 7),
        "Lon": round(float(r["x"]), 7),
        "Fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
    })
    palma_idx += 1
  return nuevas

def generar_conteo_tresbolillo_kml(geom_poligono, finca_destino, lote_destino, distancia_m=9.0):
  gdf_poly = gpd.GeoDataFrame([{"geometry": geom_poligono}], crs="EPSG:4326").to_crs(epsg=32618)
  poly_utm = gdf_poly.geometry.iloc[0]
  minx, miny, maxx, maxy = poly_utm.bounds

  dx = distancia_m * math.sqrt(3) / 2.0
  dy = distancia_m

  puntos_validos = []
  linea_num = 1
  x = minx + dx / 2.0
  while x <= maxx:
    offset_y = (dy / 2.0) if (linea_num % 2 == 0) else 0.0
    y = miny + offset_y
    palmas_en_esta_linea = []
    while y <= maxy:
      pt = Point(x, y)
      if poly_utm.contains(pt):
        palmas_en_esta_linea.append(pt)
      y += dy
    if palmas_en_esta_linea:
      gdf_linea = gpd.GeoDataFrame(geometry=palmas_en_esta_linea, crs="EPSG:32618").to_crs(epsg=4326)
      for idx_p, pt_wgs in enumerate(gdf_linea.geometry, start=1):
        puntos_validos.append({
            "Codigo": f"{linea_num}·{idx_p}",
            "Finca": finca_destino,
            "Lote": lote_destino,
            "Linea": linea_num,
            "Numero": str(idx_p),
            "Estado": "Sana",
            "Caso": "",
            "Origen": "KML Tresbolillo",
            "Lat": round(float(pt_wgs.y), 7),
            "Lon": round(float(pt_wgs.x), 7),
            "Fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
        })
      linea_num += 1
    x += dx
  return puntos_validos

# --- IMPORTADOR / EXPORTADOR VITAIA Y GIS ---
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
    lat = round(float(r["latitude"]), 7)
    lon = round(float(r["longitude"]), 7)
    fecha_rev = str(r.get("ultima_revision", ""))
    if fecha_rev == "nan" or not fecha_rev:
      fecha_rev = datetime.now().strftime("%Y-%m-%d %H:%M")

    nuevas_palmas.append({
        "Codigo": f"{linea}·{palma_num}",
        "Finca": finca_csv,
        "Lote": lote_csv,
        "Linea": linea,
        "Numero": palma_num,
        "Estado": estado_raw,
        "Caso": caso_raw,
        "Origen": origen,
        "Lat": lat,
        "Lon": lon,
        "Fecha": fecha_rev,
    })
    if caso_raw:
      nuevos_casos.append({
          "Fecha": fecha_rev,
          "Finca": finca_csv,
          "Lote": lote_csv,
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
        "longitude": r["Lon"], "latitude": r["Lat"], "id": idx + 1,
        "linea": r["Linea"], "palma": r["Numero"], "codigo": cod_v,
        "estado": est, "cuenta_labor": "No" if est in ["Falla", "Por confirmar"] else "Sí",
        "origen": r.get("Origen", "Agregada"), "revision": "Con novedad" if caso_v else "Sin revisar",
        "caso": caso_v, "seguimiento": "Abierto" if caso_v else "",
        "ultima_revision": r["Fecha"], "inventario": "",
        "finca": r["Finca"], "lote": r["Lote"],
    })
  return pd.DataFrame(filas_v).to_csv(index=False)

def exportar_a_kml(df_puntos, nombre_finca):
  placemarks = [
      f"<Placemark><name>L{r['Codigo']} ({r['Estado']})</name><Point><coordinates>{r['Lon']},{r['Lat']},0</coordinates></Point></Placemark>"
      for _, r in df_puntos.iterrows()
  ]
  return f"<?xml version='1.0' encoding='UTF-8'?><kml xmlns='http://opengis.net'><Document><name>Censo_{nombre_finca}</name>{''.join(placemarks)}</Document></kml>"

def exportar_a_gpx(df_puntos, nombre_finca):
  wpts = [
      f"<wpt lat='{r['Lat']}' lon='{r['Lon']}'><name>L{r['Codigo']}_{r['Estado']}</name></wpt>"
      for _, r in df_puntos.iterrows()
  ]
  return f"<?xml version='1.0' encoding='UTF-8'?><gpx version='1.1' creator='AgroPalma Pro'>{''.join(wpts)}</gpx>"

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
    st.session_state.linea_actual = datos_nube.get("linea_actual", 1)
    st.session_state.ultima_sync = datos_nube.get("ultima_actualizacion", "")
  else:
    st.session_state.fincas_db = {}
    st.session_state.palmas_db = []
    st.session_state.casos_sanidad = []
    st.session_state.linea_actual = 1
    st.session_state.ultima_sync = "Sin sincronizar"
  st.session_state.nube_cargada = True

if "vista_app" not in st.session_state:
  st.session_state.vista_app = "Lote" if (st.session_state.fincas_db or st.session_state.palmas_db) else "Fincas"
if "punto_pendiente" not in st.session_state:
  st.session_state.punto_pendiente = None
if "ultimo_clic" not in st.session_state:
  st.session_state.ultimo_clic = None
if "foco_mapa" not in st.session_state:
  st.session_state.foco_mapa = None
if "lote_previo" not in st.session_state:
  st.session_state.lote_previo = None
if "df_geomapa" not in st.session_state:
  st.session_state.df_geomapa = None
if "nombre_csv_geomapa" not in st.session_state:
  st.session_state.nombre_csv_geomapa = ""

def restar_linea():
  if st.session_state.linea_actual > 1:
    st.session_state.linea_actual -= 1

def sumar_linea():
  st.session_state.linea_actual += 1

def guardar_palma(finca, lote, linea, num, estado, caso, lat, lon):
  st.session_state.palmas_db.append({
      "Codigo": f"{linea}·{num}", "Finca": finca, "Lote": lote,
      "Linea": linea, "Numero": str(num), "Estado": estado,
      "Caso": caso, "Origen": "Agregada",
      "Lat": round(lat, 7), "Lon": round(lon, 7),
      "Fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
  })
  st.session_state.foco_mapa = [lat, lon]
  st.session_state.punto_pendiente = None

PALETA_FINCAS = ["#1de9b6", "#ffab00", "#00e5ff", "#d500f9", "#76ff03"]

# ==============================================================================
# MÓDULO 1: FINCAS DE ANDRUX
# ==============================================================================
if st.session_state.vista_app == "Fincas" or (not st.session_state.fincas_db and not st.session_state.palmas_db):
  st.markdown(
      "<div class='top-nav'>"
      "<div class='nav-crumb'>🌴 <span>AgroPalma Campo</span> &nbsp;›&nbsp; Fincas</div>"
      f"<div style='font-size:12px; color:#9e86c9;'>☁️ Sincronizado: {st.session_state.ultima_sync}</div>"
      "</div>",
      unsafe_allow_html=True,
  )

  col_izq, col_der = st.columns([1.05, 2.95])

  with col_izq:
    resumen_fincas, todos_gdfs = [], []
    for idx_f, (nom, kml_str) in enumerate(st.session_state.fincas_db.items()):
      gdf_f = leer_kml_completo(kml_str)
      if not gdf_f.empty:
        color_f = PALETA_FINCAS[idx_f % len(PALETA_FINCAS)]
        gdf_f["Finca"] = nom
        gdf_f["Color"] = color_f
        todos_gdfs.append(gdf_f)
        p_finca = len([p for p in st.session_state.palmas_db if p["Finca"].upper() == nom.upper()])
        primer_lote = gdf_f["Name"].iloc[0]
        resumen_fincas.append({
            "Finca": nom, "Lotes": len(gdf_f), "Hectáreas": round(gdf_f["Ha"].sum(), 2),
            "Palmas": p_finca, "lat": gdf_f["lat"].mean(), "lon": gdf_f["lon"].mean(),
            "color": color_f, "primer_lote": primer_lote,
            "svg": generar_svg_poligono(gdf_f.geometry.iloc[0], color_f),
        })

    if resumen_fincas:
      df_f = pd.DataFrame(resumen_fincas)
      st.markdown("### Fincas de Andrux")
      st.caption(f"{len(df_f)} fincas · {df_f['Lotes'].sum()} lotes · {df_f['Hectáreas'].sum():.1f} ha")

      ultimo_lote_txt = st.session_state.lote_previo.split("_")[-1] if st.session_state.lote_previo else df_f["primer_lote"].iloc[0]
      if st.button(f"Seguir en {ultimo_lote_txt}  ›", type="primary", use_container_width=True):
        st.session_state.vista_app = "Lote"
        st.rerun()

      busqueda = st.text_input("🔍 Buscar finca o lote", placeholder="🔍 Buscar finca o lote", label_visibility="collapsed")

      for _, rf in df_f.iterrows():
        if busqueda and busqueda.lower() not in rf["Finca"].lower():
          continue
        st.markdown(
            f"<div class='finca-card' style='border-left: 5px solid {rf['color']};'>"
            f"<div class='finca-title'>{rf['Finca'].upper()}</div>"
            f"<div class='finca-sub'>{rf['Lotes']} {'lote' if rf['Lotes']==1 else 'lotes'} · {rf['Hectáreas']} ha</div>"
            f"<div class='lote-row'>"
            f"<div>{rf['svg']}</div>"
            f"<div>"
            f"<div style='font-weight:700; font-size:13.5px; color:#fff;'>{rf['primer_lote']}</div>"
            f"<div style='font-size:11.5px; color:#b39ddb;'>{rf['Hectáreas']} ha · {rf['Palmas']:,} palmas</div>"
            f"</div></div></div>",
            unsafe_allow_html=True,
        )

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

      if st.button("🔄 Recargar desde Nube", use_container_width=True):
        datos_f = cargar_desde_nube()
        if datos_f:
          raw_f = datos_f.get("fincas_db", {})
          st.session_state.fincas_db = {k: v for k, v in raw_f.items() if isinstance(v, str) and "<kml" in v.lower()}
          st.session_state.palmas_db = datos_f.get("palmas_db", [])
          st.session_state.casos_sanidad = datos_f.get("casos_sanidad", [])
          st.session_state.ultima_sync = datos_f.get("ultima_actualizacion", "")
          st.rerun()

  with col_der:
    if resumen_fincas:
      df_f = pd.DataFrame(resumen_fincas)
      mapa_g = folium.Map(location=[df_f["lat"].mean(), df_f["lon"].mean()], zoom_start=12)
      host_g = "mt1." + "google.com"
      folium.TileLayer(tiles=f"https://{host_g}/vt/lyrs=s&x={{x}}&y={{y}}&z={{z}}", attr="Google").add_to(mapa_g)

      MeasureControl(
          position="topleft",
          primary_length_unit="meters",
          secondary_length_unit="kilometers",
          primary_area_unit="hectares",
          secondary_area_unit="sqmeters",
      ).add_to(mapa_g)

      for gdf_item in todos_gdfs:
        col_poly = gdf_item["Color"].iloc[0]
        folium.GeoJson(
            gdf_item[["Name", "Ha", "geometry"]],
            style_function=lambda x, c=col_poly: {"fillColor": c, "color": c, "weight": 2.2, "fillOpacity": 0.22},
        ).add_to(mapa_g)

      for _, rf in df_f.iterrows():
        html_insignia = (
            "<div style='display:flex; flex-direction:column; align-items:center;'>"
            f"<div style='background:#1b0e2e; border:1.5px solid {rf['color']}; border-radius:12px;"
            "padding:4px 10px; color:white; font-family:sans-serif; text-align:center;"
            "white-space:nowrap; box-shadow:0 4px 12px rgba(0,0,0,0.8);'>"
            f"<div style='font-weight:800; font-size:12px;'>{rf['Finca']}</div>"
            f"<div style='font-size:10px; color:#cbb6f5;'>{rf['Lotes']} {'lote' if rf['Lotes']==1 else 'lotes'} · {rf['Hectáreas']} ha</div>"
            "</div>"
            f"<div style='width:34px; height:34px; border-radius:50%; background:#1b0e2e; border:2px solid {rf['color']};"
            "display:flex; align-items:center; justify-content:center; margin-top:4px; font-size:16px;"
            "box-shadow:0 3px 8px rgba(0,0,0,0.8);'>🌴</div>"
            "</div>"
        )
        folium.Marker(location=[rf["lat"], rf["lon"]], icon=folium.DivIcon(html=html_insignia)).add_to(mapa_g)

      st_folium(mapa_g, width=1150, height=700, key="mapa_fincas_vista")
    else:
      st.info("👈 Sube tus archivos **.kml** en el panel izquierdo para visualizar tus fincas.")
  st.stop()
# ==============================================================================
# MÓDULOS 2, 3, 4 Y 5: LOTE · PRECISIÓN · GEOFREGALVIS · CONTAR KML · TABLERO
# ==============================================================================
fincas_disp = list(st.session_state.fincas_db.keys())
if not fincas_disp and st.session_state.palmas_db:
  fincas_disp = sorted(list(set(p["Finca"] for p in st.session_state.palmas_db)))

col_izq, col_der = st.columns([1.08, 2.92])

with col_izq:
  c_nav1, c_nav2 = st.columns([1.1, 1.4])
  with c_nav1:
    finca_sel = st.selectbox("Finca", fincas_disp, label_visibility="collapsed")
  with c_nav2:
    tiene_kml = finca_sel in st.session_state.fincas_db
    if tiene_kml:
      gdf_lotes = leer_kml_completo(st.session_state.fincas_db[finca_sel])
      lista_lotes = gdf_lotes["Name"].tolist() if not gdf_lotes.empty else []
    else:
      gdf_lotes = gpd.GeoDataFrame()
      lista_lotes = sorted(list(set(p["Lote"] for p in st.session_state.palmas_db if p["Finca"] == finca_sel)))
    lote_sel = st.selectbox("Lote", lista_lotes, label_visibility="collapsed")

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
    variedad_lote = "Palma de Aceite"
    estado_labor = "Al día"
  else:
    geom_lote_act = None
    centro_lote = st.session_state.foco_mapa or ([palmas_lote[0]["Lat"], palmas_lote[0]["Lon"]] if palmas_lote else [8.9, -71.9])
    ha_lote = round(len(palmas_lote) / 143.0, 2)
    variedad_lote, estado_labor = "Palma de Aceite", "Al día"

  # --- TARJETA CONTEO A PIE ---
  st.markdown(
      "<div class='card-conteo'>"
      "<div class='conteo-header'>"
      f"<span>CONTEO A PIE · {ha_lote} HA ({variedad_lote})</span>"
      f"<span>☁️ {st.session_state.ultima_sync.split(' ')[-1] if st.session_state.ultima_sync else 'Listo'}</span>"
      "</div>"
      f"<div class='conteo-num'>{len(palmas_lote):,}<span class='conteo-sub'>palmas marcadas</span></div>"
      "</div>",
      unsafe_allow_html=True,
  )

  # --- MENÚ LATERAL ILUMINADO ---
  st.markdown("<div class='menu-box'>", unsafe_allow_html=True)
  if st.button("🌴  Fincas", use_container_width=True):
    st.session_state.vista_app = "Fincas"
    st.rerun()
  c_m1, c_m2 = st.columns(2)
  with c_m1:
    if st.button("☁️  Guardar Nube", use_container_width=True):
      if guardar_en_nube():
        st.toast("✅ Sincronizado en GitHub")
  with c_m2:
    with st.popover("📤  Exportar", use_container_width=True):
      if st.session_state.palmas_db:
        df_exp = pd.DataFrame(st.session_state.palmas_db)
        st.download_button("🌴 VitaIA (.csv)", exportar_formato_vitaia(df_exp).encode("utf-8"), f"VitaIA_{finca_sel}.csv", "text/csv", use_container_width=True)
        st.download_button("🌍 Google Earth (.kml)", exportar_a_kml(df_exp, finca_sel).encode("utf-8"), f"Censo_{finca_sel}.kml", use_container_width=True)
        st.download_button("🗺️ QGIS (.geojson)", exportar_a_geojson(df_exp).encode("utf-8"), f"Censo_{finca_sel}.geojson", use_container_width=True)
        st.download_button("📍 GPS (.gpx)", exportar_a_gpx(df_exp, finca_sel).encode("utf-8"), f"Censo_{finca_sel}.gpx", use_container_width=True)
      if tiene_kml and not gdf_lotes.empty:
        st.download_button("📐 Polígonos (.kml)", gdf_a_kml_texto(gdf_lotes, finca_sel).encode("utf-8"), f"Lotes_{finca_sel}.kml", use_container_width=True)
  st.markdown("</div>", unsafe_allow_html=True)

  # --- DATOS AGROMETEOROLÓGICOS Y DE SUELO ---
  clima_d = obtener_clima_y_pronostico_semanal(centro_lote[0], centro_lote[1])
  suelo_d = obtener_suelo_completo(round(centro_lote[0], 4), round(centro_lote[1], 4))

  if clima_d["balance_15"] < -15:
    st.markdown(
        "<div class='alert-card'>"
        "<strong>🔴 Necesita atención &nbsp;·&nbsp; HOY</strong><br>"
        f"Salió más agua de la que llovió ({clima_d['lluvia_15']} mm vs {clima_d['et0_15']} mm): "
        f"<strong>posible estrés hídrico ({clima_d['balance_15']} mm)</strong>."
        "</div>",
        unsafe_allow_html=True,
    )
  else:
    st.markdown(
        "<div class='ok-card'>"
        "<strong>🟢 Balance Hídrico Óptimo &nbsp;·&nbsp; HOY</strong><br>"
        f"Lluvia 15d: {clima_d['lluvia_15']} mm | ET₀: {clima_d['et0_15']} mm (+{clima_d['balance_15']} mm)."
        "</div>",
        unsafe_allow_html=True,
    )

  # --- MINI KPIS DE SUELO (pH, CIC, MO) ---
  st.markdown(
      "<div class='kpi-grid'>"
      f"<div class='kpi-mini'><div class='kpi-label'>🧪 Suelo pH</div><div class='kpi-val'>{suelo_d['pH']}</div></div>"
      f"<div class='kpi-mini'><div class='kpi-label'>⚡ CIC</div><div class='kpi-val'>{suelo_d['CIC']} cmol</div></div>"
      f"<div class='kpi-mini'><div class='kpi-label'>🌱 Mat. Orgánica</div><div class='kpi-val'>{suelo_d['MO']}%</div></div>"
      "</div>",
      unsafe_allow_html=True,
  )

  # --- SELECTOR DE MÓDULOS POR LOTE ---
  filtro_mod = st.radio(
      "Módulo",
      ["Lote", "Precisión", "GeoFregalvis", "Contar KML", "Tablero"],
      horizontal=True,
      label_visibility="collapsed",
  )

  sw_puntos, sw_numeros, filtro_linea = True, False, "Todas"
  sw_satelite, indice_sat, anio_sat = False, "NDVI (Vigor)", "2025"
  geomapa_activo, geomapa_datos, vista_geomapa = False, None, "Mapa"
  tablero_activo = False
  ver_pronostico_semanal = False

  if filtro_mod == "Lote":
    sw_puntos = st.toggle("Mostrar puntos de palmas", value=True)
    sw_numeros = st.toggle("Etiquetas línea·palma", value=False)
    lineas_disp = sorted(list(set(p["Linea"] for p in palmas_lote)))
    filtro_linea = st.selectbox("Filtrar por Línea:", ["Todas"] + [f"Línea {l}" for l in lineas_disp])
    with st.expander("🦟 Reportar novedad sanitaria en lote"):
      plaga = st.selectbox("Plaga / Enfermedad:", ["Pudrición Cogollo (PC)", "Rata (RAT)", "Flecha", "Anillo Rojo", "Defoliador"])
      if st.button("+ Registrar Caso", use_container_width=True):
        st.session_state.casos_sanidad.append({
            "Fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "Finca": finca_sel, "Lote": lote_sel, "Evento": plaga,
        })
        st.success(f"Registrado: {plaga}")

  elif filtro_mod == "Precisión":
    st.markdown("#### 🛰️ Agricultura de Precisión")
    sw_satelite = st.toggle("Activar Capa Satelital Sentinel-2", value=True)
    indice_sat = st.selectbox(
        "Índice / Mapa de Ambientes:",
        [
            "NDVI (Vigor)",
            "NDRE (Clorofila / N)",
            "NDWI (Estrés Hídrico)",
            "Ambientes de Manejo (3 Zonas)",
        ],
    )
    anio_sat = st.selectbox("Imagen Satelital:", ["2025", "2024", "Última limpia"])
    ver_pronostico_semanal = st.toggle("Ver Clima y UV (Lunes a Domingo)", value=True)

    st.markdown("**Análisis Edafológico (0–30 cm):**")
    st.caption(
        f"• **pH:** {suelo_d['pH']} · **CIC:** {suelo_d['CIC']} cmol(+)/kg · **MO:** {suelo_d['MO']}% (CO: {suelo_d['CO']} g/kg)\n"
        f"• **Textura:** Arcilla {suelo_d['Arcilla']}% · Arena {suelo_d['Arena']}% · Limo {suelo_d['Limo']}% · DA: {suelo_d['DA']} g/cm³"
    )

  elif filtro_mod == "GeoFregalvis":
    geomapa_activo = True
    st.markdown("#### ⠿ GeoFregalvis · Censos & Plagas")
    st.caption("De puntos de campo a ráster interpolado")

    fuente_geo = st.radio("Origen de datos:", ["Censo CSV externo", "Plagas/Fallas del lote"], horizontal=True)

    if fuente_geo == "Censo CSV externo":
      up_geo_csv = st.file_uploader("Importar CSV (verde, pintón, mal llenado, plagas)", type=["csv"], key="geo_csv_up")
      if up_geo_csv is not None:
        df_raw_g = pd.read_csv(up_geo_csv)
        st.session_state.df_geomapa = df_raw_g
        st.session_state.nombre_csv_geomapa = up_geo_csv.name

      if st.session_state.df_geomapa is not None:
        df_g = st.session_state.df_geomapa.copy()
        cols_all = df_g.columns.tolist()
        lat_default = next((c for c in cols_all if "lat" in c.lower()), cols_all[0])
        lon_default = next((c for c in cols_all if "lon" in c.lower() or "lng" in c.lower()), cols_all[min(1, len(cols_all) - 1)])

        c_lat, c_lon = st.columns(2)
        with c_lat:
          col_lat = st.selectbox("Latitud", cols_all, index=cols_all.index(lat_default))
        with c_lon:
          col_lon = st.selectbox("Longitud", cols_all, index=cols_all.index(lon_default))

        cols_num = [
            c for c in cols_all
            if c not in [col_lat, col_lon, "id", "ID"] and pd.api.types.is_numeric_dtype(df_g[c])
        ]
        if not cols_num:
          cols_num = [c for c in cols_all if c not in [col_lat, col_lon]]

        var_interp = st.selectbox("Variable a interpolar", cols_num)
        radio_interp = st.slider("Radio de influencia (m):", min_value=15, max_value=120, value=45, step=5)
        vista_geomapa = st.radio("Vista:", ["Mapa", "Gráfica"], horizontal=True)

        df_clean = df_g[[col_lat, col_lon, var_interp]].copy()
        df_clean[col_lat] = pd.to_numeric(df_clean[col_lat], errors="coerce")
        df_clean[col_lon] = pd.to_numeric(df_clean[col_lon], errors="coerce")
        df_clean[var_interp] = pd.to_numeric(df_clean[var_interp], errors="coerce")
        total_filas = len(df_clean)
        df_valid = df_clean.dropna()
        descartados = total_filas - len(df_valid)

        st.caption(
            f"**{st.session_state.nombre_csv_geomapa}**: {len(df_valid)} puntos válidos, {descartados} descartados por datos vacíos."
        )

        if len(df_valid) >= 3:
          geomapa_datos = {
              "lats": df_valid[col_lat].tolist(),
              "lons": df_valid[col_lon].tolist(),
              "vals": df_valid[var_interp].tolist(),
              "var": var_interp,
              "radio": float(radio_interp),
          }
          centro_lote = [float(df_valid[col_lat].mean()), float(df_valid[col_lon].mean())]
        else:
          st.warning("Se necesitan al menos 3 puntos numéricos válidos para interpolar.")
    else:
      if len(palmas_lote) >= 3:
        plagas_unicas = sorted(list(set(p["Caso"] for p in palmas_lote if p.get("Caso"))))
        opciones_lote = ["Todas las novedades / Fallas"] + plagas_unicas
        filtro_plaga_geo = st.selectbox("Variable del lote a interpolar:", opciones_lote)
        radio_interp = st.slider("Radio de influencia (m):", min_value=15, max_value=120, value=40, step=5)
        vista_geomapa = st.radio("Vista:", ["Mapa", "Gráfica"], horizontal=True)

        lats_l = [p["Lat"] for p in palmas_lote]
        lons_l = [p["Lon"] for p in palmas_lote]
        if filtro_plaga_geo == "Todas las novedades / Fallas":
          vals_l = [1.0 if (p.get("Caso") or p["Estado"] != "Sana") else 0.0 for p in palmas_lote]
        else:
          vals_l = [1.0 if p.get("Caso") == filtro_plaga_geo else 0.0 for p in palmas_lote]

        geomapa_datos = {
            "lats": lats_l,
            "lons": lons_l,
            "vals": vals_l,
            "var": filtro_plaga_geo,
            "radio": float(radio_interp),
        }
      else:
        st.info("Marca o importa al menos 3 palmas en este lote para generar el mapa de calor.")

  elif filtro_mod == "Contar KML":
    st.markdown("#### 🌴 Conteo de Palmas con KML")
    st.caption(f"{lote_sel} · {finca_sel} ({ha_lote} ha)")
    metodo_kml = st.radio(
        "¿Con qué archivo cuentas?",
        ["🛰️ KML de Puntos (Dron / Satélite / QGIS)", "📐 Polígono KML (Malla Tresbolillo 9m)"],
    )
    if "Puntos" in metodo_kml:
      up_pts_kml = st.file_uploader("Subir KML de puntos (.kml)", type=["kml"], key="kml_pts_up")
      filtrar_borde = st.checkbox("Recortar puntos dentro del borde del lote", value=True)
      if up_pts_kml and st.button("📥 Contar e Importar Palmas KML", type="primary", use_container_width=True):
        txt_pts = up_pts_kml.getvalue().decode("utf-8", errors="ignore")
        geom_filtro = geom_lote_act if (filtrar_borde and geom_lote_act is not None) else None
        nuevas_kml = contar_palmas_desde_kml_puntos(txt_pts, finca_sel, lote_sel, geom_filtro)
        if nuevas_kml:
          st.session_state.palmas_db.extend(nuevas_kml)
          st.success(f"✅ ¡{len(nuevas_kml):,} palmas contadas con línea y número!")
          st.rerun()
        else:
          st.warning("No se encontraron puntos dentro del KML o dentro del lote.")
    else:
      if geom_lote_act is not None:
        dist_m = st.number_input("Distancia entre palmas (m):", min_value=6.0, max_value=12.0, value=9.0, step=0.5)
        if st.button("🌴 Generar Conteo Tresbolillo en Lote", type="primary", use_container_width=True):
          st.session_state.palmas_db = [
              p for p in st.session_state.palmas_db
              if not (p["Finca"].upper() == finca_sel.upper() and p["Lote"].upper() == lote_sel.upper())
          ]
          generadas = generar_conteo_tresbolillo_kml(geom_lote_act, finca_sel, lote_sel, dist_m)
          st.session_state.palmas_db.extend(generadas)
          st.success(f"✅ ¡{len(generadas):,} palmas generadas en {lote_sel}!")
          st.rerun()
      else:
        st.caption("Carga primero el polígono KML de este lote.")

  elif filtro_mod == "Tablero":
    tablero_activo = True
    st.markdown("#### 📊 Tablero Agronómico")
    st.caption(f"Indicadores de Palma de Aceite · {finca_sel}")
    alcance_tab = st.radio("Ver métricas de:", ["Lote activo", "Toda la finca"], horizontal=True)

with col_der:
  # --- ENCABEZADO CON TEMPERATURA, RAYOS UV Y LLUVIA ---
  st.markdown(
      "<div class='top-nav'>"
      f"<div class='nav-crumb'>🌴 Fincas &nbsp;›&nbsp; {finca_sel} &nbsp;›&nbsp; <span>{lote_sel}</span></div>"
      f"<div style='font-size:12px; color:#e0d4fc;'>🌡️ <b>{clima_d['t_act']}°C</b> ({clima_d['t_min']}°–{clima_d['t_max']}°) &nbsp;|&nbsp; "
      f"☀️ UV: <b>{clima_d['uv_act']}</b> (Máx {clima_d['uv_max']}) &nbsp;|&nbsp; 💧 {clima_d['lluvia_15']} mm</div>"
      "</div>",
      unsafe_allow_html=True,
  )

  # --- PANEL DE PRONÓSTICO LUNES A DOMINGO Y SUELO EN MÓDULO PRECISIÓN ---
  if filtro_mod == "Precisión" and ver_pronostico_semanal:
    with st.expander("📅 Pronóstico Agrometeorológico (Lunes a Domingo) · Temperatura, Lluvia, ET₀ y Rayos UV", expanded=True):
      if clima_d["semana"]:
        cols_dias = st.columns(7)
        for idx_d, dia_info in enumerate(clima_d["semana"]):
          with cols_dias[idx_d]:
            color_uv = "#ff5252" if dia_info["Rayos UV"] >= 8 else ("#ffab00" if dia_info["Rayos UV"] >= 6 else "#1de9b6")
            st.markdown(
                "<div class='dia-card'>"
                f"<div style='font-weight:800; color:#e0d4fc; font-size:12px;'>{dia_info['Día']}</div>"
                f"<div style='font-size:10px; color:#9e86c9;'>{dia_info['Fecha']}</div>"
                f"<div style='font-size:13px; font-weight:700; margin:4px 0;'>{dia_info['Mín (°C)']}° / {dia_info['Máx (°C)']}°</div>"
                f"<div style='font-size:11px; color:#00e5ff;'>💧 {dia_info['Lluvia (mm)']} mm ({dia_info['Prob (%)']}%)</div>"
                f"<div style='font-size:11px; color:{color_uv}; font-weight:700;'>☀️ UV {dia_info['Rayos UV']}</div>"
                "</div>",
                unsafe_allow_html=True,
            )
        st.dataframe(
            pd.DataFrame(clima_d["semana"])[
                ["Día", "Fecha", "Mín (°C)", "Máx (°C)", "Lluvia (mm)", "Prob (%)", "ET₀ (mm)", "Rayos UV", "Aplicación Foliar"]
            ],
            use_container_width=True,
            hide_index=True,
        )

  # --- MÓDULO 4: TABLERO EJECUTIVO ---
  if tablero_activo:
    palmas_eval = palmas_lote if alcance_tab == "Lote activo" else [
        p for p in st.session_state.palmas_db if p["Finca"].upper() == finca_sel.upper()
    ]
    ha_eval = ha_lote if alcance_tab == "Lote activo" else (
        round(gdf_lotes["Ha"].sum(), 2) if not gdf_lotes.empty else ha_lote
    )
    total_p = len(palmas_eval)
    sanas_p = len([p for p in palmas_eval if p["Estado"] == "Sana"])
    fallas_p = len([p for p in palmas_eval if p["Estado"] == "Falla"])
    resiem_p = len([p for p in palmas_eval if p["Estado"] == "Resiembra"])
    densidad = round(total_p / ha_eval, 1) if ha_eval > 0 else 0.0

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Total Palmas", f"{total_p:,}")
    m2.metric("Densidad Real", f"{densidad} plm/ha")
    m3.metric("Sanas", f"{sanas_p:,}", f"{round((sanas_p/total_p)*100,1) if total_p else 0}%")
    m4.metric("Fallas / Huecos", f"{fallas_p:,}", f"-{round((fallas_p/total_p)*100,1) if total_p else 0}%", delta_color="inverse")
    m5.metric("Resiembras", f"{resiem_p:,}")

    if total_p > 0:
      df_tab = pd.DataFrame(palmas_eval)
      c_t1, c_t2 = st.columns(2)
      with c_t1:
        st.markdown("**Distribución por Estado Vegetativo**")
        st.bar_chart(df_tab["Estado"].value_counts(), color="#1de9b6")
      with c_t2:
        st.markdown("**Incidencia de Plagas y Novedades**")
        novs = df_tab[df_tab["Caso"].astype(str).str.strip() != ""]["Caso"].value_counts()
        if not novs.empty:
          st.bar_chart(novs, color="#ff5252")
        else:
          st.info("Sin plagas o novedades registradas en este rango.")

      if alcance_tab == "Toda la finca" and not gdf_lotes.empty:
        st.markdown("**Resumen por Lote en Finca**")
        res_lotes = []
        for _, rl in gdf_lotes.iterrows():
          nl = rl["Name"]
          pl_sub = [p for p in palmas_eval if p["Lote"].upper() == nl.upper()]
          res_lotes.append({
              "Lote": nl,
              "Área (ha)": rl["Ha"],
              "Palmas": len(pl_sub),
              "Densidad (plm/ha)": round(len(pl_sub) / rl["Ha"], 1) if rl["Ha"] > 0 else 0,
              "Sanas": len([x for x in pl_sub if x["Estado"] == "Sana"]),
              "Fallas": len([x for x in pl_sub if x["Estado"] == "Falla"]),
              "Con Novedad": len([x for x in pl_sub if x.get("Caso")]),
          })
        st.dataframe(pd.DataFrame(res_lotes), use_container_width=True, hide_index=True)
    else:
      st.info("Aún no hay palmas marcadas o importadas en este lote. Usa **Contar KML** o toca el mapa en el módulo **Lote**.")
    st.stop()

  # --- MÓDULO 3: VISTA GRÁFICA ESTADÍSTICA DE GEOFREGALVIS ---
  if geomapa_activo and geomapa_datos and vista_geomapa == "Gráfica":
    vals_arr = np.array(geomapa_datos["vals"], dtype=float)
    var_nombre = geomapa_datos["var"]
    g1, g2, g3, g4, g5, g6 = st.columns(6)
    g1.metric("Puntos", f"{len(vals_arr):,}")
    g2.metric("Mínimo", f"{np.min(vals_arr):.2f}")
    g3.metric("Máximo", f"{np.max(vals_arr):.2f}")
    g4.metric("Media", f"{np.mean(vals_arr):.2f}")
    g5.metric("RMSE", f"{geomapa_datos.get('rmse', 0):.2f}")
    g6.metric("MAE", f"{geomapa_datos.get('mae', 0):.2f}")

    fig_g, ax_g = plt.subplots(figsize=(9, 4.2), dpi=130)
    fig_g.patch.set_facecolor("#1b0e2e")
    ax_g.set_facecolor("#130921")
    ax_g.hist(vals_arr, bins=16, color="#1de9b6", edgecolor="#130921", alpha=0.88)
    ax_g.axvline(np.mean(vals_arr), color="#ffab00", linestyle="--", linewidth=1.8, label=f"Media: {np.mean(vals_arr):.2f}")
    ax_g.set_title(f"Distribución de '{var_nombre}' en campo", color="#ffffff", fontsize=12, fontweight="bold")
    ax_g.set_xlabel(var_nombre, color="#cbb6f5")
    ax_g.set_ylabel("Frecuencia (palmas / puntos)", color="#cbb6f5")
    ax_g.tick_params(colors="#e0d4fc")
    ax_g.legend(facecolor="#1b0e2e", edgecolor="#5e35b1", labelcolor="#ffffff")
    st.pyplot(fig_g)
    plt.close(fig_g)
    st.stop()

  # --- MAPA INTERACTIVO PRINCIPAL ---
  mapa = folium.Map(location=centro_lote, zoom_start=17, max_zoom=21)
  host_g = "mt1." + "google.com"
  folium.TileLayer(
      tiles=f"https://{host_g}/vt/lyrs=s&x={{x}}&y={{y}}&z={{z}}",
      attr="Google Satellite", max_zoom=21,
  ).add_to(mapa)

  LocateControl(auto_start=False, position="topleft").add_to(mapa)

  MeasureControl(
      position="topleft",
      primary_length_unit="meters",
      secondary_length_unit="kilometers",
      primary_area_unit="hectares",
      secondary_area_unit="sqmeters",
  ).add_to(mapa)

  Draw(
      export=False,
      position="topleft",
      draw_options={
          "polyline": {"shapeOptions": {"color": "#ffab00", "weight": 3}},
          "polygon": {"allowIntersection": False, "shapeOptions": {"color": "#1de9b6", "weight": 2.5, "fillOpacity": 0.2}},
          "rectangle": {"shapeOptions": {"color": "#00e5ff", "weight": 2.5}},
          "circle": False,
          "circlemarker": False,
          "marker": False,
      },
      edit_options={"edit": True, "remove": True},
  ).add_to(mapa)

  if tiene_kml and not gdf_lotes.empty:
    folium.GeoJson(
        gdf_lotes[["Name", "Ha", "geometry"]],
        style_function=lambda feat: {
            "fillColor": "#1de9b6" if feat["properties"]["Name"] == lote_sel else "#00e5ff",
            "color": "#1de9b6" if feat["properties"]["Name"] == lote_sel else "#7c4dff",
            "weight": 3 if feat["properties"]["Name"] == lote_sel else 1.5,
            "fillOpacity": 0.08 if feat["properties"]["Name"] == lote_sel else 0.03,
        },
        tooltip=folium.GeoJsonTooltip(fields=["Name", "Ha"], aliases=["Lote:", "Área (ha):"]),
    ).add_to(mapa)

    if sw_satelite:
      gdf_sel = gdf_lotes[gdf_lotes["Name"] == lote_sel][["Name", "geometry"]]
      with st.spinner(f"Procesando Sentinel-2 {indice_sat}..."):
        img_sat, fecha_sat, stats_sat = obtener_capa_satelital_precision(
            tuple(gdf_sel.total_bounds), gdf_sel.to_json(), anio_sat, indice_sat
        )
      if img_sat:
        b = gdf_sel.total_bounds
        folium.raster_layers.ImageOverlay(
            image=img_sat, bounds=[[b[1], b[0]], [b[3], b[2]]], opacity=0.72
        ).add_to(mapa)
        st.caption(
            f"🛰️ Sentinel-2 ({fecha_sat}) · **{indice_sat}** | Media: **{stats_sat['media']}** (Mín: {stats_sat['min']} · Máx: {stats_sat['max']})"
        )
      else:
        st.warning("No se encontró imagen Sentinel-2 sin nubes para el periodo seleccionado.")

  # --- CAPA RÁSTER INTERPOLADA GEOFREGALVIS ---
  leyenda_geo = None
  if geomapa_activo and geomapa_datos:
    with st.spinner("Interpolando ráster espacial..."):
      img_geo, bounds_geo, vmin_g, vmax_g, rmse_g, mae_g = generar_raster_interpolado(
          tuple(geomapa_datos["lats"]),
          tuple(geomapa_datos["lons"]),
          tuple(geomapa_datos["vals"]),
          geomapa_datos["radio"],
      )
    geomapa_datos["rmse"] = rmse_g
    geomapa_datos["mae"] = mae_g

    folium.raster_layers.ImageOverlay(
        image=img_geo,
        bounds=bounds_geo,
        opacity=0.80,
    ).add_to(mapa)

    if len(geomapa_datos["lats"]) <= 600:
      for lat_i, lon_i, val_i in zip(geomapa_datos["lats"], geomapa_datos["lons"], geomapa_datos["vals"]):
        folium.CircleMarker(
            location=[lat_i, lon_i],
            radius=3.2,
            color="#ffffff",
            weight=1.2,
            fill=True,
            fill_color="#1b0e2e",
            fill_opacity=0.55,
            tooltip=f"{geomapa_datos['var']}: {val_i}",
        ).add_to(mapa)

    vals_np = np.array(geomapa_datos["vals"], dtype=float)
    leyenda_geo = (
        geomapa_datos["var"],
        vmin_g,
        (vmin_g + vmax_g) / 2.0,
        vmax_g,
        len(vals_np),
        float(np.mean(vals_np)),
        rmse_g,
        mae_g,
    )

  colores_estado = {
      "Sana": "#1de9b6",
      "Falla": "#ff5252",
      "Resiembra": "#ffab00",
      "Por confirmar": "#00e5ff",
  }

  if sw_puntos and palmas_lote and not geomapa_activo:
    for p in palmas_lote:
      if filtro_linea != "Todas" and f"Línea {p['Linea']}" != filtro_linea:
        continue
      col_p = "#ff1744" if p.get("Caso") else colores_estado.get(p["Estado"], "#1de9b6")
      folium.CircleMarker(
          location=[p["Lat"], p["Lon"]], radius=4.2,
          color="#130921", weight=1, fill=True,
          fill_color=col_p, fill_opacity=0.95,
          popup=f"L{p['Codigo']} · {p['Estado']} {p.get('Caso', '')}",
      ).add_to(mapa)

      if sw_numeros:
        folium.Marker(
            location=[p["Lat"], p["Lon"]],
            icon=folium.DivIcon(
                html=f"<div style='font-size:9px; color:#ffffff; font-weight:bold; text-shadow:1px 1px 2px #000;'>{p['Codigo']}</div>"
            ),
        ).add_to(mapa)

  if st.session_state.punto_pendiente:
    lat_p, lon_p = st.session_state.punto_pendiente
    folium.CircleMarker(
        location=[lat_p, lon_p], radius=9,
        color="#1de9b6", weight=3, fill=True, fill_color="#1de9b6", fill_opacity=0.35,
    ).add_to(mapa)

  res_mapa = st_folium(
      mapa, width=1150, height=500,
      key=f"mapa_{finca_sel}_{lote_sel}_{filtro_mod}_{indice_sat}",
      returned_objects=["last_clicked", "all_drawings"],
  )

  # --- LEYENDA Y MÉTRICAS DE ESCALA GEOFREGALVIS ---
  if leyenda_geo:
    v_nom, v_min, v_mid, v_max, n_pts, v_media, v_rmse, v_mae = leyenda_geo
    st.markdown(
        "<div class='legend-bar'>"
        f"<div>📊 Variable interpolada: <b style='color:#1de9b6;'>{v_nom}</b> ({n_pts:,} puntos) &nbsp;|&nbsp; "
        f"Media: <b>{v_media:.2f}</b> · RMSE: <b>{v_rmse:.2f}</b> · MAE: <b>{v_mae:.2f}</b></div>"
        "<div class='legend-grad'></div>"
        "<div style='display:flex; justify-content:space-between; font-size:11px; color:#cbd5e1;'>"
        f"<span>Mín: <b>{v_min:.2f}</b></span><span>Medio: <b>{v_mid:.2f}</b></span><span>Máx: <b>≥ {v_max:.2f}</b></span>"
        "</div></div>",
        unsafe_allow_html=True,
    )

  # --- PROCESAR POLÍGONOS O LÍNEAS DIBUJADOS EN EL MAPA ---
  dibujos = res_mapa.get("all_drawings") if res_mapa else None
  if dibujos and len(dibujos) > 0:
    ultimo_dibujo = dibujos[-1]
    geom_dib = shape(ultimo_dibujo["geometry"])
    gdf_dib = gpd.GeoDataFrame([{"geometry": geom_dib}], crs="EPSG:4326").to_crs(epsg=3857)
    if geom_dib.geom_type in ["Polygon", "MultiPolygon"]:
      area_ha = round(gdf_dib.geometry.area.iloc[0] / 10000, 3)
      perim_m = round(gdf_dib.geometry.length.iloc[0], 1)
      with st.container():
        c_d1, c_d2, c_d3 = st.columns([1.8, 1.5, 1.2])
        with c_d1:
          st.success(f"📐 Polígono trazado: **{area_ha} ha** · Perímetro: **{perim_m} m**")
        with c_d2:
          nuevo_nom_lote = st.text_input("Nombre del Lote:", value=lote_sel, label_visibility="collapsed")
        with c_d3:
          if st.button("💾 Guardar / Reemplazar Lote", type="primary", use_container_width=True):
            if tiene_kml and not gdf_lotes.empty:
              if nuevo_nom_lote in gdf_lotes["Name"].values:
                gdf_lotes.loc[gdf_lotes["Name"] == nuevo_nom_lote, "geometry"] = geom_dib.buffer(0)
              else:
                nueva_fila = gpd.GeoDataFrame([{"Name": nuevo_nom_lote, "geometry": geom_dib.buffer(0)}], crs="EPSG:4326")
                gdf_lotes = pd.concat([gdf_lotes[["Name", "geometry"]], nueva_fila], ignore_index=True)
              st.session_state.fincas_db[finca_sel] = gdf_a_kml_texto(gdf_lotes, finca_sel)
              guardar_en_nube()
              st.success(f"✅ Lote '{nuevo_nom_lote}' actualizado en {finca_sel}")
              st.rerun()
    elif geom_dib.geom_type in ["LineString", "MultiLineString"]:
      long_m = round(gdf_dib.geometry.length.iloc[0], 2)
      st.info(f"📏 Línea trazada: **{long_m} metros** ({round(long_m / 1000, 3)} km)")

  if res_mapa and res_mapa.get("last_clicked") and not dibujos:
    clic = res_mapa["last_clicked"]
    coord_clic = (round(clic["lat"], 7), round(clic["lng"], 7))
    if coord_clic != st.session_state.ultimo_clic:
      st.session_state.ultimo_clic = coord_clic
      st.session_state.punto_pendiente = coord_clic
      st.rerun()

  # --- BARRA INFERIOR DE CONTEO A PIE ---
  palmas_en_linea = [p for p in palmas_lote if p["Linea"] == st.session_state.linea_actual]
  sig_num = len(palmas_en_linea) + 1
  cod_siguiente = f"L{st.session_state.linea_actual}·{sig_num}"

  st.markdown("<div class='bottom-sheet'>", unsafe_allow_html=True)
  b_col1, b_col2, b_col3, b_col4 = st.columns([1.2, 1.4, 1.2, 1.3])

  with b_col1:
    st.caption(f"🌴 Marcar **{cod_siguiente}**")
    l1, l2, l3 = st.columns([0.8, 1.2, 0.8])
    with l1:
      st.button("➖", on_click=restar_linea, use_container_width=True)
    with l2:
      st.markdown(f"<div class='linea-pill'>L{st.session_state.linea_actual}</div>", unsafe_allow_html=True)
    with l3:
      st.button("➕", on_click=sumar_linea, use_container_width=True)

  with b_col2:
    estado_p = st.radio("Estado:", ["Sana", "Falla", "Resiembra"], horizontal=True)

  with b_col3:
    caso_p = st.selectbox("Novedad:", ["Sin novedad", "PC", "Rata", "Flecha", "Anillo Rojo", "Deficiencia"])

  with b_col4:
    st.write("")
    if st.session_state.punto_pendiente:
      lat_n, lon_n = st.session_state.punto_pendiente
      if st.button(f"✔ Marcar {cod_siguiente}", type="primary", use_container_width=True):
        nov_limpia = "" if caso_p == "Sin novedad" else caso_p
        guardar_palma(
            finca_sel, lote_sel, st.session_state.linea_actual,
            sig_num, estado_p, nov_limpia, lat_n, lon_n,
        )
        st.rerun()
    else:
      st.button(f"👆 Toca el mapa ({cod_siguiente})", disabled=True, use_container_width=True)

  st.markdown("</div>", unsafe_allow_html=True)
