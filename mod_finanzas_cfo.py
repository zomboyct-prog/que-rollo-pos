import io
import json
import math
import datetime
import pandas as pd
import streamlit as st

from config import (
    PRECIO_PIEZA_DEFAULT,
    META_ROLES_STAND,
    PRESUPUESTO_STAND,
    HEX_CANELA,
    HEX_ROSA,
    HEX_CAFE,
    EQUIPO_QUERROLLO,
    SUBCATEGORIAS_OPEX,
    boton_info,
)
from db_sheets import (
    obtener_df,
    obtener_df_costeo,
    obtener_df_fase2,
    obtener_carta_dinamica,
    obtener_stock_bodega_sabores,
    tiene_acceso_cocina,
    normalizar_texto,
    parsear_fecha_segura,
    buscar_columna,
    limpiar_numero_serie,
    ejecutar_con_reintento,
    parsear_sabores_texto,
    calcular_custodia_equipo,
    calcular_resumen_stock_global,
    calcular_saldos_tesoreria,
)
from mod_costeo import (
    obtener_resumen_motor_costeo,
)
from pdf_utils import generar_pdf_estados_financieros_cfo


def _to_float(val, default=0.0):
    try:
        s = str(val).replace("$", "").replace(",", "").replace("%", "").strip()
        return float(s) if s != "" else float(default)
    except Exception:
        return float(default)


