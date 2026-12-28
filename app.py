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
    page_title="AgroPalma Pro v4.0", layout="wide", initial_sidebar_state="collapsed"
)

# Inicializar memoria de puntos marcados al tocar el mapa
if "puntos_marcados" not in st.session_state:
  st.session_state.puntos_marcados = []

# --- BARRA LATERAL (CONFIGURACIÓN Y ARCHIVOS) ---
with st.sidebar:
  st.header("⚙️ Finca y Parámetros")
  nombre_finca = st.text_input("Finca:", "Delirio")
  marco = st.selectbox(
      "Marco de plantación:",
      ["9.0 x 9.0 m (143 palmas/ha)", "8.8 x 8.8 m (149 palmas/ha)"],
  )
  densidad_teorica = 143 if "9.0" in marco else 149
  dias_clima = st.slider("Historial Clima (días):", 5, 60, 15)

  st.divider()
  st.header("📂 Subir Archivos")
  archivo_kml = st.file_uploader("1. Lotes (.kml)", type=["kml"])
  archivo_palmas = st.file_uploader(
      "2. Puntos de Palmas (.kml / .geojson)", type=["kml", "geojson"]
  )
  archivo_cyber = st.file_uploader(
      "3. CyberTracker (.csv / .kml)", type=["csv", "kml"]
  )
  archivo_gpx = st.file_uploader(
      "4. Track A-GPS (.gpx)", type=["gpx"]
  )

  st.divider()
  st.header("🛰️ Capa Satelital Sentinel-2")
  ver_sentinel = st.checkbox("Activar capa NDVI / Histórico", value=False)
  anio_sat = st.slider("Año histórico:", 2016, 2026, 2025)
  capa_sat = st.radio(
      "Índice:", ["Salud Foliar (NDVI)", "Humedad en Copa (NDWI)"]
  )
  opacidad_sat = st.slider("Transparencia capa:", 0.1, 1.0, 0.65)

@st.cache_data(show_spinner=False)
def obtener_capa_sentinel(bounds_wgs84, geom_wgs84_json, anio, tipo_capa):
  host_mpc = "planetarycomputer." + "microsoft.com"
  catalog = pystac_client.Client.open(
      f"https://{host_mpc}/api/stac/v1",
      modifier=planetary_computer.sign_inplace,
  )
  search = catalog.search(
      collections=["sentinel-2-l2a"],
      bbox=bounds_wgs84,
      datetime=f"{anio}-01-01/{anio}-12-31",
      query={"eo:cloud_cover": {"lt": 20}},
  )
  items = list(search.items())
  if not items:
    return None, None

  mejor_item = sorted(items, key=lambda x: x.properties["eo:cloud_cover"])[0]
  fecha_img = mejor_item.datetime.strftime("%d/%m/%Y")
  gdf_clip = gpd.read_file(geom_wgs84_json)

  def leer_banda(nombre_banda):
    href = mejor_item.assets[nombre_banda].href
    with rasterio.open(href) as src:
      gdf_proj = gdf_clip.to_crs(src.crs)
      out_img, _ = mask(src, gdf_proj.geometry, crop=True)
      return out_img[0].astype("float32")

  b8 = leer_banda("B08")
  b_otra = (
      leer_banda("B04")
      if tipo_capa == "Salud Foliar (NDVI)"
      else leer_banda("B11")
  )
  denom = b8 + b_otra
  indice = np.where(denom == 0, np.nan, (b8 - b_otra) / denom)
  cmap = "RdYlGn" if tipo_capa == "Salud Foliar (NDVI)" else "YlGnBu"
  vmin, vmax = (0.2, 0.85) if tipo_capa == "Salud Foliar (NDVI)" else (-0.2, 0.45)

  fig, ax = plt.subplots(figsize=(6, 6), dpi=150)
  ax.axis("off")
  ax.imshow(indice, cmap=cmap, vmin=vmin, vmax=vmax)
  buf = BytesIO()
  plt.savefig(
      buf, format="png", bbox_inches="tight", pad_inches=0, transparent=True
  )
  plt.close(fig)
  img_b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
  return f"data:image/png;base64,{img_b64}", fecha_img

