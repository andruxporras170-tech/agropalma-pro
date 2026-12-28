import base64
from datetime import datetime, timedelta
from io import BytesIO
import folium
from folium.plugins import Draw, LocateControl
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
    page_title="AgroPalma Pro",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# --- ESTILO VISUAL ESTILO APP MÓVIL OSCURA ---
st.markdown(
    """
<style>
    .stApp { background-color: #13091f; color: #ffffff; }
    header[data-testid="stHeader"] { background: transparent; }
    .pill-header {
        background: #1f1135; border: 1.5px solid #00e676; border-radius: 25px;
        padding: 8px 16px; display: inline-block; font-weight: bold;
        color: #ffffff; margin-bottom: 8px; box-shadow: 0 0 10px rgba(0,230,118,0.2);
    }
    .pill-counter {
        background: #1f1135; border: 1.5px solid #7c4dff; border-radius: 18px;
        padding: 6px 14px; font-size: 16px; font-weight: bold; color: #ffffff;
        display: inline-block; margin-bottom: 8px;
    }
    .layer-card {
        background: #1c0f2e; border-radius: 16px; padding: 14px;
        border: 1px solid #311b52; margin-bottom: 10px;
    }
    div[data-testid="stMetric"] {
        background: #1c0f2e; border: 1px solid #311b52;
        padding: 10px; border-radius: 14px;
    }
</style>
""",
    unsafe_allow_html=True,
)

# Memoria de sesión
if "marcadas" not in st.session_state:
  st.session_state.marcadas = []
if "notas" not in st.session_state:
  st.session_state.notas = []

@st.cache_data(show_spinner=False)
def obtener_ndvi_sentinel(bounds_wgs84, geom_wgs84_json, anio):
  host_mpc = "planetarycomputer." + "microsoft.com"
  catalog = pystac_client.Client.open(
      f"https://{host_mpc}/api/stac/v1",
      modifier=planetary_computer.sign_inplace,
  )
  rango = (
      f"{(datetime.now() - timedelta(days=120)).strftime('%Y-%m-%d')}/{datetime.now().strftime('%Y-%m-%d')}"
      if anio == "Última limpia"
      else f"{anio}-01-01/{anio}-12-31"
  )
  search = catalog.search(
      collections=["sentinel-2-l2a"],
      bbox=bounds_wgs84,
      datetime=rango,
      query={"eo:cloud_cover": {"lt": 25}},
  )
  items = list(search.items())
  if not items:
    return None, None

  mejor = (
      sorted(items, key=lambda x: x.datetime, reverse=True)[0]
      if anio == "Última limpia"
      else sorted(items, key=lambda x: x.properties["eo:cloud_cover"])[0]
  )
  fecha_img = mejor.datetime.strftime("%d/%m/%Y")
  gdf_clip = gpd.read_file(geom_wgs84_json)

  def leer(b):
    with rasterio.open(mejor.assets[b].href) as src:
      out, _ = mask(src, gdf_clip.to_crs(src.crs).geometry, crop=True)
      return out[0].astype("float32")

  b8, b4 = leer("B08"), leer("B04")
  ndvi = np.where((b8 + b4) == 0, np.nan, (b8 - b4) / (b8 + b4))
  fig, ax = plt.subplots(figsize=(6, 6), dpi=150)
  ax.axis("off")
  ax.imshow(ndvi, cmap="RdYlGn", vmin=0.2, vmax=0.85)
  buf = BytesIO()
  plt.savefig(
      buf, format="png", bbox_inches="tight", pad_inches=0, transparent=True
  )
  plt.close(fig)
  return (
      f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('utf-8')}",
      fecha_img,
  )

# --- MENÚ INFERIOR DE NAVEGACIÓN (5 MÓDULOS ESTILO APP) ---
nav = st.radio(
    "Navegación",
    ["🗺️ Mapa", "🏡 Fincas", "📊 Módulos", "🚶 Recorrer", "📋 Gerencia"],
    horizontal=True,
    label_visibility="collapsed",
)

# Guardar archivos en memoria de sesión para que no se pierdan al cambiar de pestaña
if "kml_bytes" not in st.session_state:
  st.session_state.kml_bytes = None
if "palmas_bytes" not in st.session_state:
  st.session_state.palmas_bytes = None
  st.session_state.palmas_name = ""
if "gpx_bytes" not in st.session_state:
  st.session_state.gpx_bytes = None
if "finca_nombre" not in st.session_state:
  st.session_state.finca_nombre = "Delirio"
if "densidad" not in st.session_state:
  st.session_state.densidad = 143

