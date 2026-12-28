import base64
from datetime import datetime, timedelta
from io import BytesIO
import json
import os
import tempfile
import urllib.parse
import xml.etree.ElementTree as ET

import folium
from folium.plugins import LocateControl, MeasureControl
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
    .block-container { padding-top: 0.8rem; padding-bottom: 1rem; max-width: 98%; }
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
    .finca-card {
        background: #1b0f2e; border: 1px solid #351d5c; border-radius: 14px;
        padding: 12px; margin-bottom: 10px;
    }
    .lote-subitem {
        background: #251540; border-left: 3px solid #00e676; border-radius: 10px;
        padding: 8px 10px; margin-top: 6px;
    }
    .bottom-sheet {
        background: #1b0e2e; border: 2px solid #00e676; border-radius: 18px;
        padding: 14px; margin-top: 8px;
    }
    .linea-box {
        background: #281642; border-radius: 10px; padding: 6px;
        text-align: center; font-weight: bold; font-size: 16px; color: #ffffff;
    }
    .modal-pedido {
        background: #190d2b; border: 1.5px solid #7c4dff; border-radius: 18px;
        padding: 18px; margin-bottom: 12px;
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
WHATSAPP_SOPORTE = "584140000000"  # Reemplaza con tu número de WhatsApp para pedidos de conteo

def url_nube():
    return f"https://github.com{GH_REPO}/contents/{ARCHIVO_NUBE}"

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
        "labores_db": st.session_state.labores_db,
        "tracks_gpx": st.session_state.tracks_gpx,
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
            st.session_state.ultima_sync = payload_datos["ultima_actualizacion"]
            return True
        else:
            st.error(f"❌ GitHub rechazó el guardado (Código {r_put.status_code}): {r_put.json().get('message', '')}")
            return False
    except Exception as e:
        st.error(f"❌ Error de red al guardar en nube: {e}")
        return False

# --- LECTOR BLINDADO DE KML (TEMPORAL + RESPALDO XML NATIVO) ---
def leer_kml_completo(kml_texto):
    if not kml_texto or not kml_texto.strip():
        return gpd.GeoDataFrame()

    kml_limpio = kml_texto.lstrip("\ufeff").strip()
    tmp_path = None
    gdf = gpd.GeoDataFrame()

    try:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".kml", encoding="utf-8", delete=False) as tmp:
            tmp.write(kml_limpio)
            tmp_path = tmp.name

        capas = gpd.list_layers(tmp_path)["name"].tolist()
        gdfs = []
        for capa in capas:
            g = gpd.read_file(tmp_path, layer=capa)
            if not g.empty:
                gdfs.append(g)

        if gdfs:
            gdf = gpd.GeoDataFrame(pd.concat(gdfs, ignore_index=True), crs=gdfs[0].crs)
    except Exception:
        gdf = gpd.GeoDataFrame()
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)

    # Respaldo nativo XML si el driver GDAL/pyogrio falla
    if gdf.empty:
        try:
            root = ET.fromstring(kml_limpio)
            registros = []
            for elem in root.iter():
                if elem.tag.endswith("Placemark"):
                    nombre = "Lote"
                    coords_txt = ""
                    for sub in elem.iter():
                        if sub.tag.endswith("name") and sub.text:
                            nombre = sub.text.strip()
                        elif sub.tag.endswith("coordinates") and sub.text:
                            coords_txt = sub.text.strip()
                    if coords_txt:
                        puntos = []
                        for par in coords_txt.split():
                            partes = par.split(",")
                            if len(partes) >= 2:
                                puntos.append((float(partes[0]), float(partes[1])))
                        if len(puntos) >= 3:
                            registros.append({"Name": nombre, "geometry": Polygon(puntos)})
            if registros:
                gdf = gpd.GeoDataFrame(registros, crs="EPSG:4326")
        except Exception as e:
            st.error(f"Error leyendo KML: {e}")
            return gpd.GeoDataFrame()

    if gdf.empty:
        return gpd.GeoDataFrame()

    if gdf.crs is None:
        gdf = gdf.set_crs(epsg=4326)
    else:
        gdf = gdf.to_crs(epsg=4326)

    gdf = gdf[gdf.geometry.geom_type.isin(["Polygon", "MultiPolygon"])].copy()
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

    if "VARIEDAD" in gdf.columns:
        gdf["VARIEDAD"] = gdf["VARIEDAD"].fillna("Tenera").astype(str).replace("nan", "Tenera")
    else:
        gdf["VARIEDAD"] = "Tenera"

    gdf["Ha"] = (gdf.to_crs(epsg=3857).geometry.area / 10000).round(2)
    gdf["lat"] = gdf.geometry.centroid.y
    gdf["lon"] = gdf.geometry.centroid.x
    return gdf

