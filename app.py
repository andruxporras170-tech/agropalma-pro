import base64
from datetime import datetime, timedelta
from io import BytesIO
import json
import xml.etree.ElementTree as ET
import folium
from folium.plugins import LocateControl
import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import planetary_computer
import pystac_client
import rasterio
from rasterio.mask import mask
import requests
from shapely.geometry import Point, Polygon
import streamlit as st
from streamlit_folium import st_folium

st.set_page_config(
    page_title="AgroPalma Pro v11.0",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# --- ESTILO VISUAL OSCURO MÓVIL ---
st.markdown(
    """
<style>
    .stApp { background-color: #13091f; color: #ffffff; }
    header[data-testid="stHeader"] { background: transparent; }
    .pill-badge {
        background: #1f1135; border: 1.5px solid #7c4dff; border-radius: 18px;
        padding: 6px 14px; font-size: 15px; font-weight: bold; color: #ffffff;
        display: inline-block; margin-bottom: 6px;
    }
    .sync-ok {
        background: #112921; border: 1px solid #00e676; border-radius: 10px;
        padding: 4px 12px; font-size: 12px; color: #b9f6ca; display: inline-block;
    }
    .alert-card {
        background: #2b1224; border: 1.5px solid #ff5252; border-radius: 14px;
        padding: 12px 16px; margin: 10px 0; color: #ffcdd2;
    }
    .ok-card {
        background: #112921; border: 1.5px solid #00e676; border-radius: 14px;
        padding: 12px 16px; margin: 10px 0; color: #b9f6ca;
    }
    .bottom-sheet {
        background: #1b0e2e; border: 2px solid #00e676; border-radius: 20px;
        padding: 16px; margin-top: 8px; box-shadow: 0 -4px 20px rgba(0,230,118,0.25);
    }
    .linea-box {
        background: #281642; border-radius: 12px; padding: 8px;
        text-align: center; font-weight: bold; font-size: 18px; color: #ffffff;
    }
    div[data-testid="stMetric"] {
        background: #1c0f2e; border: 1px solid #311b52;
        padding: 8px 12px; border-radius: 12px;
    }
</style>
""",
    unsafe_allow_html=True,
)

# --- CONEXIÓN A NUBE GITHUB (SINCRONIZACIÓN PC <-> TELÉFONO) ---
GH_TOKEN = st.secrets.get("GITHUB_TOKEN", "")
GH_REPO = st.secrets.get("GITHUB_REPO", "andruxporras170-tech/agropalma-pro")
ARCHIVO_NUBE = "base_datos_agropalma.json"

def cargar_desde_nube():
  if not GH_TOKEN:
    return None
url = (
    "https://api."
    + "github.com"
    + "/repos/"
    + f"{GH_REPO}/contents/{ARCHIVO_NUBE}"
)
  headers = {"Authorization": f"token {GH_TOKEN}"}
  try:
    r = requests.get(url, headers=headers, timeout=12)
    if r.status_code == 200:
      contenido_b64 = r.json()["content"]
      return json.loads(base64.b64decode(contenido_b64).decode("utf-8"))
  except Exception:
    pass
  return None

def guardar_en_nube():
  if not GH_TOKEN:
    st.error("⚠️ Configura GITHUB_TOKEN en Settings > Secrets de Streamlit.")
    return False
url = (
    "https://api."
    + "github.com"
    + "/repos/"
    + f"{GH_REPO}/contents/{ARCHIVO_NUBE}"
)
  headers = {
      "Authorization": f"token {GH_TOKEN}",
      "Accept": "application/vnd.github.v3+json",
  }
  sha = None
  r_get = requests.get(url, headers=headers, timeout=10)
  if r_get.status_code == 200:
    sha = r_get.json().get("sha")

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

  r_put = requests.put(url, headers=headers, json=body, timeout=20)
  return r_put.status_code in [200, 201]

# --- LECTOR UNIVERSAL DE KML ---
def leer_kml_completo(kml_texto):
  root = ET.fromstring(kml_texto)
  filas = []
  for pm in root.iter():
    if pm.tag.endswith("Placemark"):
      nombre = "Lote"
      meta = {}
      pts = []
      for elem in pm.iter():
        tag = elem.tag.split("}")[-1]
        if tag == "name" and elem.text and nombre == "Lote":
          nombre = elem.text.strip().replace("\u200b", "")
        elif tag == "SimpleData":
          k = elem.attrib.get("name", "")
          v = elem.text.strip() if elem.text else ""
          meta[k] = v
        elif tag == "coordinates" and elem.text and not pts:
          for token in elem.text.strip().split():
            partes = token.split(",")
            if len(partes) >= 2:
              pts.append((float(partes[0]), float(partes[1])))
      if len(pts) >= 3:
        meta["Name"] = nombre
        meta["geometry"] = Polygon(pts)
        filas.append(meta)

  gdf = gpd.GeoDataFrame(filas, crs="EPSG:4326")
  gdf["Ha"] = (gdf.to_crs(epsg=3857).geometry.area / 10000).round(2)
  gdf["lat"] = gdf.geometry.centroid.y
  gdf["lon"] = gdf.geometry.centroid.x
  return gdf

# --- IMPORTADOR NATIVO DE CSV DE VITAIA / VITA CAMPO ---
def importar_csv_vitaia(df_csv, incluir_quitadas=False):
  nuevas_palmas = []
  nuevos_casos = []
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

# --- EXPORTADORES MULTI-APLICACIÓN (INCLUYE FORMATO VITAIA CSV) ---
def exportar_formato_vitaia(df_puntos):
  filas_v = []
  for idx, r in df_puntos.iterrows():
    est = r["Estado"]
    cod_v = (
        "SANA"
        if est == "Sana"
        else ("FALLA" if est == "Falla" else ("RESI" if est == "Resiembra" else "CONF"))
    )
    caso_v = r.get("Caso", "")
    filas_v.append({
        "longitude": r["Lon"],
        "latitude": r["Lat"],
        "id": idx + 1,
        "linea": r["Linea"],
        "palma": r["Numero"],
        "codigo": cod_v,
        "estado": est,
        "cuenta_labor": "No" if est in ["Falla", "Por confirmar"] else "Sí",
        "origen": r.get("Origen", "Agregada"),
        "revision": "Con novedad" if caso_v else "Sin revisar",
        "caso": caso_v,
        "seguimiento": "Abierto" if caso_v else "",
        "ultima_revision": r["Fecha"],
        "inventario": "",
        "finca": r["Finca"],
        "lote": r["Lote"],
    })
  return pd.DataFrame(filas_v).to_csv(index=False)

def exportar_a_kml(df_puntos, nombre_finca):
  placemarks = []
  for _, r in df_puntos.iterrows():
    placemarks.append(f"""
    <Placemark>
      <name>L{r['Codigo']} ({r['Estado']})</name>
      <description>Finca: {r['Finca']} | Lote: {r['Lote']} | Línea: {r['Linea']} | Palma: {r['Numero']} | Estado: {r['Estado']} | Caso: {r.get('Caso', '')}</description>
      <Point><coordinates>{r['Lon']},{r['Lat']},0</coordinates></Point>
    </Placemark>""")
  return f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://opengis.net">
<Document><name>Censo_{nombre_finca}</name>{''.join(placemarks)}</Document>
</kml>"""

def exportar_a_gpx(df_puntos, nombre_finca):
  wpts = []
  for _, r in df_puntos.iterrows():
    wpts.append(f"""
  <wpt lat="{r['Lat']}" lon="{r['Lon']}">
    <name>L{r['Codigo']}_{r['Estado']}</name>
    <desc>Finca {r['Finca']} - Lote {r['Lote']} ({r['Fecha']})</desc>
  </wpt>""")
  return f"""<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" creator="AgroPalma Pro"><metadata><name>Censo_{nombre_finca}</name></metadata>{''.join(wpts)}</gpx>"""

def exportar_a_geojson(df_puntos):
  gdf_out = gpd.GeoDataFrame(
      df_puntos,
      geometry=[Point(xy) for xy in zip(df_puntos["Lon"], df_puntos["Lat"])],
      crs="EPSG:4326",
  )
  return gdf_out.to_json()

# --- CARGA AUTOMÁTICA DESDE LA NUBE AL ABRIR PC O TELÉFONO ---
if "nube_cargada" not in st.session_state:
  datos_nube = cargar_desde_nube()
  if datos_nube:
    st.session_state.fincas_db = datos_nube.get("fincas_db", {})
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

if "tracks_gpx" not in st.session_state:
  st.session_state.tracks_gpx = []
if "punto_pendiente" not in st.session_state:
  st.session_state.punto_pendiente = None
if "ultimo_clic" not in st.session_state:
  st.session_state.ultimo_clic = None
if "foco_mapa" not in st.session_state:
  st.session_state.foco_mapa = None
if "lote_previo" not in st.session_state:
  st.session_state.lote_previo = None
if "densidad" not in st.session_state:
  st.session_state.densidad = 143

def restar_linea():
  if st.session_state.linea_actual > 1:
    st.session_state.linea_actual -= 1

def sumar_linea():
  st.session_state.linea_actual += 1

def cancelar_marca():
  st.session_state.punto_pendiente = None

def guardar_palma(finca, lote, linea, num, estado, caso, lat, lon):
  st.session_state.palmas_db.append({
      "Codigo": f"{linea}·{num}",
      "Finca": finca,
      "Lote": lote,
      "Linea": linea,
      "Numero": str(num),
      "Estado": estado,
      "Caso": caso,
      "Origen": "Agregada",
      "Lat": round(lat, 7),
      "Lon": round(lon, 7),
      "Fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
  })
  st.session_state.foco_mapa = [lat, lon]
  st.session_state.punto_pendiente = None

@st.cache_data(show_spinner=False)
def obtener_capa_satelital_limpia(bounds_wgs84, geom_wgs84_json, anio):
  host_mpc = "planetarycomputer." + "microsoft.com"
  catalog = pystac_client.Client.open(
      f"https://{host_mpc}/api/stac/v1",
      modifier=planetary_computer.sign_inplace,
  )
  rango = (
      f"{(datetime.now() - timedelta(days=150)).strftime('%Y-%m-%d')}/{datetime.now().strftime('%Y-%m-%d')}"
      if anio == "Última limpia"
      else f"{anio}-01-01/{anio}-12-31"
  )
  search = catalog.search(
      collections=["sentinel-2-l2a"],
      bbox=bounds_wgs84,
      datetime=rango,
      query={"eo:cloud_cover": {"lt": 15}},
  )
  items = list(search.items())
  if not items:
    return None, None
  mejor = sorted(items, key=lambda x: x.properties["eo:cloud_cover"])[0]
  gdf_clip = gpd.read_file(geom_wgs84_json)

  def leer(b):
    with rasterio.open(mejor.assets[b].href) as src:
      out, _ = mask(src, gdf_clip.to_crs(src.crs).geometry, crop=True)
      return out[0].astype("float32")

  b8, b4 = leer("B08"), leer("B04")
  mascara_nube = b4 > 1800
  denom = b8 + b4
  ndvi = np.where((denom == 0) | mascara_nube, np.nan, (b8 - b4) / denom)
  fig, ax = plt.subplots(figsize=(6, 6), dpi=150)
  ax.axis("off")
  ax.imshow(ndvi, cmap="RdYlGn", vmin=0.25, vmax=0.85)
  buf = BytesIO()
  plt.savefig(
      buf, format="png", bbox_inches="tight", pad_inches=0, transparent=True
  )
  plt.close(fig)
  return (
      f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('utf-8')}",
      mejor.datetime.strftime("%d/%m/%Y"),
  )