# --- FLUJO PRINCIPAL ---
if archivo_kml is not None:
  gdf_lotes = gpd.read_file(archivo_kml, driver="KML").to_crs(epsg=4326)
  gdf_metric = gdf_lotes.to_crs(epsg=3857)
  gdf_lotes["Hectareas"] = (gdf_metric.geometry.area / 10000).round(2)
  gdf_lotes["lat"] = gdf_lotes.geometry.centroid.y
  gdf_lotes["lon"] = gdf_lotes.geometry.centroid.x
  if "Name" not in gdf_lotes.columns:
    gdf_lotes["Name"] = [f"Lote {i+1}" for i in range(len(gdf_lotes))]

  # --- BARRA SUPERIOR ESTILO MÓVIL (FINCA > LOTE > MARCADAS > CLIMA) ---
  c_top1, c_top2, c_top3, c_top4 = st.columns([1.4, 1, 1, 1])
  with c_top1:
    lista_lotes = ["Todos los lotes"] + gdf_lotes["Name"].tolist()
    lote_activo = st.selectbox(
        f"🌴 Finca {nombre_finca} > Lote:", lista_lotes
    )
  with c_top2:
    tipo_marca = st.selectbox(
        "✏️ Al tocar el mapa marcar:",
        ["Falla / Espacio vacío", "Palma Enferma (PC)", "Resiembra", "Punto Control"],
    )
  with c_top3:
    st.metric("📍 Marcadas en campo", f"{len(st.session_state.puntos_marcados)}")
  with c_top4:
    if st.button("🗑️ Limpiar marcadas", use_container_width=True):
      st.session_state.puntos_marcados = []
      st.rerun()

  # Filtrar vista si eligió un lote específico (ej. Lote 15)
  if lote_activo != "Todos los lotes":
    gdf_vista = gdf_lotes[gdf_lotes["Name"] == lote_activo]
    zoom_inicial = 17
  else:
    gdf_vista = gdf_lotes
    zoom_inicial = 15

  centro_mapa = [gdf_vista["lat"].mean(), gdf_vista["lon"].mean()]

  # Consultar Clima rápido del lote activo
  host_clima = "api." + "open-meteo.com"
  url_clima = (
      f"https://{host_clima}/v1/forecast"
      f"?latitude={round(centro_mapa[0], 5)}&longitude={round(centro_mapa[1], 5)}"
      "&current=temperature_2m"
      "&daily=precipitation_sum,et0_fao_evapotranspiration,temperature_2m_min,temperature_2m_max"
      f"&past_days={dias_clima}&forecast_days=1&timezone=auto"
  )
  try:
    resp_c = requests.get(url_clima, timeout=10).json()
    temp_actual = resp_c.get("current", {}).get("temperature_2m", "--")
    t_min = resp_c.get("daily", {}).get("temperature_2m_min", ["--"])[-1]
    t_max = resp_c.get("daily", {}).get("temperature_2m_max", ["--"])[-1]
    lluvia_acum = sum(
        filter(None, resp_c.get("daily", {}).get("precipitation_sum", [0])[:-1])
    )
    et0_acum = sum(
        filter(
            None,
            resp_c.get("daily", {}).get("et0_fao_evapotranspiration", [0])[:-1],
        )
    )
    st.caption(
        f"🌡️ *Clima en {lote_activo}:* {temp_actual}°C (Mín {t_min}° / Máx"
        f" {t_max}°) | 💧 *Lluvia ({dias_clima}d):* {lluvia_acum:.1f} mm |"
        f" ☀️ *ET0:* {et0_acum:.1f} mm | ⚖️ *Balance:*"
        f" {lluvia_acum - et0_acum:.1f} mm"
    )
  except Exception:
    pass

  # Leer Capas Opcionales
  gdf_palmas = None
  if archivo_palmas is not None:
    gdf_palmas = (
        gpd.read_file(archivo_palmas, driver="KML").to_crs(epsg=4326)
        if archivo_palmas.name.endswith(".kml")
        else gpd.read_file(archivo_palmas).to_crs(epsg=4326)
    )

  gdf_cyber = None
  if archivo_cyber is not None:
    if archivo_cyber.name.endswith(".kml"):
      gdf_cyber = gpd.read_file(archivo_cyber, driver="KML").to_crs(epsg=4326)
    else:
      df_ct = pd.read_csv(archivo_cyber)
      col_lat = [c for c in df_ct.columns if "lat" in c.lower()]
      col_lon = [c for c in df_ct.columns if "lon" in c.lower()]
      if col_lat and col_lon:
        gdf_cyber = gpd.GeoDataFrame(
            df_ct,
            geometry=gpd.points_from_xy(df_ct[col_lon[0]], df_ct[col_lat[0]]),
            crs="EPSG:4326",
        )

  # --- CONSTRUIR MAPA INTERACTIVO CON GOOGLE SATELLITE + GPS + CAPAS ---
  mapa = folium.Map(
      location=centro_mapa, zoom_start=zoom_inicial, max_zoom=21
  )

  # 1. Capa Base: Google Satellite Alta Resolución (para ver copas de palma)
  host_google = "mt1." + "google.com"
  folium.TileLayer(
      tiles=f"https://{host_google}/vt/lyrs=s&x={{x}}&y={{y}}&z={{z}}",
      attr="Google Satellite",
      name="🛰️ Satélite Google (Alta Res.)",
      max_zoom=21,
      overlay=False,
  ).add_to(mapa)

  # 2. Capa Base Alternativa: Esri World Imagery
  host_esri = "server." + "arcgisonline.com"
  folium.TileLayer(
      tiles=f"https://{host_esri}/ArcGIS/rest/services/World_Imagery/MapServer/tile/{{z}}/{{y}}/{{x}}",
      attr="Esri",
      name="🌍 Satélite Esri",
      max_zoom=20,
      overlay=False,
  ).add_to(mapa)

  # Botón GPS en vivo en el mapa ("Prender GPS")
  LocateControl(
      auto_start=False,
      strings={"title": "Activar mi ubicación GPS en campo"},
  ).add_to(mapa)

  # 3. Capa Sentinel-2 NDVI/NDWI (si está activada)
  if ver_sentinel:
    bounds = tuple(gdf_lotes.total_bounds)
    img_url, fecha_captura = obtener_capa_sentinel(
        bounds, gdf_lotes[["geometry"]].to_json(), anio_sat, capa_sat
    )
    if img_url:
      folium.raster_layers.ImageOverlay(
          image=img_url,
          bounds=[[bounds[1], bounds[0]], [bounds[3], bounds[2]]],
          opacity=opacidad_sat,
          name=f"📊 {capa_sat} ({fecha_captura})",
          show=True,
      ).add_to(mapa)

  # 4. Capa Polígonos de Lotes
  capa_lotes_fg = folium.FeatureGroup(name="🟩 Lotes KML", show=True)
  for idx, row in gdf_lotes.iterrows():
    es_seleccionado = row["Name"] == lote_activo
    folium.GeoJson(
        row.geometry,
        style_function=lambda x, sel=es_seleccionado: {
            "fillColor": "none",
            "color": "#00e676" if sel else "#00e5ff",
            "weight": 3.5 if sel else 2,
        },
        tooltip=f"{row['Name']} ({row['Hectareas']} Ha)",
    ).add_to(capa_lotes_fg)
  capa_lotes_fg.add_to(mapa)

  # 5. Capa Palmas Inventariadas (si se subió archivo)
  if gdf_palmas is not None:
    capa_palmas_fg = folium.FeatureGroup(
        name=f"🌴 Palmas ({len(gdf_palmas)})", show=True
    )
    for _, pt in gdf_palmas.iterrows():
      g = pt.geometry.centroid if pt.geometry.geom_type != "Point" else pt.geometry
      folium.CircleMarker(
          location=[g.y, g.x],
          radius=2.5,
          color="#76ff03",
          fill=True,
          fill_opacity=0.8,
      ).add_to(capa_palmas_fg)
    capa_palmas_fg.add_to(mapa)

  # 6. Capa Puntos Marcados en Vivo por el Usuario
  if st.session_state.puntos_marcados:
    capa_marcadas_fg = folium.FeatureGroup(
        name=f"📍 Marcadas ({len(st.session_state.puntos_marcados)})", show=True
    )
    for m in st.session_state.puntos_marcados:
      folium.CircleMarker(
          location=[m["Latitud"], m["Longitud"]],
          radius=5,
          color="#ffea00",
          fill=True,
          fill_color="#ff3d00",
          fill_opacity=0.95,
          tooltip=f"{m['Tipo']} ({m['Lote']})",
      ).add_to(capa_marcadas_fg)
    capa_marcadas_fg.add_to(mapa)

  # 7. Capa CyberTracker y A-GPS Tracker
  if gdf_cyber is not None:
    capa_ct_fg = folium.FeatureGroup(
        name=f"🔴 CyberTracker ({len(gdf_cyber)})", show=True
    )
    for _, pt in gdf_cyber.iterrows():
      g = pt.geometry.centroid if pt.geometry.geom_type != "Point" else pt.geometry
      folium.CircleMarker(
          location=[g.y, g.x], radius=5, color="#ff1744", fill=True
      ).add_to(capa_ct_fg)
    capa_ct_fg.add_to(mapa)

  if archivo_gpx is not None:
    archivo_gpx.seek(0)
    gdf_gpx = gpd.read_file(archivo_gpx, layer="tracks")
    capa_gpx_fg = folium.FeatureGroup(name="🔵 Track A-GPS", show=True)
    folium.GeoJson(
        gdf_gpx, style_function=lambda x: {"color": "#7c4dff", "weight": 4}
    ).add_to(capa_gpx_fg)
    capa_gpx_fg.add_to(mapa)

  # Botón de Control de Capas arriba a la derecha del mapa
  folium.LayerControl(collapsed=True).add_to(mapa)

  # Renderizar mapa y capturar clics/toques en pantalla
  salida_mapa = st_folium(mapa, width=1200, height=560)

  if salida_mapa and salida_mapa.get("last_clicked"):
    clic = salida_mapa["last_clicked"]
    nuevo_punto = {
        "Fecha": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "Finca": nombre_finca,
        "Lote": lote_activo,
        "Tipo": tipo_marca,
        "Latitud": round(clic["lat"], 6),
        "Longitud": round(clic["lng"], 6),
    }
    # Evitar duplicados si no se movió el clic
    if (
        not st.session_state.puntos_marcados
        or st.session_state.puntos_marcados[-1]["Latitud"]
        != nuevo_punto["Latitud"]
    ):
      st.session_state.puntos_marcados.append(nuevo_punto)
      st.rerun()

  # --- SECCIÓN INFERIOR: REFERENCIAS, EXPORTACIÓN Y REPORTE GERENCIAL ---
  with st.expander("📊 Ver Reporte Gerencial, Puntos Marcados y Descargas"):
    if st.session_state.puntos_marcados:
      st.subheader("📍 Puntos marcados en campo")
      df_marcadas = pd.DataFrame(st.session_state.puntos_marcados)
      st.dataframe(df_marcadas, use_container_width=True)
      st.download_button(
          "📥 Descargar Puntos Marcados (CSV para QGIS / Excel)",
          df_marcadas.to_csv(index=False).encode("utf-8"),
          f"Marcadas_{nombre_finca}.csv",
          "text/csv",
      )

    st.subheader("📋 Resumen Gerencial por Lote")
    resumen = []
    for idx, row in gdf_lotes.iterrows():
      ha = row["Hectareas"]
      teoricas = int(round(ha * densidad_teorica))
      reales = (
          int(gdf_palmas.within(row.geometry).sum())
          if gdf_palmas is not None
          else teoricas
      )
      resumen.append({
          "Lote": row["Name"],
          "Área (Ha)": ha,
          "Palmas Teóricas": teoricas,
          "Palmas Reales": reales,
          "Fallas": max(0, teoricas - reales),
      })
    df_res = pd.DataFrame(resumen)
    st.dataframe(df_res, use_container_width=True)
    st.download_button(
        "📥 Descargar Reporte Gerencial (CSV)",
        df_res.to_csv(index=False).encode("utf-8"),
        f"Reporte_Gerencial_{nombre_finca}.csv",
        "text/csv",
    )
else:
  st.info(
      "👈 Toca la flecha arriba a la izquierda (>) y sube tu archivo"
      " *DELIRIO LOTES.kml* para comenzar."
  )