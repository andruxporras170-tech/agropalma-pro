from datetime import datetime
from io import BytesIO
import math
import os
import folium
import geopandas as gpd
import pandas as pd
from shapely.geometry import Point
import streamlit as st
from streamlit_folium import st_folium

from motor_agropalma import (
    calibrar_con_4_anclas,
    cargar_desde_nube,
    construir_segmentos_malla,
    conteo_ia_con_fallas,
    generar_malla_tresbolillo,
    guardar_en_nube,
    leer_poligonos_regven,
    obtener_clima_lote,
    obtener_ndvi_sentinel,
    obtener_suelo_lote,
    render_visor_campo_avanzado,
)

st.set_page_config(
    page_title="AgroPalma Campo · Vita Campo Pro",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ==============================================================================
# ESTILO VISUAL VITA CAMPO (TEMA MORADO OSCURO + VERDE MENTA)
# ==============================================================================
st.markdown(
    """
    <style>
    html, body, .stApp {
        background-color: #130921;
        color: #ffffff;
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    }
    header[data-testid="stHeader"] { background: transparent; height: 0px; }
    .block-container { padding-top: 0.45rem; padding-bottom: 0.45rem; max-width: 99.2%; }

    .etapa-badge {
        background: #102a22; border: 1px solid #1de9b6; color: #1de9b6;
        padding: 6px 12px; border-radius: 12px; font-size: 12px; font-weight: 800;
        text-align: center;
    }
    .side-card {
        background: #1b0e2e; border: 1px solid #2e1a4d;
        border-radius: 16px; padding: 12px; margin-bottom: 10px;
    }
    .big-counter { font-size: 30px; font-weight: 800; color: #ffffff; line-height: 1.05; text-align: center; }
    .sub-counter { font-size: 11px; color: #a58fd1; text-align: center; font-weight: 600; margin-bottom: 4px; }
    .falla-counter { font-size: 11px; color: #ff5252; text-align: center; font-weight: 800; }

    .falla-bar-bg { background: #2d194d; height: 8px; border-radius: 6px; width: 100%; margin: 6px 0; overflow: hidden; }
    .falla-bar-fill { background: #ff5252; height: 100%; border-radius: 6px; }
    .metric-mini { background: #23133b; border: 1px solid #3c2263; border-radius: 12px; padding: 8px 10px; }

    div.stButton > button[kind="primary"] {
        background-color: #1de9b6 !important; color: #0a1c17 !important;
        font-weight: 800 !important; border: none !important; border-radius: 12px !important;
    }
    div.stButton > button[kind="secondary"] {
        background-color: #23133b !important; color: #e6dcfa !important;
        border: 1px solid #3c2263 !important; border-radius: 12px !important; font-weight: 600 !important;
    }
    div.stButton > button[kind="secondary"]:hover { border-color: #1de9b6 !important; color: #1de9b6 !important; }
    </style>
    """,
    unsafe_allow_html=True,
)

GH_TOKEN = st.secrets.get("GITHUB_TOKEN", "").strip()
GH_REPO = st.secrets.get("GITHUB_REPO", "andruxporras170-tech/agropalma-pro").strip()

# --- ESTADO INICIAL ---
if "init_v10" not in st.session_state:
    nube = cargar_desde_nube(GH_TOKEN, GH_REPO)
    st.session_state.lotes_kml = nube.get("lotes_kml", {}) if nube else {}
    st.session_state.palmas = nube.get("palmas", []) if nube else []
    st.session_state.canales = nube.get("canales", []) if nube else []
    st.session_state.notas = nube.get("notas", []) if nube else []
    st.session_state.ultima_sync = nube.get("actualizado", "Local") if nube else "Local"

    for k_lote, v_lote in st.session_state.lotes_kml.items():
        if "finca" not in v_lote:
            v_lote["finca"] = "TRINIDAD LOTES"

    defaults = {
        "panel_activo": "Fincas" if not st.session_state.lotes_kml else "Conteo",
        "modo_gps_vivo": False,
        "grabando_track": False,
        "finca_seleccionada": "TRINIDAD LOTES",
        "lote_seleccionado": None,
        "anclas_4": [],
        "dist_calibrada": 8.85,
        "ang_calibrado": 11.5,
        "clic_mapa": None,
        "ultimo_clic_proc": None,
        "idx_palma_sel": None,
        "pts_canal_temp": [],
        "mapa_base": "Satélite",
        "ver_puntos": True,
        "ver_malla": True,
        "ver_etiquetas": False,
        "solo_fallas": False,
        "ver_ndvi": False,
        "ver_suelo": False,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v
    st.session_state.init_v10 = True

# --- GESTIÓN DE FINCAS Y LOTES EN LA BARRA SUPERIOR ---
fincas_existentes = sorted(list(set(
    [v.get("finca", "TRINIDAD LOTES") for v in st.session_state.lotes_kml.values()] + ["TRINIDAD LOTES"]
)))

c_top1, c_top2, c_top3, c_top4 = st.columns([1.25, 1.45, 0.75, 0.80])

with c_top1:
    idx_f = fincas_existentes.index(st.session_state.finca_seleccionada) if st.session_state.finca_seleccionada in fincas_existentes else 0
    finca_act = st.selectbox("🌴 Finca", fincas_existentes, index=idx_f, label_visibility="collapsed")
    st.session_state.finca_seleccionada = finca_act

lotes_de_finca = [
    k for k, v in st.session_state.lotes_kml.items()
    if v.get("finca", "TRINIDAD LOTES") == finca_act
]
if not lotes_de_finca:
    lotes_de_finca = list(st.session_state.lotes_kml.keys()) or sorted(list(set(p["lote"] for p in st.session_state.palmas)))

with c_top2:
    if lotes_de_finca:
        idx_l = lotes_de_finca.index(st.session_state.lote_seleccionado) if st.session_state.lote_seleccionado in lotes_de_finca else 0
        lote_act = st.selectbox("📍 Lote", lotes_de_finca, index=idx_l, label_visibility="collapsed")
        st.session_state.lote_seleccionado = lote_act
    else:
        lote_act = "Sin Lote"
        st.selectbox("📍 Lote", ["Sin lotes cargados"], disabled=True, label_visibility="collapsed")

with c_top3:
    if st.button("➕ Finca / Lote", use_container_width=True, type="primary" if st.session_state.panel_activo == "Fincas" else "secondary"):
        st.session_state.panel_activo = None if st.session_state.panel_activo == "Fincas" else "Fincas"
        st.rerun()

with c_top4:
    st.markdown(f"<div class='etapa-badge'>☁️ {st.session_state.ultima_sync}</div>", unsafe_allow_html=True)

# --- MÉTRICAS DEL LOTE ACTIVO ---
palmas_lote = [p for p in st.session_state.palmas if p["lote"] == lote_act]
sanas_act = len([p for p in palmas_lote if p["estado"] in ["Sana", "Resiembra"]])
fallas_act = len([p for p in palmas_lote if p["estado"] == "Falla"])
casos_act = len([p for p in palmas_lote if p.get("caso")])
total_pos = len(palmas_lote)
pct_fallas = round((fallas_act / total_pos) * 100, 1) if total_pos > 0 else 0.0
ha_lote = st.session_state.lotes_kml[lote_act]["ha"] if lote_act in st.session_state.lotes_kml else round(total_pos / 143.0, 2)

if lote_act in st.session_state.lotes_kml:
    centro = [st.session_state.lotes_kml[lote_act]["lat"], st.session_state.lotes_kml[lote_act]["lon"]]
    poly_str = st.session_state.lotes_kml[lote_act]["geojson"]
elif palmas_lote:
    centro = [palmas_lote[0]["lat"], palmas_lote[0]["lon"]]
    poly_str = None
else:
    centro = [8.985, -71.915]
    poly_str = None

clima_hoy = obtener_clima_lote(centro[0], centro[1])

# --- DISTRIBUCIÓN EN 3 ZONAS ---
col_nav_izq, col_centro, col_nav_der = st.columns([0.55, 3.15, 0.55])

# 1. BARRA LATERAL IZQUIERDA
with col_nav_izq:
    st.markdown(
        f"""
        <div class="side-card">
            <div class="big-counter">{sanas_act:,}</div>
            <div class="sub-counter">palmas</div>
            <div class="falla-counter">⚠️ {fallas_act} fallas</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    for icon_lbl, panel_nom in [
        ("📊\nTablero", "Tablero"),
        ("🌴\nConteo", "Conteo"),
        ("🩺\nSanidad", "Sanidad"),
        ("📤\nExportar", "Exportar"),
    ]:
        if st.button(
            icon_lbl,
            key=f"btn_{panel_nom}",
            use_container_width=True,
            type="primary" if st.session_state.panel_activo == panel_nom else "secondary",
        ):
            st.session_state.panel_activo = None if st.session_state.panel_activo == panel_nom else panel_nom
            st.rerun()

# 2. ÁREA CENTRAL (VISOR + PANEL FLOTANTE ACTIVO)
with col_centro:
    if st.session_state.panel_activo:
        c_mapa_area, c_panel_area = st.columns([2.05, 1.20])
    else:
        c_mapa_area = st.container()
        c_panel_area = None

    with c_mapa_area:
        canales_lote = [c for c in st.session_state.canales if c.get("lote") == lote_act]
        notas_lote = [n for n in st.session_state.notas if n.get("lote") == lote_act]

        if st.session_state.modo_gps_vivo or st.session_state.grabando_track:
            render_visor_campo_avanzado(
                centro[0],
                centro[1],
                palmas_lote,
                poly_str,
                solo_fallas=st.session_state.solo_fallas,
                grabando_track=st.session_state.grabando_track,
                canales_lista=canales_lote,
                notas_lista=notas_lote,
                mapa_base=st.session_state.mapa_base,
            )
        else:
            m = folium.Map(location=centro, zoom_start=18, max_zoom=21)
            if st.session_state.mapa_base == "Híbrido":
                t_url = "https://mt1." + "google.com" + "/vt/lyrs=y&x={x}&y={y}&z={z}"
            elif st.session_state.mapa_base == "Oscuro":
                t_url = "https://basemaps." + "cartocdn.com" + "/dark_all/{z}/{x}/{y}{r}.png"
            else:
                t_url = "https://mt1." + "google.com" + "/vt/lyrs=s&x={x}&y={y}&z={z}"
            folium.TileLayer(tiles=t_url, attr="AgroPalma", max_zoom=21).add_to(m)

            for nom_l, info_l in st.session_state.lotes_kml.items():
                if info_l.get("finca", "TRINIDAD LOTES") == finca_act:
                    es_act = (nom_l == lote_act)
                    folium.GeoJson(
                        info_l["geojson"],
                        style_function=lambda x, act=es_act: {
                            "fillColor": "#1de9b6" if act else "#8c98be",
                            "color": "#1de9b6" if act else "#8c98be",
                            "weight": 3.0 if act else 1.2,
                            "fillOpacity": 0.05 if act else 0.01,
                        },
                        tooltip=f"{nom_l} ({info_l['ha']} ha)",
                    ).add_to(m)

            if st.session_state.ver_ndvi and poly_str:
                geom_ndvi = gpd.read_file(poly_str).geometry.iloc[0]
                img_ndvi, fecha_ndvi = obtener_ndvi_sentinel(geom_ndvi.bounds, poly_str)
                if img_ndvi:
                    minx, miny, maxx, maxy = geom_ndvi.bounds
                    folium.raster_layers.ImageOverlay(image=img_ndvi, bounds=[[miny, minx], [maxy, maxx]], opacity=0.65).add_to(m)

            for c in canales_lote:
                folium.PolyLine(c["coords"], color="#00b0ff", weight=3.5, dash_array="8, 4", tooltip=f"{c['nombre']} ({c['metros']} m)").add_to(m)
            for n in notas_lote:
                folium.Marker([n["lat"], n["lon"]], icon=folium.Icon(color="purple", icon="info-sign"), tooltip=n["texto"]).add_to(m)

            if st.session_state.ver_malla and len(palmas_lote) >= 3:
                for pa, pb in construir_segmentos_malla(palmas_lote, max_m=st.session_state.dist_calibrada * 1.35):
                    folium.PolyLine([pa, pb], color="#00e5ff", weight=1.0, opacity=0.45).add_to(m)

            if st.session_state.ver_puntos or st.session_state.solo_fallas:
                for p in palmas_lote:
                    if st.session_state.solo_fallas and p["estado"] != "Falla":
                        continue
                    c_fill = "#ff1744" if p["estado"] == "Falla" else ("#ffea00" if p["estado"] == "Resiembra" else "#1de9b6")
                    c_edge = "#ffffff" if p["estado"] == "Falla" else "#000000"
                    folium.CircleMarker(
                        location=[p["lat"], p["lon"]],
                        radius=5.8 if p["estado"] == "Falla" else 4.3,
                        color=c_edge,
                        weight=1.2,
                        fill=True,
                        fill_color=c_fill,
                        fill_opacity=1.0,
                        tooltip=f"{p['id']} · {p['estado']} {p.get('caso', '')}",
                    ).add_to(m)
                    if st.session_state.ver_etiquetas:
                        folium.Marker(
                            location=[p["lat"], p["lon"]],
                            icon=folium.DivIcon(html=f"<div style='font-size:9px;font-weight:800;color:#fff;text-shadow:1px 1px 2px #000;'>{p['id']}</div>"),
                        ).add_to(m)

            for idx_a, pt_anc in enumerate(st.session_state.anclas_4, start=1):
                folium.Marker(
                    location=list(pt_anc),
                    icon=folium.DivIcon(
                        html=f"<div style='background:#ff6d00; color:#fff; border:2px solid #fff; border-radius:50%; width:22px; height:22px; text-align:center; font-weight:800; font-size:12px; line-height:18px;'>{idx_a}</div>"
                    ),
                ).add_to(m)

            if st.session_state.clic_mapa:
                folium.Marker(st.session_state.clic_mapa, icon=folium.Icon(color="orange", icon="crosshairs", prefix="fa")).add_to(m)

            out_m = st_folium(m, width=850, height=675, returned_objects=["last_clicked"], key="mapa_vita_v10")
            if out_m and out_m.get("last_clicked"):
                clic = (round(out_m["last_clicked"]["lat"], 7), round(out_m["last_clicked"]["lng"], 7))
                if clic != st.session_state.ultimo_clic_proc:
                    st.session_state.ultimo_clic_proc = clic
                    st.session_state.clic_mapa = list(clic)
                    encontrado = None
                    for idx_g, item in enumerate(st.session_state.palmas):
                        if item["lote"] == lote_act:
                            d_m = math.hypot((item["lat"] - clic[0]) * 111320.0, (item["lon"] - clic[1]) * 111320.0 * math.cos(math.radians(clic[0])))
                            if d_m <= 3.0:
                                encontrado = idx_g
                                break
                    st.session_state.idx_palma_sel = encontrado
                    st.rerun()

    # --- PANELES FLOTANTES ---
    if c_panel_area is not None:
        with c_panel_area:
            st.markdown("<div class='side-card'>", unsafe_allow_html=True)
            c_h1, c_h2 = st.columns([4, 1])
            with c_h1:
                st.markdown(f"#### {st.session_state.panel_activo}")
            with c_h2:
                if st.button("✕", key="cerrar_panel"):
                    st.session_state.panel_activo = None
                    st.rerun()

            # PANEL GESTOR DE FINCAS Y LOTES (LECTURA KML / GEOJSON)
            if st.session_state.panel_activo == "Fincas":
                st.caption("CARGAR POLÍGONOS KML / GEOJSON A UNA FINCA")
                finca_destino = st.text_input("Nombre de la Finca:", value=finca_act)
                up_files = st.file_uploader(
                    "Selecciona archivos (.kml / .geojson)",
                    type=["kml", "geojson", "json"],
                    accept_multiple_files=True,
                    key="up_multi_fincas",
                )
                if up_files and st.button("📥 Importar Lotes", type="primary", use_container_width=True):
                    total_nuevos = 0
                    for f_up in up_files:
                        nom_base = os.path.splitext(f_up.name)[0]
                        raw_bytes = f_up.getvalue()
                        try:
                            texto_arch = raw_bytes.decode("utf-8")
                        except Unicode