@st.cache_data(show_spinner=False)
def obtener_suelo(lat, lon):
  host_sg = "rest." + "isric.org"
  url = (
      f"https://{host_sg}/soilgrids/v2.0/properties/query"
      f"?lon={lon}&lat={lat}&property=phh2o&property=clay&property=sand&property=soc"
      "&depth=0-30cm&value=mean"
  )
  try:
    r = requests.get(url, timeout=8).json()
    layers = r.get("properties", {}).get("layers", [])
    d = {
        l["name"]: l["depths"][0]["values"]["mean"]
        for l in layers
        if l["depths"][0]["values"]["mean"] is not None
    }
    return {
        "pH": round(d.get("phh2o", 56) / 10.0, 1),
        "Arcilla": round(d.get("clay", 300) / 10.0, 1),
        "Arena": round(d.get("sand", 400) / 10.0, 1),
        "CO": round(d.get("soc", 180) / 10.0, 1),
    }
  except Exception:
    return {"pH": 5.6, "Arcilla": 31.0, "Arena": 39.0, "CO": 18.0}

# --- BARRA SUPERIOR DE SINCRONIZACIÓN Y NAVEGACIÓN ---
c_nav, c_sync = st.columns([2.5, 1])
with c_nav:
  nav = st.radio(
      "Navegación",
      ["🗺️ Mapa", "🏡 Fincas", "🎛️ Módulos", "📋 Guardar / Exportar"],
      horizontal=True,
      label_visibility="collapsed",
  )
