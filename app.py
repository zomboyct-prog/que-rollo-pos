import streamlit as st
import datetime
import gspread
import pandas as pd
import io
import zipfile
import json
import os
from oauth2client.service_account import ServiceAccountCredentials
from fpdf import FPDF
from fpdf.enums import XPos, YPos

# --- 1. CONFIGURACIÓN DE PÁGINA (Debe ir siempre primero) ---
st.set_page_config(
    page_title="Qué Rollo POS | Roles de Canela",
    page_icon="🥐",
    layout="wide"
)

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
    st.markdown(
        "<h1 style='text-align: center; color: #EB6B2F;'>🥐 Qué Rollo POS</h1>",
        unsafe_allow_html=True,
    )
    st.markdown(
        "<h3 style='text-align: center; color: #5C3A21;'>Roles de Canela & Más — Inicio de Sesión</h3>",
        unsafe_allow_html=True,
    )

    col1, col2, col3 = st.columns([1, 1, 1])
    with col2:
        with st.form("login_form"):
            usuario = st.selectbox("Tipo de Usuario", ["Empleado", "Administrador"])
            password = st.text_input("Contraseña", type="password")
            submit = st.form_submit_button("Entrar al Sistema", use_container_width=True)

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

with st.sidebar:
    st.write(f"👤 **Sesión Activa:** {st.session_state['role'].capitalize()}")
    if st.button("Cerrar Sesión", use_container_width=True):
        st.session_state["role"] = None
        st.rerun()

# ==========================================
#          CONSTANTES Y RECETA BASE
# ==========================================
NOMBRE_SHEET = os.getenv("SHEET_NAME", "Ventas_RolesCanela")
PRODUCTO_BASE = "Rol de Canela Base"
RENDIMIENTO_LOTE = 12
PRECIO_PIEZA_DEFAULT = 55.0

COLOR_CANELA = (235, 107, 47)     # #EB6B2F
COLOR_CREMA = (244, 231, 214)     # #F4E7D6
COLOR_ROSA = (226, 90, 156)       # #E25A9C
COLOR_CAFE_OSCURO = (45, 27, 20)  # #2D1B14
COLOR_BLANCO = (255, 255, 255)

# Cantidades en gramos/unidades por lote estándar de 12 roles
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
            return int(float(val)) if val is not None and str(val).strip() != "" else 0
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
            records = sheet.get_all_records()
            return pd.DataFrame(records) if records else pd.DataFrame()
        except Exception:
            return pd.DataFrame()
    return pd.DataFrame()


