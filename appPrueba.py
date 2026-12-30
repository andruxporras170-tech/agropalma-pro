import io
import json
import math
import os
import tempfile
import time
import zipfile
import xml.etree.ElementTree as ET

import cv2
import ee
import folium
import geopandas as gpd
from google.oauth2 import service_account
import numpy as np
import pandas as pd
import rasterio
import requests
import streamlit as st
import torch
from PIL import Image
from pyproj import Transformer
from scipy.spatial import cKDTree
from shapely.geometry import Point, Polygon
from streamlit_folium import st_folium
from torchvision.ops import nms
from ultralytics import YOLO

# =========================================================
# 1. CONFIGURACIÓN INICIAL Y LOGO
# =========================================================
st.set_page_config(
    page_title="AgroPalma Pro — Auditoría GEE 2026 + YOLOv8 + DEM",
    page_icon="🌴",
    layout="wide"
)

if os.path.exists("logo_agropalma.png"):
    try:
        st.logo("logo_agropalma.png", size="large")
    except Exception:
        pass

# =========================================================
# 2. CONEXIÓN BLINDADA CON GOOGLE EARTH ENGINE (ee-andruxporras170)
# =========================================================
@st.cache_resource
def conectar_gee():
    if "gee_json" not in st.secrets:
        return False, "Falta 'gee_json' en Secrets."
    try:
        val = st.secrets["gee_json"]
        info = json.loads(val, strict=False) if isinstance(val, str) else dict(val)
        pk = info["private_key"].replace("\\n", "\n")
        correo = "agropalma-gee@ee-andruxporras170" + ".iam." + "gserviceaccount.com"

        creds = service_account.Credentials.from_service_account_info(
            {
                "type": "service_account",
                "project_id": "ee-andruxporras170",
                "private_key": pk,
                "client_email": correo,
                "token_uri": "https://oauth2." + "googleapis" + ".com/token",
            },
            scopes=["https://www." + "googleapis" + ".com/auth/earthengine"],
        )
        ee.Initialize(credentials=creds, project="ee-andruxporras170")
        return True, "OK"
    except Exception as e:
        return False, f"Error GEE: {e}"

@st.cache_resource
def cargar_modelo_local(ruta_subida=None):
    for ruta in [ruta_subida, "detector_palmas.pt", "best.pt"]:
        if ruta and os.path.exists(ruta):
            return YOLO(ruta)
    return None

# =========================================================
# 3. LECTOR KML / KMZ / GEOJSON DEL LOTE
# =========================================================
def leer_poligono_lote(archivo_subido):
    nombre = archivo_subido.name.lower()
    contenido = archivo_subido.read()

    if nombre.endswith((".geojson", ".json")):
        gdf = gpd.read_file(io.BytesIO(contenido))
        if gdf.crs is None:
            gdf = gdf.set_crs("EPSG:4326")
        return gdf.to_crs("EPSG:4326")

    if nombre.endswith(".kmz"):
        with zipfile.ZipFile(io.BytesIO(contenido)) as z:
            kml_files = [f for f in z.namelist() if f.endswith(".kml")]
            xml_bytes = z.read(kml_files[0])
    else:
        xml_bytes = contenido

    root = ET.fromstring(xml_bytes)
    coords_text = ""
    for elem in root.iter():
        if elem.tag.endswith("coordinates") and elem.text:
            coords_text = elem.text.strip()
            if len(coords_text.split()) >= 3:
                break

    puntos = []
    for token in coords_text.split():
        partes = token.split(",")
        if len(partes) >= 2:
            puntos.append((float(partes[0]), float(partes[1])))

    poly = Polygon(puntos)
    return gpd.GeoDataFrame({"lote": [archivo_subido.name]}, geometry=[poly], crs="EPSG:4326")