with c_sync:
  if st.button("☁️ Guardar en Nube", use_container_width=True):
    with st.spinner("Sincronizando PC ↔️ Teléfono..."):
      if guardar_en_nube():
        st.session_state.ultima_sync = datetime.now().strftime("%d/%m %H:%M")
        st.toast("✅ ¡Sincronizado en la nube! Ya está visible en tu teléfono.")

# ==============================================================================
# 1. PANTALLA FINCAS (IMPORTAR KML + IMPORTAR CSV DE VITAIA)
# ==============================================================================
if nav == "🏡 Fincas":
  st.markdown("### 🌴 Fincas y Censos Sincronizados")
  st.markdown(
      f"<div class='sync-ok'>☁️ Última sincronización: {st.session_state.ultima_sync} | Palmas en memoria: {len(st.session_state.palmas_db):,}</div>",
      unsafe_allow_html=True,
  )

  tab_k, tab_v = st.tabs([
      "1️⃣ Cargar Polígonos de Lotes (.kml)",
      "2️⃣ Importar Palmas desde VitaIA (.csv)",
  ])

  with tab_k:
    archivos_kml = st.file_uploader(
        "Sube tus archivos .kml (ej. DELIRIO LOTES.kml, TRINIDAD LOTES.kml):",
        accept_multiple_files=True,
    )
    if archivos_kml:
      for f in archivos_kml:
        nom = (
            f.name.replace(".kml", "")
            .replace(".KML", "")
            .replace("LOTES", "")
            .strip()
        )
        st.session_state.fincas_db[nom] = f.getvalue().decode(
            "utf-8", errors="ignore"
        )
      with st.spinner("Guardando KML en la nube..."):
        if guardar_en_nube():
          st.success(
              f"✅ {len(archivos_kml)} finca(s) guardada(s) en la nube y listas"
              " en tu teléfono."
          )

  with tab_v:
    st.info(
        "💡 Sube aquí el archivo .csv exportado de *VitaIA / Vita Campo*"
        " (con columnas `longitude, latitude, linea, palma, estado, finca,"
        " lote`). Se filtran automáticamente las palmas marcadas como"
        " Quitada."
    )
    up_vita = st.file_uploader(
        "Seleccionar CSV de palmas VitaIA:", accept_multiple_files=True
    )
    incluir_q = st.checkbox("Incluir puntos marcados como 'Quitada'", value=False)
    if up_vita and st.button("📥 Importar Palmas y Sincronizar en Nube", type="primary"):
      total_importadas = 0
      for fv in up_vita:
        df_v = pd.read_csv(fv)
        p_nuevas, c_nuevos = importar_csv_vitaia(df_v, incluir_quitadas=incluir_q)
        st.session_state.palmas_db.extend(p_nuevas)
        st.session_state.casos_sanidad.extend(c_nuevos)
        total_importadas += len(p_nuevas)
      with st.spinner("Guardando inventario de palmas en la nube..."):
        guardar_en_nube()
      st.success(
          f"✅ ¡{total_importadas:,} palmas importadas y sincronizadas! Ve a"
          " *🗺️ Mapa* para verlas."
      )

  if st.session_state.fincas_db:
    resumen_fincas = []
    todos_gdfs = []
    for nom, kml_str in st.session_state.fincas_db.items():
      gdf_f = leer_kml_completo(kml_str)
      if not gdf_f.empty:
        gdf_f["Finca"] = nom
        todos_gdfs.append(gdf_f)
        resumen_fincas.append({
            "Finca": nom,
            "Lotes": len(gdf_f),
            "Hectáreas": round(gdf_f["Ha"].sum(), 1),
            "lat": gdf_f["lat"].mean(),
            "lon": gdf_f["lon"].mean(),
        })

    if resumen_fincas:
      df_fincas = pd.DataFrame(resumen_fincas)
      mapa_f = folium.Map(
          location=[df_fincas["lat"].mean(), df_fincas["lon"].mean()],
          zoom_start=13,
      )
      host_g = "mt1." + "google.com"
      folium.TileLayer(
          tiles=f"https://{host_g}/vt/lyrs=s&x={{x}}&y={{y}}&z={{z}}",
          attr="Google",
      ).add_to(mapa_f)

      for gdf_item in todos_gdfs:
        folium.GeoJson(
            gdf_item,
            style_function=lambda x: {
                "fillColor": "#00e5ff",
                "color": "#00e676",
                "weight": 2,
                "fillOpacity": 0.2,
            },
        ).add_to(mapa_f)

      for _, rf in df_fincas.iterrows():
        html_tag = f"""
        <div style="background:#1b0e2e; border:1.5px solid #7c4dff; border-radius:12px;
                    padding:4px 10px; color:white; font-family:sans-serif; text-align:center;
                    width:140px; box-shadow:0 2px 8px rgba(0,0,0,0.6);">
          <div style="font-weight:bold; font-size:13px;">{rf['Finca']}</div>
          <div style="font-size:11px; color:#b388ff;">{rf['Lotes']} lotes · {rf['Hectáreas']} ha</div>
        </div>
        """
        folium.Marker(
            location=[rf["lat"], rf["lon"]], icon=folium.DivIcon(html=html_tag)
        ).add_to(mapa_f)

      st_folium(mapa_f, width=1000, height=360, key="mapa_fincas_general")
      k1, k2, k3 = st.columns(3)
      k1.metric("Fincas en Nube", f"{len(df_fincas)}")
      k2.metric("Total Lotes", f"{df_fincas['Lotes'].sum()}")
      k3.metric("Superficie Total", f"{df_fincas['Hectáreas'].sum():.1f} ha")
  else:
    st.info(
        "👆 Sube tu archivo *.kml* de lotes (y opcionalmente tu *.csv* de"
        " VitaIA) para guardarlos en la nube."
    )
  st.stop()

