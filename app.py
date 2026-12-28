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

  if tiene_kml:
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
