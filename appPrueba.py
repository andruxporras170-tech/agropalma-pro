import base64
from datetime import datetime
from io import BytesIO
import json
import os
import tempfile
import xml.etree.ElementTree as ET
import geopandas as gpd
import pandas as pd
import requests
from shapely.geometry import Polygon
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(
    page_title="AgroPalma PRUEBAS · Radar & Lámpara GPS",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
    html, body, .stApp {
        background-color: #0f111a;
        color: #f0f2f6;
        font-family: 'Inter', sans-serif;
    }
    header[data-testid="stHeader"] { background: transparent; height: 0px; }
    .block-container { padding-top: 0.6rem; padding-bottom: 0.6rem; max-width: 99%; }
    .test-banner {
        background: #2b1d0e; border: 1px solid #ff9100; color: #ffd180;
        padding: 6px 12px; border-radius: 10px; font-size: 12px; font-weight: 700;
        margin-bottom: 8px; text-align: center;
    }
    .kpi-box {
        background: linear-gradient(135deg, #181c2c 0%, #20263b 100%);
        border: 1px solid #2e3654; border-radius: 14px; padding: 12px 16px; margin-bottom: 10px;
    }
    .kpi-title { font-size: 11px; font-weight: 700; color: #8c98be; text-transform: uppercase; letter-spacing: 0.6px; }
    .kpi-val { font-size: 32px; font-weight: 800; color: #ffffff; line-height: 1.1; margin-top: 4px; }
    .kpi-badge-ok { color: #00e676; font-size: 13px; font-weight: 700; }
    .kpi-badge-bad { color: #ff1744; font-size: 13px; font-weight: 700; }
    div.stButton > button[kind="primary"] {
        background-color: #00e676 !important; color: #0a140f !important;
        font-weight: 800 !important; border: none !important; border-radius: 10px !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

GH_TOKEN = st.secrets.get("GITHUB_TOKEN", "").strip()
GH_REPO = st.secrets.get("GITHUB_REPO", "andruxporras170-tech/agropalma-pro").strip()
ARCHIVO_NUBE = "base_datos_pruebas_agropalma.json"

def url_nube():
    return "https://api." + "github.com" + "/repos/" + f"{GH_REPO}/contents/{ARCHIVO_NUBE}"

def cargar_nube():
    if not GH_TOKEN:
        return None
    headers = {"Authorization": f"token {GH_TOKEN}", "Accept": "application/vnd.github.v3+json"}
    try:
        r = requests.get(url_nube(), headers=headers, timeout=12)
        if r.status_code == 200:
            data = r.json()
            raw = (
                base64.b64decode(data["content"]).decode("utf-8")
                if data.get("content")
                else requests.get(data["download_url"], headers=headers, timeout=12).text
            )
            return json.loads(raw)
    except Exception:
        pass
    return None

def guardar_nube():
    if not GH_TOKEN:
        st.warning("⚠️ Configura GITHUB_TOKEN en Secrets para guardar en la nube.")
        return False
    headers = {"Authorization": f"token {GH_TOKEN}", "Accept": "application/vnd.github.v3+json"}
    sha = None
    try:
        r_get = requests.get(url_nube(), headers=headers, timeout=10)
        if r_get.status_code == 200:
            sha = r_get.json().get("sha")
    except Exception:
        pass

    payload = {
        "actualizado": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "lotes_kml": st.session_state.lotes_kml,
        "palmas": st.session_state.palmas,
    }
    b64 = base64.b64encode(json.dumps(payload, ensure_ascii=False).encode("utf-8")).decode("utf-8")
    body = {"message": f"Pruebas AgroPalma {payload['actualizado']}", "content": b64}
    if sha:
        body["sha"] = sha
    try:
        r_put = requests.put(url_nube(), headers=headers, json=body, timeout=20)
        if r_put.status_code in [200, 201]:
            st.session_state.ultima_sync = payload["actualizado"]
            return True
        st.error(f"Error GitHub ({r_put.status_code})")
    except Exception as e:
        st.error(f"Error de red: {e}")
    return False

def render_visor_gps_direccional(centro_lat, centro_lon, palmas_lote, poly_geojson_str=None, solo_fallas=False, guia_falla=True):
    puntos_js = []
    for p in palmas_lote:
        if solo_fallas and p["estado"] != "Falla":
            continue
        color = "#ff1744" if p["estado"] == "Falla" else ("#ffea00" if p["estado"] == "Resiembra" else "#00e676")
        puntos_js.append({
            "lat": p["lat"],
            "lon": p["lon"],
            "id": p["id"],
            "estado": p["estado"],
            "color": color,
            "radio": 6.5 if p["estado"] == "Falla" else 4.5,
        })

    puntos_json = json.dumps(puntos_js)
    poly_js = poly_geojson_str if poly_geojson_str else "null"
    guia_js = "true" if guia_falla else "false"
    leaflet_css = "https://unpkg.com" + "/leaflet@1.9.4/dist/leaflet.css"
    leaflet_js = "https://unpkg.com" + "/leaflet@1.9.4/dist/leaflet.js"
    tile_url = "https://mt1." + "google.com" + "/vt/lyrs=s&x={x}&y={y}&z={z}"

    html_code = f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="utf-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0">
      <link rel="stylesheet" href="{leaflet_css}" />
      <script src="{leaflet_js}"></script>
      <style>
        html, body {{ margin: 0; padding: 0; width: 100%; height: 100%; background: #0f111a; font-family: sans-serif; overflow: hidden; }}
        #map {{ position: absolute; top: 0; bottom: 0; left: 0; right: 0; width: 100%; height: 670px; border-radius: 14px; }}
        .hud-gps {{
          position: absolute; top: 12px; right: 12px; z-index: 1000;
          background: rgba(15, 17, 26, 0.92); border: 1px solid #00e5ff;
          color: #e0f7fa; padding: 10px 14px; border-radius: 12px;
          font-size: 12px; backdrop-filter: blur(4px); min-width: 215px;
        }}
        .radar-falla {{
          margin-top: 6px; padding-top: 6px; border-top: 1px solid #2e3654;
          color: #ffab40; font-weight: 700;
        }}
        .btn-row {{ display: flex; gap: 6px; margin-top: 8px; }}
        .btn-hud {{
          flex: 1; background: #00e5ff; color: #05161a; border: none; border-radius: 8px;
          padding: 6px 8px; font-weight: 800; cursor: pointer; font-size: 11px;
        }}
        .btn-hud-sec {{
          background: #1c2235; color: #e2e8f0; border: 1px solid #3b466b; border-radius: 8px;
          padding: 6px 8px; font-weight: 700; cursor: pointer; font-size: 11px;
        }}
        .avatar-wrap {{
          position: relative; width: 90px; height: 90px;
          display: flex; align-items: center; justify-content: center;
        }}
        .lampara-cono {{
          position: absolute; top: 0; left: 0; width: 90px; height: 90px;
          transform-origin: 45px 45px;
          transition: transform 0.12s ease-out;
          pointer-events: none;
        }}
        .avatar-centro {{
          position: relative; z-index: 2; width: 22px; height: 22px;
          background: #00e5ff; border: 3px solid #ffffff; border-radius: 50%;
          box-shadow: 0 0 12px #00e5ff, 0 0 24px rgba(0, 229, 255, 0.8);
        }}
      </style>
    </head>
    <body>
      <div class="hud-gps">
        <div>🧭 <b>Rumbo:</b> <span id="txt-rumbo">0°</span> · <b>GPS:</b> <span id="txt-acc">Buscando...</span></div>
        <div class="radar-falla" id="txt-radar">🎯 Falla cercana: calculando...</div>
        <div class="btn-row">
          <button class="btn-hud" onclick="activarBrujula()">🔦 Brújula</button>
          <button class="btn-hud-sec" onclick="centrarEnMi()">📍 Centrar</button>
        </div>
      </div>
      <div id="map"></div>

      <script>
        window.onload = function() {{
          const map = L.map('map', {{ maxZoom: 21 }}).setView([{centro_lat}, {centro_lon}], 18);
          L.tileLayer('{tile_url}', {{
            maxZoom: 21, attribution: 'Google Satellite'
          }}).addTo(map);

          const polyData = {poly_js};
          if (polyData) {{
            const capaPoly = L.geoJSON(polyData, {{
              style: {{ color: '#00e676', weight: 2.5, fillColor: '#00e676', fillOpacity: 0.05 }}
            }}).addTo(map);
            map.fitBounds(capaPoly.getBounds());
          }}

          const puntos = {puntos_json};
          const fallas = puntos.filter(p => p.estado === 'Falla');

          puntos.forEach(p => {{
            L.circleMarker([p.lat, p.lon], {{
              radius: p.radio,
              color: p.estado === 'Falla' ? '#ffffff' : '#000000',
              weight: 1.3,
              fillColor: p.color,
              fillOpacity: 1.0
            }}).bindPopup(`<b>${{p.id}}</b><br>Estado: ${{p.estado}}`).addTo(map);
          }});

          const avatarHtml = `
            <div class="avatar-wrap">
              <svg id="cono-luz" class="lampara-cono" viewBox="0 0 90 90">
                <defs>
                  <radialGradient id="hazGrad" cx="50%" cy="50%" r="50%">
                    <stop offset="0%" stop-color="#00e5ff" stop-opacity="0.90" />
                    <stop offset="65%" stop-color="#00e5ff" stop-opacity="0.35" />
                    <stop offset="100%" stop-color="#00e5ff" stop-opacity="0.0" />
                  </radialGradient>
                </defs>
                <path d="M45,45 L14,4 A45,45 0 0,1 76,4 Z" fill="url(#hazGrad)" />
                <line x1="45" y1="45" x2="45" y2="5" stroke="#ffffff" stroke-width="2" stroke-dasharray="3,2" opacity="0.95"/>
              </svg>
              <div class="avatar-centro"></div>
            </div>
          `;

          const avatarIcon = L.divIcon({{
            html: avatarHtml,
            className: '',
            iconSize: [90, 90],
            iconAnchor: [45, 45]
          }});

          let posActual = [{centro_lat}, {centro_lon}];
          let markerUsuario = L.marker(posActual, {{ icon: avatarIcon, zIndexOffset: 1000 }}).addTo(map);
          let circuloPrecision = null;
          let lineaGuia = null;
          const mostrarGuia = {guia_js};

          function distanciaMetros(lat1, lon1, lat2, lon2) {{
            const R = 6371000;
            const dLat = (lat2 - lat1) * Math.PI / 180;
            const dLon = (lon2 - lon1) * Math.PI / 180;
            const a = Math.sin(dLat/2) * Math.sin(dLat/2) +
                      Math.cos(lat1 * Math.PI / 180) * Math.cos(lat2 * Math.PI / 180) *
                      Math.sin(dLon/2) * Math.sin(dLon/2);
            return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
          }}

          function actualizarRadarFalla(lat, lon) {{
            if (!mostrarGuia || fallas.length === 0) {{
              document.getElementById('txt-radar').innerText = '✅ Sin fallas pendientes';
              if (lineaGuia) {{ map.removeLayer(lineaGuia); lineaGuia = null; }}
              return;
            }}
            let masCercana = null;
            let minDist = Infinity;
            fallas.forEach(f => {{
              const d = distanciaMetros(lat, lon, f.lat, f.lon);
              if (d < minDist) {{
                minDist = d;
                masCercana = f;
              }}
            }});
            if (masCercana) {{
              document.getElementById('txt-radar').innerText = `🎯 ${{masCercana.id}} a ${{minDist.toFixed(1)}} m`;
              const coordsLinea = [[lat, lon], [masCercana.lat, masCercana.lon]];
              if (!lineaGuia) {{
                lineaGuia = L.polyline(coordsLinea, {{
                  color: '#ff9100', weight: 2.5, dashArray: '6, 6', opacity: 0.9
                }}).addTo(map);
              }} else {{
                lineaGuia.setLatLngs(coordsLinea);
              }}
            }}
          }}

          actualizarRadarFalla(posActual[0], posActual[1]);

          window.centrarEnMi = function() {{
            map.setView(posActual, 20);
          }};

          window.actualizarRotacion = function(grados) {{
            const deg = Math.round(grados);
            document.getElementById('txt-rumbo').innerText = deg + '°';
            const cono = document.getElementById('cono-luz');
            if (cono) {{
              cono.style.transform = `rotate(${{deg}}deg)`;
            }}
          }};

          if ('geolocation' in navigator) {{
            navigator.geolocation.watchPosition(
              (pos) => {{
                const lat = pos.coords.latitude;
                const lon = pos.coords.longitude;
                const acc = Math.round(pos.coords.accuracy);
                posActual = [lat, lon];
                document.getElementById('txt-acc').innerText = acc + ' m';

                markerUsuario.setLatLng(posActual);
                actualizarRadarFalla(lat, lon);

                if (!circuloPrecision) {{
                  circuloPrecision = L.circle(posActual, {{
                    radius: acc, color: '#00e5ff', weight: 1, fillColor: '#00e5ff', fillOpacity: 0.08
                  }}).addTo(map);
                }} else {{
                  circuloPrecision.setLatLng(posActual);
                  circuloPrecision.setRadius(acc);
                }}

                if (pos.coords.heading !== null && !isNaN(pos.coords.heading)) {{
                  window.actualizarRotacion(pos.coords.heading);
                }}
              }},
              (err) => {{
                document.getElementById('txt-acc').innerText = 'Vista previa (sin GPS)';
              }},
              {{ enableHighAccuracy: true, maximumAge: 1000, timeout: 10000 }}
            );
          }}

          function manejarOrientacion(event) {{
            let heading = null;
            if (event.webkitCompassHeading !== undefined) {{
              heading = event.webkitCompassHeading;
            }} else if (event.alpha !== null) {{
              heading = 360 - event.alpha;
            }}
            if (heading !== null && !isNaN(heading)) {{
              window.actualizarRotacion(heading);
            }}
          }}

          window.activarBrujula = function() {{
            if (typeof DeviceOrientationEvent !== 'undefined' && typeof DeviceOrientationEvent.requestPermission === 'function') {{
              DeviceOrientationEvent.requestPermission()
                .then(state => {{
                  if (state === 'granted') {{
                    window.addEventListener('deviceorientation', manejarOrientacion, true);
                  }}
                }})
                .catch(console.error);
            }} else {{
              window.addEventListener('deviceorientationabsolute', manejarOrientacion, true);
              window.addEventListener('deviceorientation', manejarOrientacion, true);
            }}
          }};
        }};
      </script>
    </body>
    </html>
    """
    components.html(html_code, height=685)

def leer_poligonos(archivo_texto, nombre_defecto="Lote 1"):
    tmp_path = None
    gdf = gpd.GeoDataFrame()
    try:
        sufijo = ".kml" if "<kml" in archivo_texto.lower() else ".geojson"
        with tempfile.NamedTemporaryFile(delete=False, suffix=sufijo, mode="w", encoding="utf-8") as tmp:
            tmp.write(archivo_texto)
            tmp_path = tmp.name
        gdf = gpd.read_file(tmp_path)
    except Exception:
        try:
            root = ET.fromstring(archivo_texto)
            filas = []
            for idx, pm in enumerate(root.findall(".//{*}Placemark")):
                nom = pm.find("{*}name")
                coords = pm.find(".//{*}coordinates")
                if coords is not None and coords.text:
                    pts = [
                        (float(p.split(",")[0]), float(p.split(",")[1]))
                        for p in coords.text.strip().split()
                        if len(p.split(",")) >= 2
                    ]
                    if len(pts) >= 3:
                        filas.append({"Name": (nom.text or f"Lote {idx+1}").strip(), "geometry": Polygon(pts)})
            gdf = gpd.GeoDataFrame(filas, crs="EPSG:4326")
        except Exception:
            return gpd.GeoDataFrame()
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)

    if gdf.empty:
        return gpd.GeoDataFrame()
    gdf = gdf.to_crs(epsg=4326)
    gdf = gdf[gdf.geometry.geom_type.isin(["Polygon", "MultiPolygon"])].copy()
    if gdf.empty:
        return gpd.GeoDataFrame()
    gdf["geometry"] = gdf["geometry"].buffer(0)
    if "Name" not in gdf.columns:
        gdf["Name"] = [f"{nombre_defecto} ({i+1})" if len(gdf) > 1 else nombre_defecto for i in range(len(gdf))]
    else:
        gdf["Name"] = gdf["Name"].fillna(nombre_defecto).astype(str).str.strip()

    gdf_regven = gdf.to_crs(epsg=2202)
    gdf["Ha"] = (gdf_regven.geometry.area / 10000.0).round(2)
    centroides_wgs = gdf_regven.geometry.centroid.to_crs(epsg=4326)
    gdf["lat"] = centroides_wgs.y
    gdf["lon"] = centroides_wgs.x
    return gdf[["Name", "Ha", "lat", "lon", "geometry"]]

if "init_pruebas" not in st.session_state:
    nube = cargar_nube()
    st.session_state.lotes_kml = nube.get("lotes_kml", {}) if nube else {}
    st.session_state.palmas = nube.get("palmas", []) if nube else []
    st.session_state.ultima_sync = nube.get("actualizado", "Pruebas Local") if nube else "Pruebas Local"
    st.session_state.init_pruebas = True

st.markdown("<div class='test-banner'>🧪 ENTORNO DE PRUEBAS (appPrueba.py) · RADAR DE FALLA + LÁMPARA GPS</div>", unsafe_allow_html=True)

col_panel, col_mapa = st.columns([1.15, 2.85])

with col_panel:
    with st.expander("📂 Cargar Polígono (.kml/.geojson) o Puntos QGIS", expanded=not bool(st.session_state.lotes_kml or st.session_state.palmas)):
        up_poly = st.file_uploader("Lote (.kml / .geojson)", type=["kml", "geojson", "json"], key="up_p_test")
        if up_poly and st.button("📥 Cargar Polígono", type="primary", use_container_width=True):
            gdf_p = leer_poligonos(up_poly.getvalue().decode("utf-8", errors="ignore"), os.path.splitext(up_poly.name)[0])
            if not gdf_p.empty:
                for _, row in gdf_p.iterrows():
                    st.session_state.lotes_kml[row["Name"]] = {
                        "ha": float(row["Ha"]), "lat": float(row["lat"]), "lon": float(row["lon"]),
                        "geojson": gpd.GeoSeries([row.geometry]).to_json(),
                    }
                st.rerun()

        up_pts = st.file_uploader("Puntos QGIS (.geojson)", type=["geojson", "json"], key="up_q_test")
        if up_pts and st.button("📥 Importar Puntos QGIS", use_container_width=True):
            gdf_q = gpd.read_file(BytesIO(up_pts.getvalue()))
            if gdf_q.crs is None:
                gdf_q = gdf_q.set_crs(epsg=2202)
            gdf_q_utm = gdf_q.to_crs(epsg=2202)
            gdf_q_wgs = gdf_q.to_crs(epsg=4326)
            mask_pt = gdf_q_wgs.geometry.geom_type == "Point"
            lote_dest = list(st.session_state.lotes_kml.keys())[0] if st.session_state.lotes_kml else "Lote 1"
            for idx, (r_wgs, r_utm) in enumerate(zip(gdf_q_wgs[mask_pt].itertuples(), gdf_q_utm[mask_pt].itertuples())):
                est_raw = str(getattr(r_wgs, "estado", "Sana")).strip()
                est = "Falla" if est_raw.lower() in ["mala", "falla", "vacio", "vacío"] else est_raw
                lin, num = int(getattr(r_wgs, "linea", 1)), int(getattr(r_wgs, "palma", idx + 1))
                st.session_state.palmas.append({
                    "id": f"L{lin}-P{num}", "lote": lote_dest, "linea": lin, "palma": num,
                    "estado": est, "origen": "QGIS",
                    "lat": round(float(r_wgs.geometry.y), 7), "lon": round(float(r_wgs.geometry.x), 7),
                    "este_x": round(float(r_utm.geometry.x), 3), "norte_y": round(float(r_utm.geometry.y), 3),
                })
            st.rerun()

    lotes_disp = list(st.session_state.lotes_kml.keys()) or sorted(list(set(p["lote"] for p in st.session_state.palmas)))
    lote_act = st.selectbox("Lote activo:", lotes_disp if lotes_disp else ["Vista previa GPS"])
    palmas_lote = [p for p in st.session_state.palmas if p["lote"] == lote_act]

    sanas = len([p for p in palmas_lote if p["estado"] == "Sana"])
    fallas = len([p for p in palmas_lote if p["estado"] == "Falla"])
    ha_act = st.session_state.lotes_kml[lote_act]["ha"] if lote_act in st.session_state.lotes_kml else round(len(palmas_lote) / 143.0, 2)

    st.markdown(
        f"""
        <div class='kpi-box'>
            <div class='kpi-title'>{lote_act} · {ha_act} HA · EPSG:2202</div>
            <div class='kpi-val'>{sanas:,} <span class='kpi-badge-ok'>activas</span></div>
            <div class='kpi-badge-bad' style='margin-top:4px;'>⚠️ {fallas} fallas / malas</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    solo_fallas = st.toggle("🔴 Ver SOLO fallas ('malas')", value=False)
    guia_falla = st.toggle("🎯 Línea guía a falla más cercana", value=True)

    # Cambio rápido de estado por ID de palma (ej. L4-P12)
    if palmas_lote:
        with st.expander("✏️ Cambiar estado de palma en campo"):
            ids_lista = [p["id"] for p in palmas_lote]
            id_edit = st.selectbox("Palma:", ids_lista)
            nuevo_est = st.radio("Nuevo estado:", ["Sana", "Falla", "Resiembra"], horizontal=True)
            if st.button("✅ Aplicar cambio", use_container_width=True):
                for p in st.session_state.palmas:
                    if p["lote"] == lote_act and p["id"] == id_edit:
                        p["estado"] = nuevo_est
                        break
                st.rerun()

    if st.button("☁️ Guardar Pruebas en GitHub", type="primary", use_container_width=True):
        if guardar_nube():
            st.toast("✅ Guardado en base_datos_pruebas_agropalma.json")

with col_mapa:
    if lote_act in st.session_state.lotes_kml:
        centro = [st.session_state.lotes_kml[lote_act]["lat"], st.session_state.lotes_kml[lote_act]["lon"]]
        poly_str = st.session_state.lotes_kml[lote_act]["geojson"]
    elif palmas_lote:
        centro = [palmas_lote[0]["lat"], palmas_lote[0]["lon"]]
        poly_str = None
    else:
        centro = [8.9, -71.9]
        poly_str = None

    render_visor_gps_direccional(centro[0], centro[1], palmas_lote, poly_str, solo_fallas=solo_fallas, guia_falla=guia_falla)