# Validar que existan fincas o palmas cargadas
fincas_disponibles = list(st.session_state.fincas_db.keys())
if not fincas_disponibles and st.session_state.palmas_db:
  fincas_disponibles = sorted(
      list(set(p["Finca"] for p in st.session_state.palmas_db))
  )

if not fincas_disponibles:
  st.warning(
      "👈 Ve a *🏡 Fincas, sube tu *.kml** (o tu *.csv* de VitaIA) una"
      " vez y quedará guardado para siempre en tu teléfono y computadora."
  )
  st.stop()

# --- SELECTORES SUPERIORES ---
c_top1, c_top2, c_top3 = st.columns([1.2, 1.2, 1])
with c_top1:
  finca_sel = st.selectbox("🌴 Finca:", fincas_disponibles)

tiene_kml = finca_sel in st.session_state.fincas_db
if tiene_kml:
  gdf_lotes = leer_kml_completo(st.session_state.fincas_db[finca_sel])
  lista_lotes = gdf_lotes["Name"].tolist()
else:
  gdf_lotes = gpd.GeoDataFrame()
  lista_lotes = sorted(
      list(
          set(
              p["Lote"]
              for p in st.session_state.palmas_db
              if p["Finca"] == finca_sel
          )
      )
  )

with c_top2:
  lote_sel = st.selectbox("📍 Lote:", lista_lotes)

