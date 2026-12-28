import base64
from datetime import datetime, timedelta
from io import BytesIO
import json
import os
import tempfile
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
    page_title="AgroPalma Pro",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# --- ESTILO VISUAL OSCURO ESCRITORIO + MÓVIL ---
st.markdown(
    """
<style>
    .stApp { background-color: #12081e; color: #ffffff; }
    header[data-testid="stHeader"] { background: transparent; }
    .block-container { padding-top: 1rem; padding-bottom: 1rem; max-width: 98%; }
    .card-conteo {
        background: linear-gradient(135deg, #1b0f2e 0%, #24133d 100%);
        border: 1.5px solid #00e676; border-radius: 18px;
        padding: 14px 16px; margin-bottom: 10px;
    }
    .conteo-num {
        font-size: 36px; font-weight: 800; color: #00e676; line-height: 1.1;
    }
    .alert-card {
        background: #2b1224; border: 1.5px solid #ff5252; border-radius: 16px;
        padding: 12px 14px; margin-bottom: 10px; color: #ffcdd2; font-size: 13px;
    }
    .ok-card {
        background: #102a22; border: 1.5px solid #00e676; border-radius: 16px;
        padding: 12px 14px; margin-bottom: 10px; color: #b9f6ca; font-size: 13px;
    }
    .finca-item {
        background: #211238; border-left: 4px solid #00e676; border-radius: 12px;
        padding: 10px 12px; margin-bottom: 8px;
    }
    .bottom-sheet {
        background: #1b0e2e; border: 2px solid #00e676; border-radius: 18px;
        padding: 14px; margin-top: 6px;
    }
    .linea-box {
        background: #281642; border-radius: 10px; padding: 6px;
        text-align: center; font-weight: bold; font-size: 16px; color: #ffffff;
    }
    div[data-testid="stMetric"] {
        background: #221338; border: 1px solid #381e61;
        padding: 6px 10px; border-radius: 12px;
    }
</style>
""",
    unsafe_allow_html=True,
)

# --- CONEXIÓN A NUBE GITHUB (SINCRONIZACIÓN PC <-> TELÉFONO) ---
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
      st.error(f"❌ GitHub rechazó el guardado (Código {r_put.status_code}): {r_put.json().get('message', '')}")
      return False
  except Exception as e:
    st.error(f"❌ Error de red al guardar en nube: {e}")
    return False

# --- LECTOR NATIVO DE KML BLINDADO (PYOGRIO + FALLBACK XML) ---
def leer_kml_completo(kml_texto):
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
          if len(pts) >= 3:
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

def generar_svg_poligono(geom, color="#00e676"):
  try:
    minx, miny, maxx, maxy = geom.bounds
    w = max(maxx - minx, 1e-6)
    h = max(maxy - miny, 1e-6)
    poly = geom.geoms[0] if geom.geom_type == "MultiPolygon" else geom
    coords = list(poly.exterior.coords)
    pts_svg = " ".join(
        [f"{round(((x - minx) / w) * 32 + 4, 1)},{round((1 - (y - miny) / h) * 32 + 4, 1)}" for x, y in coords]
    )
    return f"<svg width='40' height='40' viewBox='0 0 40 40'><polygon points='{pts_svg}' fill='none' stroke='{color}' stroke-width='2.5'/></svg>"
  except Exception:
    return "🌴"

# --- IMPORTADOR NATIVO DE CSV DE VITAIA ---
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

# --- EXPORTADORES MULTI-APLICACIÓN ---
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

# --- CARGA INICIAL DESDE NUBE ---
if "nube_cargada" not in st.session_state:
  datos_nube = cargar_desde_nube()
  if datos_nube:
    raw_fincas = datos_nube.get("fincas_db", {})
    # Filtrar automáticamente entradas corruptas (como capturas de pantalla)
    st.session_state.fincas_db = {
        k: v for k, v in raw_fincas.items() if isinstance(v, str) and "<kml" in v.lower()
    }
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

