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
                        except Exception:
                            texto_arch = raw_bytes.decode("latin-1", errors="ignore")

                        gdf_p = leer_poligonos_regven(texto_arch, nom_base)
                        if not gdf_p.empty:
                            for idx_row, r in gdf_p.iterrows():
                                nom_lote_final = r["Name"]
                                if nom_lote_final in st.session_state.lotes_kml:
                                    nom_lote_final = f"{nom_base} - {nom_lote_final}"
                                st.session_state.lotes_kml[nom_lote_final] = {
                                    "finca": finca_destino.strip() or "TRINIDAD LOTES",
                                    "ha": float(r["Ha"]),
                                    "lat": float(r["lat"]),
                                    "lon": float(r["lon"]),
                                    "geojson": gpd.GeoSeries([r.geometry]).to_json(),
                                }
                                st.session_state.lote_seleccionado = nom_lote_final
                                total_nuevos += 1
                        else:
                            st.error(f"No se detectaron polígonos válidos en {f_up.name}.")

                    if total_nuevos > 0:
                        st.session_state.finca_seleccionada = finca_destino.strip() or "TRINIDAD LOTES"
                        st.success(f"✅ {total_nuevos} lote(s) cargados.")
                        st.rerun()

                if lote_act in st.session_state.lotes_kml:
                    st.divider()
                    st.caption("EDITAR O ELIMINAR LOTE ACTIVO")
                    nuevo_nom_lote = st.text_input("Nombre del lote:", value=lote_act)
                    nueva_finca_lote = st.text_input("Finca asignada:", value=st.session_state.lotes_kml[lote_act].get("finca", finca_act))
                    c_fl1, c_fl2 = st.columns(2)
                    with c_fl1:
                        if st.button("✏️ Guardar", use_container_width=True):
                            datos_l = st.session_state.lotes_kml.pop(lote_act)
                            datos_l["finca"] = nueva_finca_lote.strip() or "TRINIDAD LOTES"
                            st.session_state.lotes_kml[nuevo_nom_lote.strip()] = datos_l
                            for p in st.session_state.palmas:
                                if p["lote"] == lote_act:
                                    p["lote"] = nuevo_nom_lote.strip()
                            st.session_state.finca_seleccionada = datos_l["finca"]
                            st.session_state.lote_seleccionado = nuevo_nom_lote.strip()
                            st.rerun()
                    with c_fl2:
                        if st.button("🗑️ Eliminar Lote", use_container_width=True):
                            st.session_state.lotes_kml.pop(lote_act, None)
                            st.session_state.palmas = [p for p in st.session_state.palmas if p["lote"] != lote_act]
                            st.session_state.lote_seleccionado = None
                            st.rerun()

            # PANEL 1: TABLERO DEL LOTE
            elif st.session_state.panel_activo == "Tablero":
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

            # PANEL 2: CONTEO 4 ANCLAS E IA
            elif st.session_state.panel_activo == "Conteo":
                if not st.session_state.lotes_kml:
                    st.info("Haz clic arriba en **➕ Finca / Lote** para subir tu archivo KML o GeoJSON.")
                elif lote_act in st.session_state.lotes_kml:
                    st.caption(f"📐 **{ha_lote} ha** · REGVEN 19N (EPSG:2202)")
                    st.markdown(f"**🎯 Anclas de Esquina ({len(st.session_state.anclas_4)}/4)**")
                    if st.session_state.clic_mapa and len(st.session_state.anclas_4) < 4:
                        if st.button(f"➕ Fijar Ancla #{len(st.session_state.anclas_4) + 1}", use_container_width=True):
                            st.session_state.anclas_4.append(tuple(st.session_state.clic_mapa))
                            st.session_state.clic_mapa = None
                            st.rerun()

                    if st.session_state.anclas_4:
                        ca1, ca2 = st.columns([2, 1])
                        with ca1:
                            if st.button("📌 Ajustar Malla", type="primary", use_container_width=True):
                                d_o, a_o, anc_0 = calibrar_con_4_anclas(st.session_state.anclas_4, st.session_state.dist_calibrada, st.session_state.ang_calibrado)
                                st.session_state.dist_calibrada, st.session_state.ang_calibrado = d_o, a_o
                                geom_p = gpd.read_file(st.session_state.lotes_kml[lote_act]["geojson"]).geometry.iloc[0]
                                res = generar_malla_tresbolillo(geom_p, lote_act, d_o, a_o, ancla_latlon=anc_0)
                                st.session_state.palmas = [p for p in st.session_state.palmas if p["lote"] != lote_act] + res
                                st.rerun()
                        with ca2:
                            if st.button("🧹", use_container_width=True):
                                st.session_state.anclas_4 = []
                                st.rerun()

                    dist_m = st.slider("Distancia (m):", 7.5, 10.5, float(st.session_state.dist_calibrada), 0.05)
                    ang_m = st.slider("Ángulo (°):", -45.0, 45.0, float(st.session_state.ang_calibrado), 0.1)
                    sens_ia = st.slider("Sensibilidad IA:", 0.15, 0.90, 0.45, 0.02)

                    ancla_act = st.session_state.anclas_4[0] if st.session_state.anclas_4 else ((palmas_lote[0]["lat"], palmas_lote[0]["lon"]) if palmas_lote else None)
                    if st.button("🚀 Conteo IA + Fallas", type="primary", use_container_width=True):
                        geom_p = gpd.read_file(st.session_state.lotes_kml[lote_act]["geojson"]).geometry.iloc[0]
                        with st.spinner("Detectando cogollos..."):
                            res = conteo_ia_con_fallas(geom_p, lote_act, dist_m, ang_m, sens_ia, ancla_act)
                            st.session_state.palmas = [p for p in st.session_state.palmas if p["lote"] != lote_act] + res
                            st.rerun()

            # PANEL 3: CAPAS VISUALES Y SATÉLITE
            elif st.session_state.panel_activo == "Capas":
                st.caption("MAPA BASE")
                st.session_state.mapa_base = st.radio("Base", ["Satélite", "Híbrido", "Oscuro"], horizontal=True, label_visibility="collapsed")
                st.divider()
                st.caption("COLOR DEL LOTE")
                st.session_state.ver_ndvi = st.toggle("🛰️ Vigor del satélite (NDVI)", value=st.session_state.ver_ndvi)
                st.session_state.ver_suelo = st.toggle("🟤 Suelo (Textura 0-30 cm)", value=st.session_state.ver_suelo)
                if st.session_state.ver_suelo:
                    s_info = obtener_suelo_lote(round(centro[0], 4), round(centro[1], 4))
                    st.info(f"pH: {s_info['pH']} · Arcilla: {s_info['Arcilla']}% · Arena: {s_info['Arena']}%")
                st.divider()
                st.caption("PALMAS")
                st.session_state.ver_puntos = st.toggle("🟢 Puntos de palmas", value=st.session_state.ver_puntos)
                st.session_state.ver_malla = st.toggle("🕸️ Malla triangular", value=st.session_state.ver_malla)
                st.session_state.ver_etiquetas = st.toggle("🏷️ Etiquetas L-P", value=st.session_state.ver_etiquetas)
                st.session_state.solo_fallas = st.toggle("🔴 Ver SOLO fallas", value=st.session_state.solo_fallas)

            # PANEL 4: EDICIÓN, SANIDAD, CANALES Y NOTAS
            elif st.session_state.panel_activo in ["Editar", "Sanidad"]:
                if st.session_state.idx_palma_sel is not None and 0 <= st.session_state.idx_palma_sel < len(st.session_state.palmas):
                    p_act = st.session_state.palmas[st.session_state.idx_palma_sel]
                    st.info(f"📍 Palma: **{p_act['id']}** ({p_act['estado']})")
                    est_n = st.selectbox("Estado:", ["Sana", "Falla", "Resiembra"], index=["Sana", "Falla", "Resiembra"].index(p_act["estado"]) if p_act["estado"] in ["Sana", "Falla", "Resiembra"] else 0)
                    caso_n = st.selectbox("Caso sanitario:", ["", "PC (Pudrición Cogollo)", "Anillo Rojo", "Marchitez", "Deficiencia N/K"])
                    if st.button("✅ Guardar en Palma", type="primary", use_container_width=True):
                        st.session_state.palmas[st.session_state.idx_palma_sel]["estado"] = est_n
                        st.session_state.palmas[st.session_state.idx_palma_sel]["caso"] = caso_n
                        st.session_state.idx_palma_sel = None
                        st.rerun()
                else:
                    st.caption("Toca una palma en el mapa para editarla, o usa las herramientas de trazado:")

                st.divider()
                st.markdown("**💧 Canales / Vías y 📝 Notas**")
                if st.session_state.clic_mapa:
                    nota_txt = st.text_input("Nota en punto tocado:")
                    if st.button("➕ Guardar Nota", use_container_width=True) and nota_txt:
                        st.session_state.notas.append({"lote": lote_act, "lat": st.session_state.clic_mapa[0], "lon": st.session_state.clic_mapa[1], "texto": nota_txt})
                        st.session_state.clic_mapa = None
                        st.rerun()

                    if st.button("〰️ Añadir vértice a Canal/Vía", use_container_width=True):
                        st.session_state.pts_canal_temp.append(tuple(st.session_state.clic_mapa))
                        st.session_state.clic_mapa = None
                        st.rerun()

                if len(st.session_state.pts_canal_temp) >= 2:
                    nom_c = st.text_input("Nombre canal/vía:", value="Drenaje Principal")
                    if st.button("✅ Cerrar y Guardar Línea", type="primary", use_container_width=True):
                        mts = sum(
                            math.hypot(
                                (st.session_state.pts_canal_temp[i+1][0] - st.session_state.pts_canal_temp[i][0]) * 111320.0,
                                (st.session_state.pts_canal_temp[i+1][1] - st.session_state.pts_canal_temp[i][1]) * 111320.0 * math.cos(math.radians(st.session_state.pts_canal_temp[i][0])),
                            )
                            for i in range(len(st.session_state.pts_canal_temp) - 1)
                        )
                        st.session_state.canales.append({"lote": lote_act, "nombre": nom_c, "metros": round(mts, 1), "coords": st.session_state.pts_canal_temp})
                        st.session_state.pts_canal_temp = []
                        st.rerun()

            # PANEL 5: EXPORTACIÓN QGIS (LOTE Y FINCA COMPLETA) Y NUBE
            elif st.session_state.panel_activo == "Exportar":
                if st.button("☁️ Sincronizar con GitHub", type="primary", use_container_width=True):
                    ok, msg = guardar_en_nube(GH_TOKEN, GH_REPO, {
                        "actualizado": datetime.now().strftime("%d/%m/%Y %H:%M"),
                        "lotes_kml": st.session_state.lotes_kml,
                        "palmas": st.session_state.palmas,
                        "canales": st.session_state.canales,
                        "notas": st.session_state.notas,
                    })
                    if ok:
                        st.session_state.ultima_sync = datetime.now().strftime("%d/%m/%Y %H:%M")
                        st.toast("✅ Guardado en nube")
                    else:
                        st.error(msg)

                if palmas_lote:
                    st.caption(f"📍 LOTE ACTUAL ({lote_act})")
                    df_out = pd.DataFrame(palmas_lote)
                    gdf_utm = gpd.GeoDataFrame(df_out, geometry=[Point(xy) for xy in zip(df_out["lon"], df_out["lat"])], crs="EPSG:4326").to_crs(epsg=2202)
                    gdf_utm["Este_X"] = gdf_utm.geometry.x.round(3)
                    gdf_utm["Norte_Y"] = gdf_utm.geometry.y.round(3)
                    st.download_button("🗺️ GeoJSON Lote (EPSG:2202)", gdf_utm.to_json().encode("utf-8"), f"{lote_act}_REGVEN19N.geojson", use_container_width=True)
                    st.download_button("📊 CSV Lote (Este/Norte)", gdf_utm.drop(columns="geometry").to_csv(index=False).encode("utf-8"), f"{lote_act}_REGVEN19N.csv", use_container_width=True)

                if len(st.session_state.palmas) > len(palmas_lote):
                    st.divider()
                    st.caption("📦 EXPORTACIÓN MAESTRA (TODA LA FINCA)")
                    df_all = pd.DataFrame(st.session_state.palmas)
                    gdf_all_utm = gpd.GeoDataFrame(
                        df_all,
                        geometry=[Point(xy) for xy in zip(df_all["lon"], df_all["lat"])],
                        crs="EPSG:4326",
                    ).to_crs(epsg=2202)
                    gdf_all_utm["Este_X"] = gdf_all_utm.geometry.x.round(3)
                    gdf_all_utm["Norte_Y"] = gdf_all_utm.geometry.y.round(3)

                    st.download_button(
                        "🌎 Finca Completa GeoJSON (EPSG:2202)",
                        gdf_all_utm.to_json().encode("utf-8"),
                        "Finca_Completa_REGVEN19N.geojson",
                        use_container_width=True,
                    )
                    st.download_button(
                        "📑 Finca Completa CSV (Este/Norte)",
                        gdf_all_utm.drop(columns="geometry").to_csv(index=False).encode("utf-8"),
                        "Finca_Completa_REGVEN19N.csv",
                        use_container_width=True,
                    )

            st.markdown("</div>", unsafe_allow_html=True)

