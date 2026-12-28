import base64
from datetime import datetime, timedelta
from io import BytesIO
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
import streamlit as st
from streamlit_folium import st_folium

st.set_page_config(
    page_title="AgroPalma Pro v7.0",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# --- ESTILO VISUAL OSCURO MÓVIL (VITA CAMPO STYLE) ---
st.markdown(
    """
<style>
    .stApp { background-color: #13091f; color: #ffffff; }
    header[data-testid="stHeader"] { background: transparent; }
    .pill-nav {
        background: #1f1135; border: 1.5px solid #00e676; border-radius: 25px;
        padding: 6px 14px; font-weight: bold; color: #ffffff;
        display: inline-block; margin-bottom: 6px;
    }
    .pill-badge {
        background: #1f1135; border: 1.5px solid #7c4dff; border-radius: 18px;
        padding: 6px 14px; font-size: 15px; font-weight: bold; color: #ffffff;
        display: inline-block; margin-bottom: 6px;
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
        padding: 16px; margin-top: 8px; box-shadow: 0 -4px 20px rgba(0,230,118,0.2);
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

# --- MEMORIA PERSISTENTE DE SESIÓN ---
if "fincas_db" not in st.session_state:
  st.session_state.fincas_db = {}  # {nombre_finca: bytes_kml}
if "palmas_db" not in st.session_state:
  st.session_state.palmas_db = []
if "casos_sanidad" not in st.session_state:
  st.session_state.casos_sanidad = []
if "tracks_gpx" not in st.session_state:
  st.session_state.tracks_gpx = []  # lista de (nombre, bytes)
if "linea_actual" not in st.session_state:
  st.session_state.linea_actual = 1
if "punto_pendiente" not in st.session_state:
  st.session_state.punto_pendiente = None
if "ultimo_clic" not in st.session_state:
  st.session_state.ultimo_clic = None
if "densidad" not in st.session_state:
  st.session_state.densidad = 143

@st.cache_data(show_spinner=False)
def obtener_capa_satelital_limpia(bounds_wgs84, geom_wgs84_json, anio, tipo):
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
    return None, None, None

  # Elegir la escena con menor nubosidad
  mejor = sorted(items, key=lambda x: x.properties["eo:cloud_cover"])[0]
  fecha_img = mejor.datetime.strftime("%d/%m/%Y")
  gdf_clip = gpd.read_file(geom_wgs84_json)

  def leer(b):
    with rasterio.open(mejor.assets[b].href) as src:
      out, _ = mask(src, gdf_clip.to_crs(src.crs).geometry, crop=True)
      return out[0].astype("float32")

  b8 = leer("B08")
  b4 = leer("B04")
  # Filtro anti-nubes: si B04 (rojo) es muy brillante (> 1800), es nube y se enmascara
  mascara_nube = b4 > 1800

  if tipo == "Verdor (NDVI)":
    denom = b8 + b4
    indice = np.where((denom == 0) | mascara_nube, np.nan, (b8 - b4) / denom)
    cmap, vmin, vmax = "RdYlGn", 0.25, 0.85
  else:
    b11 = leer("B11")
    denom = b8 + b11
    indice = np.where((denom == 0) | mascara_nube, np.nan, (b8 - b11) / denom)
    cmap, vmin, vmax = "YlGnBu", -0.2, 0.45

  val_medio = float(np.nanmean(indice)) if not np.all(np.isnan(indice)) else 0.0
  fig, ax = plt.subplots(figsize=(6, 6), dpi=150)
  ax.axis("off")
  ax.imshow(indice, cmap=cmap, vmin=vmin, vmax=vmax)
  buf = BytesIO()
  plt.savefig(
      buf, format="png", bbox_inches="tight", pad_inches=0, transparent=True
  )
  plt.close(fig)
  return (
      f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('utf-8')}",
      fecha_img,
      round(val_medio, 2),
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

# --- BARRA DE NAVEGACIÓN INFERIOR/SUPERIOR DE 5 MÓDULOS ---
nav = st.radio(
    "Navegación",
    ["🏡 Fincas", "🗺️ Mapa", "🎛️ Módulos", "🚶 Recorrer", "📋 Más / Gerencia"],
    horizontal=True,
    label_visibility="collapsed",
)

# ==============================================================================
# 1. PANTALLA FINCAS (MULTI-FINCA COMO TU CAPTURA 1)
# ==============================================================================
if nav == "🏡 Fincas":
  st.markdown("### 🌴 Fincas de Andrux")
  c_up1, c_up2 = st.columns([2, 1])
  with c_up1:
    archivos_kml = st.file_uploader(
        "+ Cargar uno o varios KML de Fincas (Delirio, Trinidad, Esperanza...)",
        accept_multiple_files=True,
    )
    if archivos_kml:
      for f in archivos_kml:
        nombre_limpio = (
            f.name.replace(".kml", "")
            .replace(".KML", "")
            .replace("LOTES", "")
            .strip()
        )
        st.session_state.fincas_db[nombre_limpio] = f.getvalue()
      st.success(f"✅ {len(archivos_kml)} finca(s) agregada(s) al mapa.")

  with c_up2:
    marco = st.selectbox(
        "Marco de plantación:",
        ["9.0 x 9.0 m (143/ha)", "8.8 x 8.8 m (149/ha)"],
    )
    st.session_state.densidad = 143 if "9.0" in marco else 149

  if st.session_state.fincas_db:
    resumen_fincas = []
    todos_gdfs = []
    for nom, b_kml in st.session_state.fincas_db.items():
      gdf_f = gpd.read_file(BytesIO(b_kml), driver="KML").to_crs(epsg=4326)
      gdf_f["Finca"] = nom
      gdf_f["Ha"] = (gdf_f.to_crs(epsg=3857).geometry.area / 10000).round(2)
      gdf_f["lat"] = gdf_f.geometry.centroid.y
      gdf_f["lon"] = gdf_f.geometry.centroid.x
      todos_gdfs.append(gdf_f)
      resumen_fincas.append({
          "Finca": nom,
          "Lotes": len(gdf_f),
          "Hectáreas": round(gdf_f["Ha"].sum(), 1),
          "lat": gdf_f["lat"].mean(),
          "lon": gdf_f["lon"].mean(),
      })

    df_fincas = pd.DataFrame(resumen_fincas)
    total_f = len(df_fincas)
    total_l = df_fincas["Lotes"].sum()
    total_ha = df_fincas["Hectáreas"].sum()

    # Mapa general de todas las fincas con etiquetas flotantes
    mapa_f = folium.Map(
        location=[df_fincas["lat"].mean(), df_fincas["lon"].mean()],
        zoom_start=12,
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
          location=[rf["lat"], rf["lon"]],
          icon=folium.DivIcon(html=html_tag),
      ).add_to(mapa_f)

    st_folium(mapa_f, width=1000, height=420)

    # Tarjeta consolidada inferior estilo "Fincas de Andrux"
    k1, k2, k3 = st.columns(3)
    k1.metric("Fincas Activas", f"{total_f} fincas")
    k2.metric("Total Lotes", f"{total_l} lotes")
    k3.metric("Superficie Total", f"{total_ha:.1f} ha")
  else:
    st.info(
        "👆 Sube arriba tus archivos *.kml* (ej. DELIRIO LOTES.kml,"
        " TRINIDAD LOTES.kml) para ver todas tus fincas en el mapa."
    )
  st.stop()

# Validar que haya al menos una finca cargada para las demás vistas
if not st.session_state.fincas_db:
  st.warning(
      "👈 Ve primero a *🏡 Fincas* y sube al menos un archivo *.kml* de tus"
      " lotes."
  )
  st.stop()

# Consolidar lotes de la finca seleccionada
fincas_lista = list(st.session_state.fincas_db.keys())
c_top1, c_top2, c_top3 = st.columns([1.2, 1.2, 1])
with c_top1:
  finca_sel = st.selectbox("🌴 Finca:", fincas_lista)

gdf_lotes = gpd.read_file(
    BytesIO(st.session_state.fincas_db[finca_sel]), driver="KML"
).to_crs(epsg=4326)
gdf_lotes["Ha"] = (gdf_lotes.to_crs(epsg=3857).geometry.area / 10000).round(2)
gdf_lotes["lat"] = gdf_lotes.geometry.centroid.y
gdf_lotes["lon"] = gdf_lotes.geometry.centroid.x
if "Name" not in gdf_lotes.columns:
  gdf_lotes["Name"] = [f"Lote {i+1}" for i in range(len(gdf_lotes))]

with c_top2:
  lote_sel = st.selectbox("📍 Lote:", gdf_lotes["Name"].tolist())

gdf_lote_act = gdf_lotes[gdf_lotes["Name"] == lote_sel].iloc[0]
centro_lote = [gdf_lote_act["lat"], gdf_lote_act["lon"]]
ha_lote = gdf_lote_act["Ha"]

palmas_lote = [
    p
    for p in st.session_state.palmas_db
    if p["Finca"] == finca_sel and p["Lote"] == lote_sel
]
with c_top3:
  st.markdown(
      f"<div class='pill-badge'>🌴 {len(palmas_lote)} marcadas</div>",
      unsafe_allow_html=True,
  )

# Consultar clima del lote activo (usado en Mapa y en Módulos)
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
# 2. PANTALLA MAPA (CENSO POR LÍNEA + CAPAS TÁCTILES + ETIQUETAS 25·21)
# ==============================================================================
if nav == "🗺️ Mapa":
  # Barra rápida de Capas y Módulos sobre el mapa
  b1, b2, b3 = st.columns([1.2, 1.2, 1])
  with b1:
    with st.popover("🗂️ Capas (Palmas y Tracks)", use_container_width=True):
      st.markdown("*PALMAS*")
      sw_puntos = st.toggle("Puntos de palmas", value=True)
      sw_numeros = st.toggle("Números de línea y palma (ej. 1·14)", value=True)
      st.divider()
      st.markdown("*TRACKS Y VIGOR*")
      sw_tracks = st.toggle("Tus tracks (GPX)", value=True)
      sw_ndvi = st.toggle("Verdor satélite (NDVI)", value=False)
      anio_ndvi = st.selectbox("Año NDVI:", ["Última limpia", "2025", "2024"])
  with b2:
    with st.popover("➕ Subir Palmas o Tracks", use_container_width=True):
      up_p = st.file_uploader("Importar Puntos Palmas (.kml / .csv)")
      if up_p and st.button("Cargar Puntos al Lote"):
        if up_p.name.endswith(".kml"):
          gp = gpd.read_file(up_p, driver="KML").to_crs(epsg=4326)
          for idx_p, r_p in gp.iterrows():
            pt = r_p.geometry.centroid
            st.session_state.palmas_db.append({
                "Codigo": r_p.get("Name", f"1·{idx_p+1}"),
                "Finca": finca_sel,
                "Lote": lote_sel,
                "Linea": 1,
                "Numero": idx_p + 1,
                "Estado": "Sana",
                "Lat": round(pt.y, 6),
                "Lon": round(pt.x, 6),
            })
        st.rerun()
      up_t = st.file_uploader("Importar Track A-GPS (.gpx)")
      if up_t:
        st.session_state.tracks_gpx.append((up_t.name, up_t.getvalue()))
        st.success("Track agregado.")
  with b3:
    st.caption(f"💧 *{t_act}°* ({t_min}-{t_max}°) | Bal: *{balance_15} mm*")

  # Mapa Satelital de Alta Resolución (Zoom 20 para ver copas individuales)
  mapa = folium.Map(location=centro_lote, zoom_start=20, max_zoom=22)
  host_g = "mt1." + "google.com"
  folium.TileLayer(
      tiles=f"https://{host_g}/vt/lyrs=s&x={{x}}&y={{y}}&z={{z}}",
      attr="Google Satellite",
      max_zoom=22,
  ).add_to(mapa)

  LocateControl(auto_start=False, strings={"title": "GPS"}).add_to(mapa)

  # Capa NDVI opcional
  if sw_ndvi:
    bounds = tuple(gdf_lotes.total_bounds)
    img_ndvi, _, _ = obtener_capa_satelital_limpia(
        bounds, gdf_lotes[["geometry"]].to_json(), anio_ndvi, "Verdor (NDVI)"
    )
    if img_ndvi:
      folium.raster_layers.ImageOverlay(
          image=img_ndvi,
          bounds=[[bounds[1], bounds[0]], [bounds[3], bounds[2]]],
          opacity=0.6,
      ).add_to(mapa)

  # Polígonos de Lotes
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

  # Tracks GPX
  if sw_tracks and st.session_state.tracks_gpx:
    for nom_t, b_t in st.session_state.tracks_gpx:
      gt = gpd.read_file(BytesIO(b_t), layer="tracks").to_crs(epsg=4326)
      folium.GeoJson(
          gt, style_function=lambda x: {"color": "#7c4dff", "weight": 3}
      ).add_to(mapa)

  # Dibujar Palmas Censadas con círculos y etiquetas "25·21"
  if sw_puntos:
    for p in palmas_lote:
      col_p = (
          "#00e676"
          if p["Estado"] == "Sana"
          else ("#ffea00" if p["Estado"] == "Resiembra" else "#ff1744")
      )
      folium.CircleMarker(
          location=[p["Lat"], p["Lon"]],
          radius=11,
          color=col_p,
          weight=2,
          fill=True,
          fill_color=col_p,
          fill_opacity=0.25,
          tooltip=f"{p['Codigo']} · {p['Estado']}",
      ).add_to(mapa)

      if sw_numeros:
        folium.Marker(
            location=[p["Lat"], p["Lon"]],
            icon=folium.DivIcon(
                html=f"""<div style="font-size:10px; font-weight:bold; color:#ffffff;
                text-shadow: 1px 1px 2px #000, -1px -1px 2px #000; margin-top:12px;
                margin-left:-12px;">{p['Codigo']}</div>"""
            ),
        ).add_to(mapa)

  # Mira punteada verde donde el usuario tocó el mapa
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
        fill_opacity=0.3,
    ).add_to(mapa)

  salida = st_folium(mapa, width=950, height=450)

  if salida and salida.get("last_clicked"):
    clic = salida["last_clicked"]
    if clic != st.session_state.ultimo_clic:
      st.session_state.ultimo_clic = clic
      st.session_state.punto_pendiente = clic
      st.rerun()

  # --- TARJETA INFERIOR: MARCAR PALMA AQUÍ (IDÉNTICA A CAPTURA 2) ---
  if st.session_state.punto_pendiente is not None:
    lin = st.session_state.linea_actual
    en_lin = [p for p in palmas_lote if p["Linea"] == lin]
    num_sig = len(en_lin) + 1
    cod_nuevo = f"{lin}·{num_sig}"
    txt_prev = f", después de {lin}·{num_sig - 1}" if num_sig > 1 else ""

    st.markdown("<div class='bottom-sheet'>", unsafe_allow_html=True)
    st.markdown("#### 🎯 Marcar palma aquí")
    st.caption(f"Queda como *L{cod_nuevo}*{txt_prev}")

    cl1, cl2, cl3 = st.columns([1, 2, 1])
    with cl1:
      if st.button("➖", use_container_width=True):
        if st.session_state.linea_actual > 1:
          st.session_state.linea_actual -= 1
          st.rerun()
    with cl2:
      st.markdown(
          f"<div class='linea-box'>LÍNEA {st.session_state.linea_actual}</div>",
          unsafe_allow_html=True,
      )
    with cl3:
      if st.button("➕", use_container_width=True):
        st.session_state.linea_actual += 1
        st.rerun()

    st.caption(
        f"Las siguientes también van a la línea {st.session_state.linea_actual}"
    )

    estado_sel = st.radio(
        "Estado",
        ["Sana", "Resiembra", "Falla"],
        horizontal=True,
        label_visibility="collapsed",
    )

    cb1, cb2 = st.columns([1, 1.6])
    with cb1:
      if st.button("Cancelar", use_container_width=True):
        st.session_state.punto_pendiente = None
        st.rerun()
    with cb2:
      if st.button(
          f"Marcar L{cod_nuevo}", type="primary", use_container_width=True
      ):
        st.session_state.palmas_db.append({
            "Codigo": cod_nuevo,
            "Finca": finca_sel,
            "Lote": lote_sel,
            "Linea": lin,
            "Numero": num_sig,
            "Estado": estado_sel,
            "Lat": round(st.session_state.punto_pendiente["lat"], 6),
            "Lon": round(st.session_state.punto_pendiente["lng"], 6),
            "Fecha": datetime.now().strftime("%d/%m/%Y %H:%M"),
        })
        st.session_state.punto_pendiente = None
        st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)

