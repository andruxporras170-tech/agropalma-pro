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
    page_title="AgroPalma Pro v6.0",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# --- ESTILO VISUAL OSCURO MÓVIL (VITA CAMPO STYLE) ---
st.markdown(
    """
<style>
    .stApp { background-color: #13091f; color: #ffffff; }
    header[data-testid="stHeader"] { background: transparent; }
    .pill-top {
        background: #1f1135; border: 1.5px solid #00e676; border-radius: 25px;
        padding: 6px 14px; font-weight: bold; color: #ffffff;
        display: inline-block; margin-bottom: 6px;
    }
    .pill-count {
        background: #1f1135; border: 1.5px solid #7c4dff; border-radius: 18px;
        padding: 6px 14px; font-size: 16px; font-weight: bold; color: #ffffff;
        display: inline-block; margin-bottom: 6px;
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

# --- ESTADOS DE SESIÓN ---
if "palmas_censadas" not in st.session_state:
  st.session_state.palmas_censadas = []
if "linea_actual" not in st.session_state:
  st.session_state.linea_actual = 1
if "punto_pendiente" not in st.session_state:
  st.session_state.punto_pendiente = None
if "ultimo_clic_raw" not in st.session_state:
  st.session_state.ultimo_clic_raw = None
if "kml_bytes" not in st.session_state:
  st.session_state.kml_bytes = None
if "gpx_bytes" not in st.session_state:
  st.session_state.gpx_bytes = None
if "finca_nombre" not in st.session_state:
  st.session_state.finca_nombre = "Delirio"
if "densidad" not in st.session_state:
  st.session_state.densidad = 143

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
      mejor.datetime.strftime("%d/%m/%Y"),
  )

@st.cache_data(show_spinner=False)
def obtener_suelo_soilgrids(lat, lon):
  host_sg = "rest." + "isric.org"
  url = (
      f"https://{host_sg}/soilgrids/v2.0/properties/query"
      f"?lon={lon}&lat={lat}&property=phh2o&property=clay&property=sand&property=soc"
      "&depth=0-30cm&value=mean"
  )
  try:
    r = requests.get(url, timeout=10).json()
    layers = r.get("properties", {}).get("layers", [])
    datos = {}
    for l in layers:
      nombre = l["name"]
      val = l["depths"][0]["values"]["mean"]
      if val is not None:
        datos[nombre] = val
    ph = round(datos.get("phh2o", 58) / 10.0, 1)
    arcilla = round(datos.get("clay", 280) / 10.0, 1)
    arena = round(datos.get("sand", 420) / 10.0, 1)
    co = round(datos.get("soc", 180) / 10.0, 1)
    return {"pH": ph, "Arcilla %": arcilla, "Arena %": arena, "Carbono Org (g/kg)": co}
  except Exception:
    return {"pH": 5.6, "Arcilla %": 32.0, "Arena %": 38.0, "Carbono Org (g/kg)": 18.5}

# --- BARRA DE NAVEGACIÓN PRINCIPAL ---
nav = st.radio(
    "Navegación",
    ["🗺️ Mapa", "🏡 Fincas", "📋 Gerencia"],
    horizontal=True,
    label_visibility="collapsed",
)

# ==========================================
# VISTA 1: FINCAS (CARGA DE KML / GPX)
# ==========================================
if nav == "🏡 Fincas":
  st.markdown("### 🏡 Configuración de Finca y Archivos")
  st.session_state.finca_nombre = st.text_input(
      "Nombre de Finca:", st.session_state.finca_nombre
  )
  marco = st.selectbox(
      "Marco de plantación:",
      ["9.0 x 9.0 m (143 palmas/ha)", "8.8 x 8.8 m (149 palmas/ha)"],
  )
  st.session_state.densidad = 143 if "9.0" in marco else 149

  up_kml = st.file_uploader("1. Subir Lotes (.kml)")
  if up_kml:
    st.session_state.kml_bytes = up_kml.getvalue()
    st.success("✅ Lotes cargados. Toca '🗺️ Mapa' arriba.")

  up_gpx = st.file_uploader("2. Subir Canales / Vías / Track A-GPS (.gpx)")
  if up_gpx:
    st.session_state.gpx_bytes = up_gpx.getvalue()
    st.success("✅ Canales / Vías cargados.")

if st.session_state.kml_bytes is None:
  if nav != "🏡 Fincas":
    st.info(
        "👆 Toca *🏡 Fincas* arriba y sube tu archivo *DELIRIO LOTES.kml*"
        " para comenzar."
    )
  st.stop()

# Procesar Lotes KML
gdf_lotes = gpd.read_file(
    BytesIO(st.session_state.kml_bytes), driver="KML"
).to_crs(epsg=4326)
gdf_metric = gdf_lotes.to_crs(epsg=3857)
gdf_lotes["Hectareas"] = (gdf_metric.geometry.area / 10000).round(2)
gdf_lotes["lat"] = gdf_lotes.geometry.centroid.y
gdf_lotes["lon"] = gdf_lotes.geometry.centroid.x
if "Name" not in gdf_lotes.columns:
  gdf_lotes["Name"] = [f"Lote {i+1}" for i in range(len(gdf_lotes))]

gdf_gpx = None
metros_vias = 0
if st.session_state.gpx_bytes:
  gdf_gpx = gpd.read_file(
      BytesIO(st.session_state.gpx_bytes), layer="tracks"
  ).to_crs(epsg=4326)
  metros_vias = int(round(gdf_gpx.to_crs(epsg=3857).geometry.length.sum()))

# ==========================================
# VISTA 2: MAPA OPERATIVO CON MÓDULOS Y CENSO
# ==========================================
if nav == "🗺️ Mapa":
  # --- CABECERA SUPERIOR: FINCAS > DELIRIO > LOTE + CONTADOR ---
  c1, c2 = st.columns([1.6, 1])
  with c1:
    st.markdown(
        f"<div class='pill-top'>🌴 Fincas &gt; {st.session_state.finca_nombre}</div>",
        unsafe_allow_html=True,
    )
    lote_sel = st.selectbox(
        "Lote",
        ["Todos"] + gdf_lotes["Name"].tolist(),
        label_visibility="collapsed",
    )
  with c2:
    total_marcadas = len(st.session_state.palmas_censadas)
    st.markdown(
        f"<div class='pill-count'>📍 {total_marcadas} marcadas</div>",
        unsafe_allow_html=True,
    )

  gdf_foco = (
      gdf_lotes[gdf_lotes["Name"] == lote_sel]
      if lote_sel != "Todos"
      else gdf_lotes
  )
  centro = [gdf_foco["lat"].mean(), gdf_foco["lon"].mean()]
  zoom_lvl = 19 if lote_sel != "Todos" else 15

  # --- MÓDULOS SUPERPUESTOS (CLIMA, SUELO, VIGOR, CAPAS) ---
  m1, m2, m3, m4 = st.columns(4)
  with m1:
    with st.popover("🌦️ Clima y Temp.", use_container_width=True):
      host_clima = "api." + "open-meteo.com"
      try:
        rc = requests.get(
            f"https://{host_clima}/v1/forecast?latitude={round(centro[0],5)}&longitude={round(centro[1],5)}&current=temperature_2m&daily=temperature_2m_min,temperature_2m_max,precipitation_sum,et0_fao_evapotranspiration&past_days=15&forecast_days=1&timezone=auto",
            timeout=8,
        ).json()
        t_act = round(rc["current"]["temperature_2m"])
        t_min = round(rc["daily"]["temperature_2m_min"][-1])
        t_max = round(rc["daily"]["temperature_2m_max"][-1])
        ll = round(sum(filter(None, rc["daily"]["precipitation_sum"][:-1])), 1)
        et = round(
            sum(filter(None, rc["daily"]["et0_fao_evapotranspiration"][:-1])),
            1,
        )
        st.metric("Temperatura Actual", f"{t_act}°C", f"{t_min}° – {t_max}°C")
        st.metric("Lluvia (15 días)", f"{ll} mm", f"Balance: {ll - et:.1f} mm")
      except Exception:
        st.write("Clima no disponible sin conexión.")

  with m2:
    with st.popover("🌱 Suelo (0-30cm)", use_container_width=True):
      suelo = obtener_suelo_soilgrids(round(centro[0], 4), round(centro[1], 4))
      st.metric("pH del Suelo", f"{suelo['pH']}")
      st.write(
          f"*Arcilla:* {suelo['Arcilla %']}% | *Arena:* {suelo['Arena %']}%"
      )
      st.write(f"*Carbono Orgánico:* {suelo['Carbono Org (g/kg)']} g/kg")

  with m3:
    with st.popover("🛰️ Vigor Satélite", use_container_width=True):
      sw_vigor = st.toggle("Activar Vigor (NDVI)", value=False)
      anio_vigor = st.selectbox(
          "Imagen:", ["Última limpia", "2026", "2025", "2024"]
      )
      opacidad_ndvi = st.slider("Opacidad:", 0.2, 1.0, 0.6)

  with m4:
    with st.popover("🗂️ Capas", use_container_width=True):
      mapa_base = st.radio(
          "Mapa Base:", ["Satélite Google", "Oscuro", "Calles"]
      )
      sw_lotes = st.toggle("Bordes de Lotes", value=True)
      sw_censadas = st.toggle("Palmas Marcadas", value=True)
      sw_vias = st.toggle(
          f"Canales y Vías ({metros_vias} m)", value=(gdf_gpx is not None)
      )

  # --- CONSTRUCCIÓN DEL MAPA SATELITAL ---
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

  # Botón GPS en vivo
  LocateControl(auto_start=False, strings={"title": "GPS"}).add_to(mapa)

  # Capa Vigor NDVI
  if sw_vigor:
    bounds = tuple(gdf_lotes.total_bounds)
    img_ndvi, _ = obtener_ndvi_sentinel(
        bounds, gdf_lotes[["geometry"]].to_json(), anio_vigor
    )
    if img_ndvi:
      folium.raster_layers.ImageOverlay(
          image=img_ndvi,
          bounds=[[bounds[1], bounds[0]], [bounds[3], bounds[2]]],
          opacity=opacidad_ndvi,
      ).add_to(mapa)

  # Capa Lotes
  if sw_lotes:
    for _, row in gdf_lotes.iterrows():
      es_sel = row["Name"] == lote_sel
      folium.GeoJson(
          row.geometry,
          style_function=lambda x, s=es_sel: {
              "fillColor": "none",
              "color": "#00e676" if s else "#69f0ae",
              "weight": 3 if s else 1.5,
          },
          tooltip=f"{row['Name']} ({row['Hectareas']} Ha)",
      ).add_to(mapa)

  # Capa Canales / Vías
  if sw_vias and gdf_gpx is not None:
    folium.GeoJson(
        gdf_gpx,
        style_function=lambda x: {
            "color": "#7c4dff",
            "weight": 4,
            "dashArray": "8, 6",
        },
        tooltip=f"Canal / Vía ({metros_vias} m)",
    ).add_to(mapa)

  # Capa Palmas ya confirmadas
  if sw_censadas:
    for p in st.session_state.palmas_censadas:
      color_p = (
          "#00e676"
          if p["Estado"] == "Sana"
          else ("#ffea00" if p["Estado"] == "Resiembra" else "#ff1744")
      )
      folium.CircleMarker(
          location=[p["Lat"], p["Lon"]],
          radius=4,
          color="#ffffff",
          weight=1,
          fill=True,
          fill_color=color_p,
          fill_opacity=1.0,
          tooltip=f"{p['Codigo']} ({p['Estado']})",
      ).add_to(mapa)

  # Mira objetivo donde el usuario acaba de tocar (antes de confirmar)
  if st.session_state.punto_pendiente is not None:
    pp = st.session_state.punto_pendiente
    folium.CircleMarker(
        location=[pp["lat"], pp["lng"]],
        radius=9,
        color="#00e676",
        weight=3,
        fill=True,
        fill_color="#00e676",
        fill_opacity=0.35,
    ).add_to(mapa)

  # Renderizar mapa y escuchar toque en pantalla
  salida = st_folium(mapa, width=900, height=450)

  if salida and salida.get("last_clicked"):
    clic = salida["last_clicked"]
    if clic != st.session_state.ultimo_clic_raw:
      st.session_state.ultimo_clic_raw = clic
      st.session_state.punto_pendiente = clic
      st.rerun()

  # --- TARJETA INFERIOR: "MARCAR PALMA AQUÍ" (ESTILO CAPTURA) ---
  if st.session_state.punto_pendiente is not None:
    linea = st.session_state.linea_actual
    en_linea = [
        p
        for p in st.session_state.palmas_censadas
        if p["Linea"] == linea and p["Lote"] == lote_sel
    ]
    num_siguiente = len(en_linea) + 1
    codigo_nuevo = f"L{linea}·{num_siguiente}"
    texto_anterior = (
        f", después de L{linea}·{num_siguiente - 1}" if num_siguiente > 1 else ""
    )

    st.markdown("<div class='bottom-sheet'>", unsafe_allow_html=True)
    st.markdown(f"#### 🎯 Marcar palma aquí")
    st.caption(f"Queda como *{codigo_nuevo}*{texto_anterior}")

    # Selector - LÍNEA 1 +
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

    # Selector Sana / Resiembra / Falla
    estado_palma = st.radio(
        "Estado:",
        ["Sana", "Resiembra", "Falla"],
        horizontal=True,
        label_visibility="collapsed",
    )

    # Botones Cancelar y Marcar L1·14
    cb1, cb2 = st.columns([1, 1.6])
    with cb1:
      if st.button("Cancelar", use_container_width=True):
        st.session_state.punto_pendiente = None
        st.rerun()
    with cb2:
      if st.button(
          f"✅ Marcar {codigo_nuevo}", type="primary", use_container_width=True
      ):
        st.session_state.palmas_censadas.append({
            "Codigo": codigo_nuevo,
            "Lote": lote_sel,
            "Linea": linea,
            "Numero": num_siguiente,
            "Estado": estado_palma,
            "Lat": round(st.session_state.punto_pendiente["lat"], 6),
            "Lon": round(st.session_state.punto_pendiente["lng"], 6),
            "Fecha": datetime.now().strftime("%d/%m/%Y %H:%M"),
        })
        st.session_state.punto_pendiente = None
        st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)
  else:
    st.caption(
        "👆 Toca sobre cualquier palma o espacio en el mapa satelital para"
        " abrir el marcador de línea."
    )

# ==========================================
# VISTA 3: GERENCIA Y EXPORTACIÓN
# ==========================================
elif nav == "📋 Gerencia":
  st.markdown(f"### 📋 Reporte Gerencial — {st.session_state.finca_nombre}")

  if st.session_state.palmas_censadas:
    df_censo = pd.DataFrame(st.session_state.palmas_censadas)
    k1, k2, k3 = st.columns(3)
    k1.metric("Sanas", len(df_censo[df_censo["Estado"] == "Sana"]))
    k2.metric("Resiembras", len(df_censo[df_censo["Estado"] == "Resiembra"]))
    k3.metric("Fallas", len(df_censo[df_censo["Estado"] == "Falla"]))

    st.dataframe(df_censo, use_container_width=True)
    st.download_button(
        "📥 Descargar Censo de Palmas por Línea (CSV para QGIS / Excel)",
        df_censo.to_csv(index=False).encode("utf-8"),
        f"Censo_{st.session_state.finca_nombre}.csv",
        "text/csv",
    )

  st.divider()
  res = []
  for _, row in gdf_lotes.iterrows():
    ha = row["Hectareas"]
    teo = int(round(ha * st.session_state.densidad))
    res.append({"Lote": row["Name"], "Área (Ha)": ha, "Palmas Teóricas": teo})
  st.dataframe(pd.DataFrame(res), use_container_width=True)