# =========================================================
# 4. GENERADOR DE MALLA CALIBRADA EN REGVEN 19N (EPSG:2202)
# =========================================================
def generar_malla_en_poligono(gdf_wgs, marco_m=8.82, tipo="Tresbolillo", rotacion_deg=11.5):
    gdf_utm = gdf_wgs.to_crs(epsg=2202)
    poly = gdf_utm.geometry.iloc[0]
    cx, cy = poly.centroid.x, poly.centroid.y
    minx, miny, maxx, maxy = poly.bounds

    dx = marco_m
    dy = marco_m * math.sqrt(3) / 2.0 if tipo == "Tresbolillo" else marco_m
    radio = max(maxx - minx, maxy - miny) * 0.75
    ang = math.radians(rotacion_deg)

    puntos = []
    fila = 0
    y = -radio
    while y <= radio:
        offset_x = (dx / 2.0) if (tipo == "Tresbolillo" and fila % 2 == 1) else 0.0
        x = -radio + offset_x
        while x <= radio:
            rx = cx + (x * math.cos(ang) - y * math.sin(ang))
            ry = cy + (x * math.sin(ang) + y * math.cos(ang))
            pt = Point(rx, ry)
            if poly.contains(pt):
                puntos.append(pt)
            x += dx
        y += dy
        fila += 1

    return gpd.GeoDataFrame({"id_palma": range(1, len(puntos) + 1)}, geometry=puntos, crs="EPSG:2202")

# =========================================================
# 5. DESCARGA IMAGEN 2026 DESDE GEE (SENTINEL-2 O ASSET PROPIO)
# =========================================================
@st.cache_data(show_spinner="Descargando imagen satelital 2026 desde Google Earth Engine...")
def obtener_escena_gee_2026(minx, miny, maxx, maxy, fecha_inicio="2026-01-01", fecha_fin="2026-12-31", asset_id=""):
    conectar_gee()
    region = ee.Geometry.Rectangle([minx, miny, maxx, maxy])

    if asset_id.strip():
        img = ee.Image(asset_id.strip()).clip(region)
        vis_params = {"bands": ["b1", "b2", "b3"], "min": 0, "max": 255, "dimensions": 1600, "region": region, "format": "png"}
        fecha_str = f"Asset GEE ({asset_id.strip()})"
    else:
        coleccion = (
            ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
            .filterBounds(region)
            .filterDate(fecha_inicio, fecha_fin)
            .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 20))
            .sort("system:time_start", False)
        )
        if coleccion.size().getInfo() == 0:
            return None, None, None
        escena = coleccion.first()
        fecha_str = ee.Date(escena.get("system:time_start")).format("YYYY-MM-dd").getInfo()
        img = escena.clip(region)
        vis_params = {"bands": ["B4", "B3", "B2"], "min": 200, "max": 2500, "dimensions": 1200, "region": region, "format": "png"}

    url = img.getThumbURL(vis_params)
    resp = requests.get(url, timeout=30)
    imagen_rgb = np.array(Image.open(io.BytesIO(resp.content)).convert("RGB"))

    transformer = Transformer.from_crs("EPSG:4326", "EPSG:2202", always_xy=True)
    esquinas_utm = [
        transformer.transform(minx, maxy),  # Sup-Izq
        transformer.transform(maxx, maxy),  # Sup-Der
        transformer.transform(maxx, miny),  # Inf-Der
        transformer.transform(minx, miny),  # Inf-Izq
    ]
    return imagen_rgb, esquinas_utm, fecha_str

# =========================================================
# 6. NDVI 2026 SOBRE CADA PUNTO DE LA MALLA (GEE)
# =========================================================
def extraer_ndvi_2026_malla(gdf_malla_utm, minx, miny, maxx, maxy, fecha_inicio="2026-01-01", fecha_fin="2026-12-31"):
    conectar_gee()
    region = ee.Geometry.Rectangle([minx, miny, maxx, maxy])
    coleccion = (
        ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
        .filterBounds(region)
        .filterDate(fecha_inicio, fecha_fin)
        .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 20))
        .sort("system:time_start", False)
    )
    if coleccion.size().getInfo() == 0:
        return pd.Series([np.nan] * len(gdf_malla_utm), index=gdf_malla_utm.index)

    escena = coleccion.first()
    ndvi = escena.normalizedDifference(["B8", "B4"]).rename("ndvi_2026")

    gdf_wgs = gdf_malla_utm.to_crs(epsg=4326)
    features = [
        ee.Feature(ee.Geometry.Point([r.geometry.x, r.geometry.y]), {"id_palma": int(r["id_palma"])})
        for _, r in gdf_wgs.iterrows()
    ]
    muestras = ndvi.sampleRegions(collection=ee.FeatureCollection(features), scale=10, geometries=False).getInfo()
    mapa = {f["properties"]["id_palma"]: round(f["properties"].get("ndvi_2026", np.nan), 3) for f in muestras["features"]}
    return gdf_malla_utm["id_palma"].map(mapa)

