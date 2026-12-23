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


def generar_pdf_costeo_activos(
    carta_real, carta_cons, res_base, res_op, costo_emp_ind, cfg
):
    """
    Genera un PDF ejecutivo con los costos, precios y ganancias/pérdidas
    ÚNICAMENTE de los roles marcados como ACTIVOS en Carta_Sabores.
    """
    pdf = TicketQueRollo()
    pdf.set_auto_page_break(auto=True, margin=14)
    pdf.add_page()
    pdf.dibujar_fondo_y_encabezado("RESUMEN DE COSTOS Y MARGENES - ROLES ACTIVOS")

    ahora_txt = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")
    porciones = max(1, int(res_base.get("porciones_vendibles", 12)))
    gramaje = float(cfg.get("gramaje_porcion_g", 125.0))
    fijos_mes = float(res_op.get("gastos_fijos_totales_mes", 0.0))

    activos_real = [s for s in carta_real if s.get("Activo", False)]
    mapa_cons = {s["Sabor"]: s for s in carta_cons}

    pdf.set_xy(14, 54)
    pdf.set_font("helvetica", "B", 9.5)
    pdf.set_text_color(*COLOR_CAFE_OSCURO)
    pdf.cell(
        182, 6,
        texto_pdf_seguro(
            f"Generado: {ahora_txt}  |  Lote base: {res_base.get('peso_total_g', 0):,.0f}g / {gramaje:g}g = {porciones} roles  |  Solo sabores ACTIVOS ({len(activos_real)})"
        ),
        new_x=XPos.LMARGIN, new_y=YPos.NEXT,
    )

    # --- TARJETAS KPI DEL LOTE BASE Y FIJOS ---
    mc_prom = (
        sum(float(s["Margen Contrib. ($)"]) for s in activos_real) / max(1, len(activos_real))
        if activos_real else 0.0
    )
    pe_mes = int(-(-fijos_mes // mc_prom)) if mc_prom > 0 else 0

    kpis_c = [
        ("LOTE BASE (REAL)", f"${res_base.get('costo_lote_real', 0):,.2f}", COLOR_MENTA),
        ("LOTE BASE (CONSERV.)", f"${res_base.get('costo_lote_cons', 0):,.2f}", COLOR_ROSA_CLARO),
        ("BASE X ROL (REAL)", f"${res_base.get('costo_rol_real_con_f', 0):,.2f}", COLOR_BLANCO),
        ("EMPAQUE + HORNEO/MO", f"${(costo_emp_ind + res_op.get('costo_var_prod_rol', 0)):,.2f}", COLOR_BLANCO),
        ("GASTOS FIJOS / MES", f"${fijos_mes:,.2f}", COLOR_LILA),
        ("PUNTO EQUILIBRIO", f"{pe_mes} roles/mes", COLOR_BLANCO),
    ]
    for i, (tit, val, col_bg) in enumerate(kpis_c):
        col_i = i % 3
        row_i = i // 3
        xk = 14 + col_i * 62
        yk = 63 + row_i * 25
        pdf.tarjeta_brutal(xk, yk, 58, 21, col_bg, sombra=1.4)
        pdf.set_xy(xk + 2, yk + 2.5)
        pdf.set_font("helvetica", "B", 7.4)
        pdf.set_text_color(*COLOR_CAFE_OSCURO)
        pdf.cell(54, 4.5, texto_pdf_seguro(tit), align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_xy(xk + 2, yk + 9)
        pdf.set_font("helvetica", "B", 12)
        pdf.set_text_color(*COLOR_CANELA)
        pdf.cell(54, 7.5, texto_pdf_seguro(val), align="C")

    # --- TABLA DE ROLES ACTIVOS (REAL VS CONSERVADOR Y GANANCIA/PÉRDIDA) ---
    pdf.set_y(117)
    pdf.set_x(14)
    pdf.set_font("helvetica", "B", 10.5)
    pdf.set_text_color(*COLOR_CAFE_OSCURO)
    pdf.cell(182, 7, "DESGLOSE DE COSTOS Y GANANCIA POR ROL (SOLO SABORES ACTIVOS)", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    pdf.set_fill_color(*COLOR_CANELA)
    pdf.set_text_color(*COLOR_BLANCO)
    pdf.set_draw_color(*COLOR_CAFE_OSCURO)
    pdf.set_line_width(0.5)
    pdf.set_font("helvetica", "B", 7.8)
    pdf.set_x(14)

    headers_w = [
        (" SABOR ACTIVO", 42, "L"),
        ("PRECIO", 18, "R"),
        ("BASE", 16, "R"),
        ("TOPP.", 16, "R"),
        ("EMP.", 15, "R"),
        ("C.REAL", 18, "R"),
        ("C.CONS", 18, "R"),
        ("GAN($)", 20, "R"),
        ("MARGEN", 19, "R"),
    ]
    for idx_h, (h_txt, h_w, h_al) in enumerate(headers_w):
        nx = XPos.LMARGIN if idx_h == len(headers_w) - 1 else XPos.RIGHT
        ny = YPos.NEXT if idx_h == len(headers_w) - 1 else YPos.TOP
        pdf.cell(h_w, 8.5, texto_pdf_seguro(h_txt), 1, new_x=nx, new_y=ny, align=h_al, fill=True)

    pdf.set_font("helvetica", "", 8)
    alertas_perdida = []

    if activos_real:
        for i, sr in enumerate(activos_real):
            sc = mapa_cons.get(sr["Sabor"], sr)
            precio_m = float(sr["Precio Mostrador ($)"])
            c_base = float(sr["Costo Base ($)"])
            c_top = float(sr["Costo Toppings ($)"])
            c_emp = float(sr["Empaque ($)"])
            c_real = float(sr["Costo Variable ($)"])
            c_cons = float(sc["Costo Variable ($)"])
            ganancia = float(sr["Margen Contrib. ($)"])
            margen_pct = float(sr["Margen Actual (%)"])
            meta_pct = float(sr["Margen Meta (%)"])

            if ganancia < 0:
                bg = COLOR_CORAL
                alertas_perdida.append(f"{sr['Sabor']}: PERDIDA de ${ganancia:,.2f} por rol (costo ${c_real:,.2f} vs precio ${precio_m:,.2f})")
            elif margen_pct < meta_pct:
                bg = COLOR_LILA
                alertas_perdida.append(f"{sr['Sabor']}: Margen {margen_pct:.1f}% por debajo de tu meta ({meta_pct:.0f}%). Precio sugerido: ${sr['Precio Sugerido ($)']:,.2f}")
            else:
                bg = COLOR_BLANCO if i % 2 == 0 else COLOR_ROSA_CLARO

            pdf.set_fill_color(*bg)
            pdf.set_text_color(*COLOR_CAFE_OSCURO)
            pdf.set_x(14)
            nom_corto = sr["Sabor"].replace("Rol ", "")[:22]
            pdf.cell(42, 8, texto_pdf_seguro(f" {nom_corto}"), 1, new_x=XPos.RIGHT, new_y=YPos.TOP, fill=True)
            pdf.cell(18, 8, f"${precio_m:,.0f} ", 1, new_x=XPos.RIGHT, new_y=YPos.TOP, align="R", fill=True)
            pdf.cell(16, 8, f"${c_base:,.2f} ", 1, new_x=XPos.RIGHT, new_y=YPos.TOP, align="R", fill=True)
            pdf.cell(16, 8, f"${c_top:,.2f} ", 1, new_x=XPos.RIGHT, new_y=YPos.TOP, align="R", fill=True)
            pdf.cell(15, 8, f"${c_emp:,.2f} ", 1, new_x=XPos.RIGHT, new_y=YPos.TOP, align="R", fill=True)
            pdf.cell(18, 8, f"${c_real:,.2f} ", 1, new_x=XPos.RIGHT, new_y=YPos.TOP, align="R", fill=True)
            pdf.cell(18, 8, f"${c_cons:,.2f} ", 1, new_x=XPos.RIGHT, new_y=YPos.TOP, align="R", fill=True)
            pdf.set_font("helvetica", "B", 8)
            pdf.cell(20, 8, f"${ganancia:,.2f} ", 1, new_x=XPos.RIGHT, new_y=YPos.TOP, align="R", fill=True)
            pdf.cell(19, 8, f"{margen_pct:.1f}% ", 1, new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="R", fill=True)
            pdf.set_font("helvetica", "", 8)
    else:
        pdf.set_x(14)
        pdf.cell(182, 8, " No hay sabores activos configurados en Carta_Sabores.", 1, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    # --- TABLA COMPLEMENTARIA: COSTO POR LOTE (12 ROLES) Y PRECIOS APPS ---
    pdf.ln(5)
    pdf.set_x(14)
    pdf.set_font("helvetica", "B", 10)
    pdf.set_text_color(*COLOR_CAFE_OSCURO)
    pdf.cell(182, 7, texto_pdf_seguro(f"PROYECCION POR LOTE ({porciones} ROLES) Y PRECIOS EN APPS (DIDI / UBER)"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    pdf.set_fill_color(*COLOR_ROSA)
    pdf.set_text_color(*COLOR_BLANCO)
    pdf.set_font("helvetica", "B", 7.8)
    pdf.set_x(14)
    h2 = [
        (" SABOR ACTIVO", 46, "L"),
        ("COSTO LOTE REAL", 30, "R"),
        ("VENTA LOTE", 26, "R"),
        ("GANANCIA LOTE", 30, "R"),
        ("PRECIO DIDI", 25, "R"),
        ("NETO DIDI", 25, "R"),
    ]
    for idx_h, (h_txt, h_w, h_al) in enumerate(h2):
        nx = XPos.LMARGIN if idx_h == len(h2) - 1 else XPos.RIGHT
        ny = YPos.NEXT if idx_h == len(h2) - 1 else YPos.TOP
        pdf.cell(h_w, 8, texto_pdf_seguro(h_txt), 1, new_x=nx, new_y=ny, align=h_al, fill=True)

    pdf.set_font("helvetica", "", 8)
    pdf.set_text_color(*COLOR_CAFE_OSCURO)
    for i, sr in enumerate(activos_real):
        bg = COLOR_BLANCO if i % 2 == 0 else COLOR_CREMA
        pdf.set_fill_color(*bg)
        pdf.set_x(14)
        c_lote = float(sr["Costo Variable ($)"]) * porciones
        v_lote = float(sr["Precio Mostrador ($)"]) * porciones
        g_lote = v_lote - c_lote
        pdf.cell(46, 7.5, texto_pdf_seguro(f" {sr['Sabor'].replace('Rol ', '')[:24]}"), 1, new_x=XPos.RIGHT, new_y=YPos.TOP, fill=True)
        pdf.cell(30, 7.5, f"${c_lote:,.2f} ", 1, new_x=XPos.RIGHT, new_y=YPos.TOP, align="R", fill=True)
        pdf.cell(26, 7.5, f"${v_lote:,.2f} ", 1, new_x=XPos.RIGHT, new_y=YPos.TOP, align="R", fill=True)
        pdf.set_font("helvetica", "B", 8)
        pdf.cell(30, 7.5, f"${g_lote:,.2f} ", 1, new_x=XPos.RIGHT, new_y=YPos.TOP, align="R", fill=True)
        pdf.set_font("helvetica", "", 8)
        pdf.cell(25, 7.5, f"${float(sr['Precio DiDi ($)']):,.2f} ", 1, new_x=XPos.RIGHT, new_y=YPos.TOP, align="R", fill=True)
        pdf.cell(25, 7.5, f"${float(sr['Neto DiDi tras Imp. ($)']):,.2f} ", 1, new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="R", fill=True)

    # Notas y alertas
    pdf.ln(4)
    pdf.set_x(14)
    pdf.set_font("helvetica", "", 8)
    pdf.set_text_color(*COLOR_CAFE_OSCURO)
    pdf.multi_cell(
        182, 4.8,
        texto_pdf_seguro(
            f"Nota CFO: C.REAL incluye Base + Toppings (con merma) + Empaque (${costo_emp_ind:.2f}) + Horneo/MO variable (${res_op.get('costo_var_prod_rol', 0):.2f}). "
            f"C.CONS usa recargo panadero. Los gastos fijos (${fijos_mes:,.2f}/mes) se cubren con el punto de equilibrio ({pe_mes} roles/mes)."
        ),
    )

    if alertas_perdida:
        pdf.ln(2)
        pdf.set_x(14)
        pdf.set_font("helvetica", "B", 8.5)
        pdf.set_text_color(*COLOR_ROSA)
        pdf.cell(182, 5.5, "ALERTAS DE MARGEN / PERDIDA DETECTADAS:", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_font("helvetica", "", 8)
        pdf.set_text_color(*COLOR_CAFE_OSCURO)
        for al in alertas_perdida[:6]:
            pdf.set_x(16)
            pdf.cell(180, 5, texto_pdf_seguro(f"- {al}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    return bytes(pdf.output())


def generar_pdf_estados_financieros_cfo(
    periodo_txt, fecha_corte_txt, pnl_rows, bal_activos, bal_pasivos,
    bal_capital, bal_totales, flujo_rows, pe_info
):
    """
    Genera el paquete PDF profesional de Estados Financieros (Fase 3 CFO):
    Página 1: Estado de Resultados (P&L) + Punto de Equilibrio.
    Página 2: Balance General (con validador ACTIVO = PASIVO + CAPITAL) + Flujo de Efectivo.
    """
    pdf = TicketQueRollo()
    pdf.set_auto_page_break(auto=True, margin=14)

    # --- PÁGINA 1: ESTADO DE RESULTADOS (P&L) ---
    pdf.add_page()
    pdf.dibujar_fondo_y_encabezado(f"ESTADOS FINANCIEROS CFO - {periodo_txt.upper()}")

    pdf.set_xy(14, 54)
    pdf.set_font("helvetica", "B", 9.5)
    pdf.set_text_color(*COLOR_CAFE_OSCURO)
    pdf.cell(
        182, 6,
        texto_pdf_seguro(f"Periodo: {periodo_txt}  |  Fecha de corte: {fecha_corte_txt}"),
        new_x=XPos.LMARGIN, new_y=YPos.NEXT,
    )

    pdf.ln(2)
    pdf.set_x(14)
    pdf.set_font("helvetica", "B", 11)
    pdf.cell(182, 7, "1. ESTADO DE RESULTADOS (P&L)", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    pdf.set_fill_color(*COLOR_CANELA)
    pdf.set_text_color(*COLOR_BLANCO)
    pdf.set_draw_color(*COLOR_CAFE_OSCURO)
    pdf.set_line_width(0.5)
    pdf.set_font("helvetica", "B", 8.5)
    pdf.set_x(14)
    pdf.cell(112, 8, " CONCEPTO", 1, new_x=XPos.RIGHT, new_y=YPos.TOP, fill=True)
    pdf.cell(40, 8, "MONTO ($ MXN)", 1, new_x=XPos.RIGHT, new_y=YPos.TOP, align="R", fill=True)
    pdf.cell(30, 8, "% VENTAS", 1, new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="R", fill=True)

    for idx_r, row in enumerate(pnl_rows):
        es_tot = bool(row.get("es_total", False))
        bg = COLOR_ROSA_CLARO if es_tot else (COLOR_BLANCO if idx_r % 2 == 0 else COLOR_CREMA)
        pdf.set_fill_color(*bg)
        pdf.set_text_color(*COLOR_CAFE_OSCURO)
        pdf.set_font("helvetica", "B" if es_tot else "", 8.3)
        pdf.set_x(14)
        pdf.cell(112, 7, texto_pdf_seguro(f" {row['Concepto']}"[:62]), 1, new_x=XPos.RIGHT, new_y=YPos.TOP, fill=True)
        pdf.cell(40, 7, f"${float(row['Monto ($ MXN)']):,.2f} ", 1, new_x=XPos.RIGHT, new_y=YPos.TOP, align="R", fill=True)
        pdf.cell(30, 7, f"{float(row['% Ventas Netas']):.1f}% ", 1, new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="R", fill=True)

    # Punto de Equilibrio al pie de Página 1
    pdf.ln(5)
    pdf.set_x(14)
    pdf.set_font("helvetica", "B", 10)
    pdf.set_text_color(*COLOR_ROSA)
    pdf.cell(
        182, 6.5,
        texto_pdf_seguro(
            f"PUNTO DE EQUILIBRIO: {pe_info.get('roles_mes', 0)} roles/mes ({pe_info.get('roles_dia', 0)} roles/dia) | "
            f"Ventas req.: ${pe_info.get('ventas_mes', 0):,.2f}/mes | Margen contrib. prom.: ${pe_info.get('mc_unit', 0):,.2f}/rol"
        ),
        new_x=XPos.LMARGIN, new_y=YPos.NEXT,
    )

    # --- PÁGINA 2: BALANCE GENERAL Y FLUJO DE EFECTIVO ---
    pdf.add_page()
    pdf.dibujar_fondo_y_encabezado(f"BALANCE GENERAL Y FLUJO DE EFECTIVO - {fecha_corte_txt}")

    pdf.set_xy(14, 54)
    pdf.set_font("helvetica", "B", 11)
    pdf.set_text_color(*COLOR_CAFE_OSCURO)
    pdf.cell(182, 7, "2. BALANCE GENERAL (SITUACION FINANCIERA)", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def _tabla_bloque_bal(titulo, filas_b, color_hdr):
        pdf.set_fill_color(*color_hdr)
        pdf.set_text_color(*COLOR_BLANCO)
        pdf.set_font("helvetica", "B", 8.5)
        pdf.set_x(14)
        pdf.cell(132, 7.5, texto_pdf_seguro(f" {titulo}"), 1, new_x=XPos.RIGHT, new_y=YPos.TOP, fill=True)
        pdf.cell(50, 7.5, "SALDO ($ MXN)", 1, new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="R", fill=True)
        for j, fb in enumerate(filas_b):
            es_t = bool(fb.get("es_total", False))
            pdf.set_fill_color(*(COLOR_MENTA if es_t else (COLOR_BLANCO if j % 2 == 0 else COLOR_CREMA)))
            pdf.set_text_color(*COLOR_CAFE_OSCURO)
            pdf.set_font("helvetica", "B" if es_t else "", 8.2)
            pdf.set_x(14)
            pdf.cell(132, 6.8, texto_pdf_seguro(f" {fb['Cuenta']}"[:68]), 1, new_x=XPos.RIGHT, new_y=YPos.TOP, fill=True)
            pdf.cell(50, 6.8, f"${float(fb['Monto ($ MXN)']):,.2f} ", 1, new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="R", fill=True)

    _tabla_bloque_bal("ACTIVO", bal_activos, COLOR_CANELA)
    pdf.ln(2.5)
    _tabla_bloque_bal("PASIVO", bal_pasivos, COLOR_ROSA)
    pdf.ln(2.5)
    _tabla_bloque_bal("CAPITAL CONTABLE", bal_capital, COLOR_CAFE_OSCURO)

    diff_ec = float(bal_totales.get("diferencia", 0.0))
    estado_ec = "ECUACION CONTABLE CUADRADA (ACTIVO = PASIVO + CAPITAL)" if abs(diff_ec) < 1.0 else f"DIFERENCIA DE APERTURA / AJUSTE DETECTADA: ${diff_ec:,.2f}"
    pdf.ln(3)
    pdf.set_x(14)
    pdf.set_font("helvetica", "B", 9)
    pdf.set_text_color(*(COLOR_CAFE_OSCURO if abs(diff_ec) < 1.0 else COLOR_ROSA))
    pdf.cell(
        182, 6.5,
        texto_pdf_seguro(
            f"ACTIVO: ${bal_totales.get('total_activo', 0):,.2f}  |  PASIVO + CAPITAL: ${bal_totales.get('pasivo_mas_capital', 0):,.2f}  |  {estado_ec}"
        ),
        new_x=XPos.LMARGIN, new_y=YPos.NEXT,
    )

    # Flujo de Efectivo
    pdf.ln(4)
    pdf.set_x(14)
    pdf.set_font("helvetica", "B", 11)
    pdf.set_text_color(*COLOR_CAFE_OSCURO)
    pdf.cell(182, 7, "3. ESTADO DE FLUJO DE EFECTIVO (UTILIDAD VS. LIQUIDEZ)", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    _tabla_bloque_bal("FLUJO DE EFECTIVO DEL PERIODO", flujo_rows, COLOR_CANELA)

    return bytes(pdf.output())
