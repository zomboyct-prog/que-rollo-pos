import io
import zipfile
import datetime
import pandas as pd
import streamlit as st

# --- 1. CONFIGURACIÓN DE PÁGINA (Debe ir siempre primero) ---
st.set_page_config(
    page_title="Qué Rollo POS | Roles de Canela & Más",
    page_icon="🥐",
    layout="wide",
    initial_sidebar_state="expanded",
)

from config import (
    PRODUCTO_BASE,
    RENDIMIENTO_LOTE,
    PRECIO_PIEZA_DEFAULT,
    COSTO_PROMEDIO_ROL,
    META_ROLES_STAND,
    PRESUPUESTO_STAND,
    HEX_CANELA,
    HEX_ROSA,
    HEX_CAFE,
    RECETA_MASA,
    RECETA_ROL,
    SABORES_MENU,
    EQUIPO_QUERROLLO,
    obtener_secreto,
    logo_base64,
    inyectar_estilo_querollo,
    render_banner,
    boton_info,
)
from db_sheets import (
    obtener_recursos,
    obtener_stock_bodega_sabores,
    obtener_stock_desechables_empaque,
    obtener_ventas_historial,
    obtener_df,
    tiene_acceso_cocina,
    normalizar_texto,
    normalizar_folio,
    parsear_fecha_segura,
    buscar_columna,
    limpiar_numero_serie,
    ejecutar_con_reintento,
    ajustar_stock_hoja,
    ajustar_stock_sabores_lote,
    descontar_empaque_por_roles,
    registrar_ledger,
    calcular_custodia_equipo,
    calcular_resumen_stock_global,
)
from pdf_utils import (
    generar_pdf_ticket,
    generar_pdf_inventario,
    generar_pdf_finanzas,
)
from mod_operacion import render_tab_ventas, render_tab_entregas
from mod_costeo import (
    render_tab_costeo,
    obtener_resumen_motor_costeo,
    calcular_costo_merma_real,
)
from mod_tesoreria import render_tab_tesoreria

inyectar_estilo_querollo()


# ==========================================
#      SISTEMA DE LOGIN INDIVIDUAL (PIN)
# ==========================================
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
#   CARGA DE RECURSOS, SIDEBAR Y PESTAÑAS
# ==========================================
doc, sheet_inv, sheet_v, sheet_gas, sheet_deudas, sheet_entregas, sheet_permisos = obtener_recursos()
stock_bodega_sabores = obtener_stock_bodega_sabores()
stock_bodega_global = sum(stock_bodega_sabores.values())
df_ent_sb = obtener_df("Entregas")
custodia_sb = calcular_custodia_equipo(df_ent_sb)
resumen_stock_sb = calcular_resumen_stock_global(stock_bodega_sabores, custodia_sb)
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

    st.metric("🥐 Stock Total", f"{resumen_stock_sb['total']} roles")
    st.metric("🏭 Bodega Central", f"{resumen_stock_sb['bodega']} roles")
    st.metric("🎒 En Manos del Equipo", f"{resumen_stock_sb['en_manos']} roles")

    if st.button("🔄 Actualizar datos", use_container_width=True, help="Trae los datos más recientes de Google Sheets."):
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
    nombres_tabs.append("🧮 COSTEO Y RECETAS")
    nombres_tabs.append("💼 TESORERÍA Y GASTOS")
    nombres_tabs.append("📊 FINANZAS Y RENTABILIDAD")

tabs = st.tabs(nombres_tabs)
tab_ventas = tabs[0]
tab_entregas = tabs[1]
idx_tab_next = 2
tab_cocina = tabs[idx_tab_next] if PUEDE_VER_COCINA else None
if PUEDE_VER_COCINA:
    idx_tab_next += 1
tab_costeo = tabs[idx_tab_next] if ES_ADMIN else None
if ES_ADMIN:
    idx_tab_next += 1
tab_tesoreria = tabs[idx_tab_next] if ES_ADMIN else None
if ES_ADMIN:
    idx_tab_next += 1
tab_finanzas = tabs[idx_tab_next] if ES_ADMIN else None