# Filtrar palmas del lote activo (coincidencia flexible ej. "11A" o "Lote 11A")
palmas_lote = [
    p
    for p in st.session_state.palmas_db
    if p["Finca"].upper() == finca_sel.upper()
    and (
        p["Lote"].upper() == lote_sel.upper()
        or p["Lote"].upper().replace("LOTE ", "")
        == lote_sel.upper().replace("LOTE ", "")
    )
]

if st.session_state.lote_previo != f"{finca_sel}_{lote_sel}":
  st.session_state.lote_previo = f"{finca_sel}_{lote_sel}"
  if tiene_kml:
    fila_l = gdf_lotes[gdf_lotes["Name"] == lote_sel].iloc[0]
    st.session_state.foco_mapa = [fila_l["lat"], fila_l["lon"]]
  elif palmas_lote:
    st.session_state.foco_mapa = [
        np.mean([p["Lat"] for p in palmas_lote]),
        np.mean([p["Lon"] for p in palmas_lote]),
    ]
  st.session_state.punto_pendiente = None

if tiene_kml:
  gdf_lote_act = gdf_lotes[gdf_lotes["Name"] == lote_sel].iloc[0]
  centro_lote = st.session_state.foco_mapa or [
      gdf_lote_act["lat"],
      gdf_lote_act["lon"],
  ]
  ha_lote = gdf_lote_act["Ha"]
  variedad_lote = gdf_lote_act.get("VARIEDAD", "--")
  siembra_lote = gdf_lote_act.get("SIEMBRA", "--")
  palmas_kml_tt = gdf_lote_act.get("PALMAS TT", "--")
  estado_labor_lote = gdf_lote_act.get("ESTADO", "Al día")
else:
  centro_lote = st.session_state.foco_mapa or [
      palmas_lote[0]["Lat"],
      palmas_lote[0]["Lon"],
  ]
  ha_lote = round(len(palmas_lote) / 143.0, 2)
  variedad_lote, siembra_lote, palmas_kml_tt, estado_labor_lote = (
      "--",
      "--",
      len(palmas_lote),
      "Al día",
  )

with c_top3:
  st.markdown(
      f"<div class='pill-badge'>🌴 {len(palmas_lote):,} palmas</div>",
      unsafe_allow_html=True,
  )

# Clima del lote activo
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
  et0_15 = round(
      sum(filter(None, rc["daily"]["et0_fao_evapotranspiration"][:-1])), 1
  )
  balance_15 = round(lluvia_15 - et0_15, 1)
except Exception:
  t_act, t_min, t_max, lluvia_15, et0_15, balance_15 = 27, 24, 32, 0.0, 0.0, 0.0

