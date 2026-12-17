import json
import math
import datetime
import pandas as pd
import streamlit as st

from config import (
    PRODUCTO_BASE,
    PRECIO_PIEZA_DEFAULT,
    PRECIO_CAFE_INDIVIDUAL,
    PRECIO_PROMO_COMBO,
    DATOS_TRANSFERENCIA,
    HEX_CANELA,
    HEX_ROSA,
    HEX_LILA,
    HEX_CAFE,
    SABORES_MENU,
    SABORES_CAFE,
    EQUIPO_QUERROLLO,
    CANALES_VENTA,
    qr_base64,
    boton_info,
)
from db_sheets import (
    obtener_df,
    obtener_carta_dinamica,
    obtener_ventas_historial,
    normalizar_folio,
    generar_codigo_transferencia,
    ejecutar_con_reintento,
    ajustar_stock_hoja,
    ajustar_stock_sabores_lote,
    asegurar_columnas_ventas,
    descontar_empaque_regla,
    registrar_ledger,
    registrar_entrega_custodia,
    calcular_custodia_equipo,
    calcular_resumen_stock_global,
    obtener_ultimo_desglose_vendedor,
    construir_link_whatsapp,
    construir_link_whatsapp_datos_transferencia,
)
from pdf_utils import generar_pdf_ticket
from mod_costeo import (
    obtener_resumen_motor_costeo,
    calcular_cogs_venta_real,
    calcular_costo_merma_real,
)