ctx = {
    "sheet_inv": sheet_inv,
    "sheet_v": sheet_v,
    "sheet_gas": sheet_gas,
    "sheet_deudas": sheet_deudas,
    "sheet_entregas": sheet_entregas,
    "stock_bodega": stock_bodega_global,
    "stock_bodega_sabores": stock_bodega_sabores,
    "es_admin": ES_ADMIN,
    "es_produccion": ES_PRODUCCION,
    "user_name": st.session_state["user_name"],
}

with tab_ventas:
    render_tab_ventas(ctx)

with tab_entregas:
    render_tab_entregas(ctx)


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
                "• Cocina y Mermas: Hornea lotes (+12 a Bodega Central) y registra mermas de masa cruda, insumos o roles en bodega."
            )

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
                    while len(fila_encontrada) < 15:
                        fila_encontrada.append("")
                    b_folio = normalizar_folio(fila_encontrada[0])
                    b_sem, b_fecha, b_cli, b_cant, b_tot, b_prom, _, b_metodo, b_pago_con, b_estado = fila_encontrada[1:11]
                    b_prod = fila_encontrada[11] if fila_encontrada[11] else "Rol Clásico"
                    b_vend = fila_encontrada[12] if fila_encontrada[12] else ""
                    b_ref = fila_encontrada[13]
                    b_lug = fila_encontrada[14]
                    b_tot_f = float(str(b_tot).replace("$", "").replace(",", "") or 0)
                    b_prom_f = float(str(b_prom).replace("$", "").replace(",", "") or 0)
                    b_pago_f = float(str(b_pago_con).replace("$", "").replace(",", "") or b_tot_f)
                    b_cant_i = int(float(str(b_cant).replace(",", "") or 1))

                    st.success(f"Ticket listo: **#{b_folio}** | Cliente: **{b_cli}** | Total: **${b_tot_f:,.0f}** ({b_estado or 'ACTIVA'})")
                    pdf_rec = generar_pdf_ticket(
                        b_folio, b_sem, b_fecha, b_cli, b_cant_i,
                        b_tot_f, b_prom_f, b_metodo or "Efectivo",
                        b_pago_f, max(0.0, b_pago_f - b_tot_f),
                        b_estado or "ACTIVA", b_prod, atendio=b_vend,
                        ref_transfer=b_ref, lugar_entrega=b_lug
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
                                while len(fila_copy) < 15:
                                    fila_copy.append("")
                                fecha_dt = parsear_fecha_segura(fila_copy[2])
                                if fecha_dt and fecha_inicio <= fecha_dt <= fecha_fin:
                                    try:
                                        b_folio = normalizar_folio(fila_copy[0])
                                        b_sem, b_fecha, b_cli, b_cant, b_tot, b_prom, _, b_metodo, b_pago_con, b_estado = fila_copy[1:11]
                                        b_prod = fila_copy[11] if fila_copy[11] else "Rol Clásico"
                                        b_vend = fila_copy[12] if fila_copy[12] else ""
                                        b_ref = fila_copy[13]
                                        b_lug = fila_copy[14]
                                        b_tot_f = float(str(b_tot).replace("$", "").replace(",", "") or 0)
                                        b_prom_f = float(str(b_prom).replace("$", "").replace(",", "") or 0)
                                        b_pago_f = float(str(b_pago_con).replace("$", "").replace(",", "") or b_tot_f)
                                        b_cant_i = int(float(str(b_cant).replace(",", "") or 1))
                                        pdf_bytes = generar_pdf_ticket(
                                            b_folio, b_sem, b_fecha, b_cli, b_cant_i,
                                            b_tot_f, b_prom_f, b_metodo or "Efectivo",
                                            b_pago_f, max(0.0, b_pago_f - b_tot_f),
                                            b_estado or "ACTIVA", b_prod, atendio=b_vend,
                                            ref_transfer=b_ref, lugar_entrega=b_lug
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
                st.write("**3. ⚙️ Ajuste Manual de Bodega Central por Sabor (Deja registro en Ledger con costo $0):**")
                with st.form("ajuste_manual_base"):
                    st.caption("Ajusta el conteo físico real de cada sabor que tienes en Bodega Central (sin asignar):")
                    nuevos_sabores_manual = {}
                    c_am1, c_am2 = st.columns(2)
                    for i_am, sab in enumerate(SABORES_MENU):
                        with (c_am1 if i_am % 2 == 0 else c_am2):
                            nuevos_sabores_manual[sab] = st.number_input(
                                f"{sab} (actual: {stock_bodega_sabores.get(sab, 0)})",
                                min_value=0,
                                step=1,
                                value=int(stock_bodega_sabores.get(sab, 0)),
                                key=f"aj_man_{sab}",
                            )
                    motivo_ajuste = st.text_input("Motivo del ajuste", value="Conteo físico por sabor en bodega")
                    if st.form_submit_button("GUARDAR AJUSTE MANUAL POR SABOR", type="primary"):
                        deltas_aj = {
                            s: int(nuevos_sabores_manual[s]) - int(stock_bodega_sabores.get(s, 0))
                            for s in SABORES_MENU
                        }
                        ajustar_stock_sabores_lote(sheet_inv, deltas_aj)
                        cambios_txt = ", ".join(
                            f"{s.replace('Rol ', '')}: {d:+d}" for s, d in deltas_aj.items() if d != 0
                        ) or "Sin cambios"
                        registrar_ledger(
                            sheet_gas,
                            f"Ajuste Sabores ({cambios_txt} | {motivo_ajuste}) [{st.session_state['user_name']}]",
                            0.0,
                            sum(deltas_aj.values()),
                            "Ajuste Inventario"
                        )
                        st.cache_data.clear()
                        st.success(f"✅ Bodega Central actualizada ({cambios_txt}).")
                        st.rerun()

            st.divider()

        df_inv = obtener_df("Inventario")
        c_disp, c_compra = st.columns([1.45, 1])
        col_prod_inv = buscar_columna(df_inv, ["Producto"])
        col_cant_inv = buscar_columna(df_inv, ["Cantidad Actual", "Cantidad"])

        with c_disp:
            st.markdown("#### 🥐 Stock en Bodega Central (Separado por Sabor)")
            df_sab_bodega = pd.DataFrame([
                {"Sabor": s, "En Bodega Central": stock_bodega_sabores.get(s, 0)}
                for s in SABORES_MENU
            ])
            st.dataframe(df_sab_bodega, use_container_width=True, hide_index=True)

            st.markdown("#### 🏷️ Desechables y Etiquetas en Almacén")
            empaque_info = obtener_stock_desechables_empaque()
            cols_emp = st.columns(len(empaque_info))
            for idx_e, emp in enumerate(empaque_info):
                etiqueta_emp = f"🏷️ {emp['nombre_hoja']}" if "etiqueta" in emp["nombre_default"].lower() else f"📦 {emp['nombre_hoja']}"
                delta_txt = "Sin stock (no bloquea)" if emp["stock"] <= 0 else f"Alcanza p/ {emp['stock']} roles"
                cols_emp[idx_e].metric(etiqueta_emp, f"{emp['stock']} pzas", delta=delta_txt, delta_color="off")

            with st.expander("➕ Sumar Domos o Etiquetas rápido al almacén"):
                with st.form("form_restock_empaque"):
                    c_re1, c_re2 = st.columns(2)
                    item_emp_sel = c_re1.selectbox(
                        "Artículo de empaque:",
                        [e["nombre_hoja"] for e in empaque_info],
                    )
                    cant_emp_sum = c_re2.number_input("Cantidad a sumar (pzas)", min_value=1, step=10, value=50)
                    costo_emp_sum = st.number_input("Costo total ($) — pon 0 si solo es conteo inicial", min_value=0.0, step=10.0, value=0.0)
                    if st.form_submit_button("💾 SUMAR AL ALMACÉN", type="primary", use_container_width=True):
                        ajustar_stock_hoja(sheet_inv, item_emp_sel, cant_emp_sum, unidad="pza", categoria="Desechables")
                        registrar_ledger(
                            sheet_gas,
                            f"{item_emp_sel} [{st.session_state['user_name']}]",
                            costo_emp_sum,
                            cant_emp_sum,
                            "Desechables" if costo_emp_sum > 0 else "Ajuste Inventario",
                        )
                        st.cache_data.clear()
                        st.success(f"✅ +{cant_emp_sum} pzas de {item_emp_sel} agregadas al almacén.")
                        st.rerun()

            st.markdown("#### 📊 Todos los Insumos y Productos en Bodega")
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
                opciones_cat = ["Insumos", "Toppings", "Desechables", "Transporte", "Gastos Varios"]
                if ES_ADMIN:
                    opciones_cat.append("Pago de Deuda")
                cat_n = st.selectbox("Categoría", opciones_cat)
                uni_n = st.text_input("Unidad de medida (g, pza, ml)", value="g")

            costo_n = st.number_input("Costo Total ($)", min_value=0.0, step=10.0)
            cant_n = st.number_input("Cantidad comprada", min_value=0.0, step=10.0)
            cta_pago_rap = st.selectbox("Pagado desde:", ["Caja_Chica", "Banco", "Tarjeta_Credito", "Credito_Proveedor"], key="coc_cta_pago")

            if st.button("➕ GUARDAR COMPRA / GASTO", type="primary", use_container_width=True):
                if p_n and str(p_n).strip() != "":
                    nombre_limpio = str(p_n).strip()
                    if cat_n == "Pago de Deuda":
                        tc_rap = "PAGO_DEUDA"
                    elif cat_n in ("Transporte", "Gastos Varios"):
                        tc_rap = "OPEX"
                    else:
                        tc_rap = "COMPRA_INVENTARIO"
                    registrar_ledger(
                        sheet_gas,
                        f"{nombre_limpio} [{st.session_state['user_name']}]",
                        costo_n,
                        cant_n,
                        cat_n,
                        tipo_contable=tc_rap,
                        subcategoria_opex="Gasolina_Surtido" if cat_n == "Transporte" else ("Otros_Fijos" if tc_rap == "OPEX" else ""),
                        cuenta_pago=cta_pago_rap,
                        usuario=st.session_state["user_name"],
                    )
                    if cat_n != "Pago de Deuda" and cant_n > 0:
                        ajustar_stock_hoja(sheet_inv, nombre_limpio, cant_n, unidad=uni_n, categoria=cat_n)
                    st.cache_data.clear()
                    st.success(f"✅ Registro guardado ({tc_rap} vía {cta_pago_rap}).")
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
                "• Cada lote producido suma directo a Bodega Central.\n"
                "• Masa cruda: descuenta automáticamente los ingredientes de la masa sin sumar roles al stock."
            )

        modo_cocina = st.radio(
            "Selecciona una operación:",
            ["Producir Automático", "Producir Personalizado", "Registrar Merma"],
            horizontal=True
        )

        if modo_cocina == "Producir Automático":
            st.write(f"Descuenta la receta base y suma los roles producidos a cada sabor en Bodega Central (lote estándar: **{RENDIMIENTO_LOTE} roles**).")
            with st.expander("Ver receta base oficial por lote de 12 roles"):
                st.json(RECETA_ROL)

            with st.form("form_prod_auto_sabores"):
                st.caption("¿De qué sabores salieron los roles de este lote?")
                sabores_lote_auto = {}
                c_pa1, c_pa2 = st.columns(2)
                for i_pa, sab in enumerate(SABORES_MENU):
                    val_def = RENDIMIENTO_LOTE if i_pa == 0 else 0
                    with (c_pa1 if i_pa % 2 == 0 else c_pa2):
                        sabores_lote_auto[sab] = st.number_input(
                            sab,
                            min_value=0,
                            step=1,
                            value=val_def,
                            key=f"auto_sab_{sab}",
                        )
                if st.form_submit_button("🔥 PRODUCIR 1 LOTE Y SUMAR POR SABOR", type="primary"):
                    total_auto = sum(sabores_lote_auto.values())
                    if total_auto <= 0:
                        st.error("Indica al menos 1 rol producido en algún sabor.")
                    else:
                        with st.spinner("Actualizando bodega por sabor y empaques..."):
                            for ing, cant_r in RECETA_ROL.items():
                                ajustar_stock_hoja(sheet_inv, ing, -cant_r, unidad="g", categoria="Insumos")
                            ajustar_stock_sabores_lote(sheet_inv, sabores_lote_auto)
                            desc_emp = descontar_empaque_por_roles(sheet_inv, total_auto)
                            det_auto = ", ".join(
                                f"{c} {s.replace('Rol ', '')}" for s, c in sabores_lote_auto.items() if c > 0
                            )
                            registrar_ledger(
                                sheet_gas,
                                f"Lote {PRODUCTO_BASE} (+{total_auto} pzas: {det_auto}) - {st.session_state['user_name']}",
                                0.0,
                                total_auto,
                                "Producción",
                                tipo_contable="OPERATIVO_CERO",
                                usuario=st.session_state["user_name"],
                            )
                        st.cache_data.clear()
                        extra_emp = f" | Empaques descontados: {', '.join(desc_emp)}" if desc_emp else ""
                        st.success(f"✅ +{total_auto} roles sumados a Bodega Central ({det_auto}){extra_emp}.")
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
                st.divider()
                st.caption("Indica cuántos roles salieron de cada sabor en esta tanda:")
                sabores_lote_pers = {}
                c_pp1, c_pp2 = st.columns(2)
                for i_pp, sab in enumerate(SABORES_MENU):
                    val_def_p = RENDIMIENTO_LOTE if i_pp == 0 else 0
                    with (c_pp1 if i_pp % 2 == 0 else c_pp2):
                        sabores_lote_pers[sab] = st.number_input(
                            sab,
                            min_value=0,
                            step=1,
                            value=val_def_p,
                            key=f"pers_sab_{sab}",
                        )
                if st.form_submit_button("🛠️ REGISTRAR PRODUCCIÓN PERSONALIZADA", type="primary"):
                    piezas_obtenidas = sum(sabores_lote_pers.values())
                    if piezas_obtenidas <= 0:
                        st.error("Indica al menos 1 rol obtenido en algún sabor.")
                    else:
                        with st.spinner("Actualizando bodega por sabor y empaques..."):
                            for ing_usado, cant_usada in cantidades_usadas.items():
                                if cant_usada > 0:
                                    ajustar_stock_hoja(sheet_inv, ing_usado, -cant_usada, unidad="g", categoria="Insumos")
                            ajustar_stock_sabores_lote(sheet_inv, sabores_lote_pers)
                            desc_emp_p = descontar_empaque_por_roles(sheet_inv, piezas_obtenidas)
                            det_pers = ", ".join(
                                f"{c} {s.replace('Rol ', '')}" for s, c in sabores_lote_pers.items() if c > 0
                            )
                            registrar_ledger(
                                sheet_gas,
                                f"Lote Personalizado (+{piezas_obtenidas} pzas: {det_pers}) - {st.session_state['user_name']}",
                                0.0,
                                piezas_obtenidas,
                                "Producción",
                                tipo_contable="OPERATIVO_CERO",
                                usuario=st.session_state["user_name"],
                            )
                        st.cache_data.clear()
                        extra_emp_p = f" | Empaques descontados: {', '.join(desc_emp_p)}" if desc_emp_p else ""
                        st.success(f"✅ Producción registrada (+{piezas_obtenidas} roles: {det_pers}){extra_emp_p}.")
                        st.rerun()

        else:
            motor_merma_coc = obtener_resumen_motor_costeo()
            tipo_merma = st.radio(
                "¿Qué se mermó?",
                ["🥐 Masa cruda (equivalente en roles)", "🍩 Roles horneados en Bodega Central", "🧂 Insumo suelto en bodega"],
                horizontal=True
            )
            with st.form("form_merma"):
                if tipo_merma == "🥐 Masa cruda (equivalente en roles)":
                    roles_equiv = st.number_input("¿Para cuántos roles alcanzaba esa masa?", min_value=1, step=1, value=12)
                    motivo_merma = st.text_input("Motivo detallado de la pérdida", placeholder="Ej. No fermentó la masa")
                    if st.form_submit_button("🗑️ REGISTRAR MERMA DE MASA CRUDA", type="primary"):
                        if not motivo_merma.strip():
                            st.error("Escribe el motivo para dejar evidencia en bitácora.")
                        else:
                            factor = float(roles_equiv) / float(RENDIMIENTO_LOTE)
                            for ing_m, cant_m in RECETA_MASA.items():
                                ajustar_stock_hoja(sheet_inv, ing_m, -(cant_m * factor), unidad="g", categoria="Insumos")
                            costo_m_real = calcular_costo_merma_real("masa", "Masa", roles_equiv, motor_merma_coc)
                            registrar_ledger(
                                sheet_gas,
                                f"Masa cruda ({roles_equiv} roles) - {motivo_merma.strip()} [{st.session_state['user_name']}]",
                                0.0,
                                roles_equiv,
                                "Merma",
                                tipo_contable="OPERATIVO_CERO",
                                usuario=st.session_state["user_name"],
                                costo_merma_real=costo_m_real,
                            )
                            st.cache_data.clear()
                            st.success(f"✅ Merma de masa ({roles_equiv} roles) descontada y valuada en ${costo_m_real:,.2f} a costo real.")
                            st.rerun()

                elif tipo_merma == "🍩 Roles horneados en Bodega Central":
                    sabor_merma_bod = st.selectbox("Sabor del rol mermado:", SABORES_MENU)
                    cant_merma = st.number_input("Cantidad de roles terminados perdidos en bodega", min_value=1, step=1, value=1)
                    motivo_merma = st.text_input("Motivo de la merma", placeholder="Ej. Se quemaron en horno")
                    if st.form_submit_button("🗑️ REGISTRAR MERMA DE ROLES", type="primary"):
                        if not motivo_merma.strip():
                            st.error("Escribe el motivo para dejar evidencia en bitácora.")
                        else:
                            ajustar_stock_hoja(sheet_inv, sabor_merma_bod, -cant_merma, unidad="pza", categoria="Producto Terminado")
                            costo_m_real = calcular_costo_merma_real("rol", sabor_merma_bod, cant_merma, motor_merma_coc)
                            registrar_ledger(
                                sheet_gas,
                                f"{sabor_merma_bod} - {motivo_merma.strip()} [{st.session_state['user_name']}]",
                                0.0,
                                cant_merma,
                                "Merma",
                                tipo_contable="OPERATIVO_CERO",
                                usuario=st.session_state["user_name"],
                                costo_merma_real=costo_m_real,
                            )
                            st.cache_data.clear()
                            st.success(f"✅ Merma de {sabor_merma_bod} descontada y valuada en ${costo_m_real:,.2f} a costo real.")
                            st.rerun()

                else:
                    opciones_merma = df_inv[col_prod_inv].tolist() if (not df_inv.empty and col_prod_inv) else list(RECETA_ROL.keys())
                    opciones_merma = [x for x in opciones_merma if x != PRODUCTO_BASE and x not in SABORES_MENU]
                    item_merma = st.selectbox("Insumo con merma:", opciones_merma)
                    cant_merma = st.number_input("Cantidad perdida (g / ml / pza)", min_value=0.1, step=5.0, value=10.0)
                    motivo_merma = st.text_input("Motivo de la merma", placeholder="Ej. Queso crema caducado")
                    if st.form_submit_button("🗑️ REGISTRAR MERMA DE INSUMO", type="primary"):
                        if not motivo_merma.strip():
                            st.error("Escribe el motivo para dejar evidencia en bitácora.")
                        else:
                            ajustar_stock_hoja(sheet_inv, item_merma, -cant_merma, unidad="g", categoria="Insumos")
                            costo_m_real = calcular_costo_merma_real("insumo", item_merma, cant_merma, motor_merma_coc)
                            registrar_ledger(
                                sheet_gas,
                                f"{item_merma} - {motivo_merma.strip()} [{st.session_state['user_name']}]",
                                0.0,
                                cant_merma,
                                "Merma",
                                tipo_contable="OPERATIVO_CERO",
                                usuario=st.session_state["user_name"],
                                costo_merma_real=costo_m_real,
                            )
                            st.cache_data.clear()
                            st.success(f"✅ Merma descontada y valuada en ${costo_m_real:,.2f} a costo real.")
                            st.rerun()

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

        st.divider()
        st.download_button(
            "📥 DESCARGAR REPORTE DE INVENTARIO (PDF)",
            data=generar_pdf_inventario(df_inv),
            file_name="inventario_que_rollo.pdf",
            mime="application/pdf",
            type="primary",
        )


# ==========================================
#   PESTAÑA 4: COSTEO Y RECETAS (SOLO ADMIN)
# ==========================================
if ES_ADMIN and tab_costeo is not None:
    with tab_costeo:
        render_tab_costeo(ctx)


# ==========================================
#   PESTAÑA 5: TESORERÍA Y GASTOS (SOLO ADMIN)
# ==========================================
if ES_ADMIN and tab_tesoreria is not None:
    with tab_tesoreria:
        render_tab_tesoreria(ctx)


# ==========================================
#   PESTAÑA 6: FINANZAS Y RENTABILIDAD (SOLO ADMIN)
# ==========================================
if ES_ADMIN and tab_finanzas is not None:
    with tab_finanzas:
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
                        vals_p = ejecutar_con_reintento(sheet_permisos.get_all_values)
                        for u_target, habilitado in nuevos_permisos.items():
                            valor_txt = "SI" if habilitado else "NO"
                            encontrado_p = False
                            for r_i, fila_p in enumerate(vals_p[1:], start=2):
                                if fila_p and str(fila_p[0]).strip() == u_target:
                                    ejecutar_con_reintento(sheet_permisos.update_cell, r_i, 2, valor_txt)
                                    ejecutar_con_reintento(sheet_permisos.update_cell, r_i, 3, st.session_state["user_name"])
                                    encontrado_p = True
                                    break
                            if not encontrado_p:
                                ejecutar_con_reintento(sheet_permisos.append_row, [u_target, valor_txt, st.session_state["user_name"]])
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

        st.divider()
        st.markdown("#### 💵 Desglose de Caja (Efectivo vs Transferencia vs Tarjeta)")
        if desglose_mp_lista:
            cols_mp = st.columns(len(desglose_mp_lista))
            for idx, (mp_nom, mp_val) in enumerate(desglose_mp_lista):
                cols_mp[idx].metric(f"💳 {mp_nom}", f"${mp_val:,.2f}")
        else:
            st.info("Aún no hay ventas cobradas en este periodo.")

        if not df_v_apartados.empty:
            st.divider()
            st.markdown("#### 📌 Resumen de Apartados Pendientes (Puedes cobrarlos directo en Punto de Venta)")
            cols_mostrar = [c for c in [col_v_folio, col_v_fecha, col_v_cli, col_v_prod, col_v_cant, col_v_total] if c]
            st.dataframe(df_v_apartados[cols_mostrar], use_container_width=True)

        st.divider()
        sim_h1, sim_h2 = st.columns([8, 1])
        sim_h1.markdown("#### 🧮 Simulador de Rentabilidad por Costo Unitario")
        with sim_h2:
            boton_info(
                "Simulador de Margen (Costeo Real Qué Rollo)",
                "Ahora puedes ver tu costeo exacto por sabor en la pestaña 🧮 COSTEO Y RECETAS."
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

        st.divider()
        st.markdown("#### 🔍 Auditoría de Mermas y Cortesías")
        if not df_g.empty and col_g_cat:
            df_aud_mc = df_g[df_g[col_g_cat].apply(normalizar_texto).isin(["merma", "cortesia"])].copy()
            if not df_aud_mc.empty:
                st.dataframe(df_aud_mc.iloc[::-1].reset_index(drop=True), use_container_width=True)
            else:
                st.info("No hay mermas ni cortesías registradas todavía.")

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
                                ejecutar_con_reintento(sheet_deudas.update_cell, 2, 3, round(nuevo_abono, 2))
                                ejecutar_con_reintento(sheet_deudas.update_cell, 2, 4, round(nuevo_saldo, 2))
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