# ==============================================================================
# 2. PANTALLA MAPA (CON PALMAS IMPORTADAS DE VITAIA + ETIQUETAS 25·21)
# ==============================================================================
if nav == "🗺️ Mapa":
  b1, b2, b3 = st.columns([1.3, 1.2, 1])
  with b1:
    with st.popover("🗂️ Capas y Filtros de Línea", use_container_width=True):
      st.markdown("*PALMAS*")
      sw_puntos = st.toggle("Puntos de palmas", value=True)
      sw_numeros = st.toggle(
          "Números de línea y palma (ej. 25·21)", value=False
      )
      lineas_disp = sorted(list(set(p["Linea"] for p in palmas_lote)))
      filtro_linea = st.selectbox(
          "Filtrar por Línea (recomendado para etiquetas):",
          ["Todas"] + [f"Línea {l}" for l in lineas_disp],
      )
      st.divider()
      st.markdown("*TRACKS Y VIGOR*")
      sw_tracks = st.toggle("Tus tracks (GPX)", value=True)
      sw_ndvi = st.toggle("Verdor satélite (NDVI)", value=False)
      anio_ndvi = st.selectbox("Año NDVI:", ["2025", "2024", "Última limpia"])
  with b2:
    with st.popover("ℹ️ Ficha del Lote", use_container_width=True):
      st.write(f"*Lote:* {lote_sel} ({ha_lote} Ha)")
      st.write(f"*Variedad:* {variedad_lote} | *Siembra:* {siembra_lote}")
      st.write(
          f"*Palmas activas:* {len(palmas_lote):,} | *Fallas:*"
          f" {len([p for p in palmas_lote if p['Estado'] == 'Falla'])}"
      )
      up_t = st.file_uploader("Subir Track A-GPS (.gpx)")
      if up_t:
        st.session_state.tracks_gpx.append((up_t.name, up_t.getvalue()))
        st.success("Track agregado.")
  with b3:
    st.caption(f"💧 *{t_act}°* ({t_min}-{t_max}°) | Bal: *{balance_15} mm*")

  mapa = folium.Map(location=centro_lote, zoom_start=19, max_zoom=22)
  host_g = "mt1." + "google.com"
  folium.TileLayer(
      tiles=f"https://{host_g}/vt/lyrs=s&x={{x}}&y={{y}}&z={{z}}",
      attr="Google Satellite",
      max_zoom=22,
  ).add_to(mapa)

  LocateControl(auto_start=False, strings={"title": "GPS"}).add_to(mapa)

  if sw_ndvi and tiene_kml:
    bounds = tuple(gdf_lotes.total_bounds)
    img_ndvi, _ = obtener_capa_satelital_limpia(
        bounds, gdf_lotes[["geometry"]].to_json(), anio_ndvi
    )
    if img_ndvi:
      folium.raster_layers.ImageOverlay(
          image=img_ndvi,
          bounds=[[bounds[1], bounds[0]], [bounds[3], bounds[2]]],
          opacity=0.6,
      ).add_to(mapa)

  if tiene_kml:
    for _, row in gdf_lotes.iterrows():
      es_act = row["Name"] == lote_sel
      folium.GeoJson(
          row.geometry,
          style_function=lambda x, s=es_act: {
              "fillColor": "none",
              "color": "#00e676" if s else "#69f0ae",
              "weight": 3 if s else 1.5,
          },
      ).add_to(mapa)

  if sw_tracks and st.session_state.tracks_gpx:
    for _, b_t in st.session_state.tracks_gpx:
      gt = gpd.read_file(BytesIO(b_t), layer="tracks").to_crs(epsg=4326)
      folium.GeoJson(
          gt, style_function=lambda x: {"color": "#7c4dff", "weight": 3}
      ).add_to(mapa)

  # Dibujar palmas (filtradas por línea si el usuario lo eligió)
  if sw_puntos:
    palmas_mostrar = palmas_lote
    if filtro_linea != "Todas":
      num_l_filtro = int(filtro_linea.replace("Línea ", ""))
      palmas_mostrar = [p for p in palmas_lote if p["Linea"] == num_l_filtro]

    # Mostrar etiquetas si están activadas y hay <= 350 puntos en pantalla para fluidez móvil
    dibujar_etiquetas = sw_numeros and len(palmas_mostrar) <= 350

    for p in palmas_mostrar:
      est = p["Estado"]
      caso_p = p.get("Caso", "")
      if caso_p:
        col_p = "#ff9100"  # Naranja si tiene caso sanitario (ej. RAT)
      elif est == "Sana":
        col_p = "#00e676"
      elif est in ["Resiembra", "Por confirmar"]:
        col_p = "#ffea00"
      else:
        col_p = "#ff1744"

      folium.CircleMarker(
          location=[p["Lat"], p["Lon"]],
          radius=7 if len(palmas_mostrar) > 300 else 10,
          color=col_p,
          weight=2,
          fill=True,
          fill_color=col_p,
          fill_opacity=0.35,
          tooltip=(
              f"L{p['Codigo']} · {est}"
              + (f" · Caso: {caso_p}" if caso_p else "")
          ),
      ).add_to(mapa)

      if dibujar_etiquetas:
        folium.Marker(
            location=[p["Lat"], p["Lon"]],
            icon=folium.DivIcon(
                html=f"""<div style="font-size:10px; font-weight:bold; color:#ffffff;
                text-shadow: 1px 1px 2px #000, -1px -1px 2px #000; margin-top:10px;
                margin-left:-12px;">{p['Codigo']}</div>"""
            ),
        ).add_to(mapa)

  if st.session_state.punto_pendiente is not None:
    pp = st.session_state.punto_pendiente
    folium.CircleMarker(
        location=[pp["lat"], pp["lng"]],
        radius=12,
        color="#00e676",
        weight=3,
        dash_array="4, 4",
        fill=True,
        fill_color="#00e676",
        fill_opacity=0.35,
    ).add_to(mapa)

  salida = st_folium(
      mapa,
      width=950,
      height=440,
      key=f"visor_{finca_sel}_{lote_sel}",
      returned_objects=["last_clicked"],
  )

  if salida and salida.get("last_clicked"):
    clic = salida["last_clicked"]
    if clic != st.session_state.ultimo_clic:
      st.session_state.ultimo_clic = clic
      st.session_state.punto_pendiente = clic
      st.session_state.foco_mapa = [clic["lat"], clic["lng"]]
      st.rerun()

  # --- TARJETA INFERIOR: MARCAR PALMA AQUÍ ---
  if st.session_state.punto_pendiente is not None:
    lin = st.session_state.linea_actual
    en_lin = [p for p in palmas_lote if p["Linea"] == lin]
    num_sig = len(en_lin) + 1
    cod_nuevo = f"{lin}·{num_sig}"
    txt_prev = f", después de L{lin}·{num_sig - 1}" if num_sig > 1 else ""

    st.markdown("<div class='bottom-sheet'>", unsafe_allow_html=True)
    st.markdown("#### 🎯 Marcar palma aquí")
    st.caption(f"Queda como *L{cod_nuevo}*{txt_prev}")

    cl1, cl2, cl3 = st.columns([1, 2, 1])
    with cl1:
      st.button("➖", on_click=restar_linea, use_container_width=True)
    with cl2:
      st.markdown(
          f"<div class='linea-box'>LÍNEA {st.session_state.linea_actual}</div>",
          unsafe_allow_html=True,
      )
    with cl3:
      st.button("➕", on_click=sumar_linea, use_container_width=True)

    c_e1, c_e2 = st.columns([1.5, 1])
    with c_e1:
      estado_sel = st.radio(
          "Estado",
          ["Sana", "Resiembra", "Falla", "Por confirmar"],
          horizontal=True,
          label_visibility="collapsed",
          key="radio_estado_palma",
      )
    with c_e2:
      caso_sel = st.selectbox(
          "Novedad / Caso:",
          ["", "RAT", "PC", "FLECHA", "ANILLO ROJO"],
          label_visibility="collapsed",
      )

    cb1, cb2 = st.columns([1, 1.6])
    with cb1:
      st.button("Cancelar", on_click=cancelar_marca, use_container_width=True)
    with cb2:
      st.button(
          f"Marcar L{cod_nuevo}",
          type="primary",
          on_click=guardar_palma,
          args=(
              finca_sel,
              lote_sel,
              lin,
              num_sig,
              estado_sel,
              caso_sel,
              st.session_state.punto_pendiente["lat"],
              st.session_state.punto_pendiente["lng"],
          ),
          use_container_width=True,
      )
    st.markdown("</div>", unsafe_allow_html=True)
  else:
    st.caption(
        "👆 Toca sobre cualquier copa de palma en el mapa para agregar o marcar"
        " una novedad."
    )