# ==========================================
# MÓDULO 2: FINCAS (CARGA SIN BLOQUEOS ANDROID)
# ==========================================
if nav == "🏡 Fincas":
  st.markdown("### 🏡 Gestión de Finca y Capas")
  st.session_state.finca_nombre = st.text_input(
      "Nombre de la Finca:", st.session_state.finca_nombre
  )
  marco = st.selectbox(
      "Marco de plantación (Tresbolillo):",
      ["9.0 x 9.0 m (143 palmas/ha)", "8.8 x 8.8 m (149 palmas/ha)"],
  )
  st.session_state.densidad = 143 if "9.0" in marco else 149

  up_kml = st.file_uploader("1. Cargar Polígonos de Lotes (.kml)")
  if up_kml:
    st.session_state.kml_bytes = up_kml.getvalue()
    st.success("✅ Lotes cargados. Toca '🗺️ Mapa' arriba para visualizar.")

  up_palmas = st.file_uploader("2. Cargar Conteo de Palmas (.kml / .geojson)")
  if up_palmas:
    st.session_state.palmas_bytes = up_palmas.getvalue()
    st.session_state.palmas_name = up_palmas.name
    st.success("✅ Puntos de palmas cargados.")

  up_gpx = st.file_uploader("3. Cargar Canales / Vías / Track A-GPS (.gpx)")
  if up_gpx:
    st.session_state.gpx_bytes = up_gpx.getvalue()
    st.success("✅ Ruta/Canal cargado.")

# Verificar si ya hay un KML cargado
if st.session_state.kml_bytes is None:
  if nav != "🏡 Fincas":
    st.info(
        "👆 Toca *🏡 Fincas* en la barra superior y sube tu archivo"
        " *DELIRIO LOTES.kml* para iniciar."
    )
  st.stop()

# Procesar KML activo
gdf_lotes = gpd.read_file(BytesIO(st.session_state.kml_bytes), driver="KML").to_crs(
    epsg=4326
)
gdf_metric = gdf_lotes.to_crs(epsg=3857)
gdf_lotes["Hectareas"] = (gdf_metric.geometry.area / 10000).round(2)
gdf_lotes["lat"] = gdf_lotes.geometry.centroid.y
gdf_lotes["lon"] = gdf_lotes.geometry.centroid.x
if "Name" not in gdf_lotes.columns:
  gdf_lotes["Name"] = [f"Lote {i+1}" for i in range(len(gdf_lotes))]

gdf_palmas = None
if st.session_state.palmas_bytes:
  if st.session_state.palmas_name.endswith(".kml"):
    gdf_palmas = gpd.read_file(
        BytesIO(st.session_state.palmas_bytes), driver="KML"
    ).to_crs(epsg=4326)
  else:
    gdf_palmas = gpd.read_file(BytesIO(st.session_state.palmas_bytes)).to_crs(
        epsg=4326
    )

gdf_gpx = None
metros_linea = 0
if st.session_state.gpx_bytes:
  gdf_gpx = gpd.read_file(
      BytesIO(st.session_state.gpx_bytes), layer="tracks"
  ).to_crs(epsg=4326)
  metros_linea = int(round(gdf_gpx.to_crs(epsg=3857).geometry.length.sum()))

