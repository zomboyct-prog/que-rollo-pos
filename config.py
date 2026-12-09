import os
import base64
import streamlit as st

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
    "Rol Nutella Queso de Bola",
    "Rol Oreo",
    "Rol Dulce de Leche",
    "Rol Frutos Rojos",
    "Rol Hershey's Cookies",
]

# Desechables y etiquetas asociados a cada rol (se descuentan al producir solo si hay stock)
EMPAQUE_POR_ROL = [
    {"nombre": "Domo para rol", "keywords": ["domo"], "por_rol": 1},
    {"nombre": "Etiqueta Qué Rollo", "keywords": ["etiqueta", "sticker"], "por_rol": 1},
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
#      UTILIDADES DE ARCHIVOS, SECRETOS Y UI
# ==========================================
def obtener_secreto(clave, valor_default):
    try:
        if clave in st.secrets:
            return str(st.secrets[clave])
    except Exception:
        pass
    return valor_default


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
        .qr-apartado-card {{
            background-color: #FFFFFF;
            border: 3px solid {HEX_CAFE};
            border-left: 10px solid {HEX_LILA};
            border-radius: 14px;
            padding: 14px 16px;
            box-shadow: 5px 5px 0px {HEX_CAFE};
            margin-bottom: 12px;
        }}
        .qr-badge {{
            display: inline-block;
            padding: 6px 14px;
            border: 2px solid {HEX_CAFE};
            border-radius: 999px;
            font-weight: 800;
            font-size: 0.86rem;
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
        .qr-wa-box {{
            background-color: #FFFFFF;
            border: 3px solid {HEX_CAFE};
            border-radius: 16px;
            padding: 14px 16px;
            box-shadow: 5px 5px 0px {HEX_CAFE};
            margin-bottom: 16px;
        }}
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
