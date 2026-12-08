import datetime
from fpdf import FPDF
from fpdf.enums import XPos, YPos

from config import (
    DATOS_TRANSFERENCIA,
    COLOR_CANELA,
    COLOR_CREMA,
    COLOR_ROSA,
    COLOR_ROSA_CLARO,
    COLOR_LILA,
    COLOR_CAFE_OSCURO,
    COLOR_MENTA,
    COLOR_CORAL,
    COLOR_BLANCO,
    encontrar_logo,
)
from db_sheets import buscar_columna


def texto_pdf_seguro(texto):
    if texto is None:
        return ""
    reemplazos = {
        "—": "-", "–": "-", "“": '"', "”": '"', "‘": "'", "’": "'",
        "…": "...", "•": "-", "🥐": "", "☕": "", "📦": "", "📍": "",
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
    items_lista=None, atendio="", ref_transfer="", lugar_entrega=""
):
    pdf = TicketQueRollo()
    pdf.set_auto_page_break(auto=False)
    pdf.add_page()
    pdf.dibujar_fondo_y_encabezado()

    # --- TARJETA 1: DATOS DEL PEDIDO Y ESTADO ---
    alto_t1 = 40 if lugar_entrega else 34
    pdf.tarjeta_brutal(14, 57, 182, alto_t1, COLOR_BLANCO)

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

    if lugar_entrega:
        pdf.set_xy(19, 89)
        pdf.set_font("helvetica", "B", 9.5)
        pdf.set_text_color(*COLOR_ROSA)
        pdf.cell(170, 6, texto_pdf_seguro(f"Entrega acordada: {lugar_entrega[:65]}"), border=0)

    # --- TARJETA 2: DETALLE DE PRODUCTOS ---
    y_t2 = 57 + alto_t1 + 8
    filas_items = items_lista if items_lista else [{
        "desc": producto,
        "cant": cantidad,
        "precio_unit": promedio,
        "subtotal": total,
    }]
    alto_tabla = max(38, 22 + len(filas_items) * 11)
    pdf.tarjeta_brutal(14, y_t2, 182, alto_tabla, COLOR_BLANCO)

    pdf.set_fill_color(*COLOR_ROSA)
    pdf.set_draw_color(*COLOR_CAFE_OSCURO)
    pdf.set_line_width(0.6)
    pdf.rect(14, y_t2, 182, 11, "DF")

    pdf.set_xy(18, y_t2 + 1)
    pdf.set_font("helvetica", "B", 10)
    pdf.set_text_color(*COLOR_BLANCO)
    pdf.cell(96, 9, texto_pdf_seguro("DESCRIPCIÓN DEL PEDIDO"), border=0)
    pdf.cell(22, 9, "CANT.", border=0, align="C")
    pdf.cell(28, 9, "UNITARIO", border=0, align="C")
    pdf.cell(30, 9, "IMPORTE", border=0, align="R")

    y_row = y_t2 + 14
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
    y_inf = y_t2 + alto_tabla + 10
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