# =========================================================
# 7. YOLOv8 POR MICRO-BLOQUES ENCIMA DE LA MALLA FIJA
# =========================================================
def detectar_por_bloques_yolo(model, imagen_rgb, esquinas_utm, tile_size=256, overlap=0.25, conf=0.22):
    alto, ancho = imagen_rgb.shape[:2]
    paso = int(tile_size * (1 - overlap))
    cajas_globales, confianzas, clases = [], [], []

    for y0 in range(0, alto, paso):
        for x0 in range(0, ancho, paso):
            y1, x1 = min(y0 + tile_size, alto), min(x0 + tile_size, ancho)
            recorte = imagen_rgb[y0:y1, x0:x1]
            if recorte.shape[0] < 32 or recorte.shape[1] < 32:
                continue

            zoom_img = cv2.resize(recorte, (640, 640), interpolation=cv2.INTER_CUBIC)
            blur = cv2.GaussianBlur(zoom_img, (0, 0), 2.0)
            nitido = cv2.addWeighted(zoom_img, 1.4, blur, -0.4, 0)

            sx, sy = recorte.shape[1] / 640.0, recorte.shape[0] / 640.0
            res = model.predict(nitido, imgsz=640, conf=conf, verbose=False)[0]

            if res.boxes is not None and len(res.boxes) > 0:
                for box, c, cid in zip(res.boxes.xyxy.cpu().numpy(), res.boxes.conf.cpu().numpy(), res.boxes.cls.cpu().numpy().astype(int)):
                    cajas_globales.append([box[0] * sx + x0, box[1] * sy + y0, box[2] * sx + x0, box[3] * sy + y0])
                    confianzas.append(float(c))
                    clases.append(model.names[cid])

    if not cajas_globales:
        return []

    validos = nms(torch.tensor(cajas_globales, dtype=torch.float32), torch.tensor(confianzas, dtype=torch.float32), 0.45).numpy()
    pts_px = np.array([[0, 0], [ancho, 0], [ancho, alto], [0, alto]], dtype=np.float32)
    matriz_H = cv2.getPerspectiveTransform(pts_px, np.array(esquinas_utm, dtype=np.float32))

    detecciones_utm = []
    for idx in validos:
        gx1, gy1, gx2, gy2 = cajas_globales[idx]
        cx_px, cy_px = (gx1 + gx2) / 2.0, (gy1 + gy2) / 2.0
        pt_utm = cv2.perspectiveTransform(np.array([[[cx_px, cy_px]]], dtype=np.float32), matriz_H)[0][0]
        detecciones_utm.append([float(pt_utm[0]), float(pt_utm[1]), clases[idx], confianzas[idx]])

    return detecciones_utm

# =========================================================
# 8. ALTIMETRÍA RÁPIDA: OPENTOPOGRAPHY (DEM COP30) + OPENTOPODATA
# =========================================================
@st.cache_data(show_spinner="Descargando modelo digital de elevación (Altimetría 30m)...")
def obtener_altimetria_lote(minx, miny, maxx, maxy, lats, lons, api_key=""):
    url_otopo = "https://portal." + "opentopography" + ".org/API/globaldem"
    if api_key.strip():
        try:
            margen = 0.002
            params = {
                "demtype": "COP30",
                "south": miny - margen,
                "north": maxy + margen,
                "west": minx - margen,
                "east": maxx + margen,
                "outputFormat": "GTiff",
                "API_Key": api_key.strip(),
            }
            r = requests.get(url_otopo, params=params, timeout=30)
            if r.status_code == 200 and len(r.content) > 500:
                with tempfile.NamedTemporaryFile(delete=False, suffix=".tif") as tmp:
                    tmp.write(r.content)
                    tmp_path = tmp.name
                try:
                    with rasterio.open(tmp_path) as src:
                        coords = list(zip(lons, lats))
                        vals = [round(float(v[0]), 2) for v in src.sample(coords)]
                    return vals, "OpenTopography (COP30)"
                finally:
                    if os.path.exists(tmp_path):
                        os.remove(tmp_path)
        except Exception:
            pass

    elevaciones = []
    url_odata = "https://api." + "opentopodata" + ".org/v1/srtm30m"
    for i in range(0, len(lats), 100):
        b_lat, b_lon = lats[i:i + 100], lons[i:i + 100]
        locs = "|".join([f"{la:.6f},{lo:.6f}" for la, lo in zip(b_lat, b_lon)])
        try:
            r = requests.get(url_odata, params={"locations": locs}, timeout=15).json()
            if r.get("status") == "OK":
                elevaciones.extend([round(float(res["elevation"]), 2) for res in r["results"]])
            else:
                elevaciones.extend([np.nan] * len(b_lat))
        except Exception:
            elevaciones.extend([np.nan] * len(b_lat))
        if i + 100 < len(lats):
            time.sleep(1.1)
    return elevaciones, "OpenTopoData (SRTM30m)"

