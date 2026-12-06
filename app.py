import streamlit as st
import datetime
import gspread
import pandas as pd
import io
import zipfile
import json
import os
import base64
import unicodedata
import urllib.parse
import random
import time
from oauth2client.service_account import ServiceAccountCredentials
from fpdf import FPDF
from fpdf.enums import XPos, YPos

# --- 1. CONFIGURACIÓN DE PÁGINA (Debe ir siempre primero) ---
st.set_page_config(
    page_title="Qué Rollo POS | Roles de Canela & Más",
    page_icon="🥐",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ==========================================
#      CONSTANTES, RECETA Y PALETA DE MARCA
# ==========================================
NOMBRE_SHEET = os.getenv("SHEET_NAME", "Ventas_RolesCanela")
PRODUCTO_BASE = "Rol de Canela Base"
RENDIMIENTO_LOTE = 12
PRECIO_PIEZA_DEFAULT = 55.0
PRECIO_CAFE_INDIVIDUAL = 55.0
PRECIO_PROMO_COMBO = 95.0  # 1 Rol ($55) + 1 Café ($40 en promo)
COSTO_PROMEDIO_ROL = 21.23
META_ROLES_STAND = 100
PRESUPUESTO_STAND = 2500.0

DATOS_TRANSFERENCIA = {
    "clabe": "722969040850564557",
    "beneficiario": "Juan Angel Lopez de la Cruz",
    "institucion": "Mercado Pago W",
}

HEX_CREMA = "#F4E7D6"
HEX_CANELA = "#EB6B2F"
HEX_ROSA = "#E25A9C"
HEX_ROSA_CLARO = "#F7C7E8"
HEX_LILA = "#D4B5F6"
HEX_CAFE = "#2D1B14"

COLOR_CANELA = (235, 107, 47)
COLOR_CREMA = (244, 231, 214)
COLOR_ROSA = (226, 90, 156)
COLOR_ROSA_CLARO = (247, 199, 232)
COLOR_LILA = (212, 181, 246)
COLOR_CAFE_OSCURO = (45, 27, 20)
COLOR_MENTA = (202, 255, 191)
COLOR_CORAL = (255, 173, 173)
COLOR_BLANCO = (255, 255, 255)

# Receta exacta solo de la Masa para 12 roles (para cálculo de merma de masa cruda)
RECETA_MASA = {
    "Harina de trigo": 570.0,
    "Leche en polvo": 30.0,
    "Levadura seca": 15.0,
    "Leche": 270.0,
    "Vainilla": 15.0,
    "Azúcar blanca": 60.0,
    "Sal": 5.0,
    "Huevo": 2.0,
    "Mantequilla": 90.0,
}

# Receta completa oficial para 1 lote de 12 roles (Masa + Relleno + Frosting)
RECETA_ROL = {
    "Harina de trigo": 570.0,
    "Leche en polvo": 30.0,
    "Levadura seca": 15.0,
    "Leche": 270.0,
    "Vainilla": 37.0,
    "Azúcar blanca": 60.0,
    "Azúcar mascabado": 80.0,
    "Azúcar pulverizada": 60.0,
    "Sal": 7.0,
    "Huevo": 2.0,
    "Mantequilla": 210.0,
    "Queso crema": 160.0,
    "Canela molida": 10.0,
}

SABORES_MENU = [
    "Rol Clásico",
    "Rol Nutella",
    "Rol Ferrero",
    "Rol Oreo",
    "Rol Dulce de Leche",
    "Rol Frutos Rojos",
    "Rol Hershey's Cookies",
]

SABORES_CAFE = [
    "Café Caramelo",
    "Café Vainilla",
    "Café Avellana",
    "Café Baileys",
    "Café Clásico (Americano)",
]

# Permisos estrictos: Juan Ángel = único admin; Nelly = encargada de producción; resto = vendedores
EQUIPO_QUERROLLO = {
    "Juan Ángel (Admin)": {"rol": "admin", "pin_key": "pin_juan_angel", "pin_default": "2026"},
    "Nelly Alba (Producción)": {"rol": "produccion", "pin_key": "pin_nelly", "pin_default": "1111"},
    "Gabriel Eduardo": {"rol": "vendedor", "pin_key": "pin_gabriel_eduardo", "pin_default": "2222"},
    "Iván": {"rol": "vendedor", "pin_key": "pin_ivan", "pin_default": "3333"},
    "Daniela": {"rol": "vendedor", "pin_key": "pin_daniela", "pin_default": "4444"},
    "Alejandra": {"rol": "vendedor", "pin_key": "pin_alejandra", "pin_default": "5555"},
    "Freddy": {"rol": "vendedor", "pin_key": "pin_freddy", "pin_default": "6666"},
}


# ==========================================
#      UTILIDADES VISUALES, LOGO Y QR
# ==========================================
def encontrar_archivo(candidatos):
    for nombre in candidatos:
        if os.path.exists(nombre):
            return nombre
    return None


def encontrar_logo():
    return encontrar_archivo(["logo.jpg", "logo.png", "logo.jpeg"])


def encontrar_qr():
    return encontrar_archivo(["qr.jpg", "qr.png", "qr.jpeg"])


@st.cache_data
def imagen_base64(ruta):
    if not ruta or not os.path.exists(ruta):
        return None
    ext = ruta.split(".")[-1].lower()
    mime = "image/png" if ext == "png" else "image/jpeg"
    with open(ruta, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("utf-8")
    return f"data:{mime};base64,{b64}"


def logo_base64():
    return imagen_base64(encontrar_logo())


def qr_base64():
    return imagen_base64(encontrar_qr())


def inyectar_estilo_querollo():
    st.markdown(
        f"""
        <style>
        .stApp {{
            background-color: {HEX_CREMA};
            color: {HEX_CAFE};
        }}
        section[data-testid="stSidebar"] {{
            background-color: {HEX_ROSA_CLARO};
            border-right: 3px solid {HEX_CAFE};
        }}
        h1, h2, h3, h4 {{
            color: {HEX_CAFE} !important;
            font-weight: 800 !important;
        }}
        div[data-testid="stMetric"] {{
            background-color: #FFFFFF;
            border: 3px solid {HEX_CAFE};
            border-radius: 14px;
            padding: 12px 14px;
            box-shadow: 5px 5px 0px {HEX_CAFE};
            overflow: visible !important;
        }}
        div[data-testid="stMetricLabel"] {{
            color: {HEX_CAFE};
            font-weight: 700;
            white-space: normal !important;
            overflow: visible !important;
            text-overflow: clip !important;
            font-size: 0.9rem !important;
        }}
        div[data-testid="stMetricValue"] {{
            color: {HEX_CANELA};
            font-weight: 900;
            font-size: 1.55rem !important;
            white-space: normal !important;
            overflow: visible !important;
            text-overflow: clip !important;
        }}
        button[kind="primary"] {{
            background-color: {HEX_CANELA} !important;
            color: #FFFFFF !important;
            border: 3px solid {HEX_CAFE} !important;
            border-radius: 12px !important;
            box-shadow: 4px 4px 0px {HEX_CAFE} !important;
            font-weight: 800 !important;
            transition: transform 0.1s ease, box-shadow 0.1s ease !important;
        }}
        button[kind="primary"]:hover {{
            background-color: {HEX_ROSA} !important;
            transform: translate(-1px, -1px);
            box-shadow: 5px 5px 0px {HEX_CAFE} !important;
        }}
        button[kind="secondary"], div[data-testid="stPopover"] > button {{
            background-color: #FFFFFF !important;
            color: {HEX_CAFE} !important;
            border: 2px solid {HEX_CAFE} !important;
            border-radius: 10px !important;
            box-shadow: 3px 3px 0px {HEX_CAFE} !important;
            font-weight: 700 !important;
        }}
        button[kind="secondary"]:hover, div[data-testid="stPopover"] > button:hover {{
            background-color: {HEX_LILA} !important;
        }}
        button[data-baseweb="tab"] {{
            background-color: #FFFFFF !important;
            color: {HEX_CAFE} !important;
            border: 2px solid {HEX_CAFE} !important;
            border-radius: 10px 10px 0 0 !important;
            margin-right: 6px !important;
            padding: 8px 16px !important;
            font-weight: 800 !important;
        }}
        button[data-baseweb="tab"][aria-selected="true"] {{
            background-color: {HEX_CANELA} !important;
            color: #FFFFFF !important;
            box-shadow: 3px -2px 0px {HEX_CAFE} !important;
        }}
        div[data-testid="stForm"] {{
            background-color: #FFFFFF;
            border: 3px solid {HEX_CAFE};
            border-radius: 16px;
            padding: 18px;
            box-shadow: 6px 6px 0px {HEX_CAFE};
        }}
        details[data-testid="stExpander"] {{
            background-color: #FFFFFF;
            border: 2px solid {HEX_CAFE};
            border-radius: 12px;
            box-shadow: 4px 4px 0px {HEX_CAFE};
        }}
        .qr-banner {{
            display: flex;
            align-items: center;
            gap: 18px;
            background: linear-gradient(90deg, {HEX_CANELA} 0%, {HEX_ROSA} 100%);
            border: 3px solid {HEX_CAFE};
            border-radius: 18px;
            padding: 16px 22px;
            box-shadow: 6px 6px 0px {HEX_CAFE};
            margin-bottom: 18px;
            color: #FFFFFF;
        }}
        .qr-banner img {{
            width: 72px;
            height: 72px;
            object-fit: cover;
            border-radius: 14px;
            border: 3px solid {HEX_CAFE};
            background: #FFFFFF;
        }}
        .qr-banner-title {{
            font-size: 1.9rem;
            font-weight: 900;
            margin: 0;
            line-height: 1.1;
            color: #FFFFFF;
        }}
        .qr-banner-sub {{
            font-size: 0.95rem;
            font-weight: 600;
            margin: 4px 0 0 0;
            color: {HEX_CREMA};
        }}
        .qr-total-card {{
            border: 3px solid {HEX_CAFE};
            border-radius: 16px;
            padding: 18px 20px;
            box-shadow: 6px 6px 0px {HEX_CAFE};
            text-align: center;
            margin: 10px 0 14px 0;
        }}
        .qr-cambio-card {{
            background-color: #D4F8E8;
            border: 3px solid {HEX_CAFE};
            border-radius: 14px;
            padding: 12px 16px;
            box-shadow: 4px 4px 0px {HEX_CAFE};
            text-align: center;
            margin: 8px 0 12px 0;
        }}
        .qr-transfer-card {{
            background-color: #FFFFFF;
            border: 3px solid {HEX_CAFE};
            border-radius: 14px;
            padding: 14px 16px;
            box-shadow: 4px 4px 0px {HEX_CAFE};
            margin: 10px 0;
        }}
        .qr-badge {{
            display: inline-block;
            padding: 6px 14px;
            border: 2px solid {HEX_CAFE};
            border-radius: 999px;
            font-weight: 800;
            font-size: 0.88rem;
            box-shadow: 2px 2px 0px {HEX_CAFE};
            margin-bottom: 8px;
        }}
        .qr-wa-btn {{
            display: block;
            width: 100%;
            text-align: center;
            background-color: #25D366;
            color: #FFFFFF !important;
            text-decoration: none !important;
            border: 3px solid {HEX_CAFE};
            border-radius: 12px;
            padding: 10px 14px;
            font-weight: 800;
            box-shadow: 4px 4px 0px {HEX_CAFE};
        }}
        .qr-wa-btn:hover {{
            background-color: #1EBE5D;
        }}
        .qr-step-pill {{
            display: inline-block;
            background-color: {HEX_CAFE};
            color: {HEX_CREMA};
            padding: 3px 10px;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 800;
            letter-spacing: 0.8px;
            margin-bottom: 6px;
        }}
        .qr-ref-box {{
            background-color: #FFF3B0;
            border: 3px dashed {HEX_CAFE};
            border-radius: 12px;
            padding: 10px 14px;
            text-align: center;
            margin: 8px 0 10px 0;
        }}
        .qr-progress-box {{
            background-color: #FFFFFF;
            border: 3px solid {HEX_CAFE};
            border-radius: 14px;
            padding: 10px 14px;
            box-shadow: 4px 4px 0px {HEX_CAFE};
            margin-bottom: 12px;
        }}
        /* Botones táctiles + y - más grandes y fáciles de tocar en celular */
        button[data-testid="stNumberInputStepUp"], button[data-testid="stNumberInputStepDown"] {{
            background-color: {HEX_ROSA_CLARO} !important;
            color: {HEX_CAFE} !important;
            border-left: 2px solid {HEX_CAFE} !important;
            font-weight: 900 !important;
            min-width: 38px !important;
        }}
        button[data-testid="stNumberInputStepUp"]:hover, button[data-testid="stNumberInputStepDown"]:hover {{
            background-color: {HEX_CANELA} !important;
            color: #FFFFFF !important;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_banner():
    logo_uri = logo_base64()
    img_html = f'<img src="{logo_uri}" alt="Qué Rollo Logo">' if logo_uri else ""
    st.markdown(
        f"""
        <div class="qr-banner">
            {img_html}
            <div>
                <p class="qr-banner-title">QUÉ ROLLO POS</p>
                <p class="qr-banner-sub">Mucho rollo, mucho sabor • Roles de Canela, Cafés, Custodia y Finanzas</p>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def boton_info(titulo, texto):
    with st.popover("ℹ️"):
        st.markdown(f"**{titulo}**")
        st.write(texto)


inyectar_estilo_querollo()


# ==========================================
#      SISTEMA DE LOGIN INDIVIDUAL (PIN)
# ==========================================
def obtener_secreto(clave, valor_default):
    try:
        if clave in st.secrets:
            return str(st.secrets[clave])
    except Exception:
        pass
    return valor_default


if "role" not in st.session_state:
    st.session_state["role"] = None
if "user_name" not in st.session_state:
    st.session_state["user_name"] = None

if st.session_state["role"] is None or st.session_state["user_name"] is None:
    col1, col2, col3 = st.columns([1, 1.3, 1])
    with col2:
        logo_uri = logo_base64()
        if logo_uri:
            st.markdown(
                f"""
                <div style="text-align:center; margin-top:20px; margin-bottom:10px;">
                    <img src="{logo_uri}" style="width:120px; height:120px; object-fit:cover;
                         border-radius:20px; border:3px solid {HEX_CAFE}; box-shadow:5px 5px 0px {HEX_CAFE};">
                </div>
                """,
                unsafe_allow_html=True,
            )
        st.markdown(
            f"<h1 style='text-align: center; color: {HEX_CANELA} !important;'>🥐 Qué Rollo POS</h1>",
            unsafe_allow_html=True,
        )
        st.markdown(
            "<p style='text-align: center; font-weight:700;'>Selecciona tu nombre e ingresa tu PIN personal</p>",
            unsafe_allow_html=True,
        )
        with st.form("login_form"):
            usuario_sel = st.selectbox("¿Quién eres?", list(EQUIPO_QUERROLLO.keys()))
            pin_ingresado = st.text_input("PIN Personal", type="password")
            submit = st.form_submit_button("Entrar al Sistema", type="primary", use_container_width=True)

            if submit:
                info_u = EQUIPO_QUERROLLO[usuario_sel]
                pin_correcto = obtener_secreto(info_u["pin_key"], info_u["pin_default"])
                if pin_ingresado.strip() == pin_correcto:
                    st.session_state["role"] = info_u["rol"]
                    st.session_state["user_name"] = usuario_sel
                    st.rerun()
                else:
                    st.error("❌ PIN incorrecto. Verifica tu clave personal.")
    st.stop()

ES_ADMIN = st.session_state["role"] == "admin"
ES_PRODUCCION = st.session_state["role"] in ["admin", "produccion"]


# ==========================================
#   2. CONEXIÓN A GOOGLE SHEETS + CACHÉ
# ==========================================
@st.cache_resource(ttl=600)
def obtener_recursos():
    try:
        scope = [
            "https://spreadsheets.google.com/feeds",
            "https://www.googleapis.com/auth/drive",
        ]
        if os.path.exists("creds.json"):
            creds = ServiceAccountCredentials.from_json_keyfile_name("creds.json", scope)
        else:
            creds_dict = json.loads(st.secrets["google_creds"], strict=False)
            creds = ServiceAccountCredentials.from_json_keyfile_dict(creds_dict, scope)

        client = gspread.authorize(creds)
        doc = client.open(NOMBRE_SHEET)

        sheet_inv = doc.worksheet("Inventario")
        sheet_v = doc.worksheet("Ventas")
        sheet_gas = doc.worksheet("Gastos")
        try:
            sheet_deudas = doc.worksheet("Deudas")
        except Exception:
            sheet_deudas = None

        try:
            sheet_entregas = doc.worksheet("Entregas")
        except Exception:
            sheet_entregas = doc.add_worksheet(title="Entregas", rows=500, cols=10)
            sheet_entregas.append_row([
                "ID", "Fecha", "Tipo", "Entrega_De", "Recibe_A",
                "Cantidad_Roles", "Detalle_Sabores", "Estado", "Monto_Efectivo", "Notas"
            ])

        try:
            sheet_permisos = doc.worksheet("Permisos")
        except Exception:
            sheet_permisos = doc.add_worksheet(title="Permisos", rows=50, cols=3)
            sheet_permisos.append_row(["Usuario", "Acceso_Cocina", "Actualizado_Por"])
            for u_nom in EQUIPO_QUERROLLO.keys():
                default_acc = "SI" if EQUIPO_QUERROLLO[u_nom]["rol"] in ["admin", "produccion"] else "NO"
                sheet_permisos.append_row([u_nom, default_acc, "Sistema"])

        return doc, sheet_inv, sheet_v, sheet_gas, sheet_deudas, sheet_entregas, sheet_permisos
    except Exception as e:
        st.error(f"❌ Error de conexión a Google Sheets ({NOMBRE_SHEET}): {e}")
        return None, None, None, None, None, None, None


@st.cache_data(ttl=60)
def obtener_stock_base():
    _, sheet_inv, _, _, _, _, _ = obtener_recursos()
    if sheet_inv:
        try:
            celda = sheet_inv.find(PRODUCTO_BASE)
            val = sheet_inv.cell(celda.row, 2).value
            return int(float(str(val).replace(",", "").strip())) if val is not None and str(val).strip() != "" else 0
        except Exception:
            return 0
    return 0


@st.cache_data(ttl=60)
def obtener_ventas_historial():
    _, _, sheet_v, _, _, _, _ = obtener_recursos()
    if sheet_v:
        try:
            return sheet_v.get_all_values()
        except Exception:
            return []
    return []


@st.cache_data(ttl=60)
def obtener_df(hoja):
    _, sheet_inv, sheet_v, sheet_gas, sheet_deudas, sheet_entregas, sheet_permisos = obtener_recursos()
    hojas_dict = {
        "Inventario": sheet_inv,
        "Ventas": sheet_v,
        "Gastos": sheet_gas,
        "Deudas": sheet_deudas,
        "Entregas": sheet_entregas,
        "Permisos": sheet_permisos,
    }
    sheet = hojas_dict.get(hoja)
    if sheet:
        try:
            valores = sheet.get_all_values()
            if not valores or len(valores) < 2:
                return pd.DataFrame()
            headers = [str(h).strip() for h in valores[0]]
            filas = [f[:len(headers)] + [""] * max(0, len(headers) - len(f)) for f in valores[1:]]
            df = pd.DataFrame(filas, columns=headers)
            df = df.loc[:, [c != "" for c in df.columns]]
            return df
        except Exception:
            return pd.DataFrame()
    return pd.DataFrame()


def tiene_acceso_cocina(usuario):
    if usuario in ["Juan Ángel (Admin)", "Nelly Alba (Producción)"]:
        return True
    df_perm = obtener_df("Permisos")
    if not df_perm.empty and "Usuario" in df_perm.columns and "Acceso_Cocina" in df_perm.columns:
        fila = df_perm[df_perm["Usuario"].astype(str).str.strip() == usuario]
        if not fila.empty:
            return str(fila["Acceso_Cocina"].iloc[0]).strip().upper() == "SI"
    return False


def normalizar_texto(texto):
    s = str(texto).strip().lower()
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return s


def normalizar_folio(valor):
    s = str(valor).strip().lstrip("'").lstrip("#").strip()
    if "e+" in s.lower() or "e-" in s.lower():
        try:
            s = str(int(float(s)))
        except Exception:
            pass
    elif s.endswith(".0"):
        s = s[:-2]
    return s


def parsear_fecha_segura(texto_fecha):
    if not texto_fecha:
        return None
    parte = str(texto_fecha).strip().split(" ")[0]
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d", "%m/%d/%Y"):
        try:
            return datetime.datetime.strptime(parte, fmt).date()
        except Exception:
            pass
    return None


def buscar_columna(df, candidatos):
    if df.empty:
        return None
    mapa = {normalizar_texto(col): col for col in df.columns}
    for cand in candidatos:
        nc = normalizar_texto(cand)
        if nc in mapa:
            return mapa[nc]
    for cand in candidatos:
        nc = normalizar_texto(cand)
        for k, original in mapa.items():
            if nc in k:
                return original
    return None


def limpiar_numero_serie(serie):
    limpia = (
        serie.astype(str)
        .str.replace("$", "", regex=False)
        .str.replace(",", "", regex=False)
        .str.strip()
    )
    return pd.to_numeric(limpia, errors="coerce").fillna(0.0)


def ajustar_stock_hoja(sheet_inv, producto, delta, unidad="g", categoria="Insumos", permitir_negativo=False):
    if not sheet_inv:
        return 0.0
    try:
        celda = sheet_inv.find(producto)
        actual_raw = sheet_inv.cell(celda.row, 2).value
        actual = float(str(actual_raw).replace(",", "").strip()) if actual_raw is not None and str(actual_raw).strip() != "" else 0.0
        nuevo = actual + float(delta)
        if not permitir_negativo and nuevo < 0:
            nuevo = 0.0
        sheet_inv.update_cell(celda.row, 2, round(nuevo, 2))
        return round(nuevo, 2)
    except Exception:
        inicial = float(delta) if permitir_negativo else max(0.0, float(delta))
        sheet_inv.append_row([producto, round(inicial, 2), unidad, categoria])
        return round(inicial, 2)


def registrar_ledger(sheet_gas, producto, costo_total, cantidad, categoria):
    if not sheet_gas:
        return
    fecha_hora = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    sheet_gas.append_row([fecha_hora, producto, float(costo_total), float(cantidad), categoria])


def registrar_entrega_custodia(
    sheet_entregas, tipo, entrega_de, recibe_a, cant_roles,
    detalle_sabores, estado="PENDIENTE", monto_efectivo=0.0, notas=""
):
    if not sheet_entregas:
        return
    ahora = datetime.datetime.now()
    id_mov = ahora.strftime("%Y%m%d%H%M%S")
    fecha_txt = ahora.strftime("%d/%m/%Y %H:%M:%S")
    sheet_entregas.append_row([
        f"'{id_mov}",
        fecha_txt,
        tipo,
        entrega_de,
        recibe_a,
        int(cant_roles),
        detalle_sabores,
        estado,
        round(float(monto_efectivo), 2),
        notas,
    ])


def calcular_custodia_equipo(df_entregas):
    resumen = {
        u: {
            "recibidos": 0,
            "pendientes_aceptar": 0,
            "vendidos": 0,
            "devueltos": 0,
            "merma_ruta": 0,
            "cortesias": 0,
            "en_mano": 0,
            "efectivo_ventas": 0.0,
            "efectivo_entregado": 0.0,
            "efectivo_pendiente": 0.0,
        }
        for u in EQUIPO_QUERROLLO.keys()
    }
    if df_entregas.empty:
        return resumen

    for _, r in df_entregas.iterrows():
        tipo = str(r.get("Tipo", "")).strip().upper()
        de_u = str(r.get("Entrega_De", "")).strip()
        a_u = str(r.get("Recibe_A", "")).strip()
        est = str(r.get("Estado", "")).strip().upper()
        try:
            cant = int(float(str(r.get("Cantidad_Roles", 0)).replace(",", "") or 0))
        except Exception:
            cant = 0
        try:
            monto = float(str(r.get("Monto_Efectivo", 0)).replace("$", "").replace(",", "") or 0)
        except Exception:
            monto = 0.0

        if tipo == "SALIDA_COCINA" and a_u in resumen:
            if est == "PENDIENTE":
                resumen[a_u]["pendientes_aceptar"] += cant
            elif est == "CONFIRMADA":
                resumen[a_u]["recibidos"] += cant
        elif tipo == "VENTA_VENDEDOR" and de_u in resumen and est != "CANCELADA":
            resumen[de_u]["vendidos"] += cant
            resumen[de_u]["efectivo_ventas"] += monto
        elif tipo == "DEVOLUCION_COCINA" and de_u in resumen:
            resumen[de_u]["devueltos"] += cant
        elif tipo == "MERMA_VENDEDOR" and de_u in resumen:
            resumen[de_u]["merma_ruta"] += cant
        elif tipo == "CORTESIA_VENDEDOR" and de_u in resumen:
            resumen[de_u]["cortesias"] += cant
        elif tipo == "ENTREGA_EFECTIVO" and de_u in resumen:
            resumen[de_u]["efectivo_entregado"] += monto

    for u, d in resumen.items():
        d["en_mano"] = d["recibidos"] - d["vendidos"] - d["devueltos"] - d["merma_ruta"] - d["cortesias"]
        d["efectivo_pendiente"] = max(0.0, d["efectivo_ventas"] - d["efectivo_entregado"])

    return resumen


def generar_codigo_transferencia():
    """Genera un concepto corto y compatible con todos los bancos en México (ej. 'roles 482')."""
    return f"roles {random.randint(100, 999)}"


def ejecutar_con_reintento(func, *args, max_intentos=3, **kwargs):
    """Protege llamadas a Google Sheets contra errores temporales o límites de cuota (429)."""
    ultimo_error = None
    for intento in range(max_intentos):
        try:
            return func(*args, **kwargs)
        except Exception as e:
            ultimo_error = e
            if intento < max_intentos - 1:
                time.sleep(0.8 * (intento + 1))
    raise ultimo_error


def obtener_ultimo_desglose_vendedor(df_entregas, usuario):
    """Obtiene el último detalle de sabores entregado y confirmado al vendedor."""
    if df_entregas.empty or "Tipo" not in df_entregas.columns:
        return ""
    filtro = df_entregas[
        (df_entregas["Tipo"].astype(str).str.strip().str.upper() == "SALIDA_COCINA") &
        (df_entregas["Recibe_A"].astype(str).str.strip() == usuario) &
        (df_entregas["Estado"].astype(str).str.strip().str.upper() == "CONFIRMADA")
    ]
    if filtro.empty:
        return ""
    return str(filtro.iloc[-1].get("Detalle_Sabores", "")).strip()


def construir_link_whatsapp(telefono_raw, folio, cliente, total, metodo_pago, estado, producto, ref_transfer=""):
    digitos = "".join(ch for ch in str(telefono_raw or "") if ch.isdigit())
    if len(digitos) == 10:
        digitos = "52" + digitos

    cli_txt = cliente.strip() if cliente and cliente.strip() else "cliente"
    if estado == "APARTADO" and metodo_pago == "Transferencia":
        linea_ref = f"- Concepto (importante): {ref_transfer}\n" if ref_transfer else ""
        mensaje = (
            f"Hola {cli_txt}! Te saludamos de *Que Rollo*.\n"
            f"Aqui te enviamos tu comprobante en PDF del pedido *#{folio}* (apartado pendiente de transferencia).\n\n"
            f"*Datos para transferir (${int(round(total)):,}):*\n"
            f"- CLABE: {DATOS_TRANSFERENCIA['clabe']}\n"
            f"- Beneficiario: {DATOS_TRANSFERENCIA['beneficiario']}\n"
            f"- Institucion: {DATOS_TRANSFERENCIA['institucion']}\n"
            f"{linea_ref}\n"
            f"En cuanto nos compartas tu comprobante lo confirmamos. Gracias por tu compra! @querollovhsa"
        )
    else:
        mensaje = (
            f"Hola {cli_txt}! Te saludamos de *Que Rollo*.\n"
            f"Muchas gracias por tu compra! Enseguida te adjuntamos tu comprobante en PDF del folio *#{folio}*.\n"
            f"Esperamos que lo disfrutes mucho! @querollovhsa"
        )

    texto_codificado = urllib.parse.quote(mensaje)
    if digitos:
        return f"https://api.whatsapp.com/send?phone={digitos}&text={texto_codificado}"
    return f"https://api.whatsapp.com/send?text={texto_codificado}"


# ==========================================
#   3. DISEÑO DE PDFS JUVENILES (TICKET Y REPORTES)
# ==========================================
def texto_pdf_seguro(texto):
    if texto is None:
        return ""
    reemplazos = {
        "—": "-", "–": "-", "“": '"', "”": '"', "‘": "'", "’": "'",
        "…": "...", "•": "-", "🥐": "", "☕": "", "📦": "",
    }
    s = str(texto)
    for k, v in reemplazos.items():
        s = s.replace(k, v)
    return s.encode("latin-1", errors="ignore").decode("latin-1")


class TicketQueRollo(FPDF):
    def dibujar_fondo_y_encabezado(self, subtitulo="ROLES DE CANELA & MÁS - MUCHO ROLLO, MUCHO SABOR"):
        self.set_fill_color(*COLOR_CREMA)
        self.rect(0, 0, 210, 297, "F")

        self.set_fill_color(*COLOR_ROSA_CLARO)
        self.ellipse(-18, 250, 62, 62, "F")
        self.set_fill_color(*COLOR_LILA)
        self.ellipse(172, 255, 58, 58, "F")

        self.set_fill_color(*COLOR_CANELA)
        self.rect(0, 0, 210, 44, "F")
        self.set_fill_color(*COLOR_ROSA)
        self.rect(0, 44, 210, 5, "F")
        self.set_draw_color(*COLOR_CAFE_OSCURO)
        self.set_line_width(1.0)
        self.line(0, 49, 210, 49)

        ruta_logo = encontrar_logo()
        if ruta_logo:
            try:
                self.set_fill_color(*COLOR_CAFE_OSCURO)
                self.rect(164.5, 7.5, 31, 31, "F")
                self.set_fill_color(*COLOR_BLANCO)
                self.set_draw_color(*COLOR_CAFE_OSCURO)
                self.set_line_width(0.8)
                self.rect(163, 6, 31, 31, "DF")
                self.image(ruta_logo, x=164.5, y=7.5, w=28, h=28)
            except Exception:
                pass

        self.set_xy(14, 10)
        self.set_text_color(*COLOR_BLANCO)
        self.set_font("helvetica", "B", 28)
        self.cell(140, 14, texto_pdf_seguro("QUÉ ROLLO"), border=0, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        self.set_x(14)
        self.set_font("helvetica", "B", 9.5)
        self.set_text_color(*COLOR_CREMA)
        self.cell(140, 6, texto_pdf_seguro(subtitulo), border=0, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        self.set_x(14)
        self.set_font("helvetica", "", 9)
        self.set_text_color(*COLOR_BLANCO)
        self.cell(140, 5, texto_pdf_seguro("Villahermosa, Tabasco  |  Instagram: @querollovhsa"), border=0, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def tarjeta_brutal(self, x, y, w, h, fill_rgb=COLOR_BLANCO, sombra=2.2):
        self.set_fill_color(*COLOR_CAFE_OSCURO)
        self.rect(x + sombra, y + sombra, w, h, "F")
        self.set_fill_color(*fill_rgb)
        self.set_draw_color(*COLOR_CAFE_OSCURO)
        self.set_line_width(0.75)
        self.rect(x, y, w, h, "DF")


def generar_pdf_ticket(
    folio, semana, fecha, cliente, cantidad, total, promedio,
    metodo_pago, pago_con, cambio, estado, producto="Rol Clásico",
    items_lista=None, atendio="", ref_transfer=""
):
    pdf = TicketQueRollo()
    pdf.set_auto_page_break(auto=False)
    pdf.add_page()
    pdf.dibujar_fondo_y_encabezado()

    # --- TARJETA 1: DATOS DEL PEDIDO Y ESTADO ---
    pdf.tarjeta_brutal(14, 57, 182, 34, COLOR_BLANCO)

    if estado == "CANCELADO":
        bg_badge, txt_badge = COLOR_CORAL, "CANCELADO"
    elif estado == "APARTADO":
        bg_badge, txt_badge = COLOR_LILA, "APARTADO / POR COBRAR"
    else:
        bg_badge, txt_badge = COLOR_MENTA, "PAGADO"

    pdf.tarjeta_brutal(124, 62, 66, 11, bg_badge, sombra=1.4)
    pdf.set_xy(124, 62)
    pdf.set_font("helvetica", "B", 10)
    pdf.set_text_color(*COLOR_CAFE_OSCURO)
    pdf.cell(66, 11, texto_pdf_seguro(txt_badge), align="C")

    pdf.set_xy(19, 61)
    pdf.set_font("helvetica", "B", 10)
    pdf.set_text_color(*COLOR_ROSA)
    pdf.cell(35, 6, "COMPROBANTE", border=0)
    pdf.set_text_color(*COLOR_CANELA)
    pdf.set_font("helvetica", "B", 13)
    pdf.cell(65, 6, texto_pdf_seguro(f"#{folio}"), border=0, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    nombre_cli = texto_pdf_seguro(cliente.strip().upper() if cliente and cliente.strip() else "MOSTRADOR")
    pdf.set_xy(19, 69)
    pdf.set_font("helvetica", "B", 12)
    pdf.set_text_color(*COLOR_CAFE_OSCURO)
    pdf.cell(100, 7, f"CLIENTE: {nombre_cli[:32]}", border=0)

    pdf.set_xy(19, 77)
    pdf.set_font("helvetica", "", 9.5)
    pdf.set_text_color(90, 70, 60)
    atendio_txt = f"   |   Atendio: {atendio}" if atendio else ""
    pdf.cell(170, 6, texto_pdf_seguro(f"Fecha: {fecha}   |   {semana}{atendio_txt}"), border=0)

    pdf.set_xy(19, 83)
    pdf.set_font("helvetica", "B", 9.5)
    pdf.set_text_color(*COLOR_CAFE_OSCURO)
    ref_pdf_txt = f"   |   Concepto: {ref_transfer}" if (metodo_pago == "Transferencia" and ref_transfer) else ""
    pdf.cell(170, 6, texto_pdf_seguro(f"Metodo de pago: {metodo_pago.upper()}{ref_pdf_txt}"), border=0)

    # --- TARJETA 2: DETALLE DE PRODUCTOS ---
    filas_items = items_lista if items_lista else [{
        "desc": producto,
        "cant": cantidad,
        "precio_unit": promedio,
        "subtotal": total,
    }]
    alto_tabla = max(38, 22 + len(filas_items) * 11)
    pdf.tarjeta_brutal(14, 99, 182, alto_tabla, COLOR_BLANCO)

    pdf.set_fill_color(*COLOR_ROSA)
    pdf.set_draw_color(*COLOR_CAFE_OSCURO)
    pdf.set_line_width(0.6)
    pdf.rect(14, 99, 182, 11, "DF")

    pdf.set_xy(18, 100)
    pdf.set_font("helvetica", "B", 10)
    pdf.set_text_color(*COLOR_BLANCO)
    pdf.cell(96, 9, texto_pdf_seguro("DESCRIPCIÓN DEL PEDIDO"), border=0)
    pdf.cell(22, 9, "CANT.", border=0, align="C")
    pdf.cell(28, 9, "UNITARIO", border=0, align="C")
    pdf.cell(30, 9, "IMPORTE", border=0, align="R")

    y_row = 113
    for it in filas_items[:8]:
        pdf.set_xy(18, y_row)
        pdf.set_font("helvetica", "B", 10)
        pdf.set_text_color(*COLOR_CAFE_OSCURO)
        pdf.cell(96, 9, texto_pdf_seguro(f"- {it['desc']}"[:48]), border=0)
        pdf.set_font("helvetica", "", 10)
        pdf.cell(22, 9, f"{it['cant']}", border=0, align="C")
        pdf.cell(28, 9, f"${it['precio_unit']:,.0f}", border=0, align="C")
        pdf.set_font("helvetica", "B", 10)
        pdf.set_text_color(*COLOR_CANELA)
        pdf.cell(30, 9, f"${it['subtotal']:,.0f}", border=0, align="R")
        y_row += 10

    # --- TARJETA 3: TOTALES Y RECOMENDACIÓN / TRANSFERENCIA ---
    y_inf = 99 + alto_tabla + 10
    if y_inf > 205:
        y_inf = 205

    if estado == "APARTADO" and metodo_pago == "Transferencia":
        pdf.tarjeta_brutal(14, y_inf, 102, 46, COLOR_ROSA_CLARO)
        pdf.set_xy(19, y_inf + 4)
        pdf.set_font("helvetica", "B", 10.5)
        pdf.set_text_color(*COLOR_CAFE_OSCURO)
        pdf.cell(92, 6, texto_pdf_seguro("DATOS PARA TRANSFERIR"), border=0, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_font("helvetica", "", 9)
        pdf.set_x(19)
        pdf.cell(92, 5.5, texto_pdf_seguro(f"Banco: {DATOS_TRANSFERENCIA['institucion']}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_x(19)
        pdf.cell(92, 5.5, texto_pdf_seguro(f"Titular: {DATOS_TRANSFERENCIA['beneficiario']}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_font("helvetica", "B", 9.2)
        pdf.set_x(19)
        pdf.cell(92, 6, texto_pdf_seguro(f"CLABE: {DATOS_TRANSFERENCIA['clabe']}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        if ref_transfer:
            pdf.set_text_color(*COLOR_ROSA)
            pdf.set_x(19)
            pdf.cell(92, 6, texto_pdf_seguro(f"CONCEPTO OBLIGATORIO: {ref_transfer}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    else:
        pdf.tarjeta_brutal(14, y_inf, 102, 46, COLOR_ROSA_CLARO)
        pdf.set_xy(19, y_inf + 5)
        pdf.set_font("helvetica", "B", 10.5)
        pdf.set_text_color(*COLOR_CAFE_OSCURO)
        pdf.cell(92, 7, texto_pdf_seguro("TIP DE ALBI PARA DISFRUTARLO"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_font("helvetica", "", 9.2)
        pdf.set_x(19)
        pdf.multi_cell(
            92, 5.2,
            texto_pdf_seguro(
                "Calienta tu rol 12 a 15 segundos en microondas para revivir su textura esponjosa y recien horneada.\n"
                "Compartenos tu foto en @querollovhsa!"
            )
        )

    bg_tot = COLOR_CANELA if estado != "APARTADO" else COLOR_LILA
    txt_tot = COLOR_BLANCO if estado != "APARTADO" else COLOR_CAFE_OSCURO
    pdf.tarjeta_brutal(122, y_inf, 74, 46, bg_tot)
    pdf.set_xy(126, y_inf + 5)
    pdf.set_font("helvetica", "B", 9.5)
    pdf.set_text_color(*txt_tot)
    pdf.cell(66, 6, "TOTAL A PAGAR" if estado == "APARTADO" else "TOTAL PAGADO", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    pdf.set_x(126)
    pdf.set_font("helvetica", "B", 23)
    pdf.cell(66, 13, f"${total:,.0f}", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    pdf.set_font("helvetica", "B", 9)
    pdf.set_x(126)
    if metodo_pago == "Efectivo" and estado != "APARTADO":
        pdf.cell(66, 6, f"Recibido: ${pago_con:,.0f}", align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_x(126)
        pdf.cell(66, 6, f"Cambio: ${cambio:,.0f}", align="C")
    else:
        pdf.cell(66, 8, texto_pdf_seguro(metodo_pago.upper()), align="C")

    # --- PIE DE PÁGINA ---
    y_pie = min(268, y_inf + 56)
    pdf.set_xy(14, y_pie)
    pdf.set_font("helvetica", "B", 12)
    pdf.set_text_color(*COLOR_ROSA)
    pdf.cell(182, 7, texto_pdf_seguro("¡GRACIAS POR APOYAR ESTE EMPRENDIMIENTO ARTESANAL!"), align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("helvetica", "", 9)
    pdf.set_text_color(*COLOR_CAFE_OSCURO)
    pdf.cell(182, 6, texto_pdf_seguro("Qué Rollo — Mucho rollo, mucho sabor  |  @querollovhsa"), align="C")

    return bytes(pdf.output())


def generar_pdf_inventario(df_inv):
    pdf = TicketQueRollo()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.dibujar_fondo_y_encabezado("REPORTE DE BODEGA E INVENTARIO")

    pdf.set_xy(14, 56)
    pdf.set_font("helvetica", "B", 11)
    pdf.set_text_color(*COLOR_CAFE_OSCURO)
    ahora_txt = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")
    pdf.cell(182, 8, texto_pdf_seguro(f"Corte generado el: {ahora_txt}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(2)

    pdf.set_fill_color(*COLOR_CANELA)
    pdf.set_text_color(*COLOR_BLANCO)
    pdf.set_draw_color(*COLOR_CAFE_OSCURO)
    pdf.set_line_width(0.6)
    pdf.set_font("helvetica", "B", 10)
    pdf.set_x(14)
    pdf.cell(82, 10, " PRODUCTO / INSUMO", 1, new_x=XPos.RIGHT, new_y=YPos.TOP, fill=True)
    pdf.cell(34, 10, "STOCK", 1, new_x=XPos.RIGHT, new_y=YPos.TOP, align="C", fill=True)
    pdf.cell(24, 10, "UNIDAD", 1, new_x=XPos.RIGHT, new_y=YPos.TOP, align="C", fill=True)
    pdf.cell(42, 10, "CATEGORIA", 1, new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C", fill=True)

    col_prod_inv = buscar_columna(df_inv, ["Producto"])
    col_cant_inv = buscar_columna(df_inv, ["Cantidad Actual", "Cantidad"])
    col_uni_r = buscar_columna(df_inv, ["Unidad"])
    col_cat_r = buscar_columna(df_inv, ["Categoria"])

    pdf.set_font("helvetica", "", 9.5)
    pdf.set_text_color(*COLOR_CAFE_OSCURO)
    if not df_inv.empty and col_prod_inv and col_cant_inv:
        for i, (_, r) in enumerate(df_inv.iterrows()):
            bg = COLOR_BLANCO if i % 2 == 0 else COLOR_ROSA_CLARO
            pdf.set_fill_color(*bg)
            pdf.set_x(14)
            u_txt = r[col_uni_r] if col_uni_r else ""
            c_txt = r[col_cat_r] if col_cat_r else ""
            pdf.cell(82, 8.5, texto_pdf_seguro(f" {r[col_prod_inv]}"[:38]), 1, new_x=XPos.RIGHT, new_y=YPos.TOP, fill=True)
            pdf.cell(34, 8.5, texto_pdf_seguro(f"{r[col_cant_inv]}"), 1, new_x=XPos.RIGHT, new_y=YPos.TOP, align="C", fill=True)
            pdf.cell(24, 8.5, texto_pdf_seguro(f"{u_txt}"), 1, new_x=XPos.RIGHT, new_y=YPos.TOP, align="C", fill=True)
            pdf.cell(42, 8.5, texto_pdf_seguro(f"{c_txt}"[:20]), 1, new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C", fill=True)

    return bytes(pdf.output())


def generar_pdf_finanzas(
    periodo, ingresos, gastos, utilidad, por_cobrar, ticket_prom,
    unidades_vendidas, piezas_mermadas, ingreso_perdido_merma,
    desglose_mp, top_sabores
):
    pdf = TicketQueRollo()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.dibujar_fondo_y_encabezado(f"REPORTE FINANCIERO - {periodo.upper()}")

    ahora_txt = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")
    pdf.set_xy(14, 55)
    pdf.set_font("helvetica", "B", 10)
    pdf.set_text_color(*COLOR_CAFE_OSCURO)
    pdf.cell(182, 7, texto_pdf_seguro(f"Periodo analizado: {periodo}   |   Generado: {ahora_txt}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    kpis = [
        ("INGRESOS COBRADOS", f"${ingresos:,.2f}", COLOR_MENTA),
        ("GASTOS REALES", f"${gastos:,.2f}", COLOR_ROSA_CLARO),
        ("UTILIDAD BRUTA", f"${utilidad:,.2f}", COLOR_BLANCO),
        ("POR COBRAR (APARTADOS)", f"${por_cobrar:,.2f}", COLOR_LILA),
        ("TICKET PROMEDIO", f"${ticket_prom:,.2f}", COLOR_BLANCO),
        ("ROLES VENDIDOS", f"{int(unidades_vendidas)} pzas", COLOR_BLANCO),
    ]
    for i, (titulo_k, val_k, color_k) in enumerate(kpis):
        col_i = i % 3
        row_i = i // 3
        x_k = 14 + col_i * 62
        y_k = 66 + row_i * 28
        pdf.tarjeta_brutal(x_k, y_k, 58, 23, color_k, sombra=1.6)
        pdf.set_xy(x_k + 2, y_k + 3)
        pdf.set_font("helvetica", "B", 7.8)
        pdf.set_text_color(*COLOR_CAFE_OSCURO)
        pdf.cell(54, 5, texto_pdf_seguro(titulo_k), align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_xy(x_k + 2, y_k + 10)
        pdf.set_font("helvetica", "B", 13)
        pdf.set_text_color(*COLOR_CANELA)
        pdf.cell(54, 8, texto_pdf_seguro(val_k), align="C")

    pdf.set_y(126)
    pdf.set_x(14)
    pdf.set_font("helvetica", "B", 11)
    pdf.set_text_color(*COLOR_CAFE_OSCURO)
    pdf.cell(182, 8, "CORTE DE CAJA POR METODO DE PAGO", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    pdf.set_fill_color(*COLOR_CANELA)
    pdf.set_text_color(*COLOR_BLANCO)
    pdf.set_font("helvetica", "B", 9.5)
    pdf.set_x(14)
    pdf.cell(120, 9, " METODO DE PAGO", 1, new_x=XPos.RIGHT, new_y=YPos.TOP, fill=True)
    pdf.cell(62, 9, "MONTO COBRADO", 1, new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="R", fill=True)

    pdf.set_font("helvetica", "", 9.5)
    pdf.set_text_color(*COLOR_CAFE_OSCURO)
    if desglose_mp:
        for i, (mp_nom, mp_val) in enumerate(desglose_mp):
            pdf.set_fill_color(*(COLOR_BLANCO if i % 2 == 0 else COLOR_ROSA_CLARO))
            pdf.set_x(14)
            pdf.cell(120, 8, texto_pdf_seguro(f" {mp_nom}"), 1, new_x=XPos.RIGHT, new_y=YPos.TOP, fill=True)
            pdf.cell(62, 8, f"${mp_val:,.2f} ", 1, new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="R", fill=True)
    else:
        pdf.set_x(14)
        pdf.cell(182, 8, " Sin ventas cobradas en este periodo.", 1, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    pdf.ln(6)
    pdf.set_x(14)
    pdf.set_font("helvetica", "B", 11)
    pdf.cell(182, 8, "RANKING DE PRODUCTOS Y COMBOS VENDIDOS", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    pdf.set_fill_color(*COLOR_ROSA)
    pdf.set_text_color(*COLOR_BLANCO)
    pdf.set_font("helvetica", "B", 9.5)
    pdf.set_x(14)
    pdf.cell(120, 9, " PRODUCTO / COMBO", 1, new_x=XPos.RIGHT, new_y=YPos.TOP, fill=True)
    pdf.cell(62, 9, "UNIDADES / ROLES", 1, new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C", fill=True)

    pdf.set_font("helvetica", "", 9.5)
    pdf.set_text_color(*COLOR_CAFE_OSCURO)
    if top_sabores:
        for i, (sab_nom, sab_cant) in enumerate(top_sabores[:12]):
            pdf.set_fill_color(*(COLOR_BLANCO if i % 2 == 0 else COLOR_ROSA_CLARO))
            pdf.set_x(14)
            pdf.cell(120, 8, texto_pdf_seguro(f" {sab_nom}"[:52]), 1, new_x=XPos.RIGHT, new_y=YPos.TOP, fill=True)
            pdf.cell(62, 8, f"{int(sab_cant)}", 1, new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C", fill=True)
    else:
        pdf.set_x(14)
        pdf.cell(182, 8, " Sin productos vendidos en este periodo.", 1, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    if piezas_mermadas > 0:
        pdf.ln(6)
        pdf.set_x(14)
        pdf.set_font("helvetica", "B", 10)
        pdf.set_text_color(*COLOR_ROSA)
        pdf.cell(
            182, 8,
            texto_pdf_seguro(f"Merma registrada: {int(piezas_mermadas)} rol(es) — Ingreso no percibido: ${ingreso_perdido_merma:,.2f}"),
            new_x=XPos.LMARGIN, new_y=YPos.NEXT
        )

    return bytes(pdf.output())


# ==========================================
#   4. SIDEBAR, BANNER Y PESTAÑAS
# ==========================================
doc, sheet_inv, sheet_v, sheet_gas, sheet_deudas, sheet_entregas, sheet_permisos = obtener_recursos()
stock_base_global = obtener_stock_base()
PUEDE_VER_COCINA = tiene_acceso_cocina(st.session_state["user_name"])

with st.sidebar:
    logo_uri_sb = logo_base64()
    if logo_uri_sb:
        st.markdown(
            f"""
            <div style="text-align:center; margin-bottom:10px;">
                <img src="{logo_uri_sb}" style="width:95px; height:95px; object-fit:cover;
                     border-radius:16px; border:3px solid {HEX_CAFE}; box-shadow:4px 4px 0px {HEX_CAFE};">
            </div>
            """,
            unsafe_allow_html=True,
        )
    st.markdown(f"### 👤 {st.session_state['user_name']}")
    etiqueta_rol = {
        "admin": "Administrador Único",
        "produccion": "Encargada de Producción",
        "vendedor": "Equipo de Ventas",
    }.get(st.session_state["role"], "Equipo")
    st.caption(f"Rol: **{etiqueta_rol}**")
    if PUEDE_VER_COCINA:
        st.metric("🥐 Roles en Bodega Central", stock_base_global)

    if st.button("🔄 Actualizar datos", use_container_width=True, help="Limpia la memoria caché y trae los datos más recientes de Google Sheets."):
        st.cache_data.clear()
        st.rerun()

    if st.button("🚪 Cerrar Sesión", use_container_width=True):
        st.session_state["role"] = None
        st.session_state["user_name"] = None
        st.session_state.pop("ultimo_ticket", None)
        st.rerun()

render_banner()

nombres_tabs = ["💰 PUNTO DE VENTA", "🤝 ENTREGAS Y CUSTODIA"]
if PUEDE_VER_COCINA:
    nombres_tabs.append("📦 INVENTARIO Y COCINA")
if ES_ADMIN:
    nombres_tabs.append("📊 FINANZAS Y RENTABILIDAD")

tabs = st.tabs(nombres_tabs)
tab_ventas = tabs[0]
tab_entregas = tabs[1]
idx_tab_next = 2
tab_cocina = tabs[idx_tab_next] if PUEDE_VER_COCINA else None
if PUEDE_VER_COCINA:
    idx_tab_next += 1
tab_finanzas = tabs[idx_tab_next] if ES_ADMIN else None


# ==========================================
#          PESTAÑA 1: PUNTO DE VENTA
# ==========================================
with tab_ventas:
    if st.session_state.pop("reset_pos_flag", False):
        st.session_state["pos_cliente"] = ""
        st.session_state["pos_wa"] = ""
        st.session_state["pos_metodo"] = "Efectivo"
        st.session_state["pos_estado"] = "ACTIVA"
        st.session_state["pos_pago_con"] = 0
        st.session_state["pos_transf_ok"] = False
        st.session_state["pos_tipo_pedido"] = "⚡ Venta Inmediata (De mi stock en mano)"
        st.session_state["pos_tx_id"] = datetime.datetime.now().strftime("%Y%m%d%H%M%S%f")
        st.session_state["pos_ref_transfer"] = generar_codigo_transferencia()
        for s in SABORES_MENU:
            st.session_state[f"qty_rol_{s}"] = 0
        for cf in SABORES_CAFE:
            st.session_state[f"qty_cafe_{cf}"] = 0
        st.session_state["qty_combos"] = 0
        st.session_state["combo_rol_sel"] = SABORES_MENU[0]
        st.session_state["combo_cafe_sel"] = SABORES_CAFE[0]

    if "pos_pago_con" not in st.session_state:
        st.session_state["pos_pago_con"] = 0
    if "pos_tx_id" not in st.session_state:
        st.session_state["pos_tx_id"] = datetime.datetime.now().strftime("%Y%m%d%H%M%S%f")
    if "pos_ref_transfer" not in st.session_state:
        st.session_state["pos_ref_transfer"] = generar_codigo_transferencia()
    if "last_processed_tx_id" not in st.session_state:
        st.session_state["last_processed_tx_id"] = None

    def solicitar_limpieza_pos():
        st.session_state["reset_pos_flag"] = True

    def regenerar_ref_transfer():
        st.session_state["pos_ref_transfer"] = generar_codigo_transferencia()

    h_col1, h_col2 = st.columns([8, 1])
    h_col1.subheader(f"💰 Punto de Venta — Atiende: {st.session_state['user_name']}")
    with h_col2:
        boton_info(
            "Cobro en 2 pasos (Cero enredos)",
            "1. A la izquierda elige los sabores con los botones + y -.\n"
            "2. A la derecha revisa el Total, toca el Método de Pago justo debajo y confirma.\n"
            "• Si el cliente paga por Transferencia, pídele poner el concepto corto (ej. 'roles 482') para verificar en 1 segundo."
        )

    df_ent_live = obtener_df("Entregas")
    custodia_live = calcular_custodia_equipo(df_ent_live)
    mi_custodia = custodia_live.get(st.session_state["user_name"], {})
    mis_roles_en_mano = mi_custodia.get("en_mano", 0)
    mis_pendientes_aceptar = mi_custodia.get("pendientes_aceptar", 0)
    mis_recibidos = mi_custodia.get("recibidos", 0)
    mis_vendidos = mi_custodia.get("vendidos", 0)
    ultimo_desglose = obtener_ultimo_desglose_vendedor(df_ent_live, st.session_state["user_name"])

    # --- SEMÁFORO DE STOCK Y BARRA MOTIVACIONAL DEL VENDEDOR ---
    if mis_roles_en_mano <= 0:
        bg_mano, ico_mano, msg_mano = "#FFD6D6", "🔴", "SIN ROLES EN MANO — Confirma entregas o haz pedido anticipado"
    elif mis_roles_en_mano <= 3:
        bg_mano, ico_mano, msg_mano = "#FFD6A5", "🟠", f"QUEDAN POCOS — {mis_roles_en_mano} rol(es) en tu mano"
    else:
        bg_mano, ico_mano, msg_mano = "#CAFFBF", "🟢", f"LISTO PARA VENDER — {mis_roles_en_mano} roles en tu mano"

    b_col1, b_col2 = st.columns(2)
    with b_col1:
        st.markdown(f"<div class='qr-badge' style='background:{bg_mano};'>{ico_mano} {msg_mano}</div>", unsafe_allow_html=True)
    with b_col2:
        if PUEDE_VER_COCINA:
            color_sem = "#CAFFBF" if stock_base_global > 6 else ("#FFD6A5" if stock_base_global > 0 else "#FFADAD")
            st.markdown(f"<div class='qr-badge' style='background:{color_sem};'>🏭 BODEGA CENTRAL: {stock_base_global} roles</div>", unsafe_allow_html=True)
        else:
            st.markdown(f"<div class='qr-badge' style='background:#D4F8E8;'>💵 TU EFECTIVO POR ENTREGAR: ${mi_custodia.get('efectivo_pendiente', 0.0):,.0f}</div>", unsafe_allow_html=True)

    if mis_recibidos > 0:
        avance_charola = min(1.0, max(0.0, mis_vendidos / float(mis_recibidos)))
        pct_charola = int(avance_charola * 100)
        texto_animo = "🔥 ¡Charola casi vacía, excelente ritmo!" if pct_charola >= 75 and mis_roles_en_mano > 0 else (
            "🏆 ¡Charola agotada al 100%!" if mis_roles_en_mano == 0 else f"🚀 Llevas {mis_vendidos} de {mis_recibidos} roles vendidos ({pct_charola}%)"
        )
        st.progress(avance_charola, text=texto_animo)

    if ultimo_desglose and mis_roles_en_mano > 0:
        st.caption(f"🎒 **Sabores de tu última entrega confirmada:** {ultimo_desglose}")

    if mis_pendientes_aceptar > 0:
        st.warning(
            f"📦 Tienes **{mis_pendientes_aceptar} role(s)** enviados por Producción pendientes de aceptar. "
            f"Ve a **🤝 ENTREGAS Y CUSTODIA** para confirmar que los recibiste antes de venderlos."
        )

    if st.session_state.get("ultimo_ticket"):
        tk = st.session_state["ultimo_ticket"]
        st.success(tk["msg"])
        c_dl1, c_dl2, c_dl3 = st.columns([1.4, 1.4, 0.7])
        c_dl1.download_button(
            label=f"📥 DESCARGAR TICKET #{tk['folio']} (PDF)",
            data=tk["pdf"],
            file_name=f"ticket_{tk['folio']}.pdf",
            mime="application/pdf",
            type="primary",
            use_container_width=True,
        )
        c_dl2.markdown(
            f'<a href="{tk["wa_url"]}" target="_blank" class="qr-wa-btn">📲 ABRIR WHATSAPP DEL CLIENTE</a>',
            unsafe_allow_html=True,
        )
        if c_dl3.button("✖️ Ocultar", use_container_width=True):
            st.session_state.pop("ultimo_ticket", None)
            st.rerun()

    col_izq, col_der = st.columns([1.25, 1.05])
    with col_izq:
        st.markdown("<div class='qr-step-pill'>PASO 1 • CLIENTE Y PRODUCTOS</div>", unsafe_allow_html=True)
        tipo_pedido_pos = st.radio(
            "📌 Modalidad del Pedido:",
            ["⚡ Venta Inmediata (De mi stock en mano)", "📅 Pedido Anticipado a Cocina (Para entregar otro día)"],
            horizontal=True,
            key="pos_tipo_pedido",
        )
        es_pedido_anticipado = tipo_pedido_pos.startswith("📅")

        c_cli, c_wa = st.columns(2)
        cliente_input = c_cli.text_input("👤 Nombre del Cliente", placeholder="Ej. Andrea o Mostrador", key="pos_cliente")
        telefono_wa_input = c_wa.text_input("📱 WhatsApp (Opcional)", placeholder="Ej. 9931234567", key="pos_wa")

        if es_pedido_anticipado:
            fecha_entrega_encargo = st.text_input("🗓️ Fecha y hora en que lo quiere el cliente:", placeholder="Ej. Mañana lunes 11:00 am")
        else:
            fecha_entrega_encargo = ""

        # --- SELECTOR RÁPIDO MULTI-ARTÍCULO ---
        st.markdown("#### 🥐 Roles Individuales ($55 c/u)")
        cols_roles = st.columns(2)
        items_a_cobrar = []
        for idx_r, sab in enumerate(SABORES_MENU):
            with (cols_roles[0] if idx_r % 2 == 0 else cols_roles[1]):
                q_r = st.number_input(sab.replace("Rol ", ""), min_value=0, step=1, key=f"qty_rol_{sab}")
                if q_r > 0:
                    items_a_cobrar.append({
                        "desc": sab,
                        "cant": int(q_r),
                        "precio_unit": PRECIO_PIEZA_DEFAULT,
                        "subtotal": float(q_r * PRECIO_PIEZA_DEFAULT),
                        "roles": int(q_r),
                    })

        with st.expander("☕ Promo Rol + Café ($95) y Cafés Individuales ($55)", expanded=False):
            st.markdown("**Promo Combo: 1 Rol + 1 Café ($95)**")
            cc1, cc2, cc3 = st.columns([1.3, 1.3, 0.9])
            c_rol_sel = cc1.selectbox("Rol del combo", SABORES_MENU, key="combo_rol_sel")
            c_cafe_sel = cc2.selectbox("Café del combo", SABORES_CAFE, key="combo_cafe_sel")
            q_combo = cc3.number_input("Combos", min_value=0, step=1, key="qty_combos")
            if q_combo > 0:
                items_a_cobrar.append({
                    "desc": f"Promo ({c_rol_sel} + {c_cafe_sel})",
                    "cant": int(q_combo),
                    "precio_unit": PRECIO_PROMO_COMBO,
                    "subtotal": float(q_combo * PRECIO_PROMO_COMBO),
                    "roles": int(q_combo),
                })

            st.divider()
            st.markdown("**Cafés Individuales ($55 c/u)**")
            cols_cafes = st.columns(2)
            for idx_cf, cf in enumerate(SABORES_CAFE):
                with (cols_cafes[0] if idx_cf % 2 == 0 else cols_cafes[1]):
                    q_cf = st.number_input(cf.replace("Café ", ""), min_value=0, step=1, key=f"qty_cafe_{cf}")
                    if q_cf > 0:
                        items_a_cobrar.append({
                            "desc": cf,
                            "cant": int(q_cf),
                            "precio_unit": PRECIO_CAFE_INDIVIDUAL,
                            "subtotal": float(q_cf * PRECIO_CAFE_INDIVIDUAL),
                            "roles": 0,
                        })

    total_venta = sum(it["subtotal"] for it in items_a_cobrar)
    unidades_roles_descontar = sum(it["roles"] for it in items_a_cobrar)
    total_articulos = sum(it["cant"] for it in items_a_cobrar)
    resumen_productos_str = " + ".join(f"{it['cant']}x {it['desc']}" for it in items_a_cobrar) if items_a_cobrar else "Selecciona productos a la izquierda"
    precio_promedio = total_venta / total_articulos if total_articulos > 0 else 0.0

    # --- COLUMNA DERECHA: PASO 2 (TOTAL + MÉTODO DE PAGO JUSTO DEBAJO + COBRO) ---
    with col_der:
        st.markdown("<div class='qr-step-pill'>PASO 2 • TOTAL Y MÉTODO DE PAGO</div>", unsafe_allow_html=True)

        # Leemos el método y estado previo para colorear la tarjeta del total en tiempo real (Semáforo Cognitivo)
        metodo_prev = st.session_state.get("pos_metodo", "Efectivo")
        estado_prev = st.session_state.get("pos_estado", "ACTIVA")
        transf_ok_prev = st.session_state.get("pos_transf_ok", False)

        if es_pedido_anticipado:
            bg_total, txt_total, etiqueta_total = HEX_LILA, HEX_CAFE, "📅 PEDIDO ANTICIPADO A COCINA"
        elif estado_prev == "APARTADO" or (metodo_prev == "Transferencia" and not transf_ok_prev):
            bg_total, txt_total, etiqueta_total = HEX_LILA, HEX_CAFE, "⏳ APARTADO / PENDIENTE DE CONFIRMAR"
        elif metodo_prev == "Transferencia":
            bg_total, txt_total, etiqueta_total = "#2563EB", "#FFFFFF", "📲 TOTAL TRANSFERENCIA CONFIRMADA"
        else:
            bg_total, txt_total, etiqueta_total = HEX_CANELA, "#FFFFFF", "💰 TOTAL A COBRAR"

        st.markdown(
            f"""
            <div class="qr-total-card" style="background:{bg_total}; color:{txt_total};">
                <div style="font-size:0.88rem; font-weight:800; letter-spacing:1px;">{etiqueta_total}</div>
                <div style="font-size:2.7rem; font-weight:900; line-height:1.15;">${int(round(total_venta)):,}</div>
                <div style="font-size:0.85rem; font-weight:700; margin-top:4px;">
                    {resumen_productos_str[:80]}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if items_a_cobrar:
            for it in items_a_cobrar:
                st.write(f"• **{it['cant']}x** {it['desc']} = **${int(round(it['subtotal'])):,}**")

        # --- MÉTODO DE PAGO JUSTO DEBAJO DEL MONTO (1 SOLO TOQUE) ---
        metodo_pago = st.radio(
            "💳 ¿Cómo paga el cliente?",
            ["Efectivo", "Transferencia", "Tarjeta de crédito/débito"],
            format_func=lambda x: {"Efectivo": "💵 Efectivo", "Transferencia": "📲 Transferencia", "Tarjeta de crédito/débito": "💳 Tarjeta"}.get(x, x),
            horizontal=True,
            key="pos_metodo",
        )

        if not es_pedido_anticipado:
            estado_pedido = st.radio(
                "📌 Estado del pago:",
                ["ACTIVA", "APARTADO"],
                format_func=lambda x: "✅ Pagado hoy" if x == "ACTIVA" else "⏳ Apartado (Por cobrar)",
                horizontal=True,
                key="pos_estado",
            )
        else:
            estado_pedido = "APARTADO"

        estado_real_guardar = estado_pedido
        ref_transfer_actual = ""

        # --- ZONA CONTEXTUAL: TRANSFERENCIA CON CONCEPTO CORTO ANTI-FRAUDE ---
        if metodo_pago == "Transferencia" and not es_pedido_anticipado:
            ref_transfer_actual = st.session_state["pos_ref_transfer"]
            st.markdown(
                f"""
                <div class="qr-ref-box">
                    <div style="font-size:0.82rem; font-weight:800; color:{HEX_CAFE};">
                        🔑 PIDE AL CLIENTE PONER ESTE CONCEPTO EN SU TRANSFERENCIA:
                    </div>
                    <div style="font-size:1.7rem; font-weight:900; color:{HEX_ROSA}; letter-spacing:1px;">
                        {ref_transfer_actual}
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            c_ref1, c_ref2 = st.columns([2.2, 1])
            with c_ref1:
                st.code(ref_transfer_actual, language=None)
            with c_ref2:
                st.button("🔄 Otro", on_click=regenerar_ref_transfer, use_container_width=True, help="Genera un nuevo código corto de concepto")

            st.markdown(
                f"""
                <div class="qr-transfer-card">
                    <div style="font-weight:900; color:{HEX_ROSA}; margin-bottom:4px;">🏦 DATOS BANCARIOS</div>
                    <div><b>Beneficiario:</b> {DATOS_TRANSFERENCIA['beneficiario']}</div>
                    <div><b>Institución:</b> {DATOS_TRANSFERENCIA['institucion']}</div>
                    <div><b>CLABE:</b> <code>{DATOS_TRANSFERENCIA['clabe']}</code></div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.code(DATOS_TRANSFERENCIA["clabe"], language=None)

            qr_uri = qr_base64()
            if qr_uri:
                st.markdown(
                    f"""
                    <div style="text-align:center; margin:6px 0;">
                        <img src="{qr_uri}" style="max-width:190px; border:3px solid {HEX_CAFE}; border-radius:14px; box-shadow:4px 4px 0px {HEX_CAFE};">
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            transferencia_confirmada = st.checkbox(
                f"✅ Ya verifiqué en la app que cayó la transferencia con concepto '{ref_transfer_actual}'",
                key="pos_transf_ok",
            )
            if not transferencia_confirmada:
                estado_real_guardar = "APARTADO"
                st.info("⏳ Sin verificar aún: se guardará como **APARTADO** hasta confirmar que cayó.")

        pago_con = total_venta if (estado_real_guardar == "ACTIVA" and not es_pedido_anticipado) else 0.0
        cambio = 0.0

        # --- ZONA CONTEXTUAL: EFECTIVO ---
        if not es_pedido_anticipado and metodo_pago == "Efectivo" and estado_real_guardar == "ACTIVA" and total_venta > 0:
            total_int = int(round(total_venta))
            if st.session_state["pos_pago_con"] < total_int:
                st.session_state["pos_pago_con"] = total_int

            st.caption("⚡ Billetes rápidos:")
            qb1, qb2, qb3, qb4 = st.columns(4)
            if qb1.button("Exacto", use_container_width=True):
                st.session_state["pos_pago_con"] = total_int
            if qb2.button("$100", use_container_width=True):
                st.session_state["pos_pago_con"] = max(100, total_int)
            if qb3.button("$200", use_container_width=True):
                st.session_state["pos_pago_con"] = max(200, total_int)
            if qb4.button("$500", use_container_width=True):
                st.session_state["pos_pago_con"] = max(500, total_int)

            pago_con = float(st.number_input("💵 El cliente paga con ($):", min_value=total_int, step=10, key="pos_pago_con"))
            cambio = pago_con - total_venta
            st.markdown(
                f"""
                <div class="qr-cambio-card">
                    <div style="font-size:0.8rem; font-weight:800;">CAMBIO A ENTREGAR</div>
                    <div style="font-size:1.85rem; font-weight:900; color:#1E7E34;">${int(round(cambio)):,}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

        # --- BOTÓN FINAL DE ACCIÓN CON ANTI-DOBLE CLIC Y VALIDACIÓN FRESCA ---
        if es_pedido_anticipado:
            st.info("📅 Este pedido se enviará a **Cocina / Producción** como solicitud pendiente para que Nelly o Juan Ángel lo acepten.")
            if st.button("📨 ENVIAR PEDIDO ANTICIPADO A COCINA", type="primary", use_container_width=True):
                if not items_a_cobrar:
                    st.error("Selecciona al menos 1 producto.")
                elif not cliente_input.strip():
                    st.error("Escribe el nombre del cliente para identificar el encargo.")
                elif st.session_state["pos_tx_id"] == st.session_state.get("last_processed_tx_id"):
                    st.warning("⏳ Este pedido ya fue enviado, limpia campos para registrar otro.")
                else:
                    st.session_state["last_processed_tx_id"] = st.session_state["pos_tx_id"]
                    try:
                        ejecutar_con_reintento(
                            registrar_entrega_custodia,
                            sheet_entregas,
                            tipo="PEDIDO_ANTICIPADO",
                            entrega_de=st.session_state["user_name"],
                            recibe_a="Nelly Alba (Producción)",
                            cant_roles=unidades_roles_descontar,
                            detalle_sabores=resumen_productos_str,
                            estado="PENDIENTE_COCINA",
                            monto_efectivo=total_venta,
                            notas=f"Cliente: {cliente_input.strip()} | Entrega: {fecha_entrega_encargo or 'Por confirmar'}",
                        )
                        st.toast("📨 Pedido anticipado enviado a Cocina", icon="📅")
                        solicitar_limpieza_pos()
                        st.cache_data.clear()
                        st.rerun()
                    except Exception as e:
                        st.session_state["last_processed_tx_id"] = None
                        st.error(f"❌ Error enviando pedido a Cocina: {e}")
        else:
            if st.button("✅ REGISTRAR VENTA / PEDIDO", type="primary", use_container_width=True):
                if not items_a_cobrar:
                    st.error("Selecciona al menos 1 producto antes de cobrar.")
                elif st.session_state["pos_tx_id"] == st.session_state.get("last_processed_tx_id"):
                    st.warning("⏳ Venta ya procesada (protección anti-doble clic activa).")
                elif unidades_roles_descontar > mis_roles_en_mano:
                    st.error(
                        f"🚫 No puedes vender {unidades_roles_descontar} rol(es) porque solo tienes **{mis_roles_en_mano} confirmado(s)** en tu custodia. "
                        f"Confirma entregas pendientes en **🤝 ENTREGAS Y CUSTODIA** o usa **Pedido Anticipado**."
                    )
                else:
                    st.session_state["last_processed_tx_id"] = st.session_state["pos_tx_id"]
                    ahora = datetime.datetime.now()
                    semana_txt = f"Semana {ahora.isocalendar()[1]}"
                    folio = ahora.strftime("%Y%m%d%H%M%S")
                    fecha_completa = ahora.strftime("%d/%m/%Y %H:%M:%S")
                    vendedor_actual = st.session_state["user_name"]

                    if sheet_v and sheet_inv:
                        try:
                            # Validación fresca en tiempo real contra race-conditions
                            stock_real_actual = stock_base_global
                            if unidades_roles_descontar > 0:
                                cel_base = ejecutar_con_reintento(sheet_inv.find, PRODUCTO_BASE)
                                val_real = ejecutar_con_reintento(sheet_inv.cell, cel_base.row, 2).value
                                stock_real_actual = int(float(str(val_real).replace(",", "").strip())) if val_real is not None and str(val_real).strip() != "" else 0
                                if unidades_roles_descontar > stock_real_actual:
                                    st.session_state["last_processed_tx_id"] = None
                                    st.error(f"❌ Stock insuficiente en Bodega Central ({stock_real_actual} pzas reales).")
                                    st.cache_data.clear()
                                    st.stop()
                                nuevo_stock = stock_real_actual - unidades_roles_descontar
                                ejecutar_con_reintento(sheet_inv.update_cell, cel_base.row, 2, nuevo_stock)
                            else:
                                nuevo_stock = stock_real_actual

                            ejecutar_con_reintento(
                                sheet_v.append_row,
                                [
                                    f"'{folio}",
                                    semana_txt,
                                    fecha_completa,
                                    cliente_input.strip() if cliente_input.strip() else "Mostrador",
                                    unidades_roles_descontar,
                                    total_venta,
                                    round(precio_promedio, 2),
                                    nuevo_stock,
                                    metodo_pago,
                                    pago_con,
                                    estado_real_guardar,
                                    resumen_productos_str,
                                    vendedor_actual,
                                    ref_transfer_actual,
                                ],
                            )

                            if sheet_entregas and (unidades_roles_descontar > 0 or (metodo_pago == "Efectivo" and estado_real_guardar == "ACTIVA")):
                                efectivo_cobrado = total_venta if (metodo_pago == "Efectivo" and estado_real_guardar == "ACTIVA") else 0.0
                                nota_ent_v = f"Folio #{folio} ({metodo_pago})" + (f" | Ref: {ref_transfer_actual}" if ref_transfer_actual else "")
                                ejecutar_con_reintento(
                                    registrar_entrega_custodia,
                                    sheet_entregas,
                                    tipo="VENTA_VENDEDOR",
                                    entrega_de=vendedor_actual,
                                    recibe_a=cliente_input.strip() if cliente_input.strip() else "Mostrador",
                                    cant_roles=unidades_roles_descontar,
                                    detalle_sabores=resumen_productos_str,
                                    estado="CONFIRMADA",
                                    monto_efectivo=efectivo_cobrado,
                                    notas=nota_ent_v,
                                )

                            pdf_bytes = generar_pdf_ticket(
                                folio, semana_txt, fecha_completa, cliente_input,
                                total_articulos, total_venta, precio_promedio,
                                metodo_pago, pago_con, cambio, estado_real_guardar,
                                resumen_productos_str, items_lista=items_a_cobrar,
                                atendio=vendedor_actual, ref_transfer=ref_transfer_actual
                            )
                            wa_link = construir_link_whatsapp(
                                telefono_wa_input, folio, cliente_input,
                                total_venta, metodo_pago, estado_real_guardar,
                                resumen_productos_str, ref_transfer=ref_transfer_actual
                            )
                            ref_msg = f" | Concepto: **{ref_transfer_actual}**" if ref_transfer_actual else ""
                            st.session_state["ultimo_ticket"] = {
                                "folio": folio,
                                "pdf": pdf_bytes,
                                "wa_url": wa_link,
                                "msg": f"✅ Registro #{folio} por **{vendedor_actual}** guardado como **{estado_real_guardar}**{ref_msg}.",
                            }
                            st.toast(f"🥐 ¡Venta #{folio} registrada (+${int(round(total_venta)):,})!", icon="✅")
                            solicitar_limpieza_pos()
                            st.cache_data.clear()
                            st.rerun()
                        except Exception as e:
                            st.session_state["last_processed_tx_id"] = None
                            st.error(f"❌ Error escribiendo en Google Sheets: {e}")

        st.button("🧹 LIMPIAR CAMPOS", on_click=solicitar_limpieza_pos, use_container_width=True)

    # --- GESTIÓN DE ÚLTIMO REGISTRO ---
    st.divider()
    g_h1, g_h2 = st.columns([8, 1])
    g_h1.subheader("⚡ Gestionar Último Registro")
    with g_h2:
        boton_info(
            "Gestión rápida del último pedido",
            "Si te equivocaste al cobrar, aquí puedes cancelar la última venta y el sistema devuelve los roles al stock y a tu custodia. "
            "Si fue un APARTADO, puedes marcarlo como PAGADO aquí mismo."
        )

    todos_vals = obtener_ventas_historial()
    if sheet_v and len(todos_vals) > 1:
        ultima_fila_idx = len(todos_vals)
        ultima_fila = list(todos_vals[-1])
        while len(ultima_fila) < 13:
            ultima_fila.append("")

        estado_ultima = str(ultima_fila[10]).strip().upper()
        producto_ultima = ultima_fila[11] if ultima_fila[11] else "Rol Clásico"
        vendedor_ultima = ultima_fila[12] if ultima_fila[12] else "Sin firma"

        if estado_ultima != "CANCELADO":
            try:
                f_cancel = normalizar_folio(ultima_fila[0])
                c_cancel = ultima_fila[3]
                cant_cancel = int(float(str(ultima_fila[4]).replace(",", "") or 0))
                tot_ultima = float(str(ultima_fila[5]).replace("$", "").replace(",", "")) if ultima_fila[5] else 0.0

                st.warning(
                    f"Último registro: **Folio #{f_cancel}** | Atendió: **{vendedor_ultima}** | "
                    f"Estado: **{estado_ultima or 'ACTIVA'}** | Cliente: **{c_cancel}** | "
                    f"{producto_ultima} | Total: **${tot_ultima:,.0f}**"
                )

                col_acc1, col_acc2 = st.columns(2)
                if estado_ultima == "APARTADO":
                    if col_acc1.button("✅ MARCAR COMO PAGADO (ACTIVA)", type="primary", use_container_width=True):
                        with st.spinner("Actualizando a PAGADO..."):
                            sheet_v.update_cell(ultima_fila_idx, 10, tot_ultima)
                            sheet_v.update_cell(ultima_fila_idx, 11, "ACTIVA")
                            st.cache_data.clear()
                            st.rerun()

                if col_acc2.button("🚫 CANCELAR Y DEVOLVER STOCK", use_container_width=True):
                    with st.spinner("Cancelando y devolviendo piezas..."):
                        sheet_v.update_cell(ultima_fila_idx, 11, "CANCELADO")
                        if cant_cancel > 0:
                            ajustar_stock_hoja(sheet_inv, PRODUCTO_BASE, cant_cancel, unidad="pza", categoria="Producto Terminado")
                        if sheet_entregas:
                            vals_ent_c = sheet_entregas.get_all_values()
                            for r_ec, fila_ec in enumerate(vals_ent_c[1:], start=2):
                                if len(fila_ec) >= 10 and f"#{f_cancel}" in str(fila_ec[9]):
                                    sheet_entregas.update_cell(r_ec, 8, "CANCELADA")
                        st.cache_data.clear()
                        st.rerun()
            except Exception as e:
                st.error(f"No se pudo leer el último registro: {e}")
        else:
            st.info("ℹ️ El último registro ya fue cancelado.")


# ==========================================
#   PESTAÑA 2: ENTREGAS Y CUSTODIA DE ROLES
# ==========================================
with tab_entregas:
    e_h1, e_h2 = st.columns([8, 1])
    e_h1.subheader("🤝 Requisiciones, Custodia, Cortesías y Pedidos Anticipados")
    with e_h2:
        boton_info(
            "¿Cómo funciona este módulo?",
            "1. Juan Ángel y Nelly pueden entregar roles a cualquier integrante (incluida Nelly).\n"
            "2. Cada vendedor confirma recepción, y aquí mismo puede registrar cortesías/degustaciones, devoluciones o merma en ruta.\n"
            "3. Aquí también llegan los Pedidos Anticipados para que Cocina los apruebe o rechace."
        )

    df_ent = obtener_df("Entregas")
    custodia_map = calcular_custodia_equipo(df_ent)
    usuario_actual = st.session_state["user_name"]

    # --- ALERTA ROJA DE DISCREPANCIAS PARA PRODUCCIÓN Y ADMIN ---
    if ES_PRODUCCION and not df_ent.empty and "Estado" in df_ent.columns:
        df_disc = df_ent[df_ent["Estado"].astype(str).str.strip().str.upper() == "DISCREPANCIA"]
        if not df_disc.empty:
            st.error("🚨 **ATENCIÓN PRODUCCIÓN / ADMIN: Hay entregas con diferencia reportada por un vendedor**")
            for idx_d, row_d in df_disc.iterrows():
                id_d = normalizar_folio(row_d.get("ID", ""))
                st.warning(
                    f"⚠️ Entrega #{id_d} de **{row_d.get('Entrega_De')}** → **{row_d.get('Recibe_A')}** "
                    f"(Anunciados: {row_d.get('Cantidad_Roles')} roles) | Detalle: **{row_d.get('Notas')}**"
                )
                c_fix1, c_fix2 = st.columns([1.2, 1.8])
                nueva_cant_real = c_fix1.number_input("Cantidad real acordada:", min_value=0, step=1, value=int(float(row_d.get("Cantidad_Roles", 0) or 0)), key=f"fix_q_{id_d}_{idx_d}")
                if c_fix2.button(f"✅ CORREGIR A {nueva_cant_real} Y CONFIRMAR (#{id_d})", key=f"fix_btn_{id_d}_{idx_d}", type="primary"):
                    valores_ent = ejecutar_con_reintento(sheet_entregas.get_all_values)
                    for r_idx, fila_e in enumerate(valores_ent[1:], start=2):
                        if fila_e and normalizar_folio(fila_e[0]) == id_d:
                            ejecutar_con_reintento(sheet_entregas.update_cell, r_idx, 6, int(nueva_cant_real))
                            ejecutar_con_reintento(sheet_entregas.update_cell, r_idx, 8, "CONFIRMADA")
                            ejecutar_con_reintento(sheet_entregas.update_cell, r_idx, 10, f"Corregido por {usuario_actual} a {nueva_cant_real} roles")
                            st.cache_data.clear()
                            st.success(f"✅ Discrepancia #{id_d} resuelta y confirmada.")
                            st.rerun()

    # --- BANDEJA 1: ACUSE DE RECIBO CON OPCIÓN DE REPORTAR DIFERENCIA (POKA-YOKE) ---
    if not df_ent.empty and "Estado" in df_ent.columns and "Recibe_A" in df_ent.columns:
        df_pendientes_mios = df_ent[
            (df_ent["Recibe_A"].astype(str).str.strip() == usuario_actual) &
            (df_ent["Estado"].astype(str).str.strip().str.upper() == "PENDIENTE")
        ]
        if not df_pendientes_mios.empty:
            st.markdown("#### 📩 Entregas Pendientes de Confirmar Recepción")
            for idx_p, row_p in df_pendientes_mios.iterrows():
                id_p = normalizar_folio(row_p.get("ID", ""))
                cant_p = row_p.get("Cantidad_Roles", 0)
                sab_p = row_p.get("Detalle_Sabores", "")
                de_p = row_p.get("Entrega_De", "")
                fecha_p = row_p.get("Fecha", "")
                st.info(f"📦 **{de_p}** registró que te entregó **{cant_p} rol(es)** ({sab_p}) el {fecha_p}.")
                c_ack1, c_ack2 = st.columns(2)
                if c_ack1.button(f"✅ SÍ, RECIBÍ EXACTAMENTE {cant_p} ROLES", key=f"ack_{id_p}_{idx_p}", type="primary", use_container_width=True):
                    valores_ent = ejecutar_con_reintento(sheet_entregas.get_all_values)
                    for r_idx, fila_e in enumerate(valores_ent[1:], start=2):
                        if fila_e and normalizar_folio(fila_e[0]) == id_p:
                            ejecutar_con_reintento(sheet_entregas.update_cell, r_idx, 8, "CONFIRMADA")
                            st.toast(f"✅ {cant_p} roles sumados a tu custodia", icon="🎒")
                            st.cache_data.clear()
                            st.rerun()
                with c_ack2.popover("⚠️ NO COINCIDE (Reportar diferencia)", use_container_width=True):
                    cant_real_rep = st.number_input("¿Cuántos roles recibiste físicamente?", min_value=0, step=1, value=0, key=f"rep_c_{id_p}_{idx_p}")
                    motivo_rep = st.text_input("Nota breve", placeholder="Ej. Solo venían 18 en la caja", key=f"rep_m_{id_p}_{idx_p}")
                    if st.button("🚨 ENVIAR ALERTA A PRODUCCIÓN", key=f"rep_b_{id_p}_{idx_p}", type="primary"):
                        valores_ent = ejecutar_con_reintento(sheet_entregas.get_all_values)
                        for r_idx, fila_e in enumerate(valores_ent[1:], start=2):
                            if fila_e and normalizar_folio(fila_e[0]) == id_p:
                                ejecutar_con_reintento(sheet_entregas.update_cell, r_idx, 8, "DISCREPANCIA")
                                ejecutar_con_reintento(
                                    sheet_entregas.update_cell, r_idx, 10,
                                    f"Vendedor reporta {cant_real_rep} reales: {motivo_rep or 'Sin detalle'}"
                                )
                                st.cache_data.clear()
                                st.warning("⚠️ Diferencia reportada a Producción y Admin.")
                                st.rerun()

    # --- BANDEJA 2: PEDIDOS ANTICIPADOS PARA COCINA (ACEPTAR / RECHAZAR) ---
    if not df_ent.empty and "Tipo" in df_ent.columns and "Estado" in df_ent.columns:
        df_pedidos_ant = df_ent[df_ent["Tipo"].astype(str).str.strip().str.upper() == "PEDIDO_ANTICIPADO"]
        if not df_pedidos_ant.empty:
            st.markdown("#### 📅 Pedidos Anticipados de Clientes a Cocina")
            for idx_pa, row_pa in df_pedidos_ant.iloc[::-1].iterrows():
                id_pa = normalizar_folio(row_pa.get("ID", ""))
                est_pa = str(row_pa.get("Estado", "")).strip().upper()
                vend_pa = row_pa.get("Entrega_De", "")
                cant_pa = row_pa.get("Cantidad_Roles", 0)
                det_pa = row_pa.get("Detalle_Sabores", "")
                notas_pa = row_pa.get("Notas", "")
                monto_pa = row_pa.get("Monto_Efectivo", 0)

                if est_pa == "PENDIENTE_COCINA":
                    st.warning(
                        f"⏳ **SOLICITUD PENDIENTE (#{id_pa})** — Vendedor: **{vend_pa}** | "
                        f"Pedido: **{det_pa}** ({cant_pa} roles, ${monto_pa}) | **{notas_pa}**"
                    )
                    if ES_PRODUCCION:
                        c_pa1, c_pa2 = st.columns(2)
                        if c_pa1.button(f"✅ ACEPTAR PEDIDO #{id_pa}", key=f"acc_pa_{id_pa}_{idx_pa}", type="primary"):
                            valores_ent = sheet_entregas.get_all_values()
                            for r_idx, fila_e in enumerate(valores_ent[1:], start=2):
                                if fila_e and normalizar_folio(fila_e[0]) == id_pa:
                                    sheet_entregas.update_cell(r_idx, 8, "APROBADO_COCINA")
                                    st.cache_data.clear()
                                    st.rerun()
                        if c_pa2.button(f"❌ RECHAZAR PEDIDO #{id_pa}", key=f"rej_pa_{id_pa}_{idx_pa}"):
                            valores_ent = sheet_entregas.get_all_values()
                            for r_idx, fila_e in enumerate(valores_ent[1:], start=2):
                                if fila_e and normalizar_folio(fila_e[0]) == id_pa:
                                    sheet_entregas.update_cell(r_idx, 8, "RECHAZADO_COCINA")
                                    st.cache_data.clear()
                                    st.rerun()
                else:
                    st.caption(f"• Pedido #{id_pa} ({vend_pa}): {det_pa} | {notas_pa} → **{est_pa}**")

    # --- TABLERO EN VIVO DE POSESIÓN DE ROLES Y EFECTIVO ---
    st.markdown("#### 📊 Tablero en Vivo: ¿Quién tiene roles y efectivo ahorita?")
    filas_tablero = []
    for integrante, d in custodia_map.items():
        if any([d["recibidos"], d["pendientes_aceptar"], d["vendidos"], d["devueltos"], d["merma_ruta"], d["cortesias"], d["efectivo_pendiente"]]):
            filas_tablero.append({
                "Integrante": integrante,
                "Por Confirmar": d["pendientes_aceptar"],
                "Recibidos": d["recibidos"],
                "Vendidos": d["vendidos"],
                "Cortesías": d["cortesias"],
                "Devueltos": d["devueltos"],
                "Merma Ruta": d["merma_ruta"],
                "Roles en Mano": d["en_mano"],
                "Efectivo Ventas ($)": round(d["efectivo_ventas"], 2),
                "Efectivo Entregado ($)": round(d["efectivo_entregado"], 2),
                "Efectivo Pendiente ($)": round(d["efectivo_pendiente"], 2),
            })

    if filas_tablero:
        st.dataframe(pd.DataFrame(filas_tablero), use_container_width=True)
        # --- PODIO AMISTOSO (GAMIFICACIÓN POSITIVA) ---
        top_vendedores = sorted(
            [(u, d["vendidos"]) for u, d in custodia_map.items() if d["vendidos"] > 0],
            key=lambda x: x[1],
            reverse=True,
        )[:3]
        if top_vendedores:
            medallas = ["🥇", "🥈", "🥉"]
            cols_podio = st.columns(len(top_vendedores))
            for idx_top, (nom_top, v_top) in enumerate(top_vendedores):
                cols_podio[idx_top].metric(f"{medallas[idx_top]} Top Ventas Registradas", f"{v_top} roles", delta=nom_top.split(" (")[0])
    else:
        st.info("Aún no hay entregas de roles asignadas a vendedores. Usa el formulario de abajo cuando Producción entregue roles.")

    st.divider()
    col_ent1, col_ent2 = st.columns(2)

    # --- COLUMNA 1: SALIDA DE COCINA (INCLUYE A NELLY COMO POSIBLE RECEPTORA) ---
    with col_ent1:
        st.markdown("#### 🥐 1. Salida de Cocina → Integrante")
        if ES_PRODUCCION:
            with st.form("form_salida_cocina"):
                vendedor_dest = st.selectbox(
                    "Entregar roles a:",
                    list(EQUIPO_QUERROLLO.keys())
                )
                st.caption("Desglosa cuántos roles de cada sabor se le entregan:")
                sabores_entrega = {}
                c_s1, c_s2 = st.columns(2)
                for i_s, sab in enumerate(SABORES_MENU):
                    with (c_s1 if i_s % 2 == 0 else c_s2):
                        sabores_entrega[sab] = st.number_input(sab, min_value=0, step=1, value=0, key=f"ent_{sab}")

                notas_ent = st.text_input("Notas / Horario / Punto de venta", placeholder="Ej. Venta edificio B")
                if st.form_submit_button("📤 REGISTRAR ENTREGA DE ROLES", type="primary", use_container_width=True):
                    total_roles_ent = sum(sabores_entrega.values())
                    if total_roles_ent <= 0:
                        st.error("Selecciona al menos 1 rol para entregar.")
                    else:
                        detalle_txt = ", ".join(f"{c} {s.replace('Rol ', '')}" for s, c in sabores_entrega.items() if c > 0)
                        estado_inicial = "CONFIRMADA" if vendedor_dest == usuario_actual else "PENDIENTE"
                        registrar_entrega_custodia(
                            sheet_entregas,
                            tipo="SALIDA_COCINA",
                            entrega_de=usuario_actual,
                            recibe_a=vendedor_dest,
                            cant_roles=total_roles_ent,
                            detalle_sabores=detalle_txt,
                            estado=estado_inicial,
                            monto_efectivo=0.0,
                            notas=notas_ent,
                        )
                        st.cache_data.clear()
                        st.success(f"✅ Entrega de {total_roles_ent} rol(es) registrada para **{vendedor_dest}** ({estado_inicial}).")
                        st.rerun()
        else:
            st.warning("🔒 Solo **Nelly Alba (Producción)** y **Juan Ángel (Admin)** pueden registrar salidas de cocina.")

    # --- COLUMNA 2: CORTESÍAS, DEVOLUCIÓN DE SOBRANTES, MERMA EN RUTA Y CORTE DE EFECTIVO ---
    with col_ent2:
        st.markdown("#### 🔄 2. Cortesías, Devoluciones, Merma y Corte")
        operacion_vendedor = st.radio(
            "Acción a registrar:",
            [
                "🎁 Registrar Cortesía / Degustación",
                "📦 Devolver roles sobrantes a Cocina",
                "💔 Reportar rol dañado en traslado",
                "💵 Corte de Efectivo (Solo Admin)",
            ],
        )

        if operacion_vendedor == "🎁 Registrar Cortesía / Degustación":
            with st.form("form_cortesia_custodia"):
                quien_cort = st.selectbox("¿De la custodia de quién sale?", list(EQUIPO_QUERROLLO.keys()), index=list(EQUIPO_QUERROLLO.keys()).index(usuario_actual)) if ES_PRODUCCION else usuario_actual
                if not ES_PRODUCCION:
                    st.write(f"Vendedor: **{usuario_actual}**")
                cant_cort = st.number_input("Roles dados como cortesía / degustación", min_value=1, step=1, value=1)
                motivo_cort = st.text_input("¿A quién o por qué se regaló?", placeholder="Ej. Degustación maestros / promo")
                if st.form_submit_button("🎁 REGISTRAR CORTESÍA (COSTO $0)", type="primary", use_container_width=True):
                    disp_cort = custodia_map.get(quien_cort, {}).get("en_mano", 0)
                    if not motivo_cort.strip():
                        st.error("Indica el motivo o destinatario de la cortesía.")
                    elif cant_cort > disp_cort:
                        st.error(f"🚫 {quien_cort} solo tiene {disp_cort} rol(es) en mano para dar de cortesía.")
                    else:
                        ajustar_stock_hoja(sheet_inv, PRODUCTO_BASE, -cant_cort, unidad="pza", categoria="Producto Terminado")
                        registrar_entrega_custodia(
                            sheet_entregas,
                            tipo="CORTESIA_VENDEDOR",
                            entrega_de=quien_cort,
                            recibe_a="Cortesía / Degustación",
                            cant_roles=cant_cort,
                            detalle_sabores=motivo_cort.strip(),
                            estado="CONFIRMADA",
                            monto_efectivo=0.0,
                            notas=f"Autorizó/registró {usuario_actual}",
                        )
                        registrar_ledger(
                            sheet_gas,
                            f"Cortesía {PRODUCTO_BASE} ({quien_cort}) - {motivo_cort.strip()}",
                            0.0,
                            cant_cort,
                            "Cortesía"
                        )
                        st.cache_data.clear()
                        st.success("✅ Cortesía descontada de tu custodia y de bodega.")
                        st.rerun()

        elif operacion_vendedor == "📦 Devolver roles sobrantes a Cocina":
            with st.form("form_devolucion_roles"):
                quien_devuelve = st.selectbox("¿Quién devuelve?", list(EQUIPO_QUERROLLO.keys()), index=list(EQUIPO_QUERROLLO.keys()).index(usuario_actual)) if ES_PRODUCCION else usuario_actual
                if not ES_PRODUCCION:
                    st.write(f"Vendedor: **{usuario_actual}**")
                cant_dev = st.number_input("Cantidad de roles devueltos en buen estado", min_value=1, step=1, value=1)
                detalle_dev = st.text_input("Sabores devueltos", placeholder="Ej. 2 Clásico, 1 Oreo")
                if st.form_submit_button("📥 REGISTRAR DEVOLUCIÓN A COCINA", type="primary", use_container_width=True):
                    registrar_entrega_custodia(
                        sheet_entregas,
                        tipo="DEVOLUCION_COCINA",
                        entrega_de=quien_devuelve,
                        recibe_a="Nelly Alba (Producción)",
                        cant_roles=cant_dev,
                        detalle_sabores=detalle_dev if detalle_dev.strip() else "Sobrantes en buen estado",
                        estado="CONFIRMADA",
                        monto_efectivo=0.0,
                        notas=f"Registrado por {usuario_actual}",
                    )
                    st.cache_data.clear()
                    st.success(f"✅ Se descontaron {cant_dev} rol(es) de la custodia de {quien_devuelve}.")
                    st.rerun()

        elif operacion_vendedor == "💔 Reportar rol dañado en traslado":
            with st.form("form_merma_ruta"):
                quien_merma_r = st.selectbox("Vendedor:", list(EQUIPO_QUERROLLO.keys()), index=list(EQUIPO_QUERROLLO.keys()).index(usuario_actual)) if ES_PRODUCCION else usuario_actual
                if not ES_PRODUCCION:
                    st.write(f"Vendedor: **{usuario_actual}**")
                cant_mr = st.number_input("Roles dañados en traslado", min_value=1, step=1, value=1)
                motivo_mr = st.text_input("Motivo obligatorio", placeholder="Ej. Se aplastó caja en traslado")
                if st.form_submit_button("🗑️ REPORTAR MERMA EN RUTA", type="primary", use_container_width=True):
                    if not motivo_mr.strip():
                        st.error("Debes escribir el motivo para que quede justificado.")
                    else:
                        ajustar_stock_hoja(sheet_inv, PRODUCTO_BASE, -cant_mr, unidad="pza", categoria="Producto Terminado")
                        registrar_entrega_custodia(
                            sheet_entregas,
                            tipo="MERMA_VENDEDOR",
                            entrega_de=quien_merma_r,
                            recibe_a="Merma en Ruta",
                            cant_roles=cant_mr,
                            detalle_sabores=motivo_mr.strip(),
                            estado="CONFIRMADA",
                            monto_efectivo=0.0,
                            notas=f"Reportado por {usuario_actual}",
                        )
                        registrar_ledger(sheet_gas, f"Merma en ruta ({quien_merma_r}) - {motivo_mr.strip()}", 0.0, cant_mr, "Merma")
                        st.cache_data.clear()
                        st.success("✅ Merma en ruta descontada de custodia y registrada en auditoría.")
                        st.rerun()

        else:
            if ES_ADMIN:
                with st.form("form_corte_efectivo"):
                    vendedor_paga = st.selectbox("¿Quién entrega el efectivo recaudado?", list(EQUIPO_QUERROLLO.keys()))
                    pend_v = custodia_map.get(vendedor_paga, {}).get("efectivo_pendiente", 0.0)
                    st.caption(f"Saldo pendiente de este vendedor: **${pend_v:,.2f}**")
                    monto_recibido = st.number_input("Monto recibido en efectivo ($)", min_value=1.0, step=10.0, value=max(1.0, float(pend_v)))
                    nota_ef = st.text_input("Nota de recepción", placeholder="Ej. Corte turno matutino")
                    if st.form_submit_button("💵 CONFIRMAR RECEPCIÓN DE EFECTIVO", type="primary", use_container_width=True):
                        registrar_entrega_custodia(
                            sheet_entregas,
                            tipo="ENTREGA_EFECTIVO",
                            entrega_de=vendedor_paga,
                            recibe_a=usuario_actual,
                            cant_roles=0,
                            detalle_sabores="Corte de caja en efectivo",
                            estado="CONFIRMADA",
                            monto_efectivo=monto_recibido,
                            notas=nota_ef,
                        )
                        st.cache_data.clear()
                        st.success(f"✅ Recepción de ${monto_recibido:,.2f} firmada por {usuario_actual}.")
                        st.rerun()
            else:
                st.warning("🔒 Solo **Juan Ángel (Admin)** puede confirmar la recepción de efectivo de los vendedores.")

    with st.expander("📜 Ver bitácora completa de entregas y movimientos de custodia"):
        st.dataframe(df_ent.iloc[::-1].reset_index(drop=True) if not df_ent.empty else pd.DataFrame(), use_container_width=True)


# ==========================================
#     PESTAÑA 3: INVENTARIO Y COCINA
# ==========================================
if PUEDE_VER_COCINA and tab_cocina is not None:
    with tab_cocina:
        c_h1, c_h2 = st.columns([8, 1])
        c_h1.subheader("📦 Bodega, Cocina, Mermas y Reimpresión de Tickets")
        with c_h2:
            boton_info(
                "¿Qué controla esta pestaña?",
                "• Buscador de Tickets: Descarga cualquier ticket pasado por folio o seleccionando al cliente.\n"
                "• Cocina y Mermas: Hornea lotes y registra mermas de masa cruda, insumos o roles."
            )

        # --- BUSCADOR DE TICKETS Y DESCARGA DE LOTE ---
        if ES_ADMIN:
            with st.expander("🖨️ Herramientas Administrativas (Reimpresión de Tickets, ZIP y Ajuste Manual)"):
                todos_vals_admin = obtener_ventas_historial()
                filas_ventas_admin = todos_vals_admin[1:] if len(todos_vals_admin) > 1 else []

                st.write("**1. Reimprimir Ticket (por Folio o seleccionando de la lista):**")
                opciones_ultimos = {}
                for fila in reversed(filas_ventas_admin[-40:]):
                    if not fila:
                        continue
                    f_norm = normalizar_folio(fila[0])
                    cli_r = fila[3] if len(fila) > 3 else "Mostrador"
                    fec_r = fila[2] if len(fila) > 2 else ""
                    tot_r = fila[5] if len(fila) > 5 else "0"
                    etiqueta_r = f"#{f_norm} — {cli_r} (${tot_r}) [{fec_r}]"
                    opciones_ultimos[etiqueta_r] = fila

                col_b1, col_b2 = st.columns([1.6, 1.4])
                folio_buscar = col_b1.text_input("Buscar por número de Folio (con o sin #):", placeholder="Ej. 20261205...")
                sel_lista = col_b2.selectbox("O elige de los últimos tickets:", ["-- Seleccionar --"] + list(opciones_ultimos.keys()))

                fila_encontrada = None
                if folio_buscar.strip():
                    objetivo = normalizar_folio(folio_buscar)
                    for fila in reversed(filas_ventas_admin):
                        if fila and normalizar_folio(fila[0]) == objetivo:
                            fila_encontrada = list(fila)
                            break
                    if not fila_encontrada:
                        st.error(f"No se encontró el folio #{objetivo}.")
                elif sel_lista != "-- Seleccionar --":
                    fila_encontrada = list(opciones_ultimos[sel_lista])

                if fila_encontrada:
                    while len(fila_encontrada) < 13:
                        fila_encontrada.append("")
                    b_folio = normalizar_folio(fila_encontrada[0])
                    b_sem, b_fecha, b_cli, b_cant, b_tot, b_prom, _, b_metodo, b_pago_con, b_estado = fila_encontrada[1:11]
                    b_prod = fila_encontrada[11] if fila_encontrada[11] else "Rol Clásico"
                    b_vend = fila_encontrada[12] if fila_encontrada[12] else ""
                    b_tot_f = float(str(b_tot).replace("$", "").replace(",", "") or 0)
                    b_prom_f = float(str(b_prom).replace("$", "").replace(",", "") or 0)
                    b_pago_f = float(str(b_pago_con).replace("$", "").replace(",", "") or b_tot_f)
                    b_cant_i = int(float(str(b_cant).replace(",", "") or 1))

                    st.success(f"Ticket listo: **#{b_folio}** | Cliente: **{b_cli}** | Total: **${b_tot_f:,.0f}** ({b_estado or 'ACTIVA'})")
                    pdf_rec = generar_pdf_ticket(
                        b_folio, b_sem, b_fecha, b_cli, b_cant_i,
                        b_tot_f, b_prom_f, b_metodo or "Efectivo",
                        b_pago_f, max(0.0, b_pago_f - b_tot_f),
                        b_estado or "ACTIVA", b_prod, atendio=b_vend
                    )
                    st.download_button(
                        f"📥 DESCARGAR COPIA PDF (#{b_folio})",
                        data=pdf_rec,
                        file_name=f"ticket_{b_folio}_copia.pdf",
                        mime="application/pdf",
                        type="primary",
                    )

                st.divider()
                st.write("**2. Descargar Lote de Tickets (ZIP):**")
                col_d1, col_d2 = st.columns(2)
                fecha_inicio = col_d1.date_input("Fecha Inicio (Desde)", value=datetime.date.today() - datetime.timedelta(days=30))
                fecha_fin = col_d2.date_input("Fecha Fin (Hasta)", value=datetime.date.today())
                if st.button("Generar Archivo ZIP"):
                    with st.spinner("Empaquetando tickets..."):
                        tickets_generados = 0
                        zip_buffer = io.BytesIO()
                        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
                            for fila in filas_ventas_admin:
                                fila_copy = list(fila)
                                while len(fila_copy) < 13:
                                    fila_copy.append("")
                                fecha_dt = parsear_fecha_segura(fila_copy[2])
                                if fecha_dt and fecha_inicio <= fecha_dt <= fecha_fin:
                                    try:
                                        b_folio = normalizar_folio(fila_copy[0])
                                        b_sem, b_fecha, b_cli, b_cant, b_tot, b_prom, _, b_metodo, b_pago_con, b_estado = fila_copy[1:11]
                                        b_prod = fila_copy[11] if fila_copy[11] else "Rol Clásico"
                                        b_vend = fila_copy[12] if fila_copy[12] else ""
                                        b_tot_f = float(str(b_tot).replace("$", "").replace(",", "") or 0)
                                        b_prom_f = float(str(b_prom).replace("$", "").replace(",", "") or 0)
                                        b_pago_f = float(str(b_pago_con).replace("$", "").replace(",", "") or b_tot_f)
                                        b_cant_i = int(float(str(b_cant).replace(",", "") or 1))
                                        pdf_bytes = generar_pdf_ticket(
                                            b_folio, b_sem, b_fecha, b_cli, b_cant_i,
                                            b_tot_f, b_prom_f, b_metodo or "Efectivo",
                                            b_pago_f, max(0.0, b_pago_f - b_tot_f),
                                            b_estado or "ACTIVA", b_prod, atendio=b_vend
                                        )
                                        prefijo = "CANCELADO_" if str(b_estado).upper() == "CANCELADO" else ""
                                        zip_file.writestr(f"{prefijo}ticket_{b_folio}.pdf", pdf_bytes)
                                        tickets_generados += 1
                                    except Exception:
                                        pass
                        if tickets_generados > 0:
                            st.success(f"✅ {tickets_generados} ticket(s) empaquetados.")
                            st.download_button(
                                "📥 DESCARGAR ZIP",
                                data=zip_buffer.getvalue(),
                                file_name=f"Tickets_{fecha_inicio}_al_{fecha_fin}.zip",
                                mime="application/zip",
                                type="primary",
                            )
                        else:
                            st.warning("No se encontraron ventas dentro de ese rango de fechas.")

                st.divider()
                st.write("**3. ⚙️ Ajuste Manual de Stock Base (Deja registro en Ledger con costo $0):**")
                with st.form("ajuste_manual_base"):
                    nuevo_stock_manual = st.number_input(
                        f"Stock real de {PRODUCTO_BASE} (piezas)",
                        min_value=0,
                        step=1,
                        value=int(stock_base_global)
                    )
                    motivo_ajuste = st.text_input("Motivo del ajuste", value="Conteo físico en bodega")
                    if st.form_submit_button("GUARDAR AJUSTE MANUAL", type="primary"):
                        diferencia = int(nuevo_stock_manual) - int(stock_base_global)
                        ajustar_stock_hoja(sheet_inv, PRODUCTO_BASE, diferencia, unidad="pza", categoria="Producto Terminado")
                        registrar_ledger(
                            sheet_gas,
                            f"{PRODUCTO_BASE} ({motivo_ajuste}) [{st.session_state['user_name']}]",
                            0.0,
                            diferencia,
                            "Ajuste Inventario"
                        )
                        st.cache_data.clear()
                        st.success(f"✅ Stock actualizado a {nuevo_stock_manual} pzas.")
                        st.rerun()

            st.divider()

        df_inv = obtener_df("Inventario")
        c_disp, c_compra = st.columns([1.45, 1])
        col_prod_inv = buscar_columna(df_inv, ["Producto"])
        col_cant_inv = buscar_columna(df_inv, ["Cantidad Actual", "Cantidad"])

        with c_disp:
            st.markdown("#### 📊 Stock Actual en Bodega")
            st.dataframe(df_inv, use_container_width=True)

            if not df_inv.empty and col_prod_inv and col_cant_inv:
                df_inv_calc = df_inv.copy()
                df_inv_calc["cant_num"] = limpiar_numero_serie(df_inv_calc[col_cant_inv])
                limites_lotes = []
                for ing, g_nec in RECETA_ROL.items():
                    if g_nec > 0:
                        fila_ing = df_inv_calc[df_inv_calc[col_prod_inv] == ing]
                        if not fila_ing.empty:
                            limites_lotes.append(float(fila_ing["cant_num"].iloc[0]) // g_nec)
                lotes_posibles = int(min(limites_lotes)) if limites_lotes else 0
                st.info(
                    f"💡 **Capacidad de Horneo:** Tienes insumos para **{lotes_posibles} lote(s)** "
                    f"(**{lotes_posibles * RENDIMIENTO_LOTE} roles**)."
                )

        with c_compra:
            st.markdown("#### 🛒 Registrar Compras / Gastos")
            opcion_ingreso = st.radio(
                "Tipo de registro:",
                ["🔄 Sumar a Existente", "➕ Producto / Gasto Nuevo"],
                horizontal=True
            )

            if opcion_ingreso == "🔄 Sumar a Existente":
                lista_productos = df_inv[col_prod_inv].tolist() if (not df_inv.empty and col_prod_inv) else []
                if lista_productos:
                    p_n = st.selectbox("Selecciona de tu bodega:", lista_productos)
                    datos_prod = df_inv[df_inv[col_prod_inv] == p_n].iloc[0]
                    col_cat_inv = buscar_columna(df_inv, ["Categoria"])
                    col_uni_inv = buscar_columna(df_inv, ["Unidad"])
                    cat_n = datos_prod[col_cat_inv] if col_cat_inv else "Insumos"
                    uni_n = datos_prod[col_uni_inv] if col_uni_inv else "g"
                    st.caption(f"Categoría: **{cat_n}** | Unidad: **{uni_n}**")
                else:
                    p_n, cat_n, uni_n = None, "Insumos", "g"
            else:
                p_n = st.text_input("Nombre del Nuevo Producto / Gasto")
                opciones_cat = ["Insumos", "Desechables", "Transporte", "Gastos Varios"]
                if ES_ADMIN:
                    opciones_cat.append("Pago de Deuda")
                cat_n = st.selectbox("Categoría", opciones_cat)
                uni_n = st.text_input("Unidad de medida (g, pza, ml)", value="g")

            costo_n = st.number_input("Costo Total ($)", min_value=0.0, step=10.0)
            cant_n = st.number_input("Cantidad comprada", min_value=0.0, step=10.0)

            if st.button("➕ GUARDAR COMPRA / GASTO", type="primary", use_container_width=True):
                if p_n and str(p_n).strip() != "":
                    nombre_limpio = str(p_n).strip()
                    registrar_ledger(sheet_gas, f"{nombre_limpio} [{st.session_state['user_name']}]", costo_n, cant_n, cat_n)
                    if cat_n != "Pago de Deuda" and cant_n > 0:
                        ajustar_stock_hoja(sheet_inv, nombre_limpio, cant_n, unidad=uni_n, categoria=cat_n)
                    st.cache_data.clear()
                    st.success("✅ Compra/gasto registrado.")
                    st.rerun()
                else:
                    st.warning("Escribe o selecciona un nombre.")

        # --- COCINA Y MERMAS ---
        st.divider()
        coc_h1, coc_h2 = st.columns([8, 1])
        coc_h1.subheader("🔥 Módulo de Cocina y Mermas")
        with coc_h2:
            boton_info(
                "Tipos de Producción y Merma",
                "• Masa cruda (equivalente en roles): Si se echa a perder masa para 12 roles antes de hornear, descuenta automáticamente los ingredientes de la receta de masa sin sumar roles al stock."
            )

        modo_cocina = st.radio(
            "Selecciona una operación:",
            ["Producir Automático", "Producir Personalizado", "Registrar Merma"],
            horizontal=True
        )

        if modo_cocina == "Producir Automático":
            st.write(f"Descuenta la receta base y suma **+{RENDIMIENTO_LOTE} {PRODUCTO_BASE}**.")
            with st.expander("Ver receta base oficial por lote de 12 roles"):
                st.json(RECETA_ROL)

            if st.button(f"🔥 PRODUCIR 1 LOTE (+{RENDIMIENTO_LOTE} ROLES)", type="primary"):
                with st.spinner("Actualizando bodega..."):
                    for ing, cant_r in RECETA_ROL.items():
                        ajustar_stock_hoja(sheet_inv, ing, -cant_r, unidad="g", categoria="Insumos")
                    ajustar_stock_hoja(sheet_inv, PRODUCTO_BASE, RENDIMIENTO_LOTE, unidad="pza", categoria="Producto Terminado")
                    registrar_ledger(
                        sheet_gas,
                        f"Lote {PRODUCTO_BASE} (+{RENDIMIENTO_LOTE} pzas) - {st.session_state['user_name']}",
                        0.0,
                        RENDIMIENTO_LOTE,
                        "Producción"
                    )
                st.cache_data.clear()
                st.success(f"✅ +{RENDIMIENTO_LOTE} roles añadidos al stock.")
                st.rerun()

        elif modo_cocina == "Producir Personalizado":
            with st.form("form_prod_personalizada"):
                cols_cocina = st.columns(3)
                cantidades_usadas = {}
                for i, (ingrediente, gramos_default) in enumerate(RECETA_ROL.items()):
                    with cols_cocina[i % 3]:
                        cantidades_usadas[ingrediente] = st.number_input(
                            f"{ingrediente}",
                            min_value=0.0,
                            value=float(gramos_default),
                            step=5.0,
                            key=f"pers_{ingrediente}"
                        )
                piezas_obtenidas = st.number_input("Roles obtenidos en esta tanda", min_value=1, step=1, value=RENDIMIENTO_LOTE)
                if st.form_submit_button("🛠️ REGISTRAR PRODUCCIÓN PERSONALIZADA", type="primary"):
                    with st.spinner("Actualizando bodega..."):
                        for ing_usado, cant_usada in cantidades_usadas.items():
                            if cant_usada > 0:
                                ajustar_stock_hoja(sheet_inv, ing_usado, -cant_usada, unidad="g", categoria="Insumos")
                        ajustar_stock_hoja(sheet_inv, PRODUCTO_BASE, piezas_obtenidas, unidad="pza", categoria="Producto Terminado")
                        registrar_ledger(
                            sheet_gas,
                            f"Lote Personalizado {PRODUCTO_BASE} (+{piezas_obtenidas} pzas) - {st.session_state['user_name']}",
                            0.0,
                            piezas_obtenidas,
                            "Producción"
                        )
                    st.cache_data.clear()
                    st.success(f"✅ Producción registrada (+{piezas_obtenidas} roles).")
                    st.rerun()

        else:
            tipo_merma = st.radio(
                "¿Qué se mermó?",
                ["🥐 Masa cruda (equivalente en roles)", "🍩 Roles horneados terminados", "🧂 Insumo suelto en bodega"],
                horizontal=True
            )
            with st.form("form_merma"):
                if tipo_merma == "🥐 Masa cruda (equivalente en roles)":
                    roles_equiv = st.number_input("¿Para cuántos roles alcanzaba esa masa?", min_value=1, step=1, value=12)
                    motivo_merma = st.text_input("Motivo detallado de la pérdida", placeholder="Ej. No fermentó la masa / se cayó la charola antes de hornear")
                    if st.form_submit_button("🗑️ REGISTRAR MERMA DE MASA CRUDA", type="primary"):
                        if not motivo_merma.strip():
                            st.error("Escribe el motivo para dejar evidencia en bitácora.")
                        else:
                            factor = float(roles_equiv) / float(RENDIMIENTO_LOTE)
                            for ing_m, cant_m in RECETA_MASA.items():
                                ajustar_stock_hoja(sheet_inv, ing_m, -(cant_m * factor), unidad="g", categoria="Insumos")
                            registrar_ledger(
                                sheet_gas,
                                f"Masa cruda ({roles_equiv} roles) - {motivo_merma.strip()} [{st.session_state['user_name']}]",
                                0.0,
                                roles_equiv,
                                "Merma"
                            )
                            st.cache_data.clear()
                            st.success(f"✅ Merma de masa equivalente a {roles_equiv} roles descontada de insumos.")
                            st.rerun()

                elif tipo_merma == "🍩 Roles horneados terminados":
                    cant_merma = st.number_input("Cantidad de roles terminados perdidos", min_value=1, step=1, value=1)
                    motivo_merma = st.text_input("Motivo de la merma", placeholder="Ej. Se quemaron en horno")
                    if st.form_submit_button("🗑️ REGISTRAR MERMA DE ROLES", type="primary"):
                        if not motivo_merma.strip():
                            st.error("Escribe el motivo para dejar evidencia en bitácora.")
                        else:
                            ajustar_stock_hoja(sheet_inv, PRODUCTO_BASE, -cant_merma, unidad="pza", categoria="Producto Terminado")
                            registrar_ledger(
                                sheet_gas,
                                f"{PRODUCTO_BASE} - {motivo_merma.strip()} [{st.session_state['user_name']}]",
                                0.0,
                                cant_merma,
                                "Merma"
                            )
                            st.cache_data.clear()
                            st.success("✅ Merma descontada y registrada.")
                            st.rerun()

                else:
                    opciones_merma = df_inv[col_prod_inv].tolist() if (not df_inv.empty and col_prod_inv) else list(RECETA_ROL.keys())
                    opciones_merma = [x for x in opciones_merma if x != PRODUCTO_BASE]
                    item_merma = st.selectbox("Insumo con merma:", opciones_merma)
                    cant_merma = st.number_input("Cantidad perdida (g / ml / pza)", min_value=0.1, step=5.0, value=10.0)
                    motivo_merma = st.text_input("Motivo de la merma", placeholder="Ej. Queso crema caducado")
                    if st.form_submit_button("🗑️ REGISTRAR MERMA DE INSUMO", type="primary"):
                        if not motivo_merma.strip():
                            st.error("Escribe el motivo para dejar evidencia en bitácora.")
                        else:
                            ajustar_stock_hoja(sheet_inv, item_merma, -cant_merma, unidad="g", categoria="Insumos")
                            registrar_ledger(
                                sheet_gas,
                                f"{item_merma} - {motivo_merma.strip()} [{st.session_state['user_name']}]",
                                0.0,
                                cant_merma,
                                "Merma"
                            )
                            st.cache_data.clear()
                            st.success("✅ Merma descontada y registrada.")
                            st.rerun()

        # --- HISTORIAL DE MOVIMIENTOS ---
        st.divider()
        st.subheader("🕒 Historial de Movimientos Operativos")
        df_g_hist = obtener_df("Gastos")
        col_cat_gh = buscar_columna(df_g_hist, ["Categoria"])
        if not df_g_hist.empty and col_cat_gh:
            cats_op = ["produccion", "ajuste inventario", "merma", "cortesia"]
            df_movs = df_g_hist[df_g_hist[col_cat_gh].apply(normalizar_texto).isin(cats_op)].copy()
            if not df_movs.empty:
                st.dataframe(df_movs.iloc[::-1].reset_index(drop=True), use_container_width=True)
            else:
                st.info("Aún no hay movimientos de producción, ajustes, cortesías o mermas.")
        else:
            st.info("Aún no hay movimientos registrados.")

        # --- REPORTE PDF DE INVENTARIO ---
        st.divider()
        st.download_button(
            "📥 DESCARGAR REPORTE DE INVENTARIO (PDF)",
            data=generar_pdf_inventario(df_inv),
            file_name="inventario_que_rollo.pdf",
            mime="application/pdf",
            type="primary",
        )


# ==========================================
#   PESTAÑA 4: FINANZAS Y RENTABILIDAD (SOLO ADMIN)
# ==========================================
if ES_ADMIN and tab_finanzas is not None:
    with tab_finanzas:
        # --- PANEL DE CONTROL DE PERMISOS DE COCINA PARA EL EQUIPO ---
        with st.expander("🔐 Panel de Accesos a Inventario y Cocina (Control Admin)", expanded=False):
            st.caption("Habilita o deshabilita qué integrantes pueden ver la pestaña **📦 INVENTARIO Y COCINA**. Tú y Nelly siempre tienen acceso.")
            with st.form("form_permisos_cocina"):
                nuevos_permisos = {}
                for u_nom, info_eq in EQUIPO_QUERROLLO.items():
                    if info_eq["rol"] in ["admin", "produccion"]:
                        st.checkbox(f"✅ {u_nom} (Acceso permanente)", value=True, disabled=True, key=f"perm_fix_{u_nom}")
                    else:
                        actual_si = tiene_acceso_cocina(u_nom)
                        nuevos_permisos[u_nom] = st.checkbox(f"Permitir acceso a Cocina a **{u_nom}**", value=actual_si, key=f"perm_chk_{u_nom}")

                if st.form_submit_button("💾 GUARDAR PERMISOS DEL EQUIPO", type="primary"):
                    if sheet_permisos:
                        vals_p = sheet_permisos.get_all_values()
                        for u_target, habilitado in nuevos_permisos.items():
                            valor_txt = "SI" if habilitado else "NO"
                            encontrado_p = False
                            for r_i, fila_p in enumerate(vals_p[1:], start=2):
                                if fila_p and str(fila_p[0]).strip() == u_target:
                                    sheet_permisos.update_cell(r_i, 2, valor_txt)
                                    sheet_permisos.update_cell(r_i, 3, st.session_state["user_name"])
                                    encontrado_p = True
                                    break
                            if not encontrado_p:
                                sheet_permisos.append_row([u_target, valor_txt, st.session_state["user_name"]])
                        st.cache_data.clear()
                        st.success("✅ Permisos de Cocina actualizados.")
                        st.rerun()

        f_h1, f_h2 = st.columns([8, 1])
        f_h1.subheader("📊 Panel Financiero y Rentabilidad")
        with f_h2:
            boton_info(
                "Cómo se calculan tus Finanzas",
                "• Ingresos Cobrados: Suma todas las ventas que NO están canceladas ni apartadas.\n"
                "• Por Cobrar: Suma los pedidos con estado APARTADO.\n"
                "• Gastos Reales: Solo cuenta filas en 'Gastos' con Costo > $0 (ignora mermas, cortesías y producción de $0)."
            )

        df_v = obtener_df("Ventas")
        df_g = obtener_df("Gastos")

        col_v_estado = buscar_columna(df_v, ["Estado"])
        col_v_total = buscar_columna(df_v, ["Total"])
        col_v_cant = buscar_columna(df_v, ["Cantidad", "Cant"])
        col_v_fecha = buscar_columna(df_v, ["Fecha"])
        col_v_prod = buscar_columna(df_v, ["Producto", "Sabor"])
        col_v_cli = buscar_columna(df_v, ["Cliente"])
        col_v_folio = buscar_columna(df_v, ["Folio"])
        col_v_mp = None
        if not df_v.empty:
            for c in df_v.columns:
                nc = normalizar_texto(c)
                if "pago" in nc and "con" not in nc:
                    col_v_mp = c
                    break

        col_g_costo = buscar_columna(df_g, ["Costo Total", "Costo"])
        col_g_cat = buscar_columna(df_g, ["Categoria"])
        col_g_prod = buscar_columna(df_g, ["Producto"])
        col_g_cant = buscar_columna(df_g, ["Cantidad"])
        col_g_fecha = buscar_columna(df_g, ["Fecha"])

        # --- META DE 100 ROLES PARA EL STAND ---
        roles_acumulados_meta = 0
        if not df_v.empty and col_v_cant:
            df_meta = df_v.copy()
            df_meta["Cant_num"] = limpiar_numero_serie(df_meta[col_v_cant])
            if col_v_estado:
                est_m = df_meta[col_v_estado].apply(normalizar_texto)
                df_meta = df_meta[~est_m.isin(["cancelado", "apartado"])]
            roles_acumulados_meta = int(df_meta["Cant_num"].sum())

        pct_meta = min(1.0, roles_acumulados_meta / float(META_ROLES_STAND))
        st.markdown(f"#### 🎯 Meta del Proyecto: {roles_acumulados_meta} / {META_ROLES_STAND} Roles Vendidos (Financiamiento del Stand ${PRESUPUESTO_STAND:,.0f})")
        st.progress(pct_meta, text=f"Avance de la Meta de 100 Roles: {int(pct_meta * 100)}%")

        st.divider()
        periodo = st.radio(
            "🗓️ Filtrar análisis por periodo:",
            ["Todo el historial", "Hoy", "Últimos 7 días", "Este mes"],
            horizontal=True
        )

        hoy = datetime.date.today()

        def filtrar_por_fecha(df, col_f):
            if df.empty or not col_f or periodo == "Todo el historial":
                return df
            fechas_date = df[col_f].apply(parsear_fecha_segura)
            if periodo == "Hoy":
                return df[fechas_date == hoy]
            elif periodo == "Últimos 7 días":
                return df[fechas_date.apply(lambda d: d is not None and d >= (hoy - datetime.timedelta(days=7)))]
            elif periodo == "Este mes":
                return df[fechas_date.apply(lambda d: d is not None and d.month == hoy.month and d.year == hoy.year)]
            return df

        df_v_filt = filtrar_por_fecha(df_v, col_v_fecha)
        df_g_filt = filtrar_por_fecha(df_g, col_g_fecha)

        ingresos_totales = 0.0
        monto_apartado = 0.0
        unidades_vendidas_total = 0.0
        ticket_promedio = 0.0
        df_v_activas = pd.DataFrame()
        df_v_apartados = pd.DataFrame()

        if not df_v_filt.empty and col_v_total:
            df_v_work = df_v_filt.copy()
            df_v_work["Total_num"] = limpiar_numero_serie(df_v_work[col_v_total])
            df_v_work["Cant_num"] = limpiar_numero_serie(df_v_work[col_v_cant]) if col_v_cant else 0.0

            if col_v_estado:
                est_norm = df_v_work[col_v_estado].apply(normalizar_texto)
                df_v_activas = df_v_work[~est_norm.isin(["cancelado", "apartado"])].copy()
                df_v_apartados = df_v_work[est_norm == "apartado"].copy()
            else:
                df_v_activas = df_v_work.copy()

            ingresos_totales = float(df_v_activas["Total_num"].sum())
            unidades_vendidas_total = float(df_v_activas["Cant_num"].sum())
            if len(df_v_activas) > 0:
                ticket_promedio = ingresos_totales / len(df_v_activas)
            if not df_v_apartados.empty:
                monto_apartado = float(df_v_apartados["Total_num"].sum())

        df_g_reales = pd.DataFrame()
        gastos_totales = 0.0
        piezas_mermadas = 0.0
        ingreso_perdido_merma = 0.0

        if not df_g_filt.empty and col_g_costo:
            df_g_work = df_g_filt.copy()
            df_g_work["Costo_num"] = limpiar_numero_serie(df_g_work[col_g_costo])
            df_g_reales = df_g_work[df_g_work["Costo_num"] > 0].copy()
            gastos_totales = float(df_g_reales["Costo_num"].sum())

            if col_g_cat and col_g_prod and col_g_cant:
                cat_all_norm = df_g_work[col_g_cat].apply(normalizar_texto)
                df_m = df_g_work[
                    (cat_all_norm == "merma") &
                    (df_g_work[col_g_prod].astype(str).str.contains("Rol|Masa", case=False, na=False))
                ].copy()
                if not df_m.empty:
                    piezas_mermadas = float(limpiar_numero_serie(df_m[col_g_cant]).sum())
                    ingreso_perdido_merma = piezas_mermadas * PRECIO_PIEZA_DEFAULT

        utilidad_bruta = ingresos_totales - gastos_totales

        # --- KPIs EN 2 FILAS DE 3 COLUMNAS (NUNCA SE RECORTAN CON "...") ---
        r1_c1, r1_c2, r1_c3 = st.columns(3)
        r1_c1.metric("💰 Ingresos Cobrados", f"${ingresos_totales:,.2f}")
        r1_c2.metric("💸 Gastos Reales", f"${gastos_totales:,.2f}")
        r1_c3.metric("📈 Utilidad Bruta", f"${utilidad_bruta:,.2f}")

        r2_c1, r2_c2, r2_c3 = st.columns(3)
        r2_c1.metric("⏳ Por Cobrar (Apartados)", f"${monto_apartado:,.2f}")
        r2_c2.metric("🧾 Ticket Promedio", f"${ticket_promedio:,.2f}")
        r2_c3.metric("🥐 Roles Vendidos", f"{int(unidades_vendidas_total)} pzas")

        desglose_mp_lista = []
        if not df_v_activas.empty and col_v_mp:
            caja_mp_tmp = df_v_activas.groupby(col_v_mp, as_index=False)["Total_num"].sum()
            desglose_mp_lista = [(r[col_v_mp], float(r["Total_num"])) for _, r in caja_mp_tmp.iterrows()]

        top_sabores_lista = []
        if not df_v_activas.empty and col_v_prod:
            top_tmp = df_v_activas.groupby(col_v_prod, as_index=False)["Cant_num"].sum().sort_values("Cant_num", ascending=False)
            top_sabores_lista = [(r[col_v_prod], float(r["Cant_num"])) for _, r in top_tmp.iterrows()]

        st.markdown("")
        rep_c1, rep_c2 = st.columns(2)
        pdf_finanzas_bytes = generar_pdf_finanzas(
            periodo, ingresos_totales, gastos_totales, utilidad_bruta,
            monto_apartado, ticket_promedio, unidades_vendidas_total,
            piezas_mermadas, ingreso_perdido_merma,
            desglose_mp_lista, top_sabores_lista
        )
        rep_c1.download_button(
            label=f"📥 DESCARGAR REPORTE FINANCIERO ({periodo}) — PDF",
            data=pdf_finanzas_bytes,
            file_name=f"reporte_finanzas_{normalizar_texto(periodo).replace(' ', '_')}.pdf",
            mime="application/pdf",
            type="primary",
            use_container_width=True,
        )
        csv_ventas = df_v_filt.to_csv(index=False).encode("utf-8-sig") if not df_v_filt.empty else b""
        rep_c2.download_button(
            label=f"📊 EXPORTAR VENTAS ({periodo}) — CSV",
            data=csv_ventas,
            file_name=f"ventas_{normalizar_texto(periodo).replace(' ', '_')}.csv",
            mime="text/csv",
            use_container_width=True,
            disabled=df_v_filt.empty,
        )

        if piezas_mermadas > 0:
            st.warning(
                f"📉 Merma registrada en el periodo: **{int(piezas_mermadas)} rol(es)/equiv.** "
                f"(equivale a **${ingreso_perdido_merma:,.2f}** dejados de percibir a ${PRECIO_PIEZA_DEFAULT:.0f} c/u)."
            )

        # --- CORTE DE CAJA POR MÉTODO DE PAGO ---
        st.divider()
        st.markdown("#### 💵 Desglose de Caja (Efectivo vs Transferencia vs Tarjeta)")
        if desglose_mp_lista:
            cols_mp = st.columns(len(desglose_mp_lista))
            for idx, (mp_nom, mp_val) in enumerate(desglose_mp_lista):
                cols_mp[idx].metric(f"💳 {mp_nom}", f"${mp_val:,.2f}")
        else:
            st.info("Aún no hay ventas cobradas en este periodo.")

        # --- APARTADOS PENDIENTES DE COBRO ---
        if not df_v_apartados.empty:
            st.divider()
            st.markdown("#### 📌 Pedidos Apartados Pendientes de Cobro")
            cols_mostrar = [c for c in [col_v_folio, col_v_fecha, col_v_cli, col_v_prod, col_v_cant, col_v_total] if c]
            st.dataframe(df_v_apartados[cols_mostrar], use_container_width=True)

            if col_v_folio and sheet_v:
                c_cob1, c_cob2 = st.columns([2, 1])
                folio_a_cobrar = c_cob1.selectbox("Selecciona un folio apartado para marcar como PAGADO:", df_v_apartados[col_v_folio].tolist())
                if c_cob2.button("✅ COBRAR APARTADO", type="primary", use_container_width=True):
                    todas_filas = obtener_ventas_historial()
                    obj_c = normalizar_folio(folio_a_cobrar)
                    for idx_f, fila_f in enumerate(todas_filas[1:], start=2):
                        if fila_f and normalizar_folio(fila_f[0]) == obj_c:
                            tot_f = float(str(fila_f[5]).replace("$", "").replace(",", "")) if len(fila_f) > 5 and fila_f[5] else 0.0
                            sheet_v.update_cell(idx_f, 10, tot_f)
                            sheet_v.update_cell(idx_f, 11, "ACTIVA")
                            st.cache_data.clear()
                            st.success(f"✅ Folio #{obj_c} marcado como PAGADO.")
                            st.rerun()

        # --- SIMULADOR DE RENTABILIDAD ---
        st.divider()
        sim_h1, sim_h2 = st.columns([8, 1])
        sim_h1.markdown("#### 🧮 Simulador de Rentabilidad por Costo Unitario")
        with sim_h2:
            boton_info(
                "Simulador de Margen (Costeo Real Qué Rollo)",
                "Según tu costeo oficial: receta base ($11.26) + empaque caja y sticker ($6.97) = $18.23 base, y con toppings el promedio es $21.23 por rol."
            )

        costo_unit_est = st.number_input(
            "Costo unitario estimado de producir 1 rol ($)",
            min_value=0.0,
            step=1.0,
            value=COSTO_PROMEDIO_ROL
        )
        cogs_estimado = unidades_vendidas_total * costo_unit_est
        ganancia_neta_est = ingresos_totales - cogs_estimado
        margen_pct = (ganancia_neta_est / ingresos_totales * 100) if ingresos_totales > 0 else 0.0

        s1, s2, s3 = st.columns(3)
        s1.metric("🏭 Costo Estimado (COGS)", f"${cogs_estimado:,.2f}")
        s2.metric("💎 Ganancia Neta Est.", f"${ganancia_neta_est:,.2f}")
        s3.metric("📊 Margen Neto", f"{margen_pct:.1f}%")

        # --- GRÁFICAS ---
        st.divider()
        st.markdown("#### 📈 Gráficas de Desempeño")
        g_col1, g_col2 = st.columns(2)

        with g_col1:
            st.markdown("**Ventas por Día ($)**")
            if not df_v_activas.empty and col_v_fecha:
                df_dias = df_v_activas.copy()
                df_dias["Dia"] = df_dias[col_v_fecha].astype(str).str.split(" ").str[0]
                ventas_dia = df_dias.groupby("Dia", as_index=False)["Total_num"].sum()
                st.line_chart(data=ventas_dia, x="Dia", y="Total_num", color=HEX_CANELA)
            else:
                st.info("Sin ventas cobradas para graficar por día.")

        with g_col2:
            st.markdown("**Top Sabores / Combos (Unidades)**")
            if not df_v_activas.empty and col_v_prod:
                unid_prod = df_v_activas.groupby(col_v_prod, as_index=False)["Cant_num"].sum().sort_values("Cant_num", ascending=False)
                st.bar_chart(data=unid_prod, x=col_v_prod, y="Cant_num", color=HEX_ROSA)
            else:
                st.info("Sin datos de productos vendidos.")

        g_col3, g_col4 = st.columns(2)
        with g_col3:
            st.markdown("**Ingresos por Método de Pago ($)**")
            if not df_v_activas.empty and col_v_mp:
                caja_mp = df_v_activas.groupby(col_v_mp, as_index=False)["Total_num"].sum()
                st.bar_chart(data=caja_mp, x=col_v_mp, y="Total_num", color=HEX_CANELA)
            else:
                st.info("Sin datos de métodos de pago.")

        with g_col4:
            st.markdown("**Gastos por Categoría (Solo Costo > $0)**")
            if not df_g_reales.empty and col_g_cat:
                fuga_cat = df_g_reales.groupby(col_g_cat, as_index=False)["Costo_num"].sum()
                st.bar_chart(data=fuga_cat, x=col_g_cat, y="Costo_num", color=HEX_CAFE)
            else:
                st.info("Sin gastos con costo mayor a $0 en este periodo.")

        # --- AUDITORÍA DE MERMAS Y CORTESÍAS ---
        st.divider()
        st.markdown("#### 🔍 Auditoría de Mermas y Cortesías")
        if not df_g.empty and col_g_cat:
            df_aud_mc = df_g[df_g[col_g_cat].apply(normalizar_texto).isin(["merma", "cortesia"])].copy()
            if not df_aud_mc.empty:
                st.dataframe(df_aud_mc.iloc[::-1].reset_index(drop=True), use_container_width=True)
            else:
                st.info("No hay mermas ni cortesías registradas todavía.")

        # --- CONTROL DE DEUDA ---
        st.divider()
        st.markdown("#### 🏦 Control de Deuda / Recuperación de Inversión")
        try:
            df_deudas = obtener_df("Deudas")
            if not df_deudas.empty:
                fila_deuda = df_deudas.iloc[0]
                col_ac = buscar_columna(df_deudas, ["Acreedor"])
                col_mo = buscar_columna(df_deudas, ["Monto Original"])
                col_ab = buscar_columna(df_deudas, ["Abonos Pagados"])
                col_sa = buscar_columna(df_deudas, ["Saldo Pendiente"])

                acreedor = str(fila_deuda[col_ac]) if col_ac else "Inversión Inicial"
                monto_orig = float(str(fila_deuda[col_mo]).replace("$", "").replace(",", "") or 0) if col_mo else 0.0
                abonos = float(str(fila_deuda[col_ab]).replace("$", "").replace(",", "") or 0) if col_ab else 0.0
                saldo = float(str(fila_deuda[col_sa]).replace("$", "").replace(",", "") or 0) if col_sa else max(0.0, monto_orig - abonos)

                d1, d2, d3 = st.columns(3)
                d1.metric("Monto Original", f"${monto_orig:,.2f}")
                d2.metric("Abonos Pagados", f"${abonos:,.2f}")
                d3.metric("Saldo Pendiente", f"${saldo:,.2f}")

                progreso = min(1.0, max(0.0, abonos / monto_orig)) if monto_orig > 0 else 1.0
                st.progress(progreso, text=f"Recuperación / Pago: {int(progreso * 100)}%")

                if saldo > 0 and sheet_deudas is not None:
                    with st.expander("💸 Registrar abono"):
                        with st.form("form_abono_roles"):
                            abono_monto = st.number_input("Cantidad a abonar ($)", min_value=1.0, max_value=float(saldo), step=50.0)
                            if st.form_submit_button("Registrar Abono", type="primary"):
                                nuevo_abono = abonos + float(abono_monto)
                                nuevo_saldo = max(0.0, saldo - float(abono_monto))
                                sheet_deudas.update_cell(2, 3, round(nuevo_abono, 2))
                                sheet_deudas.update_cell(2, 4, round(nuevo_saldo, 2))
                                registrar_ledger(sheet_gas, f"Abono a {acreedor}", abono_monto, 1, "Pago de Deuda")
                                st.cache_data.clear()
                                st.success(f"✅ Abono de ${abono_monto:,.2f} registrado.")
                                st.rerun()
                elif saldo <= 0 and monto_orig > 0:
                    st.success("🎉 ¡Inversión / deuda liquidada al 100%!")
            else:
                st.info("Agrega una fila en la pestaña 'Deudas' de Google Sheets para controlar tu inversión inicial.")
        except Exception as e:
            st.info(f"Revisa la pestaña 'Deudas' en tu Google Sheet: {e}")

        with st.expander("🔍 Ver tabla cruda de Ventas y Gastos (para auditoría rápida)"):
            st.write("**Últimas ventas registradas:**")
            st.dataframe(df_v.tail(10) if not df_v.empty else pd.DataFrame(), use_container_width=True)
            st.write("**Últimos gastos registrados:**")
            st.dataframe(df_g.tail(10) if not df_g.empty else pd.DataFrame(), use_container_width=True)