# ==============================================================================
# 3. PANTALLA MÓDULOS (TABLERO DE DIAGNÓSTICO COMO CAPTURAS 3 Y 5)
# ==============================================================================
elif nav == "🎛️ Módulos":
  teo_lote = int(round(ha_lote * st.session_state.densidad))
  total_p = len(palmas_lote) if palmas_lote else teo_lote
  fallas_p = len([p for p in palmas_lote if p["Estado"] == "Falla"])
  pct_pob = round(((total_p - fallas_p) / total_p) * 100) if total_p > 0 else 100

  # Encabezado numérico: 1.228 palmas · 14,2 ha | 1 falla | 100%
  c_m1, c_m2, c_m3 = st.columns([1.8, 1, 1])
  c_m1.metric(f"Palmas · {ha_lote} ha", f"{total_p:,}")
  c_m2.metric("Fallas", f"{fallas_p}")
  c_m3.metric("Población", f"{pct_pob}%")

  # Alerta inteligente de Balance Hídrico ("Necesita atención")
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

  # 5 Indicadores Rápidos (Sanidad, Labores, Agua, Clima, Verdor)
  suelo_d = obtener_suelo(round(centro_lote[0], 4), round(centro_lote[1], 4))
  casos_lote = [
      c
      for c in st.session_state.casos_sanidad
      if c["Finca"] == finca_sel and c["Lote"] == lote_sel
  ]
  i1, i2, i3, i4, i5 = st.columns(5)
  i1.metric("Sanidad", f"{len(casos_lote)} casos" if casos_lote else "Sin casos")
  i2.metric("Labores", "Al día")
  i3.metric("Agua", "Falta mucha" if balance_15 < -30 else "Óptima")
  i4.metric("Clima", f"{lluvia_15} mm")
  i5.metric("Suelo pH", f"{suelo_d['pH']}")

  st.divider()
  st.markdown("#### 🩺 Sanidad y Plantación (Registro Rápido en Lote)")
  s1, s2 = st.columns(2)
  with s1:
    plaga_tipo = st.selectbox(
        "Registrar Caso / Plaga:",
        [
            "Pudrición de Cogollo (PC)",
            "Pudrición de Flecha",
            "Chinche de Encaje",
            "Defoliadores",
            "Anillo Rojo",
        ],
    )
    if st.button("+ Reportar Caso en Lote", use_container_width=True):
      st.session_state.casos_sanidad.append({
          "Fecha": datetime.now().strftime("%d/%m/%Y %H:%M"),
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
# 4. PANTALLA RECORRER (TRACKS Y NOTAS DE CAMPO)
# ==============================================================================
elif nav == "🚶 Recorrer":
  st.markdown(f"### 🚶 Recorridos y Tracks — {finca_sel}")
  if st.session_state.tracks_gpx:
    for nom_t, b_t in st.session_state.tracks_gpx:
      gt = gpd.read_file(BytesIO(b_t), layer="tracks").to_crs(epsg=3857)
      km = round(gt.geometry.length.sum() / 1000, 2)
      st.info(f"📍 *{nom_t}* — Recorrido acumulado: *{km} km*")
  else:
    st.caption("No hay tracks GPX cargados aún en esta sesión.")

  if palmas_lote:
    st.markdown("#### Palmas marcadas en este lote")
    st.dataframe(pd.DataFrame(palmas_lote), use_container_width=True)

# ==============================================================================
# 5. PANTALLA MÁS / GERENCIA (EXPORTACIÓN EXCEL Y REPORTES)
# ==============================================================================
elif nav == "📋 Más / Gerencia":
  st.markdown(f"### 📋 Consolidado Gerencial — {finca_sel}")
  if st.session_state.palmas_db:
    df_all = pd.DataFrame(st.session_state.palmas_db)
    st.dataframe(df_all, use_container_width=True)
    st.download_button(
        "📥 Descargar Censo Completo (CSV / Excel)",
        df_all.to_csv(index=False).encode("utf-8"),
        f"Censo_Integral_{finca_sel}.csv",
        "text/csv",
    )

  if st.session_state.casos_sanidad:
    st.markdown("#### 🩺 Historial de Sanidad")
    df_san = pd.DataFrame(st.session_state.casos_sanidad)
    st.dataframe(df_san, use_container_width=True)
    st.download_button(
        "📥 Descargar Reporte Sanidad (CSV)",
        df_san.to_csv(index=False).encode("utf-8"),
        f"Sanidad_{finca_sel}.csv",
        "text/csv",
    )