def ajustar_stock_hoja(sheet_inv, producto, delta, unidad="g", categoria="Insumos", permitir_negativo=False):
    if not sheet_inv:
        return 0.0
    try:
        celda = sheet_inv.find(producto)
        actual_raw = sheet_inv.cell(celda.row, 2).value
        actual = float(actual_raw) if actual_raw is not None and str(actual_raw).strip() != "" else 0.0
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
#   3. DISEÑO DEL TICKET PDF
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
        for logo_file in ["logo.jpg", "logo.png"]:
            if os.path.exists(logo_file):
                try:
                    self.image(logo_file, x=160, y=12, w=38)
                    break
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
#   4. RECURSOS Y PESTAÑAS
# ==========================================
doc, sheet_inv, sheet_v, sheet_gas, sheet_deudas = obtener_recursos()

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
    st.markdown(f"<h1 style='color:rgb{COLOR_CANELA};'>🥐 Punto de Venta — Qué Rollo</h1>", unsafe_allow_html=True)

    stock_base = obtener_stock_base()
    st.metric(f"🥐 {PRODUCTO_BASE} en Existencia", stock_base)

    col_izq, col_der = st.columns(2)
    with col_izq:
        cliente_input = st.text_input("Nombre del Cliente")
        producto_seleccionado = st.selectbox(
            "Sabor / Presentación",
            SABORES_MENU + ["Caja 6 Roles (Promo)"]
        )
        cantidad_input = st.number_input("Cantidad de piezas", min_value=1, step=1, value=1)

    with col_der:
        metodo_pago = st.selectbox(
            "Método de Pago",
            ["Efectivo", "Transferencia", "Tarjeta de crédito/débito"]
        )
        estado_pedido = st.selectbox(
            "Estado del Pedido",
            ["ACTIVA", "APARTADO"],
            help="Usa APARTADO si apartan en la uni y aún no te pagan; luego puedes marcarlo como pagado."
        )
        precio_unitario_input = st.number_input(
            "Precio por pieza ($)",
            min_value=0.0,
            step=5.0,
            value=PRECIO_PIEZA_DEFAULT
        )

    unidades_a_descontar = cantidad_input * 6 if producto_seleccionado == "Caja 6 Roles (Promo)" else cantidad_input
    if producto_seleccionado == "Caja 6 Roles (Promo)":
        precio_caja = 300.0 if precio_unitario_input == PRECIO_PIEZA_DEFAULT else precio_unitario_input * 6
        total_venta = cantidad_input * precio_caja
    else:
        total_venta = cantidad_input * precio_unitario_input

    precio_promedio = total_venta / unidades_a_descontar if unidades_a_descontar > 0 else 0.0

    st.markdown(f"### Total del pedido: **${total_venta:,.2f}**")
    if producto_seleccionado == "Caja 6 Roles (Promo)":
        st.caption(f"Se descontarán **{unidades_a_descontar} piezas** del stock base ({cantidad_input} caja(s) x 6 roles).")

    pago_con = total_venta if estado_pedido == "ACTIVA" else 0.0
    cambio = 0.0
    if metodo_pago == "Efectivo" and estado_pedido == "ACTIVA":
        pago_con = st.number_input(
            "El cliente paga con ($):",
            min_value=float(total_venta),
            step=10.0,
            value=float(total_venta)
        )
        cambio = pago_con - total_venta
        st.success(f"💵 Cambio a entregar: **${cambio:,.2f}**")
    elif estado_pedido == "APARTADO":
        st.info("📌 Pedido marcado como **APARTADO** (se aparta del stock y queda pendiente de cobro).")

    if st.button("REGISTRAR PEDIDO / VENTA EN SISTEMA", type="primary", use_container_width=True):
        if unidades_a_descontar > stock_base:
            st.error(f"❌ Operación bloqueada. Necesitas {unidades_a_descontar} piezas y solo tienes {stock_base} en existencia.")
        else:
            ahora = datetime.datetime.now()
            semana_txt = f"Semana {ahora.isocalendar()[1]}"
            folio = ahora.strftime("%Y%m%d%H%M%S")
            fecha_completa = ahora.strftime("%d/%m/%Y %H:%M:%S")
            nuevo_stock = stock_base - unidades_a_descontar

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
                    st.cache_data.clear()
                    st.success(f"✅ Registro #{folio} guardado como **{estado_pedido}**. Stock restante: {nuevo_stock} piezas.")
                except Exception as e:
                    st.error(f"❌ Error escribiendo en Google Sheets: {e}")

            pdf_bytes = generar_pdf_ticket(
                folio, semana_txt, fecha_completa, cliente_input,
                unidades_a_descontar, total_venta, precio_promedio,
                metodo_pago, pago_con, cambio, estado_pedido, producto_seleccionado
            )
            st.download_button(
                label="📥 DESCARGAR TICKET PDF",
                data=pdf_bytes,
                file_name=f"ticket_{folio}.pdf",
                mime="application/pdf"
            )

    # --- GESTIÓN DE ÚLTIMO REGISTRO (COBRAR APARTADO / CANCELAR) ---
    st.divider()
    st.subheader("⚡ Gestionar Último Registro")
    todos_vals = obtener_ventas_historial()
    if sheet_v and len(todos_vals) > 1:
        ultima_fila_idx = len(todos_vals)
        ultima_fila = list(todos_vals[-1])
        while len(ultima_fila) < 12:
            ultima_fila.append("")

        estado_ultima = ultima_fila[10]
        producto_ultima = ultima_fila[11] if ultima_fila[11] else "Rol Clásico"

        if estado_ultima != "CANCELADO":
            try:
                f_cancel = ultima_fila[0]
                c_cancel = ultima_fila[3]
                cant_cancel = int(float(ultima_fila[4]))
                tot_ultima = float(ultima_fila[5]) if ultima_fila[5] else 0.0

                st.warning(
                    f"Último registro: **Folio #{f_cancel}** | Estado: **{estado_ultima}** | "
                    f"Cliente: {c_cancel} | {cant_cancel} pza(s) ({producto_ultima}) | Total: ${tot_ultima:,.2f}"
                )

                col_acc1, col_acc2 = st.columns(2)
                if estado_ultima == "APARTADO":
                    if col_acc1.button("✅ MARCAR APARTADO COMO PAGADO (ACTIVA)"):
                        with st.spinner("Actualizando estado a PAGADO / ACTIVA..."):
                            sheet_v.update_cell(ultima_fila_idx, 10, tot_ultima)
                            sheet_v.update_cell(ultima_fila_idx, 11, "ACTIVA")
                            st.cache_data.clear()
                            st.success("✅ Apartado cobrado y marcado como ACTIVA.")
                            st.rerun()

                if col_acc2.button("🚫 CANCELAR ESTE REGISTRO"):
                    with st.spinner("Cancelando y devolviendo stock..."):
                        sheet_v.update_cell(ultima_fila_idx, 11, "CANCELADO")
                        ajustar_stock_hoja(
                            sheet_inv, PRODUCTO_BASE, cant_cancel,
                            unidad="pza", categoria="Producto Terminado"
                        )
                        st.cache_data.clear()
                        st.success("✅ Registro cancelado y stock devuelto al inventario.")
                        st.rerun()
            except Exception as e:
                st.error(f"No se pudo procesar la acción: {e}")
        else:
            st.info("ℹ️ El último registro ya fue cancelado.")