# ==============================================================================
# 3. PANTALLA MÓDULOS
# ==============================================================================
elif nav == "🎛️ Módulos":
  total_p = len(palmas_lote)
  fallas_p = len([p for p in palmas_lote if p["Estado"] == "Falla"])
  pct_pob = round(((total_p - fallas_p) / total_p) * 100) if total_p > 0 else 100

  c_m1, c_m2, c_m3 = st.columns([1.8, 1, 1])
  c_m1.metric(f"Palmas · {ha_lote} ha ({variedad_lote})", f"{total_p:,}")
  c_m2.metric("Fallas", f"{fallas_p}")
  c_m3.metric("Población", f"{pct_pob}%")

  if balance_15 < -15:
    st.markdown(
        f"""<div class='alert-card'>
        <strong>🔴 Necesita atención — HOY</strong><br>
        Salió mucha más agua de la que llovió ({lluvia_15} mm lluvia vs {et0_15} mm ET₀):
        <strong>posible estrés hídrico ({balance_15} mm)</strong>.
        </div>""",
        unsafe_allow_html=True,
    )
  else:
    st.markdown(
        f"""<div class='ok-card'>
        <strong>🟢 Balance Hídrico Óptimo — HOY</strong><br>
        Lluvia acumulada 15d: {lluvia_15} mm | ET₀: {et0_15} mm (Balance: +{balance_15} mm).
        </div>""",
        unsafe_allow_html=True,
    )

  suelo_d = obtener_suelo(round(centro_lote[0], 4), round(centro_lote[1], 4))
  casos_lote = [
      p for p in palmas_lote if p.get("Caso", "")
  ] + [
      c
      for c in st.session_state.casos_sanidad
      if c["Finca"] == finca_sel and c["Lote"] == lote_sel
  ]
  i1, i2, i3, i4, i5 = st.columns(5)
  i1.metric("Sanidad", f"{len(casos_lote)} casos" if casos_lote else "Sin casos")
  i2.metric("Labores", estado_labor_lote)
  i3.metric("Agua", "Falta mucha" if balance_15 < -30 else "Óptima")
  i4.metric("Clima", f"{lluvia_15} mm")
  i5.metric("Suelo pH", f"{suelo_d['pH']}")

  st.divider()
  s1, s2 = st.columns(2)
  with s1:
    plaga_tipo = st.selectbox(
        "Registrar Caso / Plaga:",
        [
            "Pudrición de Cogollo (PC)",
            "Daño por Rata (RAT)",
            "Pudrición de Flecha",
            "Chinche de Encaje",
            "Anillo Rojo",
        ],
    )
    if st.button("+ Reportar Caso en Lote", use_container_width=True):
      st.session_state.casos_sanidad.append({
          "Fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
          "Finca": finca_sel,
          "Lote": lote_sel,
          "Evento": plaga_tipo,
      })
      st.success(f"Registrado: {plaga_tipo}")

  with s2:
    st.markdown("*🧪 Perfil de Suelo (0–30 cm)*")
    st.write(
        f"• *pH:* {suelo_d['pH']} | *Carbono Orgánico:* {suelo_d['CO']} g/kg"
    )
    st.write(
        f"• *Textura:* {suelo_d['Arcilla']}% Arcilla / {suelo_d['Arena']}% Arena"
    )