def _render_tarjeta_ticket_pasos(tk):
    """Muestra la guía clara de Paso 1 (Descargar Ticket) y Paso 2 (Enviar por WhatsApp)."""
    st.markdown(
        f"""
        <div class="qr-wa-box">
            <div style="font-weight:900; font-size:1.05rem; color:{HEX_CAFE}; margin-bottom:4px;">
                🎉 {tk['msg']}
            </div>
            <div style="font-size:0.86rem; color:#55443C; font-weight:600;">
                Sigue estos 2 pasos para entregarle su comprobante al cliente:
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    c_p1, c_p2, c_p3 = st.columns([1.45, 1.45, 0.65])
    with c_p1:
        st.markdown("<div class='qr-step-pill'>PASO 1 • DESCARGAR TICKET</div>", unsafe_allow_html=True)
        st.download_button(
            label=f"📥 DESCARGAR TICKET #{tk['folio']} (PDF)",
            data=tk["pdf"],
            file_name=f"ticket_{tk['folio']}.pdf",
            mime="application/pdf",
            type="primary",
            use_container_width=True,
        )
    with c_p2:
        st.markdown("<div class='qr-step-pill'>PASO 2 • ENVIAR AL CLIENTE</div>", unsafe_allow_html=True)
        st.markdown(
            f'<a href="{tk["wa_url"]}" target="_blank" class="qr-wa-btn">📲 ABRIR WHATSAPP Y ADJUNTAR PDF</a>',
            unsafe_allow_html=True,
        )
    with c_p3:
        st.markdown("<div class='qr-step-pill'>LISTO</div>", unsafe_allow_html=True)
        if st.button("✖️ Ocultar", use_container_width=True):
            st.session_state.pop("ultimo_ticket", None)
            st.rerun()


# ==========================================
#          PESTAÑA 1: PUNTO DE VENTA
# ==========================================
def render_tab_ventas(ctx):
    sheet_inv = ctx["sheet_inv"]
    sheet_v = ctx["sheet_v"]
    sheet_entregas = ctx["sheet_entregas"]
    stock_bodega_sabores = ctx["stock_bodega_sabores"]
    es_admin = ctx["es_admin"]
    es_produccion = ctx["es_produccion"]
    usuario_actual = ctx["user_name"]
    carta_din = obtener_carta_dinamica()
    sabores_activos = carta_din["activos"]
    sabores_todos = carta_din["todos"]
    precios_sabores = carta_din["precios"]

    if st.session_state.pop("reset_pos_flag", False):
        st.session_state["pos_cliente"] = ""
        st.session_state["pos_wa"] = ""
        st.session_state["pos_lugar_entrega"] = ""
        st.session_state["pos_metodo"] = "Efectivo"
        st.session_state["pos_estado"] = "ACTIVA"
        st.session_state["pos_pago_con"] = 0
        st.session_state["pos_transf_ok"] = False
        st.session_state["pos_canal"] = "Mostrador"
        st.session_state["pos_empaque"] = "Individual"
        st.session_state["pos_descuento"] = 0.0
        st.session_state["pos_envio_cobrado"] = 0.0
        st.session_state["pos_tipo_pedido"] = "⚡ Venta Inmediata (De mi stock en mano)"
        st.session_state["pos_tx_id"] = datetime.datetime.now().strftime("%Y%m%d%H%M%S%f")
        st.session_state["pos_ref_transfer"] = generar_codigo_transferencia()
        for s in sabores_todos:
            st.session_state[f"qty_rol_{s}"] = 0
        for cf in SABORES_CAFE:
            st.session_state[f"qty_cafe_{cf}"] = 0
        st.session_state["qty_combos"] = 0
        st.session_state["combo_rol_sel"] = sabores_activos[0]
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
    h_col1.subheader(f"💰 Punto de Venta — Atiende: {usuario_actual}")
    with h_col2:
        boton_info(
            "Cobro en 2 pasos (Cero enredos)",
            "1. Izquierda: elige los sabores con + y -.\n"
            "2. Derecha: elige si se paga hoy o queda como Apartado (Pago Pendiente).\n"
            "• Si es Apartado, anota dónde se entregará; aparecerá abajo en 'Pedidos Apartados Pendientes' para cobrarlo cuando lo entregues o cancelarlo y recuperar tus roles."
        )

    df_ent_live = obtener_df("Entregas")
    custodia_live = calcular_custodia_equipo(df_ent_live)
    resumen_stock = calcular_resumen_stock_global(stock_bodega_sabores, custodia_live)
    motor_costeo = obtener_resumen_motor_costeo()
    cfg_cfo = motor_costeo["cfg"]
    empaques_activos = [e["Tipo_Empaque"] for e in motor_costeo["res_emp_lista"] if e["Activo"]] or ["Individual"]
    mi_custodia = custodia_live.get(usuario_actual, {})
    mis_roles_en_mano = mi_custodia.get("en_mano", 0)
    mis_sabores_en_mano = mi_custodia.get("sabores_en_mano", {})
    mis_pendientes_aceptar = mi_custodia.get("pendientes_aceptar", 0)
    mis_recibidos = mi_custodia.get("recibidos", 0)
    mis_vendidos = mi_custodia.get("vendidos", 0)
    ultimo_desglose = obtener_ultimo_desglose_vendedor(df_ent_live, usuario_actual)

    # --- SEMÁFORO DE STOCK (EN MI MANO, BODEGA CENTRAL Y STOCK TOTAL) ---
    if mis_roles_en_mano <= 0:
        bg_mano, ico_mano, msg_mano = "#FFD6D6", "🔴", "SIN ROLES EN MANO — Confirma entregas o haz pedido anticipado"
    elif mis_roles_en_mano <= 3:
        bg_mano, ico_mano, msg_mano = "#FFD6A5", "🟠", f"QUEDAN POCOS — {mis_roles_en_mano} rol(es) en tu mano"
    else:
        bg_mano, ico_mano, msg_mano = "#CAFFBF", "🟢", f"EN TU MANO: {mis_roles_en_mano} roles"

    b_col1, b_col2, b_col3 = st.columns(3)
    with b_col1:
        st.markdown(f"<div class='qr-badge' style='background:{bg_mano};'>{ico_mano} {msg_mano}</div>", unsafe_allow_html=True)
    with b_col2:
        color_bod = "#CAFFBF" if resumen_stock["bodega"] > 6 else ("#FFD6A5" if resumen_stock["bodega"] > 0 else "#FFADAD")
        st.markdown(f"<div class='qr-badge' style='background:{color_bod};'>🏭 BODEGA CENTRAL: {resumen_stock['bodega']} roles</div>", unsafe_allow_html=True)
    with b_col3:
        st.markdown(f"<div class='qr-badge' style='background:#D4F8E8;'>🥐 STOCK TOTAL: {resumen_stock['total']} roles</div>", unsafe_allow_html=True)

    # --- VISIBILIDAD EN VIVO DE CUÁNTOS ROLES TIENE CADA INTEGRANTE Y POR SABOR ---
    with st.expander("👥 Ver stock en vivo por sabor y por integrante", expanded=False):
        st.markdown("**🥐 Stock Total Separado por Sabor:**")
        filas_sabor_global = [
            {
                "Sabor": s,
                "Precio": f"${precios_sabores.get(s, PRECIO_PIEZA_DEFAULT):,.0f}",
                "🏭 Bodega Central": resumen_stock["por_sabor_bodega"].get(s, 0),
                "🎒 En Manos del Equipo": resumen_stock["por_sabor_equipo"].get(s, 0),
                "📦 Por Confirmar": resumen_stock["por_sabor_transito"].get(s, 0),
                "🥐 Stock Total": resumen_stock["por_sabor_total"].get(s, 0),
            }
            for s in sabores_activos
        ]
        st.dataframe(pd.DataFrame(filas_sabor_global), use_container_width=True, hide_index=True)

        st.markdown("**👥 Quién tiene roles ahora:**")
        filas_stock_eq = [{
            "Ubicación / Integrante": "🏭 Bodega Central (Sin asignar)",
            "Roles Disponibles": resumen_stock["bodega"],
            "En Tránsito (Por confirmar)": 0,
            "Desglose por Sabor": ", ".join(
                f"{c} {s.replace('Rol ', '')}" for s, c in resumen_stock["por_sabor_bodega"].items() if c > 0
            ) or "—",
        }]
        for integrante, d in custodia_live.items():
            if d["en_mano"] > 0 or d["pendientes_aceptar"] > 0:
                desglose_u = ", ".join(
                    f"{c} {s.replace('Rol ', '')}" for s, c in d.get("sabores_en_mano", {}).items() if c > 0
                ) or "—"
                filas_stock_eq.append({
                    "Ubicación / Integrante": f"🎒 {integrante}",
                    "Roles Disponibles": d["en_mano"],
                    "En Tránsito (Por confirmar)": d["pendientes_aceptar"],
                    "Desglose por Sabor": desglose_u,
                })
        st.dataframe(pd.DataFrame(filas_stock_eq), use_container_width=True, hide_index=True)
        st.caption(
            f"**Fórmula Stock Total:** Bodega Central ({resumen_stock['bodega']}) + "
            f"En manos del equipo ({resumen_stock['en_manos']}) + "
            f"En tránsito ({resumen_stock['en_transito']}) = **{resumen_stock['total']} roles**."
        )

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

    # --- GUÍA DE 2 PASOS PARA TICKET Y WHATSAPP ---
    if st.session_state.get("ultimo_ticket"):
        _render_tarjeta_ticket_pasos(st.session_state["ultimo_ticket"])

    # --- COLUMNAS DEL POS ---
    col_izq, col_der = st.columns([1.25, 1.05])
    with col_izq:
        st.markdown("<div class='qr-step-pill'>PASO 1 • CLIENTE Y PRODUCTOS</div>", unsafe_allow_html=True)
        tipo_pedido_pos = st.radio(
            "📌 Modalidad del Pedido:",
            ["⚡ Venta Inmediata (De mi stock en mano)", "📅 Pedido Anticipado a Cocina (Para otro día)"],
            horizontal=True,
            key="pos_tipo_pedido",
        )
        es_pedido_anticipado = tipo_pedido_pos.startswith("📅")

        c_cli, c_wa = st.columns(2)
        cliente_input = c_cli.text_input("👤 Nombre del Cliente", placeholder="Ej. Andrea o Mostrador", key="pos_cliente")
        telefono_wa_input = c_wa.text_input("📱 WhatsApp (Opcional)", placeholder="Ej. 9931234567", key="pos_wa")

        if es_pedido_anticipado:
            fecha_entrega_encargo = st.text_input("🗓️ Fecha, hora y lugar en que lo quiere:", placeholder="Ej. Mañana lunes 11:00 am en Edificio B")
        else:
            fecha_entrega_encargo = ""

        st.markdown("#### 🥐 Roles Individuales (Precios del Menú Activo)")
        cols_roles = st.columns(2)
        items_a_cobrar = []
        for idx_r, sab in enumerate(sabores_activos):
            precio_sab = float(precios_sabores.get(sab, PRECIO_PIEZA_DEFAULT))
            en_mano_s = mis_sabores_en_mano.get(sab, 0)
            sufijo_mano = f" • en mano: {en_mano_s}" if en_mano_s > 0 else ""
            etiqueta_s = f"{sab.replace('Rol ', '')} (${precio_sab:,.0f}{sufijo_mano})"
            with (cols_roles[0] if idx_r % 2 == 0 else cols_roles[1]):
                q_r = st.number_input(etiqueta_s, min_value=0, step=1, key=f"qty_rol_{sab}")
                if q_r > 0:
                    items_a_cobrar.append({
                        "desc": sab,
                        "cant": int(q_r),
                        "precio_unit": precio_sab,
                        "subtotal": float(q_r * precio_sab),
                        "roles": int(q_r),
                    })

        with st.expander("☕ Promo Rol + Café (desde $95) y Cafés Individuales ($55)", expanded=False):
            st.markdown("**Promo Combo: 1 Rol + 1 Café (base $95 + diferencia si es sabor premium)**")
            cc1, cc2, cc3 = st.columns([1.3, 1.3, 0.9])
            if st.session_state.get("combo_rol_sel") not in sabores_activos:
                st.session_state["combo_rol_sel"] = sabores_activos[0]
            c_rol_sel = cc1.selectbox("Rol del combo", sabores_activos, key="combo_rol_sel")
            c_cafe_sel = cc2.selectbox("Café del combo", SABORES_CAFE, key="combo_cafe_sel")
            precio_rol_combo = float(precios_sabores.get(c_rol_sel, PRECIO_PIEZA_DEFAULT))
            precio_combo_real = PRECIO_PROMO_COMBO + max(0.0, precio_rol_combo - PRECIO_PIEZA_DEFAULT)
            q_combo = cc3.number_input(f"Combos (${precio_combo_real:,.0f})", min_value=0, step=1, key="qty_combos")
            if q_combo > 0:
                items_a_cobrar.append({
                    "desc": f"Promo ({c_rol_sel} + {c_cafe_sel})",
                    "cant": int(q_combo),
                    "precio_unit": precio_combo_real,
                    "subtotal": float(q_combo * precio_combo_real),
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

        with st.expander("🚚 Canal, Empaque, Envío y Descuento (Opcional — Mostrador por defecto)", expanded=False):
            ce1, ce2 = st.columns(2)
            canal_venta = ce1.selectbox("Canal de venta:", CANALES_VENTA, key="pos_canal")
            empaque_sel = ce2.selectbox("Presentación / Empaque:", empaques_activos, key="pos_empaque")
            ce3, ce4 = st.columns(2)
            descuento_pos = float(ce3.number_input("Descuento / Promo ($)", min_value=0.0, step=5.0, key="pos_descuento"))
            default_envio = float(cfg_cfo.get("reparto_tarifa_cobrada", 35.0)) if canal_venta == "Envío Propio" else 0.0
            envio_cobrado_pos = float(ce4.number_input("Tarifa de envío cobrada ($)", min_value=0.0, step=5.0, value=default_envio, key="pos_envio_cobrado"))
            if canal_venta != "Mostrador" or descuento_pos > 0 or envio_cobrado_pos > 0:
                st.caption(f"Canal: **{canal_venta}** | Empaque: **{empaque_sel}** | Envío: +${envio_cobrado_pos:,.0f} | Desc: -${descuento_pos:,.0f}")

    subtotal_productos = sum(it["subtotal"] for it in items_a_cobrar)
    total_venta = max(0.0, subtotal_productos - descuento_pos + envio_cobrado_pos)
    unidades_roles_descontar = sum(it["roles"] for it in items_a_cobrar)
    total_articulos = sum(it["cant"] for it in items_a_cobrar)
    resumen_productos_str = " + ".join(f"{it['cant']}x {it['desc']}" for it in items_a_cobrar) if items_a_cobrar else "Selecciona productos a la izquierda"
    precio_promedio = total_venta / total_articulos if total_articulos > 0 else 0.0

    # --- COLUMNA DERECHA: PASO 2 (TOTAL + COBRO O APARTADO) ---
    with col_der:
        st.markdown("<div class='qr-step-pill'>PASO 2 • TOTAL Y COBRO</div>", unsafe_allow_html=True)

        estado_prev = st.session_state.get("pos_estado", "ACTIVA")
        metodo_prev = st.session_state.get("pos_metodo", "Efectivo")
        transf_ok_prev = st.session_state.get("pos_transf_ok", False)

        if es_pedido_anticipado:
            bg_total, txt_total, etiqueta_total = HEX_LILA, HEX_CAFE, "📅 PEDIDO ANTICIPADO A COCINA"
        elif estado_prev == "APARTADO":
            bg_total, txt_total, etiqueta_total = HEX_LILA, HEX_CAFE, "⏳ APARTADO (PAGO PENDIENTE)"
        elif metodo_prev == "Transferencia" and not transf_ok_prev:
            bg_total, txt_total, etiqueta_total = HEX_LILA, HEX_CAFE, "⏳ TRANSFERENCIA POR VERIFICAR"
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

        estado_pedido = "APARTADO"
        if not es_pedido_anticipado:
            estado_pedido = st.radio(
                "📌 ¿El cliente paga ahorita o lo aparta?",
                ["ACTIVA", "APARTADO"],
                format_func=lambda x: "✅ Cobrar hoy" if x == "ACTIVA" else "⏳ Apartado (Pago Pendiente)",
                horizontal=True,
                key="pos_estado",
            )

        estado_real_guardar = estado_pedido
        metodo_pago = "Pago Pendiente"
        ref_transfer_actual = ""
        lugar_entrega_actual = ""
        pago_con = 0.0
        cambio = 0.0

        # --- SI ES APARTADO: NO PIDE MÉTODO DE PAGO; PIDE LUGAR/HORA DE ENTREGA ---
        if not es_pedido_anticipado and estado_pedido == "APARTADO":
            lugar_entrega_actual = st.text_input(
                "📍 ¿Dónde y a qué hora se entrega este apartado?",
                placeholder="Ej. Edificio D, salón 204 a las 12:30 pm",
                key="pos_lugar_entrega",
            )
            st.info(
                "⏳ Se guardará como **Pago Pendiente** en la sección **📌 Pedidos Apartados Pendientes** de abajo. "
                "Cuando el cliente pague, ahí eliges el método de pago y cobras (o cancelas para recuperar tus roles)."
            )

        # --- SI SE COBRA HOY: PIDE MÉTODO DE PAGO ---
        elif not es_pedido_anticipado and estado_pedido == "ACTIVA":
            metodo_pago = st.radio(
                "💳 ¿Cómo paga el cliente?",
                ["Efectivo", "Transferencia", "Tarjeta de crédito/débito"],
                format_func=lambda x: {"Efectivo": "💵 Efectivo", "Transferencia": "📲 Transferencia", "Tarjeta de crédito/débito": "💳 Tarjeta"}.get(x, x),
                horizontal=True,
                key="pos_metodo",
            )

            if metodo_pago == "Transferencia":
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
                    st.button("🔄 Otro", on_click=regenerar_ref_transfer, use_container_width=True)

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

                wa_datos_url = construir_link_whatsapp_datos_transferencia(
                    telefono_wa_input,
                    cliente_input,
                    total_venta,
                    ref_transfer=ref_transfer_actual,
                    producto=resumen_productos_str if items_a_cobrar else "",
                )
                st.markdown(
                    f'<a href="{wa_datos_url}" target="_blank" class="qr-wa-btn" style="margin-bottom:10px;">📲 ENVIAR CLABE Y MONTO POR WHATSAPP</a>',
                    unsafe_allow_html=True,
                )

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
                    st.info("⏳ Sin verificar aún: bajará a **Pedidos Apartados** hasta que confirmes que cayó.")
                else:
                    pago_con = total_venta

            elif metodo_pago == "Efectivo" and total_venta > 0:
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
            else:
                pago_con = total_venta

        # --- BOTÓN PRINCIPAL DE REGISTRO ---
        if es_pedido_anticipado:
            st.info("📅 Este pedido se enviará a **Cocina / Producción** como solicitud pendiente para otro día.")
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
                        registrar_entrega_custodia(
                            sheet_entregas,
                            tipo="PEDIDO_ANTICIPADO",
                            entrega_de=usuario_actual,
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
            label_btn = "⏳ GUARDAR APARTADO (PAGO PENDIENTE)" if estado_real_guardar == "APARTADO" else "✅ REGISTRAR VENTA COBRADA"
            if st.button(label_btn, type="primary", use_container_width=True):
                if not items_a_cobrar:
                    st.error("Selecciona al menos 1 producto antes de continuar.")
                elif estado_real_guardar == "APARTADO" and not cliente_input.strip():
                    st.error("Para un apartado escribe el nombre del cliente para saber de quién es.")
                elif st.session_state["pos_tx_id"] == st.session_state.get("last_processed_tx_id"):
                    st.warning("⏳ Operación ya procesada (protección anti-doble clic activa).")
                elif unidades_roles_descontar > mis_roles_en_mano:
                    st.error(
                        f"🚫 No puedes vender/apartar {unidades_roles_descontar} rol(es) porque solo tienes **{mis_roles_en_mano} confirmado(s)** en tu mano. "
                        f"Confirma entregas en **🤝 ENTREGAS Y CUSTODIA** o usa **Pedido Anticipado**."
                    )
                else:
                    st.session_state["last_processed_tx_id"] = st.session_state["pos_tx_id"]
                    ahora = datetime.datetime.now()
                    semana_txt = f"Semana {ahora.isocalendar()[1]}"
                    folio = ahora.strftime("%Y%m%d%H%M%S")
                    fecha_completa = ahora.strftime("%d/%m/%Y %H:%M:%S")
                    nuevo_stock_total_est = max(0, resumen_stock["total"] - unidades_roles_descontar)

                    if sheet_v:
                        try:
                            # Cálculo contable automático (Fase 2): COGS Real, Comisión de Canal y Cuenta Destino
                            asegurar_columnas_ventas(sheet_v)
                            cogs_real_venta = calcular_cogs_venta_real(items_a_cobrar, empaque_sel, motor_costeo)

                            comision_canal = 0.0
                            if canal_venta == "DiDi Food":
                                comision_canal = round(total_venta * 0.30, 2)
                            elif canal_venta == "Uber Eats":
                                comision_canal = round(total_venta * 0.30, 2)
                            elif estado_real_guardar == "ACTIVA" and metodo_pago == "Tarjeta de crédito/débito":
                                comision_canal = round(total_venta * (float(cfg_cfo.get("comision_terminal_pct", 3.5)) / 100.0), 2)

                            if estado_real_guardar == "APARTADO":
                                cuenta_destino = "Por_Cobrar"
                            elif canal_venta in ("DiDi Food", "Uber Eats") or metodo_pago == "Tarjeta de crédito/débito":
                                cuenta_destino = "Saldo_Por_Liberar"
                            elif metodo_pago == "Transferencia":
                                cuenta_destino = "Banco"
                            else:
                                cuenta_destino = "Caja_Chica"

                            # Si el empaque es de combo (Caja_4 / Caja_6), descuenta la caja del almacén (no estricto)
                            if empaque_sel != "Individual" and unidades_roles_descontar > 0:
                                emp_meta = motor_costeo["mapa_empaques"].get(empaque_sel.lower(), {})
                                roles_x_c = max(1, int(emp_meta.get("Roles", 4)))
                                num_cajas = max(1, math.ceil(unidades_roles_descontar / float(roles_x_c)))
                                descontar_empaque_regla(sheet_inv, motor_costeo["df_empaques"], empaque_sel, num_cajas)

                            # NOTA DE CONTABILIDAD DE STOCK:
                            # Los roles ya salieron de Bodega Central cuando se entregaron al vendedor.
                            # Aquí se descuentan únicamente de la custodia del vendedor (VENTA_VENDEDOR).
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
                                    nuevo_stock_total_est,
                                    metodo_pago,
                                    pago_con,
                                    estado_real_guardar,
                                    resumen_productos_str,
                                    usuario_actual,
                                    ref_transfer_actual,
                                    lugar_entrega_actual.strip(),
                                    canal_venta,
                                    round(descuento_pos, 2),
                                    comision_canal,
                                    round(envio_cobrado_pos, 2),
                                    empaque_sel,
                                    cogs_real_venta,
                                    cuenta_destino,
                                    json.dumps(items_a_cobrar, ensure_ascii=False),
                                ],
                            )

                            if sheet_entregas and (unidades_roles_descontar > 0 or (metodo_pago == "Efectivo" and estado_real_guardar == "ACTIVA")):
                                efectivo_cobrado = total_venta if (metodo_pago == "Efectivo" and estado_real_guardar == "ACTIVA") else 0.0
                                nota_ent_v = f"Folio #{folio} ({metodo_pago})" + (f" | Ref: {ref_transfer_actual}" if ref_transfer_actual else "")
                                registrar_entrega_custodia(
                                    sheet_entregas,
                                    tipo="VENTA_VENDEDOR",
                                    entrega_de=usuario_actual,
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
                                atendio=usuario_actual, ref_transfer=ref_transfer_actual,
                                lugar_entrega=lugar_entrega_actual.strip(),
                            )
                            wa_link = construir_link_whatsapp(
                                telefono_wa_input, folio, cliente_input,
                                total_venta, metodo_pago, estado_real_guardar,
                                resumen_productos_str, ref_transfer=ref_transfer_actual,
                                lugar_entrega=lugar_entrega_actual.strip(),
                            )
                            ref_msg = f" | Concepto: {ref_transfer_actual}" if ref_transfer_actual else ""
                            st.session_state["ultimo_ticket"] = {
                                "folio": folio,
                                "pdf": pdf_bytes,
                                "wa_url": wa_link,
                                "msg": f"Folio #{folio} guardado como {estado_real_guardar}{ref_msg}",
                            }
                            st.toast(f"🥐 ¡Folio #{folio} registrado!", icon="✅")
                            solicitar_limpieza_pos()
                            st.cache_data.clear()
                            st.rerun()
                        except Exception as e:
                            st.session_state["last_processed_tx_id"] = None
                            st.error(f"❌ Error escribiendo en Google Sheets: {e}")

        st.button("🧹 LIMPIAR CAMPOS", on_click=solicitar_limpieza_pos, use_container_width=True)

    # ==============================================================
    #   SECCIÓN NUEVA: PEDIDOS APARTADOS PENDIENTES (COBRAR / CANCELAR)
    # ==============================================================
    st.divider()
    ap_h1, ap_h2 = st.columns([8, 1])
    ap_h1.subheader("📌 Pedidos Apartados Pendientes")
    with ap_h2:
        boton_info(
            "Gestión de Apartados",
            "Aquí aparecen todos los pedidos que quedaron apartados (Pago Pendiente).\n"
            "• Al cobrarlo: eliges el método de pago real (Efectivo/Transferencia/Tarjeta), calculas el cambio y se genera el ticket PAGADO.\n"
            "• Al cancelarlo: el pedido se marca CANCELADO y los roles regresan de inmediato al stock en mano del empleado."
        )

    todos_vals = obtener_ventas_historial()
    filas_apartados = []
    if len(todos_vals) > 1:
        for row_idx, fila in enumerate(todos_vals[1:], start=2):
            f_pad = list(fila)
            while len(f_pad) < 15:
                f_pad.append("")
            if str(f_pad[10]).strip().upper() == "APARTADO":
                filas_apartados.append((row_idx, f_pad))

    if filas_apartados:
        if es_admin or es_produccion:
            ver_todos_ap = st.toggle("Ver apartados de todo el equipo", value=True, key="toggle_ver_ap")
        else:
            ver_todos_ap = st.toggle("Ver también apartados de otros compañeros", value=False, key="toggle_ver_ap")

        ap_filtrados = [
            (r_i, f_p) for (r_i, f_p) in reversed(filas_apartados)
            if ver_todos_ap or (str(f_p[12]).strip() == usuario_actual)
        ]

        if not ap_filtrados:
            st.info("No tienes apartados pendientes en este momento.")
        else:
            for row_idx_ap, f_ap in ap_filtrados:
                f_folio = normalizar_folio(f_ap[0])
                f_sem = f_ap[1]
                f_fecha = f_ap[2]
                f_cli = f_ap[3] or "Cliente"
                f_cant = int(float(str(f_ap[4]).replace(",", "") or 0))
                f_tot = float(str(f_ap[5]).replace("$", "").replace(",", "") or 0.0)
                f_prom = float(str(f_ap[6]).replace("$", "").replace(",", "") or (f_tot / max(1, f_cant)))
                f_mp_actual = f_ap[8] or "Pago Pendiente"
                f_prod = f_ap[11] or "Rol Clásico"
                f_vend = f_ap[12] or "Sin firma"
                f_ref = f_ap[13]
                f_lugar = f_ap[14]

                lugar_html = f"<div><b>📍 Entrega:</b> {f_lugar}</div>" if f_lugar else ""
                ref_html = f"<div><b>🔑 Concepto previo:</b> <code>{f_ref}</code></div>" if f_ref else ""

                st.markdown(
                    f"""
                    <div class="qr-apartado-card">
                        <div style="display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px;">
                            <span style="font-weight:900; font-size:1.05rem; color:{HEX_CAFE};">
                                ⏳ #{f_folio} — {f_cli}
                            </span>
                            <span style="font-weight:900; font-size:1.15rem; color:{HEX_CANELA};">
                                ${int(round(f_tot)):,} ({f_mp_actual})
                            </span>
                        </div>
                        <div style="font-size:0.9rem; margin-top:4px;"><b>🥐 Pedido:</b> {f_prod}</div>
                        <div style="font-size:0.85rem; color:#55443C;">
                            <b>👤 Vendedor:</b> {f_vend} &nbsp;|&nbsp; <b>🕒 Registrado:</b> {f_fecha}
                        </div>
                        {lugar_html}
                        {ref_html}
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

                c_ap1, c_ap2 = st.columns([1.4, 1])
                with c_ap1.expander(f"💳 Cobrar Apartado #{f_folio} (${int(round(f_tot)):,})"):
                    mp_cobro = st.radio(
                        "Método de pago con el que liquida:",
                        ["Efectivo", "Transferencia", "Tarjeta de crédito/débito"],
                        horizontal=True,
                        key=f"ap_mp_{f_folio}_{row_idx_ap}",
                    )
                    pago_con_ap = f_tot
                    cambio_ap = 0.0
                    ref_ap_final = f_ref

                    if mp_cobro == "Efectivo":
                        pago_con_ap = float(
                            st.number_input(
                                "💵 El cliente paga con ($):",
                                min_value=int(round(f_tot)),
                                value=int(round(f_tot)),
                                step=10,
                                key=f"ap_paga_{f_folio}_{row_idx_ap}",
                            )
                        )
                        cambio_ap = pago_con_ap - f_tot
                        st.success(f"💸 Cambio a entregar: **${int(round(cambio_ap)):,}**")
                    elif mp_cobro == "Transferencia":
                        if not ref_ap_final:
                            ref_ap_final = generar_codigo_transferencia()
                        st.info(
                            f"🏦 CLABE: `{DATOS_TRANSFERENCIA['clabe']}` ({DATOS_TRANSFERENCIA['institucion']})  \n"
                            f"🔑 Concepto sugerido: **`{ref_ap_final}`**"
                        )
                        wa_tel_ap = st.text_input(
                            "📱 WhatsApp del cliente (Opcional, si lo dejas vacío eliges el contacto en WhatsApp):",
                            placeholder="Ej. 9931234567",
                            key=f"ap_wa_{f_folio}_{row_idx_ap}",
                        )
                        wa_ap_datos_url = construir_link_whatsapp_datos_transferencia(
                            wa_tel_ap,
                            f_cli,
                            f_tot,
                            ref_transfer=ref_ap_final,
                            producto=f_prod,
                        )
                        st.markdown(
                            f'<a href="{wa_ap_datos_url}" target="_blank" class="qr-wa-btn" style="margin-bottom:10px;">📲 ENVIAR CLABE Y MONTO POR WHATSAPP</a>',
                            unsafe_allow_html=True,
                        )

                    if st.button(f"✅ CONFIRMAR COBRO #{f_folio}", key=f"ap_btn_ok_{f_folio}_{row_idx_ap}", type="primary", use_container_width=True):
                        try:
                            asegurar_columnas_ventas(sheet_v)
                            cta_ap = "Banco" if mp_cobro == "Transferencia" else ("Saldo_Por_Liberar" if mp_cobro == "Tarjeta de crédito/débito" else "Caja_Chica")
                            com_ap = round(f_tot * (float(cfg_cfo.get("comision_terminal_pct", 3.5)) / 100.0), 2) if mp_cobro == "Tarjeta de crédito/débito" else 0.0

                            ejecutar_con_reintento(sheet_v.update_cell, row_idx_ap, 9, mp_cobro)
                            ejecutar_con_reintento(sheet_v.update_cell, row_idx_ap, 10, pago_con_ap)
                            ejecutar_con_reintento(sheet_v.update_cell, row_idx_ap, 11, "ACTIVA")
                            if ref_ap_final:
                                ejecutar_con_reintento(sheet_v.update_cell, row_idx_ap, 14, ref_ap_final)
                            ejecutar_con_reintento(sheet_v.update_cell, row_idx_ap, 18, com_ap)
                            ejecutar_con_reintento(sheet_v.update_cell, row_idx_ap, 22, cta_ap)

                            # Si pagó en efectivo, actualizamos el efectivo recaudado en la custodia del vendedor
                            if sheet_entregas and mp_cobro == "Efectivo":
                                vals_ent = ejecutar_con_reintento(sheet_entregas.get_all_values)
                                actualizado_ent = False
                                for r_e, fila_e in enumerate(vals_ent[1:], start=2):
                                    if len(fila_e) >= 10 and f"#{f_folio}" in str(fila_e[9]):
                                        ejecutar_con_reintento(sheet_entregas.update_cell, r_e, 9, round(f_tot, 2))
                                        ejecutar_con_reintento(sheet_entregas.update_cell, r_e, 10, f"Folio #{f_folio} (Apartado cobrado en Efectivo)")
                                        actualizado_ent = True
                                        break
                                if not actualizado_ent:
                                    registrar_entrega_custodia(
                                        sheet_entregas,
                                        tipo="VENTA_VENDEDOR",
                                        entrega_de=f_vend if f_vend in EQUIPO_QUERROLLO else usuario_actual,
                                        recibe_a=f_cli,
                                        cant_roles=0,
                                        detalle_sabores=f_prod,
                                        estado="CONFIRMADA",
                                        monto_efectivo=f_tot,
                                        notas=f"Cobro de Apartado #{f_folio} (Efectivo)",
                                    )

                            pdf_pagado = generar_pdf_ticket(
                                f_folio, f_sem, f_fecha, f_cli, max(1, f_cant),
                                f_tot, f_prom, mp_cobro, pago_con_ap, cambio_ap,
                                "ACTIVA", f_prod, atendio=f_vend,
                                ref_transfer=ref_ap_final, lugar_entrega=f_lugar
                            )
                            wa_pagado = construir_link_whatsapp(
                                "", f_folio, f_cli, f_tot, mp_cobro, "ACTIVA",
                                f_prod, ref_transfer=ref_ap_final, lugar_entrega=f_lugar
                            )
                            st.session_state["ultimo_ticket"] = {
                                "folio": f_folio,
                                "pdf": pdf_pagado,
                                "wa_url": wa_pagado,
                                "msg": f"Apartado #{f_folio} cobrado exitosamente ({mp_cobro})",
                            }
                            st.toast(f"✅ Apartado #{f_folio} cobrado", icon="💰")
                            st.cache_data.clear()
                            st.rerun()
                        except Exception as e:
                            st.error(f"Error al cobrar apartado: {e}")

                if c_ap2.button(f"🚫 Cancelar y devolver {f_cant} rol(es) al empleado", key=f"ap_btn_can_{f_folio}_{row_idx_ap}", use_container_width=True):
                    try:
                        ejecutar_con_reintento(sheet_v.update_cell, row_idx_ap, 11, "CANCELADO")
                        if sheet_entregas:
                            vals_ent_c = ejecutar_con_reintento(sheet_entregas.get_all_values)
                            for r_ec, fila_ec in enumerate(vals_ent_c[1:], start=2):
                                if len(fila_ec) >= 10 and f"#{f_folio}" in str(fila_ec[9]):
                                    ejecutar_con_reintento(sheet_entregas.update_cell, r_ec, 8, "CANCELADA")
                        st.toast(f"🔄 Apartado #{f_folio} cancelado. Roles devueltos a {f_vend}.", icon="📦")
                        st.cache_data.clear()
                        st.rerun()
                    except Exception as e:
                        st.error(f"Error al cancelar apartado: {e}")
    else:
        st.info("✅ No hay pedidos apartados pendientes de cobro.")

    # --- GESTIÓN RÁPIDA DEL ÚLTIMO REGISTRO ---
    st.divider()
    g_h1, g_h2 = st.columns([8, 1])
    g_h1.subheader("⚡ Cancelar Última Venta (Error de dedo)")
    with g_h2:
        boton_info(
            "Cancelación rápida",
            "Si te equivocaste en la última venta cobrada, cancélala aquí y los roles regresarán automáticamente a tu stock en mano."
        )

    if sheet_v and len(todos_vals) > 1:
        ultima_fila_idx = len(todos_vals)
        ultima_fila = list(todos_vals[-1])
        while len(ultima_fila) < 15:
            ultima_fila.append("")

        estado_ultima = str(ultima_fila[10]).strip().upper()
        producto_ultima = ultima_fila[11] if ultima_fila[11] else "Rol Clásico"
        vendedor_ultima = ultima_fila[12] if ultima_fila[12] else "Sin firma"

        if estado_ultima != "CANCELADO":
            try:
                f_cancel = normalizar_folio(ultima_fila[0])
                c_cancel = ultima_fila[3]
                tot_ultima = float(str(ultima_fila[5]).replace("$", "").replace(",", "")) if ultima_fila[5] else 0.0

                st.warning(
                    f"Último registro: **Folio #{f_cancel}** | Atendió: **{vendedor_ultima}** | "
                    f"Estado: **{estado_ultima or 'ACTIVA'}** | Cliente: **{c_cancel}** | "
                    f"{producto_ultima} | Total: **${tot_ultima:,.0f}**"
                )

                if st.button("🚫 CANCELAR ÚLTIMO REGISTRO Y DEVOLVER ROLES AL EMPLEADO", use_container_width=True):
                    with st.spinner("Cancelando y devolviendo piezas a custodia..."):
                        ejecutar_con_reintento(sheet_v.update_cell, ultima_fila_idx, 11, "CANCELADO")
                        if sheet_entregas:
                            vals_ent_c = ejecutar_con_reintento(sheet_entregas.get_all_values)
                            for r_ec, fila_ec in enumerate(vals_ent_c[1:], start=2):
                                if len(fila_ec) >= 10 and f"#{f_cancel}" in str(fila_ec[9]):
                                    ejecutar_con_reintento(sheet_entregas.update_cell, r_ec, 8, "CANCELADA")
                        st.cache_data.clear()
                        st.rerun()
            except Exception as e:
                st.error(f"No se pudo leer el último registro: {e}")
        else:
            st.info("ℹ️ El último registro ya fue cancelado.")


# ==========================================
#   PESTAÑA 2: ENTREGAS Y CUSTODIA DE ROLES
# ==========================================
def render_tab_entregas(ctx):
    sheet_inv = ctx["sheet_inv"]
    sheet_gas = ctx["sheet_gas"]
    sheet_entregas = ctx["sheet_entregas"]
    stock_bodega_sabores = ctx["stock_bodega_sabores"]
    es_admin = ctx["es_admin"]
    es_produccion = ctx["es_produccion"]
    usuario_actual = ctx["user_name"]
    sabores_activos = obtener_carta_dinamica()["activos"]
    e_h1, e_h2 = st.columns([8, 1])
    e_h1.subheader("🤝 Requisiciones, Custodia, Cortesías y Pedidos Anticipados")
    with e_h2:
        boton_info(
            "¿Cómo funciona el stock aquí?",
            "1. Al registrar una Salida de Cocina, los roles se descuentan de Bodega Central y pasan al integrante.\n"
            "2. Al devolver sobrantes a Cocina, los roles regresan a Bodega Central.\n"
            "3. El Stock Total siempre suma Bodega Central + Roles en mano de todos + Roles por confirmar."
        )

    df_ent = obtener_df("Entregas")
    custodia_map = calcular_custodia_equipo(df_ent)
    resumen_stock = calcular_resumen_stock_global(stock_bodega_sabores, custodia_map)
    motor_costeo_ent = obtener_resumen_motor_costeo()

    k1, k2, k3 = st.columns(3)
    k1.metric("🏭 Bodega Central (Sin asignar)", f"{resumen_stock['bodega']} roles")
    k2.metric("🎒 En Manos del Equipo", f"{resumen_stock['en_manos']} roles", delta=f"+{resumen_stock['en_transito']} por confirmar" if resumen_stock["en_transito"] else None)
    k3.metric("🥐 Stock Total Operativo", f"{resumen_stock['total']} roles")

    # --- ALERTA ROJA DE DISCREPANCIAS PARA PRODUCCIÓN Y ADMIN ---
    if es_produccion and not df_ent.empty and "Estado" in df_ent.columns:
        df_disc = df_ent[df_ent["Estado"].astype(str).str.strip().str.upper() == "DISCREPANCIA"]
        if not df_disc.empty:
            st.error("🚨 **ATENCIÓN PRODUCCIÓN / ADMIN: Hay entregas con diferencia reportada por un vendedor**")
            for idx_d, row_d in df_disc.iterrows():
                id_d = normalizar_folio(row_d.get("ID", ""))
                cant_anunciada = int(float(row_d.get("Cantidad_Roles", 0) or 0))
                st.warning(
                    f"⚠️ Entrega #{id_d} de **{row_d.get('Entrega_De')}** → **{row_d.get('Recibe_A')}** "
                    f"(Anunciados: {cant_anunciada} roles) | Detalle: **{row_d.get('Notas')}**"
                )
                c_fix1, c_fix2 = st.columns([1.2, 1.8])
                nueva_cant_real = c_fix1.number_input("Cantidad real acordada:", min_value=0, step=1, value=cant_anunciada, key=f"fix_q_{id_d}_{idx_d}")
                if c_fix2.button(f"✅ CORREGIR A {nueva_cant_real} Y CONFIRMAR (#{id_d})", key=f"fix_btn_{id_d}_{idx_d}", type="primary"):
                    diferencia_bodega = cant_anunciada - int(nueva_cant_real)
                    if diferencia_bodega != 0:
                        ajustar_stock_hoja(sheet_inv, PRODUCTO_BASE, diferencia_bodega, unidad="pza", categoria="Producto Terminado")
                    valores_ent = ejecutar_con_reintento(sheet_entregas.get_all_values)
                    for r_idx, fila_e in enumerate(valores_ent[1:], start=2):
                        if fila_e and normalizar_folio(fila_e[0]) == id_d:
                            ejecutar_con_reintento(sheet_entregas.update_cell, r_idx, 6, int(nueva_cant_real))
                            ejecutar_con_reintento(sheet_entregas.update_cell, r_idx, 8, "CONFIRMADA")
                            ejecutar_con_reintento(sheet_entregas.update_cell, r_idx, 10, f"Corregido por {usuario_actual} a {nueva_cant_real} roles")
                            st.cache_data.clear()
                            st.success(f"✅ Discrepancia #{id_d} resuelta y Bodega ajustada.")
                            st.rerun()

    # --- BANDEJA 1: ACUSE DE RECIBO CON OPCIÓN DE REPORTAR DIFERENCIA ---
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

    # --- BANDEJA 2: PEDIDOS ANTICIPADOS PARA COCINA ---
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
                    if es_produccion:
                        c_pa1, c_pa2 = st.columns(2)
                        if c_pa1.button(f"✅ ACEPTAR PEDIDO #{id_pa}", key=f"acc_pa_{id_pa}_{idx_pa}", type="primary"):
                            valores_ent = ejecutar_con_reintento(sheet_entregas.get_all_values)
                            for r_idx, fila_e in enumerate(valores_ent[1:], start=2):
                                if fila_e and normalizar_folio(fila_e[0]) == id_pa:
                                    ejecutar_con_reintento(sheet_entregas.update_cell, r_idx, 8, "APROBADO_COCINA")
                                    st.cache_data.clear()
                                    st.rerun()
                        if c_pa2.button(f"❌ RECHAZAR PEDIDO #{id_pa}", key=f"rej_pa_{id_pa}_{idx_pa}"):
                            valores_ent = ejecutar_con_reintento(sheet_entregas.get_all_values)
                            for r_idx, fila_e in enumerate(valores_ent[1:], start=2):
                                if fila_e and normalizar_folio(fila_e[0]) == id_pa:
                                    ejecutar_con_reintento(sheet_entregas.update_cell, r_idx, 8, "RECHAZADO_COCINA")
                                    st.cache_data.clear()
                                    st.rerun()
                else:
                    st.caption(f"• Pedido #{id_pa} ({vend_pa}): {det_pa} | {notas_pa} → **{est_pa}**")

    # --- TABLERO EN VIVO DE POSESIÓN DE ROLES Y EFECTIVO ---
    st.markdown("#### 📊 Tablero en Vivo: ¿Quién tiene roles y efectivo ahorita?")
    filas_tablero = []
    for integrante, d in custodia_map.items():
        if any([d["recibidos"], d["pendientes_aceptar"], d["vendidos"], d["devueltos"], d["merma_ruta"], d["cortesias"], d["efectivo_pendiente"]]):
            desglose_sab = ", ".join(
                f"{c} {s.replace('Rol ', '')}" for s, c in d.get("sabores_en_mano", {}).items() if c > 0
            ) or "—"
            filas_tablero.append({
                "Integrante": integrante,
                "Por Confirmar": d["pendientes_aceptar"],
                "Recibidos": d["recibidos"],
                "Vendidos": d["vendidos"],
                "Cortesías": d["cortesias"],
                "Devueltos": d["devueltos"],
                "Merma Ruta": d["merma_ruta"],
                "Roles en Mano": d["en_mano"],
                "Sabores en Mano": desglose_sab,
                "Efectivo Ventas ($)": round(d["efectivo_ventas"], 2),
                "Efectivo Entregado ($)": round(d["efectivo_entregado"], 2),
                "Efectivo Pendiente ($)": round(d["efectivo_pendiente"], 2),
            })

    if filas_tablero:
        st.dataframe(pd.DataFrame(filas_tablero), use_container_width=True, hide_index=True)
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

    # --- COLUMNA 1: SALIDA DE COCINA (DESCUENTA POR SABOR DE BODEGA CENTRAL) ---
    with col_ent1:
        st.markdown("#### 🥐 1. Salida de Cocina → Integrante")
        if es_produccion:
            st.caption(f"Disponibles en Bodega Central para repartir: **{resumen_stock['bodega']} roles**")
            with st.form("form_salida_cocina"):
                vendedor_dest = st.selectbox("Entregar roles a:", list(EQUIPO_QUERROLLO.keys()))
                st.caption("Desglosa cuántos roles de cada sabor se le entregan:")
                sabores_entrega = {}
                c_s1, c_s2 = st.columns(2)
                for i_s, sab in enumerate(sabores_activos):
                    disp_sab = resumen_stock["por_sabor_bodega"].get(sab, 0)
                    with (c_s1 if i_s % 2 == 0 else c_s2):
                        sabores_entrega[sab] = st.number_input(
                            f"{sab.replace('Rol ', '')} (Bodega: {disp_sab})",
                            min_value=0,
                            step=1,
                            value=0,
                            key=f"ent_{sab}",
                        )

                notas_ent = st.text_input("Notas / Horario / Punto de venta", placeholder="Ej. Venta edificio B")
                if st.form_submit_button("📤 REGISTRAR ENTREGA DE ROLES", type="primary", use_container_width=True):
                    total_roles_ent = sum(sabores_entrega.values())
                    faltantes = [
                        f"{s} (pides {c}, hay {resumen_stock['por_sabor_bodega'].get(s, 0)})"
                        for s, c in sabores_entrega.items()
                        if c > resumen_stock["por_sabor_bodega"].get(s, 0)
                    ]
                    if total_roles_ent <= 0:
                        st.error("Selecciona al menos 1 rol para entregar.")
                    elif faltantes:
                        st.error("🚫 Stock insuficiente en Bodega Central para: " + ", ".join(faltantes))
                    else:
                        detalle_txt = ", ".join(f"{c} {s.replace('Rol ', '')}" for s, c in sabores_entrega.items() if c > 0)
                        estado_inicial = "CONFIRMADA" if vendedor_dest == usuario_actual else "PENDIENTE"
                        deltas_salida = {s: -c for s, c in sabores_entrega.items() if c > 0}
                        ajustar_stock_sabores_lote(sheet_inv, deltas_salida)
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
                        st.success(f"✅ {total_roles_ent} rol(es) descontados por sabor de Bodega y enviados a **{vendedor_dest}** ({estado_inicial}).")
                        st.rerun()
        else:
            st.warning("🔒 Solo **Nelly Alba (Producción)** y **Juan Ángel (Admin)** pueden registrar salidas de cocina.")

    # --- COLUMNA 2: CORTESÍAS, DEVOLUCIÓN A BODEGA, MERMA EN RUTA Y CORTE ---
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
                quien_cort = st.selectbox("¿De la custodia de quién sale?", list(EQUIPO_QUERROLLO.keys()), index=list(EQUIPO_QUERROLLO.keys()).index(usuario_actual)) if es_produccion else usuario_actual
                if not es_produccion:
                    st.write(f"Vendedor: **{usuario_actual}**")
                sabor_cort = st.selectbox("Sabor del rol dado de cortesía:", sabores_activos)
                cant_cort = st.number_input("Roles dados como cortesía / degustación", min_value=1, step=1, value=1)
                motivo_cort = st.text_input("¿A quién o por qué se regaló?", placeholder="Ej. Degustación maestros / promo")
                if st.form_submit_button("🎁 REGISTRAR CORTESÍA (COSTO $0)", type="primary", use_container_width=True):
                    disp_cort = custodia_map.get(quien_cort, {}).get("en_mano", 0)
                    if not motivo_cort.strip():
                        st.error("Indica el motivo o destinatario de la cortesía.")
                    elif cant_cort > disp_cort:
                        st.error(f"🚫 {quien_cort} solo tiene {disp_cort} rol(es) en mano para dar de cortesía.")
                    else:
                        registrar_entrega_custodia(
                            sheet_entregas,
                            tipo="CORTESIA_VENDEDOR",
                            entrega_de=quien_cort,
                            recibe_a="Cortesía / Degustación",
                            cant_roles=cant_cort,
                            detalle_sabores=f"{cant_cort} {sabor_cort.replace('Rol ', '')}",
                            estado="CONFIRMADA",
                            monto_efectivo=0.0,
                            notas=f"{motivo_cort.strip()} | Registró {usuario_actual}",
                        )
                        registrar_ledger(
                            sheet_gas,
                            f"Cortesía {sabor_cort} ({quien_cort}) - {motivo_cort.strip()}",
                            0.0,
                            cant_cort,
                            "Cortesía",
                            tipo_contable="OPERATIVO_CERO",
                            usuario=usuario_actual,
                            costo_merma_real=calcular_costo_merma_real("rol", sabor_cort, cant_cort, motor_costeo_ent),
                        )
                        st.cache_data.clear()
                        st.success("✅ Cortesía descontada de tu custodia y valuada a costo real en auditoría.")
                        st.rerun()

        elif operacion_vendedor == "📦 Devolver roles sobrantes a Cocina":
            with st.form("form_devolucion_roles"):
                quien_devuelve = st.selectbox("¿Quién devuelve?", list(EQUIPO_QUERROLLO.keys()), index=list(EQUIPO_QUERROLLO.keys()).index(usuario_actual)) if es_produccion else usuario_actual
                if not es_produccion:
                    st.write(f"Vendedor: **{usuario_actual}**")
                st.caption("Indica cuántos roles de cada sabor regresan a Bodega Central:")
                sabores_dev = {}
                c_d1, c_d2 = st.columns(2)
                for i_d, sab in enumerate(sabores_activos):
                    with (c_d1 if i_d % 2 == 0 else c_d2):
                        sabores_dev[sab] = st.number_input(sab.replace("Rol ", ""), min_value=0, step=1, value=0, key=f"dev_{sab}")
                if st.form_submit_button("📥 REGISTRAR DEVOLUCIÓN A COCINA", type="primary", use_container_width=True):
                    cant_dev = sum(sabores_dev.values())
                    disp_dev = custodia_map.get(quien_devuelve, {}).get("en_mano", 0)
                    if cant_dev <= 0:
                        st.error("Indica al menos 1 rol para devolver.")
                    elif cant_dev > disp_dev:
                        st.error(f"🚫 {quien_devuelve} solo tiene {disp_dev} rol(es) en mano para devolver.")
                    else:
                        detalle_dev = ", ".join(f"{c} {s.replace('Rol ', '')}" for s, c in sabores_dev.items() if c > 0)
                        ajustar_stock_sabores_lote(sheet_inv, sabores_dev)
                        registrar_entrega_custodia(
                            sheet_entregas,
                            tipo="DEVOLUCION_COCINA",
                            entrega_de=quien_devuelve,
                            recibe_a="Nelly Alba (Producción)",
                            cant_roles=cant_dev,
                            detalle_sabores=detalle_dev,
                            estado="CONFIRMADA",
                            monto_efectivo=0.0,
                            notas=f"Devuelto a Bodega Central | Registró {usuario_actual}",
                        )
                        st.cache_data.clear()
                        st.success(f"✅ Se devolvieron {cant_dev} rol(es) ({detalle_dev}) a Bodega Central.")
                        st.rerun()

        elif operacion_vendedor == "💔 Reportar rol dañado en traslado":
            with st.form("form_merma_ruta"):
                quien_merma_r = st.selectbox("Vendedor:", list(EQUIPO_QUERROLLO.keys()), index=list(EQUIPO_QUERROLLO.keys()).index(usuario_actual)) if es_produccion else usuario_actual
                if not es_produccion:
                    st.write(f"Vendedor: **{usuario_actual}**")
                sabor_mr = st.selectbox("Sabor del rol dañado:", sabores_activos)
                cant_mr = st.number_input("Roles dañados en traslado", min_value=1, step=1, value=1)
                motivo_mr = st.text_input("Motivo obligatorio", placeholder="Ej. Se aplastó caja en traslado")
                if st.form_submit_button("🗑️ REPORTAR MERMA EN RUTA", type="primary", use_container_width=True):
                    disp_mr = custodia_map.get(quien_merma_r, {}).get("en_mano", 0)
                    if not motivo_mr.strip():
                        st.error("Debes escribir el motivo para que quede justificado.")
                    elif cant_mr > disp_mr:
                        st.error(f"🚫 {quien_merma_r} solo tiene {disp_mr} rol(es) en mano.")
                    else:
                        registrar_entrega_custodia(
                            sheet_entregas,
                            tipo="MERMA_VENDEDOR",
                            entrega_de=quien_merma_r,
                            recibe_a="Merma en Ruta",
                            cant_roles=cant_mr,
                            detalle_sabores=f"{cant_mr} {sabor_mr.replace('Rol ', '')}",
                            estado="CONFIRMADA",
                            monto_efectivo=0.0,
                            notas=f"{motivo_mr.strip()} | Reportó {usuario_actual}",
                        )
                        registrar_ledger(
                            sheet_gas,
                            f"Merma en ruta {sabor_mr} ({quien_merma_r}) - {motivo_mr.strip()}",
                            0.0,
                            cant_mr,
                            "Merma",
                            tipo_contable="OPERATIVO_CERO",
                            usuario=usuario_actual,
                            costo_merma_real=calcular_costo_merma_real("rol", sabor_mr, cant_mr, motor_costeo_ent),
                        )
                        st.cache_data.clear()
                        st.success("✅ Merma en ruta descontada de custodia y valuada a costo real en auditoría.")
                        st.rerun()

        else:
            if es_admin:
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
