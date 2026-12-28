import base64
from datetime import datetime
from io import BytesIO
import folium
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

st.set_page_config(page_title="AgroPalma Pro v3.0", layout="wide")
st.title("🌴 AgroPalma Pro v3.0 — Satélite Histórico, Clima y Gerencia")

# --- BARRA LATERAL ---
with st.sidebar:
  st.header("⚙️ Configuración Agronómica")
  nombre_finca = st.text_input("Nombre de la Finca:", "Finca Delirio")
  marco = st.selectbox(
      "Marco de plantación:",
      ["9.0 x 9.0 m (143 palmas/ha)", "8.8 x 8.8 m (149 palmas/ha)"],
  )
  densidad_teorica = 143 if "9.0" in marco else 149
  dias_clima = st.slider("Días a consultar (Clima):", 5, 60, 15)

  st.divider()
  st.header("🛰️ Satélite Histórico (Sentinel-2)")
  anio_sat = st.slider("Selecciona el Año a visualizar:", 2016, 2026, 2025)
  capa_sat = st.radio(
      "Capa Satelital:",
      ["Salud Foliar (NDVI)", "Color Real (RGB)", "Humedad en Copa (NDWI)"],
  )

  st.divider()
  st.header("📂 Carga de Capas")
  archivo_kml = st.file_uploader("1. Polígonos de Lotes (.kml)", type=["kml"])
  archivo_palmas = st.file_uploader(
      "2. Conteo de Palmas (.kml / .geojson)", type=["kml", "geojson"]
  )
  archivo_cyber = st.file_uploader(
      "3. Datos CyberTracker (.csv / .kml)", type=["csv", "kml"]
  )
  archivo_gpx = st.file_uploader(
      "4. Ruta A-GPS Tracker (.gpx)", type=["gpx"]
  )

@st.cache_data(show_spinner=False)
def obtener_capa_satelital(bounds_wgs84, geom_wgs84_json, anio, tipo_capa):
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
    return None, None, None

  mejor_item = sorted(items, key=lambda x: x.properties["eo:cloud_cover"])[0]
  fecha_img = mejor_item.datetime.strftime("%d/%m/%Y")
  nubes = round(mejor_item.properties["eo:cloud_cover"], 1)

  gdf_clip = gpd.read_file(geom_wgs84_json)

  def leer_banda(nombre_banda):
    href = mejor_item.assets[nombre_banda].href
    with rasterio.open(href) as src:
      gdf_proj = gdf_clip.to_crs(src.crs)
      out_img, _ = mask(src, gdf_proj.geometry, crop=True)
      return out_img[0].astype("float32")

  if tipo_capa == "Salud Foliar (NDVI)":
    b8 = leer_banda("B08")
    b4 = leer_banda("B04")
    denom = b8 + b4
    indice = np.where(denom == 0, np.nan, (b8 - b4) / denom)
    fig, ax = plt.subplots(figsize=(6, 6), dpi=150)
    ax.axis("off")
    ax.imshow(indice, cmap="RdYlGn", vmin=0.2, vmax=0.85)
  elif tipo_capa == "Humedad en Copa (NDWI)":
    b8 = leer_banda("B08")
    b11 = leer_banda("B11")
    denom = b8 + b11
    indice = np.where(denom == 0, np.nan, (b8 - b11) / denom)
    fig, ax = plt.subplots(figsize=(6, 6), dpi=150)
    ax.axis("off")
    ax.imshow(indice, cmap="YlGnBu", vmin=-0.2, vmax=0.45)
  else:
    r = np.clip(leer_banda("B04") / 2500.0, 0, 1)
    g = np.clip(leer_banda("B03") / 2500.0, 0, 1)
    b = np.clip(leer_banda("B02") / 2500.0, 0, 1)
    rgb = np.dstack((r, g, b))
    alpha = np.where((r == 0) & (g == 0) & (b == 0), 0.0, 1.0)
    rgba = np.dstack((rgb, alpha))
    fig, ax = plt.subplots(figsize=(6, 6), dpi=150)
    ax.axis("off")
    ax.imshow(rgba)

  buf = BytesIO()
  plt.savefig(
      buf, format="png", bbox_inches="tight", pad_inches=0, transparent=True
  )
  plt.close(fig)
  img_b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
  return f"data:image/png;base64,{img_b64}", fecha_img, nubes

