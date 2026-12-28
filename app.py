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
    page_title="AgroPalma Pro",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# --- ESTILO VISUAL OSCURO PREMIUM (ESTILO VITA CAMPO) ---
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
    .nav-crumb span { color: #00e676; }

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

    .bottom-sheet {
        background: #1b0e2e; border: 1.5px solid #2e1a4d; border-radius: 16px;
        padding: 12px 16px; margin-top: 6px;
    }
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

# --- LECTOR Y GENERADOR DE KML BLINDADO (SOPORTA POLÍGONOS Y PUNTOS) ---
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
  gdf["Ha"] = (gdf.to_crs(epsg=3857).geometry.area / 10000).round(2)
  gdf["lat"] = gdf.geometry.centroid.y
  gdf["lon"] = gdf.geometry.centroid.x
  return gdf

# --- CONTEO AUTOMÁTICO DE PALMAS DESDE KML (PUNTOS O MALLA TRESBOLILLO EN POLÍGONO) ---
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

  # Ordenar de Oeste a Este (líneas) y Sur a Norte (palmas)
  gdf_pts["x"] = gdf_pts.geometry.x
  gdf_pts["y"] = gdf_pts.geometry.y
  gdf_pts = gdf_pts.sort_values(by=["x", "y"]).reset_index(drop=True)

  nuevas = []
  linea_idx = 1
  palma_idx = 1
  x_ref = gdf_pts.loc[0, "x"]
  umbral_linea = 0.000045  # ~5 metros en grados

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

def gdf_a_kml_texto(gdf, nombre_doc="Finca"):
  placemarks = []
  for idx, row in gdf.iterrows():
    geom = row.geometry
    if geom is None or geom.is_empty:
      continue
    poly = geom.geoms[0] if geom.geom_type == "MultiPolygon" else geom
    if poly.geom_type != "Polygon":
      continue
    coords_str = " ".join([f"{x},{y},0" for x, y in poly.exterior.coords])
    nombre_lote = str(row.get("Name", f"Lote {idx+1}"))
    placemarks.append(f"""
    <Placemark>
      <name>{nombre_lote}</name>
      <Polygon><outerBoundaryIs><LinearRing><coordinates>{coords_str}</coordinates></LinearRing></outerBoundaryIs></Polygon>
    </Placemark>""")
  return f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://opengis.net">
<Document><name>{nombre_doc}</name>{''.join(placemarks)}</Document>
</kml>"""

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
        [f"{round(((x - minx) / w) * 30 + 4, 1)},{round((1 - (y - miny) / h) * 30 + 4, 1)}" for x, y in coords]
    )
    return f"<svg width='38' height='38' viewBox='0 0 38 38'><polygon points='{pts_svg}' fill='{color}22' stroke='{color}' stroke-width='2.2'/></svg>"
  except Exception:
    return "🌴"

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

@st.cache_data(show_spinner=False)
def obtener_capa_satelital_limpia(bounds_wgs84, geom_wgs84_json, anio):
  host_mpc = "planetarycomputer." + "microsoft.com"
  catalog = pystac_client.Client.open(f"https://{host_mpc}/api/stac/v1", modifier=planetary_computer.sign_inplace)
  rango = (
      f"{(datetime.now() - timedelta(days=150)).strftime('%Y-%m-%d')}/{datetime.now().strftime('%Y-%m-%d')}"
      if anio == "Última limpia" else f"{anio}-01-01/{anio}-12-31"
  )
  items = list(catalog.search(collections=["sentinel-2-l2a"], bbox=bounds_wgs84, datetime=rango, query={"eo:cloud_cover": {"lt": 15}}).items())
  if not items:
    return None, None
  mejor = sorted(items, key=lambda x: x.properties["eo:cloud_cover"])[0]
  gdf_clip = gpd.read_file(geom_wgs84_json)

  def leer(b):
    with rasterio.open(mejor.assets[b].href) as src:
      out, _ = mask(src, gdf_clip.to_crs(src.crs).geometry, crop=True)
      return out[0].astype("float32")

  b8, b4 = leer("B08"), leer("B04")
  denom = b8 + b4
  ndvi = np.where((denom == 0) | (b4 > 1800), np.nan, (b8 - b4) / denom)
  fig, ax = plt.subplots(figsize=(6, 6), dpi=150)
  ax.axis("off")
  ax.imshow(ndvi, cmap="RdYlGn", vmin=0.25, vmax=0.85)
  buf = BytesIO()
  plt.savefig(buf, format="png", bbox_inches="tight", pad_inches=0, transparent=True)
  plt.close(fig)
  return f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('utf-8')}", mejor.datetime.strftime("%d/%m/%Y")

@st.cache_data(show_spinner=False)
def obtener_suelo(lat, lon):
  host_sg = "rest." + "isric.org"
  url = f"https://{host_sg}/soilgrids/v2.0/properties/query?lon={lon}&lat={lat}&property=phh2o&property=clay&property=sand&property=soc&depth=0-30cm&value=mean"
  try:
    layers = requests.get(url, timeout=8).json().get("properties", {}).get("layers", [])
    d = {l["name"]: l["depths"][0]["values"]["mean"] for l in layers if l["depths"][0]["values"]["mean"] is not None}
    return {
        "pH": round(d.get("phh2o", 56) / 10.0, 1),
        "Arcilla": round(d.get("clay", 300) / 10.0, 1),
        "CO": round(d.get("soc", 180) / 10.0, 1),
    }
  except Exception:
    return {"pH": 5.6, "Arcilla": 31.0, "CO": 18.0}

PALETA_FINCAS = ["#1de9b6", "#ffab00", "#00e5ff", "#d500f9", "#76ff03"]

# ==============================================================================
# VISTA 1: FINCAS DE ANDRUX
# ==============================================================================
if st.session_state.vista_app == "Fincas" or (not st.session_state.fincas_db and not st.session_state.palmas_db):
  st.markdown(
      f"""<div class='top-nav'>
      <div class='nav-crumb'>🌴 <span>AgroPalma Campo</span> &nbsp;›&nbsp; Fincas</div>
      <div style='font-size:12px; color:#9e86c9;'>☁️ Sincronizado: {st.session_state.ultima_sync}</div>
      </div>""",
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
            f"""<div class='finca-card' style='border-left: 5px solid {rf["color"]};'>
            <div class='finca-title'>{rf['Finca'].upper()}</div>
            <div class='finca-sub'>{rf['Lotes']} {'lote' if rf['Lotes']==1 else 'lotes'} · {rf['Hectáreas']} ha</div>
            <div class='lote-row'>
              <div>{rf['svg']}</div>
              <div>
                <div style='font-weight:700; font-size:13.5px; color:#fff;'>{rf['primer_lote']}</div>
                <div style='font-size:11.5px; color:#b39ddb;'>{rf['Hectáreas']} ha · {rf['Palmas']:,} palmas</div>
              </div>
            </div>
            </div>""",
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

      MeasureControl(position="topleft", primary_length_unit="meters", secondary_length_unit="kilometers", primary_area_unit="hectares", secondary_area_unit="sqmeters").add_to(mapa_g)

      for gdf_item in todos_gdfs:
        col_poly = gdf_item["Color"].iloc[0]
        folium.GeoJson(
            gdf_item,
            style_function=lambda x, c=col_poly: {"fillColor": c, "color": c, "weight": 2.2, "fillOpacity": 0.22},
        ).add_to(mapa_g)

      for _, rf in df_f.iterrows():
        html_insignia = f"""
        <div style="display:flex; flex-direction:column; align-items:center;">
          <div style="background:#1b0e2e; border:1.5px solid {rf['color']}; border-radius:12px;
                      padding:4px 10px; color:white; font-family:sans-serif; text-align:center;
                      white-space:nowrap; box-shadow:0 4px 12px rgba(0,0,0,0.8);">
            <div style="font-weight:800; font-size:12px;">{rf['Finca']}</div>
            <div style="font-size:10px; color:#cbb6f5;">{rf['Lotes']} {'lote' if rf['Lotes']==1 else 'lotes'} · {rf['Hectáreas']} ha</div>
          </div>
          <div style="width:34px; height:34px; border-radius:50%; background:#1b0e2e; border:2px solid {rf['color']};
                      display:flex; align-items:center; justify-content:center; margin-top:4px; font-size:16px;
                      box-shadow:0 3px 8px rgba(0,0,0,0.8);">🌴</div>
        </div>
        """
        folium.Marker(location=[rf["lat"], rf["lon"]], icon=folium.DivIcon(html=html_insignia)).add_to(mapa_g)

      st_folium(mapa_g, width=1150, height=700, key="mapa_fincas_vista")
    else:
      st.info("👈 Sube tus archivos **.kml** en el panel izquierdo para visualizar tus fincas.")
  st.stop()

# ==============================================================================
# VISTA 2: MAPA OPERATIVO DE LOTE + CONTEO CON KML + EDICIÓN Y MEDICIÓN
# ==============================================================================
fincas_disp = list(st.session_state.fincas_db.keys())
if not fincas_disp and st.session_state.palmas_db:
  fincas_disp = sorted(list(set(p["Finca"] for p in st.session_state.palmas_db)))

col_izq, col_der = st.columns([1.05, 2.95])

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
    var_raw = str(gdf_lote_act.get("VARIEDAD", "")).strip()
    variedad_lote = "Palma" if var_raw in ["", "nan", "None"] else var_raw
    est_raw = str(gdf_lote_act.get("ESTADO", "")).strip()
    estado_labor = "Al día" if est_raw in ["", "nan", "None"] else est_raw
  else:
    geom_lote_act = None
    centro_lote = st.session_state.foco_mapa or ([palmas_lote[0]["Lat"], palmas_lote[0]["Lon"]] if palmas_lote else [8.9, -71.9])
    ha_lote = round(len(palmas_lote) / 143.0, 2)
    variedad_lote, estado_labor = "Palma", "Al día"

  # --- TARJETA CONTEO A PIE ---
  st.markdown(
      f"""<div class='card-conteo'>
      <div class='conteo-header'>
        <span>CONTEO A PIE · {ha_lote} HA ({variedad_lote})</span>
        <span>☁️ {st.session_state.ultima_sync.split(' ')[-1] if st.session_state.ultima_sync else 'Listo'}</span>
      </div>
      <div class='conteo-num'>{len(palmas_lote):,}<span class='conteo-sub'>palmas marcadas</span></div>
      </div>""",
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

  # --- CLIMA Y BALANCE HÍDRICO ---
  host_clima = "api." + "open-meteo.com"
  try:
    rc = requests.get(
        f"https://{host_clima}/v1/forecast?latitude={round(centro_lote[0],5)}&longitude={round(centro_lote[1],5)}&current=temperature_2m&daily=temperature_2m_min,temperature_2m_max,precipitation_sum,et0_fao_evapotranspiration&past_days=15&forecast_days=1&timezone=auto",
        timeout=8,
    ).json()
    t_act = round(rc["current"]["temperature_2m"])
    t_min = round(rc["daily"]["temperature_2m_min"][-1])
    t_max = round(rc["daily"]["temperature_2m_max"][-1])
    lluvia_15 = round(sum(filter(None, rc["daily"]["precipitation_sum"][:-1])), 1)
    et0_15 = round(sum(filter(None, rc["daily"]["et0_fao_evapotranspiration"][:-1])), 1)
    balance_15 = round(lluvia_15 - et0_15, 1)
  except Exception:
    t_act, t_min, t_max, lluvia_15, et0_15, balance_15 = 26, 24, 31, 0.0, 0.0, 0.0

  if balance_15 < -15:
    st.markdown(
        f"""<div class='alert-card'>
        <strong>🔴 Necesita atención &nbsp;·&nbsp; HOY</strong><br>
        Salió más agua de la que llovió ({lluvia_15} mm vs {et0_15} mm):
        <strong>posible estrés hídrico ({balance_15} mm)</strong>.
        </div>""",
        unsafe_allow_html=True,
    )
  else:
    st.markdown(
        f"""<div class='ok-card'>
        <strong>🟢 Balance Hídrico Óptimo &nbsp;·&nbsp; HOY</strong><br>
        Lluvia 15d: {lluvia_15} mm | ET₀: {et0_15} mm (+{balance_15} mm).
        </div>""",
        unsafe_allow_html=True,
    )

  suelo_d = obtener_suelo(round(centro_lote[0], 4), round(centro_lote[1], 4))
  casos_lote = [p for p in palmas_lote if p.get("Caso", "")] + [
      c for c in st.session_state.casos_sanidad if c["Finca"] == finca_sel and c["Lote"] == lote_sel
  ]

  st.markdown(
      f"""<div class='kpi-grid'>
      <div class='kpi-mini'>
        <div class='kpi-label'>🌱 Sanidad</div>
        <div class='kpi-val'>{f"{len(casos_lote)} casos" if casos_lote else "Sin dato"}</div>
      </div>
      <div class='kpi-mini'>
        <div class='kpi-label'>🚜 Labores</div>
        <div class='kpi-val'>{estado_labor[:10]}</div>
      </div>
      <div class='kpi-mini'>
        <div class='kpi-label'>💧 Suelo pH</div>
        <div class='kpi-val'>{suelo_d['pH']} · Arc {suelo_d['Arcilla']}%</div>
      </div>
      </div>""",
      unsafe_allow_html=True,
  )

  # --- PESTAÑAS DE HERRAMIENTAS ---
  filtro_mod = st.radio(
      "Sección", ["Todo", "Contar KML", "Sanidad", "Mapas NDVI"], horizontal=True, label_visibility="collapsed"
  )

  sw_puntos, sw_numeros, filtro_linea, sw_ndvi, anio_ndvi = True, False, "Todas", False, "2025"

  if filtro_mod == "Todo":
    sw_puntos = st.toggle("Mostrar puntos de palmas", value=True)
    sw_numeros = st.toggle("Etiquetas línea·palma", value=False)
    lineas_disp = sorted(list(set(p["Linea"] for p in palmas_lote)))
    filtro_linea = st.selectbox("Filtrar por Línea:", ["Todas"] + [f"Línea {l}" for l in lineas_disp])
  elif filtro_mod == "Contar KML":
    st.markdown("**1. Contar desde KML de puntos (QGIS / DetectorPalmas)**")
    up_pts_kml = st.file_uploader("Subir KML de puntos (.kml)", type=["kml"], key="kml_pts_up")
    filtrar_borde = st.checkbox("Recortar puntos dentro del polígono del lote", value=True)
    if up_pts_kml and st.button("📥 Importar y Contar Palmas KML", type="primary", use_container_width=True):
      txt_pts = up_pts_kml.getvalue().decode("utf-8", errors="ignore")
      geom_filtro = geom_lote_act if (filtrar_borde and geom_lote_act is not None) else None
      nuevas_kml = contar_palmas_desde_kml_puntos(txt_pts, finca_sel, lote_sel, geom_filtro)
      if nuevas_kml:
        st.session_state.palmas_db.extend(nuevas_kml)
        st.success(f"✅ ¡{len(nuevas_kml):,} palmas contadas desde el KML!")
        st.rerun()
      else:
        st.warning("No se encontraron puntos dentro del KML o dentro del polígono.")

    st.divider()
    st.markdown("**2. Conteo automático en polígono KML (Tresbolillo)**")
    if geom_lote_act is not None:
      dist_m = st.number_input("Distancia entre palmas (m):", min_value=6.0, max_value=12.0, value=9.0, step=0.5)
      if st.button("🌴 Generar Conteo Tresbolillo en Lote", use_container_width=True):
        # Reemplaza conteo previo de este lote si se regenera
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
  elif filtro_mod == "Sanidad":
    plaga = st.selectbox("Reportar novedad sanitaria:", ["Pudrición Cogollo (PC)", "Rata (RAT)", "Flecha", "Anillo Rojo"])
    if st.button("+ Registrar Caso en Lote", use_container_width=True):
      st.session_state.casos_sanidad.append({
          "Fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
          "Finca": finca_sel, "Lote": lote_sel, "Evento": plaga,
      })
      st.success(f"Registrado: {plaga}")
  elif filtro_mod == "Mapas NDVI":
    sw_ndvi = st.toggle("Activar Verdor Sentinel-2 (NDVI)", value=True)
    anio_ndvi = st.selectbox("Periodo Satélite:", ["2025", "2024", "Última limpia"])

with col_der:
  st.markdown(
      f"""<div class='top-nav'>
      <div class='nav-crumb'>🌴 Fincas &nbsp;›&nbsp; {finca_sel} &nbsp;›&nbsp; <span>{lote_sel}</span></div>
      <div style='font-size:12px; color:#e0d4fc;'>🌡️ <b>{t_act}°C</b> ({t_min}°–{t_max}°) &nbsp;|&nbsp; 💧 {lluvia_15} mm</div>
      </div>""",
      unsafe_allow_html=True,
  )

  mapa = folium.Map(location=centro_lote, zoom_start=17, max_zoom=21)
  host_g = "mt1." + "google.com"
  folium.TileLayer(
      tiles=f"https://{host_g}/vt/lyrs=s&x={{x}}&y={{y}}&z={{z}}",
      attr="Google Satellite", max_zoom=21,
  ).add_to(mapa)

  LocateControl(auto_start=False, position="topleft").add_to(mapa)

  # --- HERRAMIENTA DE MEDICIÓN DE DISTANCIAS Y ÁREAS ---
  MeasureControl(
      position="topleft",
      primary_length_unit="meters",
      secondary_length_unit="kilometers",
      primary_area_unit="hectares",
      secondary_area_unit="sqmeters",
  ).add_to(mapa)

  # --- HERRAMIENTA DE DIBUJO Y EDICIÓN DE POLÍGONOS Y LÍNEAS ---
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
        gdf_lotes,
        style_function=lambda feat: {
            "fillColor": "#1de9b6" if feat["properties"]["Name"] == lote_sel else "#00e5ff",
            "color": "#1de9b6" if feat["properties"]["Name"] == lote_sel else "#7c4dff",
            "weight": 3 if feat["properties"]["Name"] == lote_sel else 1.5,
            "fillOpacity": 0.10 if feat["properties"]["Name"] == lote_sel else 0.04,
        },
        tooltip=folium.GeoJsonTooltip(fields=["Name", "Ha"], aliases=["Lote:", "Área (ha):"]),
    ).add_to(mapa)

    if sw_ndvi:
      gdf_sel = gdf_lotes[gdf_lotes["Name"] == lote_sel]
      with st.spinner("Cargando Sentinel-2 NDVI..."):
        img_ndvi, fecha_ndvi = obtener_capa_satelital_limpia(
            tuple(gdf_sel.total_bounds), gdf_sel.to_json(), anio_ndvi
        )
      if img_ndvi:
        b = gdf_sel.total_bounds
        folium.raster_layers.ImageOverlay(
            image=img_ndvi, bounds=[[b[1], b[0]], [b[3], b[2]]], opacity=0.65
        ).add_to(mapa)
        st.caption(f"🛰️ Imagen Sentinel-2 sin nubes del **{fecha_ndvi}**")

  colores_estado = {
      "Sana": "#1de9b6",
      "Falla": "#ff5252",
      "Resiembra": "#ffab00",
      "Por confirmar": "#00e5ff",
  }

  if sw_puntos and palmas_lote:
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
      mapa, width=1150, height=520,
      key=f"mapa_{finca_sel}_{lote_sel}",
      returned_objects=["last_clicked", "all_drawings"],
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
  cod_siguiente
