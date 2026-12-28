import base64
from datetime import datetime, timedelta
from io import BytesIO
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
from shapely.geometry import Polygon
import streamlit as st
from streamlit_folium import st_folium

st.set_page_config(
    page_title="AgroPalma Pro v8.0",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# --- ESTILO VISUAL OSCURO MÓVIL ---
st.markdown(
    """
<style>
    .stApp { background-color: #13091f; color: #ffffff; }
    header[data-testid="stHeader"] { background: transparent; }
    .pill-badge {
        background: #1f1135; border: 1.5px solid #7c4dff; border-radius: 18px;
        padding: 6px 14px; font-size: 15px; font-weight: bold; color: #ffffff;
        display: inline-block; margin-bottom: 6px;
    }
    .alert-card {
        background: #2b1224; border: 1.5px solid #ff5252; border-radius: 14px;
        padding: 12px 16px; margin: 10px 0; color: #ffcdd2;
    }
    .ok-card {
        background: #112921; border: 1.5px solid #00e676; border-radius: 14px;
        padding: 12px 16px; margin: 10px 0; color: #b9f6ca;
    }
    .bottom-sheet {
        background: #1b0e2e; border: 2px solid #00e676; border-radius: 20px;
        padding: 16px; margin-top: 8px; box-shadow: 0 -4px 20px rgba(0,230,118,0.25);
    }
    .linea-box {
        background: #281642; border-radius: 12px; padding: 8px;
        text-align: center; font-weight: bold; font-size: 18px; color: #ffffff;
    }
    div[data-testid="stMetric"] {
        background: #1c0f2e; border: 1px solid #311b52;
        padding: 8px 12px; border-radius: 12px;
    }
</style>
""",
    unsafe_allow_html=True,
)

# --- KML PRECARGADO DE FINCA DELIRIO ---
KML_DELIRIO_DEFAULT = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://opengis.net">
<Document id="root_doc"><name>DELIRIO LOTES.kml</name><Folder><name>el_delirio</name>
<Placemark><name>Melinas</name><ExtendedData><SchemaData schemaUrl="#el_delirio"><SimpleData name="LOTE">MELINAS</SimpleData><SimpleData name="ESTADO">VENCIDO</SimpleData></SchemaData></ExtendedData><MultiGeometry><Polygon><outerBoundaryIs><LinearRing><coordinates>-71.3750499069121,8.98838587613162,0 -71.37377337486571,8.98927322157853,0 -71.3716567614769,8.987279743620061,0 -71.3724945558465,8.98659936921168,0 -71.37320961600901,8.98602305206575,0 -71.3750499069121,8.98838587613162,0</coordinates></LinearRing></outerBoundaryIs></Polygon></MultiGeometry></Placemark>
<Placemark><name>1</name><ExtendedData><SchemaData schemaUrl="#el_delirio"><SimpleData name="LOTE">1</SimpleData><SimpleData name="ESTADO">VENCIDO</SimpleData><SimpleData name="AREA">18,3</SimpleData><SimpleData name="PALMA P.">2026</SimpleData><SimpleData name="PALMA RESI">240</SimpleData><SimpleData name="PALMAS TT">2266</SimpleData><SimpleData name="SIEMBRA">2021</SimpleData><SimpleData name="VARIEDAD">AVALANCH</SimpleData></SchemaData></ExtendedData><MultiGeometry><Polygon><outerBoundaryIs><LinearRing><coordinates>-71.3732129461624,8.98602351347254,0 -71.3716561997643,8.987284478054979,0 -71.3684804371123,8.98404255368099,0 -71.36953826233869,8.98310944871689,0 -71.37030668519991,8.982401058891689,0 -71.3709470375843,8.981868765972189,0 -71.37188971172409,8.981684082887901,0 -71.37237982604429,8.98211957065606,0 -71.3725345778705,8.982295667561759,0 -71.372678657157,8.982449085320511,0 -71.37276403747499,8.982561146987781,0 -71.3728227364435,8.982619845956339,0 -71.3728067276339,8.982619845956339,0 -71.3728200683085,8.982623848158751,0 -71.3714538227326,8.983719528803389,0 -71.3722788983236,8.98467692783821,0 -71.3732129461624,8.98602351347254,0</coordinates></LinearRing></outerBoundaryIs></Polygon></MultiGeometry></Placemark>
<Placemark><name>2</name><ExtendedData><SchemaData schemaUrl="#el_delirio"><SimpleData name="LOTE">2</SimpleData><SimpleData name="ESTADO">PENDIENTE</SimpleData><SimpleData name="AREA">24,20</SimpleData><SimpleData name="PALMA P.">3005</SimpleData><SimpleData name="PALMA RESI">139</SimpleData><SimpleData name="PALMAS TT">3144</SimpleData><SimpleData name="SIEMBRA">2021</SimpleData><SimpleData name="VARIEDAD">AVALANCH</SimpleData><SimpleData name="INICIO">2025/12/04</SimpleData></SchemaData></ExtendedData><MultiGeometry><Polygon><outerBoundaryIs><LinearRing><coordinates>-71.3684870171744,8.984040627809151,0 -71.36609861512321,8.98122873456647,0 -71.3657094285237,8.98032582165558,0 -71.36521126967629,8.97963696137443,0 -71.3689785959596,8.977441948953141,0 -71.3705353423577,8.97972647429232,0 -71.36999048111841,8.98031803792359,0 -71.36999048111841,8.980800629307,0 -71.37041080264591,8.981158680978551,0 -71.3707688543174,8.981283220690401,0 -71.37095237385419,8.981868765972189,0 -71.3705734986934,8.9821836058945,0 -71.37030668519991,8.982401058891689,0 -71.36953826233869,8.98310944871689,0 -71.3684870171744,8.984040627809151,0</coordinates></LinearRing></outerBoundaryIs></Polygon></MultiGeometry></Placemark>
<Placemark><name>3</name><ExtendedData><SchemaData schemaUrl="#el_delirio"><SimpleData name="LOTE">3</SimpleData><SimpleData name="ESTADO">VENCIDO</SimpleData><SimpleData name="AREA">24,20</SimpleData><SimpleData name="PALMA P.">2999</SimpleData><SimpleData name="PALMA RESI">270</SimpleData><SimpleData name="PALMAS TT">3269</SimpleData><SimpleData name="SIEMBRA">2021</SimpleData><SimpleData name="VARIEDAD">SUP_MILL</SimpleData></SchemaData></ExtendedData><MultiGeometry><Polygon><outerBoundaryIs><LinearRing><coordinates>-71.3689832902722,8.977439661980339,0 -71.3663044827976,8.979003189052159,0 -71.3652105474744,8.97963820516666,0 -71.3623716519037,8.97609492197318,0 -71.36629914652779,8.973576202594691,0 -71.36712626835759,8.97476885891056,0 -71.3689832902722,8.977439661980339,0</coordinates></LinearRing></outerBoundaryIs></Polygon></MultiGeometry></Placemark>
<Placemark><name>4</name><ExtendedData><SchemaData schemaUrl="#el_delirio"><SimpleData name="LOTE">4</SimpleData><SimpleData name="ESTADO">VENCIDO</SimpleData><SimpleData name="AREA">20,19</SimpleData><SimpleData name="PALMA P.">2640</SimpleData><SimpleData name="PALMA RESI">77</SimpleData><SimpleData name="PALMAS TT">2717</SimpleData><SimpleData name="SIEMBRA">2021</SimpleData><SimpleData name="VARIEDAD">MILLENIU</SimpleData></SchemaData></ExtendedData><MultiGeometry><Polygon><outerBoundaryIs><LinearRing><coordinates>-71.3623929969832,8.97611626705266,0 -71.36066404554541,8.97372561815104,0 -71.36427136397729,8.973490822276769,0 -71.3627345182548,8.97006493702043,0 -71.3617099544398,8.968490737408869,0 -71.3626277928574,8.967743659627111,0 -71.36457019509,8.96616946001555,0 -71.3641006033415,8.96858145399665,0 -71.36427136397729,8.96941391209633,0 -71.3651571847757,8.97142835397214,0 -71.3659256076369,8.972966533762079,0 -71.3663098190675,8.97357887072962,0 -71.3623929969832,8.97611626705266,0</coordinates></LinearRing></outerBoundaryIs></Polygon></MultiGeometry></Placemark>
<Placemark><name>5</name><ExtendedData><SchemaData schemaUrl="#el_delirio"><SimpleData name="LOTE">5</SimpleData><SimpleData name="ESTADO">REALIZADO</SimpleData><SimpleData name="AREA">24,70</SimpleData><SimpleData name="PALMA P.">2999</SimpleData><SimpleData name="PALMA RESI">205</SimpleData><SimpleData name="PALMAS TT">3249</SimpleData><SimpleData name="SIEMBRA">2021</SimpleData><SimpleData name="VARIEDAD">CHALLENG</SimpleData><SimpleData name="INICIO">2025/11/25</SimpleData><SimpleData name="CUMPLIDO">2025/12/03</SimpleData></SchemaData></ExtendedData><MultiGeometry><Polygon><outerBoundaryIs><LinearRing><coordinates>-71.3654026531897,8.965379692074841,0 -71.3663098190675,8.96644160977892,0 -71.3674090906607,8.96747684613363,0 -71.36909535193951,8.969024364395841,0 -71.3684763446346,8.96989951265447,0 -71.3677292668529,8.970710625674659,0 -71.3657548470011,8.972687713661379,0 -71.3650504593783,8.97119355809787,0 -71.36425001889781,8.96941391209633,0 -71.3641006033415,8.968560108917179,0 -71.36457019509,8.96619080509503,0 -71.3654026531897,8.965379692074841,0</coordinates></LinearRing></outerBoundaryIs></Polygon></MultiGeometry></Placemark>
<Placemark><name>6</name><ExtendedData><SchemaData schemaUrl="#el_delirio"><SimpleData name="LOTE">6</SimpleData><SimpleData name="ESTADO">VENCIDO</SimpleData><SimpleData name="AREA">24,36</SimpleData><SimpleData name="PALMA P.">2756</SimpleData><SimpleData name="PALMA RESI">84</SimpleData><SimpleData name="PALMAS TT">2840</SimpleData><SimpleData name="SIEMBRA">2021</SimpleData><SimpleData name="VARIEDAD">CHALLENG</SimpleData></SchemaData></ExtendedData><MultiGeometry><Polygon><outerBoundaryIs><LinearRing><coordinates>-71.36910602447919,8.96902703253078,0 -71.3683589466975,8.968386680146409,0 -71.36773993939261,8.967831708079959,0 -71.3663098190675,8.966449614183709,0 -71.3661177133522,8.9662575084684,0 -71.3653919806499,8.96540904155912,0 -71.36562677652419,8.964747344095279,0 -71.3662671289086,8.96438447774414,0 -71.36716362224669,8.963594709803431,0 -71.3675051435183,8.96246342059105,0 -71.36803877050529,8.96286897710115,0 -71.3715793855639,8.96553177576614,0 -71.36910602447919,8.96902703253078,0</coordinates></LinearRing></outerBoundaryIs></Polygon></MultiGeometry></Placemark>
<Placemark><name>7</name><ExtendedData><SchemaData schemaUrl="#el_delirio"><SimpleData name="LOTE">7</SimpleData><SimpleData name="ESTADO">VENCIDO</SimpleData><SimpleData name="AREA">25,77</SimpleData><SimpleData name="VARIEDAD">AVALANCH</SimpleData></SchemaData></ExtendedData><MultiGeometry><Polygon><outerBoundaryIs><LinearRing><coordinates>-71.37305486418281,8.96853609570276,0 -71.3729267937059,8.968434706575239,0 -71.37258527243431,8.968669502449499,0 -71.3707709406786,8.9666630649785,0 -71.3715820536988,8.96552110322639,0 -71.3727346879906,8.963856187027041,0 -71.37373790672611,8.963365250199031,0 -71.37510399181279,8.962319341304569,0 -71.3776867464297,8.96253279209936,0 -71.3776867464297,8.963130454324761,0 -71.3770890842043,8.96376547043926,0 -71.3754668581639,8.96627885354788,0 -71.37305486418281,8.96853609570276,0</coordinates></LinearRing></outerBoundaryIs></Polygon></MultiGeometry></Placemark>
<Placemark><name>8</name><ExtendedData><SchemaData schemaUrl="#el_delirio"><SimpleData name="LOTE">8</SimpleData><SimpleData name="ESTADO">VENCIDO</SimpleData><SimpleData name="AREA">41,08</SimpleData><SimpleData name="SIEMBRA">2022</SimpleData><SimpleData name="VARIEDAD">AVALANCH</SimpleData></SchemaData></ExtendedData><MultiGeometry><Polygon><outerBoundaryIs><LinearRing><coordinates>-71.37538147784601,8.97181256540275,0 -71.37286275846751,8.9690056874513,0 -71.37316158958021,8.968664166179639,0 -71.37305486418281,8.96853609570276,0 -71.37548820324341,8.96623616338892,0 -71.3770677391248,8.963738789089909,0 -71.3776654013502,8.96310377297541,0 -71.3780496127808,8.96310377297541,0 -71.37809230293981,8.96259149106792,0 -71.37888207088049,8.9626128361474,0 -71.3802668329118,8.96714733146918,0 -71.3788420488566,8.96875888496983,0 -71.37772943658869,8.970019578726539,0 -71.37538147784601,8.97181256540275,0</coordinates></LinearRing></outerBoundaryIs></Polygon></MultiGeometry></Placemark>
<Placemark><name>9</name><ExtendedData><SchemaData schemaUrl="#el_delirio"><SimpleData name="LOTE">9</SimpleData><SimpleData name="ESTADO">VENCIDO</SimpleData><SimpleData name="AREA">33,4</SimpleData><SimpleData name="SIEMBRA">2022</SimpleData><SimpleData name="VARIEDAD">AVALANCH</SimpleData></SchemaData></ExtendedData><MultiGeometry><Polygon><outerBoundaryIs><LinearRing><coordinates>-71.3802695010466,8.96714332926677,0 -71.38351395312741,8.96874421022768,0 -71.3845171718629,8.97064392230129,0 -71.3840689251939,8.9705371969039,0 -71.38340722773,8.970921408334521,0 -71.381443480418,8.97238888254868,0 -71.3796931839007,8.97383501168337,0 -71.37772943658869,8.975174415420661,0 -71.37538147784601,8.971807229132891,0 -71.37772943658869,8.970014242456671,0 -71.3802668329118,8.96714733146918,0 -71.3802695010466,8.96714332926677,0</coordinates></LinearRing></outerBoundaryIs></Polygon></MultiGeometry></Placemark>
<Placemark><name>10</name><ExtendedData><SchemaData schemaUrl="#el_delirio"><SimpleData name="LOTE">10</SimpleData><SimpleData name="ESTADO">VENCIDO</SimpleData><SimpleData name="AREA">36,9</SimpleData><SimpleData name="SIEMBRA">2022</SimpleData><SimpleData name="VARIEDAD">AVALANCH</SimpleData></SchemaData></ExtendedData><MultiGeometry><Polygon><outerBoundaryIs><LinearRing><coordinates>-71.38449582678339,8.970654594841029,0 -71.38545635536001,8.97263968723256,0 -71.38545635536001,8.97263968723256,0 -71.38430372106809,8.97372828628597,0 -71.38334319249159,8.974475364067731,0 -71.3810592689873,8.97647646526887,0 -71.38071774771571,8.97672726995274,0 -71.37935166262901,8.97762376329085,0 -71.37770809150921,8.97516907915079,0 -71.3797358740597,8.973760303905189,0 -71.3815288607359,8.97229282969103,0 -71.383449917889,8.970884054445429,0 -71.3840689251939,8.970526524364161,0 -71.38449582678339,8.970654594841029,0</coordinates></LinearRing></outerBoundaryIs></Polygon></MultiGeometry></Placemark>
<Placemark><name>Parcela</name><ExtendedData><SchemaData schemaUrl="#el_delirio"><SimpleData name="LOTE">PARCELA</SimpleData><SimpleData name="ESTADO">VENCIDO</SimpleData><SimpleData name="AREA">4,4</SimpleData></SchemaData></ExtendedData><MultiGeometry><Polygon><outerBoundaryIs><LinearRing><coordinates>-71.38430372106809,8.973722950016111,0 -71.3847306226577,8.97395774589037,0 -71.3854350102805,8.974149851605681,0 -71.3859259471085,8.974128506526201,0 -71.38624612330069,8.974363302400469,0 -71.3864168839365,8.97444868271838,0 -71.3863528486981,8.974854239228479,0 -71.3863528486981,8.974854239228479,0 -71.38652360933391,8.975153070341181,0 -71.3862034331417,8.97528114081805,0 -71.3862034331417,8.97547324653336,0 -71.38603267250591,8.97555862685128,0 -71.3858832569496,8.97570804240763,0 -71.3853496299626,8.975644007169191,0 -71.3848373480551,8.975409211294931,0 -71.38441044646549,8.975430556374411,0 -71.38332184741211,8.97444868271838,0 -71.38430372106809,8.973722950016111,0</coordinates></LinearRing></outerBoundaryIs></Polygon></MultiGeometry></Placemark>
<Placemark><name>11</name><ExtendedData><SchemaData schemaUrl="#el_delirio"><SimpleData name="LOTE">11</SimpleData><SimpleData name="ESTADO">VENCIDO</SimpleData><SimpleData name="AREA">32,4</SimpleData><SimpleData name="PALMA P.">4580</SimpleData><SimpleData name="PALMA RESI">227</SimpleData><SimpleData name="PALMAS TT">4807</SimpleData><SimpleData name="SIEMBRA">2022</SimpleData><SimpleData name="VARIEDAD">CHALLENG</SimpleData></SchemaData></ExtendedData><MultiGeometry><Polygon><outerBoundaryIs><LinearRing><coordinates>-71.37937300770849,8.97761842702098,0 -71.3786259299268,8.978120036388731,0 -71.37800692262191,8.97797062083238,0 -71.3773665702375,8.978397522421959,0 -71.3762139359457,8.97848290273987,0 -71.37491188609749,8.978120036388731,0 -71.37412211815671,8.977586409401759,0 -71.3736338494637,8.97683933162001,0 -71.37296948386491,8.97584144915437,0 -71.3724918877116,8.97543989484668,0 -71.3719902783438,8.97509036917022,0 -71.3716000739245,8.97479940468399,0 -71.37393001244141,8.973023898663181,0 -71.375424168005,8.971791220323279,0 -71.37772943658869,8.97516374288092,0 -71.37937300770849,8.97761842702098,0</coordinates></LinearRing></outerBoundaryIs></Polygon></MultiGeometry></Placemark>
<Placemark><name>12</name><ExtendedData><SchemaData schemaUrl="#el_delirio"><SimpleData name="LOTE">12</SimpleData><SimpleData name="ESTADO">VENCIDO</SimpleData><SimpleData name="AREA">35,72</SimpleData><SimpleData name="PALMA P.">2807</SimpleData><SimpleData name="PALMA RESI">446</SimpleData><SimpleData name="PALMAS TT">3253</SimpleData><SimpleData name="SIEMBRA">2021</SimpleData><SimpleData name="VARIEDAD">SUPRING</SimpleData></SchemaData></ExtendedData><MultiGeometry><Polygon><outerBoundaryIs><LinearRing><coordinates>-71.3786146823283,8.978136510415069,0 -71.37613464746811,8.980033007661151,0 -71.3728036202538,8.98265284840814,0 -71.371879685698,8.98168028571785,0 -71.3719526278998,8.98107243403641,0 -71.3714177184201,8.980075557278861,0 -71.37051809793159,8.979735160337251,0 -71.3686216006855,8.976975513703531,0 -71.3716000739245,8.97479940468399,0 -71.3729495046574,8.97578412440792,0 -71.37411657988569,8.97755905131771,0 -71.3749189441052,8.978118274864631,0 -71.3761832756026,8.97843435773898,0 -71.37732603676371,8.97836141553721,0 -71.37798251657961,8.97794807639383,0 -71.37863899639559,8.978118274864631,0 -71.3786146823283,8.978136510415069,0</coordinates></LinearRing></outerBoundaryIs></Polygon></MultiGeometry></Placemark>
<Placemark><name>13</name><ExtendedData><SchemaData schemaUrl="#el_delirio"><SimpleData name="LOTE">13</SimpleData><SimpleData name="ESTADO">VENCIDO</SimpleData><SimpleData name="AREA">29,1</SimpleData><SimpleData name="PALMA P.">3529</SimpleData><SimpleData name="PALMA RESI">325</SimpleData><SimpleData name="PALMAS TT">3854</SimpleData><SimpleData name="SIEMBRA">2022</SimpleData><SimpleData name="VARIEDAD">CHALLENG</SimpleData></SchemaData></ExtendedData><MultiGeometry><Polygon><outerBoundaryIs><LinearRing><coordinates>-71.37299813279191,8.96916461959708,0 -71.375417382484,8.971802695894519,0 -71.373909910314,8.97309134145916,0 -71.3686580717864,8.97698159222035,0 -71.3671019714819,8.974750776549479,0 -71.3710043792768,8.97101248870865,0 -71.37299813279191,8.96916461959708,0</coordinates></LinearRing></outerBoundaryIs></Polygon></MultiGeometry></Placemark>
<Placemark><name>14</name><ExtendedData><SchemaData schemaUrl="#el_delirio"><SimpleData name="LOTE">14</SimpleData><SimpleData name="ESTADO">VENCIDO</SimpleData><SimpleData name="AREA">28,1</SimpleData><SimpleData name="PALMA P.">3322</SimpleData><SimpleData name="PALMA RESI">262</SimpleData><SimpleData name="PALMAS TT">3584</SimpleData><SimpleData name="SIEMBRA">2021</SimpleData><SimpleData name="VARIEDAD">CHALLENG</SimpleData></SchemaData></ExtendedData><MultiGeometry><Polygon><outerBoundaryIs><LinearRing><coordinates>-71.3730102898255,8.96916461959708,0 -71.3671019714819,8.974750776549479,0 -71.36629960726241,8.97363232945564,0 -71.36576469778279,8.972665845282149,0 -71.36843924518109,8.969942669749321,0 -71.36907141092981,8.969024813710361,0 -71.3707733956378,8.966642035119129,0 -71.3730102898255,8.96916461959708,0</coordinates></LinearRing></outerBoundaryIs></Polygon></MultiGeometry></Placemark>
</Folder></Document></kml>"""

# --- LECTOR INTELIGENTE DE KML ---
def leer_kml_completo(kml_texto):
  ns = {"kml": "http://opengis.net"}
  root = ET.fromstring(kml_texto)
  filas = []
  for pm in root.findall(".//kml:Placemark", ns):
    nombre_el = pm.find("kml:name", ns)
    nombre = nombre_el.text.strip().replace("\u200b", "") if nombre_el is not None and nombre_el.text else "Lote"
    meta = {"Name": nombre}
    for sd in pm.findall(".//kml:SimpleData", ns):
      k = sd.attrib.get("name", "")
      v = sd.text.strip() if sd.text else ""
      meta[k] = v

    coords_el = pm.find(".//kml:coordinates", ns)
    if coords_el is not None and coords_el.text:
      pts = []
      for token in coords_el.text.strip().split():
        partes = token.split(",")
        if len(partes) >= 2:
          pts.append((float(partes[0]), float(partes[1])))
      if len(pts) >= 3:
        meta["geometry"] = Polygon(pts)
        filas.append(meta)

  gdf = gpd.GeoDataFrame(filas, crs="EPSG:4326")
  gdf["Ha"] = (gdf.to_crs(epsg=3857).geometry.area / 10000).round(2)
  gdf["lat"] = gdf.geometry.centroid.y
  gdf["lon"] = gdf.geometry.centroid.x
  return gdf

# --- INICIALIZAR MEMORIA DE SESIÓN ---
if "fincas_db" not in st.session_state:
  st.session_state.fincas_db = {"Delirio": KML_DELIRIO_DEFAULT}
if "palmas_db" not in st.session_state:
  st.session_state.palmas_db = []
if "casos_sanidad" not in st.session_state:
  st.session_state.casos_sanidad = []
if "tracks_gpx" not in st.session_state:
  st.session_state.tracks_gpx = []
if "linea_actual" not in st.session_state:
  st.session_state.linea_actual = 1
if "punto_pendiente" not in st.session_state:
  st.session_state.punto_pendiente = None
if "ultimo_clic" not in st.session_state:
  st.session_state.ultimo_clic = None
if "foco_mapa" not in st.session_state:
  st.session_state.foco_mapa = None
if "lote_previo" not in st.session_state:
  st.session_state.lote_previo = None
if "densidad" not in st.session_state:
  st.session_state.densidad = 143

# Callbacks seguros para que nunca se borre el formulario al tocar botones
def restar_linea():
  if st.session_state.linea_actual > 1:
    st.session_state.linea_actual -= 1

def sumar_linea():
  st.session_state.linea_actual += 1

def cancelar_marca():
  st.session_state.punto_pendiente = None

def guardar_palma(finca, lote, linea, num, estado, lat, lon):
  st.session_state.palmas_db.append({
      "Codigo": f"{linea}·{num}",
      "Finca": finca,
      "Lote": lote,
      "Linea": linea,
      "Numero": num,
      "Estado": estado,
      "Lat": round(lat, 6),
      "Lon": round(lon, 6),
      "Fecha": datetime.now().strftime("%d/%m/%Y %H:%M"),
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

# --- BARRA DE NAVEGACIÓN ---
nav = st.radio(
    "Navegación",
    ["🗺️ Mapa", "🏡 Fincas", "🎛️ Módulos", "🚶 Recorrer", "📋 Más / Gerencia"],
    horizontal=True,
    label_visibility="collapsed",
)

# ==============================================================================
# 1. PANTALLA FINCAS (ARCHIVO O PEGAR TEXTO KML PARA TELÉFONO)
# ==============================================================================
if nav == "🏡 Fincas":
  st.markdown("### 🌴 Fincas de Andrux")
  st.success(
      "✅ *Finca Delirio* (16 lotes) ya está precargada y lista para usar en"
      " tu teléfono."
  )

  tab_f1, tab_f2 = st.tabs(["📂 Subir Archivo KML", "📋 Pegar Texto KML (Móvil)"])
  with tab_f1:
    archivos_kml = st.file_uploader(
        "Cargar otras fincas (.kml)", accept_multiple_files=True
    )
    if archivos_kml:
      for f in archivos_kml:
        nom = (
            f.name.replace(".kml", "")
            .replace(".KML", "")
            .replace("LOTES", "")
            .strip()
        )
        st.session_state.fincas_db[nom] = f.getvalue().decode(
            "utf-8", errors="ignore"
        )
      st.success(f"✅ {len(archivos_kml)} finca(s) agregada(s).")

  with tab_f2:
    nom_nueva = st.text_input("Nombre de la nueva finca:", "Trinidad")
    txt_kml = st.text_area(
        "Si Android bloquea el archivo .kml, abre el archivo como texto, copia"
        " y pégalo aquí:",
        height=120,
    )
    if st.button("Guardar Finca desde Texto") and txt_kml.strip():
      st.session_state.fincas_db[nom_nueva] = txt_kml
      st.success(f"✅ Finca '{nom_nueva}' guardada.")

  resumen_fincas = []
  todos_gdfs = []
  for nom, kml_str in st.session_state.fincas_db.items():
    gdf_f = leer_kml_completo(kml_str)
    gdf_f["Finca"] = nom
    todos_gdfs.append(gdf_f)
    resumen_fincas.append({
        "Finca": nom,
        "Lotes": len(gdf_f),
        "Hectáreas": round(gdf_f["Ha"].sum(), 1),
        "lat": gdf_f["lat"].mean(),
        "lon": gdf_f["lon"].mean(),
    })

  df_fincas = pd.DataFrame(resumen_fincas)
  mapa_f = folium.Map(
      location=[df_fincas["lat"].mean(), df_fincas["lon"].mean()],
      zoom_start=13,
  )
  host_g = "mt1." + "google.com"
  folium.TileLayer(
      tiles=f"https://{host_g}/vt/lyrs=s&x={{x}}&y={{y}}&z={{z}}",
      attr="Google",
  ).add_to(mapa_f)

  for gdf_item in todos_gdfs:
    folium.GeoJson(
        gdf_item,
        style_function=lambda x: {
            "fillColor": "#00e5ff",
            "color": "#00e676",
            "weight": 2,
            "fillOpacity": 0.2,
        },
    ).add_to(mapa_f)

  for _, rf in df_fincas.iterrows():
    html_tag = f"""
    <div style="background:#1b0e2e; border:1.5px solid #7c4dff; border-radius:12px;
                padding:4px 10px; color:white; font-family:sans-serif; text-align:center;
                width:140px; box-shadow:0 2px 8px rgba(0,0,0,0.6);">
      <div style="font-weight:bold; font-size:13px;">{rf['Finca']}</div>
      <div style="font-size:11px; color:#b388ff;">{rf['Lotes']} lotes · {rf['Hectáreas']} ha</div>
    </div>
    """
    folium.Marker(
        location=[rf["lat"], rf["lon"]], icon=folium.DivIcon(html=html_tag)
    ).add_to(mapa_f)

  st_folium(mapa_f, width=1000, height=380, key="mapa_fincas_general")
  k1, k2, k3 = st.columns(3)
  k1.metric("Fincas Activas", f"{len(df_fincas)}")
  k2.metric("Total Lotes", f"{df_fincas['Lotes'].sum()}")
  k3.metric("Superficie Total", f"{df_fincas['Hectáreas'].sum():.1f} ha")
  st.stop()

# --- SELECTORES SUPERIORES DE FINCA Y LOTE ---
fincas_lista = list(st.session_state.fincas_db.keys())
c_top1, c_top2, c_top3 = st.columns([1.2, 1.2, 1])
with c_top1:
  finca_sel = st.selectbox("🌴 Finca:", fincas_lista)

gdf_lotes = leer_kml_completo(st.session_state.fincas_db[finca_sel])

with c_top2:
  lote_sel = st.selectbox("📍 Lote:", gdf_lotes["Name"].tolist())

if st.session_state.lote_previo != f"{finca_sel}_{lote_sel}":
  st.session_state.lote_previo = f"{finca_sel}_{lote_sel}"
  fila_l = gdf_lotes[gdf_lotes["Name"] == lote_sel].iloc[0]
  st.session_state.foco_mapa = [fila_l["lat"], fila_l["lon"]]
  st.session_state.punto_pendiente = None

gdf_lote_act = gdf_lotes[gdf_lotes["Name"] == lote_sel].iloc[0]
centro_lote = st.session_state.foco_mapa or [
    gdf_lote_act["lat"],
    gdf_lote_act["lon"],
]
ha_lote = gdf_lote_act["Ha"]
variedad_lote = gdf_lote_act.get("VARIEDAD", "--")
siembra_lote = gdf_lote_act.get("SIEMBRA", "--")
palmas_kml_tt = gdf_lote_act.get("PALMAS TT", "--")

palmas_lote = [
    p
    for p in st.session_state.palmas_db
    if p["Finca"] == finca_sel and p["Lote"] == lote_sel
]
with c_top3:
  st.markdown(
      f"<div class='pill-badge'>🌴 {len(palmas_lote)} marcadas</div>",
      unsafe_allow_html=True,
  )

# Clima del lote activo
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
  et0_15 = round(
      sum(filter(None, rc["daily"]["et0_fao_evapotranspiration"][:-1])), 1
  )
  balance_15 = round(lluvia_15 - et0_15, 1)
except Exception:
  t_act, t_min, t_max, lluvia_15, et0_15, balance_15 = 27, 24, 32, 0.0, 0.0, 0.0

# ==============================================================================
# 2. PANTALLA MAPA (CENSO POR LÍNEA + CAPAS + SIN REINICIO DE FORMULARIO)
# ==============================================================================
if nav == "🗺️ Mapa":
  b1, b2, b3 = st.columns([1.2, 1.2, 1])
  with b1:
    with st.popover("🗂️ Capas (Palmas y Tracks)", use_container_width=True):
      st.markdown("*PALMAS*")
      sw_puntos = st.toggle("Puntos de palmas", value=True)
      sw_numeros = st.toggle("Números de línea y palma (ej. 1·14)", value=True)
      st.divider()
      st.markdown("*TRACKS Y VIGOR*")
      sw_tracks = st.toggle("Tus tracks (GPX)", value=True)
      sw_ndvi = st.toggle("Verdor satélite (NDVI)", value=False)
      anio_ndvi = st.selectbox("Año NDVI:", ["2025", "2024", "Última limpia"])
  with b2:
    with st.popover("ℹ️ Ficha del Lote", use_container_width=True):
      st.write(f"*Lote:* {lote_sel} ({ha_lote} Ha)")
      st.write(f"*Variedad:* {variedad_lote} | *Siembra:* {siembra_lote}")
      st.write(f"*Población KML:* {palmas_kml_tt} palmas")
      up_t = st.file_uploader("Subir Track A-GPS (.gpx)")
      if up_t:
        st.session_state.tracks_gpx.append((up_t.name, up_t.getvalue()))
        st.success("Track agregado.")
  with b3:
    st.caption(f"💧 *{t_act}°* ({t_min}-{t_max}°) | Bal: *{balance_15} mm*")

  mapa = folium.Map(location=centro_lote, zoom_start=20, max_zoom=22)
  host_g = "mt1." + "google.com"
  folium.TileLayer(
      tiles=f"https://{host_g}/vt/lyrs=s&x={{x}}&y={{y}}&z={{z}}",
      attr="Google Satellite",
      max_zoom=22,
  ).add_to(mapa)

  LocateControl(auto_start=False, strings={"title": "GPS"}).add_to(mapa)

  if sw_ndvi:
    bounds = tuple(gdf_lotes.total_bounds)
    img_ndvi, _ = obtener_capa_satelital_limpia(
        bounds, gdf_lotes[["geometry"]].to_json(), anio_ndvi
    )
    if img_ndvi:
      folium.raster_layers.ImageOverlay(
          image=img_ndvi,
          bounds=[[bounds[1], bounds[0]], [bounds[3], bounds[2]]],
          opacity=0.6,
      ).add_to(mapa)

  for _, row in gdf_lotes.iterrows():
    es_act = row["Name"] == lote_sel
    folium.GeoJson(
        row.geometry,
        style_function=lambda x, s=es_act: {
            "fillColor": "none",
            "color": "#00e676" if s else "#69f0ae",
            "weight": 3 if s else 1.5,
        },
    ).add_to(mapa)

  if sw_tracks and st.session_state.tracks_gpx:
    for _, b_t in st.session_state.tracks_gpx:
      gt = gpd.read_file(BytesIO(b_t), layer="tracks").to_crs(epsg=4326)
      folium.GeoJson(
          gt, style_function=lambda x: {"color": "#7c4dff", "weight": 3}
      ).add_to(mapa)

  if sw_puntos:
    for p in palmas_lote:
      col_p = (
          "#00e676"
          if p["Estado"] == "Sana"
          else ("#ffea00" if p["Estado"] == "Resiembra" else "#ff1744")
      )
      folium.CircleMarker(
          location=[p["Lat"], p["Lon"]],
          radius=11,
          color=col_