if archivo_kml is not None:
  gdf_lotes = gpd.read_file(archivo_kml, driver="KML").to_crs(epsg=4326)
  gdf_metric = gdf_lotes.to_crs(epsg=3857)
  gdf_lotes["Hectareas"] = (gdf_metric.geometry.area / 10000).round(2)
  gdf_lotes["lat"] = gdf_lotes.geometry.centroid.y
  gdf_lotes["lon"] = gdf_lotes.geometry.centroid.x

  gdf_palmas = None
  if archivo_palmas is not None:
    if archivo_palmas.name.endswith(".kml"):
      gdf_palmas = gpd.read_file(archivo_palmas, driver="KML").to_crs(epsg=4326)
    else:
      gdf_palmas = gpd.read_file(archivo_palmas).to_crs(epsg=4326)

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

  registros = []
  with st.spinner("Procesando clima satelital e indicadores por lote..."):
    for idx, row in gdf_lotes.iterrows():
      nombre = row.get("Name", f"Lote {idx + 1}")
      ha = row["Hectareas"]
      palmas_teoricas = int(round(ha * densidad_teorica))
      lat, lon = round(row["lat"], 5), round(row["lon"], 5)

      if gdf_palmas is not None:
        palmas_reales = int(gdf_palmas.within(row.geometry).sum())
        fallas = max(0, palmas_teoricas - palmas_reales)
        pct_poblacion = (
            round((palmas_reales / palmas_teoricas) * 100, 1)
            if palmas_teoricas > 0
            else 0
        )
      else:
        palmas_reales = palmas_teoricas
        fallas = 0
        pct_poblacion = 100.0

      incidencias_ct = (
          int(gdf_cyber.within(row.geometry).sum())
          if gdf_cyber is not None
          else 0
      )

      host_clima = "api." + "open-meteo.com"
      url = (
          f"https://{host_clima}/v1/forecast"
          f"?latitude={lat}&longitude={lon}"
          "&daily=precipitation_sum,et0_fao_evapotranspiration,temperature_2m_max"
          f"&past_days={dias_clima}&forecast_days=1&timezone=auto"
      )
      try:
        r = requests.get(url, timeout=15)
        resp = r.json() if r.status_code == 200 else {}
      except Exception:
        resp = {}

      if "daily" in resp:
        lluvia = sum(filter(None, resp["daily"]["precipitation_sum"][:-1]))
        et0 = sum(
            filter(None, resp["daily"]["et0_fao_evapotranspiration"][:-1])
        )
        balance = lluvia - et0
      else:
        lluvia, et0, balance = 0.0, 0.0, 0.0

      estado_hidrico = (
          "Crítico (Riego)"
          if balance < -40
          else ("Moderado" if balance < -15 else "Óptimo")
      )

      registros.append({
          "Lote": nombre,
          "Área (Ha)": ha,
          "Palmas Teóricas": palmas_teoricas,
          "Palmas Reales": palmas_reales,
          "Fallas": fallas,
          "% Población": pct_poblacion,
          "Eventos CyberTracker": incidencias_ct,
          f"Lluvia ({dias_clima}d) mm": round(lluvia, 1),
          f"ET0 ({dias_clima}d) mm": round(et0, 1),
          "Balance (mm)": round(balance, 1),
          "Estado Hídrico": estado_hidrico,
      })

  df_general = pd.DataFrame(registros)

  k1, k2, k3, k4, k5 = st.columns(5)
  k1.metric("Área Total", f"{df_general['Área (Ha)'].sum():.2f} Ha")
  k2.metric("Palmas Inventariadas", f"{df_general['Palmas Reales'].sum():,}")
  k3.metric("Total Fallas", f"{df_general['Fallas'].sum():,}")
  k4.metric("Eventos Campo", f"{df_general['Eventos CyberTracker'].sum()}")
  k5.metric("Balance Hídrico", f"{df_general['Balance (mm)'].mean():.1f} mm")

  tab1, tab2, tab3 = st.tabs([
      f"🛰️ Satélite Histórico ({anio_sat})",
      "🗺️ Mapa Operativo y Clima",
      "📊 Reporte Gerencial",
  ])

  with tab1:
    st.subheader(
        f"Evolución Satelital Sentinel-2 — Año {anio_sat} ({capa_sat})"
    )
    bounds = tuple(gdf_lotes.total_bounds)
    with st.spinner(
        f"Descargando imagen satelital Sentinel-2 del año {anio_sat}..."
    ):
      img_url, fecha_captura, pct_nubes = obtener_capa_satelital(
          bounds, gdf_lotes[["geometry"]].to_json(), anio_sat, capa_sat
      )

    if img_url is not None:
      st.caption(
          f"📅 *Fecha de captura satelital:* {fecha_captura} | ☁️"
          f" *Nubosidad en escena:* {pct_nubes}% | 🟢 Verde = Vigor alto / 🔴"
          " Rojo = Estrés o baja cobertura"
      )
      centro = [gdf_lotes["lat"].mean(), gdf_lotes["lon"].mean()]
      mapa_sat = folium.Map(location=centro, zoom_start=14)

      host_sat = "server." + "arcgisonline.com"
      folium.TileLayer(
          tiles=(
              f"https://{host_sat}/ArcGIS/rest/services/"
              "World_Imagery/MapServer/tile/{z}/{y}/{x}"
          ),
          attr="Esri",
          name="Base Satélite",
      ).add_to(mapa_sat)

      folium.raster_layers.ImageOverlay(
          image=img_url,
          bounds=[[bounds[1], bounds[0]], [bounds[3], bounds[2]]],
          opacity=0.85,
          name=f"{capa_sat} {anio_sat}",
      ).add_to(mapa_sat)

      for idx, row in gdf_lotes.iterrows():
        nombre = row.get("Name", f"Lote {idx + 1}")
        folium.GeoJson(
            row.geometry,
            style_function=lambda x: {
                "fillColor": "none",
                "color": "#00e5ff",
                "weight": 2,
            },
            tooltip=f"{nombre} ({row['Hectareas']} Ha)",
        ).add_to(mapa_sat)

      st_folium(mapa_sat, width=1100, height=520)
    else:
      st.warning(
          f"No se encontraron imágenes sin nubes para el año {anio_sat}. Prueba"
          " mover el deslizador a otro año."
      )

  with tab2:
    centro = [gdf_lotes["lat"].mean(), gdf_lotes["lon"].mean()]
    mapa = folium.Map(location=centro, zoom_start=14)
    host_sat = "server." + "arcgisonline.com"
    tiles_sat = (
        f"https://{host_sat}/ArcGIS/rest/services/"
        "World_Imagery/MapServer/tile/{z}/{y}/{x}"
    )
    folium.TileLayer(
        tiles=tiles_sat, attr="Esri", name="Satélite", overlay=False
    ).add_to(mapa)

    for idx, row in gdf_lotes.iterrows():
      datos_lote = df_general.iloc[idx]
      bal = datos_lote["Balance (mm)"]
      color_lote = (
          "#d32f2f" if bal < -40 else ("#fbc02d" if bal < -15 else "#2e7d32")
      )
      folium.GeoJson(
          row.geometry,
          style_function=lambda x, c=color_lote: {
              "fillColor": c,
              "color": "#ffffff",
              "weight": 2,
              "fillOpacity": 0.35,
          },
          tooltip=(
              f"<b>{datos_lote['Lote']}</b> ({datos_lote['Área (Ha)']} Ha)<br>"
              f"Palmas: {datos_lote['Palmas Reales']} | Fallas: {datos_lote['Fallas']}<br>"
              f"Balance Hídrico: {bal} mm"
          ),
      ).add_to(mapa)

    if archivo_gpx is not None:
      gdf_gpx = gpd.read_file(archivo_gpx, layer="tracks")
      folium.GeoJson(
          gdf_gpx,
          style_function=lambda x: {"color": "#00e5ff", "weight": 4},
          tooltip="Recorrido A-GPS",
      ).add_to(mapa)

    if gdf_cyber is not None:
      for _, pt in gdf_cyber.iterrows():
        folium.CircleMarker(
            location=[pt.geometry.y, pt.geometry.x],
            radius=5,
            color="#ff1744",
            fill=True,
            fill_opacity=0.9,
            tooltip="Registro CyberTracker",
        ).add_to(mapa)

    st_folium(mapa, width=1100, height=520)

  with tab3:
    st.subheader(f"📋 Consolidado Gerencial — {nombre_finca}")
    st.dataframe(df_general, use_container_width=True)

    c1, c2 = st.columns(2)
    with c1:
      csv = df_general.to_csv(index=False).encode("utf-8")
      st.download_button(
          "📥 Descargar Excel (CSV)",
          csv,
          f"Reporte_{nombre_finca.replace(' ', '_')}.csv",
          "text/csv",
          use_container_width=True,
      )
    with c2:
      fecha_hoy = datetime.now().strftime("%d/%m/%Y %H:%M")
      tabla_html = df_general.to_html(index=False, border=1)
      html_gerencial = f"""
      <html><head><meta charset='utf-8'><style>
        body {{ font-family: Arial, sans-serif; margin: 30px; color: #222; }}
        h1 {{ color: #1b5e20; border-bottom: 3px solid #1b5e20; padding-bottom: 8px; }}
        table {{ width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 15px; }}
        th {{ background-color: #2e7d32; color: white; padding: 8px; }}
        td {{ padding: 6px; text-align: center; border: 1px solid #ddd; }}
      </style></head><body>
      <h1>Informe Gerencial Agronómico — {nombre_finca}</h1>
      <p><strong>Fecha:</strong> {fecha_hoy} | <strong>Marco:</strong> {marco} | <strong>Año Satelital:</strong> {anio_sat}</p>
      {tabla_html}
      </body></html>
      """
      st.download_button(
          "📄 Descargar Informe Gerencial (HTML / PDF)",
          html_gerencial.encode("utf-8"),
          f"Informe_{nombre_finca.replace(' ', '_')}.html",
          "text/html",
          use_container_width=True,
      )
else:
  st.info(
      "👈 Sube tu archivo *DELIRIO LOTES.kml* en el panel izquierdo para"
      " comenzar."
  )