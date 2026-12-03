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
from oauth2client.service_account import ServiceAccountCredentials
from fpdf import FPDF
from fpdf.enums import XPos, YPos

# --- 1. CONFIGURACIÓN DE PÁGINA (Debe ir siempre primero) ---
st.set_page_config(
    page_title="Qué Rollo POS | Roles de Canela",
    page_icon="🥐",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ==========================================
#          CONSTANTES Y PALETA DE MARCA
# ==========================================
NOMBRE_SHEET = os.getenv("SHEET_NAME", "Ventas_RolesCanela")
PRODUCTO_BASE = "Rol de Canela Base"
RENDIMIENTO_LOTE = 12
PRECIO_PIEZA_DEFAULT = 55.0

HEX_CREMA = "#F4E7D6"
HEX_CANELA = "#EB6B2F"
HEX_ROSA = "#E25A9C"
HEX_ROSA_CLARO = "#F7C7E8"
HEX_LILA = "#D4B5F6"
HEX_CAFE = "#2D1B14"

COLOR_CANELA = (235, 107, 47)
COLOR_CREMA = (244, 231, 214)
COLOR_ROSA = (226, 90, 156)
COLOR_CAFE_OSCURO = (45, 27, 20)
COLOR_BLANCO = (255, 255, 255)

RECETA_ROL = {
    "Harina de trigo": 600.0,
    "Azúcar": 120.0,
    "Mantequilla": 140.0,
    "Canela molida": 35.0,
    "Queso crema": 220.0,
    "Leche": 240.0,
    "Levadura": 12.0,
    "Sal": 8.0,
}

SABORES_MENU = [
    "Rol Clásico",
    "Rol Nutella",
    "Rol Ferrero",
    "Rol Oreo",
    "Rol Dulce de Leche",
    "Rol Queso Crema",
    "Rol Frutos Rojos",
]


# ==========================================
#      UTILIDADES VISUALES Y DE LOGO
# ==========================================
def encontrar_logo():
    for nombre in ["logo.jpg", "logo.png", "logo.jpeg"]:
        if os.path.exists(nombre):
            return nombre
    return None


@st.cache_data
def logo_base64():
    ruta = encontrar_logo()
    if not ruta:
        return None
    ext = ruta.split(".")[-1].lower()
    mime = "image/png" if ext == "png" else "image/jpeg"
    with open(ruta, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("utf-8")
    return f"data:{mime};base64,{b64}"


def inyectar_estilo_querollo():
    st.markdown(
        f"""
        <style>
        /* Fondo general */
        .stApp {{
            background-color: {HEX_CREMA};
            color: {HEX_CAFE};
        }}

        /* Barra lateral */
        section[data-testid="stSidebar"] {{
            background-color: {HEX_ROSA_CLARO};
            border-right: 3px solid {HEX_CAFE};
        }}

        /* Títulos */
        h1, h2, h3, h4 {{
            color: {HEX_CAFE} !important;
            font-weight: 800 !important;
        }}

        /* Tarjetas de métricas estilo neo-brutalista */
        div[data-testid="stMetric"] {{
            background-color: #FFFFFF;
            border: 3px solid {HEX_CAFE};
            border-radius: 14px;
            padding: 14px 18px;
            box-shadow: 5px 5px 0px {HEX_CAFE};
        }}
        div[data-testid="stMetricLabel"] {{
            color: {HEX_CAFE};
            font-weight: 700;
        }}
        div[data-testid="stMetricValue"] {{
            color: {HEX_CANELA};
            font-weight: 900;
        }}

        /* Botones principales */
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

        /* Botones secundarios y popovers */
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

        /* Pestañas (Tabs) */
        button[data-baseweb="tab"] {{
            background-color: #FFFFFF !important;
            color: {HEX_CAFE} !important;
            border: 2px solid {HEX_CAFE} !important;
            border-radius: 10px 10px 0 0 !important;
            margin-right: 6px !important;
            padding: 8px 18px !important;
            font-weight: 800 !important;
        }}
        button[data-baseweb="tab"][aria-selected="true"] {{
            background-color: {HEX_CANELA} !important;
            color: #FFFFFF !important;
            box-shadow: 3px -2px 0px {HEX_CAFE} !important;
        }}

        /* Contenedores y formularios */
        div[data-testid="stForm"] {{
            background-color: #FFFFFF;
            border: 3px solid {HEX_CAFE};
            border-radius: 16px;
            padding: 18px;
            box-shadow: 6px 6px 0px {HEX_CAFE};
        }}

        /* Expanders */
        details[data-testid="stExpander"] {{
            background-color: #FFFFFF;
            border: 2px solid {HEX_CAFE};
            border-radius: 12px;
            box-shadow: 4px 4px 0px {HEX_CAFE};
        }}

        /* Banner principal */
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

        /* Tarjeta de cobro destacada */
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
        .qr-badge {{
            display: inline-block;
            padding: 5px 12px;
            border: 2px solid {HEX_CAFE};
            border-radius: 999px;
            font-weight: 800;
            font-size: 0.85rem;
            box-shadow: 2px 2px 0px {HEX_CAFE};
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
                <p class="qr-banner-sub">Roles de Canela Artesanales • Punto de Venta, Bodega y Finanzas</p>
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
#          SISTEMA DE LOGIN
# ==========================================
def obtener_password(clave_secreto, valor_default):
    try:
        if clave_secreto in st.secrets:
            return str(st.secrets[clave_secreto])
    except Exception:
        pass
    return valor_default


PASS_EMPLEADO = obtener_password("pass_empleado", "1234")
PASS_ADMIN = obtener_password("pass_admin", "juan2026")

if "role" not in st.session_state:
    st.session_state["role"] = None

if st.session_state["role"] is None:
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
            "<p style='text-align: center; font-weight:700;'>Inicia sesión para comenzar a cobrar</p>",
            unsafe_allow_html=True,
        )
        with st.form("login_form"):
            usuario = st.selectbox("Tipo de Usuario", ["Empleado", "Administrador"])
            password = st.text_input("Contraseña", type="password")
            submit = st.form_submit_button("Entrar al Sistema", type="primary", use_container_width=True)

            if submit:
                if usuario == "Empleado" and password == PASS_EMPLEADO:
                    st.session_state["role"] = "empleado"
                    st.rerun()
                elif usuario == "Administrador" and password == PASS_ADMIN:
                    st.session_state["role"] = "admin"
                    st.rerun()
                else:
                    st.error("❌ Contraseña incorrecta")
    st.stop()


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

        return doc, sheet_inv, sheet_v, sheet_gas, sheet_deudas
    except Exception as e:
        st.error(f"❌ Error de conexión a Google Sheets ({NOMBRE_SHEET}): {e}")
        return None, None, None, None, None


@st.cache_data(ttl=60)
def obtener_stock_base():
    _, sheet_inv, _, _, _ = obtener_recursos()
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
    _, _, sheet_v, _, _ = obtener_recursos()
    if sheet_v:
        try:
            return sheet_v.get_all_values()
        except Exception:
            return []
    return []


@st.cache_data(ttl=60)
def obtener_df(hoja):
    _, sheet_inv, sheet_v, sheet_gas, sheet_deudas = obtener_recursos()
    hojas_dict = {
        "Inventario": sheet_inv,
        "Ventas": sheet_v,
        "Gastos": sheet_gas,
        "Deudas": sheet_deudas,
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


def normalizar_texto(texto):
    s = str(texto).strip().lower()
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return s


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


# ==========================================
#   3. DISEÑO DEL TICKET PDF (BLINDADO)
# ==========================================
def texto_pdf_seguro(texto):
    if texto is None:
        return ""
    reemplazos = {
        "—": "-",
        "–": "-",
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
        "…": "...",
    }
    s = str(texto)
    for k, v in reemplazos.items():
        s = s.replace(k, v)
    return s.encode("latin-1", errors="ignore").decode("latin-1")


class TicketRolesCanela(FPDF):
    def header(self):
        self.set_fill_color(*COLOR_CANELA)
        self.rect(0, 10, 210, 30, "F")
        ruta_logo = encontrar_logo()
        if ruta_logo:
            try:
                self.image(ruta_logo, x=160, y=12, w=38)
            except Exception:
                pass
        self.set_y(14)
        self.set_text_color(*COLOR_BLANCO)
        self.set_font("helvetica", "B", 26)
        self.cell(
            145, 14, texto_pdf_seguro("QUÉ ROLLO"), border=0,
            new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="L"
        )
        self.set_font("helvetica", "B", 10)
        self.cell(
            145, 6, texto_pdf_seguro("ROLES DE CANELA & MÁS - HECHOS CON AMOR"), border=0,
            new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="L"
        )
        self.ln(10)


def generar_pdf_ticket(
    folio, semana, fecha, cliente, cantidad, total, promedio,
    metodo_pago, pago_con, cambio, estado, producto="Rol Clásico"
):
    pdf = TicketRolesCanela()
    pdf.add_page()

    if estado == "CANCELADO":
        x_orig, y_orig = pdf.get_x(), pdf.get_y()
        pdf.set_font("helvetica", "B", 50)
        pdf.set_text_color(230, 230, 230)
        pdf.set_y(120)
        pdf.cell(0, 0, "CANCELADO", align="C")
        pdf.set_xy(x_orig, y_orig)
    elif estado == "APARTADO":
        x_orig, y_orig = pdf.get_x(), pdf.get_y()
        pdf.set_font("helvetica", "B", 42)
        pdf.set_text_color(245, 225, 210)
        pdf.set_y(120)
        pdf.cell(0, 0, "APARTADO / POR COBRAR", align="C")
        pdf.set_xy(x_orig, y_orig)

    pdf.set_font("helvetica", "B", 12)
    pdf.set_text_color(0, 0, 0)
    pdf.cell(100, 10, "FOLIO: ", border=0, new_x=XPos.RIGHT, new_y=YPos.TOP)
    pdf.set_text_color(*COLOR_CANELA)
    pdf.cell(30, 10, texto_pdf_seguro(f"#{folio}"), border=0, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    pdf.set_text_color(0, 0, 0)
    pdf.cell(0, 8, texto_pdf_seguro(f"FECHA: {fecha}"), border=0, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.cell(0, 8, texto_pdf_seguro(f"PERIODO: {semana}"), border=0, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.cell(0, 8, texto_pdf_seguro(f"ESTADO: {estado}"), border=0, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    pdf.set_draw_color(*COLOR_ROSA)
    pdf.set_line_width(0.8)
    pdf.line(10, pdf.get_y() + 2, 200, pdf.get_y() + 2)
    pdf.ln(8)

    nombre_cli = texto_pdf_seguro(cliente.strip().upper() if cliente and cliente.strip() else "MOSTRADOR")
    pdf.set_font("helvetica", "B", 14)
    pdf.cell(0, 10, f"CLIENTE: {nombre_cli}", border=0, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(5)

    pdf.set_fill_color(*COLOR_CANELA)
    pdf.set_text_color(*COLOR_BLANCO)
    pdf.set_font("helvetica", "B", 11)
    pdf.set_line_width(0.3)
    pdf.set_draw_color(200, 200, 200)

    pdf.cell(100, 12, texto_pdf_seguro(" DESCRIPCIÓN"), 1, new_x=XPos.RIGHT, new_y=YPos.TOP, align="L", fill=True)
    pdf.cell(30, 12, " CANT.", 1, new_x=XPos.RIGHT, new_y=YPos.TOP, align="C", fill=True)
    pdf.cell(50, 12, " TOTAL", 1, new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C", fill=True)

    pdf.set_text_color(0, 0, 0)
    pdf.set_font("helvetica", "", 11)
    pdf.cell(100, 12, texto_pdf_seguro(f" {cantidad}x {producto}"), 1, new_x=XPos.RIGHT, new_y=YPos.TOP)
    pdf.cell(30, 12, f"{cantidad}", 1, new_x=XPos.RIGHT, new_y=YPos.TOP, align="C")
    pdf.set_text_color(*COLOR_CANELA)
    pdf.set_font("helvetica", "B", 11)
    pdf.cell(50, 12, f"$ {total:,.2f}", 1, new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C")
    pdf.ln(5)

    pdf.set_font("helvetica", "B", 12)
    pdf.set_text_color(0, 0, 0)
    pdf.cell(145, 10, "PRECIO UNITARIO PROMEDIO:", 0, new_x=XPos.RIGHT, new_y=YPos.TOP, align="R")
    pdf.set_text_color(*COLOR_CANELA)
    pdf.cell(35, 10, f"$ {promedio:,.2f}", 0, new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C")

    pdf.set_text_color(*COLOR_BLANCO)
    pdf.set_font("helvetica", "B", 16)
    pdf.set_fill_color(*COLOR_CANELA)
    pdf.cell(145, 15, "TOTAL NETO A COBRAR:", 1, new_x=XPos.RIGHT, new_y=YPos.TOP, align="R", fill=True)
    pdf.set_fill_color(*COLOR_ROSA)
    pdf.set_text_color(*COLOR_BLANCO)
    pdf.cell(35, 15, f"$ {total:,.2f}", 1, new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C", fill=True)
    pdf.ln(8)

    pdf.set_font("helvetica", "", 10)
    pdf.set_text_color(100, 100, 100)
    pdf.cell(180, 6, texto_pdf_seguro(f"MÉTODO DE PAGO: {metodo_pago.upper()}"), 0, new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="R")
    if metodo_pago == "Efectivo" and estado != "APARTADO":
        pdf.cell(
            180, 6, f"PAGO CON: ${pago_con:,.2f}   |   CAMBIO: ${cambio:,.2f}",
            0, new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="R"
        )

    pdf.ln(6)
    pdf.set_font("helvetica", "B", 11)
    pdf.set_text_color(*COLOR_ROSA)
    pdf.cell(0, 8, texto_pdf_seguro("¡GRACIAS POR TU COMPRA!"), 0, new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C")

    return bytes(pdf.output())


# ==========================================
#   4. SIDEBAR, BANNER Y PESTAÑAS
# ==========================================
doc, sheet_inv, sheet_v, sheet_gas, sheet_deudas = obtener_recursos()
stock_base_global = obtener_stock_base()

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
    st.markdown(f"### 👤 {st.session_state['role'].capitalize()}")
    st.caption(f"Base conectada: **{NOMBRE_SHEET}**")
    st.metric("🥐 Roles en Stock", stock_base_global)

    if st.button("🔄 Actualizar datos", use_container_width=True, help="Limpia la memoria caché y trae los datos más recientes de Google Sheets."):
        st.cache_data.clear()
        st.rerun()

    if st.button("🚪 Cerrar Sesión", use_container_width=True):
        st.session_state["role"] = None
        st.session_state.pop("ultimo_ticket", None)
        st.rerun()

render_banner()

nombres_tabs = ["💰 PUNTO DE VENTA", "📦 INVENTARIO Y COCINA"]
if st.session_state["role"] == "admin":
    nombres_tabs.append("📊 FINANZAS Y RENTABILIDAD")

tabs = st.tabs(nombres_tabs)
tab_ventas = tabs[0]
tab_cocina = tabs[1]
if st.session_state["role"] == "admin":
    tab_finanzas = tabs[2]


# ==========================================
#          PESTAÑA 1: PUNTO DE VENTA
# ==========================================
with tab_ventas:
    h_col1, h_col2 = st.columns([8, 1])
    h_col1.subheader("💰 Cobrar y Registrar Pedido")
    with h_col2:
        boton_info(
            "¿Cómo funciona el Punto de Venta?",
            "• ACTIVA: Venta cobrada al momento (suma a tu caja).\n"
            "• APARTADO: Descuenta del stock pero queda 'Por Cobrar' hasta que recibas el pago.\n"
            "• Caja 6 Roles: Descuenta 6 piezas automáticamente del stock base."
        )

    # Semáforo visual de stock
    if stock_base_global == 0:
        color_sem, txt_sem = "#FFADAD", "🔴 SIN STOCK — Hornea un lote en Cocina antes de cobrar"
    elif stock_base_global <= 6:
        color_sem, txt_sem = "#FFD6A5", f"🟠 STOCK BAJO — Solo quedan {stock_base_global} roles disponibles"
    else:
        color_sem, txt_sem = "#CAFFBF", f"🟢 STOCK LISTO — {stock_base_global} roles disponibles para venta"

    st.markdown(
        f"<div class='qr-badge' style='background:{color_sem}; margin-bottom:14px;'>{txt_sem}</div>",
        unsafe_allow_html=True,
    )

    # Ticket recién generado (persiste tras rerun)
    if st.session_state.get("ultimo_ticket"):
        tk = st.session_state["ultimo_ticket"]
        st.success(tk["msg"])
        c_dl1, c_dl2 = st.columns([2, 1])
        c_dl1.download_button(
            label=f"📥 DESCARGAR TICKET #{tk['folio']} (PDF)",
            data=tk["pdf"],
            file_name=f"ticket_{tk['folio']}.pdf",
            mime="application/pdf",
            type="primary",
            use_container_width=True,
        )
        if c_dl2.button("✖️ Ocultar aviso", use_container_width=True):
            st.session_state.pop("ultimo_ticket", None)
            st.rerun()

    col_izq, col_der = st.columns([1.2, 1])
    with col_izq:
        cliente_input = st.text_input(
            "👤 Nombre del Cliente",
            placeholder="Ej. Andrea (Salón 4) o Mostrador",
            help="Si lo dejas vacío se guardará como Mostrador."
        )
        producto_seleccionado = st.selectbox(
            "🥐 Sabor / Presentación",
            SABORES_MENU + ["Caja 6 Roles (Promo)"],
            help="Elige el sabor del rol o la caja promocional de 6 piezas."
        )
        c_cant, c_prec = st.columns(2)
        cantidad_input = c_cant.number_input("Cantidad", min_value=1, step=1, value=1)
        precio_unitario_input = c_prec.number_input(
            "Precio por pieza ($)",
            min_value=0.0,
            step=5.0,
            value=PRECIO_PIEZA_DEFAULT,
            help="Precio estándar: $55.00 por rol."
        )

        c_mp, c_est = st.columns(2)
        metodo_pago = c_mp.selectbox(
            "💳 Método de Pago",
            ["Efectivo", "Transferencia", "Tarjeta de crédito/débito"]
        )
        estado_pedido = c_est.selectbox(
            "📌 Estado del Pedido",
            ["ACTIVA", "APARTADO"],
            help="ACTIVA = ya pagado. APARTADO = reservado, pendiente de pago."
        )

    unidades_a_descontar = cantidad_input * 6 if producto_seleccionado == "Caja 6 Roles (Promo)" else cantidad_input
    if producto_seleccionado == "Caja 6 Roles (Promo)":
        precio_caja = 300.0 if precio_unitario_input == PRECIO_PIEZA_DEFAULT else precio_unitario_input * 6
        total_venta = cantidad_input * precio_caja
    else:
        total_venta = cantidad_input * precio_unitario_input

    precio_promedio = total_venta / unidades_a_descontar if unidades_a_descontar > 0 else 0.0

    with col_der:
        bg_total = HEX_CANELA if estado_pedido == "ACTIVA" else HEX_LILA
        txt_total = "#FFFFFF" if estado_pedido == "ACTIVA" else HEX_CAFE
        etiqueta_total = "TOTAL A COBRAR" if estado_pedido == "ACTIVA" else "TOTAL APARTADO (POR COBRAR)"

        st.markdown(
            f"""
            <div class="qr-total-card" style="background:{bg_total}; color:{txt_total};">
                <div style="font-size:0.9rem; font-weight:800; letter-spacing:1px;">{etiqueta_total}</div>
                <div style="font-size:2.6rem; font-weight:900; line-height:1.15;">${total_venta:,.2f}</div>
                <div style="font-size:0.85rem; font-weight:700; margin-top:4px;">
                    {unidades_a_descontar} pza(s) • {producto_seleccionado} • {metodo_pago}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        pago_con = total_venta if estado_pedido == "ACTIVA" else 0.0
        cambio = 0.0

        if metodo_pago == "Efectivo" and estado_pedido == "ACTIVA":
            if "efectivo_rapido" not in st.session_state:
                st.session_state["efectivo_rapido"] = float(total_venta)

            st.caption("⚡ Billetes rápidos:")
            qb1, qb2, qb3, qb4 = st.columns(4)
            if qb1.button("Exacto", use_container_width=True):
                st.session_state["efectivo_rapido"] = float(total_venta)
            if qb2.button("$100", use_container_width=True):
                st.session_state["efectivo_rapido"] = max(100.0, float(total_venta))
            if qb3.button("$200", use_container_width=True):
                st.session_state["efectivo_rapido"] = max(200.0, float(total_venta))
            if qb4.button("$500", use_container_width=True):
                st.session_state["efectivo_rapido"] = max(500.0, float(total_venta))

            valor_inicial_pago = max(float(total_venta), float(st.session_state["efectivo_rapido"]))
            pago_con = st.number_input(
                "💵 El cliente paga con ($):",
                min_value=float(total_venta),
                step=10.0,
                value=valor_inicial_pago,
            )
            cambio = pago_con - total_venta
            st.markdown(
                f"""
                <div class="qr-cambio-card">
                    <div style="font-size:0.8rem; font-weight:800;">CAMBIO A ENTREGAR</div>
                    <div style="font-size:1.8rem; font-weight:900; color:#1E7E34;">${cambio:,.2f}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        elif estado_pedido == "APARTADO":
            st.info("📌 Se apartará del stock y aparecerá en **Por Cobrar** hasta que lo marques como pagado.")

        if st.button("✅ REGISTRAR VENTA / PEDIDO", type="primary", use_container_width=True):
            if unidades_a_descontar > stock_base_global:
                st.error(f"❌ Stock insuficiente: necesitas {unidades_a_descontar} pza(s) y solo tienes {stock_base_global}.")
            else:
                ahora = datetime.datetime.now()
                semana_txt = f"Semana {ahora.isocalendar()[1]}"
                folio = ahora.strftime("%Y%m%d%H%M%S")
                fecha_completa = ahora.strftime("%d/%m/%Y %H:%M:%S")
                nuevo_stock = stock_base_global - unidades_a_descontar

                if sheet_v and sheet_inv:
                    try:
                        cel_base = sheet_inv.find(PRODUCTO_BASE)
                        sheet_inv.update_cell(cel_base.row, 2, nuevo_stock)
                        sheet_v.append_row([
                            folio,
                            semana_txt,
                            fecha_completa,
                            cliente_input.strip() if cliente_input.strip() else "Mostrador",
                            unidades_a_descontar,
                            total_venta,
                            round(precio_promedio, 2),
                            nuevo_stock,
                            metodo_pago,
                            pago_con,
                            estado_pedido,
                            producto_seleccionado,
                        ])
                        pdf_bytes = generar_pdf_ticket(
                            folio, semana_txt, fecha_completa, cliente_input,
                            unidades_a_descontar, total_venta, precio_promedio,
                            metodo_pago, pago_con, cambio, estado_pedido, producto_seleccionado
                        )
                        st.session_state["ultimo_ticket"] = {
                            "folio": folio,
                            "pdf": pdf_bytes,
                            "msg": f"✅ Registro #{folio} guardado como **{estado_pedido}**. Stock restante: **{nuevo_stock} pzas**.",
                        }
                        st.session_state["efectivo_rapido"] = float(PRECIO_PIEZA_DEFAULT)
                        st.cache_data.clear()
                        st.rerun()
                    except Exception as e:
                        st.error(f"❌ Error escribiendo en Google Sheets: {e}")

    # --- GESTIÓN DE ÚLTIMO REGISTRO ---
    st.divider()
    g_h1, g_h2 = st.columns([8, 1])
    g_h1.subheader("⚡ Gestionar Último Registro")
    with g_h2:
        boton_info(
            "Gestión rápida del último pedido",
            "Si te equivocaste al cobrar, aquí puedes cancelar la última venta y el sistema devuelve los roles al stock automáticamente. "
            "Si fue un APARTADO, puedes marcarlo como PAGADO aquí mismo."
        )

    todos_vals = obtener_ventas_historial()
    if sheet_v and len(todos_vals) > 1:
        ultima_fila_idx = len(todos_vals)
        ultima_fila = list(todos_vals[-1])
        while len(ultima_fila) < 12:
            ultima_fila.append("")

        estado_ultima = str(ultima_fila[10]).strip().upper()
        producto_ultima = ultima_fila[11] if ultima_fila[11] else "Rol Clásico"

        if estado_ultima != "CANCELADO":
            try:
                f_cancel = ultima_fila[0]
                c_cancel = ultima_fila[3]
                cant_cancel = int(float(str(ultima_fila[4]).replace(",", "")))
                tot_ultima = float(str(ultima_fila[5]).replace("$", "").replace(",", "")) if ultima_fila[5] else 0.0

                st.warning(
                    f"Último registro: **Folio #{f_cancel}** | Estado: **{estado_ultima or 'ACTIVA'}** | "
                    f"Cliente: **{c_cancel}** | {cant_cancel} pza(s) ({producto_ultima}) | Total: **${tot_ultima:,.2f}**"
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
                        ajustar_stock_hoja(
                            sheet_inv, PRODUCTO_BASE, cant_cancel,
                            unidad="pza", categoria="Producto Terminado"
                        )
                        st.cache_data.clear()
                        st.rerun()
            except Exception as e:
                st.error(f"No se pudo leer el último registro: {e}")
        else:
            st.info("ℹ️ El último registro ya fue cancelado.")


# ==========================================
#     PESTAÑA 2: INVENTARIO Y COCINA
# ==========================================
with tab_cocina:
    c_h1, c_h2 = st.columns([8, 1])
    c_h1.subheader("📦 Bodega, Cocina y Mermas")
    with c_h2:
        boton_info(
            "¿Qué controla esta pestaña?",
            "• Stock en Bodega: Muestra materias primas y cuántos lotes completos puedes hornear.\n"
            "• Compras/Gastos: Suma insumos comprados y registra el gasto real en Finanzas.\n"
            "• Cocina y Mermas: Descuenta ingredientes al hornear o registra pérdidas con costo $0 en el historial."
        )

    if st.session_state["role"] == "admin":
        with st.expander("🖨️ Herramientas Administrativas (Reimpresión, ZIP y Ajuste Manual)"):
            st.write("**Reimprimir Ticket por Folio:**")
            col_b1, col_b2 = st.columns([2, 1])
            folio_buscar = col_b1.text_input("Ingresa el Folio de Venta:")
            if col_b2.button("Buscar Ticket", use_container_width=True):
                if folio_buscar:
                    todos_vals = obtener_ventas_historial()
                    fila_datos = None
                    for fila in todos_vals[1:]:
                        if fila and str(fila[0]).strip() == folio_buscar.strip():
                            fila_datos = list(fila)
                            break

                    if fila_datos:
                        while len(fila_datos) < 12:
                            fila_datos.append("")
                        b_folio, b_sem, b_fecha, b_cli, b_cant, b_tot, b_prom, _, b_metodo, b_pago_con, b_estado = fila_datos[:11]
                        b_prod = fila_datos[11] if fila_datos[11] else "Rol Clásico"
                        b_tot = float(str(b_tot).replace("$", "").replace(",", "")) if b_tot else 0.0
                        b_prom = float(str(b_prom).replace("$", "").replace(",", "")) if b_prom else 0.0
                        b_pago_con = float(str(b_pago_con).replace("$", "").replace(",", "")) if b_pago_con else b_tot
                        st.success(f"Encontrado: Cliente **{b_cli}** — Total: **${b_tot:,.2f}** ({b_estado})")
                        pdf_rec = generar_pdf_ticket(
                            b_folio, b_sem, b_fecha, b_cli, int(float(b_cant)),
                            b_tot, b_prom, b_metodo, b_pago_con, b_pago_con - b_tot,
                            b_estado, b_prod
                        )
                        st.download_button(
                            "📥 DESCARGAR COPIA PDF",
                            data=pdf_rec,
                            file_name=f"ticket_{b_folio}_copia.pdf",
                            mime="application/pdf"
                        )
                    else:
                        st.error("No se encontró ese folio.")

            st.divider()
            st.write("**Descargar Lote de Tickets (ZIP):**")
            col_d1, col_d2 = st.columns(2)
            fecha_inicio = col_d1.date_input("Fecha Inicio (Desde)")
            fecha_fin = col_d2.date_input("Fecha Fin (Hasta)")
            if st.button("Generar Archivo ZIP"):
                with st.spinner("Empaquetando tickets..."):
                    todas_ventas = obtener_ventas_historial()[1:]
                    tickets_generados = 0
                    zip_buffer = io.BytesIO()
                    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
                        for fila in todas_ventas:
                            fila_copy = list(fila)
                            while len(fila_copy) < 12:
                                fila_copy.append("")
                            try:
                                fecha_str = fila_copy[2].split(" ")[0]
                                fecha_dt = datetime.datetime.strptime(fecha_str, "%d/%m/%Y").date()
                                if fecha_inicio <= fecha_dt <= fecha_fin:
                                    b_folio, b_sem, b_fecha, b_cli, b_cant, b_tot, b_prom, _, b_metodo, b_pago_con, b_estado = fila_copy[:11]
                                    b_prod = fila_copy[11] if fila_copy[11] else "Rol Clásico"
                                    b_tot = float(str(b_tot).replace("$", "").replace(",", "")) if b_tot else 0.0
                                    b_pago_con = float(str(b_pago_con).replace("$", "").replace(",", "")) if b_pago_con else b_tot
                                    pdf_bytes = generar_pdf_ticket(
                                        b_folio, b_sem, b_fecha, b_cli, int(float(b_cant)),
                                        b_tot, float(str(b_prom).replace("$", "").replace(",", "") or 0),
                                        b_metodo, b_pago_con, b_pago_con - b_tot, b_estado, b_prod
                                    )
                                    prefijo = "CANCELADO_" if b_estado == "CANCELADO" else ""
                                    zip_file.writestr(f"{prefijo}ticket_{b_folio}.pdf", pdf_bytes)
                                    tickets_generados += 1
                            except Exception:
                                pass
                    if tickets_generados > 0:
                        st.download_button(
                            "📥 DESCARGAR ZIP",
                            data=zip_buffer.getvalue(),
                            file_name=f"Tickets_{fecha_inicio}_al_{fecha_fin}.zip",
                            mime="application/zip"
                        )
                    else:
                        st.warning("No hay ventas en ese rango de fechas.")

            st.divider()
            st.write("**⚙️ Ajuste Manual de Stock Base (Deja registro en Ledger con costo $0):**")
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
                    ajustar_stock_hoja(
                        sheet_inv, PRODUCTO_BASE, diferencia,
                        unidad="pza", categoria="Producto Terminado"
                    )
                    registrar_ledger(
                        sheet_gas,
                        f"{PRODUCTO_BASE} ({motivo_ajuste})",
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

    with c_disp:
        st.markdown("#### 📊 Stock Actual en Bodega")
        st.dataframe(df_inv, use_container_width=True)

        col_prod_inv = buscar_columna(df_inv, ["Producto"])
        col_cant_inv = buscar_columna(df_inv, ["Cantidad Actual", "Cantidad"])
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
            if st.session_state["role"] == "admin":
                opciones_cat.append("Pago de Deuda")
            cat_n = st.selectbox("Categoría", opciones_cat)
            uni_n = st.text_input("Unidad de medida (g, pza, ml)", value="g")

        costo_n = st.number_input("Costo Total ($)", min_value=0.0, step=10.0)
        cant_n = st.number_input("Cantidad comprada", min_value=0.0, step=10.0)

        if st.button("➕ GUARDAR COMPRA / GASTO", type="primary", use_container_width=True):
            if p_n and str(p_n).strip() != "":
                nombre_limpio = str(p_n).strip()
                registrar_ledger(sheet_gas, nombre_limpio, costo_n, cant_n, cat_n)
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
            "Modos de Cocina",
            "• Producir Automático: Usa la receta estándar de 12 roles y descuenta gramos exactos.\n"
            "• Producir Personalizado: Ajusta gramos o piezas si horneaste una tanda distinta.\n"
            "• Registrar Merma: Descuenta piezas o insumos dañados sin inflar tus gastos en dinero."
        )

    modo_cocina = st.radio(
        "Selecciona una operación:",
        ["Producir Automático", "Producir Personalizado", "Registrar Merma"],
        horizontal=True
    )

    if modo_cocina == "Producir Automático":
        st.write(f"Descuenta la receta base y suma **+{RENDIMIENTO_LOTE} {PRODUCTO_BASE}**.")
        with st.expander("Ver receta base por lote"):
            st.json(RECETA_ROL)

        if st.button(f"🔥 PRODUCIR 1 LOTE (+{RENDIMIENTO_LOTE} ROLES)", type="primary"):
            with st.spinner("Actualizando bodega..."):
                for ing, cant_r in RECETA_ROL.items():
                    ajustar_stock_hoja(sheet_inv, ing, -cant_r, unidad="g", categoria="Insumos")
                ajustar_stock_hoja(sheet_inv, PRODUCTO_BASE, RENDIMIENTO_LOTE, unidad="pza", categoria="Producto Terminado")
                registrar_ledger(sheet_gas, f"Lote {PRODUCTO_BASE} (+{RENDIMIENTO_LOTE} pzas)", 0.0, RENDIMIENTO_LOTE, "Producción")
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
                        f"{ingrediente} (g)",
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
                    registrar_ledger(sheet_gas, f"Lote Personalizado {PRODUCTO_BASE} (+{piezas_obtenidas} pzas)", 0.0, piezas_obtenidas, "Producción")
                st.cache_data.clear()
                st.success(f"✅ Producción registrada (+{piezas_obtenidas} roles).")
                st.rerun()

    else:
        with st.form("form_merma"):
            opciones_merma = [PRODUCTO_BASE] + (
                df_inv[col_prod_inv].tolist() if (not df_inv.empty and col_prod_inv) else list(RECETA_ROL.keys())
            )
            opciones_merma = list(dict.fromkeys(opciones_merma))
            item_merma = st.selectbox("Insumo o producto con merma:", opciones_merma)
            cant_merma = st.number_input("Cantidad perdida", min_value=0.1, step=1.0, value=1.0)
            motivo_merma = st.text_input("Motivo de la merma", placeholder="Ej. Se quemó charola, frosting derretido")
            if st.form_submit_button("🗑️ REGISTRAR MERMA (COSTO $0)", type="primary"):
                unidad_m = "pza" if item_merma == PRODUCTO_BASE else "g"
                ajustar_stock_hoja(sheet_inv, item_merma, -cant_merma, unidad=unidad_m, categoria="Insumos")
                detalle_motivo = motivo_merma.strip() if motivo_merma.strip() else "Sin especificar"
                registrar_ledger(sheet_gas, f"{item_merma} - {detalle_motivo}", 0.0, cant_merma, "Merma")
                st.cache_data.clear()
                st.success("✅ Merma descontada y registrada.")
                st.rerun()

    # --- HISTORIAL DE MOVIMIENTOS ---
    st.divider()
    st.subheader("🕒 Historial de Movimientos Operativos")
    df_g_hist = obtener_df("Gastos")
    col_cat_gh = buscar_columna(df_g_hist, ["Categoria"])
    if not df_g_hist.empty and col_cat_gh:
        cats_op = ["produccion", "ajuste inventario", "merma"]
        df_movs = df_g_hist[df_g_hist[col_cat_gh].apply(normalizar_texto).isin(cats_op)].copy()
        if not df_movs.empty:
            st.dataframe(df_movs.iloc[::-1].reset_index(drop=True), use_container_width=True)
        else:
            st.info("Aún no hay movimientos de producción, ajustes o mermas.")
    else:
        st.info("Aún no hay movimientos registrados.")

    # --- REPORTE PDF DE INVENTARIO ---
    st.divider()
    pdf_r = FPDF()
    pdf_r.add_page()
    pdf_r.set_font("helvetica", "B", 16)
    pdf_r.cell(0, 10, texto_pdf_seguro("REPORTE DE BODEGA E INVENTARIO - QUÉ ROLLO"), new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C")
    pdf_r.ln(8)
    pdf_r.set_font("helvetica", "", 12)
    col_uni_r = buscar_columna(df_inv, ["Unidad"])
    col_cat_r = buscar_columna(df_inv, ["Categoria"])
    if not df_inv.empty and col_prod_inv and col_cant_inv:
        for _, r in df_inv.iterrows():
            u_txt = r[col_uni_r] if col_uni_r else ""
            c_txt = r[col_cat_r] if col_cat_r else ""
            pdf_r.cell(0, 9, texto_pdf_seguro(f"- {r[col_prod_inv]}: {r[col_cant_inv]} {u_txt} ({c_txt})"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    st.download_button(
        "📥 DESCARGAR REPORTE DE INVENTARIO (PDF)",
        data=bytes(pdf_r.output()),
        file_name="inventario_que_rollo.pdf",
        mime="application/pdf"
    )


# ==========================================
#   PESTAÑA 3: FINANZAS Y RENTABILIDAD (ADMIN)
# ==========================================
if st.session_state["role"] == "admin":
    with tab_finanzas:
        f_h1, f_h2 = st.columns([8, 1])
        f_h1.subheader("📊 Panel Financiero y Rentabilidad")
        with f_h2:
            boton_info(
                "Cómo se calculan tus Finanzas",
                "• Ingresos Cobrados: Suma todas las ventas que NO están canceladas ni apartadas.\n"
                "• Por Cobrar: Suma los pedidos con estado APARTADO (puedes cobrarlos desde la tabla inferior).\n"
                "• Gastos Reales: Solo cuenta filas en 'Gastos' con Costo > $0 (ignora mermas y producción de $0)."
            )

        df_v = obtener_df("Ventas")
        df_g = obtener_df("Gastos")

        # Detección flexible de columnas (evita el bug de $0 por acentos o mayúsculas)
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

        # Filtro de periodo
        periodo = st.radio(
            "🗓️ Filtrar análisis por periodo:",
            ["Todo el historial", "Hoy", "Últimos 7 días", "Este mes"],
            horizontal=True
        )

        hoy = datetime.date.today()

        def filtrar_por_fecha(df, col_f):
            if df.empty or not col_f or periodo == "Todo el historial":
                return df
            fechas_dt = pd.to_datetime(df[col_f].astype(str).str.split(" ").str[0], dayfirst=True, errors="coerce")
            # Segundo intento formato ISO YYYY-MM-DD si hubo NaT
            mask_nat = fechas_dt.isna()
            if mask_nat.any():
                fechas_dt[mask_nat] = pd.to_datetime(df.loc[mask_nat, col_f].astype(str).str.split(" ").str[0], errors="coerce")
            fechas_date = fechas_dt.dt.date
            if periodo == "Hoy":
                return df[fechas_date == hoy]
            elif periodo == "Últimos 7 días":
                return df[fechas_date >= (hoy - datetime.timedelta(days=7))]
            elif periodo == "Este mes":
                return df[(fechas_dt.dt.month == hoy.month) & (fechas_dt.dt.year == hoy.year)]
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
        gastos_insumos_total = 0.0
        unidades_insumos_total = 0.0
        piezas_mermadas = 0.0
        ingreso_perdido_merma = 0.0

        if not df_g_filt.empty and col_g_costo:
            df_g_work = df_g_filt.copy()
            df_g_work["Costo_num"] = limpiar_numero_serie(df_g_work[col_g_costo])
            df_g_reales = df_g_work[df_g_work["Costo_num"] > 0].copy()
            gastos_totales = float(df_g_reales["Costo_num"].sum())

            if col_g_cat and col_g_cant:
                cat_norm = df_g_reales[col_g_cat].apply(normalizar_texto)
                df_ins = df_g_reales[cat_norm == "insumos"].copy()
                df_ins["Cant_num"] = limpiar_numero_serie(df_ins[col_g_cant])
                gastos_insumos_total = float(df_ins["Costo_num"].sum())
                unidades_insumos_total = float(df_ins["Cant_num"].sum())

            if col_g_cat and col_g_prod and col_g_cant:
                cat_all_norm = df_g_work[col_g_cat].apply(normalizar_texto)
                df_m = df_g_work[
                    (cat_all_norm == "merma") &
                    (df_g_work[col_g_prod].astype(str).str.contains(PRODUCTO_BASE, case=False, na=False))
                ].copy()
                if not df_m.empty:
                    piezas_mermadas = float(limpiar_numero_serie(df_m[col_g_cant]).sum())
                    ingreso_perdido_merma = piezas_mermadas * PRECIO_PIEZA_DEFAULT

        utilidad_bruta = ingresos_totales - gastos_totales

        # --- KPIs PRINCIPALES ---
        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric("💰 Ingresos Cobrados", f"${ingresos_totales:,.2f}")
        k2.metric("💸 Gastos Reales", f"${gastos_totales:,.2f}")
        k3.metric("📈 Utilidad Bruta", f"${utilidad_bruta:,.2f}")
        k4.metric("⏳ Por Cobrar", f"${monto_apartado:,.2f}")
        k5.metric("🧾 Ticket Promedio", f"${ticket_promedio:,.2f}")

        if piezas_mermadas > 0:
            st.warning(
                f"📉 Merma registrada en el periodo: **{int(piezas_mermadas)} rol(es)** "
                f"(equivale a **${ingreso_perdido_merma:,.2f}** dejados de percibir a ${PRECIO_PIEZA_DEFAULT:.0f} c/u)."
            )

        # --- CORTE DE CAJA POR MÉTODO DE PAGO ---
        st.divider()
        st.markdown("#### 💵 Desglose de Caja (Efectivo vs Transferencia vs Tarjeta)")
        if not df_v_activas.empty and col_v_mp:
            caja_mp = df_v_activas.groupby(col_v_mp, as_index=False)["Total_num"].sum()
            cols_mp = st.columns(len(caja_mp))
            for idx, row in caja_mp.iterrows():
                cols_mp[idx].metric(f"💳 {row[col_v_mp]}", f"${row['Total_num']:,.2f}")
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
                    for idx_f, fila_f in enumerate(todas_filas[1:], start=2):
                        if fila_f and str(fila_f[0]).strip() == str(folio_a_cobrar).strip():
                            tot_f = float(str(fila_f[5]).replace("$", "").replace(",", "")) if len(fila_f) > 5 and fila_f[5] else 0.0
                            sheet_v.update_cell(idx_f, 10, tot_f)
                            sheet_v.update_cell(idx_f, 11, "ACTIVA")
                            st.cache_data.clear()
                            st.success(f"✅ Folio #{folio_a_cobrar} marcado como PAGADO.")
                            st.rerun()

        # --- SIMULADOR DE RENTABILIDAD ---
        st.divider()
        sim_h1, sim_h2 = st.columns([8, 1])
        sim_h1.markdown("#### 🧮 Simulador de Rentabilidad por Costo Unitario")
        with sim_h2:
            boton_info(
                "Simulador de Margen",
                "Ingresa cuánto te cuesta producir 1 rol en insumos y empaque para calcular tu ganancia neta real y porcentaje de margen sobre las piezas vendidas."
            )

        costo_unit_est = st.number_input(
            "Costo unitario estimado de producir 1 rol ($)",
            min_value=0.0,
            step=1.0,
            value=22.0
        )
        cogs_estimado = unidades_vendidas_total * costo_unit_est
        ganancia_neta_est = ingresos_totales - cogs_estimado
        margen_pct = (ganancia_neta_est / ingresos_totales * 100) if ingresos_totales > 0 else 0.0

        s1, s2, s3, s4 = st.columns(4)
        s1.metric("🥐 Piezas Vendidas", f"{int(unidades_vendidas_total)}")
        s2.metric("🏭 Costo Estimado (COGS)", f"${cogs_estimado:,.2f}")
        s3.metric("💎 Ganancia Neta Est.", f"${ganancia_neta_est:,.2f}")
        s4.metric("📊 Margen Neto", f"{margen_pct:.1f}%")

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
            st.markdown("**Top Sabores / Productos (Unidades)**")
            if not df_v_activas.empty and col_v_prod:
                unid_prod = df_v_activas.groupby(col_v_prod, as_index=False)["Cant_num"].sum().sort_values("Cant_num", ascending=False)
                st.bar_chart(data=unid_prod, x=col_v_prod, y="Cant_num", color=HEX_ROSA)
            else:
                st.info("Sin datos de sabores vendidos.")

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

        # --- VERIFICADOR DE DATOS ---
        with st.expander("🔍 Ver tabla cruda de Ventas y Gastos (para auditoría rápida)"):
            st.write("**Últimas ventas registradas:**")
            st.dataframe(df_v.tail(10) if not df_v.empty else pd.DataFrame(), use_container_width=True)
            st.write("**Últimos gastos registrados:**")
            st.dataframe(df_g.tail(10) if not df_g.empty else pd.DataFrame(), use_container_width=True)