# =========================================================
# 9. INTERFAZ STREAMLIT
# =========================================================
st.title("🌴 AgroPalma Pro — Auditoría Satelital 2026 (GEE + YOLOv8 + Altimetría)")

gee_ok, gee_msg = conectar_gee()
if not gee_ok:
    st.error(f"⚠️ {gee_msg}")
    st.stop()

with st.sidebar:
    st.header("1. Polígono y Modelo")
    archivo_kml = st.file_uploader("Sube el lote (.kml / .kmz / .geojson)", type=["kml", "kmz", "geojson"])
    archivo_modelo = st.file_uploader("Pesos YOLOv8 (.pt) [Opcional si ya está en repo]", type=["pt"])

    st.header("2. Google Earth Engine (2026)")
    fecha_ini = st.date_input("Desde (2026)", value=pd.to_datetime("2026-01-01"))
    fecha_fin = st.date_input("Hasta (2026)", value=pd.to_datetime("2026-12-31"))
    asset_gee = st.text_input("Asset GEE alta resolución (opcional)", placeholder="projects/ee-andruxporras170/assets/...")

    st.header("3. Altimetría")
    clave_default = st.secrets.get("OPENTOPO_KEY", "").strip()
    opentopo_key = st.text_input("API Key OpenTopography (opcional)", value=clave_default, type="password")

    st.header("4. Malla e IA (REGVEN 19N)")
    tipo_malla = st.selectbox("Diseño", ["Tresbolillo", "Rectangular"])
    marco = st.number_input("Marco de siembra (m)", value=8.82, step=0.05)
    rotacion = st.slider("Rotación (°)", -90.0, 90.0, 11.5, 0.5)
    conf_yolo = st.slider("Confianza YOLOv8", 0.10, 0.80, 0.22, 0.02)
    tolerancia_m = st.slider("Radio tolerancia malla (m)", 2.0, 6.0, 4.2, 0.1)