# ==========================================
#     PESTAÑA 2: INVENTARIO Y COCINA
# ==========================================
with tab_cocina:
    st.markdown(f"<h1 style='color:rgb{COLOR_CANELA};'>📦 Bodega, Cocina y Mermas</h1>", unsafe_allow_html=True)

    # --- HERRAMIENTAS SOLO ADMIN ---
    if st.session_state["role"] == "admin":
        with st.expander("🖨️ Herramientas Administrativas (Reimpresión, ZIP y Ajuste Manual)"):
            st.write("**Reimprimir Ticket por Folio:**")
            col_b1, col_b2 = st.columns([2, 1])
            folio_buscar = col_b1.text_input("Ingresa el Folio de Venta:")
            if col_b2.button("Buscar Ticket"):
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
                        b_tot = float(b_tot) if b_tot else 0.0
                        b_prom = float(b_prom) if b_prom else 0.0
                        b_pago_con = float(b_pago_con) if b_pago_con else b_tot
                        st.success(f"Encontrado: Cliente **{b_cli}** — Total: **${b_tot:,.2f}** ({b_estado})")
                        if b_estado == "CANCELADO":
                            st.error("⚠️ ESTA VENTA FUE CANCELADA.")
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
                                    b_tot = float(b_tot) if b_tot else 0.0
                                    b_pago_con = float(b_pago_con) if b_pago_con else b_tot
                                    pdf_bytes = generar_pdf_ticket(
                                        b_folio, b_sem, b_fecha, b_cli, int(float(b_cant)),
                                        b_tot, float(b_prom), b_metodo, b_pago_con,
                                        b_pago_con - b_tot, b_estado, b_prod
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
                stock_actual_real = obtener_stock_base()
                nuevo_stock_manual = st.number_input(
                    f"Stock real de {PRODUCTO_BASE} (piezas)",
                    min_value=0,
                    step=1,
                    value=int(stock_actual_real)
                )
                motivo_ajuste = st.text_input("Motivo del ajuste", value="Conteo físico en bodega")
                if st.form_submit_button("GUARDAR AJUSTE MANUAL"):
                    diferencia = int(nuevo_stock_manual) - int(stock_actual_real)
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
                    st.success(f"✅ Stock actualizado a {nuevo_stock_manual} pzas y registrado en el historial.")
                    st.rerun()

        st.divider()

    # --- BODEGA Y COMPRAS ---
    df_inv = obtener_df("Inventario")
    c_disp, c_compra = st.columns([1.5, 1])

    with c_disp:
        st.subheader("📊 Stock Actual en Bodega")
        st.dataframe(df_inv, use_container_width=True)

        if not df_inv.empty and "Producto" in df_inv.columns and "Cantidad Actual" in df_inv.columns:
            df_inv_calc = df_inv.copy()
            df_inv_calc["Cantidad Actual"] = pd.to_numeric(df_inv_calc["Cantidad Actual"], errors="coerce").fillna(0.0)
            limites_lotes = []
            for ing, g_nec in RECETA_ROL.items():
                if g_nec > 0:
                    fila_ing = df_inv_calc[df_inv_calc["Producto"] == ing]
                    if not fila_ing.empty:
                        limites_lotes.append(float(fila_ing["Cantidad Actual"].iloc[0]) // g_nec)
            lotes_posibles = int(min(limites_lotes)) if limites_lotes else 0
            st.info(
                f"💡 **Capacidad de Horneo:** Tienes insumos suficientes para **{lotes_posibles} lote(s)** "
                f"({lotes_posibles * RENDIMIENTO_LOTE} roles)."
            )

    with c_compra:
        st.subheader("🛒 Registrar Compras / Gastos")
        opcion_ingreso = st.radio(
            "Tipo de registro:",
            ["🔄 Sumar a Existente", "➕ Producto / Gasto Nuevo"],
            horizontal=True
        )

        if opcion_ingreso == "🔄 Sumar a Existente":
            lista_productos = df_inv["Producto"].tolist() if (not df_inv.empty and "Producto" in df_inv.columns) else []
            if lista_productos:
                p_n = st.selectbox("Selecciona de tu bodega:", lista_productos)
                datos_prod = df_inv[df_inv["Producto"] == p_n].iloc[0]
                cat_n = datos_prod.get("Categoria", "Insumos")
                uni_n = datos_prod.get("Unidad", "g")
                st.caption(f"Categoría: **{cat_n}** | Unidad: **{uni_n}**")
            else:
                p_n, cat_n, uni_n = None, "Insumos", "g"
        else:
            p_n = st.text_input("Nombre del Nuevo Producto / Gasto")
            opciones_cat = ["Insumos", "Desechables", "Transporte", "Gastos Varios"]
            if st.session_state["role"] == "admin":
                opciones_cat.append("Pago de Deuda")
            cat_n = st.selectbox("Categoría", opciones_cat)
            uni_n = st.text_input("Unidad de medida (ej. g, pza, ml)", value="g")

        costo_n = st.number_input("Costo Total ($)", min_value=0.0, step=10.0)
        cant_n = st.number_input("Cantidad", min_value=0.0, step=10.0)

        if st.button("AÑADIR GASTO / INVENTARIO", use_container_width=True):
            if p_n and str(p_n).strip() != "":
                nombre_limpio = str(p_n).strip()
                registrar_ledger(sheet_gas, nombre_limpio, costo_n, cant_n, cat_n)
                if cat_n != "Pago de Deuda" and cant_n > 0:
                    ajustar_stock_hoja(
                        sheet_inv, nombre_limpio, cant_n,
                        unidad=uni_n, categoria=cat_n
                    )
                st.cache_data.clear()
                st.success("✅ Compra/gasto registrado correctamente.")
                st.rerun()
            else:
                st.warning("Escribe o selecciona un nombre de producto/gasto.")

    # --- COCINA Y MERMAS (3 MODOS) ---
    st.divider()
    st.subheader("🔥 Módulo de Cocina y Mermas")
    modo_cocina = st.radio(
        "Selecciona una operación:",
        [
            "Producir Automático",
            "Producir Personalizado",
            "Registrar Merma"
        ],
        horizontal=True
    )

    if modo_cocina == "Producir Automático":
        st.write(f"Descuenta automáticamente la receta base y suma **+{RENDIMIENTO_LOTE} {PRODUCTO_BASE}**.")
        with st.expander("Ver receta base por lote"):
            st.json(RECETA_ROL)

        if st.button(f"🚨 PRODUCIR 1 LOTE (+{RENDIMIENTO_LOTE} ROLES)", type="primary"):
            with st.spinner("Descontando insumos y sumando roles terminados..."):
                for ing, cant_r in RECETA_ROL.items():
                    ajustar_stock_hoja(sheet_inv, ing, -cant_r, unidad="g", categoria="Insumos")
                ajustar_stock_hoja(
                    sheet_inv, PRODUCTO_BASE, RENDIMIENTO_LOTE,
                    unidad="pza", categoria="Producto Terminado"
                )
                registrar_ledger(
                    sheet_gas,
                    f"Lote {PRODUCTO_BASE} (+{RENDIMIENTO_LOTE} pzas)",
                    0.0,
                    RENDIMIENTO_LOTE,
                    "Producción"
                )
            st.cache_data.clear()
            st.success(f"✅ Lote producido: +{RENDIMIENTO_LOTE} {PRODUCTO_BASE} añadidos al stock.")
            st.rerun()

    elif modo_cocina == "Producir Personalizado":
        with st.form("form_prod_personalizada"):
            st.write("Ajusta las cantidades utilizadas en esta tanda:")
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
            piezas_obtenidas = st.number_input(
                "Roles obtenidos en esta tanda",
                min_value=1,
                step=1,
                value=RENDIMIENTO_LOTE
            )
            if st.form_submit_button("🛠️ REGISTRAR PRODUCCIÓN PERSONALIZADA"):
                with st.spinner("Actualizando bodega y producción..."):
                    for ing_usado, cant_usada in cantidades_usadas.items():
                        if cant_usada > 0:
                            ajustar_stock_hoja(sheet_inv, ing_usado, -cant_usada, unidad="g", categoria="Insumos")
                    ajustar_stock_hoja(
                        sheet_inv, PRODUCTO_BASE, piezas_obtenidas,
                        unidad="pza", categoria="Producto Terminado"
                    )
                    registrar_ledger(
                        sheet_gas,
                        f"Lote Personalizado {PRODUCTO_BASE} (+{piezas_obtenidas} pzas)",
                        0.0,
                        piezas_obtenidas,
                        "Producción"
                    )
                st.cache_data.clear()
                st.success(f"✅ Producción personalizada registrada (+{piezas_obtenidas} roles).")
                st.rerun()

    else:  # Registrar Merma
        with st.form("form_merma"):
            opciones_merma = [PRODUCTO_BASE] + (
                df_inv["Producto"].tolist() if (not df_inv.empty and "Producto" in df_inv.columns) else list(RECETA_ROL.keys())
            )
            opciones_merma = list(dict.fromkeys(opciones_merma))
            item_merma = st.selectbox("Insumo o producto con merma:", opciones_merma)
            cant_merma = st.number_input("Cantidad perdida", min_value=0.1, step=1.0, value=1.0)
            motivo_merma = st.text_input("Motivo de la merma", placeholder="Ej. Se quemó charola, masa no levó, frosting derramado")
            if st.form_submit_button("🗑️ REGISTRAR MERMA (COSTO $0)"):
                unidad_m = "pza" if item_merma == PRODUCTO_BASE else "g"
                if not df_inv.empty and "Producto" in df_inv.columns:
                    fila_m = df_inv[df_inv["Producto"] == item_merma]
                    if not fila_m.empty and "Unidad" in fila_m.columns:
                        unidad_m = fila_m["Unidad"].iloc[0]

                ajustar_stock_hoja(sheet_inv, item_merma, -cant_merma, unidad=unidad_m, categoria="Insumos")
                detalle_motivo = motivo_merma.strip() if motivo_merma.strip() else "Sin especificar"
                registrar_ledger(
                    sheet_gas,
                    f"{item_merma} - {detalle_motivo}",
                    0.0,
                    cant_merma,
                    "Merma"
                )
                st.cache_data.clear()
                st.success("✅ Merma descontada del inventario y registrada en el historial.")
                st.rerun()

    # --- HISTORIAL DE MOVIMIENTOS OPERATIVOS ---
    st.divider()
    st.subheader("🕒 Historial de Movimientos (Producción, Ajustes y Mermas)")
    df_g_hist = obtener_df("Gastos")
    if not df_g_hist.empty and "Categoria" in df_g_hist.columns:
        cats_operativas = ["Producción", "Ajuste Inventario", "Merma"]
        df_movs = df_g_hist[df_g_hist["Categoria"].isin(cats_operativas)].copy()
        if not df_movs.empty:
            df_movs = df_movs.iloc[::-1].reset_index(drop=True)
            st.dataframe(df_movs, use_container_width=True)
        else:
            st.info("Aún no hay movimientos de producción, ajustes o mermas registrados.")
    else:
        st.info("Aún no hay movimientos registrados en el historial.")

    # --- REPORTE PDF DE INVENTARIO ---
    st.divider()
    st.subheader("📄 Reporte de Existencias")
    pdf_r = FPDF()
    pdf_r.add_page()
    pdf_r.set_font("helvetica", "B", 16)
    pdf_r.cell(
        0, 10, texto_pdf_seguro("REPORTE DE BODEGA E INVENTARIO - QUÉ ROLLO"),
        new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C"
    )
    pdf_r.ln(8)
    pdf_r.set_font("helvetica", "", 12)
    if not df_inv.empty and {"Producto", "Cantidad Actual", "Unidad", "Categoria"}.issubset(df_inv.columns):
        for _, r in df_inv.iterrows():
            pdf_r.cell(
                0, 9, texto_pdf_seguro(f"- {r['Producto']}: {r['Cantidad Actual']} {r['Unidad']} ({r['Categoria']})"),
                new_x=XPos.LMARGIN, new_y=YPos.NEXT
            )
    st.download_button(
        "📥 DESCARGAR REPORTE PDF",
        data=bytes(pdf_r.output()),
        file_name="inventario_que_rollo.pdf",
        mime="application/pdf"
    )

# ==========================================
#   PESTAÑA 3: FINANZAS Y RENTABILIDAD (ADMIN)
# ==========================================
if st.session_state["role"] == "admin":
    with tab_finanzas:
        st.markdown(f"<h1 style='color:rgb{COLOR_CANELA};'>📊 Finanzas y Rentabilidad</h1>", unsafe_allow_html=True)

        df_v = obtener_df("Ventas")
        df_g = obtener_df("Gastos")

        ingresos_totales = 0.0
        monto_apartado = 0.0
        unidades_vendidas_total = 0.0
        ticket_promedio = 0.0
        df_v_activas = pd.DataFrame()
        df_v_apartados = pd.DataFrame()

        if not df_v.empty and "Estado" in df_v.columns and "Total" in df_v.columns:
            df_v_activas = df_v[df_v["Estado"] == "ACTIVA"].copy()
            df_v_activas["Total_num"] = pd.to_numeric(df_v_activas["Total"], errors="coerce").fillna(0.0)
            ingresos_totales = float(df_v_activas["Total_num"].sum())

            df_v_apartados = df_v[df_v["Estado"] == "APARTADO"].copy()
            if not df_v_apartados.empty:
                df_v_apartados["Total_num"] = pd.to_numeric(df_v_apartados["Total"], errors="coerce").fillna(0.0)
                monto_apartado = float(df_v_apartados["Total_num"].sum())

            if "Cantidad" in df_v_activas.columns:
                df_v_activas["Cant_num"] = pd.to_numeric(df_v_activas["Cantidad"], errors="coerce").fillna(0.0)
                unidades_vendidas_total = float(df_v_activas["Cant_num"].sum())
            if len(df_v_activas) > 0:
                ticket_promedio = ingresos_totales / len(df_v_activas)

        # Solo salidas reales (Costo Total > 0) para ignorar movimientos operativos de $0
        df_g_reales = pd.DataFrame()
        gastos_totales = 0.0
        gastos_insumos_total = 0.0
        unidades_insumos_total = 0.0
        ingreso_perdido_merma = 0.0
        piezas_mermadas = 0.0

        if not df_g.empty:
            df_g_temp = df_g.copy()
            if "Costo Total" in df_g_temp.columns:
                df_g_temp["Costo_num"] = pd.to_numeric(df_g_temp["Costo Total"], errors="coerce").fillna(0.0)
                df_g_reales = df_g_temp[df_g_temp["Costo_num"] > 0].copy()
                gastos_totales = float(df_g_reales["Costo_num"].sum())

                if "Categoria" in df_g_reales.columns and "Cantidad" in df_g_reales.columns:
                    df_ins = df_g_reales[df_g_reales["Categoria"] == "Insumos"].copy()
                    df_ins["Cant_num"] = pd.to_numeric(df_ins["Cantidad"], errors="coerce").fillna(0.0)
                    gastos_insumos_total = float(df_ins["Costo_num"].sum())
                    unidades_insumos_total = float(df_ins["Cant_num"].sum())

            if "Categoria" in df_g_temp.columns and "Producto" in df_g_temp.columns and "Cantidad" in df_g_temp.columns:
                df_m = df_g_temp[
                    (df_g_temp["Categoria"] == "Merma") &
                    (df_g_temp["Producto"].astype(str).str.contains(PRODUCTO_BASE, case=False, na=False))
                ].copy()
                if not df_m.empty:
                    df_m["Cant_num"] = pd.to_numeric(df_m["Cantidad"], errors="coerce").fillna(0.0)
                    piezas_mermadas = float(df_m["Cant_num"].sum())
                    ingreso_perdido_merma = piezas_mermadas * PRECIO_PIEZA_DEFAULT

        utilidad_bruta = ingresos_totales - gastos_totales

        # --- KPIs PRINCIPALES ---
        st.subheader("Indicadores Clave")
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Ingresos Cobrados (ACTIVA)", f"${ingresos_totales:,.2f}")
        k2.metric("Salidas / Gastos Reales", f"${gastos_totales:,.2f}")
        k3.metric("Utilidad Bruta", f"${utilidad_bruta:,.2f}")
        k4.metric("Por Cobrar (APARTADO)", f"${monto_apartado:,.2f}")

        if piezas_mermadas > 0:
            st.caption(
                f"📉 Merma de roles terminados: **{int(piezas_mermadas)} pza(s)** "
                f"(equivalente a **${ingreso_perdido_merma:,.2f}** a ${PRECIO_PIEZA_DEFAULT:.0f} c/u)."
            )

        # --- SIMULADOR DE RENTABILIDAD ---
        st.divider()
        st.subheader("🧮 Simulador de Rentabilidad por Costo Unitario")
        costo_unit_sugerido = (
            round(gastos_insumos_total / unidades_insumos_total, 2)
            if (gastos_insumos_total > 0 and unidades_insumos_total > 0)
            else 22.0
        )
        costo_unit_est = st.number_input(
            "Costo unitario estimado de producir 1 rol ($)",
            min_value=0.0,
            step=1.0,
            value=float(costo_unit_sugerido)
        )
        cogs_estimado = unidades_vendidas_total * costo_unit_est
        ganancia_neta_est = ingresos_totales - cogs_estimado
        margen_pct = (ganancia_neta_est / ingresos_totales * 100) if ingresos_totales > 0 else 0.0

        s1, s2, s3, s4 = st.columns(4)
        s1.metric("Piezas Cobradas Vendidas", f"{int(unidades_vendidas_total)}")
        s2.metric("Costo de Ventas (COGS)", f"${cogs_estimado:,.2f}")
        s3.metric("Ganancia Neta Estimada", f"${ganancia_neta_est:,.2f}")
        s4.metric("Margen Neto", f"{margen_pct:.1f}%")

        # --- GRÁFICAS ---
        st.divider()
        st.subheader("📈 Análisis Visual")

        g_col1, g_col2 = st.columns(2)
        with g_col1:
            st.markdown("**Ventas por Día**")
            if not df_v_activas.empty and "Fecha" in df_v_activas.columns:
                df_dias = df_v_activas.copy()
                df_dias["Fecha_str"] = df_dias["Fecha"].astype(str).str.split(" ").str[0]
                ventas_dia = df_dias.groupby("Fecha_str", as_index=False)["Total_num"].sum()
                st.line_chart(data=ventas_dia, x="Fecha_str", y="Total_num", color="#EB6B2F")
            else:
                st.info("Sin ventas activas para graficar por día.")

        with g_col2:
            st.markdown("**Unidades Vendidas por Producto**")
            if not df_v_activas.empty and "Producto" in df_v_activas.columns and "Cant_num" in df_v_activas.columns:
                unid_prod = df_v_activas.groupby("Producto", as_index=False)["Cant_num"].sum()
                st.bar_chart(data=unid_prod, x="Producto", y="Cant_num", color="#E25A9C")
            else:
                st.info("Sin datos de unidades por producto.")

        g_col3, g_col4 = st.columns(2)
        with g_col3:
            st.markdown("**Caja por Método de Pago**")
            cols_pago = [c for c in df_v_activas.columns if "pago" in str(c).lower() and "con" not in str(c).lower()]
            if not df_v_activas.empty and cols_pago:
                col_mp = cols_pago[0]
                caja_mp = df_v_activas.groupby(col_mp, as_index=False)["Total_num"].sum()
                st.bar_chart(data=caja_mp, x=col_mp, y="Total_num", color="#EB6B2F")
            else:
                st.info("Sin ventas registradas por método de pago.")

        with g_col4:
            st.markdown("**Fuga de Capital por Categoría (Solo Costo > $0)**")
            if not df_g_reales.empty and "Categoria" in df_g_reales.columns:
                fuga_cat = df_g_reales.groupby("Categoria", as_index=False)["Costo_num"].sum()
                st.bar_chart(data=fuga_cat, x="Categoria", y="Costo_num", color="#2D1B14")
            else:
                st.info("Sin gastos con costo mayor a $0 registrados.")

        # --- CONTROL DE DEUDA ---
        st.divider()
        st.subheader("🏦 Control de Deuda / Recuperación de Inversión")
        try:
            df_deudas = obtener_df("Deudas")
            if not df_deudas.empty:
                fila_deuda = df_deudas.iloc[0]
                acreedor = str(fila_deuda.get("Acreedor", "Inversión Inicial"))
                monto_orig = float(fila_deuda.get("Monto Original", 0.0) or 0.0)
                abonos = float(fila_deuda.get("Abonos Pagados", 0.0) or 0.0)
                saldo = float(fila_deuda.get("Saldo Pendiente", max(0.0, monto_orig - abonos)) or 0.0)

                d1, d2, d3 = st.columns(3)
                d1.metric("Monto Original", f"${monto_orig:,.2f}")
                d2.metric("Abonos Pagados", f"${abonos:,.2f}")
                d3.metric("Saldo Pendiente", f"${saldo:,.2f}")

                progreso = min(1.0, max(0.0, abonos / monto_orig)) if monto_orig > 0 else 1.0
                st.progress(progreso, text=f"Recuperación / Pago: {int(progreso * 100)}%")

                if saldo > 0 and sheet_deudas is not None:
                    with st.expander("💸 Registrar abono"):
                        with st.form("form_abono_roles"):
                            abono_monto = st.number_input(
                                "Cantidad a abonar ($)",
                                min_value=1.0,
                                max_value=float(saldo),
                                step=50.0
                            )
                            if st.form_submit_button("Registrar Abono"):
                                nuevo_abono = abonos + float(abono_monto)
                                nuevo_saldo = max(0.0, saldo - float(abono_monto))
                                sheet_deudas.update_cell(2, 3, round(nuevo_abono, 2))
                                sheet_deudas.update_cell(2, 4, round(nuevo_saldo, 2))
                                registrar_ledger(
                                    sheet_gas,
                                    f"Abono a {acreedor}",
                                    abono_monto,
                                    1,
                                    "Pago de Deuda"
                                )
                                st.cache_data.clear()
                                st.success(f"✅ Abono de ${abono_monto:,.2f} registrado.")
                                st.rerun()
                elif saldo <= 0 and monto_orig > 0:
                    st.success("🎉 ¡Inversión / deuda liquidada al 100%!")
            else:
                st.info("Agrega filas en la pestaña 'Deudas' de Google Sheets para controlar tu inversión inicial.")
        except Exception as e:
            st.info(f"Revisa la pestaña 'Deudas' en tu Google Sheet: {e}")
