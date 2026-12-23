import json
import math
import pandas as pd
import streamlit as st

from config import (
    PRODUCTO_BASE,
    RENDIMIENTO_LOTE,
    GRAMAJE_PORCION_DEFAULT,
    HEX_CANELA,
    HEX_ROSA,
    HEX_CAFE,
    RECETA_MASA,
    INSUMOS_SEED_EXCEL,
    PREPARACIONES_SEED,
    RECETA_BASE_SUBRECETAS_SEED,
    CARTA_SABORES_SEED,
    CONFIG_COSTOS_OP_SEED,
    boton_info,
)
from db_sheets import (
    obtener_df,
    obtener_df_costeo,
    obtener_df_preparaciones,
    obtener_recursos_costeo,
    obtener_sheet_preparaciones,
    normalizar_texto,
    buscar_columna,
    sincronizar_semillas_insumos_excel,
    guardar_insumo_catalogo,
    reemplazar_hoja_completa,
)
from pdf_utils import generar_pdf_costeo_activos


# ==========================================
#   HELPERS NUMÉRICOS Y MOTOR DE CÁLCULO
# ==========================================
def _to_float(val, default=0.0):
    try:
        s = str(val).replace("$", "").replace(",", "").replace("%", "").strip()
        return float(s) if s != "" else float(default)
    except Exception:
        return float(default)


def cargar_config_operativa_dict(df_cfg):
    """Convierte Config_Costos_Op en un dict {clave: float} con defaults seguros."""
    cfg = {clave: float(val) for clave, _, val, _, _ in CONFIG_COSTOS_OP_SEED}
    if not df_cfg.empty and "Clave" in df_cfg.columns and "Valor" in df_cfg.columns:
        for _, r in df_cfg.iterrows():
            k = str(r["Clave"]).strip()
            if k:
                cfg[k] = _to_float(r["Valor"], cfg.get(k, 0.0))
    return cfg

def construir_catalogo_insumos(df_inv, df_prep=None):
    """
    Construye el catálogo maestro normalizado combinando Google Sheets (Inventario),
    semillas del Excel y Preparaciones caseras (ej. Crocante Dubai y Crema de Pistache Dubai)
    cuyo costo por gramo se calcula automáticamente con los precios actuales de sus ingredientes.
    """
    semillas_map = {normalizar_texto(it["Producto"]): it for it in INSUMOS_SEED_EXCEL}
    catalogo = {}

    # 1. Cargamos lo que existe en Google Sheets
    if not df_inv.empty:
        col_prod = buscar_columna(df_inv, ["Producto"])
        col_stock = buscar_columna(df_inv, ["Cantidad Actual", "Cantidad"])
        col_uni = buscar_columna(df_inv, ["Unidad"])
        col_cat = buscar_columna(df_inv, ["Categoria"])

        for _, r in df_inv.iterrows():
            if not col_prod:
                continue
            nombre = str(r.get(col_prod, "")).strip()
            if not nombre:
                continue
            clave = normalizar_texto(nombre)
            cat = str(r.get(col_cat, "Insumos")).strip() if col_cat else "Insumos"
            if normalizar_texto(cat) == "producto terminado":
                continue

            sem = semillas_map.get(clave, {})
            uni = str(r.get(col_uni, sem.get("Unidad", "g"))).strip() if col_uni else sem.get("Unidad", "g")
            stock_act = _to_float(r.get(col_stock, 0.0)) if col_stock else 0.0

            precio_pres = _to_float(r.get("Precio_Presentacion", ""), -1.0)
            cont_pres = _to_float(r.get("Contenido_Presentacion", ""), -1.0)
            if precio_pres < 0:
                precio_pres = float(sem.get("Precio_Presentacion", 0.0))
            if cont_pres <= 0:
                cont_pres = float(sem.get("Contenido_Presentacion", 1.0))

            costo_u = (precio_pres / cont_pres) if cont_pres > 0 else 0.0
            peso_eq = _to_float(r.get("Peso_Equiv_g", ""), -1.0)
            if peso_eq <= 0:
                peso_eq = float(sem.get("Peso_Equiv_g", 50.0 if normalizar_texto(uni) in ["pz", "pza", "pieza"] else 1.0))

            stock_min = _to_float(r.get("Stock_Minimo_Alerta", ""), -1.0)
            if stock_min < 0:
                stock_min = float(sem.get("Stock_Minimo_Alerta", 0.0))

            es_crit = str(r.get("Es_Critico", sem.get("Es_Critico", "NO"))).strip().upper() == "SI"
            prov = str(r.get("Proveedor", sem.get("Proveedor", "General"))).strip() or sem.get("Proveedor", "General")
            u_comp = str(r.get("Unidad_Compra", sem.get("Unidad_Compra", "kg"))).strip() or sem.get("Unidad_Compra", "kg")

            catalogo[clave] = {
                "nombre": nombre,
                "stock": stock_act,
                "unidad": uni,
                "categoria": cat,
                "proveedor": prov,
                "unidad_compra": u_comp,
                "precio_presentacion": precio_pres,
                "contenido_presentacion": cont_pres,
                "costo_unitario": costo_u,
                "peso_equiv_g": peso_eq,
                "stock_minimo": stock_min,
                "es_critico": es_crit,
                "en_sheet": True,
            }

    # 2. Completamos con semillas que aún no se hayan sincronizado al Sheet
    for clave, sem in semillas_map.items():
        if clave not in catalogo:
            precio_pres = float(sem["Precio_Presentacion"])
            cont_pres = float(sem["Contenido_Presentacion"])
            catalogo[clave] = {
                "nombre": sem["Producto"],
                "stock": 0.0,
                "unidad": sem["Unidad"],
                "categoria": sem["Categoria"],
                "proveedor": sem["Proveedor"],
                "unidad_compra": sem["Unidad_Compra"],
                "precio_presentacion": precio_pres,
                "contenido_presentacion": cont_pres,
                "costo_unitario": precio_pres / cont_pres if cont_pres > 0 else 0.0,
                "peso_equiv_g": float(sem["Peso_Equiv_g"]),
                "stock_minimo": float(sem["Stock_Minimo_Alerta"]),
                "es_critico": sem["Es_Critico"] == "SI",
                "en_sheet": False,
            }

    # 3. Calculamos e inyectamos Preparaciones / Sub-recetas de Toppings (ej. Pistache Dubai)
    res_prep = calcular_preparaciones_toppings(df_prep, catalogo)
    for prep_nom, p_data in res_prep["resumen"].items():
        clave_p = normalizar_texto(prep_nom)
        catalogo[clave_p] = {
            "nombre": prep_nom,
            "stock": 0.0,
            "unidad": "g",
            "categoria": "Preparaciones",
            "proveedor": "Hecho en Cocina (Sub-receta)",
            "unidad_compra": "lote",
            "precio_presentacion": p_data["costo_lote"],
            "contenido_presentacion": p_data["rendimiento_g"],
            "costo_unitario": p_data["costo_por_g"],
            "peso_equiv_g": 1.0,
            "stock_minimo": 0.0,
            "es_critico": False,
            "en_sheet": True,
        }

    return catalogo


def calcular_preparaciones_toppings(df_prep, catalogo_base):
    """
    Calcula costo por lote y costo exacto por gramo de cada Preparación casera
    (ej. Crocante Dubai, Crema de Pistache Dubai) a partir de los precios reales del catálogo.
    """
    resumen = {}
    detalle = []

    if df_prep is None or df_prep.empty:
        filas_fuente = [
            {
                "Preparacion": p[0], "Rendimiento_g": p[1],
                "Ingrediente": p[2], "Cantidad": p[3], "Unidad": p[4],
            }
            for p in PREPARACIONES_SEED
        ]
    else:
        filas_fuente = df_prep.to_dict("records")

    for r in filas_fuente:
        prep = str(r.get("Preparacion", "")).strip()
        ing = str(r.get("Ingrediente", "")).strip()
        cant = _to_float(r.get("Cantidad", 0.0))
        uni = str(r.get("Unidad", "g")).strip() or "g"
        rend = _to_float(r.get("Rendimiento_g", 0.0))
        if not prep or not ing or cant <= 0:
            continue

        info_ing = catalogo_base.get(normalizar_texto(ing), {})
        cu = info_ing.get("costo_unitario", 0.0)
        peso_eq = info_ing.get("peso_equiv_g", 1.0)
        peso_g = cant * peso_eq if normalizar_texto(uni) in ["pz", "pza"] else cant
        costo_linea = cant * cu

        if prep not in resumen:
            resumen[prep] = {
                "preparacion": prep,
                "rendimiento_g": rend,
                "peso_crudo_g": 0.0,
                "costo_lote": 0.0,
                "costo_por_g": 0.0,
                "ingredientes_n": 0,
            }
        if rend > 0:
            resumen[prep]["rendimiento_g"] = rend
        resumen[prep]["peso_crudo_g"] += peso_g
        resumen[prep]["costo_lote"] += costo_linea
        resumen[prep]["ingredientes_n"] += 1

        detalle.append({
            "Preparación": prep,
            "Ingrediente": ing,
            "Cantidad": cant,
            "Unidad": uni,
            "Costo Unit. ($)": round(cu, 4),
            "Costo en Receta ($)": round(costo_linea, 2),
        })

    for p_data in resumen.values():
        rend_ef = p_data["rendimiento_g"] if p_data["rendimiento_g"] > 0 else max(1.0, p_data["peso_crudo_g"])
        p_data["rendimiento_g"] = round(rend_ef, 1)
        p_data["peso_crudo_g"] = round(p_data["peso_crudo_g"], 1)
        p_data["costo_lote"] = round(p_data["costo_lote"], 2)
        p_data["costo_por_g"] = round(p_data["costo_lote"] / rend_ef, 6)

    return {"resumen": resumen, "detalle": detalle}