if archivo_kml:
    gdf_lote = leer_poligono_lote(archivo_kml)
    minx, miny, maxx, maxy = gdf_lote.total_bounds
    gdf_malla = generar_malla_en_poligono(gdf_lote, marco_m=marco, tipo=tipo_malla, rotacion_deg=rotacion)

    img_2026, esquinas_utm, fecha_captura = obtener_escena_gee_2026(
        minx, miny, maxx, maxy, str(fecha_ini), str(fecha_fin), asset_gee
    )

    if img_2026 is None:
        st.warning("⚠️ No se encontraron escenas Sentinel-2 con menos de 20% de nubes en ese rango de fechas.")
        st.stop()

    st.success(f"Conectado a `ee-andruxporras170` | Captura: **{fecha_captura}** | Puntos malla REGVEN 19N: **{len(gdf_malla)}**")

    if st.button("🚀 Auditar Malla 2026 (YOLOv8 + NDVI + Altimetría)", type="primary"):
        df_res = gdf_malla.copy()

        # 1. NDVI 2026 de Sentinel-2 directo sobre cada punto fijo de la malla
        with st.spinner("Calculando NDVI 2026 sobre cada punto de la malla..."):
            df_res["ndvi_2026"] = extraer_ndvi_2026_malla(df_res, minx, miny, maxx, maxy, str(fecha_ini), str(fecha_fin))

        # 2. YOLOv8 por micro-bloques encima de los puntos de la malla
        ruta_tmp_pt = None
        if archivo_modelo:
            ruta_tmp_pt = "temp_yolo.pt"
            with open(ruta_tmp_pt, "wb") as f:
                f.write(archivo_modelo.read())

        modelo = cargar_modelo_local(ruta_tmp_pt)
        if modelo is not None:
            with st.spinner("Ejecutando YOLOv8 encima de los puntos de la malla..."):
                dets_utm = detectar_por_bloques_yolo(modelo, img_2026, esquinas_utm, tile_size=256, overlap=0.25, conf=conf_yolo)

            if len(dets_utm) > 0:
                det_arr = np.array(dets_utm)
                tree = cKDTree(det_arr[:, :2].astype(float))
                dists, idxs = tree.query(np.column_stack([df_res.geometry.x, df_res.geometry.y]), k=1)
                df_res["estado_yolo"] = [
                    ("Anómala" if "Anom" in str(det_arr[idx, 2]) else "Sana") if d <= tolerancia_m else "Falla"
                    for d, idx in zip(dists, idxs)
                ]
            else:
                df_res["estado_yolo"] = np.where(df_res["ndvi_2026"] < 0.35, "Falla / Bajo Vigor", "Presente (NDVI)")
        else:
            st.info("ℹ️ Sin modelo `.pt` cargado: clasificando vigor usando NDVI 2026 de Sentinel-2.")
            df_res["estado_yolo"] = np.where(df_res["ndvi_2026"] < 0.35, "Falla / Bajo Vigor", "Presente (NDVI)")

        # 3. Altimetría sobre la misma malla (OpenTopography DEM rápido o OpenTopoData)
        gdf_wgs = df_res.to_crs(epsg=4326)
        df_res["lat"] = gdf_wgs.geometry.y
        df_res["lon"] = gdf_wgs.geometry.x
        df_res["este_2202"] = df_res.geometry.x.round(3)
        df_res["norte_2202"] = df_res.geometry.y.round(3)

        elevs, fuente_dem = obtener_altimetria_lote(
            minx, miny, maxx, maxy, tuple(df_res["lat"].round(6)), tuple(df_res["lon"].round(6)), opentopo_key
        )
        df_res["elevacion_m"] = elevs
        st.caption(f"⛰️ Fuente altimetría: {fuente_dem}")

        cota_baja = df_res["elevacion_m"].quantile(0.25)
        df_res["relieve"] = np.where(df_res["elevacion_m"] <= cota_baja, "Zona Baja (Riesgo Drenaje)", "Cota Normal/Alta")
        st.session_state["auditoria_2026"] = df_res

    if "auditoria_2026" in st.session_state:
        res = st.session_state["auditoria_2026"]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Total Puntos Malla", len(res))
        c2.metric("Sanas / Activas", int(res["estado_yolo"].str.contains("Sana|Presente").sum()))
        c3.metric("Anómalas", int((res["estado_yolo"] == "Anómala").sum()))
        c4.metric("Fallas / Bajo Vigor", int(res["estado_yolo"].str.contains("Falla").sum()))

        esri_tiles = "https://server." + "arcgisonline" + ".com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
        m = folium.Map(
            location=[res["lat"].mean(), res["lon"].mean()],
            zoom_start=18,
            tiles=esri_tiles,
            attr="Esri World Imagery"
        )
        for _, row in res.iterrows():
            es_falla = "Falla" in str(row["estado_yolo"])
            color = "#FF1744" if es_falla else ("#FFD600" if row["estado_yolo"] == "Anómala" else "#00C853")
            folium.CircleMarker(
                location=[row["lat"], row["lon"]],
                radius=4,
                color=color,
                fill=True,
                fill_opacity=0.85,
                popup=f"Palma #{row['id_palma']} | {row['estado_yolo']} | NDVI 2026: {row['ndvi_2026']} | Cota: {row['elevacion_m']} m ({row['relieve']})"
            ).add_to(m)

        st_folium(m, width=1100, height=550)

        col_d1, col_d2 = st.columns(2)
        with col_d1:
            st.download_button(
                "📥 Descargar Auditoría 2026 (CSV)",
                data=res.drop(columns=["geometry"]).to_csv(index=False).encode("utf-8"),
                file_name="auditoria_2026_agropalma.csv",
                mime="text/csv",
                use_container_width=True
            )
        with col_d2:
            st.download_button(
                "🗺️ Descargar GeoJSON REGVEN 19N (EPSG:2202)",
                data=res.to_json().encode("utf-8"),
                file_name="auditoria_2026_REGVEN_19N.geojson",
                mime="application/geo+json",
                use_container_width=True
            )