def _rango_fechas_periodo(periodo, fecha_ini_custom=None, fecha_fin_custom=None):
    hoy = datetime.date.today()
    if periodo == "Hoy":
        return hoy, hoy
    if periodo == "Esta semana":
        inicio_sem = hoy - datetime.timedelta(days=hoy.weekday())
        return inicio_sem, hoy
    if periodo == "Este mes":
        return hoy.replace(day=1), hoy
    if periodo == "Este trimestre":
        mes_trim = ((hoy.month - 1) // 3) * 3 + 1
        return datetime.date(hoy.year, mes_trim, 1), hoy
    if periodo == "Este año":
        return datetime.date(hoy.year, 1, 1), hoy
    if periodo == "Rango personalizado":
        f1 = fecha_ini_custom or (hoy - datetime.timedelta(days=30))
        f2 = fecha_fin_custom or hoy
        return (f1, f2) if f1 <= f2 else (f2, f1)
    return None, None  # Todo el historial


def _filtrar_df_rango(df, col_fecha, f_ini, f_fin):
    if df is None or df.empty or not col_fecha:
        return pd.DataFrame() if df is None else df.copy()
    if f_ini is None and f_fin is None:
        return df.copy()
    fechas = df[col_fecha].apply(parsear_fecha_segura)
    mask = fechas.apply(
        lambda d: d is not None
        and (f_ini is None or d >= f_ini)
        and (f_fin is None or d <= f_fin)
    )
    return df[mask].copy()


def _inferir_tipo_contable_gasto(row, col_tc, col_cat, col_cos):
    """Mantiene compatibilidad total con filas históricas anteriores a Fase 2."""
    if col_tc:
        tc = str(row.get(col_tc, "")).strip().upper()
        if tc:
            return tc
    cat_n = normalizar_texto(row.get(col_cat, "")) if col_cat else ""
    costo = _to_float(row.get(col_cos, 0.0)) if col_cos else 0.0
    if costo <= 0 or cat_n in ("merma", "cortesia", "produccion", "ajuste inventario"):
        return "OPERATIVO_CERO"
    if "deuda" in cat_n:
        return "PAGO_DEUDA"
    if "activo" in cat_n or "equipo" in cat_n:
        return "ACTIVO_FIJO"
    if any(k in cat_n for k in ("insumo", "topping", "desechable", "empaque", "cafeteria")):
        return "COMPRA_INVENTARIO"
    return "OPEX"


def _inferir_subcat_opex(row, col_sub, col_cat, col_prod):
    if col_sub:
        sub = str(row.get(col_sub, "")).strip()
        if sub:
            return sub
    txt = normalizar_texto(
        f"{row.get(col_cat, '') if col_cat else ''} {row.get(col_prod, '') if col_prod else ''}"
    )
    if "reparto" in txt or "envio" in txt or "entrega" in txt:
        return "Gasolina_Reparto"
    if "gasolina" in txt or "transporte" in txt or "surtido" in txt:
        return "Gasolina_Surtido"
    if "gas" in txt:
        return "Gas_LP"
    if "cfe" in txt or "luz" in txt or "electric" in txt:
        return "CFE"
    if "limp" in txt or "jabon" in txt or "servilleta" in txt:
        return "Limpieza"
    if "publi" in txt or "ads" in txt or "facebook" in txt or "insta" in txt:
        return "Publicidad"
    if "renta" in txt:
        return "Renta"
    if "nomina" in txt or "sueldo" in txt:
        return "Nomina"
    if "manten" in txt:
        return "Mantenimiento"
    return "Otros_Fijos"


def _calcular_depreciacion_activos(df_activos, fecha_corte, meses_periodo=1.0):
    """Calcula valor adquisición, depreciación mensual, depreciación acumulada a fecha de corte y valor neto."""
    if df_activos is None or df_activos.empty:
        return {
            "costo_bruto": 0.0,
            "dep_mensual": 0.0,
            "dep_periodo": 0.0,
            "dep_acumulada": 0.0,
            "valor_neto": 0.0,
        }
    costo_bruto = 0.0
    dep_mensual = 0.0
    dep_acum = 0.0
    for _, r in df_activos.iterrows():
        est = str(r.get("Estado", "ACTIVO")).strip().upper()
        if est == "BAJA":
            continue
        c_adq = _to_float(r.get("Costo_Adquisicion", 0.0))
        rescate = _to_float(r.get("Valor_Rescate", 0.0))
        vida_m = max(1, int(_to_float(r.get("Vida_Util_Meses", 36), 36)))
        f_comp = parsear_fecha_segura(r.get("Fecha_Compra", "")) or fecha_corte
        if f_comp > fecha_corte:
            continue
        depreciable = max(0.0, c_adq - rescate)
        dm = depreciable / vida_m
        meses_uso = max(0, (fecha_corte.year - f_comp.year) * 12 + (fecha_corte.month - f_comp.month))
        da = min(depreciable, dm * meses_uso)
        costo_bruto += c_adq
        dep_mensual += dm
        dep_acum += da

    return {
        "costo_bruto": round(costo_bruto, 2),
        "dep_mensual": round(dep_mensual, 2),
        "dep_periodo": round(dep_mensual * max(0.0, meses_periodo), 2),
        "dep_acumulada": round(dep_acum, 2),
        "valor_neto": round(max(0.0, costo_bruto - dep_acum), 2),
    }


def calcular_estado_resultados(
    df_v_filt, df_g_filt, df_activos, motor, tasa_impuesto_pct,
    f_ini=None, f_fin=None
):
    """
    Construye el Estado de Resultados (P&L) completo con columna $ MXN y % sobre Ventas Netas.
    """
    ingresos_por_canal = {
        "Mostrador": 0.0,
        "Envío Propio": 0.0,
        "DiDi Food": 0.0,
        "Uber Eats": 0.0,
        "Eventos / Mayoreo": 0.0,
    }
    ingresos_envio = 0.0
    descuentos = 0.0
    comisiones = 0.0
    cogs_ventas = 0.0
    unidades_vendidas = 0.0
    ventas_activas_n = 0
    por_cobrar_periodo = 0.0

    costo_base_def = float(motor["res_base"]["costo_rol_real_con_f"]) + float(motor["costo_emp_ind"])

    if df_v_filt is not None and not df_v_filt.empty:
        col_est = buscar_columna(df_v_filt, ["Estado"])
        col_tot = buscar_columna(df_v_filt, ["Total"])
        col_cant = buscar_columna(df_v_filt, ["Cantidad", "Cant"])
        col_canal = buscar_columna(df_v_filt, ["Canal"])
        col_desc = buscar_columna(df_v_filt, ["Descuento"])
        col_com = buscar_columna(df_v_filt, ["Comision_Canal"])
        col_env = buscar_columna(df_v_filt, ["Ingreso_Envio"])
        col_cogs = buscar_columna(df_v_filt, ["COGS_Real"])

        for _, r in df_v_filt.iterrows():
            est = normalizar_texto(r.get(col_est, "activa")) if col_est else "activa"
            tot = _to_float(r.get(col_tot, 0.0)) if col_tot else 0.0
            if est == "cancelado":
                continue
            if est == "apartado":
                por_cobrar_periodo += tot
                continue

            ventas_activas_n += 1
            cant = _to_float(r.get(col_cant, 0.0)) if col_cant else 0.0
            unidades_vendidas += cant
            desc_r = _to_float(r.get(col_desc, 0.0)) if col_desc else 0.0
            com_r = _to_float(r.get(col_com, 0.0)) if col_com else 0.0
            env_r = _to_float(r.get(col_env, 0.0)) if col_env else 0.0
            cogs_r = _to_float(r.get(col_cogs, -1.0), -1.0) if col_cogs else -1.0
            if cogs_r < 0:
                cogs_r = round(cant * costo_base_def, 2)

            canal_raw = str(r.get(col_canal, "Mostrador")).strip() if col_canal else "Mostrador"
            canal_key = canal_raw if canal_raw in ingresos_por_canal else "Mostrador"

            # Ingreso bruto de producto antes de descuento (excluyendo envío que va separado)
            bruto_prod = max(0.0, tot - env_r + desc_r)
            ingresos_por_canal[canal_key] += bruto_prod
            ingresos_envio += env_r
            descuentos += desc_r
            comisiones += com_r
            cogs_ventas += cogs_r

    ingresos_brutos_totales = sum(ingresos_por_canal.values()) + ingresos_envio
    ventas_netas = max(0.0, ingresos_brutos_totales - descuentos - comisiones)

    # OPEX y Mermas/Cortesías valuadas desde Gastos
    opex_desglose = {k: 0.0 for k in SUBCATEGORIAS_OPEX}
    costo_mermas_cortesias = 0.0
    piezas_mermadas = 0.0

    if df_g_filt is not None and not df_g_filt.empty:
        col_cos = buscar_columna(df_g_filt, ["Costo Total", "Costo"])
        col_cat = buscar_columna(df_g_filt, ["Categoria"])
        col_prod = buscar_columna(df_g_filt, ["Producto"])
        col_cant_g = buscar_columna(df_g_filt, ["Cantidad"])
        col_tc = buscar_columna(df_g_filt, ["Tipo_Contable"])
        col_sub = buscar_columna(df_g_filt, ["Subcategoria_OPEX"])
        col_cmr = buscar_columna(df_g_filt, ["Costo_Merma_Real"])

        for _, r in df_g_filt.iterrows():
            tc = _inferir_tipo_contable_gasto(r, col_tc, col_cat, col_cos)
            cat_n = normalizar_texto(r.get(col_cat, "")) if col_cat else ""
            costo = _to_float(r.get(col_cos, 0.0)) if col_cos else 0.0
            cant_g = _to_float(r.get(col_cant_g, 0.0)) if col_cant_g else 0.0

            if cat_n in ("merma", "cortesia"):
                cmr = _to_float(r.get(col_cmr, 0.0)) if col_cmr else 0.0
                if cmr <= 0 and cant_g > 0:
                    prod_txt = str(r.get(col_prod, "")) if col_prod else ""
                    if "rol" in normalizar_texto(prod_txt) or "masa" in normalizar_texto(prod_txt):
                        cmr = cant_g * float(motor["res_base"]["costo_rol_real_con_f"])
                costo_mermas_cortesias += cmr
                if cat_n == "merma":
                    piezas_mermadas += cant_g
            elif tc == "OPEX" and costo > 0:
                sub = _inferir_subcat_opex(r, col_sub, col_cat, col_prod)
                opex_desglose[sub] = opex_desglose.get(sub, 0.0) + costo

    cogs_total = cogs_ventas + costo_mermas_cortesias
    utilidad_bruta = ventas_netas - cogs_total
    opex_total = sum(opex_desglose.values())
    ebitda = utilidad_bruta - opex_total

    # Depreciación prorrateada al periodo analizado
    hoy = datetime.date.today()
    fecha_corte = f_fin or hoy
    if f_ini and f_fin:
        dias_p = max(1, (f_fin - f_ini).days + 1)
        meses_p = dias_p / 30.0
    else:
        meses_p = 1.0
    dep_info = _calcular_depreciacion_activos(df_activos, fecha_corte, meses_periodo=meses_p)
    depreciacion_periodo = dep_info["dep_periodo"] if (f_ini or f_fin) else dep_info["dep_acumulada"]

    utilidad_antes_imp = ebitda - depreciacion_periodo
    provision_impuestos = max(0.0, utilidad_antes_imp * (float(tasa_impuesto_pct) / 100.0))
    utilidad_neta = utilidad_antes_imp - provision_impuestos

    def _pct(monto):
        return round((monto / ventas_netas * 100.0), 1) if ventas_netas > 0 else 0.0

    # Tabla estructurada P&L
    pnl_rows = []
    for canal_n, monto_c in ingresos_por_canal.items():
        if monto_c > 0 or canal_n == "Mostrador":
            pnl_rows.append({"Concepto": f"Ingresos — {canal_n}", "Monto ($ MXN)": round(monto_c, 2), "% Ventas Netas": _pct(monto_c), "es_total": False})
    if ingresos_envio > 0:
        pnl_rows.append({"Concepto": "(+) Ingresos por Tarifa de Envío", "Monto ($ MXN)": round(ingresos_envio, 2), "% Ventas Netas": _pct(ingresos_envio), "es_total": False})
    pnl_rows.append({"Concepto": "INGRESOS BRUTOS TOTALES", "Monto ($ MXN)": round(ingresos_brutos_totales, 2), "% Ventas Netas": _pct(ingresos_brutos_totales), "es_total": True})
    pnl_rows.append({"Concepto": "(-) Descuentos y Promociones", "Monto ($ MXN)": round(-descuentos, 2), "% Ventas Netas": _pct(-descuentos), "es_total": False})
    pnl_rows.append({"Concepto": "(-) Comisiones de Apps y Terminales", "Monto ($ MXN)": round(-comisiones, 2), "% Ventas Netas": _pct(-comisiones), "es_total": False})
    pnl_rows.append({"Concepto": "(=) VENTAS NETAS", "Monto ($ MXN)": round(ventas_netas, 2), "% Ventas Netas": 100.0 if ventas_netas > 0 else 0.0, "es_total": True})
    pnl_rows.append({"Concepto": "(-) Costo de Ventas — Recetas, Toppings y Empaques", "Monto ($ MXN)": round(-cogs_ventas, 2), "% Ventas Netas": _pct(-cogs_ventas), "es_total": False})
    pnl_rows.append({"Concepto": "(-) Mermas y Cortesías (Valuadas a Costo Real)", "Monto ($ MXN)": round(-costo_mermas_cortesias, 2), "% Ventas Netas": _pct(-costo_mermas_cortesias), "es_total": False})
    pnl_rows.append({"Concepto": "(=) UTILIDAD BRUTA", "Monto ($ MXN)": round(utilidad_bruta, 2), "% Ventas Netas": _pct(utilidad_bruta), "es_total": True})

    etiquetas_opex = {
        "Gas_LP": "Gas LP (Horno)",
        "CFE": "Electricidad (CFE)",
        "Gasolina_Surtido": "Gasolina de Surtido / Compras",
        "Gasolina_Reparto": "Gasolina de Reparto / Envío Propio",
        "Limpieza": "Limpieza e Insumos Indirectos",
        "Publicidad": "Publicidad y Marketing",
        "Renta": "Renta",
        "Nomina": "Nómina / Mano de Obra",
        "Mantenimiento": "Mantenimiento",
        "Otros_Fijos": "Otros Gastos Fijos",
    }
    for sub_k, monto_op in opex_desglose.items():
        if monto_op > 0:
            pnl_rows.append({
                "Concepto": f"(-) OPEX: {etiquetas_opex.get(sub_k, sub_k)}",
                "Monto ($ MXN)": round(-monto_op, 2),
                "% Ventas Netas": _pct(-monto_op),
                "es_total": False,
            })
    pnl_rows.append({"Concepto": "(-) TOTAL GASTOS OPERATIVOS (OPEX)", "Monto ($ MXN)": round(-opex_total, 2), "% Ventas Netas": _pct(-opex_total), "es_total": True})
    pnl_rows.append({"Concepto": "(=) UTILIDAD OPERATIVA (EBITDA)", "Monto ($ MXN)": round(ebitda, 2), "% Ventas Netas": _pct(ebitda), "es_total": True})
    pnl_rows.append({"Concepto": "(-) Depreciación de Equipo", "Monto ($ MXN)": round(-depreciacion_periodo, 2), "% Ventas Netas": _pct(-depreciacion_periodo), "es_total": False})
    pnl_rows.append({"Concepto": f"(-) Provisión de Impuestos ({tasa_impuesto_pct:.1f}%)", "Monto ($ MXN)": round(-provision_impuestos, 2), "% Ventas Netas": _pct(-provision_impuestos), "es_total": False})
    pnl_rows.append({"Concepto": "(=) UTILIDAD NETA DEL PERIODO", "Monto ($ MXN)": round(utilidad_neta, 2), "% Ventas Netas": _pct(utilidad_neta), "es_total": True})

    return {
        "rows": pnl_rows,
        "ingresos_brutos": round(ingresos_brutos_totales, 2),
        "ingresos_envio": round(ingresos_envio, 2),
        "descuentos": round(descuentos, 2),
        "comisiones": round(comisiones, 2),
        "ventas_netas": round(ventas_netas, 2),
        "cogs_ventas": round(cogs_ventas, 2),
        "costo_mermas_cortesias": round(costo_mermas_cortesias, 2),
        "cogs_total": round(cogs_total, 2),
        "utilidad_bruta": round(utilidad_bruta, 2),
        "margen_bruto_pct": _pct(utilidad_bruta),
        "opex_desglose": opex_desglose,
        "opex_total": round(opex_total, 2),
        "ebitda": round(ebitda, 2),
        "depreciacion": round(depreciacion_periodo, 2),
        "impuestos": round(provision_impuestos, 2),
        "utilidad_neta": round(utilidad_neta, 2),
        "margen_neto_pct": _pct(utilidad_neta),
        "unidades_vendidas": unidades_vendidas,
        "ventas_activas_n": ventas_activas_n,
        "ticket_promedio": round(ventas_netas / ventas_activas_n, 2) if ventas_activas_n > 0 else 0.0,
        "por_cobrar_periodo": round(por_cobrar_periodo, 2),
        "piezas_mermadas": piezas_mermadas,
        "gasolina_reparto_real": round(opex_desglose.get("Gasolina_Reparto", 0.0), 2),
    }


def calcular_balance_general(
    df_v_corte, df_g_corte, df_mov_corte, df_deudas, df_activos,
    motor, resumen_stock, pnl_acumulado, fecha_corte
):
    """
    Calcula el Balance General real a la fecha de corte y valida ACTIVO = PASIVO + CAPITAL.
    """
    cfg = motor["cfg"]
    saldos = calcular_saldos_tesoreria(df_v_corte, df_g_corte, df_mov_corte, df_deudas, cfg)

    # 1. Valuación de Inventario al Costo Real
    val_insumos = 0.0
    for d in motor["catalogo"].values():
        if normalizar_texto(d["categoria"]) != "preparaciones" and d["stock"] > 0:
            val_insumos += float(d["stock"]) * float(d["costo_unitario"])

    val_roles_term = 0.0
    mapa_carta = motor["mapa_carta"]
    costo_def_rol = float(motor["res_base"]["costo_rol_real_con_f"]) + float(motor["costo_emp_ind"])
    for sabor_n, cant_tot in resumen_stock.get("por_sabor_total", {}).items():
        if cant_tot > 0:
            s_info = mapa_carta.get(normalizar_texto(sabor_n))
            c_unit = float(s_info["COGS Real Contable ($)"]) if s_info else costo_def_rol
            val_roles_term += cant_tot * c_unit

    val_inventario_total = round(val_insumos + val_roles_term, 2)

    # 2. Activo Fijo Neto
    dep_info = _calcular_depreciacion_activos(df_activos, fecha_corte, meses_periodo=1.0)

    activo_circulante = (
        saldos["Caja_Chica"]
        + saldos["Banco"]
        + saldos["Saldo_Por_Liberar"]
        + saldos["Cuentas_Por_Cobrar"]
        + val_inventario_total
    )
    total_activo = activo_circulante + dep_info["valor_neto"]

    # 3. Pasivo Circulante vs Largo Plazo
    pasivo_corto = 0.0
    pasivo_largo = 0.0
    if df_deudas is not None and not df_deudas.empty:
        col_sa = buscar_columna(df_deudas, ["Saldo Pendiente"])
        col_pl = buscar_columna(df_deudas, ["Plazo"])
        for _, r in df_deudas.iterrows():
            sal = _to_float(r.get(col_sa, 0.0)) if col_sa else 0.0
            if sal <= 0:
                continue
            pl = str(r.get(col_pl, "CORTO")).strip().upper() if col_pl else "CORTO"
            if pl == "LARGO":
                pasivo_largo += sal
            else:
                pasivo_corto += sal

    impuestos_por_pagar = max(0.0, float(pnl_acumulado.get("impuestos", 0.0)))
    pasivo_circulante_tot = pasivo_corto + impuestos_por_pagar
    total_pasivo = pasivo_circulante_tot + pasivo_largo

    # 4. Capital Contable
    cap_inicial = float(cfg.get("capital_inicial_aportado", 0.0))
    aportaciones_extra = max(0.0, saldos["Aportaciones_Capital"] - cap_inicial)
    retiros = saldos["Retiros_Capital"]
    utilidad_acum = float(pnl_acumulado.get("utilidad_neta", 0.0))
    total_capital = cap_inicial + aportaciones_extra - retiros + utilidad_acum

    pasivo_mas_capital = total_pasivo + total_capital
    diferencia = round(total_activo - pasivo_mas_capital, 2)

    activos_rows = [
        {"Cuenta": "Efectivo en Caja Chica", "Monto ($ MXN)": round(saldos["Caja_Chica"], 2), "es_total": False},
        {"Cuenta": "Bancos / Mercado Pago", "Monto ($ MXN)": round(saldos["Banco"], 2), "es_total": False},
        {"Cuenta": "Saldos por Liberar (Apps / Terminal)", "Monto ($ MXN)": round(saldos["Saldo_Por_Liberar"], 2), "es_total": False},
        {"Cuenta": "Cuentas por Cobrar (Apartados Clientes)", "Monto ($ MXN)": round(saldos["Cuentas_Por_Cobrar"], 2), "es_total": False},
        {"Cuenta": "Inventario Insumos, Toppings y Empaques (Costo Real)", "Monto ($ MXN)": round(val_insumos, 2), "es_total": False},
        {"Cuenta": "Inventario Producto Terminado (Roles en Bodega y Equipo)", "Monto ($ MXN)": round(val_roles_term, 2), "es_total": False},
        {"Cuenta": "SUBTOTAL ACTIVO CIRCULANTE", "Monto ($ MXN)": round(activo_circulante, 2), "es_total": True},
        {"Cuenta": "Equipo de Cocina, Stand y POS (Valor Bruto)", "Monto ($ MXN)": dep_info["costo_bruto"], "es_total": False},
        {"Cuenta": "(-) Depreciación Acumulada", "Monto ($ MXN)": round(-dep_info["dep_acumulada"], 2), "es_total": False},
        {"Cuenta": "SUBTOTAL ACTIVO NO CIRCULANTE (FIJO NETO)", "Monto ($ MXN)": dep_info["valor_neto"], "es_total": True},
        {"Cuenta": "TOTAL ACTIVO", "Monto ($ MXN)": round(total_activo, 2), "es_total": True},
    ]

    pasivos_rows = [
        {"Cuenta": "Cuentas por Pagar / Proveedores / TDC (Corto Plazo)", "Monto ($ MXN)": round(pasivo_corto, 2), "es_total": False},
        {"Cuenta": "Provisión de Impuestos por Pagar", "Monto ($ MXN)": round(impuestos_por_pagar, 2), "es_total": False},
        {"Cuenta": "SUBTOTAL PASIVO CIRCULANTE", "Monto ($ MXN)": round(pasivo_circulante_tot, 2), "es_total": True},
        {"Cuenta": "Préstamos y Financiamientos a Largo Plazo", "Monto ($ MXN)": round(pasivo_largo, 2), "es_total": False},
        {"Cuenta": "TOTAL PASIVO", "Monto ($ MXN)": round(total_pasivo, 2), "es_total": True},
    ]

    capital_rows = [
        {"Cuenta": "Capital Inicial Aportado", "Monto ($ MXN)": round(cap_inicial, 2), "es_total": False},
        {"Cuenta": "(+) Aportaciones Adicionales de Capital", "Monto ($ MXN)": round(aportaciones_extra, 2), "es_total": False},
        {"Cuenta": "(-) Retiros del Dueño", "Monto ($ MXN)": round(-retiros, 2), "es_total": False},
        {"Cuenta": "(+) Utilidad Neta Acumulada (Ligada a P&L)", "Monto ($ MXN)": round(utilidad_acum, 2), "es_total": False},
        {"Cuenta": "TOTAL CAPITAL CONTABLE", "Monto ($ MXN)": round(total_capital, 2), "es_total": True},
    ]

    return {
        "activos_rows": activos_rows,
        "pasivos_rows": pasivos_rows,
        "capital_rows": capital_rows,
        "saldos": saldos,
        "val_inventario": val_inventario_total,
        "totales": {
            "total_activo": round(total_activo, 2),
            "total_pasivo": round(total_pasivo, 2),
            "total_capital": round(total_capital, 2),
            "pasivo_mas_capital": round(pasivo_mas_capital, 2),
            "diferencia": diferencia,
        },
    }


def calcular_flujo_efectivo(df_v_filt, df_g_filt, df_mov_filt, saldos_actuales, pnl_periodo):
    """
    Flujo de Efectivo separado en Operación, Inversión y Financiamiento,
    dejando clara la diferencia entre Utilidad Contable y Dinero Real Disponible Hoy.
    """
    cobros_clientes = 0.0
    if df_v_filt is not None and not df_v_filt.empty:
        col_est = buscar_columna(df_v_filt, ["Estado"])
        col_tot = buscar_columna(df_v_filt, ["Total"])
        col_com = buscar_columna(df_v_filt, ["Comision_Canal"])
        for _, r in df_v_filt.iterrows():
            est = normalizar_texto(r.get(col_est, "activa")) if col_est else "activa"
            if est in ("cancelado", "apartado"):
                continue
            tot = _to_float(r.get(col_tot, 0.0)) if col_tot else 0.0
            com = _to_float(r.get(col_com, 0.0)) if col_com else 0.0
            cobros_clientes += max(0.0, tot - com)

    pagos_inv = 0.0
    pagos_opex = 0.0
    pagos_equipo = 0.0
    pagos_deuda = 0.0

    if df_g_filt is not None and not df_g_filt.empty:
        col_cos = buscar_columna(df_g_filt, ["Costo Total", "Costo"])
        col_cat = buscar_columna(df_g_filt, ["Categoria"])
        col_tc = buscar_columna(df_g_filt, ["Tipo_Contable"])
        col_cta = buscar_columna(df_g_filt, ["Cuenta_Pago"])

        for _, r in df_g_filt.iterrows():
            costo = _to_float(r.get(col_cos, 0.0)) if col_cos else 0.0
            if costo <= 0:
                continue
            cta = str(r.get(col_cta, "Caja_Chica")).strip() if col_cta else "Caja_Chica"
            if cta in ("Tarjeta_Credito", "Credito_Proveedor"):
                # Compras a crédito no sacan efectivo todavía hasta que se pague la deuda
                continue
            tc = _inferir_tipo_contable_gasto(r, col_tc, col_cat, col_cos)
            if tc == "COMPRA_INVENTARIO":
                pagos_inv += costo
            elif tc == "OPEX":
                pagos_opex += costo
            elif tc == "ACTIVO_FIJO":
                pagos_equipo += costo
            elif tc == "PAGO_DEUDA":
                pagos_deuda += costo

    aportaciones = 0.0
    retiros = 0.0
    if df_mov_filt is not None and not df_mov_filt.empty:
        for _, r in df_mov_filt.iterrows():
            tf = str(r.get("Tipo_Flujo", "")).strip().upper()
            m = _to_float(r.get("Monto", 0.0))
            if tf == "APORTACION_CAPITAL":
                aportaciones += m
            elif tf == "RETIRO_CAPITAL":
                retiros += m

    flujo_operacion = cobros_clientes - pagos_inv - pagos_opex
    flujo_inversion = -pagos_equipo
    flujo_financiamiento = aportaciones - retiros - pagos_deuda
    flujo_neto_periodo = flujo_operacion + flujo_inversion + flujo_financiamiento
    disponible_hoy = float(saldos_actuales.get("Caja_Chica", 0.0)) + float(saldos_actuales.get("Banco", 0.0))

    rows = [
        {"Cuenta": "Cobros netos de clientes (Ventas cobradas)", "Monto ($ MXN)": round(cobros_clientes, 2), "es_total": False},
        {"Cuenta": "(-) Compras de inventario pagadas de contado", "Monto ($ MXN)": round(-pagos_inv, 2), "es_total": False},
        {"Cuenta": "(-) Gastos operativos (OPEX) pagados de contado", "Monto ($ MXN)": round(-pagos_opex, 2), "es_total": False},
        {"Cuenta": "(=) FLUJO NETO DE OPERACIÓN", "Monto ($ MXN)": round(flujo_operacion, 2), "es_total": True},
        {"Cuenta": "(-) Compra de Equipo / Activo Fijo de contado", "Monto ($ MXN)": round(-pagos_equipo, 2), "es_total": False},
        {"Cuenta": "(=) FLUJO NETO DE INVERSIÓN", "Monto ($ MXN)": round(flujo_inversion, 2), "es_total": True},
        {"Cuenta": "(+) Aportaciones de Capital del Dueño", "Monto ($ MXN)": round(aportaciones, 2), "es_total": False},
        {"Cuenta": "(-) Pagos a Deudas / Tarjetas", "Monto ($ MXN)": round(-pagos_deuda, 2), "es_total": False},
        {"Cuenta": "(-) Retiros del Dueño", "Monto ($ MXN)": round(-retiros, 2), "es_total": False},
        {"Cuenta": "(=) FLUJO NETO DE FINANCIAMIENTO", "Monto ($ MXN)": round(flujo_financiamiento, 2), "es_total": True},
        {"Cuenta": "VARIACIÓN NETA DE EFECTIVO EN EL PERIODO", "Monto ($ MXN)": round(flujo_neto_periodo, 2), "es_total": True},
        {"Cuenta": "DINERO REAL DISPONIBLE HOY (CAJA + BANCO)", "Monto ($ MXN)": round(disponible_hoy, 2), "es_total": True},
    ]

    return {
        "rows": rows,
        "flujo_operacion": round(flujo_operacion, 2),
        "flujo_inversion": round(flujo_inversion, 2),
        "flujo_financiamiento": round(flujo_financiamiento, 2),
        "flujo_neto": round(flujo_neto_periodo, 2),
        "disponible_hoy": round(disponible_hoy, 2),
        "utilidad_contable": float(pnl_periodo.get("utilidad_neta", 0.0)),
    }


def calcular_matriz_menu(df_v_filt, motor):
    """
    Construye la Matriz de Menú (Volumen vendido vs. Utilidad en pesos por sabor),
    leyendo Detalle_Items_JSON si existe o parseando el texto histórico de Producto.
    """
    mapa_carta = motor["mapa_carta"]
    costo_def = float(motor["res_base"]["costo_rol_real_con_f"]) + float(motor["costo_emp_ind"])
    acum = {}

    if df_v_filt is None or df_v_filt.empty:
        return pd.DataFrame()

    col_est = buscar_columna(df_v_filt, ["Estado"])
    col_prod = buscar_columna(df_v_filt, ["Producto", "Sabor"])
    col_det = buscar_columna(df_v_filt, ["Detalle_Items_JSON"])

    for _, r in df_v_filt.iterrows():
        est = normalizar_texto(r.get(col_est, "activa")) if col_est else "activa"
        if est in ("cancelado", "apartado"):
            continue

        items_leidos = []
        if col_det and str(r.get(col_det, "")).strip():
            try:
                items_leidos = json.loads(str(r.get(col_det)))
            except Exception:
                items_leidos = []

        if items_leidos:
            for it in items_leidos:
                desc = str(it.get("desc", "")).strip()
                cant = int(_to_float(it.get("cant", 0)))
                sub = _to_float(it.get("subtotal", 0.0))
                if not desc or cant <= 0:
                    continue
                s_match = None
                desc_n = normalizar_texto(desc)
                for k_s, s_d in sorted(mapa_carta.items(), key=lambda x: len(x[0]), reverse=True):
                    if k_s in desc_n or k_s.replace("rol ", "") in desc_n:
                        s_match = s_d
                        break
                if s_match:
                    nombre_m = s_match["Sabor"]
                    c_unit = float(s_match["Costo Variable ($)"])
                elif "cafe" in desc_n:
                    nombre_m = desc
                    c_unit = 14.0
                else:
                    nombre_m = desc
                    c_unit = costo_def

                if nombre_m not in acum:
                    acum[nombre_m] = {"Unidades": 0, "Ingresos ($)": 0.0, "Costo Est. ($)": 0.0}
                acum[nombre_m]["Unidades"] += cant
                acum[nombre_m]["Ingresos ($)"] += sub
                acum[nombre_m]["Costo Est. ($)"] += cant * c_unit
        elif col_prod:
            sab_dict = parsear_sabores_texto(str(r.get(col_prod, "")))
            for sab_k, qty_s in sab_dict.items():
                if qty_s <= 0:
                    continue
                s_d = mapa_carta.get(normalizar_texto(sab_k))
                p_u = float(s_d["Precio Mostrador ($)"]) if s_d else PRECIO_PIEZA_DEFAULT
                c_u = float(s_d["Costo Variable ($)"]) if s_d else costo_def
                if sab_k not in acum:
                    acum[sab_k] = {"Unidades": 0, "Ingresos ($)": 0.0, "Costo Est. ($)": 0.0}
                acum[sab_k]["Unidades"] += qty_s
                acum[sab_k]["Ingresos ($)"] += qty_s * p_u
                acum[sab_k]["Costo Est. ($)"] += qty_s * c_u

    if not acum:
        return pd.DataFrame()

    filas = []
    prom_unid = sum(v["Unidades"] for v in acum.values()) / len(acum)
    for prod, v in acum.items():
        util = v["Ingresos ($)"] - v["Costo Est. ($)"]
        mgn = (util / v["Ingresos ($)"] * 100.0) if v["Ingresos ($)"] > 0 else 0.0
        filas.append({
            "Producto / Sabor": prod,
            "Unidades": int(v["Unidades"]),
            "Ingresos ($)": round(v["Ingresos ($)"], 2),
            "Costo Est. ($)": round(v["Costo Est. ($)"], 2),
            "Utilidad ($)": round(util, 2),
            "Margen (%)": round(mgn, 1),
        })

    df_m = pd.DataFrame(filas).sort_values("Utilidad ($)", ascending=False).reset_index(drop=True)
    prom_mgn = float(df_m["Margen (%)"].mean()) if not df_m.empty else 50.0

    def _clasificar(row):
        alta_v = row["Unidades"] >= prom_unid
        alto_m = row["Margen (%)"] >= prom_mgn
        if alta_v and alto_m:
            return "⭐ Estrella (Mucho volumen y buen margen)"
        if not alta_v and alto_m:
            return "💎 Joya Oculta (Buen margen, falta impulsarlo)"
        if alta_v and not alto_m:
            return "🐎 Caballito (Se vende mucho, revisa precio/costo)"
        return "⚠️ Revisar (Bajo volumen y margen ajustado)"

    df_m["Clasificación Matriz"] = df_m.apply(_clasificar, axis=1)
    return df_m


def generar_excel_cfo(pnl_rows, bal_activos, bal_pasivos, bal_capital, flujo_rows, df_matriz):
    """Exporta todos los Estados Financieros a un archivo Excel .xlsx multi-hoja."""
    try:
        import openpyxl  # noqa: F401
    except ImportError:
        return None, "Agrega `openpyxl` a tu archivo `requirements.txt` en GitHub para habilitar la descarga directa en `.xlsx`."

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        pd.DataFrame([{k: v for k, v in r.items() if k != "es_total"} for r in pnl_rows]).to_excel(
            writer, sheet_name="Estado_Resultados", index=False
        )
        bal_all = (
            [{"Seccion": "ACTIVO", "Cuenta": r["Cuenta"], "Monto ($ MXN)": r["Monto ($ MXN)"]} for r in bal_activos]
            + [{"Seccion": "PASIVO", "Cuenta": r["Cuenta"], "Monto ($ MXN)": r["Monto ($ MXN)"]} for r in bal_pasivos]
            + [{"Seccion": "CAPITAL", "Cuenta": r["Cuenta"], "Monto ($ MXN)": r["Monto ($ MXN)"]} for r in bal_capital]
        )
        pd.DataFrame(bal_all).to_excel(writer, sheet_name="Balance_General", index=False)
        pd.DataFrame([{k: v for k, v in r.items() if k != "es_total"} for r in flujo_rows]).to_excel(
            writer, sheet_name="Flujo_Efectivo", index=False
        )
        if df_matriz is not None and not df_matriz.empty:
            df_matriz.to_excel(writer, sheet_name="Matriz_Menu", index=False)

    return buf.getvalue(), None


# ==========================================
#   INTERFAZ PRINCIPAL — FASE 3 FINANZAS CFO
# ==========================================
def render_tab_finanzas_cfo(ctx):
    sheet_permisos = ctx.get("sheet_permisos")
    usuario_actual = ctx["user_name"]
    stock_bodega_sabores = ctx["stock_bodega_sabores"]

    h1, h2 = st.columns([8, 1])
    h1.subheader("📊 Finanzas CFO: Estados Financieros, Punto de Equilibrio y Dashboard")
    with h2:
        boton_info(
            "Estados Financieros Automáticos (Fase 3)",
            "• Estado de Resultados (P&L): Ingresos por canal, COGS real de recetas + mermas, OPEX, EBITDA y Utilidad Neta.\n"
            "• Balance General: Valida automáticamente ACTIVO = PASIVO + CAPITAL con inventario valuado al costo real.\n"
            "• Flujo de Efectivo: Separa tu utilidad contable de tu dinero real disponible hoy en Caja y Banco."
        )

    df_v = obtener_df("Ventas")
    df_g = obtener_df("Gastos")
    df_deudas = obtener_df("Deudas")
    df_ent = obtener_df("Entregas")
    df_activos = obtener_df_fase2("Activos_Fijos")
    df_mov_caja = obtener_df_fase2("Movimientos_Caja")

    motor = obtener_resumen_motor_costeo()
    cfg = motor["cfg"]
    custodia_map = calcular_custodia_equipo(df_ent)
    resumen_stock = calcular_resumen_stock_global(stock_bodega_sabores, custodia_map)

    # --- FILTROS DE PERIODO Y PROVISIÓN DE IMPUESTOS ---
    f_col1, f_col2 = st.columns([2.5, 1.0])
    periodo = f_col1.radio(
        "🗓️ Periodo de análisis financiero:",
        ["Todo el historial", "Hoy", "Esta semana", "Este mes", "Este trimestre", "Este año", "Rango personalizado"],
        horizontal=True,
        key="cfo_periodo_fin",
    )
    tasa_imp = f_col2.number_input(
        "Provisión impuestos (%):",
        min_value=0.0,
        max_value=35.0,
        step=0.5,
        value=float(cfg.get("tasa_impuesto_utilidad_pct", 2.0)),
        key="cfo_tasa_imp_ed",
    )

    f_ini_c, f_fin_c = None, None
    if periodo == "Rango personalizado":
        rc1, rc2 = st.columns(2)
        f_ini_c = rc1.date_input("Desde:", value=datetime.date.today() - datetime.timedelta(days=30), key="cfo_f_ini")
        f_fin_c = rc2.date_input("Hasta:", value=datetime.date.today(), key="cfo_f_fin")

    f_ini, f_fin = _rango_fechas_periodo(periodo, f_ini_c, f_fin_c)
    fecha_corte = f_fin or datetime.date.today()
    periodo_label = f"{f_ini} al {f_fin}" if periodo == "Rango personalizado" else periodo

    col_v_fecha = buscar_columna(df_v, ["Fecha"])
    col_g_fecha = buscar_columna(df_g, ["Fecha"])
    col_m_fecha = buscar_columna(df_mov_caja, ["Fecha"])

    df_v_filt = _filtrar_df_rango(df_v, col_v_fecha, f_ini, f_fin)
    df_g_filt = _filtrar_df_rango(df_g, col_g_fecha, f_ini, f_fin)
    df_mov_filt = _filtrar_df_rango(df_mov_caja, col_m_fecha, f_ini, f_fin)

    # Para el Balance General necesitamos el acumulado hasta la fecha de corte
    df_v_corte = _filtrar_df_rango(df_v, col_v_fecha, None, fecha_corte)
    df_g_corte = _filtrar_df_rango(df_g, col_g_fecha, None, fecha_corte)
    df_mov_corte = _filtrar_df_rango(df_mov_caja, col_m_fecha, None, fecha_corte)

    pnl = calcular_estado_resultados(df_v_filt, df_g_filt, df_activos, motor, tasa_imp, f_ini=f_ini, f_fin=f_fin)
    pnl_acum = calcular_estado_resultados(df_v_corte, df_g_corte, df_activos, motor, tasa_imp, f_ini=None, f_fin=fecha_corte)
    balance = calcular_balance_general(
        df_v_corte, df_g_corte, df_mov_corte, df_deudas, df_activos,
        motor, resumen_stock, pnl_acum, fecha_corte
    )
    flujo = calcular_flujo_efectivo(df_v_filt, df_g_filt, df_mov_filt, balance["saldos"], pnl)
    df_matriz = calcular_matriz_menu(df_v_filt, motor)

    # Punto de Equilibrio con Margen de Contribución Real de ventas (o promedio de carta activa si aún no hay ventas)
    activos_carta = [s for s in motor["carta_real"] if s.get("Activo", False)]
    mc_unit_real = (
        (pnl["ventas_netas"] - pnl["cogs_ventas"]) / pnl["unidades_vendidas"]
        if pnl["unidades_vendidas"] > 0 else (
            sum(s["Margen Contrib. ($)"] for s in activos_carta) / max(1, len(activos_carta))
            if activos_carta else 30.0
        )
    )
    precio_prom_real = (
        pnl["ventas_netas"] / pnl["unidades_vendidas"]
        if pnl["unidades_vendidas"] > 0 else (
            sum(s["Precio Mostrador ($)"] for s in activos_carta) / max(1, len(activos_carta))
            if activos_carta else PRECIO_PIEZA_DEFAULT
        )
    )
    fijos_base_pe = max(float(motor["res_op"]["gastos_fijos_totales_mes"]), float(pnl["opex_total"]))
    pe_roles_mes = math.ceil(fijos_base_pe / mc_unit_real) if mc_unit_real > 0 else 0
    pe_roles_dia = math.ceil(pe_roles_mes / 20.0) if pe_roles_mes > 0 else 0
    pe_ventas_mes = round(pe_roles_mes * precio_prom_real, 2)
    pe_info = {
        "mc_unit": round(mc_unit_real, 2),
        "fijos_mes": round(fijos_base_pe, 2),
        "roles_mes": pe_roles_mes,
        "roles_dia": pe_roles_dia,
        "ventas_mes": pe_ventas_mes,
    }

    # --- KPIs EJECUTIVOS SUPERIORES ---
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("💰 Ventas Netas", f"${pnl['ventas_netas']:,.2f}", delta=f"{int(pnl['unidades_vendidas'])} roles | Ticket ${pnl['ticket_promedio']:,.0f}", delta_color="off")
    k2.metric("📈 Utilidad Bruta", f"${pnl['utilidad_bruta']:,.2f}", delta=f"Margen Bruto: {pnl['margen_bruto_pct']:.1f}%", delta_color="off")
    k3.metric("💎 Utilidad Neta (P&L)", f"${pnl['utilidad_neta']:,.2f}", delta=f"Margen Neto: {pnl['margen_neto_pct']:.1f}%", delta_color="off")
    k4.metric("💵 Dinero Disponible Hoy", f"${flujo['disponible_hoy']:,.2f}", delta=f"Caja + Banco (Por cobrar: ${balance['saldos']['Cuentas_Por_Cobrar']:,.0f})", delta_color="off")

    # --- BOTONES DE EXPORTACIÓN PROFESIONAL (PDF + EXCEL .XLSX) ---
    exp_c1, exp_c2 = st.columns(2)
    pdf_cfo_bytes = generar_pdf_estados_financieros_cfo(
        periodo_label,
        str(fecha_corte),
        pnl["rows"],
        balance["activos_rows"],
        balance["pasivos_rows"],
        balance["capital_rows"],
        balance["totales"],
        flujo["rows"],
        pe_info,
    )
    exp_c1.download_button(
        label=f"📥 DESCARGAR ESTADOS FINANCIEROS CFO ({periodo_label}) — PDF",
        data=pdf_cfo_bytes,
        file_name=f"estados_financieros_cfo_{normalizar_texto(periodo_label).replace(' ', '_')}.pdf",
        mime="application/pdf",
        type="primary",
        use_container_width=True,
    )

    xlsx_bytes, err_xlsx = generar_excel_cfo(
        pnl["rows"],
        balance["activos_rows"],
        balance["pasivos_rows"],
        balance["capital_rows"],
        flujo["rows"],
        df_matriz,
    )
    if xlsx_bytes:
        exp_c2.download_button(
            label=f"📊 EXPORTAR ESTADOS FINANCIEROS ({periodo_label}) — EXCEL (.xlsx)",
            data=xlsx_bytes,
            file_name=f"estados_financieros_cfo_{normalizar_texto(periodo_label).replace(' ', '_')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )
    else:
        csv_pnl = pd.DataFrame([{k: v for k, v in r.items() if k != "es_total"} for r in pnl["rows"]]).to_csv(index=False).encode("utf-8-sig")
        exp_c2.download_button(
            label=f"📊 EXPORTAR ESTADO DE RESULTADOS ({periodo_label}) — CSV",
            data=csv_pnl,
            file_name=f"estado_resultados_{normalizar_texto(periodo_label).replace(' ', '_')}.csv",
            mime="text/csv",
            use_container_width=True,
        )
        if err_xlsx:
            st.caption(f"ℹ️ {err_xlsx}")

    # --- SUB-PESTAÑAS FASE 3 ---
    subtabs = st.tabs([
        "📑 1. Estado de Resultados (P&L)",
        "⚖️ 2. Balance General",
        "💵 3. Flujo de Efectivo",
        "🎯 4. Dashboard CFO y Matriz de Menú",
        "⚙️ 5. Permisos, Meta Stand y Auditoría",
    ])

    # ==========================================================
    # SUB-TAB 1: ESTADO DE RESULTADOS (P&L)
    # ==========================================================
    with subtabs[0]:
        st.markdown(f"#### 📑 Estado de Resultados (P&L) — {periodo_label}")
        df_pnl_show = pd.DataFrame([
            {
                "Concepto": r["Concepto"],
                "Monto ($ MXN)": f"${r['Monto ($ MXN)']:,.2f}",
                "% Ventas Netas": f"{r['% Ventas Netas']:.1f}%",
            }
            for r in pnl["rows"]
        ])
        st.dataframe(df_pnl_show, use_container_width=True, hide_index=True)

        p1, p2, p3 = st.columns(3)
        p1.metric("🏭 COGS Total (Recetas + Mermas)", f"${pnl['cogs_total']:,.2f}")
        p2.metric("⚙️ OPEX Total del Periodo", f"${pnl['opex_total']:,.2f}")
        p3.metric("⚡ EBITDA (Utilidad Operativa)", f"${pnl['ebitda']:,.2f}")

    # ==========================================================
    # SUB-TAB 2: BALANCE GENERAL (CON VALIDADOR ACTIVO = PASIVO + CAPITAL)
    # ==========================================================
    with subtabs[1]:
        st.markdown(f"#### ⚖️ Balance General a fecha de corte: **{fecha_corte}**")
        t_bal = balance["totales"]
        if abs(t_bal["diferencia"]) < 1.0:
            st.success(
                f"🟢 **ECUACIÓN CONTABLE CUADRADA AL 100%:** "
                f"ACTIVO (${t_bal['total_activo']:,.2f}) = PASIVO (${t_bal['total_pasivo']:,.2f}) + CAPITAL (${t_bal['total_capital']:,.2f})"
            )
        else:
            st.warning(
                f"🟠 **Validador Contable (`ACTIVO = PASIVO + CAPITAL`):** "
                f"ACTIVO = **${t_bal['total_activo']:,.2f}** vs. PASIVO + CAPITAL = **${t_bal['pasivo_mas_capital']:,.2f}** "
                f"(Diferencia: **${t_bal['diferencia']:+,.2f}**).  \n"
                "💡 *Esto ocurre normalmente cuando ya tenías inventario inicial, equipo previo o efectivo de antes de activar Fase 2. "
                "Ajusta tu **Capital Inicial Aportado** y saldos iniciales en **💼 TESORERÍA Y GASTOS → Saldos Iniciales** para cuadrarlo exacto.*"
            )

        b_c1, b_c2 = st.columns(2)
        with b_c1:
            st.markdown("**📘 ACTIVO (Lo que tiene ¡Qué Rollo!)**")
            st.dataframe(
                pd.DataFrame([{"Cuenta": r["Cuenta"], "Saldo ($ MXN)": f"${r['Monto ($ MXN)']:,.2f}"} for r in balance["activos_rows"]]),
                use_container_width=True,
                hide_index=True,
            )
        with b_c2:
            st.markdown("**📕 PASIVO (Lo que debe ¡Qué Rollo!)**")
            st.dataframe(
                pd.DataFrame([{"Cuenta": r["Cuenta"], "Saldo ($ MXN)": f"${r['Monto ($ MXN)']:,.2f}"} for r in balance["pasivos_rows"]]),
                use_container_width=True,
                hide_index=True,
            )
            st.markdown("**📗 CAPITAL CONTABLE (Patrimonio del Negocio)**")
            st.dataframe(
                pd.DataFrame([{"Cuenta": r["Cuenta"], "Saldo ($ MXN)": f"${r['Monto ($ MXN)']:,.2f}"} for r in balance["capital_rows"]]),
                use_container_width=True,
                hide_index=True,
            )

    # ==========================================================
    # SUB-TAB 3: FLUJO DE EFECTIVO (UTILIDAD VS DINERO REAL)
    # ==========================================================
    with subtabs[2]:
        st.markdown(f"#### 💵 Flujo de Efectivo — {periodo_label}")
        st.info(
            f"🔍 **Utilidad Contable vs. Dinero Real:** En este periodo tu negocio generó una **Utilidad Neta contable de ${flujo['utilidad_contable']:,.2f}**, "
            f"mientras que tu **Dinero Real Disponible Hoy (Caja + Banco) es de ${flujo['disponible_hoy']:,.2f}**. "
            "La diferencia se explica por dinero invertido en inventario aún no vendido, apartados por cobrar, compras de equipo, pagos de deuda o retiros."
        )
        fc1, fc2, fc3, fc4 = st.columns(4)
        fc1.metric("⚙️ Flujo Operación", f"${flujo['flujo_operacion']:,.2f}")
        fc2.metric("🏭 Flujo Inversión", f"${flujo['flujo_inversion']:,.2f}")
        fc3.metric("💳 Flujo Financiamiento", f"${flujo['flujo_financiamiento']:,.2f}")
        fc4.metric("💵 Disponible Hoy", f"${flujo['disponible_hoy']:,.2f}")

        st.dataframe(
            pd.DataFrame([{"Concepto de Flujo": r["Cuenta"], "Monto ($ MXN)": f"${r['Monto ($ MXN)']:,.2f}"} for r in flujo["rows"]]),
            use_container_width=True,
            hide_index=True,
        )

    # ==========================================================
    # SUB-TAB 4: DASHBOARD EJECUTIVO CFO, PUNTO DE EQUILIBRIO Y MATRIZ DE MENÚ
    # ==========================================================
    with subtabs[3]:
        st.markdown("#### 🎯 Punto de Equilibrio Real (Mensual y Diario)")
        pe1, pe2, pe3, pe4 = st.columns(4)
        pe1.metric("🏢 Gastos Fijos Base", f"${pe_info['fijos_mes']:,.2f}/mes")
        pe2.metric("💵 Margen Contrib. Prom.", f"${pe_info['mc_unit']:,.2f}/rol")
        pe3.metric("🎯 Equilibrio Mensual", f"{pe_info['roles_mes']} roles/mes", delta=f"~{pe_info['roles_dia']} roles/día (20 días)", delta_color="off")
        pe4.metric("💰 Ventas de Equilibrio", f"${pe_info['ventas_mes']:,.2f}/mes")

        # Alertas Financieras Proactivas
        st.markdown("#### 🚨 Alertas Financieras Proactivas")
        alertas = []
        # 1. Márgenes por debajo de meta en sabores activos
        for s_c in activos_carta:
            if s_c["Margen Actual (%)"] < s_c["Margen Meta (%)"]:
                alertas.append(f"📉 **{s_c['Sabor']}** tiene margen actual de **{s_c['Margen Actual (%)']:.1f}%** (debajo de tu meta {s_c['Margen Meta (%)']:.0f}%). Precio sugerido: **${s_c['Precio Sugerido ($)']:,.2f}**.")
        # 2. Reparto propio: Ingresos por Envío vs Gasolina de Reparto real
        if pnl["gasolina_reparto_real"] > pnl["ingresos_envio"] and pnl["gasolina_reparto_real"] > 0:
            alertas.append(
                f"🛵 **Déficit en Reparto Propio:** Gastaste **${pnl['gasolina_reparto_real']:,.2f}** en Gasolina de Reparto "
                f"vs. **${pnl['ingresos_envio']:,.2f}** cobrados en envíos (subsidio de **${(pnl['gasolina_reparto_real'] - pnl['ingresos_envio']):,.2f}**)."
            )
        # 3. Merma > 5% de ventas
        pct_merma_v = (pnl["costo_mermas_cortesias"] / pnl["ventas_netas"] * 100.0) if pnl["ventas_netas"] > 0 else 0.0
        if pct_merma_v > 5.0:
            alertas.append(f"🗑️ **Merma / Cortesías elevadas:** Representan **{pct_merma_v:.1f}%** de tus ventas netas (${pnl['costo_mermas_cortesias']:,.2f}).")
        # 4. Insumos críticos bajos
        crit_bajos = [d["nombre"] for d in motor["catalogo"].values() if d["es_critico"] and d["stock_minimo"] > 0 and d["stock"] < d["stock_minimo"]]
        if crit_bajos:
            alertas.append("🧂 **Insumos críticos por reabastecer:** " + ", ".join(crit_bajos[:5]))

        if alertas:
            for al in alertas:
                st.warning(al)
        else:
            st.success("🟢 ¡Salud financiera en orden! Sin alertas críticas de margen, merma ni reparto en este periodo.")

        # Matriz de Menú
        st.divider()
        st.markdown("#### 🥐 Matriz de Menú (Volumen Vendido vs. Utilidad Real en Pesos)")
        if not df_matriz.empty:
            st.dataframe(df_matriz, use_container_width=True, hide_index=True)
            gc1, gc2 = st.columns(2)
            with gc1:
                st.markdown("**Utilidad Generada por Sabor ($ MXN)**")
                st.bar_chart(data=df_matriz, x="Producto / Sabor", y="Utilidad ($)", color=HEX_CANELA)
            with gc2:
                st.markdown("**Unidades Vendidas por Sabor**")
                st.bar_chart(data=df_matriz, x="Producto / Sabor", y="Unidades", color=HEX_ROSA)
        else:
            st.info("Aún no hay ventas cobradas en este periodo para construir la Matriz de Menú.")

        # Gráficas adicionales de tendencia y OPEX
        st.divider()
        gt1, gt2 = st.columns(2)
        with gt1:
            st.markdown("**Ventas Cobradas por Día ($)**")
            col_v_tot = buscar_columna(df_v_filt, ["Total"])
            col_v_est = buscar_columna(df_v_filt, ["Estado"])
            if not df_v_filt.empty and col_v_fecha and col_v_tot:
                df_d = df_v_filt.copy()
                if col_v_est:
                    df_d = df_d[~df_d[col_v_est].apply(normalizar_texto).isin(["cancelado", "apartado"])]
                if not df_d.empty:
                    df_d["Dia"] = df_d[col_v_fecha].astype(str).str.split(" ").str[0]
                    df_d["Total_num"] = limpiar_numero_serie(df_d[col_v_tot])
                    st.line_chart(df_d.groupby("Dia", as_index=False)["Total_num"].sum(), x="Dia", y="Total_num", color=HEX_CANELA)
                else:
                    st.info("Sin ventas activas en este periodo.")
            else:
                st.info("Sin ventas registradas en este periodo.")
        with gt2:
            st.markdown("**Desglose de Gastos Operativos (OPEX Real)**")
            opex_positivos = [{"Categoría": k, "Monto ($)": round(v, 2)} for k, v in pnl["opex_desglose"].items() if v > 0]
            if opex_positivos:
                st.bar_chart(pd.DataFrame(opex_positivos), x="Categoría", y="Monto ($)", color=HEX_CAFE)
            else:
                st.info("Sin gastos OPEX registrados en este periodo.")

    # ==========================================================
    # SUB-TAB 5: PERMISOS DE COCINA, META STAND Y AUDITORÍA CRUDA
    # ==========================================================
    with subtabs[4]:
        # Meta de 100 roles para el stand
        col_v_cant_all = buscar_columna(df_v, ["Cantidad", "Cant"])
        col_v_est_all = buscar_columna(df_v, ["Estado"])
        roles_acum_meta = 0
        if not df_v.empty and col_v_cant_all:
            df_m_all = df_v.copy()
            df_m_all["Cant_num"] = limpiar_numero_serie(df_m_all[col_v_cant_all])
            if col_v_est_all:
                df_m_all = df_m_all[~df_m_all[col_v_est_all].apply(normalizar_texto).isin(["cancelado", "apartado"])]
            roles_acum_meta = int(df_m_all["Cant_num"].sum())

        pct_meta = min(1.0, roles_acum_meta / float(META_ROLES_STAND))
        st.markdown(f"#### 🎯 Meta del Proyecto: {roles_acum_meta} / {META_ROLES_STAND} Roles Vendidos (Stand ${PRESUPUESTO_STAND:,.0f})")
        st.progress(pct_meta, text=f"Avance de la Meta de 100 Roles: {int(pct_meta * 100)}%")

        st.divider()
        st.markdown("#### 🔐 Panel de Accesos a Inventario y Cocina (Control Admin)")
        st.caption("Habilita o deshabilita qué integrantes pueden ver la pestaña **📦 INVENTARIO Y COCINA**. Tú y Nelly siempre tienen acceso.")
        with st.form("form_permisos_cocina_cfo"):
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
                                ejecutar_con_reintento(sheet_permisos.update_cell, r_i, 3, usuario_actual)
                                encontrado_p = True
                                break
                        if not encontrado_p:
                            ejecutar_con_reintento(sheet_permisos.append_row, [u_target, valor_txt, usuario_actual])
                    st.cache_data.clear()
                    st.success("✅ Permisos de Cocina actualizados.")
                    st.rerun()

        st.divider()
        with st.expander("🔍 Auditoría Rápida: Últimas Ventas, Gastos y Mermas"):
            st.write("**Últimas ventas registradas:**")
            st.dataframe(df_v.tail(15) if not df_v.empty else pd.DataFrame(), use_container_width=True)
            st.write("**Últimos gastos / mermas / cortesías:**")
            st.dataframe(df_g.tail(15) if not df_g.empty else pd.DataFrame(), use_container_width=True)
