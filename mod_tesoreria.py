import datetime
import pandas as pd
import streamlit as st

from config import (
    TIPOS_CONTABLES_GASTO,
    SUBCATEGORIAS_OPEX,
    CUENTAS_TESORERIA,
    CONFIG_COSTOS_OP_SEED,
    boton_info,
)
from db_sheets import (
    obtener_df,
    obtener_df_costeo,
    obtener_df_fase2,
    obtener_recursos_costeo,
    obtener_recursos_fase2,
    buscar_columna,
    normalizar_texto,
    limpiar_numero_serie,
    ejecutar_con_reintento,
    ajustar_stock_hoja,
    actualizar_costo_compra_insumo,
    registrar_ledger,
    registrar_movimiento_caja,
    registrar_activo_fijo,
    registrar_pasivo_deuda,
    reemplazar_hoja_completa,
    calcular_saldos_tesoreria,
    asegurar_columnas_deudas,
)
from mod_costeo import cargar_config_operativa_dict


def _to_float(val, default=0.0):
    try:
        s = str(val).replace("$", "").replace(",", "").strip()
        return float(s) if s != "" else float(default)
    except Exception:
        return float(default)


def render_tab_tesoreria(ctx):
    sheet_inv = ctx["sheet_inv"]
    sheet_gas = ctx["sheet_gas"]
    sheet_deudas = ctx.get("sheet_deudas")
    usuario_actual = ctx["user_name"]

    sheet_activos, sheet_mov_caja = obtener_recursos_fase2()
    _, _, _, sheet_cfg_op = obtener_recursos_costeo()

    h1, h2 = st.columns([8, 1])
    h1.subheader("💼 Tesorería, Compras/Gastos Contables y Activos Fijos (Fase 2)")
    with h2:
        boton_info(
            "Centralización Contable Real",
            "• Cada peso que entra o sale se clasifica correctamente: Compras de Inventario (Activo), OPEX (Gasto), Equipo (Activo Fijo), Pago de Deuda (Pasivo) o Retiros/Aportaciones (Capital).\n"
            "• Así tu utilidad nunca se distorsiona cuando compras inventario a granel o retiras dinero personal."
        )

    df_v = obtener_df("Ventas")
    df_g = obtener_df("Gastos")
    df_inv = obtener_df("Inventario")
    df_deudas = obtener_df("Deudas")
    df_activos = obtener_df_fase2("Activos_Fijos")
    df_mov_caja = obtener_df_fase2("Movimientos_Caja")
    df_cfg_op = obtener_df_costeo("Config_Costos_Op")

    cfg = cargar_config_operativa_dict(df_cfg_op)
    saldos = calcular_saldos_tesoreria(df_v, df_g, df_mov_caja, df_deudas, cfg)

    # --- KPIs DE TESORERÍA EN TIEMPO REAL ---
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("💵 Caja Chica", f"${saldos['Caja_Chica']:,.2f}")
    k2.metric("🏦 Banco / Mercado Pago", f"${saldos['Banco']:,.2f}")
    k3.metric("⏳ Por Liberar (Apps/Term.)", f"${saldos['Saldo_Por_Liberar']:,.2f}")
    k4.metric("📋 Por Cobrar (Apartados)", f"${saldos['Cuentas_Por_Cobrar']:,.2f}")
    k5.metric("🧾 Por Pagar (Deudas)", f"${saldos['Cuentas_Por_Pagar']:,.2f}")

    disponible_hoy = saldos["Caja_Chica"] + saldos["Banco"]
    st.caption(
        f"💰 **Liquidez inmediata hoy (Caja + Banco):** **${disponible_hoy:,.2f}** | "
        f"Capital aportado acumulado: **${saldos['Aportaciones_Capital']:,.2f}** | "
        f"Retiros del dueño: **${saldos['Retiros_Capital']:,.2f}**"
    )

    subtabs = st.tabs([
        "💸 1. Captura Contable (Compras / Gastos / Capital)",
        "🔄 2. Traspasos, Liberaciones y Saldos Iniciales",
        "🏭 3. Equipo (Activos Fijos) y Pasivos (Deudas)",
        "📜 4. Bitácora Contable",
    ])

    # ==========================================================
    # SUB-TAB 1: CAPTURA CONTABLE CLASIFICADA
    # ==========================================================
    with subtabs[0]:
        st.markdown("#### 💸 Registrar Salida o Movimiento Contable")
        tipo_sel = st.selectbox(
            "Clasificación contable del movimiento:",
            list(TIPOS_CONTABLES_GASTO.keys()),
            format_func=lambda k: TIPOS_CONTABLES_GASTO[k],
            key="tes_tipo_contable",
        )

        # --- CASO 1: COMPRA DE INVENTARIO (ACTIVO) ---
        if tipo_sel == "COMPRA_INVENTARIO":
            st.info("📦 **Efecto contable:** Aumenta tu Inventario (Activo) y descuenta de tu cuenta de pago. No infla los gastos operativos hasta que los ingredientes se consuman.")
            col_prod_inv = buscar_columna(df_inv, ["Producto"])
            lista_ins = sorted([
                str(x).strip() for x in (df_inv[col_prod_inv].tolist() if (not df_inv.empty and col_prod_inv) else [])
                if str(x).strip()
            ])

            with st.form("form_tes_compra_inv"):
                c1, c2 = st.columns([1.4, 1])
                ins_existente = c1.selectbox("Insumo / Topping / Empaque existente:", ["-- Nuevo insumo --"] + lista_ins)
                ins_nuevo = c2.text_input("O escribe nombre nuevo:", placeholder="Ej. Caja para 4 roles")

                c3, c4, c5 = st.columns(3)
                cat_comp = c3.selectbox("Categoría inventario:", ["Insumos", "Toppings", "Desechables", "Cafeteria"])
                uni_comp = c4.selectbox("Unidad base:", ["g", "ml", "pz"])
                cant_comp = c5.number_input("Cantidad comprada (en g / ml / pz):", min_value=0.1, step=10.0, value=1000.0)

                c6, c7, c8 = st.columns(3)
                costo_comp = c6.number_input("Costo Total Pagado ($):", min_value=0.0, step=10.0, value=100.0)
                cta_pago_c = c7.selectbox("Cuenta de Pago:", ["Caja_Chica", "Banco", "Tarjeta_Credito", "Credito_Proveedor"])
                prov_comp = c8.text_input("Proveedor:", placeholder="Ej. Sam's / Walmart")

                c9, c10 = st.columns([1.5, 1.5])
                nota_comp = c9.text_input("Comprobante / Nota / Ticket:", placeholder="Ej. Ticket Sams #4421")
                act_precio = c10.checkbox("🔄 Actualizar costo unitario del catálogo con esta compra", value=True)

                if st.form_submit_button("💾 REGISTRAR COMPRA DE INVENTARIO", type="primary", use_container_width=True):
                    nombre_final = ins_nuevo.strip() if ins_existente == "-- Nuevo insumo --" else ins_existente
                    if not nombre_final:
                        st.error("Selecciona un insumo o escribe el nombre del nuevo artículo.")
                    elif costo_comp <= 0:
                        st.error("Indica el monto pagado.")
                    else:
                        ajustar_stock_hoja(sheet_inv, nombre_final, cant_comp, unidad=uni_comp, categoria=cat_comp)
                        if act_precio:
                            actualizar_costo_compra_insumo(sheet_inv, nombre_final, costo_comp, cant_comp, proveedor=prov_comp)
                        registrar_ledger(
                            sheet_gas,
                            nombre_final,
                            costo_comp,
                            cant_comp,
                            cat_comp,
                            tipo_contable="COMPRA_INVENTARIO",
                            subcategoria_opex="",
                            cuenta_pago=cta_pago_c,
                            proveedor=prov_comp.strip(),
                            usuario=usuario_actual,
                            comprobante_nota=nota_comp.strip(),
                        )
                        if cta_pago_c in ("Tarjeta_Credito", "Credito_Proveedor") and sheet_deudas:
                            registrar_pasivo_deuda(
                                sheet_deudas,
                                f"{prov_comp.strip() or nombre_final} ({cta_pago_c})",
                                costo_comp,
                                tipo_pasivo=cta_pago_c,
                                plazo="CORTO",
                                notas=f"Compra {nombre_final} | {nota_comp.strip()}",
                            )
                        st.cache_data.clear()
                        st.success(f"✅ Compra de {nombre_final} (+{cant_comp:g} {uni_comp}) registrada en Inventario y Tesorería.")
                        st.rerun()

        # --- CASO 2: GASTO OPERATIVO (OPEX) ---
        elif tipo_sel == "OPEX":
            st.info("⚙️ **Efecto contable:** Entra directo a Gastos Operativos (OPEX) en tu Estado de Resultados. Recuerda mantener separada **Gasolina_Surtido** de **Gasolina_Reparto**.")
            with st.form("form_tes_opex"):
                o1, o2, o3 = st.columns(3)
                sub_opex = o1.selectbox("Subcategoría OPEX:", SUBCATEGORIAS_OPEX)
                concepto_op = o2.text_input("Concepto / Descripción:", placeholder="Ej. Recarga tanque 20 kg / Recibo CFE")
                monto_op = o3.number_input("Monto ($):", min_value=1.0, step=10.0, value=100.0)

                o4, o5, o6 = st.columns(3)
                cta_op = o4.selectbox("Cuenta de Pago:", ["Caja_Chica", "Banco", "Tarjeta_Credito", "Credito_Proveedor"])
                prov_op = o5.text_input("Proveedor / Comercio:", placeholder="Ej. Gas Tabasco / CFE / Pemex")
                nota_op = o6.text_input("Comprobante / Nota:", placeholder="Ej. Folio recibo o km recorridos")

                if st.form_submit_button("💾 REGISTRAR GASTO OPERATIVO (OPEX)", type="primary", use_container_width=True):
                    if not concepto_op.strip():
                        st.error("Escribe una descripción breve del gasto.")
                    else:
                        registrar_ledger(
                            sheet_gas,
                            concepto_op.strip(),
                            monto_op,
                            1,
                            sub_opex,
                            tipo_contable="OPEX",
                            subcategoria_opex=sub_opex,
                            cuenta_pago=cta_op,
                            proveedor=prov_op.strip(),
                            usuario=usuario_actual,
                            comprobante_nota=nota_op.strip(),
                        )
                        if cta_op in ("Tarjeta_Credito", "Credito_Proveedor") and sheet_deudas:
                            registrar_pasivo_deuda(
                                sheet_deudas,
                                f"{prov_op.strip() or sub_opex} ({cta_op})",
                                monto_op,
                                tipo_pasivo=cta_op,
                                plazo="CORTO",
                                notas=f"OPEX {concepto_op.strip()}",
                            )
                        st.cache_data.clear()
                        st.success(f"✅ Gasto OPEX ({sub_opex}) por ${monto_op:,.2f} registrado.")
                        st.rerun()

        # --- CASO 3: COMPRA DE EQUIPO / ACTIVO FIJO ---
        elif tipo_sel == "ACTIVO_FIJO":
            st.info("🏭 **Efecto contable:** Entra a **Activo No Circulante (Activos Fijos)** y se deprecia mes con mes, sin golpear artificialmente toda la utilidad de un solo mes.")
            with st.form("form_tes_activo_fijo"):
                a1, a2, a3 = st.columns(3)
                nom_af = a1.text_input("Nombre del Equipo:", placeholder="Ej. Batidora KitchenAid / Horno / Stand")
                cat_af = a2.selectbox("Categoría:", ["Equipo de Cocina", "Mobiliario / Stand", "Equipo de Cómputo / POS", "Transporte"])
                fecha_af = a3.date_input("Fecha de adquisición:", value=datetime.date.today())

                a4, a5, a6, a7 = st.columns(4)
                costo_af = a4.number_input("Costo de adquisición ($):", min_value=1.0, step=100.0, value=2500.0)
                vida_af = a5.number_input("Vida útil (meses):", min_value=6, step=6, value=36)
                rescate_af = a6.number_input("Valor de rescate ($):", min_value=0.0, step=100.0, value=0.0)
                cta_af = a7.selectbox("Cuenta de Pago:", ["Banco", "Caja_Chica", "Tarjeta_Credito", "Credito_Proveedor"])

                nota_af = st.text_input("Proveedor / Garantía / Nota:", placeholder="Ej. Liverpool 12 MSI")
                if st.form_submit_button("🏭 REGISTRAR ACTIVO FIJO", type="primary", use_container_width=True):
                    if not nom_af.strip():
                        st.error("Escribe el nombre del equipo.")
                    else:
                        registrar_activo_fijo(sheet_activos, nom_af, cat_af, fecha_af, costo_af, vida_af, rescate_af)
                        registrar_ledger(
                            sheet_gas,
                            f"Equipo: {nom_af.strip()}",
                            costo_af,
                            1,
                            "Activo Fijo",
                            tipo_contable="ACTIVO_FIJO",
                            cuenta_pago=cta_af,
                            usuario=usuario_actual,
                            comprobante_nota=nota_af.strip(),
                        )
                        if cta_af in ("Tarjeta_Credito", "Credito_Proveedor") and sheet_deudas:
                            registrar_pasivo_deuda(
                                sheet_deudas,
                                f"Financiamiento {nom_af.strip()}",
                                costo_af,
                                tipo_pasivo="Prestamo_Equipo" if cta_af == "Credito_Proveedor" else "Tarjeta_Credito",
                                plazo="LARGO" if vida_af >= 12 else "CORTO",
                                notas=nota_af.strip(),
                            )
                        st.cache_data.clear()
                        st.success(f"✅ Activo Fijo '{nom_af}' registrado (Depreciación estimada: ${(costo_af - rescate_af)/vida_af:,.2f}/mes).")
                        st.rerun()

        # --- CASO 4: PAGO DE DEUDA / TARJETA ---
        elif tipo_sel == "PAGO_DEUDA":
            st.info("💳 **Efecto contable:** Reduce tu Pasivo (Deuda) y tu Caja/Banco, sin restar falsamente de tu utilidad del mes.")
            if df_deudas.empty or sheet_deudas is None:
                st.warning("No hay deudas registradas todavía. Agrégalas en la sub-pestaña **🏭 3. Equipo y Pasivos**.")
            else:
                col_ac = buscar_columna(df_deudas, ["Acreedor"])
                col_sa = buscar_columna(df_deudas, ["Saldo Pendiente"])
                col_ab = buscar_columna(df_deudas, ["Abonos Pagados"])
                opciones_d = []
                for idx_d, r_d in df_deudas.iterrows():
                    sal_d = _to_float(r_d.get(col_sa, 0)) if col_sa else 0.0
                    if sal_d > 0:
                        opciones_d.append((idx_d + 2, str(r_d.get(col_ac, f"Deuda {idx_d+1}")), sal_d, _to_float(r_d.get(col_ab, 0))))
                if not opciones_d:
                    st.success("🎉 ¡Todas las deudas registradas están liquidadas ($0 pendiente)!")
                else:
                    with st.form("form_tes_pago_deuda"):
                        deuda_sel = st.selectbox(
                            "Selecciona deuda a abonar:",
                            opciones_d,
                            format_func=lambda x: f"{x[1]} — Pendiente: ${x[2]:,.2f}",
                        )
                        p1, p2, p3 = st.columns(3)
                        monto_ab = p1.number_input("Monto del abono ($):", min_value=1.0, max_value=float(deuda_sel[2]), step=50.0, value=min(500.0, float(deuda_sel[2])))
                        cta_ab = p2.selectbox("Pagado desde:", ["Banco", "Caja_Chica"])
                        nota_ab = p3.text_input("Referencia / Nota:", placeholder="Ej. Transferencia abono mensual")

                        if st.form_submit_button("💳 REGISTRAR PAGO DE DEUDA", type="primary", use_container_width=True):
                            row_d, nom_d, sal_act, ab_act = deuda_sel
                            ejecutar_con_reintento(sheet_deudas.update_cell, row_d, 3, round(ab_act + monto_ab, 2))
                            ejecutar_con_reintento(sheet_deudas.update_cell, row_d, 4, round(max(0.0, sal_act - monto_ab), 2))
                            registrar_ledger(
                                sheet_gas,
                                f"Abono deuda: {nom_d}",
                                monto_ab,
                                1,
                                "Pago de Deuda",
                                tipo_contable="PAGO_DEUDA",
                                cuenta_pago=cta_ab,
                                proveedor=nom_d,
                                usuario=usuario_actual,
                                comprobante_nota=nota_ab.strip(),
                            )
                            st.cache_data.clear()
                            st.success(f"✅ Abono de ${monto_ab:,.2f} aplicado a '{nom_d}'.")
                            st.rerun()

        # --- CASO 5 y 6: RETIRO O APORTACIÓN DE CAPITAL ---
        else:
            es_aportacion = tipo_sel == "APORTACION_CAPITAL"
            if es_aportacion:
                st.info("💰 **Efecto contable:** Suma dinero real a tu Caja/Banco e incrementa tu **Capital Contable** (no se infla como venta).")
            else:
                st.info("💼 **Efecto contable:** Disminuye tu Caja/Banco y tu **Capital Contable** (no distorsiona la utilidad operativa del negocio).")

            with st.form("form_tes_capital"):
                k_c1, k_c2, k_c3 = st.columns(3)
                monto_cap = k_c1.number_input("Monto ($):", min_value=1.0, step=50.0, value=500.0)
                cta_cap = k_c2.selectbox("Cuenta afectada:", ["Banco", "Caja_Chica"])
                conc_cap = k_c3.text_input("Concepto:", value="Aportación de capital" if es_aportacion else "Retiro de utilidades dueño")
                ref_cap = st.text_input("Referencia / Nota:", placeholder="Ej. Depósito inicial / Retiro quincenal")

                btn_cap = "💰 REGISTRAR APORTACIÓN DE CAPITAL" if es_aportacion else "💼 REGISTRAR RETIRO DEL DUEÑO"
                if st.form_submit_button(btn_cap, type="primary", use_container_width=True):
                    registrar_movimiento_caja(
                        sheet_mov_caja,
                        tipo_flujo=tipo_sel,
                        concepto=conc_cap.strip(),
                        cuenta_origen="Capital_Dueno" if es_aportacion else cta_cap,
                        cuenta_destino=cta_cap if es_aportacion else "Capital_Dueno",
                        monto=monto_cap,
                        referencia=ref_cap.strip(),
                        usuario=usuario_actual,
                    )
                    st.cache_data.clear()
                    st.success(f"✅ Movimiento de capital por ${monto_cap:,.2f} registrado.")
                    st.rerun()

    # ==========================================================
    # SUB-TAB 2: TRASPASOS, LIBERACIONES Y SALDOS INICIALES
    # ==========================================================
    with subtabs[1]:
        t_col1, t_col2 = st.columns(2)
        with t_col1:
            st.markdown("#### 🔄 Traspaso entre Cuentas o Liberación de Apps")
            with st.form("form_tes_traspaso"):
                tipo_tr = st.selectbox(
                    "Operación:",
                    [
                        "TRASPASO_INTERNO (Caja Chica → Banco)",
                        "TRASPASO_INTERNO (Banco → Caja Chica)",
                        "LIBERACION_APP_TERMINAL (Por Liberar → Banco)",
                    ],
                )
                monto_tr = st.number_input("Monto ($):", min_value=1.0, step=50.0, value=100.0)
                nota_tr = st.text_input("Concepto / Referencia:", placeholder="Ej. Depósito semanal Mercado Pago / Liquidación DiDi")
                if st.form_submit_button("🔄 EJECUTAR MOVIMIENTO", type="primary", use_container_width=True):
                    if "Caja Chica → Banco" in tipo_tr:
                        t_f, orig_t, dest_t = "TRASPASO_INTERNO", "Caja_Chica", "Banco"
                    elif "Banco → Caja Chica" in tipo_tr:
                        t_f, orig_t, dest_t = "TRASPASO_INTERNO", "Banco", "Caja_Chica"
                    else:
                        t_f, orig_t, dest_t = "LIBERACION_APP", "Saldo_Por_Liberar", "Banco"
                    registrar_movimiento_caja(
                        sheet_mov_caja,
                        tipo_flujo=t_f,
                        concepto=nota_tr.strip() or tipo_tr,
                        cuenta_origen=orig_t,
                        cuenta_destino=dest_t,
                        monto=monto_tr,
                        referencia=nota_tr.strip(),
                        usuario=usuario_actual,
                    )
                    st.cache_data.clear()
                    st.success(f"✅ Movimiento de ${monto_tr:,.2f} ({orig_t} → {dest_t}) registrado.")
                    st.rerun()

        with t_col2:
            st.markdown("#### ⚙️ Saldos Iniciales y Comisión de Terminal")
            st.caption("Define con cuánto efectivo, banco y capital arrancó el control financiero para que tu Balance General cuadre al centavo.")
            with st.form("form_saldos_iniciales"):
                s_caja = st.number_input("Saldo Inicial Caja Chica ($):", min_value=0.0, step=50.0, value=float(cfg.get("saldo_inicial_caja", 0.0)))
                s_banco = st.number_input("Saldo Inicial Banco / Mercado Pago ($):", min_value=0.0, step=50.0, value=float(cfg.get("saldo_inicial_banco", 0.0)))
                s_cap = st.number_input("Capital Inicial Aportado ($):", min_value=0.0, step=100.0, value=float(cfg.get("capital_inicial_aportado", 0.0)))
                s_com = st.number_input("Comisión Terminal Bancaria (%):", min_value=0.0, max_value=15.0, step=0.1, value=float(cfg.get("comision_terminal_pct", 3.5)))
                if st.form_submit_button("💾 GUARDAR SALDOS INICIALES", type="primary", use_container_width=True):
                    cfg["saldo_inicial_caja"] = s_caja
                    cfg["saldo_inicial_banco"] = s_banco
                    cfg["capital_inicial_aportado"] = s_cap
                    cfg["comision_terminal_pct"] = s_com
                    filas_cfg_out = [
                        [clave, cat_c, cfg.get(clave, val_c), uni_c, desc_c]
                        for clave, cat_c, val_c, uni_c, desc_c in CONFIG_COSTOS_OP_SEED
                    ]
                    reemplazar_hoja_completa(
                        sheet_cfg_op,
                        ["Clave", "Categoria", "Valor", "Unidad", "Descripcion"],
                        filas_cfg_out,
                    )
                    st.cache_data.clear()
                    st.success("✅ Saldos iniciales actualizados.")
                    st.rerun()

    # ==========================================================
    # SUB-TAB 3: ACTIVOS FIJOS Y PASIVOS MULTILÍNEA (DEUDAS)
    # ==========================================================
    with subtabs[2]:
        st.markdown("#### 🏭 Inventario de Equipo (Activos Fijos y Depreciación)")
        if not df_activos.empty:
            hoy = datetime.date.today()
            filas_af = []
            dep_mensual_total = 0.0
            valor_neto_total = 0.0
            for _, r_af in df_activos.iterrows():
                costo_a = _to_float(r_af.get("Costo_Adquisicion", 0))
                rescate_a = _to_float(r_af.get("Valor_Rescate", 0))
                vida_m = max(1, int(_to_float(r_af.get("Vida_Util_Meses", 36), 36)))
                dep_m = max(0.0, (costo_a - rescate_a) / vida_m)
                try:
                    f_comp = datetime.datetime.strptime(str(r_af.get("Fecha_Compra", ""))[:10], "%Y-%m-%d").date()
                    meses_uso = max(0, (hoy.year - f_comp.year) * 12 + (hoy.month - f_comp.month))
                except Exception:
                    meses_uso = 0
                dep_acum = min(max(0.0, costo_a - rescate_a), dep_m * meses_uso)
                val_neto = max(rescate_a, costo_a - dep_acum)
                dep_mensual_total += dep_m
                valor_neto_total += val_neto
                filas_af.append({
                    "ID": r_af.get("ID_Activo", ""),
                    "Equipo": r_af.get("Nombre", ""),
                    "Categoría": r_af.get("Categoria", ""),
                    "Compra": r_af.get("Fecha_Compra", ""),
                    "Costo ($)": round(costo_a, 2),
                    "Vida (meses)": vida_m,
                    "Deprec. Mensual ($)": round(dep_m, 2),
                    "Deprec. Acum. ($)": round(dep_acum, 2),
                    "Valor Neto Libros ($)": round(val_neto, 2),
                })
            af1, af2 = st.columns(2)
            af1.metric("📉 Depreciación Mensual Total", f"${dep_mensual_total:,.2f}/mes")
            af2.metric("🏭 Valor Neto de Equipo", f"${valor_neto_total:,.2f}")
            st.dataframe(pd.DataFrame(filas_af), use_container_width=True, hide_index=True)
        else:
            st.info("Aún no registras equipo propio (horno, batidora, refrigerador, stand). Regístralo en **💸 1. Captura Contable → Compra de Equipo** o usa el alta directa si ya lo tenías antes:")
            with st.expander("➕ Dar de alta equipo que ya tenías (sin restar de Caja actual)"):
                with st.form("form_af_inicial"):
                    ea1, ea2, ea3 = st.columns(3)
                    n_e = ea1.text_input("Nombre del equipo", placeholder="Ej. Batidora / Horno")
                    c_e = ea2.selectbox("Categoría", ["Equipo de Cocina", "Mobiliario / Stand", "Equipo de Cómputo / POS"])
                    f_e = ea3.date_input("Fecha compra aprox.", value=datetime.date.today())
                    ea4, ea5, ea6 = st.columns(3)
                    val_e = ea4.number_input("Valor de adquisición ($)", min_value=1.0, step=100.0, value=2000.0)
                    vid_e = ea5.number_input("Vida útil (meses)", min_value=6, step=6, value=36)
                    res_e = ea6.number_input("Valor rescate ($)", min_value=0.0, step=100.0, value=0.0)
                    if st.form_submit_button("💾 AGREGAR EQUIPO EXISTENTE", type="primary"):
                        if n_e.strip():
                            registrar_activo_fijo(sheet_activos, n_e, c_e, f_e, val_e, vid_e, res_e)
                            st.cache_data.clear()
                            st.success(f"✅ Equipo '{n_e}' agregado al registro de Activos Fijos.")
                            st.rerun()

        st.divider()
        st.markdown("#### 🧾 Pasivos y Cuentas por Pagar (Múltiples Deudas)")
        if not df_deudas.empty:
            st.dataframe(df_deudas, use_container_width=True, hide_index=True)
        else:
            st.info("Sin pasivos registrados en la hoja Deudas.")

        if sheet_deudas is not None:
            with st.expander("➕ Registrar nuevo pasivo (Proveedor / Tarjeta / Préstamo)"):
                with st.form("form_nuevo_pasivo"):
                    dp1, dp2, dp3, dp4 = st.columns(4)
                    ac_p = dp1.text_input("Acreedor / Proveedor", placeholder="Ej. Tarjeta Nu / Préstamo Stand")
                    mo_p = dp2.number_input("Monto Original ($)", min_value=1.0, step=50.0, value=1000.0)
                    tp_p = dp3.selectbox("Tipo de Pasivo", ["Proveedor", "Tarjeta_Credito", "Prestamo_Equipo", "Impuestos_Por_Pagar"])
                    pl_p = dp4.selectbox("Plazo", ["CORTO", "LARGO"])
                    nt_p = st.text_input("Notas / Fecha límite", placeholder="Ej. Pagar antes del día 15")
                    if st.form_submit_button("💾 GUARDAR PASIVO", type="primary"):
                        if ac_p.strip():
                            asegurar_columnas_deudas(sheet_deudas)
                            registrar_pasivo_deuda(sheet_deudas, ac_p, mo_p, tp_p, pl_p, nt_p)
                            st.cache_data.clear()
                            st.success(f"✅ Pasivo '{ac_p}' registrado.")
                            st.rerun()

    # ==========================================================
    # SUB-TAB 4: BITÁCORA CONTABLE UNIFICADA
    # ==========================================================
    with subtabs[3]:
        st.markdown("#### 📜 Bitácora de Compras y Gastos Clasificados")
        if not df_g.empty:
            filtro_tc = st.multiselect(
                "Filtrar por Tipo Contable:",
                ["COMPRA_INVENTARIO", "OPEX", "ACTIVO_FIJO", "PAGO_DEUDA", "OPERATIVO_CERO"],
                default=[],
            )
            df_g_show = df_g.copy()
            if filtro_tc and "Tipo_Contable" in df_g_show.columns:
                df_g_show = df_g_show[df_g_show["Tipo_Contable"].astype(str).str.strip().str.upper().isin(filtro_tc)]
            st.dataframe(df_g_show.iloc[::-1].reset_index(drop=True), use_container_width=True)
        else:
            st.info("Sin registros todavía en Gastos.")

        st.markdown("#### 🔄 Bitácora de Movimientos de Caja (Traspasos, Liberaciones y Capital)")
        if not df_mov_caja.empty:
            st.dataframe(df_mov_caja.iloc[::-1].reset_index(drop=True), use_container_width=True)
        else:
            st.info("Sin movimientos de caja registrados todavía.")