# ==============================================================================
# VISTA 1: FINCAS DE ANDRUX (PANEL IZQUIERDO + MAPA GENERAL A LA DERECHA)
# ==============================================================================
if st.session_state.vista_app == "Fincas" or (
    not st.session_state.fincas_db and not st.session_state.palmas_db
):
  col_izq, col_der = st.columns([1.15, 2.85])

  with col_izq:
    st.markdown("## 🌴 Fincas de Andrux")
    st.caption(f"☁️ Estado nube: **{st.session_state.ultima_sync}**")

    if st.button("🔄 Recargar desde Nube (Sincronizar)", use_container_width=True):
      datos_frescos = cargar_desde_nube()
      if datos_frescos:
        raw_f = datos_frescos.get("fincas_db", {})
        st.session_state.fincas_db = {
            k: v for k, v in raw_f.items() if isinstance(v, str) and "<kml" in v.lower()
        }
        st.session_state.palmas_db = datos_frescos.get("palmas_db", [])
        st.session_state.casos_sanidad = datos_frescos.get("casos_sanidad", [])
        st.session_state.ultima_sync = datos_frescos.get("ultima_actualizacion", "")
        st.success("✅ Datos actualizados desde la nube.")
        st.rerun()
      else:
        st.warning("No se encontraron datos guardados aún en la nube.")

    resumen_fincas = []
    todos_gdfs = []
    for nom, kml_str in st.session_state.fincas_db.items():
      gdf_f = leer_kml_completo(kml_str)
      if not gdf_f.empty:
        gdf_f["Finca"] = nom
        todos_gdfs.append(gdf_f)
        p_finca = len(
            [p for p in st.session_state.palmas_db if p["Finca"].upper() == nom.upper()]
        )
        resumen_fincas.append({
            "Finca": nom,
            "Lotes": len(gdf_f),
            "Hectáreas": round(gdf_f["Ha"].sum(), 1),
            "Palmas": p_finca,
            "lat": gdf_f["lat"].mean(),
            "lon": gdf_f["lon"].mean(),
            "svg": generar_svg_poligono(gdf_f.geometry.unary_union),
        })

    if resumen_fincas:
      df_f = pd.DataFrame(resumen_fincas)
      st.caption(
          f"**{len(df_f)} fincas · {df_f['Lotes'].sum()} lotes ·"
          f" {df_f['Hectáreas'].sum():.1f} ha**"
      )
      if st.button("🗺️ Ir al Mapa de Lotes >", type="primary", use_container_width=True):
        st.session_state.vista_app = "Lote"
        st.rerun()

      busqueda = st.text_input(
          "🔍 Buscar finca o lote", placeholder="Buscar...", label_visibility="collapsed"
      )
      for _, rf in df_f.iterrows():
        if busqueda and busqueda.lower() not in rf["Finca"].lower():
          continue
        st.markdown(
            f"""<div class='finca-item'>
            <div style="display:flex; align-items:center; gap:10px;">
              <div>{rf['svg']}</div>
              <div>
                <div style="font-weight:bold; font-size:15px;">{rf['Finca'].upper()}</div>
                <div style="font-size:12px; color:#b388ff;">{rf['Lotes']} lotes · {rf['Hectáreas']} ha · {rf['Palmas']:,} palmas</div>
              </div>
            </div>
            </div>""",
            unsafe_allow_html=True,
        )

    st.divider()
    with st.expander("➕ Cargar KML de Fincas o CSV de VitaIA", expanded=not bool(resumen_fincas)):
      up_kml = st.file_uploader(
          "1. Seleccionar Lotes (.kml)", type=["kml"], accept_multiple_files=True
      )
      if up_kml and st.button("📥 Guardar KML en Nube", type="primary"):
        for f in up_kml:
          contenido_kml = f.getvalue().decode("utf-8", errors="ignore")
          if "<kml" in contenido_kml.lower():
            nom = f.name.replace(".kml", "").replace(".KML", "").replace("LOTES", "").strip()
            st.session_state.fincas_db[nom] = contenido_kml
          else:
            st.warning(f"El archivo {f.name} no es un KML válido.")
        with st.spinner("Subiendo KML a la nube..."):
          if guardar_en_nube():
            st.success("✅ ¡KML guardado y sincronizado en la nube!")
            st.rerun()

      up_vita = st.file_uploader(
          "2. Seleccionar Palmas VitaIA (.csv)", type=["csv"], accept_multiple_files=True
      )
      if up_vita and st.button("📥 Importar CSV y Sincronizar"):
        for fv in up_vita:
          p_n, c_n = importar_csv_vitaia(pd.read_csv(fv))
          st.session_state.palmas_db.extend(p_n)
          st.session_state.casos_sanidad.extend(c_n)
        with st.spinner("Sincronizando palmas en la nube..."):
          if guardar_en_nube():
            st.success("✅ ¡Palmas sincronizadas en la nube!")
            st.rerun()

    if st.session_state.fincas_db:
      with st.expander("🗑️ Administrar / Borrar Fincas"):
        finca_borrar = st.selectbox("Seleccionar finca:", list(st.session_state.fincas_db.keys()))
        if st.button("Eliminar finca seleccionada", use_container_width=True):
          del st.session_state.fincas_db[finca_borrar]
          guardar_en_nube()
          st.rerun()

  with col_der:
    if resumen_fincas:
      df_f = pd.DataFrame(resumen_fincas)
      mapa_g = folium.Map(
          location=[df_f["lat"].mean(), df_f["lon"].mean()], zoom_start=12
      )
      host_g = "mt1." + "google.com"
      folium.TileLayer(
          tiles=f"https://{host_g}/vt/lyrs=s&x={{x}}&y={{y}}&z={{z}}",
          attr="Google",
      ).add_to(mapa_g)

      for gdf_item in todos_gdfs:
        folium.GeoJson(
            gdf_item,
            style_function=lambda x: {
                "fillColor": "#00e5ff",
                "color": "#00e676",
                "weight": 2,
                "fillOpacity": 0.2,
            },
        ).add_to(mapa_g)

      for _, rf in df_f.iterrows():
        html_insignia = f"""
        <div style="background:#1b0e2e; border:1.5px solid #7c4dff; border-radius:14px;
                    padding:5px 10px; color:white; font-family:sans-serif; text-align:center;
                    width:145px; box-shadow:0 3px 10px rgba(0,0,0,0.7);">
          <div style="font-weight:bold; font-size:13px;">{rf['Finca']}</div>
          <div style="font-size:11px; color:#b388ff;">{rf['Lotes']} lotes · {rf['Hectáreas']} ha</div>
          <div style="font-size:15px; margin-top:2px;">🌴</div>
        </div>
        """
        folium.Marker(
            location=[rf["lat"], rf["lon"]], icon=folium.DivIcon(html=html_insignia)
        ).add_to(mapa_g)

      st_folium(mapa_g, width=1100, height=680, key="mapa_fincas_vista")
    else:
      st.info("👈 Sube tus archivos **.kml** en el panel izquierdo y haz clic en **Guardar KML en Nube**.")
  st.stop()