def calcular_receta_base(df_receta, catalogo, gramaje_porcion=GRAMAJE_PORCION_DEFAULT, modo_conservador="panadero", merma_pct=10.0):
    """
    Calcula la receta base por sub-recetas (Masa, Relleno, Frosting):
    - Soporta ingredientes repetidos (ej. Mantequilla y Vainilla) sin duplicar paquetes de compra.
    - Peso real del lote con conversión de piezas (ej. Huevo = 50g).
    - porciones_vendibles = FLOOR(peso_total_lote / gramaje_porcion).
    - Doble escenario: Costo Real (contable) vs Costo Conservador (Recargo Panadero o Merma %).
    """
    filas_calc = []
    peso_harina = 0.0

    # 1. Identificamos el peso de la harina como referencia K del Recargo Panadero
    if not df_receta.empty:
        for _, r in df_receta.iterrows():
            ing = str(r.get("Ingrediente", "")).strip()
            if "harina" in normalizar_texto(ing):
                peso_harina += _to_float(r.get("Cantidad", 0.0))
    if peso_harina <= 0:
        peso_harina = 570.0

    consumo_agrupado = {}
    subtotales = {
        "Masa": {"peso_g": 0.0, "costo_real": 0.0, "costo_cons": 0.0},
        "Relleno": {"peso_g": 0.0, "costo_real": 0.0, "costo_cons": 0.0},
        "Frosting": {"peso_g": 0.0, "costo_real": 0.0, "costo_cons": 0.0},
    }

    if not df_receta.empty:
        for _, r in df_receta.iterrows():
            sub = str(r.get("Subreceta", "Masa")).strip()
            ing = str(r.get("Ingrediente", "")).strip()
            cant = _to_float(r.get("Cantidad", 0.0))
            uni = str(r.get("Unidad", "g")).strip()
            if not ing or cant <= 0:
                continue

            clave = normalizar_texto(ing)
            info = catalogo.get(clave, {})
            costo_u = info.get("costo_unitario", 0.0)
            peso_eq = info.get("peso_equiv_g", 50.0 if normalizar_texto(uni) in ["pz", "pza"] else 1.0)

            peso_g = cant * peso_eq if normalizar_texto(uni) in ["pz", "pza", "pieza"] else cant
            costo_real = cant * costo_u

            if modo_conservador == "panadero":
                k_prop = peso_g / peso_harina if peso_harina > 0 else 0.0
                costo_cons = max(0.0, 1.0 - k_prop) * costo_real + costo_real
            else:
                costo_cons = costo_real * (1.0 + float(merma_pct) / 100.0)

            if sub not in subtotales:
                subtotales[sub] = {"peso_g": 0.0, "costo_real": 0.0, "costo_cons": 0.0}
            subtotales[sub]["peso_g"] += peso_g
            subtotales[sub]["costo_real"] += costo_real
            subtotales[sub]["costo_cons"] += costo_cons

            # Agrupación sin duplicar paquetes (para inversión inicial y lotes por paquete)
            if clave not in consumo_agrupado:
                consumo_agrupado[clave] = {
                    "ingrediente": info.get("nombre", ing),
                    "unidad": uni,
                    "cantidad_lote": 0.0,
                    "costo_lote_real": 0.0,
                    "precio_paquete": info.get("precio_presentacion", 0.0),
                    "contenido_paquete": info.get("contenido_presentacion", 1.0),
                    "stock_actual": info.get("stock", 0.0),
                    "es_critico": info.get("es_critico", False),
                }
            consumo_agrupado[clave]["cantidad_lote"] += cant
            consumo_agrupado[clave]["costo_lote_real"] += costo_real

            filas_calc.append({
                "ID": str(r.get("ID", "")),
                "Subreceta": sub,
                "Ingrediente": ing,
                "Cantidad": cant,
                "Unidad": uni,
                "Peso Real (g)": round(peso_g, 1),
                "Costo Unitario ($)": round(costo_u, 4),
                "Costo Real ($)": round(costo_real, 2),
                "Costo Conservador ($)": round(costo_cons, 2),
            })

    peso_total = sum(v["peso_g"] for v in subtotales.values())
    porciones_vendibles = max(1, math.floor(peso_total / max(1.0, float(gramaje_porcion)))) if peso_total > 0 else 12

    costo_lote_real = sum(v["costo_real"] for v in subtotales.values())
    costo_lote_cons = sum(v["costo_cons"] for v in subtotales.values())

    costo_frosting_lote_real = subtotales.get("Frosting", {}).get("costo_real", 0.0)
    costo_frosting_lote_cons = subtotales.get("Frosting", {}).get("costo_cons", 0.0)

    costo_rol_real_con_f = costo_lote_real / porciones_vendibles
    costo_rol_real_sin_f = (costo_lote_real - costo_frosting_lote_real) / porciones_vendibles
    costo_rol_cons_con_f = costo_lote_cons / porciones_vendibles
    costo_rol_cons_sin_f = (costo_lote_cons - costo_frosting_lote_cons) / porciones_vendibles

    # Inversión única de paquetes (sin duplicar Mantequilla ni Vainilla)
    lista_compras = []
    inversion_paquetes_unicos = 0.0
    for d in consumo_agrupado.values():
        lotes_rinde = (d["contenido_paquete"] / d["cantidad_lote"]) if d["cantidad_lote"] > 0 else 0.0
        lotes_en_stock = (d["stock_actual"] / d["cantidad_lote"]) if d["cantidad_lote"] > 0 else 0.0
        pct_costo = (d["costo_lote_real"] / costo_lote_real * 100.0) if costo_lote_real > 0 else 0.0
        inversion_paquetes_unicos += d["precio_paquete"]
        lista_compras.append({
            "Ingrediente": d["ingrediente"],
            "Uso x Lote": round(d["cantidad_lote"], 1),
            "Unidad": d["unidad"],
            "Contenido Paquete": round(d["contenido_paquete"], 1),
            "Precio Paquete ($)": round(d["precio_paquete"], 2),
            "Lotes x Paquete": round(lotes_rinde, 1),
            "Costo x Lote ($)": round(d["costo_lote_real"], 2),
            "% del Costo Base": round(pct_costo, 1),
            "Stock Actual": round(d["stock_actual"], 1),
            "Lotes en Stock": round(lotes_en_stock, 1),
            "Crítico": "🔴 SÍ" if d["es_critico"] else "No",
        })

    lista_compras.sort(key=lambda x: x["% del Costo Base"], reverse=True)

    return {
        "filas": filas_calc,
        "subtotales": subtotales,
        "peso_total_g": round(peso_total, 1),
        "porciones_vendibles": porciones_vendibles,
        "costo_lote_real": round(costo_lote_real, 2),
        "costo_lote_cons": round(costo_lote_cons, 2),
        "costo_rol_real_con_f": round(costo_rol_real_con_f, 4),
        "costo_rol_real_sin_f": round(costo_rol_real_sin_f, 4),
        "costo_rol_cons_con_f": round(costo_rol_cons_con_f, 4),
        "costo_rol_cons_sin_f": round(costo_rol_cons_sin_f, 4),
        "lista_compras": lista_compras,
        "inversion_paquetes_unicos": round(inversion_paquetes_unicos, 2),
    }


def calcular_costos_operativos(cfg, porciones_lote=12):
    """
    Separa estrictamente bajo enfoque de Costeo Variable (CFO):
    1. Costos Variables de Producción por rol (SÍ entran al costo unitario):
       Gas LP por horneada (+ horno eléctrico kWh si aplica) y Mano de Obra directa opcional.
    2. Bolsa de Gastos Fijos Mensuales (NO entran a la receta; alimentan Punto de Equilibrio y P&L):
       CFE del negocio, Gasolina de Surtido, Limpieza, Agua/Internet, Renta, Publicidad, Mantenimiento y Depreciación.
    3. Gasolina de Reparto / Envío Propio (cuenta independiente para evaluar rentabilidad de envíos).
    """
    # 1. VARIABLES DE PRODUCCIÓN POR HORNEADA (Solo se gastan si horneas)
    precio_kg_gas = cfg.get("gas_precio_tanque", 420.0) / max(1.0, cfg.get("gas_kg_tanque", 20.0))
    costo_gas_horneada = precio_kg_gas * cfg.get("gas_consumo_kg_hr", 0.45) * (cfg.get("gas_minutos_horneada", 40.0) / 60.0)
    costo_gas_rol = costo_gas_horneada / max(1.0, cfg.get("gas_roles_por_horneada", 12.0))

    costo_horno_elec_rol = 0.0
    if cfg.get("cfe_usar_horno_electrico", 0.0) >= 0.5:
        costo_horno_elec_rol = (
            cfg.get("cfe_kwh_por_horneada", 1.8) * cfg.get("cfe_precio_kwh", 3.5)
        ) / max(1.0, cfg.get("gas_roles_por_horneada", 12.0))

    costo_energia_horneo_rol = costo_gas_rol + costo_horno_elec_rol

    # Mano de Obra directa por lote (con interruptor)
    costo_mo_lote = cfg.get("mo_horas_por_lote", 2.0) * cfg.get("mo_tarifa_hora", 65.0)
    costo_mo_rol = costo_mo_lote / max(1, int(porciones_lote))
    incluir_mo = cfg.get("mo_incluir_en_precio", 1.0) >= 0.5

    var_prod_sin_mo_rol = costo_energia_horneo_rol
    var_prod_con_mo_rol = costo_energia_horneo_rol + costo_mo_rol
    costo_var_prod_rol = var_prod_con_mo_rol if incluir_mo else var_prod_sin_mo_rol

    # 2. BOLSA DE GASTOS FIJOS MENSUALES (NO se prorratean en la receta -> van a Punto de Equilibrio)
    cfe_mensual_negocio = (cfg.get("cfe_recibo_bimestral", 1200.0) / 2.0) * (cfg.get("cfe_pct_negocio", 25.0) / 100.0)

    rend_km_l = max(1.0, cfg.get("gasolina_rendimiento_km_l", 11.0))
    precio_litro = cfg.get("gasolina_precio_litro", 24.5)
    km_surtido_mes = cfg.get("surtido_vueltas_mes", 4.0) * cfg.get("surtido_km_vuelta", 14.0)
    gasolina_surtido_mes = (km_surtido_mes / rend_km_l) * precio_litro

    fijos_invisibles_mes = (
        cfg.get("fijo_limpieza_papel_mes", 250.0)
        + cfg.get("fijo_agua_internet_mes", 150.0)
        + cfg.get("fijo_renta_mes", 0.0)
        + cfg.get("fijo_publicidad_mes", 200.0)
        + cfg.get("fijo_mantenimiento_mes", 100.0)
        + cfg.get("fijo_depreciacion_mes", 250.0)
    )
    gastos_fijos_totales_mes = cfe_mensual_negocio + gasolina_surtido_mes + fijos_invisibles_mes

    # 3. GASOLINA DE REPARTO / ENVÍO PROPIO (Cuenta separada, no se mezcla con mostrador ni fijos)
    km_reparto = cfg.get("reparto_km_ida_vuelta", 10.0)
    costo_viaje_reparto = (km_reparto / rend_km_l) * precio_litro + (km_reparto * cfg.get("reparto_desgaste_por_km", 1.5))
    tarifa_envio = cfg.get("reparto_tarifa_cobrada", 35.0)
    resultado_envio_propio = tarifa_envio - costo_viaje_reparto

    return {
        "costo_gas_horneada": round(costo_gas_horneada, 2),
        "costo_gas_rol": round(costo_gas_rol, 2),
        "costo_horno_elec_rol": round(costo_horno_elec_rol, 2),
        "costo_energia_horneo_rol": round(costo_energia_horneo_rol, 2),
        "costo_mo_rol": round(costo_mo_rol, 2),
        "incluir_mo": incluir_mo,
        "costo_var_prod_rol": round(costo_var_prod_rol, 2),
        "opex_activo_rol": round(costo_var_prod_rol, 2),
        "cfe_mensual_negocio": round(cfe_mensual_negocio, 2),
        "gasolina_surtido_mes": round(gasolina_surtido_mes, 2),
        "fijos_mes": round(fijos_invisibles_mes, 2),
        "gastos_fijos_totales_mes": round(gastos_fijos_totales_mes, 2),
        "costo_viaje_reparto": round(costo_viaje_reparto, 2),
        "tarifa_envio": round(tarifa_envio, 2),
        "resultado_envio_propio": round(resultado_envio_propio, 2),
    }


def calcular_costeo_empaques(df_empaques, catalogo):
    """Calcula costo total por paquete y costo unitario por rol (Individual vs Combos)."""
    resultados = []
    costo_ind = 6.97

    if not df_empaques.empty:
        for _, r in df_empaques.iterrows():
            tipo = str(r.get("Tipo_Empaque", "")).strip()
            desc = str(r.get("Descripcion", "")).strip()
            roles_x_emp = max(1, int(_to_float(r.get("Roles_Por_Empaque", 1), 1)))
            activo = str(r.get("Activo", "SI")).strip().upper() == "SI"
            try:
                insumos_lista = json.loads(str(r.get("Insumos_JSON", "[]") or "[]"))
            except Exception:
                insumos_lista = []

            costo_paq = 0.0
            det_txt = []
            for it in insumos_lista:
                nom_i = str(it.get("insumo", "")).strip()
                q_i = _to_float(it.get("cantidad", 0.0))
                cu = catalogo.get(normalizar_texto(nom_i), {}).get("costo_unitario", 0.0)
                costo_paq += q_i * cu
                det_txt.append(f"{q_i:g}x {nom_i} (${q_i * cu:.2f})")

            costo_por_rol = costo_paq / roles_x_emp
            if normalizar_texto(tipo) == "individual":
                costo_ind = costo_por_rol

            resultados.append({
                "Tipo_Empaque": tipo,
                "Descripcion": desc,
                "Roles": roles_x_emp,
                "Activo": activo,
                "Insumos_Lista": insumos_lista,
                "Detalle": ", ".join(det_txt) if det_txt else "Sin insumos asignados",
                "Costo Empaque ($)": round(costo_paq, 2),
                "Costo x Rol ($)": round(costo_por_rol, 2),
            })

    for item in resultados:
        item["Ahorro vs Individual ($/rol)"] = round(max(0.0, costo_ind - item["Costo x Rol ($)"]), 2)

    return resultados, round(costo_ind, 2)


