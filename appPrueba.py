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
# ESTILO VISUAL VITA CAMPO (ETAPA 1)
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

    .top-bar {
        background: linear-gradient(90deg, #1b0e2e 0%, #24133d 100%);
        border: 1px solid #321d54; border-radius: 14px;
        padding: 8px 16px; margin-bottom: 10px;
        display: flex; align-items: center; justify-content: space-between;
    }
    .crumb-text { font-size: 14px; font-weight: 700; color: #cbb6f5; }
    .crumb-pill {
        background: #2d194d; border: 1px solid #4a2b7a; color: #1de9b6;
        padding: 3px 10px; border-radius: 20px; font-size: 13px; margin-left: 6px;
    }
    .etapa-badge {
        background: #102a22; border: 1px solid #1de9b6; color: #1de9b6;
        padding: 4px 12px; border-radius: 20px; font-size: 12px; font-weight: 800;
    }
    .side-card {
        background: #1b0e2e; border: 1px solid #2e1a4d;
        border-radius: 16px; padding: 12px; margin-bottom: 10px;
    }
    .big-counter { font-size: 30px; font-weight: 800; color: #ffffff; line-height: 1.05; text-align: center; }
    .sub-counter { font-size: 11px; color: #a58fd1; text-align: center; font-weight: 600; margin-bottom: 4px; }
    .falla-counter { font-size: 11px; color: #ff5252; text-align: center; font-weight: 800; }

    /* BARRA DE FALLAS ESTILO TABLERO VITA CAMPO (ETAPA 6) */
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

    defaults = {
        "panel_activo": "Conteo",
        "modo_gps_vivo": False,
        "grabando_track": False,
        "finca_actual": "TRINIDAD LOTES",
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

lotes_disp = list(st.session_state.lotes_kml.keys()) or sorted(list(set(p["lote"] for p in st.session_state.palmas)))
lote_act = lotes_disp[0] if lotes_disp else "Sin Lote"

# --- BARRA SUPERIOR ---
c_top1, c_top2 = st.columns([3.2, 1.0])
with c_top1:
    if lotes_disp:
        lote_act = st.selectbox("Seleccionar Lote", lotes_disp, label_visibility="collapsed")
    else:
        st.markdown(
            f"<div class='top-bar'><div class='crumb-text'>🌴 Fincas › <b>{st.session_state.finca_actual}</b> › <span class='crumb-pill'>Carga un KML en Conteo</span></div></div>",
            unsafe_allow_html=True,
        )
with c_top2:
    st.markdown(f"<div class='etapa-badge' style='text-align:center; margin-top:4px;'>☁️ {st.session_state.ultima_sync}</div>", unsafe_allow_html=True)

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
    for icon_lbl, panel_nom in [("📊\nTablero", "Tablero"), ("🌴\nConteo", "Conteo"), ("🩺\nSanidad", "Sanidad"), ("📤\nExportar", "Exportar")]:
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

            if poly_str:
                folium.GeoJson(
                    poly_str,
                    style_function=lambda x: {"fillColor": "#1de9b6", "color": "#1de9b6", "weight": 2.5, "fillOpacity": 0.04},
                ).add_to(m)

            # Capa NDVI Sentinel-2 (Etapa 9)
            if st.session_state.ver_ndvi and poly_str:
                geom_ndvi = gpd.read_file(poly_str).geometry.iloc[0]
                img_ndvi, fecha_ndvi = obtener_ndvi_sentinel(geom_ndvi.bounds, poly_str)
                if img_ndvi:
                    minx, miny, maxx, maxy = geom_ndvi.bounds
                    folium.raster_layers.ImageOverlay(image=img_ndvi, bounds=[[miny, minx], [maxy, maxx]], opacity=0.65).add_to(m)

            # Canales y Notas (Etapa 8)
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

    # --- PANELES FLOTANTES (ETAPAS 5, 6, 7, 8, 9, 10) ---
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

            # ETAPA 6: TABLERO DEL LOTE
            if st.session_state.panel_activo == "Tablero":
                tab_nov, tab_clima = st.tabs(["Novedades", "Clima & Suelo"])
                with tab_nov:
                    st.markdown(f"**{fallas_act} fallas** ({pct_fallas}% de {ha_lote} ha)")
                    c_m1, c_m2, c_m3 = st.columns(3)
                    c_m1.markdown(f"<div class='metric-mini'><b style='font-size:18px;color:#40c4ff;'>{fallas_act}</b><br><span style='font-size:10px;'>Fallas</span></div>", unsafe_allow_html=True)
                    c_m2.markdown(f"<div class='metric-mini'><b style='font-size:18px;color:#ffab40;'>{casos_act}</b><br><span style='font-size:10px;'>Casos</span></div>", unsafe_allow_html=True)
                    c_m3.markdown(f"<div class='metric-mini'><b style='font-size:18px;color:#1de9b6;'>{sanas_act}</b><br><span style='font-size:10px;'>En pie</span></div>", unsafe_allow_html=True)

                    st.markdown("<div style='font-size:11px;color:#a58fd1;margin-top:10px;'>POR CÓDIGO Y ESTADO DEL CASO</div>", unsafe_allow_html=True)
                    st.markdown(
                        f"<div>🔴 Falla <span style='float:right;'><b>{fallas_act}</b></span></div>"
                        f"<div class='falla-bar-bg'><div class='falla-bar-fill' style='width:{min(100, pct_fallas * 2)}%;'></div></div>"
                        f"<div style='font-size:10px;color:#a58fd1;'>Puestos vacíos · se descuentan del total</div>",
                        unsafe_allow_html=True,
                    )

                with tab_clima:
                    suelo_d = obtener_suelo_lote(round(centro[0], 4), round(centro[1], 4))
                    st.metric("Lluvia acumulada (15d)", f"{clima_hoy['lluvia_15']} mm", f"Hoy: {clima_hoy['t_min']}° - {clima_hoy['t_max']}°")
                    st.caption(f"🧪 Suelo (0-30 cm): **pH {suelo_d['pH']}** · Arcilla {suelo_d['Arcilla']}% · Arena {suelo_d['Arena']}%")

            # ETAPA 2: CONTEO 4 ANCLAS
            elif st.session_state.panel_activo == "Conteo":
                with st.expander("📂 Subir Lote (.kml / .geojson)", expanded=not bool(st.session_state.lotes_kml)):
                    up_p = st.file_uploader("Polígono", type=["kml", "geojson", "json"], key="up_v10")
                    if up_p and st.button("📥 Cargar Polígono", type="primary", use_container_