# ==========================================
# MÓDULO 1: MAPA INTERACTIVO ESTILO VITA CAMPO
# ==========================================
if nav == "🗺️ Mapa":
  # Barra superior tipo píldora: Fincas > Delirio > Lote
  col_p1, col_p2 = st.columns([1.6, 1])
  with col_p1:
    st.markdown(
        f"<div class='pill-header'>🌴 Fincas &gt; {st.session_state.finca_nombre}</div>",
        unsafe_allow_html=True,
    )
    lote_sel = st.selectbox(
        "Seleccionar Lote",
        ["Todos"] + gdf_lotes["Name"].tolist(),
        label_visibility="collapsed",
    )
  with col_p2:
    st.markdown(
        f"<div class='pill-counter'>📍 {len(st.session_state.marcadas)} marcadas</div>",
        unsafe_allow_html=True,
    )
    accion_toque = st.selectbox(
        "Al tocar mapa:",
        ["Marcar Falla", "Marcar Palma Enferma", "Solo Navegar"],
        label_visibility="collapsed",
    )

  gdf_foco = (
      gdf_lotes[gdf_lotes["Name"] == lote_sel]
      if lote_sel != "Todos"
      else gdf_lotes
  )
  centro = [gdf_foco["lat"].mean(), gdf_foco["lon"].mean()]
  zoom_lvl = 17 if lote_sel != "Todos" else 15

  # Clima rápido del lote (estilo tarjeta 26° / 24-32°)
  host_clima = "api." + "open-meteo.com"
  try:
    rc = requests.get(
        f"https://{host_clima}/v1/forecast?latitude={round(centro[0],5)}&longitude={round(centro[1],5)}&current=temperature_2m&daily=temperature_2m_min,temperature_2m_max,precipitation_sum&past_days=15&forecast_days=1&timezone=auto",
        timeout=8,
    ).json()
    t_act = round(rc["current"]["temperature_2m"])
    t_min = round(rc["daily"]["temperature_2m_min"][-1])
    t_max = round(rc["daily"]["temperature_2m_max"][-1])
    lluvia_15 = round(sum(filter(None, rc["daily"]["precipitation_sum"][:-1])), 1)
    st.caption(
        f"🌡️ *{t_act}°* ({t_min}–{t_max}°) | 💧 Lluvia 15d: *{lluvia_15} mm*"
        f" | 📐 Área foco: *{gdf_foco['Hectareas'].sum():.2f} Ha*"
    )
  except Exception:
    pass

  # --- HOJA DE CAPAS (CONTROLES TÁCTILES ESTILO CAPTURA) ---
  with st.expander("🗂️ Capas, Mapa Base y Satélite", expanded=False):
    st.markdown("<div class='layer-card'>", unsafe_allow_html=True)
    mapa_base = st.radio(
        "MAPA BASE",
        ["Satélite Google", "Mapa Calles", "Oscuro"],
        horizontal=True,
    )
    c_sw1, c_sw2 = st.columns(2)
    with c_sw1:
      sw_vigor = st.toggle("🛰️ Vigor del satélite (NDVI)", value=False)
      anio_vigor = st.selectbox(
          "Fecha imagen:", ["Última limpia", "2026", "2025", "2024", "2023"]
      )
    with c_sw2:
      sw_palmas = st.toggle(
          "🌴 Palmas cargadas", value=(gdf_palmas is not None)
      )
      sw_vias = st.toggle(
          f"〰️ Canales y vías ({metros_linea} m)", value=(gdf_gpx is not None)
      )
    st.markdown("</div>", unsafe_allow_html=True)

  # Construir Mapa Folium
  mapa = folium.Map(location=centro, zoom_start=zoom_lvl, max_zoom=21)

  if mapa_base == "Satélite Google":
    host_g = "mt1." + "google.com"
    folium.TileLayer(
        tiles=f"https://{host_g}/vt/lyrs=s&x={{x}}&y={{y}}&z={{z}}",
        attr="Google",
        max_zoom=21,
    ).add_to(mapa)
  elif mapa_base == "Oscuro":
    folium.TileLayer("CartoDB dark_matter", max_zoom=20).add_to(mapa)
  else:
    folium.TileLayer("OpenStreetMap", max_zoom=20).add_to(mapa)

  # Botón Prender GPS en vivo
  LocateControl(
      auto_start=False, strings={"title": "Prender GPS"}
  ).add_to(mapa)

  # Herramienta para dibujar canales o vías directamente en pantalla
  Draw(
      export=False,
      draw_options={
          "polyline": True,
          "polygon": False,
          "circle": False,
          "rectangle": False,
          "marker": False,
          "circlemarker": False,
      },
  ).add_to(mapa)

  # Capa Vigor NDVI si el interruptor está encendido
  if sw_vigor:
    bounds = tuple(gdf_lotes.total_bounds)
    img_ndvi, f_ndvi = obtener_ndvi_sentinel(
        bounds, gdf_lotes[["geometry"]].to_json(), anio_vigor
    )
    if img_ndvi:
      folium.raster_layers.ImageOverlay(
          image=img_ndvi,
          bounds=[[bounds[1], bounds[0]], [bounds[3], bounds[2]]],
          opacity=0.65,
      ).add_to(mapa)

  # Polígonos de Lotes (borde verde neón estilo Vita Campo)
  for _, row in gdf_lotes.iterrows():
    es_sel = row["Name"] == lote_sel
    folium.GeoJson(
        row.geometry,
        style_function=lambda x, s=es_sel: {
            "fillColor": "none",
            "color": "#00e676" if s else "#69f0ae",
            "weight": 3.5 if s else 2,
        },
        tooltip=f"{row['Name']} ({row['Hectareas']} Ha)",
    ).add_to(mapa)

  # Capa Palmas
  if sw_palmas and gdf_palmas is not None:
    for _, pt in gdf_palmas.iterrows():
      g = pt.geometry.centroid if pt.geometry.geom_type != "Point" else pt.geometry
      folium.CircleMarker(
          location=[g.y, g.x],
          radius=2.5,
          color="#00e676",
          fill=True,
          fill_opacity=0.9,
      ).add_to(mapa)

  # Capa Canales y Vías (GPX)
  if sw_vias and gdf_gpx is not None:
    folium.GeoJson(
        gdf_gpx,
        style_function=lambda x: {
            "color": "#7c4dff",
            "weight": 4,
            "dashArray": "8, 6",
        },
        tooltip=f"Canal / Vía ({metros_linea} m)",
    ).add_to(mapa)

  # Puntos marcados por el usuario
  for m in st.session_state.marcadas:
    folium.CircleMarker(
        location=[m["Lat"], m["Lon"]],
        radius=5,
        color="#ffffff",
        fill=True,
        fill_color="#00e5ff" if "Falla" in m["Tipo"] else "#ff1744",
        fill_opacity=1.0,
        tooltip=f"{m['Tipo']} ({m['Lote']})",
    ).add_to(mapa)

  salida = st_folium(mapa, width=900, height=520)

  if (
      salida
      and salida.get("last_clicked")
      and accion_toque != "Solo Navegar"
  ):
    c = salida["last_clicked"]
    nuevo = {
        "Fecha": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "Lote": lote_sel,
        "Tipo": accion_toque,
        "Lat": round(c["lat"], 6),
        "Lon": round(c["lng"], 6),
    }
    if (
        not st.session_state.marcadas
        or st.session_state.marcadas[-1]["Lat"] != nuevo["Lat"]
    ):
      st.session_state.marcadas.append(nuevo)
      st.rerun()