def calcular_carta_sabores(df_carta, res_base, catalogo, costo_empaque_rol, var_prod_rol, retencion_apps_pct=10.1, usar_conservador=False):
    """
    Calcula el Costo Variable Unitario (sin mezclar gastos fijos mensuales),
    el Margen de Contribución y precios Mostrador / DiDi / Uber por sabor.
    """
    filas = []
    if df_carta.empty:
        return filas

    for _, r in df_carta.iterrows():
        sabor = str(r.get("Sabor", "")).strip()
        if not sabor:
            continue
        activo = str(r.get("Activo", "SI")).strip().upper() == "SI"
        tipo_menu = str(r.get("Tipo_Menu", "Base")).strip() or "Base"
        usa_frosting = str(r.get("Usa_Frosting_Base", "SI")).strip().upper() == "SI"
        merma_top_pct = _to_float(r.get("Merma_Topping_Pct", 6.0), 6.0)
        precio_most = _to_float(r.get("Precio_Mostrador", 55.0), 55.0)
        margen_meta = _to_float(r.get("Margen_Meta_Pct", 60.0), 60.0)
        com_didi = _to_float(r.get("Comision_DiDi_Pct", 30.0), 30.0)
        com_uber = _to_float(r.get("Comision_Uber_Pct", 30.0), 30.0)

        try:
            toppings = json.loads(str(r.get("Toppings_JSON", "[]") or "[]"))
        except Exception:
            toppings = []

        # Base Real vs Conservador
        if usar_conservador:
            costo_base = res_base["costo_rol_cons_con_f"] if usa_frosting else res_base["costo_rol_cons_sin_f"]
        else:
            costo_base = res_base["costo_rol_real_con_f"] if usa_frosting else res_base["costo_rol_real_sin_f"]
        costo_base_real = res_base["costo_rol_real_con_f"] if usa_frosting else res_base["costo_rol_real_sin_f"]

        costo_top_bruto = 0.0
        desc_top = []
        for t in toppings:
            nom_t = str(t.get("insumo", "")).strip()
            q_t = _to_float(t.get("cantidad", 0.0))
            u_t = str(t.get("unidad", "g")).strip()
            cu_t = catalogo.get(normalizar_texto(nom_t), {}).get("costo_unitario", 0.0)
            sub_t = q_t * cu_t
            costo_top_bruto += sub_t
            desc_top.append(f"{q_t:g}{u_t} {nom_t}")

        costo_top_con_merma = costo_top_bruto * (1.0 + merma_top_pct / 100.0)
        costo_ing_sabor = costo_base + costo_top_con_merma
        cogs_directo = costo_ing_sabor + costo_empaque_rol
        cogs_real_contable = costo_base_real + costo_top_con_merma + costo_empaque_rol
        costo_variable_unit = cogs_directo + var_prod_rol

        # Precio sugerido según margen de contribución meta sobre Costo Variable
        denom_m = max(0.05, 1.0 - (margen_meta / 100.0))
        precio_sugerido = costo_variable_unit / denom_m

        margen_contrib_most = precio_most - costo_variable_unit
        margen_contrib_pct = (margen_contrib_most / precio_most * 100.0) if precio_most > 0 else 0.0

        # Fórmula inversa exacta para Apps: Precio_App = Precio_Mostrador / (1 - Comision_App%)
        precio_didi = precio_most / max(0.05, 1.0 - (com_didi / 100.0))
        neto_didi = precio_didi * (1.0 - (com_didi / 100.0)) * (1.0 - (retencion_apps_pct / 100.0))
        precio_uber = precio_most / max(0.05, 1.0 - (com_uber / 100.0))
        neto_uber = precio_uber * (1.0 - (com_uber / 100.0)) * (1.0 - (retencion_apps_pct / 100.0))

        filas.append({
            "Sabor": sabor,
            "Activo": activo,
            "Tipo_Menu": tipo_menu,
            "Usa_Frosting": usa_frosting,
            "Toppings_Lista": toppings,
            "Toppings": ", ".join(desc_top) if desc_top else "Solo Rol Base",
            "Merma Top (%)": merma_top_pct,
            "Costo Base ($)": round(costo_base, 2),
            "Costo Toppings ($)": round(costo_top_con_merma, 2),
            "Empaque ($)": round(costo_empaque_rol, 2),
            "COGS Directo ($)": round(cogs_directo, 2),
            "COGS Real Contable ($)": round(cogs_real_contable, 2),
            "Var. Horneo/MO ($)": round(var_prod_rol, 2),
            "Costo Variable ($)": round(costo_variable_unit, 2),
            "Costo Total ($)": round(costo_variable_unit, 2),
            "Precio Mostrador ($)": round(precio_most, 2),
            "Margen Meta (%)": round(margen_meta, 1),
            "Precio Sugerido ($)": round(precio_sugerido, 2),
            "Margen Contrib. ($)": round(margen_contrib_most, 2),
            "Utilidad Most. ($)": round(margen_contrib_most, 2),
            "Margen Actual (%)": round(margen_contrib_pct, 1),
            "Comisión DiDi (%)": com_didi,
            "Precio DiDi ($)": round(precio_didi, 2),
            "Neto DiDi tras Imp. ($)": round(neto_didi, 2),
            "Comisión Uber (%)": com_uber,
            "Precio Uber ($)": round(precio_uber, 2),
            "Neto Uber tras Imp. ($)": round(neto_uber, 2),
        })

    return filas


# ==========================================
#   MOTOR REUTILIZABLE PARA POS Y MERMAS (FASE 2)
# ==========================================
def obtener_resumen_motor_costeo():
    """
    Carga en una sola llamada el motor completo en modo COSTO REAL (contable)
    para calcular COGS_Real en cada venta del POS y Costo_Merma_Real en Cocina/Ruta.
    """
    df_inv = obtener_df("Inventario")
    df_prep = obtener_df_preparaciones()
    df_receta = obtener_df_costeo("Recetas_Base")
    df_carta = obtener_df_costeo("Carta_Sabores")
    df_empaques = obtener_df_costeo("Empaques_Reglas")
    df_cfg_op = obtener_df_costeo("Config_Costos_Op")

    cfg = cargar_config_operativa_dict(df_cfg_op)
    catalogo = construir_catalogo_insumos(df_inv, df_prep)
    gramaje = cfg.get("gramaje_porcion_g", GRAMAJE_PORCION_DEFAULT)
    res_base = calcular_receta_base(df_receta, catalogo, gramaje_porcion=gramaje, modo_conservador="panadero")
    res_op = calcular_costos_operativos(cfg, porciones_lote=res_base["porciones_vendibles"])
    res_emp_lista, costo_emp_ind = calcular_costeo_empaques(df_empaques, catalogo)
    carta_real = calcular_carta_sabores(
        df_carta, res_base, catalogo, costo_emp_ind, res_op["opex_activo_rol"],
        retencion_apps_pct=cfg.get("apps_retencion_impuestos_pct", 10.1),
        usar_conservador=False,
    )
    mapa_carta = {normalizar_texto(s["Sabor"]): s for s in carta_real}
    mapa_empaques = {normalizar_texto(e["Tipo_Empaque"]): e for e in res_emp_lista}

    return {
        "cfg": cfg,
        "catalogo": catalogo,
        "res_base": res_base,
        "res_op": res_op,
        "df_empaques": df_empaques,
        "res_emp_lista": res_emp_lista,
        "costo_emp_ind": costo_emp_ind,
        "carta_real": carta_real,
        "mapa_carta": mapa_carta,
        "mapa_empaques": mapa_empaques,
    }


def calcular_cogs_venta_real(items_a_cobrar, tipo_empaque, motor):
    """
    Calcula el Costo de Ventas (COGS) contable exacto (SIEMPRE a Costo Real):
    - Ingredientes base + Toppings (con merma de manga) por cada sabor vendido.
    - Empaque real según presentación (Individual vs Caja_4 / Caja_6, reflejando ahorro de combo).
    - Café estimado conservador si la venta incluye cafés ($14 costo directo promedio si no está en catálogo).
    """
    if not items_a_cobrar or not motor:
        return 0.0

    mapa_carta = motor.get("mapa_carta", {})
    mapa_emp = motor.get("mapa_empaques", {})
    costo_base_def = motor.get("res_base", {}).get("costo_rol_real_con_f", 10.67)
    costo_emp_ind = motor.get("costo_emp_ind", 6.97)

    total_roles = 0
    cogs_ingredientes = 0.0
    cogs_cafe = 0.0

    for it in items_a_cobrar:
        desc = str(it.get("desc", ""))
        cant = int(it.get("cant", 0) or 0)
        roles_it = int(it.get("roles", 0) or 0)
        if cant <= 0:
            continue

        if roles_it > 0:
            total_roles += roles_it
            # Identificamos el sabor exacto (tanto en rol individual como dentro de Promo)
            sabor_match = None
            desc_norm = normalizar_texto(desc)
            for k_sab, s_data in sorted(mapa_carta.items(), key=lambda x: len(x[0]), reverse=True):
                if k_sab in desc_norm or k_sab.replace("rol ", "") in desc_norm:
                    sabor_match = s_data
                    break
            if sabor_match:
                costo_ing_unit = float(sabor_match["Costo Base ($)"]) + float(sabor_match["Costo Toppings ($)"])
            else:
                costo_ing_unit = costo_base_def
            cogs_ingredientes += roles_it * costo_ing_unit

            if "cafe" in desc_norm or "promo" in desc_norm:
                cogs_cafe += cant * 14.0
        else:
            # Café individual
            cogs_cafe += cant * 14.0

    # Empaque dinámico: si es Caja_4 o Caja_6 cobra el costo real de la caja por rol/combo
    emp_info = mapa_emp.get(normalizar_texto(tipo_empaque))
    if emp_info and total_roles > 0:
        roles_x_emp = max(1, int(emp_info.get("Roles", 1)))
        cajas_usadas = max(1, math.ceil(total_roles / float(roles_x_emp)))
        cogs_empaque = cajas_usadas * float(emp_info.get("Costo Empaque ($)", costo_emp_ind))
    else:
        cogs_empaque = total_roles * costo_emp_ind

    return round(cogs_ingredientes + cogs_empaque + cogs_cafe, 2)


def calcular_costo_merma_real(tipo, nombre_item, cantidad, motor):
    """Calcula el valor real en $ de una merma (masa cruda, rol terminado o insumo) para el Estado de Resultados."""
    if not motor or cantidad <= 0:
        return 0.0
    catalogo = motor.get("catalogo", {})
    if tipo == "masa":
        factor = float(cantidad) / float(RENDIMIENTO_LOTE)
        costo_masa = 0.0
        for ing_m, cant_m in RECETA_MASA.items():
            cu = catalogo.get(normalizar_texto(ing_m), {}).get("costo_unitario", 0.0)
            costo_masa += (cant_m * factor) * cu
        return round(costo_masa, 2)
    elif tipo == "rol":
        s_data = motor.get("mapa_carta", {}).get(normalizar_texto(nombre_item))
        if s_data:
            return round(float(cantidad) * float(s_data["COGS Real Contable ($)"]), 2)
        base_r = motor.get("res_base", {}).get("costo_rol_real_con_f", 10.67)
        emp_r = motor.get("costo_emp_ind", 6.97)
        return round(float(cantidad) * (base_r + emp_r), 2)
    else:
        cu = catalogo.get(normalizar_texto(nombre_item), {}).get("costo_unitario", 0.0)
        return round(float(cantidad) * cu, 2)


