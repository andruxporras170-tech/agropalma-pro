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