# ==========================================
# MÓDULO 3: MÓDULOS (CLIMA Y BALANCE HÍDRICO)
# ==========================================
elif nav == "📊 Módulos":
  st.markdown(f"### 📊 Balance Hídrico y Clima — {st.session_state.finca_nombre}")
  dias = st.slider("Ventana de días:", 5, 60, 15)
  datos_c = []
  host_clima = "api." + "open-meteo.com"
  for _, row in gdf_lotes.iterrows():
    url = (
        f"https://{host_clima}/v1/forecast?latitude={round(row['lat'],5)}&longitude={round(row['lon'],5)}"
        f"&daily=precipitation_sum,et0_fao_evapotranspiration&past_days={dias}&forecast_days=1&timezone=auto"
    )
    try:
      r = requests.get(url, timeout=10).json()
      ll = sum(filter(None, r["daily"]["precipitation_sum"][:-1]))
      et = sum(filter(None, r["daily"]["et0_fao_evapotranspiration"][:-1]))
    except Exception:
      ll, et = 0.0, 0.0
    datos_c.append({
        "Lote": row["Name"],
        "Ha": row["Hectareas"],
        "Lluvia (mm)": round(ll, 1),
        "ET0 (mm)": round(et, 1),
        "Balance (mm)": round(ll - et, 1),
    })
  st.dataframe(pd.DataFrame(datos_c), use_container_width=True)

# ==========================================
# MÓDULO 4: RECORRER (MARCADAS Y NOTAS DE CAMPO)
# ==========================================
elif nav == "🚶 Recorrer":
  st.markdown("### 🚶 Registros de Campo y Notas")
  c1, c2 = st.columns([3, 1])
  with c1:
    txt_nota = st.text_input("Escribir nota rápida de lote:")
  with c2:
    if st.button("+ Nueva Nota") and txt_nota:
      st.session_state.notas.append(
          {"Hora": datetime.now().strftime("%H:%M"), "Nota": txt_nota}
      )

  if st.session_state.notas:
    st.table(pd.DataFrame(st.session_state.notas))

  if st.session_state.marcadas:
    df_m = pd.DataFrame(st.session_state.marcadas)
    st.dataframe(df_m, use_container_width=True)
    col_b1, col_b2 = st.columns(2)
    with col_b1:
      st.download_button(
          "📥 Exportar Marcadas (CSV)",
          df_m.to_csv(index=False).encode("utf-8"),
          "Marcadas_Campo.csv",
          "text/csv",
      )
    with col_b2:
      if st.button("🗑️ Borrar Todas las Marcadas"):
        st.session_state.marcadas = []
        st.rerun()
  else:
    st.info("Toca sobre las palmas o fallas en el *Mapa* para registrar puntos.")

# ==========================================
# MÓDULO 5: GERENCIA (INFORME EJECUTIVO)
# ==========================================
elif nav == "📋 Gerencia":
  st.markdown(f"### 📋 Informe Gerencial — {st.session_state.finca_nombre}")
  res = []
  for _, row in gdf_lotes.iterrows():
    ha = row["Hectareas"]
    teo = int(round(ha * st.session_state.densidad))
    reales = (
        int(gdf_palmas.within(row.geometry).sum())
        if gdf_palmas is not None
        else teo
    )
    res.append({
        "Lote": row["Name"],
        "Área (Ha)": ha,
        "Palmas Teóricas": teo,
        "Palmas Reales": reales,
        "Fallas": max(0, teo - reales),
    })
  df_g = pd.DataFrame(res)
  st.dataframe(df_g, use_container_width=True)
  st.download_button(
      "📥 Descargar Reporte Gerencial (CSV)",
      df_g.to_csv(index=False).encode("utf-8"),
      f"Gerencia_{st.session_state.finca_nombre}.csv",
      "text/csv",
  )