def _render_resumen_estilo_excel(carta_real, carta_cons, res_base, res_op, costo_emp_ind, cfg):
    """
    Tarjeta ejecutiva inspirada 1:1 en tu hoja 'Costeo ROLES' del Excel bajo Costeo Variable:
    - Costo por Porción y por Lote incluyen SOLO costos variables (Ingredientes + Empaque + Gas/Horneo [+ MO opcional]).
    - Los Gastos Fijos mensuales NO ensucian la receta; se usan para calcular el Punto de Equilibrio.
    """
    if not carta_real:
        return

    st.markdown("#### 📋 Resumen Ejecutivo de Costeo Variable (Vista Rápida Estilo Excel)")
    sabores_disp = [s["Sabor"] for s in carta_real]
    c_sel, c_info = st.columns([1.4, 2.2])
    sabor_vista = c_sel.selectbox("🔍 Selecciona producto/sabor a inspeccionar:", sabores_disp, key="excel_view_sabor")

    sr = next(s for s in carta_real if s["Sabor"] == sabor_vista)
    sc = next((s for s in carta_cons if s["Sabor"] == sabor_vista), sr)

    porciones = max(1, int(res_base["porciones_vendibles"]))
    precio_most = float(sr["Precio Mostrador ($)"])
    precio_didi_inv = float(sr["Precio DiDi ($)"])
    precio_didi_ref = round(precio_most * 1.30, 2)
    venta_lote = precio_most * porciones
    gastos_fijos_mes = float(res_op["gastos_fijos_totales_mes"])

    # Costos variables por porción y por lote (sin gastos fijos mensuales)
    costo_porcion_real = float(sr["Costo Variable ($)"])
    costo_porcion_cons = float(sc["Costo Variable ($)"])
    costo_lote_real_full = round(costo_porcion_real * porciones, 2)
    costo_lote_cons_full = round(costo_porcion_cons * porciones, 2)

    mc_porcion_real = round(precio_most - costo_porcion_real, 2)
    mc_porcion_cons = round(precio_most - costo_porcion_cons, 2)
    margen_real_pct = (mc_porcion_real / precio_most * 100.0) if precio_most > 0 else 0.0
    margen_cons_pct = (mc_porcion_cons / precio_most * 100.0) if precio_most > 0 else 0.0

    mc_didi_real = round(float(sr["Neto DiDi tras Imp. ($)"]) - costo_porcion_real, 2)
    mc_didi_cons = round(float(sc["Neto DiDi tras Imp. ($)"]) - costo_porcion_cons, 2)

    mc_lote_real = round(venta_lote - costo_lote_real_full, 2)
    mc_lote_cons = round(venta_lote - costo_lote_cons_full, 2)

    pe_roles_real = math.ceil(gastos_fijos_mes / mc_porcion_real) if mc_porcion_real > 0 else 0
    pe_roles_cons = math.ceil(gastos_fijos_mes / mc_porcion_cons) if mc_porcion_cons > 0 else 0

    with c_info:
        estado_sabor_txt = "🟢 ACTIVO en POS" if sr.get("Activo", True) else "⏸️ INACTIVO (Temporada)"
        tipo_sabor_txt = sr.get("Tipo_Menu", "Base")
        st.caption(
            f"**{sabor_vista}** ({tipo_sabor_txt} • {estado_sabor_txt}) • Rinde: **{res_base['peso_total_g']:,.0f} g** ÷ **{cfg.get('gramaje_porcion_g', 125):g} g** = "
            f"**{porciones} porciones** | **Precio Mostrador: ${precio_most:,.2f}** | "
            f"Precio DiDi exacto: **${precio_didi_inv:,.2f}** *(ref. x1.30: ${precio_didi_ref:,.2f})*"
        )

    # Fila 1 de tarjetas grandes (Precio de venta visible primero + Costo + Margen + Equilibrio)
    e1, e2, e3, e4, e5 = st.columns(5)
    e1.metric("🏷️ Precio Venta Mostrador", f"${precio_most:,.2f}", delta=f"DiDi sugerido: ${precio_didi_inv:,.2f}", delta_color="off")
    e2.metric("🥐 Costo Variable x Rol (Real)", f"${costo_porcion_real:,.2f}", delta=f"Con recargo: ${costo_porcion_cons:,.2f}", delta_color="off")
    e3.metric("💵 Ganancia / Rol (Real)", f"${mc_porcion_real:,.2f}", delta=f"{margen_real_pct:.1f}% margen contribución", delta_color="off")
    e4.metric("🛡️ Ganancia / Rol (Recargo)", f"${mc_porcion_cons:,.2f}", delta=f"{margen_cons_pct:.1f}% con colchón", delta_color="off")
    e5.metric("⚖️ Punto de Equilibrio", f"{pe_roles_real} roles/mes", delta=f"Cubre ${gastos_fijos_mes:,.0f} de fijos", delta_color="off")

    # Tabla comparativa exacta estilo encabezado Excel (sin contaminar receta con fijos)
    tabla_excel = pd.DataFrame([
        {
            "Concepto (Costeo Variable)": "🏷️ Precio de Venta Mostrador (1 Rol)",
            "Escenario Conservador (c/ Recargo)": f"${precio_most:,.2f}",
            "Escenario Real (Contable)": f"${precio_most:,.2f}",
            "Referencia / Nota": f"Venta del lote completo ({porciones} pzas): ${venta_lote:,.2f}",
        },
        {
            "Concepto (Costeo Variable)": "Costo Variable del Lote (Insumos + Empaque + Horneo/MO)",
            "Escenario Conservador (c/ Recargo)": f"${costo_lote_cons_full:,.2f}",
            "Escenario Real (Contable)": f"${costo_lote_real_full:,.2f}",
            "Referencia / Nota": f"{porciones} porciones de {cfg.get('gramaje_porcion_g', 125):g} g (NO incluye fijos)",
        },
        {
            "Concepto (Costeo Variable)": "Costo Variable por Porción (1 Rol)",
            "Escenario Conservador (c/ Recargo)": f"${costo_porcion_cons:,.2f}",
            "Escenario Real (Contable)": f"${costo_porcion_real:,.2f}",
            "Referencia / Nota": f"Base ${sr['Costo Base ($)']} + Top ${sr['Costo Toppings ($)']} + Emp ${costo_emp_ind} + Horneo/MO ${res_op['costo_var_prod_rol']}",
        },
        {
            "Concepto (Costeo Variable)": "Margen de Contribución — Mostrador (x Rol)",
            "Escenario Conservador (c/ Recargo)": f"${mc_porcion_cons:,.2f} ({margen_cons_pct:.1f}%)",
            "Escenario Real (Contable)": f"${mc_porcion_real:,.2f} ({margen_real_pct:.1f}%)",
            "Referencia / Nota": f"A precio mostrador ${precio_most:,.2f}",
        },
        {
            "Concepto (Costeo Variable)": "Margen de Contribución — DiDi (Neto tras comisión e imp.)",
            "Escenario Conservador (c/ Recargo)": f"${mc_didi_cons:,.2f}",
            "Escenario Real (Contable)": f"${mc_didi_real:,.2f}",
            "Referencia / Nota": f"Vendiendo en DiDi a ${precio_didi_inv:,.2f}",
        },
        {
            "Concepto (Costeo Variable)": "Margen de Contribución del Lote Completo (12 pzas)",
            "Escenario Conservador (c/ Recargo)": f"${mc_lote_cons:,.2f}",
            "Escenario Real (Contable)": f"${mc_lote_real:,.2f}",
            "Referencia / Nota": f"Ingresos del lote: ${venta_lote:,.2f}",
        },
        {
            "Concepto (Costeo Variable)": "Punto de Equilibrio (Roles necesarios para cubrir fijos)",
            "Escenario Conservador (c/ Recargo)": f"{pe_roles_cons} roles/mes",
            "Escenario Real (Contable)": f"{pe_roles_real} roles/mes",
            "Referencia / Nota": f"Bolsa de Gastos Fijos: ${gastos_fijos_mes:,.2f}/mes",
        },
    ])
    st.dataframe(tabla_excel, use_container_width=True, hide_index=True)
    st.divider()