def generar_svg_poligono(geom, color="#00e676", size=34):
    try:
        minx, miny, maxx, maxy = geom.bounds
        w = max(maxx - minx, 1e-6)
        h = max(maxy - miny, 1e-6)
        poly = geom.geoms[0] if geom.geom_type == "MultiPolygon" else geom
        coords = list(poly.exterior.coords)
        pad = 4
        esc = size - pad * 2
        pts_svg = " ".join(
            [f"{round(((x - minx) / w) * esc + pad, 1)},{round((1 - (y - miny) / h) * esc + pad, 1)}" for x, y in coords]
        )
        return f"<svg width='{size}' height='{size}' viewBox='0 0 {size} {size}'><polygon points='{pts_svg}' fill='rgba(0,230,118,0.12)' stroke='{color}' stroke-width='2.2'/></svg>"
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
        cod_v = "SANA" if est == "Sana" else ("FALLA" if est == "Falla" else ("RESI" if est == "Resiembra" else "CONF"))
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
        st.session_state.fincas_db = datos_nube.get("fincas_db", {})
        st.session_state.palmas_db = datos_nube.get("palmas_db", [])
        st.session_state.casos_sanidad = datos_nube.get("casos_sanidad", [])
        st.session_state.labores_db = datos_nube.get("labores_db", [])
        st.session_state.tracks_gpx = datos_nube.get("tracks_gpx", [])
        st.session_state.linea_actual = datos_nube.get("linea_actual", 1)
        st.session_state.ultima_sync = datos_nube.get("ultima_actualizacion", "")
    else:
        st.session_state.fincas_db = {}
        st.session_state.palmas_db = []
        st.session_state.casos_sanidad = []
        st.session_state.labores_db = []
        st.session_state.tracks_gpx = []
        st.session_state.linea_actual = 1
        st.session_state.ultima_sync = "Sin sincronizar"
    st.session_state.nube_cargada = True

defaults = {
    "vista_app": "Fincas",
    "finca_activa": None,
    "lote_activo": None,
    "punto_pendiente": None,
    "ultimo_clic": None,
    "foco_mapa": None,
    "lote_previo": None,
    "modo_editor": True,
    "modo_track": False,
    "mostrar_pedido_conteo": False,
}
for k, v in defaults.items():
    if k not in st.session_state:
        st.session_state[k] = v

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
    if caso:
        st.session_state.casos_sanidad.append({
            "Fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "Finca": finca,
            "Lote": lote,
            "Evento": f"{caso} (Palma L{linea}·{num})",
        })
    st.session_state.foco_mapa = [lat, lon]
    st.session_state.punto_pendiente = None

@st.cache_data(show_spinner=False)
def obtener_capa_satelital_limpia(bounds_wgs84, geom_wgs84_json, anio):
    catalog = pystac_client.Client.open(
        "https://microsoft.com",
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
    plt.savefig(buf, format="png", bbox_inches="tight", pad_inches=0, transparent=True)
    plt.close(fig)
    return (
        f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('utf-8')}",
        mejor.datetime.strftime("%d/%m/%Y"),
    )