# ==============================================================================
# 4. PANTALLA GUARDAR Y EXPORTAR MULTI-APLICACIÓN
# ==============================================================================
elif nav == "📋 Guardar / Exportar":
  st.markdown(f"### 💾 Sincronización y Exportación — {finca_sel}")

  if st.button(
      "☁️ Guardar y Sincronizar Todo en la Nube (PC ↔️ Teléfono)",
      type="primary",
      use_container_width=True,
  ):
    if guardar_en_nube():
      st.success("✅ ¡Lotes y palmas guardados en la nube! Ya están en tu teléfono.")

  st.divider()
  st.markdown("#### Exportar Censo a Otras Aplicaciones")
  if st.session_state.palmas_db:
    df_all = pd.DataFrame(st.session_state.palmas_db)
    st.dataframe(df_all.head(50), use_container_width=True)

    e1, e2, e3, e4 = st.columns(4)
    with e1:
      st.download_button(
          "🌴 Formato VitaIA (.csv)",
          exportar_formato_vitaia(df_all).encode("utf-8"),
          f"VitaIA_{finca_sel}.csv",
          "text/csv",
          use_container_width=True,
      )
    with e2:
      st.download_button(
          "🌍 Google Earth (.kml)",
          exportar_a_kml(df_all, finca_sel).encode("utf-8"),
          f"Censo_{finca_sel}.kml",
          "application/vnd.google-earth.kml+xml",
          use_container_width=True,
      )
    with e3:
      st.download_button(
          "🗺️ QGIS / ArcGIS (.geojson)",
          exportar_a_geojson(df_all).encode("utf-8"),
          f"Censo_{finca_sel}.geojson",
          "application/geo+json",
          use_container_width=True,
      )
    with e4:
      st.download_button(
          "📍 A-GPS / Garmin (.gpx)",
          exportar_a_gpx(df_all, finca_sel).encode("utf-8"),
          f"Censo_{finca_sel}.gpx",
          "application/gpx+xml",
          use_container_width=True,
      )
  else:
    st.info("Importa un CSV de VitaIA o marca palmas en *🗺️ Mapa* para exportar.")