# ==========================================
#   INTERFAZ STREAMLIT — FASE 1 CFO
# ==========================================
def render_tab_costeo(ctx):
    sheet_inv = ctx["sheet_inv"]
    sheet_recetas, sheet_carta, sheet_empaques, sheet_cfg_op = obtener_recursos_costeo()
    sheet_prep = obtener_sheet_preparaciones()

    h1, h2 = st.columns([8, 1])
    h1.subheader("🧮 Motor de Costeo Integral, Recetas y Centro de Costos (CFO)")
    with h2:
        boton_info(
            "Fase 1 — Motor de Costeo",
            "• Centraliza aquí tus precios de insumos, sub-recetas (Masa/Relleno/Frosting), toppings por sabor, empaques y gastos operativos.\n"
            "• El interruptor Real vs. Conservador te permite fijar precios con colchón de seguridad, mientras que la contabilidad siempre usa el Costo Real."
        )

    df_inv = obtener_df("Inventario")
    df_prep = obtener_df_preparaciones()
    df_receta = obtener_df_costeo("Recetas_Base")
    df_carta = obtener_df_costeo("Carta_Sabores")
    df_empaques = obtener_df_costeo("Empaques_Reglas")
    df_cfg_op = obtener_df_costeo("Config_Costos_Op")

    cfg = cargar_config_operativa_dict(df_cfg_op)
    catalogo_sin_prep = construir_catalogo_insumos(df_inv, df_prep=pd.DataFrame())
    catalogo = construir_catalogo_insumos(df_inv, df_prep=df_prep)
    res_prep = calcular_preparaciones_toppings(df_prep, catalogo_sin_prep)

    c_mod1, c_mod2, c_mod3 = st.columns([2.1, 0.95, 1.15])
    escenario_sel = c_mod1.radio(
        "⚖️ Escenario de Costeo para Análisis de Precios:",
        ["Costo Real (Contable)", "Costo Conservador (Recargo Panadero)", "Costo Conservador (% Merma)"],
        horizontal=True,
        key="cfo_escenario_modo",
    )
    usar_cons = not escenario_sel.startswith("Costo Real")
    modo_cons = "panadero" if "Panadero" in escenario_sel else "merma"

    gramaje_actual = cfg.get("gramaje_porcion_g", GRAMAJE_PORCION_DEFAULT)
    merma_alt_pct = cfg.get("merma_conservadora_pct", 10.0)
    res_base = calcular_receta_base(df_receta, catalogo, gramaje_porcion=gramaje_actual, modo_conservador=modo_cons, merma_pct=merma_alt_pct)
    res_op = calcular_costos_operativos(cfg, porciones_lote=res_base["porciones_vendibles"])
    res_emp_lista, costo_emp_ind = calcular_costeo_empaques(df_empaques, catalogo)
    carta_real = calcular_carta_sabores(
        df_carta, res_base, catalogo, costo_emp_ind, res_op["opex_activo_rol"],
        retencion_apps_pct=cfg.get("apps_retencion_impuestos_pct", 10.1),
        usar_conservador=False,
    )
    carta_cons = calcular_carta_sabores(
        df_carta, res_base, catalogo, costo_emp_ind, res_op["opex_activo_rol"],
        retencion_apps_pct=cfg.get("apps_retencion_impuestos_pct", 10.1),
        usar_conservador=True,
    )
    carta_calc = carta_cons if usar_cons else carta_real

    with c_mod2:
        sobrescribir_excel = st.checkbox(
            "Sobrescribir precios ya guardados",
            value=True,
            key="cfo_sobrescribir_precios",
            help="Actualiza proveedores, presentaciones y precios (columnas E-M) sin tocar tu stock actual.",
        )
    with c_mod3:
        if st.button("📥 Sincronizar Precios del Excel a Inventario", use_container_width=True, help="Crea/actualiza las columnas E-M en Inventario sin tocar tu stock actual."):
            with st.spinner("Sincronizando catálogo maestro en Google Sheets..."):
                act_n, new_n = sincronizar_semillas_insumos_excel(sheet_inv, sobrescribir_precios=sobrescribir_excel)
                st.cache_data.clear()
                st.success(f"✅ Catálogo sincronizado: {act_n} precios actualizados y {new_n} insumos/toppings nuevos agregados.")
                st.rerun()

    # --- KPIs EJECUTIVOS SUPERIORES ---
    k1, k2, k3, k4 = st.columns(4)
    mc_prom_carta = (
        sum(s["Margen Contrib. ($)"] for s in carta_real if s["Activo"]) / max(1, len([s for s in carta_real if s["Activo"]]))
        if carta_real else 0.0
    )
    pe_prom_mes = math.ceil(res_op["gastos_fijos_totales_mes"] / mc_prom_carta) if mc_prom_carta > 0 else 0

    k1.metric(
        "🥐 Rol Base (Real / Lote)",
        f"${res_base['costo_rol_real_con_f']:,.2f}",
        delta=f"Lote: ${res_base['costo_lote_real']:,.2f} ({res_base['porciones_vendibles']} pzas)",
        delta_color="off",
    )
    k2.metric(
        "🛡️ Rol Base (Conservador)",
        f"${res_base['costo_rol_cons_con_f']:,.2f}",
        delta=f"Peso lote: {res_base['peso_total_g']:,.0f} g",
        delta_color="off",
    )
    k3.metric(
        "🔥 Var. Horneo + Empaque",
        f"${(costo_emp_ind + res_op['costo_var_prod_rol']):,.2f}",
        delta=f"Emp ${costo_emp_ind:.2f} + Horneo/MO ${res_op['costo_var_prod_rol']:.2f}",
        delta_color="off",
    )
    k4.metric(
        "🏢 Gastos Fijos del Mes",
        f"${res_op['gastos_fijos_totales_mes']:,.2f}",
        delta=f"Equilibrio prom.: {pe_prom_mes} roles/mes",
        delta_color="off",
    )

    # Alertas rápidas de insumos críticos y márgenes bajo meta
    alertas_stock_crit = [
        f"**{d['nombre']}** ({d['stock']:g} {d['unidad']} vs mín. {d['stock_minimo']:g})"
        for d in catalogo.values()
        if d["es_critico"] and d["stock_minimo"] > 0 and d["stock"] < d["stock_minimo"]
    ]
    alertas_margen = [
        f"**{s['Sabor']}** ({s['Margen Actual (%)']:.1f}% < meta {s['Margen Meta (%)']:.0f}%)"
        for s in carta_calc
        if s["Activo"] and s["Margen Actual (%)"] < s["Margen Meta (%)"]
    ]
    if alertas_stock_crit:
        st.warning("🚨 **Reabastecimiento en Insumos Críticos:** " + " | ".join(alertas_stock_crit[:5]))
    if alertas_margen:
        st.info("📉 **Sabores debajo de tu margen objetivo en el escenario actual:** " + " | ".join(alertas_margen[:5]))

    # --- BOTÓN DE DESCARGA PDF: RESUMEN DE COSTOS SOLO DE ROLES ACTIVOS ---
    activos_count = len([s for s in carta_real if s.get("Activo", False)])
    pdf_costos_activos = generar_pdf_costeo_activos(
        carta_real, carta_cons, res_base, res_op, costo_emp_ind, cfg
    )
    st.download_button(
        label=f"📥 DESCARGAR RESUMEN DE COSTOS Y GANANCIAS (SOLO {activos_count} ROLES ACTIVOS) — PDF",
        data=pdf_costos_activos,
        file_name="resumen_costos_roles_activos_que_rollo.pdf",
        mime="application/pdf",
        type="primary",
        use_container_width=True,
    )

    # --- RESUMEN EJECUTIVO ESTILO EXCEL (COSTO POR PORCIÓN, LOTE, UTILIDAD) ---
    _render_resumen_estilo_excel(carta_real, carta_cons, res_base, res_op, costo_emp_ind, cfg)

    subtabs = st.tabs([
        "🧂 1. Insumos y Rendimiento",
        "🥐 2. Receta Base (Sub-recetas)",
        "✨ 3. Carta de Sabores y Toppings",
        "📦 4. Empaques y Combos",
        "⚖️ 5. Fijos, Punto de Equilibrio y Precios",
    ])

    # ==========================================================
    # SUB-TAB 1: CATÁLOGO MAESTRO DE INSUMOS Y RENDIMIENTO
    # ==========================================================
    with subtabs[0]:
        # --- CALCULADORA DE OFERTAS EN EL SÚPER (COMPARADOR DE PRECIOS) ---
        st.markdown("#### 🛒 Calculadora de Ofertas en el Súper (¿Me conviene comprar esta promo?)")
        st.caption(
            "Cuando estés en el súper y veas una oferta (ej. Nutella en descuento o mantequilla en otro tamaño), "
            "elige tu insumo actual, captura el precio y contenido de la promo, y te diré al instante si te conviene."
        )
        insumos_comparables = sorted([
            d["nombre"] for d in catalogo.values()
            if normalizar_texto(d["categoria"]) != "preparaciones" and d["costo_unitario"] > 0
        ])
        if insumos_comparables:
            cmp_c1, cmp_c2, cmp_c3, cmp_c4 = st.columns([1.7, 1.0, 1.0, 0.9])
            ins_cmp_sel = cmp_c1.selectbox(
                "🔍 Insumo que estás viendo en el súper:",
                insumos_comparables,
                key="cmp_super_insumo",
            )
            cur_cmp = catalogo[normalizar_texto(ins_cmp_sel)]
            uni_base_cmp = normalizar_texto(cur_cmp["unidad"])

            # Opciones inteligentes de unidad según cómo se guarda en tu catálogo
            if uni_base_cmp == "g":
                opts_uni_oferta = ["g", "kg"]
            elif uni_base_cmp == "ml":
                opts_uni_oferta = ["ml", "L"]
            else:
                opts_uni_oferta = ["pz"]

            precio_oferta = cmp_c2.number_input(
                "🏷️ Precio de oferta ($):",
                min_value=0.1,
                step=1.0,
                value=max(1.0, round(float(cur_cmp["precio_presentacion"]) * 0.9, 2)),
                key="cmp_super_precio",
            )
            cant_oferta = cmp_c3.number_input(
                "📦 Contenido del envase:",
                min_value=0.01,
                step=10.0 if opts_uni_oferta[0] in ("g", "ml") else 1.0,
                value=float(cur_cmp["contenido_presentacion"]),
                key="cmp_super_cant",
            )
            uni_oferta = cmp_c4.selectbox("Unidad:", opts_uni_oferta, key="cmp_super_uni")

            # Conversión exacta a unidad base del catálogo (g, ml o pz)
            factor_conv = 1000.0 if uni_oferta in ("kg", "L") else 1.0
            contenido_base_oferta = max(0.0001, float(cant_oferta) * factor_conv)
            cu_actual = float(cur_cmp["costo_unitario"])
            cu_oferta = float(precio_oferta) / contenido_base_oferta

            # Referencia legible (por kg / L o por pz)
            mult_legible = 1000.0 if uni_base_cmp in ("g", "ml") else 1.0
            etiq_legible = "kg" if uni_base_cmp == "g" else ("L" if uni_base_cmp == "ml" else "pz")
            precio_ref_actual = cu_actual * mult_legible
            precio_ref_oferta = cu_oferta * mult_legible

            diff_pct = ((cu_oferta - cu_actual) / cu_actual * 100.0) if cu_actual > 0 else 0.0
            ahorro_por_unidad_ref = precio_ref_actual - precio_ref_oferta
            ahorro_equiv_paq = (cu_actual - cu_oferta) * float(cur_cmp["contenido_presentacion"])

            if diff_pct <= -1.0:
                st.success(
                    f"🟢 **¡SÍ TE CONVIENE COMPRARLO!** Ahorras **{abs(diff_pct):.1f}%** "
                    f"(**${abs(ahorro_por_unidad_ref):,.2f} menos por {etiq_legible}**). "
                    f"Equivale a ahorrarte **${abs(ahorro_equiv_paq):,.2f}** respecto a tu paquete habitual en **{cur_cmp['proveedor']}**."
                )
            elif diff_pct >= 1.0:
                st.error(
                    f"🔴 **NO TE CONVIENE — ESTÁ MÁS CARO (+{diff_pct:.1f}%)**. "
                    f"Pagarías **${abs(ahorro_por_unidad_ref):,.2f} extra por {etiq_legible}** "
                    f"frente a tu precio normal en **{cur_cmp['proveedor']}**."
                )
            else:
                st.warning(
                    f"🟡 **PRÁCTICAMENTE EL MISMO PRECIO ({diff_pct:+.1f}%)**. "
                    f"Solo cómpralo si te ahorra una vuelta al súper."
                )

            cm1, cm2, cm3, cm4 = st.columns(4)
            cm1.metric(
                f"📌 Tu Precio Actual ({cur_cmp['proveedor'][:16]})",
                f"${precio_ref_actual:,.2f} / {etiq_legible}",
                delta=f"${cur_cmp['precio_presentacion']:,.2f} x {cur_cmp['contenido_presentacion']:g} {cur_cmp['unidad']}",
                delta_color="off",
            )
            cm2.metric(
                "🛒 Precio de esta Oferta",
                f"${precio_ref_oferta:,.2f} / {etiq_legible}",
                delta=f"${precio_oferta:,.2f} x {contenido_base_oferta:g} {cur_cmp['unidad']}",
                delta_color="off",
            )
            cm3.metric(
                "⚖️ Diferencia (%)",
                f"{diff_pct:+.1f}%",
                delta="Más barato ✅" if diff_pct < 0 else ("Más caro ❌" if diff_pct > 0 else "Igual"),
                delta_color="off",
            )
            cm4.metric(
                f"💵 Ahorro x {etiq_legible}",
                f"${ahorro_por_unidad_ref:+,.2f}",
                delta=f"x paq. hab.: ${ahorro_equiv_paq:+,.2f}",
                delta_color="off",
            )

            with st.expander("💾 ¿Sí lo compraste en oferta? Actualizar mi catálogo en 1 clic"):
                prov_oferta_nuevo = st.text_input(
                    "Dónde lo compraste (opcional):",
                    value=f"Promo Súper ({cur_cmp['proveedor']})",
                    key="cmp_super_prov_new",
                )
                if st.button("✅ ACTUALIZAR PRECIO DE ESTE INSUMO CON LA OFERTA", type="primary", key="btn_apply_super_offer"):
                    guardar_insumo_catalogo(
                        sheet_inv,
                        cur_cmp["nombre"],
                        cur_cmp["unidad"],
                        cur_cmp["categoria"],
                        prov_oferta_nuevo.strip() or cur_cmp["proveedor"],
                        cur_cmp["unidad_compra"],
                        precio_oferta,
                        contenido_base_oferta,
                        cur_cmp["peso_equiv_g"],
                        cur_cmp["stock_minimo"],
                        cur_cmp["es_critico"],
                    )
                    st.cache_data.clear()
                    st.success(f"✅ Precio de '{cur_cmp['nombre']}' actualizado a ${precio_oferta:,.2f} / {contenido_base_oferta:g} {cur_cmp['unidad']}.")
                    st.rerun()

        st.divider()
        st.markdown("#### 🧂 Catálogo Maestro de Insumos, Toppings y Empaques")
        st.caption(
            "Conversión inteligente: si compras en **kg/L** e indicas el contenido en **g/ml** (ej. `1000` g o `1360` g), "
            "calcula el costo exacto por gramo/ml; si compras en **pz** (ej. Huevo `30` pz), multiplica directo por pieza y aplica su peso equivalente (`50 g`)."
        )

        filtro_cat = st.radio(
            "Filtrar catálogo:",
            ["Todos", "Insumos", "Toppings", "Preparaciones", "Desechables"],
            horizontal=True,
            key="cfo_filtro_cat_ins",
        )
        filas_cat = []
        for d in sorted(catalogo.values(), key=lambda x: (x["categoria"], x["nombre"])):
            if filtro_cat != "Todos" and normalizar_texto(d["categoria"]) != normalizar_texto(filtro_cat):
                continue
            alerta_txt = "🔴 Reabastecer" if (d["stock_minimo"] > 0 and d["stock"] < d["stock_minimo"]) else "🟢 OK"
            filas_cat.append({
                "Producto": d["nombre"],
                "Categoría": d["categoria"],
                "Proveedor": d["proveedor"],
                "Presentación": f"{d['contenido_presentacion']:g} {d['unidad']} ({d['unidad_compra']})",
                "Precio Paq. ($)": round(d["precio_presentacion"], 2),
                "Costo Unit. ($)": round(d["costo_unitario"], 4),
                "Peso Equiv (g)": d["peso_equiv_g"],
                "Stock Actual": round(d["stock"], 1),
                "Stock Mín.": round(d["stock_minimo"], 1),
                "Crítico": "⭐ SÍ" if d["es_critico"] else "No",
                "Estado": alerta_txt,
            })
        st.dataframe(pd.DataFrame(filas_cat), use_container_width=True, hide_index=True)

        st.markdown("#### ✏️ Alta / Actualización de Precio o Presentación de Insumo")
        nombres_exist = sorted([d["nombre"] for d in catalogo.values()])
        modo_ins = st.radio("Acción:", ["Editar existente", "Agregar nuevo insumo/topping"], horizontal=True, key="cfo_modo_ins")

        if modo_ins == "Editar existente" and nombres_exist:
            sel_ins = st.selectbox("Selecciona insumo:", nombres_exist, key="cfo_sel_ins_ed")
            cur_d = catalogo[normalizar_texto(sel_ins)]
        else:
            sel_ins = ""
            cur_d = {
                "nombre": "", "unidad": "g", "categoria": "Toppings", "proveedor": "Supermercado",
                "unidad_compra": "kg", "precio_presentacion": 50.0, "contenido_presentacion": 500.0,
                "peso_equiv_g": 1.0, "stock_minimo": 100.0, "es_critico": False,
            }

        with st.form("form_cfo_insumo"):
            ic1, ic2, ic3 = st.columns(3)
            f_nom = ic1.text_input("Nombre del Insumo / Topping / Empaque", value=cur_d["nombre"])
            cats_lista = ["Insumos", "Toppings", "Desechables", "Cafeteria"]
            idx_cat = cats_lista.index(cur_d["categoria"]) if cur_d["categoria"] in cats_lista else 0
            f_cat = ic2.selectbox("Categoría", cats_lista, index=idx_cat)
            f_prov = ic3.text_input("Proveedor", value=cur_d["proveedor"])

            ic4, ic5, ic6, ic7 = st.columns(4)
            unis_compra = ["kg", "L", "pz", "paquete"]
            idx_uc = unis_compra.index(cur_d["unidad_compra"]) if cur_d["unidad_compra"] in unis_compra else 0
            f_ucomp = ic4.selectbox("Unidad de Compra", unis_compra, index=idx_uc)
            unis_rec = ["g", "ml", "pz"]
            idx_ur = unis_rec.index(cur_d["unidad"]) if cur_d["unidad"] in unis_rec else 0
            f_urec = ic5.selectbox("Unidad en Receta", unis_rec, index=idx_ur)
            f_precio = ic6.number_input("Precio Presentación ($)", min_value=0.0, step=1.0, value=float(cur_d["precio_presentacion"]))
            f_cont = ic7.number_input("Contenido Neto (en g/ml/pz)", min_value=0.1, step=10.0, value=max(0.1, float(cur_d["contenido_presentacion"])))

            ic8, ic9, ic10 = st.columns(3)
            f_peso_eq = ic8.number_input("Peso equivalente por unidad (g) — 50 para Huevo, 1 para g/ml", min_value=0.1, step=1.0, value=float(cur_d["peso_equiv_g"]))
            f_smin = ic9.number_input("Alerta Stock Mínimo", min_value=0.0, step=10.0, value=float(cur_d["stock_minimo"]))
            f_crit = ic10.checkbox("⭐ Marcar como Insumo Crítico", value=bool(cur_d["es_critico"]))

            st.caption(f"💡 Costo unitario resultante: **${(f_precio / max(0.1, f_cont)):.4f} / {f_urec}**")
            if st.form_submit_button("💾 GUARDAR EN CATÁLOGO MAESTRO", type="primary", use_container_width=True):
                if not f_nom.strip():
                    st.error("Escribe el nombre del insumo.")
                else:
                    guardar_insumo_catalogo(
                        sheet_inv, f_nom, f_urec, f_cat, f_prov, f_ucomp,
                        f_precio, f_cont, f_peso_eq, f_smin, f_crit
                    )
                    st.cache_data.clear()
                    st.success(f"✅ '{f_nom}' guardado en Inventario y Catálogo Maestro.")
                    st.rerun()

    # ==========================================================
    # SUB-TAB 2: RECETA BASE POR SUB-RECETAS (MASA, RELLENO, FROSTING)
    # ==========================================================
    with subtabs[1]:
        st.markdown("#### 🥐 Receta Base del Rol por Sub-recetas (Masa + Relleno + Frosting)")
        st.caption(
            f"Rendimiento real del lote: **FLOOR({res_base['peso_total_g']:,.1f} g ÷ {gramaje_actual:g} g) = "
            f"{res_base['porciones_vendibles']} porciones vendibles**. "
            "Los ingredientes repetidos entre bloques (ej. Mantequilla, Vainilla y Sal) se agrupan sin duplicar paquetes de compra."
        )

        # Resumen por sub-receta
        sub_r = res_base["subtotales"]
        s_c1, s_c2, s_c3, s_c4 = st.columns(4)
        s_c1.metric(
            "🍞 Masa (Lote)",
            f"${sub_r.get('Masa', {}).get('costo_real', 0.0):,.2f}",
            delta=f"{sub_r.get('Masa', {}).get('peso_g', 0.0):,.0f} g",
            delta_color="off",
        )
        s_c2.metric(
            "🍯 Relleno (Lote)",
            f"${sub_r.get('Relleno', {}).get('costo_real', 0.0):,.2f}",
            delta=f"{sub_r.get('Relleno', {}).get('peso_g', 0.0):,.0f} g",
            delta_color="off",
        )
        s_c3.metric(
            "🧁 Frosting (Lote)",
            f"${sub_r.get('Frosting', {}).get('costo_real', 0.0):,.2f}",
            delta=f"{sub_r.get('Frosting', {}).get('peso_g', 0.0):,.0f} g",
            delta_color="off",
        )
        s_c4.metric(
            "🛒 Inversión Paquetes Únicos",
            f"${res_base['inversion_paquetes_unicos']:,.2f}",
            delta="Sin duplicar ingredientes repetidos",
            delta_color="off",
        )

        st.markdown("**📋 Desglose línea por línea (Real vs. Conservador):**")
        if res_base["filas"]:
            st.dataframe(pd.DataFrame(res_base["filas"]), use_container_width=True, hide_index=True)

        with st.expander("📦 Rendimiento por Paquete e Inversión Única (Agrupado sin duplicados)", expanded=False):
            if res_base["lista_compras"]:
                st.dataframe(pd.DataFrame(res_base["lista_compras"]), use_container_width=True, hide_index=True)

        st.divider()
        st.markdown("#### ✏️ Editar Sub-recetas del Rol Base")
        df_rec_ed = df_receta.copy() if not df_receta.empty else pd.DataFrame(
            RECETA_BASE_SUBRECETAS_SEED,
            columns=["ID", "Producto_Base", "Subreceta", "Ingrediente", "Cantidad", "Unidad"],
        )
        df_rec_ed["Cantidad"] = df_rec_ed["Cantidad"].apply(_to_float)
        ins_base_opts = sorted([
            d["nombre"] for d in catalogo_sin_prep.values()
            if normalizar_texto(d["categoria"]) in ["insumos", "toppings"]
        ])
        edited_rec = st.data_editor(
            df_rec_ed[["Subreceta", "Ingrediente", "Cantidad", "Unidad"]],
            num_rows="dynamic",
            use_container_width=True,
            column_config={
                "Subreceta": st.column_config.SelectboxColumn("Sub-receta", options=["Masa", "Relleno", "Frosting"], required=True),
                "Ingrediente": st.column_config.SelectboxColumn("Ingrediente", options=ins_base_opts, required=True),
                "Cantidad": st.column_config.NumberColumn("Cantidad x Lote", min_value=0.1, step=1.0, required=True),
                "Unidad": st.column_config.SelectboxColumn("Unidad", options=["g", "ml", "pz"], required=True),
            },
            key="editor_receta_base_sub",
        )
        if st.button("💾 GUARDAR CAMBIOS EN RECETA BASE", type="primary", use_container_width=True):
            filas_rec_out = []
            contador_r = 1
            for _, rr in edited_rec.iterrows():
                sub_v = str(rr.get("Subreceta", "Masa")).strip() or "Masa"
                ing_v = str(rr.get("Ingrediente", "")).strip()
                q_v = _to_float(rr.get("Cantidad", 0.0))
                u_v = str(rr.get("Unidad", "g")).strip() or "g"
                if ing_v and q_v > 0:
                    filas_rec_out.append([f"R{contador_r:02d}", PRODUCTO_BASE, sub_v, ing_v, round(q_v, 2), u_v])
                    contador_r += 1
            reemplazar_hoja_completa(
                sheet_recetas,
                ["ID", "Producto_Base", "Subreceta", "Ingrediente", "Cantidad", "Unidad"],
                filas_rec_out,
            )
            st.cache_data.clear()
            st.success("✅ Receta base actualizada y costos recalculados.")
            st.rerun()

    # ==========================================================
    # SUB-TAB 3: CARTA MODULAR DE SABORES, TEMPORADA Y PREPARACIONES DUBAI
    # ==========================================================
    with subtabs[2]:
        def _guardar_carta_lista(lista_sabores):
            filas_out = []
            for s_it in lista_sabores:
                filas_out.append([
                    s_it["Sabor"],
                    "SI" if s_it["Activo"] else "NO",
                    s_it.get("Tipo_Menu", "Base"),
                    "SI" if s_it["Usa_Frosting"] else "NO",
                    json.dumps(s_it["Toppings_Lista"], ensure_ascii=False),
                    round(float(s_it["Merma Top (%)"]), 2),
                    round(float(s_it["Precio Mostrador ($)"]), 2),
                    round(float(s_it["Margen Meta (%)"]), 2),
                    round(float(s_it["Comisión DiDi (%)"]), 2),
                    round(float(s_it["Comisión Uber (%)"]), 2),
                ])
            reemplazar_hoja_completa(
                sheet_carta,
                [
                    "Sabor", "Activo", "Tipo_Menu", "Usa_Frosting_Base", "Toppings_JSON",
                    "Merma_Topping_Pct", "Precio_Mostrador", "Margen_Meta_Pct",
                    "Comision_DiDi_Pct", "Comision_Uber_Pct",
                ],
                filas_out,
            )

        st.markdown("#### ✨ Carta Modular de Sabores (Menú Base + Sabores de Temporada)")
        c_top_btn1, c_top_btn2 = st.columns([2.2, 1.3])
        c_top_btn1.caption(
            "Los sabores marcados como **Activo = SI** aparecen automáticamente en el **Punto de Venta, Cocina y Entregas** con su precio real."
        )
        if c_top_btn2.button("🔄 Cargar Menú Actual (5 Sabores + Pistache Dubai)", use_container_width=True, help="Actualiza tu Carta_Sabores a los 5 sabores activos (Clásico, Nutella Queso de Bola, Pistache Dubai, Dulce de Leche con Nuez, Oreo) y deja los demás como Temporada inactivos."):
            reemplazar_hoja_completa(
                sheet_carta,
                [
                    "Sabor", "Activo", "Tipo_Menu", "Usa_Frosting_Base", "Toppings_JSON",
                    "Merma_Topping_Pct", "Precio_Mostrador", "Margen_Meta_Pct",
                    "Comision_DiDi_Pct", "Comision_Uber_Pct",
                ],
                [list(c) for c in CARTA_SABORES_SEED],
            )
            st.cache_data.clear()
            st.success("✅ Carta actualizada a los 5 sabores Base + sabores de Temporada.")
            st.rerun()

        if carta_calc:
            cols_ver = [
                "Sabor", "Tipo_Menu", "Activo", "Precio Mostrador ($)",
                "Costo Base ($)", "Costo Toppings ($)", "Empaque ($)",
                "Costo Variable ($)", "Margen Contrib. ($)", "Margen Actual (%)", "Toppings",
            ]
            st.dataframe(pd.DataFrame(carta_calc)[cols_ver], use_container_width=True, hide_index=True)

        # --- ACCIONES RÁPIDAS EN 2 COLUMNAS: CREAR SABOR NUEVO Y ROTAR TEMPORADA ---
        col_new_s, col_rot_s = st.columns(2)
        toppings_disponibles = sorted([
            d["nombre"] for d in catalogo.values()
            if normalizar_texto(d["categoria"]) in ["toppings", "insumos", "preparaciones"]
        ])

        with col_new_s:
            with st.expander("➕ Crear Nuevo Sabor en 10 segundos (Base o Temporada)", expanded=False):
                with st.form("form_nuevo_sabor_facil"):
                    ns_nom = st.text_input("Nombre del nuevo sabor:", placeholder="Ej. Rol Mazapán o Rol Matcha")
                    ns_c1, ns_c2 = st.columns(2)
                    ns_tipo = ns_c1.selectbox("Tipo de Menú:", ["Temporada", "Base"])
                    ns_precio = ns_c2.number_input("Precio Mostrador ($):", min_value=1.0, step=5.0, value=60.0)
                    ns_c3, ns_c4 = st.columns(2)
                    ns_frost = ns_c3.checkbox("Lleva Frosting Base", value=True)
                    ns_act = ns_c4.checkbox("Activar hoy mismo en POS", value=True)
                    ns_top1 = st.selectbox("Topping principal (opcional):", ["-- Sin topping (lo agrego después) --"] + toppings_disponibles)
                    ns_c5, ns_c6 = st.columns(2)
                    ns_q1 = ns_c5.number_input("Cantidad topping (g / ml / pz):", min_value=0.0, step=1.0, value=20.0)
                    ns_u1 = ns_c6.selectbox("Unidad topping:", ["g", "ml", "pz"])

                    if st.form_submit_button("✨ AGREGAR SABOR AL MENÚ", type="primary", use_container_width=True):
                        nom_limpio = ns_nom.strip()
                        if not nom_limpio:
                            st.error("Escribe el nombre del nuevo sabor.")
                        else:
                            if not nom_limpio.lower().startswith("rol "):
                                nom_limpio = f"Rol {nom_limpio}"
                            ya_existe = any(normalizar_texto(x["Sabor"]) == normalizar_texto(nom_limpio) for x in carta_calc)
                            if ya_existe:
                                st.error(f"Ya existe un sabor llamado '{nom_limpio}'. Edítalo abajo.")
                            else:
                                lista_t_new = []
                                if ns_top1 != "-- Sin topping (lo agrego después) --" and ns_q1 > 0:
                                    lista_t_new.append({"insumo": ns_top1, "cantidad": float(ns_q1), "unidad": ns_u1})
                                nueva_lista = list(carta_calc) + [{
                                    "Sabor": nom_limpio,
                                    "Activo": ns_act,
                                    "Tipo_Menu": ns_tipo,
                                    "Usa_Frosting": ns_frost,
                                    "Toppings_Lista": lista_t_new,
                                    "Merma Top (%)": 6.0,
                                    "Precio Mostrador ($)": float(ns_precio),
                                    "Margen Meta (%)": 60.0,
                                    "Comisión DiDi (%)": 30.0,
                                    "Comisión Uber (%)": 30.0,
                                }]
                                _guardar_carta_lista(nueva_lista)
                                st.cache_data.clear()
                                st.success(f"✅ '{nom_limpio}' agregado (${ns_precio:,.0f}). Ya aparece en tu POS y Cocina.")
                                st.rerun()

        with col_rot_s:
            with st.expander("🔄 Prender / Apagar Sabores de la Semana (Rotación Rápida)", expanded=False):
                st.caption("Marca los sabores que sí venderán esta semana y guarda en 1 clic:")
                with st.form("form_rotacion_rapida"):
                    estados_rot = {}
                    for s_it in carta_calc:
                        etiq_r = f"{s_it['Sabor']} — ${s_it['Precio Mostrador ($)']:,.0f} ({s_it.get('Tipo_Menu', 'Base')})"
                        estados_rot[s_it["Sabor"]] = st.checkbox(etiq_r, value=bool(s_it["Activo"]), key=f"rot_chk_{s_it['Sabor']}")
                    if st.form_submit_button("💾 ACTUALIZAR MENÚ ACTIVO EN POS", type="primary", use_container_width=True):
                        nueva_lista_r = []
                        for s_it in carta_calc:
                            copia_s = dict(s_it)
                            copia_s["Activo"] = estados_rot[s_it["Sabor"]]
                            nueva_lista_r.append(copia_s)
                        _guardar_carta_lista(nueva_lista_r)
                        st.cache_data.clear()
                        st.success("✅ Menú activo actualizado en POS, Cocina y Entregas.")
                        st.rerun()

        # --- SUB-RECETAS DE PREPARACIONES / TOPPINGS CASEROS (EJ. PISTACHE DUBAI) ---
        st.divider()
        with st.expander("🧪 Sub-recetas de Toppings Caseros (Crocante Dubai, Crema de Pistache y más)", expanded=False):
            st.caption(
                "Arma aquí cualquier crema, ganache o crocante hecho en cocina. Su **costo por gramo** se calcula solo con tus precios del Inventario "
                "y queda disponible en la lista de toppings para cualquier rol."
            )
            if res_prep["resumen"]:
                cols_p_kpi = st.columns(min(4, len(res_prep["resumen"])))
                for idx_pk, (_, pd_item) in enumerate(res_prep["resumen"].items()):
                    cols_p_kpi[idx_pk % len(cols_p_kpi)].metric(
                        f"🧪 {pd_item['preparacion']}",
                        f"${pd_item['costo_por_g']:.4f} / g",
                        delta=f"Lote: ${pd_item['costo_lote']:,.2f} ({pd_item['rendimiento_g']:g} g)",
                        delta_color="off",
                    )
                st.dataframe(pd.DataFrame(res_prep["detalle"]), use_container_width=True, hide_index=True)

            st.markdown("**✏️ Editar o agregar preparaciones (cambia gramos o rendimiento horneado en vivo):**")
            df_prep_ed = df_prep.copy() if not df_prep.empty else pd.DataFrame(
                PREPARACIONES_SEED, columns=["Preparacion", "Rendimiento_g", "Ingrediente", "Cantidad", "Unidad"]
            )
            df_prep_ed["Rendimiento_g"] = df_prep_ed["Rendimiento_g"].apply(_to_float)
            df_prep_ed["Cantidad"] = df_prep_ed["Cantidad"].apply(_to_float)
            insumos_para_prep = sorted([
                d["nombre"] for d in catalogo_sin_prep.values()
                if normalizar_texto(d["categoria"]) in ["insumos", "toppings"]
            ])
            edited_prep = st.data_editor(
                df_prep_ed,
                num_rows="dynamic",
                use_container_width=True,
                column_config={
                    "Preparacion": st.column_config.TextColumn("Nombre Preparación", required=True),
                    "Rendimiento_g": st.column_config.NumberColumn("Rendimiento Neto (g)", min_value=1.0, step=5.0, required=True),
                    "Ingrediente": st.column_config.SelectboxColumn("Ingrediente", options=insumos_para_prep, required=True),
                    "Cantidad": st.column_config.NumberColumn("Cantidad", min_value=0.1, step=1.0, required=True),
                    "Unidad": st.column_config.SelectboxColumn("Unidad", options=["g", "ml", "pz"], required=True),
                },
                key="editor_preparaciones_toppings",
            )
            if st.button("💾 GUARDAR SUB-RECETAS DE PREPARACIONES", type="primary"):
                filas_prep_out = []
                for _, rp in edited_prep.iterrows():
                    p_nom = str(rp.get("Preparacion", "")).strip()
                    i_nom = str(rp.get("Ingrediente", "")).strip()
                    q_p = _to_float(rp.get("Cantidad", 0.0))
                    r_p = _to_float(rp.get("Rendimiento_g", 100.0), 100.0)
                    u_p = str(rp.get("Unidad", "g")).strip() or "g"
                    if p_nom and i_nom and q_p > 0:
                        filas_prep_out.append([p_nom, round(r_p, 1), i_nom, round(q_p, 2), u_p])
                reemplazar_hoja_completa(
                    sheet_prep,
                    ["Preparacion", "Rendimiento_g", "Ingrediente", "Cantidad", "Unidad"],
                    filas_prep_out,
                )
                st.cache_data.clear()
                st.success("✅ Preparaciones actualizadas y costos recalculados.")
                st.rerun()

        st.divider()
        st.markdown("#### 🛠️ Editar Toppings, Precio y Parámetros de un Sabor")
        sabores_lista_c = [s["Sabor"] for s in carta_calc]
        if sabores_lista_c:
            sabor_ed_sel = st.selectbox("Elige el sabor a editar:", sabores_lista_c, key="cfo_sel_sabor_ed")
            datos_s = next(s for s in carta_calc if s["Sabor"] == sabor_ed_sel)

            c_s1, c_s2, c_s3, c_s_tipo = st.columns(4)
            s_activo = c_s1.checkbox("Sabor Activo en POS", value=datos_s["Activo"], key=f"s_act_{sabor_ed_sel}")
            s_frosting = c_s2.checkbox("Lleva Frosting Base", value=datos_s["Usa_Frosting"], key=f"s_fr_{sabor_ed_sel}")
            s_merma_t = c_s3.number_input("Merma Topping (%)", min_value=0.0, max_value=50.0, step=1.0, value=float(datos_s["Merma Top (%)"]), key=f"s_mt_{sabor_ed_sel}")
            tipos_opts = ["Base", "Temporada"]
            idx_tm = tipos_opts.index(datos_s.get("Tipo_Menu", "Base")) if datos_s.get("Tipo_Menu", "Base") in tipos_opts else 0
            s_tipo_m = c_s_tipo.selectbox("Tipo de Menú", tipos_opts, index=idx_tm, key=f"s_tm_{sabor_ed_sel}")

            c_s4, c_s5, c_s6, c_s7 = st.columns(4)
            s_precio = c_s4.number_input("Precio Mostrador ($)", min_value=1.0, step=1.0, value=float(datos_s["Precio Mostrador ($)"]), key=f"s_pr_{sabor_ed_sel}")
            s_margen = c_s5.number_input("Margen Meta (%)", min_value=10.0, max_value=90.0, step=1.0, value=float(datos_s["Margen Meta (%)"]), key=f"s_mg_{sabor_ed_sel}")
            s_didi = c_s6.number_input("Comisión DiDi (%)", min_value=0.0, max_value=50.0, step=1.0, value=float(datos_s["Comisión DiDi (%)"]), key=f"s_dd_{sabor_ed_sel}")
            s_uber = c_s7.number_input("Comisión Uber (%)", min_value=0.0, max_value=50.0, step=1.0, value=float(datos_s["Comisión Uber (%)"]), key=f"s_ub_{sabor_ed_sel}")

            st.caption(f"Toppings / Preparaciones de **{sabor_ed_sel}** (agrega o quita filas directamente):")
            df_top_init = pd.DataFrame(datos_s["Toppings_Lista"]) if datos_s["Toppings_Lista"] else pd.DataFrame(columns=["insumo", "cantidad", "unidad"])
            if not df_top_init.empty:
                df_top_init["cantidad"] = df_top_init["cantidad"].apply(_to_float)
            edited_top = st.data_editor(
                df_top_init,
                num_rows="dynamic",
                use_container_width=True,
                column_config={
                    "insumo": st.column_config.SelectboxColumn("Insumo / Topping / Preparación", options=toppings_disponibles, required=True),
                    "cantidad": st.column_config.NumberColumn("Cantidad x Rol", min_value=0.0, step=1.0, required=True),
                    "unidad": st.column_config.SelectboxColumn("Unidad", options=["g", "ml", "pz"], required=True),
                },
                key=f"ed_top_{sabor_ed_sel}",
            )

            if st.button(f"💾 GUARDAR CONFIGURACIÓN DE {sabor_ed_sel.upper()}", type="primary", use_container_width=True):
                nuevos_tops = []
                for _, rt in edited_top.iterrows():
                    ins_t = str(rt.get("insumo", "")).strip()
                    q_t = _to_float(rt.get("cantidad", 0.0))
                    u_t = str(rt.get("unidad", "g")).strip() or "g"
                    if ins_t and q_t > 0:
                        nuevos_tops.append({"insumo": ins_t, "cantidad": q_t, "unidad": u_t})

                lista_act_ed = []
                for s_item in carta_calc:
                    if s_item["Sabor"] == sabor_ed_sel:
                        lista_act_ed.append({
                            "Sabor": sabor_ed_sel,
                            "Activo": s_activo,
                            "Tipo_Menu": s_tipo_m,
                            "Usa_Frosting": s_frosting,
                            "Toppings_Lista": nuevos_tops,
                            "Merma Top (%)": s_merma_t,
                            "Precio Mostrador ($)": s_precio,
                            "Margen Meta (%)": s_margen,
                            "Comisión DiDi (%)": s_didi,
                            "Comisión Uber (%)": s_uber,
                        })
                    else:
                        lista_act_ed.append(s_item)
                _guardar_carta_lista(lista_act_ed)
                st.cache_data.clear()
                st.success(f"✅ '{sabor_ed_sel}' actualizado (${s_precio:,.0f}).")
                st.rerun()

    # ==========================================================
    # SUB-TAB 4: EMPAQUES DINÁMICOS (INDIVIDUAL VS COMBOS)
    # ==========================================================
    with subtabs[3]:
        st.markdown("#### 📦 Reglas de Empaque (Individual vs. Cajas / Combos)")
        st.caption(
            "Hoy solo **Individual** está activo (Domo + Etiqueta = $6.97). Cuando lancen **Caja de 4** o **Caja de 6**, "
            "actívala aquí y asigna la caja + 1 etiqueta para reflejar el ahorro real en margen."
        )
        if res_emp_lista:
            cols_emp_ver = [
                "Tipo_Empaque", "Descripcion", "Roles", "Activo",
                "Detalle", "Costo Empaque ($)", "Costo x Rol ($)", "Ahorro vs Individual ($/rol)",
            ]
            st.dataframe(pd.DataFrame(res_emp_lista)[cols_emp_ver], use_container_width=True, hide_index=True)

            tipos_emp = [e["Tipo_Empaque"] for e in res_emp_lista]
            emp_sel = st.selectbox("Editar regla de empaque:", tipos_emp, key="cfo_sel_emp_ed")
            cur_emp = next(e for e in res_emp_lista if e["Tipo_Empaque"] == emp_sel)

            ins_desechables = sorted([
                d["nombre"] for d in catalogo.values()
                if normalizar_texto(d["categoria"]) in ["desechables", "insumos"]
            ])

            e_c1, e_c2, e_c3 = st.columns([1.8, 1, 1])
            e_desc = e_c1.text_input("Descripción", value=cur_emp["Descripcion"], key=f"ed_emp_desc_{emp_sel}")
            e_roles = e_c2.number_input("Roles por empaque", min_value=1, step=1, value=int(cur_emp["Roles"]), key=f"ed_emp_rol_{emp_sel}")
            e_act = e_c3.checkbox("Activo en POS", value=bool(cur_emp["Activo"]), key=f"ed_emp_act_{emp_sel}")

            df_emp_ins = pd.DataFrame(cur_emp["Insumos_Lista"]) if cur_emp["Insumos_Lista"] else pd.DataFrame(columns=["insumo", "cantidad"])
            if not df_emp_ins.empty:
                df_emp_ins["cantidad"] = df_emp_ins["cantidad"].apply(_to_float)

            edited_emp_ins = st.data_editor(
                df_emp_ins,
                num_rows="dynamic",
                use_container_width=True,
                column_config={
                    "insumo": st.column_config.SelectboxColumn("Artículo de Empaque", options=ins_desechables, required=True),
                    "cantidad": st.column_config.NumberColumn("Cantidad por Empaque", min_value=0.0, step=1.0, required=True),
                },
                key=f"ed_emp_tbl_{emp_sel}",
            )

            if st.button(f"💾 GUARDAR EMPAQUE {emp_sel.upper()}", type="primary", use_container_width=True):
                nuevos_ins_emp = []
                for _, re_i in edited_emp_ins.iterrows():
                    ni = str(re_i.get("insumo", "")).strip()
                    qi = _to_float(re_i.get("cantidad", 0.0))
                    if ni and qi > 0:
                        nuevos_ins_emp.append({"insumo": ni, "cantidad": qi})

                filas_emp_out = []
                for e_it in res_emp_lista:
                    if e_it["Tipo_Empaque"] == emp_sel:
                        filas_emp_out.append([
                            emp_sel, e_desc.strip(), int(e_roles),
                            "SI" if e_act else "NO",
                            json.dumps(nuevos_ins_emp, ensure_ascii=False),
                        ])
                    else:
                        filas_emp_out.append([
                            e_it["Tipo_Empaque"], e_it["Descripcion"], int(e_it["Roles"]),
                            "SI" if e_it["Activo"] else "NO",
                            json.dumps(e_it["Insumos_Lista"], ensure_ascii=False),
                        ])
                reemplazar_hoja_completa(
                    sheet_empaques,
                    ["Tipo_Empaque", "Descripcion", "Roles_Por_Empaque", "Activo", "Insumos_JSON"],
                    filas_emp_out,
                )
                st.cache_data.clear()
                st.success(f"✅ Regla de empaque '{emp_sel}' guardada.")
                st.rerun()

    # ==========================================================
    # SUB-TAB 5: GASTOS FIJOS, PUNTO DE EQUILIBRIO Y PRECIOS
    # ==========================================================
    with subtabs[4]:
        st.markdown("#### ⚖️ Separación Contable: Variables de Horneo vs. Gastos Fijos y Punto de Equilibrio")
        st.info(
            "💡 **Regla de Oro CFO aplicada:** Los **Gastos Fijos mensuales** (CFE, Gasolina de Surtido, Limpieza, Renta, Publicidad, Depreciación) "
            "**NO** se meten dentro del costo de la receta porque tus ventas cambian cada mes. En su lugar, forman tu **Bolsa de Gastos Fijos** "
            "para calcular cuántos roles necesitas vender al mes para salir tablas (**Punto de Equilibrio**)."
        )

        # BLOQUE A: VARIABLES DE HORNEO Y MANO DE OBRA (SÍ ENTRAN AL COSTO UNITARIO)
        st.markdown("##### 🔥 A. Costos Variables por Horneada (Sí entran al Costo Variable de cada rol)")
        v1, v2, v3 = st.columns(3)
        v1.metric("🔥 Gas LP / rol", f"${res_op['costo_gas_rol']:,.2f}", delta=f"${res_op['costo_gas_horneada']:,.2f} por horneada", delta_color="off")
        v2.metric("👩‍🍳 Mano de Obra / rol", f"${res_op['costo_mo_rol']:,.2f}", delta="ACTIVO en receta" if res_op["incluir_mo"] else "APAGADO (solo referencia)", delta_color="off")
        v3.metric("⚡ Total Var. Producción / rol", f"${res_op['costo_var_prod_rol']:,.2f}", delta="No depende de cuánto vendas al mes", delta_color="off")

        # BLOQUE B: BOLSA DE GASTOS FIJOS MENSUALES -> PUNTO DE EQUILIBRIO
        st.markdown("##### 🏢 B. Bolsa de Gastos Fijos Mensuales (NO entran a la receta → Punto de Equilibrio)")
        f1, f2, f3, f4 = st.columns(4)
        f1.metric("⚡ CFE Negocio / mes", f"${res_op['cfe_mensual_negocio']:,.2f}")
        f2.metric("⛽ Gasolina Surtido / mes", f"${res_op['gasolina_surtido_mes']:,.2f}")
        f3.metric("🧹 Fijos Invisibles / mes", f"${res_op['fijos_mes']:,.2f}")
        f4.metric("🏢 TOTAL FIJOS / MES", f"${res_op['gastos_fijos_totales_mes']:,.2f}")

        # Calculadora interactiva de Punto de Equilibrio
        activos_carta = [s for s in carta_real if s["Activo"]]
        mc_prom_real = (
            sum(s["Margen Contrib. ($)"] for s in activos_carta) / max(1, len(activos_carta))
            if activos_carta else 0.0
        )
        precio_prom_real = (
            sum(s["Precio Mostrador ($)"] for s in activos_carta) / max(1, len(activos_carta))
            if activos_carta else 55.0
        )
        pe_roles_mes = math.ceil(res_op["gastos_fijos_totales_mes"] / mc_prom_real) if mc_prom_real > 0 else 0
        pe_venta_mes = pe_roles_mes * precio_prom_real
        pe_roles_dia_20 = math.ceil(pe_roles_mes / 20.0) if pe_roles_mes > 0 else 0
        pe_lotes_mes = round(pe_roles_mes / max(1, res_base["porciones_vendibles"]), 1)

        pe1, pe2, pe3, pe4 = st.columns(4)
        pe1.metric("💵 Margen Contrib. Prom.", f"${mc_prom_real:,.2f}/rol", delta="Promedio de tu carta activa", delta_color="off")
        pe2.metric("🎯 Equilibrio Mensual", f"{pe_roles_mes} roles/mes", delta=f"~{pe_lotes_mes} lotes al mes", delta_color="off")
        pe3.metric("📅 Equilibrio Diario (20 días)", f"{pe_roles_dia_20} roles/día", delta="Vendiendo 20 días escolares/mes", delta_color="off")
        pe4.metric("💰 Ventas de Equilibrio", f"${pe_venta_mes:,.2f}/mes", delta="Del rol siguiente todo es ganancia", delta_color="off")

        # BLOQUE C: SEMÁFORO INDEPENDIENTE DE REPARTO PROPIO
        if res_op["resultado_envio_propio"] >= 0:
            st.success(
                f"🛵 **Logística de Reparto Propio (Cuenta Separada):** Costo real por viaje (gasolina + desgaste) = "
                f"**${res_op['costo_viaje_reparto']:,.2f}** vs. Tarifa cobrada **${res_op['tarifa_envio']:,.2f}** "
                f"→ Margen por envío: **+${res_op['resultado_envio_propio']:,.2f}**"
            )
        else:
            st.error(
                f"🚨 **Alerta Reparto Propio (Subsidio de Envío):** Cada viaje te cuesta **${res_op['costo_viaje_reparto']:,.2f}** "
                f"pero cobras **${res_op['tarifa_envio']:,.2f}** → Estás perdiendo **${abs(res_op['resultado_envio_propio']):,.2f}** por envío."
            )

        with st.expander("🎛️ Editar Parámetros de Gas LP, CFE, Gasolina (Surtido vs Reparto), Fijos y Sueldo Propio"):
            with st.form("form_cfg_costos_op"):
                st.markdown("**1. Receta, Porción y Sueldo Propio (Variables)**")
                g1, g2, g3, g4 = st.columns(4)
                n_gramaje = g1.number_input("Gramaje x porción (g)", min_value=50.0, step=5.0, value=float(cfg["gramaje_porcion_g"]))
                n_roles_mes = g2.number_input("Meta de ventas (roles/mes, solo ref.)", min_value=12.0, step=12.0, value=float(cfg["roles_mes_estimados"]))
                n_merma_alt = g3.number_input("% Merma conservadora alt.", min_value=0.0, step=1.0, value=float(cfg["merma_conservadora_pct"]))
                n_inc_mo = g4.checkbox("👩‍🍳 Incluir Sueldo Propio en Costo Variable", value=cfg["mo_incluir_en_precio"] >= 0.5)

                m1, m2 = st.columns(2)
                n_mo_hrs = m1.number_input("Horas efectivas por lote (12 roles)", min_value=0.0, step=0.25, value=float(cfg["mo_horas_por_lote"]))
                n_mo_tar = m2.number_input("Tarifa por hora ($/hr)", min_value=0.0, step=5.0, value=float(cfg["mo_tarifa_hora"]))

                st.divider()
                st.markdown("**2. Gas LP (Variable por horneada) y Electricidad (CFE fija del negocio)**")
                gl1, gl2, gl3, gl4, gl5 = st.columns(5)
                n_gas_p = gl1.number_input("Precio Tanque Gas ($)", min_value=0.0, step=10.0, value=float(cfg["gas_precio_tanque"]))
                n_gas_kg = gl2.number_input("Kg por Tanque", min_value=1.0, step=1.0, value=float(cfg["gas_kg_tanque"]))
                n_gas_c = gl3.number_input("Consumo kg/hr", min_value=0.05, step=0.05, value=float(cfg["gas_consumo_kg_hr"]))
                n_gas_m = gl4.number_input("Minutos horneada", min_value=5.0, step=5.0, value=float(cfg["gas_minutos_horneada"]))
                n_gas_r = gl5.number_input("Roles x horneada", min_value=1.0, step=1.0, value=float(cfg["gas_roles_por_horneada"]))

                cf1, cf2, cf3, cf4, cf5 = st.columns(5)
                n_cfe_rec = cf1.number_input("Recibo CFE bimestral ($)", min_value=0.0, step=50.0, value=float(cfg["cfe_recibo_bimestral"]))
                n_cfe_pct = cf2.number_input("% CFE del negocio", min_value=0.0, max_value=100.0, step=5.0, value=float(cfg["cfe_pct_negocio"]))
                n_cfe_elec = cf3.checkbox("¿Usas horno eléctrico?", value=cfg["cfe_usar_horno_electrico"] >= 0.5)
                n_cfe_kwh = cf4.number_input("kWh por horneada", min_value=0.0, step=0.1, value=float(cfg["cfe_kwh_por_horneada"]))
                n_cfe_pkwh = cf5.number_input("Precio $/kWh", min_value=0.0, step=0.5, value=float(cfg["cfe_precio_kwh"]))

                st.divider()
                st.markdown("**3. Gasolina Separada: Surtido (Fijo Mensual) vs. Reparto Propio (Cuenta Independiente)**")
                gs1, gs2, gs3, gs4 = st.columns(4)
                n_gaso_p = gs1.number_input("Precio Gasolina ($/L)", min_value=1.0, step=0.5, value=float(cfg["gasolina_precio_litro"]))
                n_gaso_r = gs2.number_input("Rendimiento (km/L)", min_value=1.0, step=0.5, value=float(cfg["gasolina_rendimiento_km_l"]))
                n_sur_v = gs3.number_input("Surtido: vueltas/mes", min_value=0.0, step=1.0, value=float(cfg["surtido_vueltas_mes"]))
                n_sur_km = gs4.number_input("Surtido: km ida/vuelta", min_value=0.0, step=1.0, value=float(cfg["surtido_km_vuelta"]))

                gr1, gr2, gr3 = st.columns(3)
                n_rep_km = gr1.number_input("Reparto: km ida/vuelta", min_value=0.0, step=1.0, value=float(cfg["reparto_km_ida_vuelta"]))
                n_rep_des = gr2.number_input("Reparto: desgaste ($/km)", min_value=0.0, step=0.5, value=float(cfg["reparto_desgaste_por_km"]))
                n_rep_tar = gr3.number_input("Tarifa de Envío cobrada ($)", min_value=0.0, step=5.0, value=float(cfg["reparto_tarifa_cobrada"]))

                st.divider()
                st.markdown("**4. Gastos Fijos e Invisibles ($/mes) e Impuestos**")
                fi1, fi2, fi3, fi4 = st.columns(4)
                n_f_limp = fi1.number_input("Limpieza / papel ($/mes)", min_value=0.0, step=50.0, value=float(cfg["fijo_limpieza_papel_mes"]))
                n_f_agua = fi2.number_input("Agua / internet ($/mes)", min_value=0.0, step=50.0, value=float(cfg["fijo_agua_internet_mes"]))
                n_f_renta = fi3.number_input("Renta ($/mes)", min_value=0.0, step=100.0, value=float(cfg["fijo_renta_mes"]))
                n_f_pub = fi4.number_input("Publicidad / Ads ($/mes)", min_value=0.0, step=50.0, value=float(cfg["fijo_publicidad_mes"]))

                fi5, fi6, fi7, fi8 = st.columns(4)
                n_f_mant = fi5.number_input("Mantenimiento ($/mes)", min_value=0.0, step=50.0, value=float(cfg["fijo_mantenimiento_mes"]))
                n_f_dep = fi6.number_input("Depreciación equipo ($/mes)", min_value=0.0, step=50.0, value=float(cfg["fijo_depreciacion_mes"]))
                n_ret_app = fi7.number_input("Retención Imp. Apps (%)", min_value=0.0, max_value=35.0, step=0.5, value=float(cfg["apps_retencion_impuestos_pct"]))
                n_imp_ut = fi8.number_input("Provisión Impuestos (%)", min_value=0.0, max_value=35.0, step=0.5, value=float(cfg["tasa_impuesto_utilidad_pct"]))

                if st.form_submit_button("💾 GUARDAR PARÁMETROS OPERATIVOS", type="primary", use_container_width=True):
                    nuevos_vals = {
                        "gramaje_porcion_g": n_gramaje,
                        "merma_conservadora_pct": n_merma_alt,
                        "roles_mes_estimados": n_roles_mes,
                        "gas_precio_tanque": n_gas_p,
                        "gas_kg_tanque": n_gas_kg,
                        "gas_consumo_kg_hr": n_gas_c,
                        "gas_minutos_horneada": n_gas_m,
                        "gas_roles_por_horneada": n_gas_r,
                        "cfe_recibo_bimestral": n_cfe_rec,
                        "cfe_pct_negocio": n_cfe_pct,
                        "cfe_usar_horno_electrico": 1.0 if n_cfe_elec else 0.0,
                        "cfe_kwh_por_horneada": n_cfe_kwh,
                        "cfe_precio_kwh": n_cfe_pkwh,
                        "gasolina_precio_litro": n_gaso_p,
                        "gasolina_rendimiento_km_l": n_gaso_r,
                        "surtido_vueltas_mes": n_sur_v,
                        "surtido_km_vuelta": n_sur_km,
                        "reparto_km_ida_vuelta": n_rep_km,
                        "reparto_desgaste_por_km": n_rep_des,
                        "reparto_tarifa_cobrada": n_rep_tar,
                        "fijo_limpieza_papel_mes": n_f_limp,
                        "fijo_agua_internet_mes": n_f_agua,
                        "fijo_renta_mes": n_f_renta,
                        "fijo_publicidad_mes": n_f_pub,
                        "fijo_mantenimiento_mes": n_f_mant,
                        "fijo_depreciacion_mes": n_f_dep,
                        "mo_horas_por_lote": n_mo_hrs,
                        "mo_tarifa_hora": n_mo_tar,
                        "mo_incluir_en_precio": 1.0 if n_inc_mo else 0.0,
                        "apps_retencion_impuestos_pct": n_ret_app,
                        "tasa_impuesto_utilidad_pct": n_imp_ut,
                    }
                    filas_cfg_out = [
                        [clave, cat_c, nuevos_vals.get(clave, cfg.get(clave, val_c)), uni_c, desc_c]
                        for clave, cat_c, val_c, uni_c, desc_c in CONFIG_COSTOS_OP_SEED
                    ]
                    reemplazar_hoja_completa(
                        sheet_cfg_op,
                        ["Clave", "Categoria", "Valor", "Unidad", "Descripcion"],
                        filas_cfg_out,
                    )
                    st.cache_data.clear()
                    st.success("✅ Parámetros operativos guardados.")
                    st.rerun()

        st.divider()
        st.markdown("#### 🏷️ Calculadora de Precios por Canal (Mostrador vs. DiDi Food / Uber Eats)")
        st.caption(
            f"Fórmula inversa de Apps: `Precio_App = Precio_Mostrador / (1 - Comision_App%)` "
            f"(con retención estimada de impuestos digitales del **{cfg.get('apps_retencion_impuestos_pct', 10.1):.1f}%**). "
            f"Todos los márgenes mostrados son **Margen de Contribución** (sobre Costo Variable, sin distorsión de gastos fijos)."
        )
        if carta_calc:
            cols_precios = [
                "Sabor", "Costo Variable ($)", "Precio Sugerido ($)",
                "Precio Mostrador ($)", "Margen Contrib. ($)", "Margen Actual (%)",
                "Precio DiDi ($)", "Neto DiDi tras Imp. ($)",
                "Precio Uber ($)", "Neto Uber tras Imp. ($)",
            ]
            st.dataframe(pd.DataFrame(carta_calc)[cols_precios], use_container_width=True, hide_index=True)