# ==============================================================================
# VISTA 2: MAPA OPERATIVO DE LOTE (PANEL IZQUIERDO + MAPA FULL A LA DERECHA)
# ==============================================================================
fincas_disp = list(st.session_state.fincas_db.keys())
if not fincas_disp and st.session_state.palmas_db:
  fincas_disp = sorted(list(set(p["Finca"] for p in st.session_state.palmas_db)))

if not fincas_disp:
  st.session_state.vista_app = "Fincas"
  st.rerun()

col_izq, col_der = st.columns([1.15, 2.85])

with col_izq:
  c_b1, c_b2 = st.columns([1, 1.3])
  with c_b1:
    if st.button("🌴 Fincas", use_container_width=True):
      st.session_state.vista_app = "Fincas"
      st.rerun()
  with c_b2:
    finca_sel = st.selectbox("Finca", fincas_disp, label_visibility="collapsed")

  tiene_kml = finca_sel in st.session_state.fincas_db
  if tiene_kml:
    gdf_lotes = leer_kml_completo(st.session_state.fincas_db[finca_sel])
    lista_lotes = gdf_lotes["Name"].tolist() if not gdf_lotes.empty else []
  else:
    gdf_lotes = gpd.GeoDataFrame()
    lista_lotes = sorted(
        list(set(p["Lote"] for p in st.session_state.palmas_db if p["Finca"] == finca_sel))
    )

  if not lista_lotes:
    st.warning("Esta finca no tiene lotes válidos. Regresa a Fincas para revisar el KML.")
    st.stop()

  lote_sel = st.selectbox("📍 Lote activo:", lista_lotes)

  palmas_lote = [
      p
      for p in st.session_state.palmas_db
      if p["Finca"].upper() == finca_sel.upper()
      and (
          p["Lote"].upper() == lote_sel.upper()
          or p["Lote"].upper().replace("LOTE ", "") == lote_sel.upper().replace("LOTE ", "")
      )
  ]

  if st.session_state.lote_previo != f"{finca_sel}_{lote_sel}":
    st.session_state.lote_previo = f"{finca_sel}_{lote_sel}"
    if tiene_kml and not gdf_lotes.empty:
      fila_l = gdf_lotes[gdf_lotes["Name"] == lote_sel].iloc[0]
      st.session_state.foco_mapa = [fila_l["lat"], fila_l["lon"]]
    elif palmas_lote:
      st.session_state.foco_mapa = [
          np.mean([p["Lat"] for p in palmas_lote]),
          np.mean([p["Lon"] for p in palmas_lote]),
      ]
    st.session_state.punto_pendiente = None

  if tiene_kml and not gdf_lotes.empty:
    gdf_lote_act = gdf_lotes[gdf_lotes["Name"] == lote_sel].iloc[0]
    centro_lote = st.session_state.foco_mapa or [gdf_lote_act["lat"], gdf_lote_act["lon"]]
    ha_lote = gdf_lote_act["Ha"]
    variedad_lote = gdf_lote_act.get("VARIEDAD", "--")
    estado_labor = gdf_lote_act.get("ESTADO", "Al día")
  elif palmas_lote:
    centro_lote = st.session_state.foco_mapa or [palmas_lote[0]["Lat"], palmas_lote[0]["Lon"]]
    ha_lote = round(len(palmas_lote) / 143.0, 2)
    variedad_lote, estado_labor = "--", "Al día"
  else:
    centro_lote = [8.9, -71.9]
    ha_lote, variedad_lote, estado_labor = 0.0, "--", "Al día"

  st.markdown(
      f"""<div class='card-conteo'>
      <div style="font-size:11px; color:#69f0ae; font-weight:bold;">CONTEO A PIE · {ha_lote} HA ({variedad_lote})</div>
      <div class='conteo-num'>{len(palmas_lote):,} <span style="font-size:15px; color:#ffffff; font-weight:normal;">palmas marcadas</span></div>
      </div>""",
      unsafe_allow_html=True,
  )

  m_btn1, m_btn2 = st.columns(2)
  with m_btn1:
    if st.button("☁️ Guardar Nube", use_container_width=True):
      if guardar_en_nube():
        st.success("✅ Guardado en nube")
  with m_btn2:
    with st.popover("📤 Exportar", use_container_width=True):
      if st.session_state.palmas_db:
        df_exp = pd.DataFrame(st.session_state.palmas_db)
        st.download_button(
            "🌴 VitaIA (.csv)",
            exportar_formato_vitaia(df_exp).encode("utf-8"),
            f"VitaIA_{finca_sel}.csv",
            "text/csv",
            use_container_width=True,
        )
        st.download_button(
            "🌍 Google Earth (.kml)",
            exportar_a_kml(df_exp, finca_sel).encode("utf-8"),
            f"Censo_{finca_sel}.kml",
            use_container_width=True,
        )
        st.download_button(
            "🗺️ QGIS (.geojson)",
            exportar_a_geojson(df_exp).encode("utf-8"),
            f"Censo_{finca_sel}.geojson",
            use_container_width=True,
        )
        st.download_button(
            "📍 GPS (.gpx)",
            exportar_a_gpx(df_exp, finca_sel).encode("utf-8"),
            f"Censo_{finca_sel}.gpx",
            use_container_width=True,
        )
      else:
        st.caption("Marca palmas primero para exportar.")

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
        <strong>🔴 Necesita atención · HOY</strong><br>
        Salió más agua de la que llovió ({lluvia_15} mm vs {et0_15} mm):
        <strong>posible estrés hídrico ({balance_15} mm)</strong>.
        </div>""",
        unsafe_allow_html=True,
    )
  else:
    st.markdown(
        f"""<div class='ok-card'>
        <strong>🟢 Balance Hídrico Óptimo · HOY</strong><br>
        Lluvia 15d: {lluvia_15} mm | ET₀: {et0_15} mm (+{balance_15} mm).
        </div>""",
        unsafe_allow_html=True,
    )

  suelo_d = obtener_suelo(round(centro_lote[0], 4), round(centro_lote[1], 4))
  casos_lote = [p for p in palmas_lote if p.get("Caso", "")] + [
      c for c in st.session_state.casos_sanidad if c["Finca"] == finca_sel and c["Lote"] == lote_sel
  ]
  k1, k2, k3 = st.columns(3)
  k1.metric("Sanidad", f"{len(casos_lote)} casos" if casos_lote else "Sin dato")
  k2.metric("Labores", estado_labor)
  k3.metric("Suelo pH", f"{suelo_d['pH']}")

  filtro_mod = st.radio(
      "Módulo:", ["Capas", "Sanidad", "Satélite NDVI"], horizontal=True, label_visibility="collapsed"
  )
  if filtro_mod == "Capas":
    sw_puntos = st.toggle("Puntos de palmas", value=True)
    sw_numeros = st.toggle("Etiquetas línea·palma", value=False)
    lineas_disp = sorted(list(set(p["Linea"] for p in palmas_lote)))
    filtro_linea = st.selectbox("Filtrar Línea:", ["Todas"] + [f"Línea {l}" for l in lineas_disp])
    sw_ndvi = False
    anio_ndvi = "2025"
  elif filtro_mod == "Sanidad":
    sw_puntos, sw_numeros, filtro_linea, sw_ndvi, anio_ndvi = True, False, "Todas", False, "2025"
    plaga = st.selectbox("Reportar Plaga:", ["Pudrición Cogollo (PC)", "Rata (RAT)", "Flecha", "Anillo Rojo"])
    if st.button("+ Registrar Caso", use_container_width=True):
      st.session_state.casos_sanidad.append({
          "Fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
          "Finca": finca_sel,
          "Lote": lote_sel,
          "Evento": plaga,
      })
      st.success(f"Registrado: {plaga}")
  else:
    sw_puntos, sw_numeros, filtro_linea = True, False, "Todas"
    sw_ndvi = st.toggle("Activar Verdor Sentinel-2 (NDVI)", value=True)
    anio_ndvi = st.selectbox("Año Satélite:", ["2025", "2024", "Última limpia"])

with col_der:
  st.caption(
      f"🌡️ **{t_act}°C** ({t_min}°/{t_max}°) · 💧 Lluvia 15d: **{lluvia_15} mm** ·"
      f" 🌱 Arcilla: **{suelo_d['Arcilla']}%** · CO: **{suelo_d['CO']} g/kg**"
  )

  mapa = folium.Map(location=centro_lote, zoom_start=17, max_zoom=21)
  host_g = "mt1." + "google.com"
  folium.TileLayer(
      tiles=f"https://{host_g}/vt/lyrs=s&x={{x}}&y={{y}}&z={{z}}",
      attr="Google Satellite",
      max_zoom=21,
  ).add_to(mapa)

  LocateControl(auto_start=False, position="topleft").add_to(mapa)

  if tiene_kml and not gdf_lotes.empty:
    folium.GeoJson(
        gdf_lotes,
        style_function=lambda feat: {
            "fillColor": "#00e676" if feat["properties"]["Name"] == lote_sel else "#00e5ff",
            "color": "#00e676" if feat["properties"]["Name"] == lote_sel else "#7c4dff",
            "weight": 3 if feat["properties"]["Name"] == lote_sel else 1.5,
            "fillOpacity": 0.12 if feat["properties"]["Name"] == lote_sel else 0.04,
        },
        tooltip=folium.GeoJsonTooltip(fields=["Name", "Ha"], aliases=["Lote:", "Área (ha):"]),
    ).add_to(mapa)

    if sw_ndvi:
      gdf_sel = gdf_lotes[gdf_lotes["Name"] == lote_sel]
      with st.spinner("Descargando Sentinel-2 NDVI..."):
        img_ndvi, fecha_ndvi = obtener_capa_satelital_limpia(
            tuple(gdf_sel.total_bounds), gdf_sel.to_json(), anio_ndvi
        )
      if img_ndvi:
        b = gdf_sel.total_bounds
        folium.raster_layers.ImageOverlay(
            image=img_ndvi,
            bounds=[[b[1], b[0]], [b[3], b[2]]],
            opacity=0.65,
        ).add_to(mapa)
        st.caption(f"🛰️ Imagen Sentinel-2 sin nubes del **{fecha_ndvi}**")
      else:
        st.warning("No se encontró imagen satelital despejada para ese periodo.")

  colores_estado = {
      "Sana": "#00e676",
      "Falla": "#ff5252",
      "Resiembra": "#ffab00",
      "Por confirmar": "#00e5ff",
  }

  if sw_puntos and palmas_lote:
    for p in palmas_lote:
      if filtro_linea != "Todas" and f"Línea {p['Linea']}" != filtro_linea:
        continue
      col_p = "#ff1744" if p.get("Caso") else colores_estado.get(p["Estado"], "#00e676")
      folium.CircleMarker(
          location=[p["Lat"], p["Lon"]],
          radius=4.5,
          color="#12081e",
          weight=1,
          fill=True,
          fill_color=col_p,
          fill_opacity=0.95,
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
    folium.Marker(
        location=[lat_p, lon_p],
        icon=folium.Icon(color="green", icon="plus", prefix="fa"),
    ).add_to(mapa)

  res_mapa = st_folium(
      mapa,
      width=1100,
      height=540,
      key=f"mapa_{finca_sel}_{lote_sel}",
      returned_objects=["last_clicked"],
  )

  if res_mapa and res_mapa.get("last_clicked"):
    clic = res_mapa["last_clicked"]
    coord_clic = (round(clic["lat"], 7), round(clic["lng"], 7))
    if coord_clic != st.session_state.ultimo_clic:
      st.session_state.ultimo_clic = coord_clic
      st.session_state.punto_pendiente = coord_clic
      st.rerun()

  # --- BARRA INFERIOR DE CONTEO A PIE ---
  st.markdown("<div class='bottom-sheet'>", unsafe_allow_html=True)
  b1, b2, b3, b4 = st.columns([0.6, 1.1, 0.6, 1.7])
  with b1:
    st.button("➖", on_click=restar_linea, use_container_width=True, help="Bajar línea")
  with b2:
    st.markdown(
        f"<div class='linea-box'>Línea {st.session_state.linea_actual}</div>",
        unsafe_allow_html=True,
    )
  with b3:
    st.button("➕", on_click=sumar_linea, use_container_width=True, help="Subir línea")
  with b4:
    palmas_en_linea = [
        p for p in palmas_lote if p["Linea"] == st.session_state.linea_actual
    ]
    sig_num = len(palmas_en_linea) + 1
    st.caption(
        f"Siguiente palma: **{st.session_state.linea_actual}·{sig_num}** · Toca el mapa para marcar"
    )

  if st.session_state.punto_pendiente:
    lat_n, lon_n = st.session_state.punto_pendiente
    st.info(f"📍 Punto marcado en `{lat_n}, {lon_n}`")
    f1, f2, f3, f4 = st.columns([1, 1.3, 1.3, 1])
    with f1:
      num_palma = st.text_input("N° Palma", value=str(sig_num))
    with f2:
      estado_p = st.selectbox("Estado", ["Sana", "Falla", "Resiembra", "Por confirmar"])
    with f3:
      caso_p = st.selectbox("Novedad", ["", "PC", "Rata", "Flecha", "Anillo Rojo", "Deficiencia"])
    with f4:
      st.write("")
      if st.button("✅ Guardar", type="primary", use_container_width=True):
        guardar_palma(
            finca_sel,
            lote_sel,
            st.session_state.linea_actual,
            num_palma,
            estado_p,
            caso_p,
            lat_n,
            lon_n,
        )
        st.rerun()
      st.button("✖️ Cancelar", on_click=cancelar_marca, use_container_width=True)
  st.markdown("</div>", unsafe_allow_html=True)