# 3. BARRA LATERAL DERECHA
with col_nav_der:
    if st.button("🎯\nGPS", key="btn_gps", use_container_width=True, type="primary" if st.session_state.modo_gps_vivo else "secondary"):
        st.session_state.modo_gps_vivo = not st.session_state.modo_gps_vivo
        if not st.session_state.modo_gps_vivo:
            st.session_state.grabando_track = False
        st.rerun()

    if st.button("〰️\nTrack", key="btn_track", use_container_width=True, type="primary" if st.session_state.grabando_track else "secondary"):
        st.session_state.grabando_track = not st.session_state.grabando_track
        if st.session_state.grabando_track:
            st.session_state.modo_gps_vivo = True
        st.rerun()

    if st.button("✏️\nEditar", key="btn_editar", use_container_width=True, type="primary" if st.session_state.panel_activo == "Editar" else "secondary"):
        st.session_state.panel_activo = None if st.session_state.panel_activo == "Editar" else "Editar"
        st.rerun()

    if st.button("📚\nCapas", key="btn_capas", use_container_width=True, type="primary" if st.session_state.panel_activo == "Capas" else "secondary"):
        st.session_state.panel_activo = None if st.session_state.panel_activo == "Capas" else "Capas"
        st.rerun()

    st.markdown(
        f"""
        <div class="side-card" style="text-align:center; padding:8px 4px;">
            <div style="font-size:15px; font-weight:800; color:#ffab40;">{clima_hoy['t_act']}°</div>
            <div style="font-size:10px; color:#cbb6f5;">{clima_hoy['t_min']}-{clima_hoy['t_max']}°</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