@st.cache_data(show_spinner=False)
def obtener_suelo(lat, lon):
    url = (
        f"https://isric.org"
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
# VISTA 1: FINCAS DE ANDRUX (ESTILO VITA CAMPO: LISTA DE FINCAS/LOTES + MAPA)
# ==============================================================================
if st.session_state.vista_app == "Fincas" or (
    not st.session_state.fincas_db and not st.session_state.palmas_db
):
    col_izq, col_der = st.columns([1.15, 2.85])

    with col_izq:
        st.markdown("## 🌴 Fincas de Andrux")
        st.caption(f"☁️ Estado nube: *{st.session_state.ultima_sync}*")

        if st.button("🔄 Recargar desde Nube (Sincronizar)", use_container_width=True):
            datos_frescos = cargar_desde_nube()
            if datos_frescos:
                st.session_state.fincas_db = datos_frescos.get("fincas_db", {})
                st.session_state.palmas_db = datos_frescos.get("palmas_db", [])
                st.session_state.casos_sanidad = datos_frescos.get("casos_sanidad", [])
                st.session_state.labores_db = datos_frescos.get("labores_db", [])
                st.session_state.tracks_gpx = datos_frescos.get("tracks_gpx", [])
                st.session_state.ultima_sync = datos_frescos.get("ultima_actualizacion", "")
                st.success("✅ Datos actualizados desde la nube.")
                st.rerun()
            else:
                st.warning("No se encontraron datos guardados aún en la nube.")

        resumen_fincas = []
        todos_gdfs = []
        colores_finca = ["#00e676", "#ffca28", "#ab47bc", "#00e5ff", "#ff7043"]

        for idx_f, (nom, kml_str) in enumerate(st.session_state.fincas_db.items()):
            gdf_f = leer_kml_completo(kml_str)
            if not gdf_f.empty:
                gdf_f["Finca"] = nom
                todos_gdfs.append(gdf_f)
                p_finca = len([p for p in st.session_state.palmas_db if p["Finca"].upper() == nom.upper()])
                resumen_fincas.append({
                    "Finca": nom,
                    "Lotes": len(gdf_f),
                    "Hectáreas": round(gdf_f["Ha"].sum(), 2),
                    "Palmas": p_finca,
                    "lat": gdf_f["lat"].mean(),
                    "lon": gdf_f["lon"].mean(),
                    "color": colores_finca[idx_f % len(colores_finca)],
                    "gdf": gdf_f,
                })

        if resumen_fincas:
            total_lotes = sum(r["Lotes"] for r in resumen_fincas)
            total_ha = sum(r["Hectáreas"] for r in resumen_fincas)
            st.caption(f"**{len(resumen_fincas)} fincas · {total_lotes} lotes · {total_ha:.1f} ha**")

            # Botón de acceso rápido al último lote trabajado
            ultimo_lote_label = (
                f"Seguir en {st.session_state.lote_activo}"
                if st.session_state.lote_activo
                else f"Abrir {resumen_fincas[0]['gdf'].iloc[0]['Name']} >"
            )
            if st.button(f"🗺️ {ultimo_lote_label}", type="primary", use_container_width=True):
                if not st.session_state.finca_activa:
                    st.session_state.finca_activa = resumen_fincas[0]["Finca"]
                    st.session_state.lote_activo = resumen_fincas[0]["gdf"].iloc[0]["Name"]
                st.session_state.vista_app = "Lote"
                st.rerun()

            busqueda = st.text_input(
                "🔍 Buscar finca o lote", placeholder="🔍 Buscar finca o lote", label_visibility="collapsed"
            )

            for rf in resumen_fincas:
                gdf_f = rf["gdf"]
                coincide_finca = not busqueda or busqueda.lower() in rf["Finca"].lower()
                lotes_filtrados = gdf_f[
                    gdf_f["Name"].str.lower().str.contains(busqueda.lower())
                ] if busqueda and not coincide_finca else gdf_f

                if not coincide_finca and lotes_filtrados.empty:
                    continue

                st.markdown(
                    f"""<div class='finca-card'>
                    <div style="display:flex; justify-content:space-between; align-items:center;">
                      <div>
                        <span style="display:inline-block; width:8px; height:16px; background:{rf['color']}; border-radius:4px; margin-right:6px; vertical-align:middle;"></span>
                        <strong style="font-size:15px;">{rf['Finca'].upper()}</strong>
                        <div style="font-size:12px; color:#b388ff; margin-left:14px;">{rf['Lotes']} lotes · {rf['Hectáreas']} ha · {rf['Palmas']:,} palmas</div>
                      </div>
                    </div>
                    </div>""",
                    unsafe_allow_html=True,
                )

                for idx_l, row_l in lotes_filtrados.iterrows():
                    p_lote = len([
                        p for p in st.session_state.palmas_db
                        if p["Finca"].upper() == rf["Finca"].upper()
                        and p["Lote"].upper().replace("LOTE ", "") == row_l["Name"].upper().replace("LOTE ", "")
                    ])
                    svg_lote = generar_svg_poligono(row_l.geometry, color=rf["color"], size=32)
                    c_svg, c_info, c_go = st.columns([0.6, 2.3, 0.8])
                    with c_svg:
                        st.markdown(svg_lote, unsafe_allow_html=True)
                    with c_info:
                        st.markdown(
                            f"<div style='font-weight:bold; font-size:13px;'>{row_l['Name']}</div>"
                            f"<div style='font-size:11px; color:#b388ff;'>{row_l['Ha']} ha · {p_lote:,} palmas</div>",
                            unsafe_allow_html=True,
                        )
                    with c_go:
                        if st.button("Abrir", key=f"open_{rf['Finca']}_{idx_l}", use_container_width=True):
                            st.session_state.finca_activa = rf["Finca"]
                            st.session_state.lote_activo = row_l["Name"]
                            st.session_state.vista_app = "Lote"
                            st.rerun()

        st.divider()
        with st.expander("➕ Nuevo lote / Cargar KML o CSV de VitaIA", expanded=not bool(resumen_fincas)):
            up_kml = st.file_uploader("1. Seleccionar Lotes (.kml)", accept_multiple_files=True)
            if up_kml and st.button("📥 Guardar KML en Nube", type="primary", use_container_width=True):
                for f in up_kml:
                    nom = f.name.replace(".kml", "").replace(".KML", "").replace("LOTES", "").strip()
                    st.session_state.fincas_db[nom] = f.getvalue().decode("utf-8", errors="ignore")
                with st.spinner("Subiendo KML a la nube..."):
                    if guardar_en_nube():
                        st.success("✅ ¡KML guardado y sincronizado en la nube!")
                        st.rerun()

            up_vita = st.file_uploader("2. Seleccionar Palmas VitaIA (.csv)", accept_multiple_files=True)
            if up_vita and st.button("📥 Importar CSV y Sincronizar", use_container_width=True):
                for fv in up_vita:
                    p_n, c_n = importar_csv_vitaia(pd.read_csv(fv))
                    st.session_state.palmas_db.extend(p_n)
                    st.session_state.casos_sanidad.extend(c_n)
                with st.spinner("Sincronizando palmas en la nube..."):
                    if guardar_en_nube():
                        st.success("✅ ¡Palmas sincronizadas en la nube!")
                        st.rerun()

    with col_der:
        if resumen_fincas:
            mapa_g = folium.Map(
                location=[np.mean([r["lat"] for r in resumen_fincas]), np.mean([r["lon"] for r in resumen_fincas])],
                zoom_start=12,
            )
            folium.TileLayer(
                tiles="https://google.com{x}&y={y}&z={z}",
                attr="Google Satellite",
            ).add_to(mapa_g)

            for rf in resumen_fincas:
                col_f = rf["color"]
                folium.GeoJson(
                    rf["gdf"],
                    style_function=lambda x, c=col_f: {
                        "fillColor": c,
                        "color": c,
                        "weight": 2,
                        "fillOpacity": 0.22,
                    },
                    tooltip=folium.GeoJsonTooltip(fields=["Name", "Ha"], aliases=["Lote:", "Ha:"]),
                ).add_to(mapa_g)

                html_insignia = f"""
                <div style="background:#1b0e2e; border:1.5px solid {col_f}; border-radius:14px;
                            padding:5px 10px; color:white; font-family:sans-serif; text-align:center;
                            width:150px; box-shadow:0 3px 10px rgba(0,0,0,0.8);">
                  <div style="font-weight:bold; font-size:13px;">{rf['Finca']}</div>
                  <div style="font-size:11px; color:#b388ff;">{rf['Lotes']} lotes · {rf['Hectáreas']} ha</div>
                  <div style="font-size:15px; margin-top:2px;">🌴</div>
                </div>
                """
                folium.Marker(
                    location=[rf["lat"], rf["lon"]], icon=folium.DivIcon(html=html_insignia)
                ).add_to(mapa_g)

            st_folium(mapa_g, width=1150, height=700, key="mapa_fincas_vista")
        else:
            st.info("👈 Sube tus archivos *.kml* en el panel izquierdo y haz clic en *Guardar KML en Nube*.")
    st.stop()

# ==============================================================================
# VISTA 2: MAPA OPERATIVO DE LOTE (PANEL IZQUIERDO + MAPA Y HERRAMIENTAS)
# ==============================================================================
fincas_disp = list(st.session_state.fincas_db.keys())
if not fincas_disp and st.session_state.palmas_db:
    fincas_disp = sorted(list(set(p["Finca"] for p in st.session_state.palmas_db)))

idx_finca_def = (
    fincas_disp.index(st.session_state.finca_activa)
    if st.session_state.finca_activa in fincas_disp
    else 0
)

col_izq, col_der = st.columns([1.15, 2.85])

with col_izq:
    c_b1, c_b2 = st.columns([1, 1.4])
    with c_b1:
        if st.button("🌴 Fincas", use_container_width=True):
            st.session_state.vista_app = "Fincas"
            st.rerun()
    with c_b2:
        finca_sel = st.selectbox("Finca", fincas_disp, index=idx_finca_def, label_visibility="collapsed")
        st.session_state.finca_activa = finca_sel

    tiene_kml = finca_sel in st.session_state.fincas_db
    if tiene_kml:
        gdf_lotes = leer_kml_completo(st.session_state.fincas_db[finca_sel])
        lista_lotes = gdf_lotes["Name"].tolist()
    else:
        gdf_lotes = gpd.GeoDataFrame()
        lista_lotes = sorted(list(set(p["Lote"] for p in st.session_state.palmas_db if p["Finca"] == finca_sel)))

    idx_lote_def = (
        lista_lotes.index(st.session_state.lote_activo)
        if st.session_state.lote_activo in lista_lotes
        else 0
    )
    lote_sel = st.selectbox("📍 Lote activo:", lista_lotes, index=idx_lote_def)
    st.session_state.lote_activo = lote_sel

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
        variedad_lote = gdf_lote_act.get("VARIEDAD", "Tenera")
    else:
        centro_lote = st.session_state.foco_mapa or [palmas_lote[0]["Lat"], palmas_lote[0]["Lon"]]
        ha_lote = round(len(palmas_lote) / 143.0, 2)
        variedad_lote = "Tenera"

    labores_lote = [
        lb for lb in st.session_state.labores_db
        if lb["Finca"].upper() == finca_sel.upper() and lb["Lote"].upper() == lote_sel.upper()
    ]
    estado_labor = labores_lote[-1]["Tipo"][:8] if labores_lote else "Al día"

    st.markdown(
        f"""<div class='card-conteo'>
        <div style="display:flex; justify-content:space-between; font-size:11px; color:#69f0ae; font-weight:bold;">
            <span>CONTEO A PIE · {ha_lote} HA ({variedad_lote})</span>
            <span>☁️ Sync OK</span>
        </div>
        <div class='conteo-num'>{len(palmas_lote):,} <span style="font-size:15px; color:#ffffff; font-weight:normal;">palmas marcadas</span></div>
        </div>""",
        unsafe_allow_html=True,
    )

    m_btn1, m_btn2, m_btn3 = st.columns([1.1, 1.1, 1])
    with m_btn1:
        if st.button("☁️ Guardar", use_container_width=True):
            if guardar_en_nube():
                st.success("✅ Guardado")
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
                st.caption("Marca palmas primero.")
    with m_btn3:
        if st.button("🛰️ Conteo IA", use_container_width=True, help="Pedir conteo con satélite o dron"):
            st.session_state.mostrar_pedido_conteo = not st.session_state.mostrar_pedido_conteo

    # --- CLIMA Y BALANCE HÍDRICO (OPEN-METEO) ---
    try:
        rc = requests.get(
            f"https://open-meteo.com{round(centro_lote[0],5)}&longitude={round(centro_lote[1],5)}&current=temperature_2m&daily=temperature_2m_min,temperature_2m_max,precipitation_sum,et0_fao_evapotranspiration&past_days=15&forecast_days=1&timezone=auto",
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
            <strong>🔴 Necesita atención · HOY ({t_act}° | {t_min}-{t_max}°)</strong><br>
            Salió más agua de la que llovió ({lluvia_15} mm vs {et0_15} mm):
            <strong>posible estrés hídrico ({balance_15} mm)</strong>.
            </div>""",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f"""<div class='ok-card'>
            <strong>🟢 Balance Hídrico Óptimo · HOY ({t_act}° | {t_min}-{t_max}°)</strong><br>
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
        "Módulo:", ["Capas", "Sanidad", "Labores", "Satélite NDVI"], horizontal=True, label_visibility="collapsed"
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
        if st.button("+ Registrar Caso Sanitario", use_container_width=True):
            st.session_state.casos_sanidad.append({
                "Fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "Finca": finca_sel,
                "Lote": lote_sel,
                "Evento": plaga,
            })
            st.success(f"Registrado: {plaga}")
    elif filtro_mod == "Labores":
        sw_puntos, sw_numeros, filtro_linea, sw_ndvi, anio_ndvi = True, False, "Todas", False, "2025"
        tipo_labor = st.selectbox(
            "Labores del lote:",
            ["Fertilización", "Aplicación Fitosanitaria", "Cosecha", "Poda / Limpieza", "Riego / Drenaje"],
        )
        nota_labor = st.text_input("Producto / Dosis / Maquinaria:", placeholder="Ej. 2 kg/palma NPK")
        if st.button("+ Registrar Labor", use_container_width=True):
            st.session_state.labores_db.append({
                "Fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "Finca": finca_sel,
                "Lote": lote_sel,
                "Tipo": tipo_labor,
                "Detalle": nota_labor,
            })
            st.success(f"Labor guardada: {tipo_labor}")
        if labores_lote:
            for lb in reversed(labores_lote[-3:]):
                st.caption(f"• {lb['Fecha'][:10]} · **{lb['Tipo']}** ({lb['Detalle']})")
    else:
        sw_puntos, sw_numeros, filtro_linea = True, False, "Todas"
        sw_ndvi = st.toggle("Activar Verdor Sentinel-2 (NDVI)", value=True)
        anio_ndvi = st.selectbox("Año Satélite:", ["2025", "2024", "Última limpia"])

with col_der:
    # --- PANEL MODAL: PEDIR UN CONTEO DE PALMAS (SATÉLITE / DRON) ---
    if st.session_state.mostrar_pedido_conteo:
        with st.container():
            st.markdown(
                f"""<div class='modal-pedido'>
                <h4 style='margin:0 0 6px 0;'>🌴 Pedir un conteo de palmas</h4>
                <p style='font-size:13px; color:#d1c4e9; margin-bottom:10px;'>
                Contamos cada palma de <strong>{lote_sel} ({finca_sel} · {ha_lote} ha)</strong> y te la dejamos en la app con su <strong>línea y número, las fallas y el total</strong>: lista para recorrer y exportar.
                </p>
                </div>""",
                unsafe_allow_html=True,
            )
            c_img1, c_img2, c_img3 = st.columns([1.3, 1.3, 1])
            with c_img1:
                fuente_img = st.radio(
                    "¿CON QUÉ IMAGEN?",
                    ["🛰️ Satélite (Sin volar · imagen de archivo)", "🚁 Dron (Más nítido · con tu vuelo)"],
                    horizontal=False,
                )
            with c_img2:
                tipo_corto = "Satélite" if "Satélite" in fuente_img else "Dron"
                msg_wa = urllib.parse.quote(
                    f"Hola, quiero pedir un conteo de palmas para:\n"
                    f"• Finca: {finca_sel}\n"
                    f"• Lote: {lote_sel} ({ha_lote} ha)\n"
                    f"• Imagen: {tipo_corto}"
                )
                st.link_button(
                    "💬 Pedir por WhatsApp",
                    f"https://wa.me{WHATSAPP_SOPORTE}?text={msg_wa}",
                    type="primary",
                    use_container_width=True,
                )
                st.caption("Preguntar no te compromete.")
            with c_img3:
                if st.button("✖ Cerrar panel", use_container_width=True):
                    st.session_state.mostrar_pedido_conteo = False
                    st.rerun()

    # --- BARRA SUPERIOR DE HERRAMIENTAS DEL MAPA (CENTRAR, TRACK, EDITOR) ---
    tb1, tb2, tb3, tb4 = st.columns([1, 1, 1, 1.5])
    with tb1:
        if st.button("🎯 Centrar Lote", use_container_width=True):
            if tiene_kml and not gdf_lotes.empty:
                fl = gdf_lotes[gdf_lotes["Name"] == lote_sel].iloc[0]
                st.session_state.foco_mapa = [fl["lat"], fl["lon"]]
            st.rerun()
    with tb2:
        st.session_state.modo_track = st.toggle("〰️ Track GPS", value=st.session_state.modo_track)
    with tb3:
        st.session_state.modo_editor = st.toggle("✏️ Editor Palmas", value=st.session_state.modo_editor)
    with tb4:
        st.caption(f"🌡️ {t_act}°C ({t_min}-{t_max}°C) · 🌱 CO: {suelo_d['CO']} g/kg")

    # --- MAPA INTERACTIVO DEL LOTE ---
    mapa_op = folium.Map(location=centro_lote, zoom_start=17, max_zoom=21)
    folium.TileLayer(
        tiles="https://google.com{x}&y={y}&z={z}",
        attr="Google Satellite",
        max_zoom=21,
    ).add_to(mapa_op)
    LocateControl(auto_start=False, position="topleft").add_to(mapa_op)
    MeasureControl(position="topright", primary_length_unit="meters", primary_area_unit="hectares").add_to(mapa_op)

    # Polígonos de los lotes de la finca
    if tiene_kml and not gdf_lotes.empty:
        for _, r_lote in gdf_lotes.iterrows():
            es_activo = r_lote["Name"] == lote_sel
            folium.GeoJson(
                r_lote.geometry,
                style_function=lambda x, act=es_activo: {
                    "fillColor": "#00e676" if act else "#00e5ff",
                    "color": "#00e676" if act else "#7c4dff",
                    "weight": 3 if act else 1.5,
                    "fillOpacity": 0.08 if act else 0.03,
                },
            ).add_to(mapa_op)

        # Capa NDVI Sentinel-2 si está activa
        if sw_ndvi:
            geom_act = gdf_lotes[gdf_lotes["Name"] == lote_sel]
            bnds = tuple(geom_act.total_bounds)
            img_ndvi, fecha_ndvi = obtener_capa_satelital_limpia(bnds, geom_act.to_json(), anio_ndvi)
            if img_ndvi:
                folium.raster_layers.ImageOverlay(
                    image=img_ndvi,
                    bounds=[[bnds[1], bnds[0]], [bnds[3], bnds[2]]],
                    opacity=0.72,
                    name=f"NDVI ({fecha_ndvi})",
                ).add_to(mapa_op)
                st.caption(f"🛰️ Imagen Sentinel-2 sin nubes del **{fecha_ndvi}**")
            else:
                st.warning("No se encontró imagen Sentinel-2 con <15% de nubes en ese rango.")

    # Dibujar recorrido Track si existe
    tracks_lote = [
        t for t in st.session_state.tracks_gpx
        if t["Finca"] == finca_sel and t["Lote"] == lote_sel
    ]
    if len(tracks_lote) >= 2:
        folium.PolyLine(
            [[t["Lat"], t["Lon"]] for t in tracks_lote],
            color="#b388ff",
            weight=3,
            dash_array="6, 6",
        ).add_to(mapa_op)

    # Dibujar palmas marcadas
    if sw_puntos and palmas_lote:
        colores_est = {
            "Sana": "#00e676",
            "Falla": "#ff5252",
            "Resiembra": "#ffca28",
            "Por confirmar": "#00e5ff",
        }
        for p in palmas_lote:
            if filtro_linea != "Todas" and f"Línea {p['Linea']}" != filtro_linea:
                continue
            col_p = colores_est.get(p["Estado"], "#00e676")
            folium.CircleMarker(
                location=[p["Lat"], p["Lon"]],
                radius=5,
                color="#12081e",
                weight=1,
                fill=True,
                fill_color=col_p,
                fill_opacity=0.95,
                popup=f"L{p['Codigo']} · {p['Estado']} {p.get('Caso', '')}",
            ).add_to(mapa_op)
            if sw_numeros:
                folium.Marker(
                    location=[p["Lat"], p["Lon"]],
                    icon=folium.DivIcon(
                        html=f"<div style='font-size:10px; color:white; font-weight:bold; text-shadow:1px 1px 2px black;'>{p['Codigo']}</div>"
                    ),
                ).add_to(mapa_op)

    # Marcador temporal donde el usuario hizo clic
    if st.session_state.punto_pendiente:
        pp = st.session_state.punto_pendiente
        folium.CircleMarker(
            location=[pp["lat"], pp["lng"]],
            radius=8,
            color="#ffffff",
            weight=2,
            fill=True,
            fill_color="#00e676",
            fill_opacity=0.7,
        ).add_to(mapa_op)

    salida_mapa = st_folium(mapa_op, width=1150, height=540, key=f"mapa_{finca_sel}_{lote_sel}")

    # Capturar clic en el mapa
    if salida_mapa and salida_mapa.get("last_clicked"):
        clic = salida_mapa["last_clicked"]
        coord_id = f"{round(clic['lat'], 7)}_{round(clic['lng'], 7)}"
        if st.session_state.ultimo_clic != coord_id:
            st.session_state.ultimo_clic = coord_id
            if st.session_state.modo_track:
                st.session_state.tracks_gpx.append({
                    "Finca": finca_sel,
                    "Lote": lote_sel,
                    "Lat": round(clic["lat"], 7),
                    "Lon": round(clic["lng"], 7),
                    "Fecha": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                })
                st.rerun()
            elif st.session_state.modo_editor:
                st.session_state.punto_pendiente = {"lat": clic["lat"], "lng": clic["lng"]}
                st.rerun()

    # --- BARRA INFERIOR DE MARCAJE RÁPIDO EN CAMPO ---
    st.markdown("<div class='bottom-sheet'>", unsafe_allow_html=True)
    lin = st.session_state.linea_actual
    palmas_en_linea = [p for p in palmas_lote if int(p["Linea"]) == lin]
    num_sig = len(palmas_en_linea) + 1

    b1, b2, b3, b4 = st.columns([1.2, 1.4, 1.3, 1.3])
    with b1:
        st.caption(f"🎯 Marcar L{lin}·{num_sig}")
        c_m1, c_m2, c_m3 = st.columns([1, 1.4, 1])
        c_m1.button("➖", on_click=restar_linea, use_container_width=True)
        c_m2.markdown(f"<div class='linea-box'>L{lin}</div>", unsafe_allow_html=True)
        c_m3.button("➕", on_click=sumar_linea, use_container_width=True)

    with b2:
        estado_sel = st.radio(
            "Estado:", ["Sana", "Falla", "Resiembra", "Por confirmar"], horizontal=True
        )

    with b3:
        caso_sel = st.selectbox(
            "Novedad:",
            ["", "PC (Pudrición Cogollo)", "RAT (Daño Rata)", "Flecha", "Anillo Rojo", "Deficiencia"],
            format_func=lambda x: "Sin novedad" if x == "" else x,
        )

    with b4:
        if st.session_state.punto_pendiente:
            st.button(
                f"✅ Marcar L{lin}·{num_sig}",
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
            st.button("Cancelar", on_click=cancelar_marca, use_container_width=True)
        else:
            st.info("👆 Toca una palma en el mapa para marcarla")
    st.markdown("</div>", unsafe_allow_html=True)
