import os
import re
import json
import time
import random
import datetime
import unicodedata
import urllib.parse
import gspread
import pandas as pd
import streamlit as st
from oauth2client.service_account import ServiceAccountCredentials

from config import (
    NOMBRE_SHEET,
    PRODUCTO_BASE,
    PRECIO_PIEZA_DEFAULT,
    DATOS_TRANSFERENCIA,
    EQUIPO_QUERROLLO,
    SABORES_MENU,
    EMPAQUE_POR_ROL,
    INSUMOS_SEED_EXCEL,
    PREPARACIONES_SEED,
    RECETA_BASE_SUBRECETAS_SEED,
    CARTA_SABORES_SEED,
    EMPAQUES_REGLAS_SEED,
    CONFIG_COSTOS_OP_SEED,
)


# ==========================================
#   CONEXIÓN A GOOGLE SHEETS + CACHÉ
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

        try:
            sheet_entregas = doc.worksheet("Entregas")
        except Exception:
            sheet_entregas = doc.add_worksheet(title="Entregas", rows=500, cols=10)
            sheet_entregas.append_row([
                "ID", "Fecha", "Tipo", "Entrega_De", "Recibe_A",
                "Cantidad_Roles", "Detalle_Sabores", "Estado", "Monto_Efectivo", "Notas"
            ])

        try:
            sheet_permisos = doc.worksheet("Permisos")
        except Exception:
            sheet_permisos = doc.add_worksheet(title="Permisos", rows=50, cols=3)
            sheet_permisos.append_row(["Usuario", "Acceso_Cocina", "Actualizado_Por"])
            for u_nom in EQUIPO_QUERROLLO.keys():
                default_acc = "SI" if EQUIPO_QUERROLLO[u_nom]["rol"] in ["admin", "produccion"] else "NO"
                sheet_permisos.append_row([u_nom, default_acc, "Sistema"])

        return doc, sheet_inv, sheet_v, sheet_gas, sheet_deudas, sheet_entregas, sheet_permisos
    except Exception as e:
        st.error(f"❌ Error de conexión a Google Sheets ({NOMBRE_SHEET}): {e}")
        return None, None, None, None, None, None, None


@st.cache_resource(ttl=600)
def obtener_recursos_costeo():
    """Obtiene o auto-crea las 4 pestañas de Fase 1 del Motor de Costeo CFO."""
    doc, _, _, _, _, _, _ = obtener_recursos()
    if not doc:
        return None, None, None, None

    try:
        sheet_recetas = doc.worksheet("Recetas_Base")
    except Exception:
        sheet_recetas = doc.add_worksheet(title="Recetas_Base", rows=200, cols=6)
        filas_r = [["ID", "Producto_Base", "Subreceta", "Ingrediente", "Cantidad", "Unidad"]]
        filas_r.extend([list(r) for r in RECETA_BASE_SUBRECETAS_SEED])
        sheet_recetas.update("A1", filas_r)

    try:
        sheet_carta = doc.worksheet("Carta_Sabores")
    except Exception:
        sheet_carta = doc.add_worksheet(title="Carta_Sabores", rows=100, cols=10)
        filas_c = [[
            "Sabor", "Activo", "Tipo_Menu", "Usa_Frosting_Base", "Toppings_JSON",
            "Merma_Topping_Pct", "Precio_Mostrador", "Margen_Meta_Pct",
            "Comision_DiDi_Pct", "Comision_Uber_Pct"
        ]]
        filas_c.extend([list(c) for c in CARTA_SABORES_SEED])
        sheet_carta.update("A1", filas_c)

    try:
        sheet_empaques = doc.worksheet("Empaques_Reglas")
    except Exception:
        sheet_empaques = doc.add_worksheet(title="Empaques_Reglas", rows=50, cols=5)
        filas_e = [["Tipo_Empaque", "Descripcion", "Roles_Por_Empaque", "Activo", "Insumos_JSON"]]
        filas_e.extend([list(e) for e in EMPAQUES_REGLAS_SEED])
        sheet_empaques.update("A1", filas_e)

    try:
        sheet_cfg_op = doc.worksheet("Config_Costos_Op")
    except Exception:
        sheet_cfg_op = doc.add_worksheet(title="Config_Costos_Op", rows=100, cols=5)
        filas_o = [["Clave", "Categoria", "Valor", "Unidad", "Descripcion"]]
        filas_o.extend([list(o) for o in CONFIG_COSTOS_OP_SEED])
        sheet_cfg_op.update("A1", filas_o)

    return sheet_recetas, sheet_carta, sheet_empaques, sheet_cfg_op


@st.cache_data(ttl=60)
def obtener_df_costeo(hoja):
    sheet_recetas, sheet_carta, sheet_empaques, sheet_cfg_op = obtener_recursos_costeo()
    mapa = {
        "Recetas_Base": sheet_recetas,
        "Carta_Sabores": sheet_carta,
        "Empaques_Reglas": sheet_empaques,
        "Config_Costos_Op": sheet_cfg_op,
    }
    sheet = mapa.get(hoja)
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


@st.cache_resource(ttl=600)
def obtener_sheet_preparaciones():
    """Obtiene o auto-crea la hoja Preparaciones (sub-recetas de toppings como Pistache Dubai)."""
    doc, _, _, _, _, _, _ = obtener_recursos()
    if not doc:
        return None
    try:
        sheet_prep = doc.worksheet("Preparaciones")
    except Exception:
        sheet_prep = doc.add_worksheet(title="Preparaciones", rows=200, cols=5)
        filas_p = [["Preparacion", "Rendimiento_g", "Ingrediente", "Cantidad", "Unidad"]]
        filas_p.extend([list(p) for p in PREPARACIONES_SEED])
        sheet_prep.update("A1", filas_p)
    return sheet_prep


@st.cache_data(ttl=60)
def obtener_df_preparaciones():
    sheet_prep = obtener_sheet_preparaciones()
    if sheet_prep:
        try:
            valores = sheet_prep.get_all_values()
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


@st.cache_data(ttl=60)
def obtener_carta_dinamica():
    """
    Lee los sabores activos, todos los sabores registrados y su precio mostrador real
    directamente desde Carta_Sabores en Google Sheets.
    Si un sabor de temporada se activa o crea, aparece de inmediato en POS, Cocina y Entregas.
    """
    df_carta = obtener_df_costeo("Carta_Sabores")
    activos = []
    todos = []
    precios = {}
    tipos = {}

    if not df_carta.empty and "Sabor" in df_carta.columns:
        for _, r in df_carta.iterrows():
            sabor = str(r.get("Sabor", "")).strip()
            if not sabor:
                continue
            es_act = str(r.get("Activo", "SI")).strip().upper() == "SI"
            tipo_m = str(r.get("Tipo_Menu", "Base")).strip() or "Base"
            try:
                precio = float(str(r.get("Precio_Mostrador", PRECIO_PIEZA_DEFAULT)).replace("$", "").replace(",", "").strip() or PRECIO_PIEZA_DEFAULT)
            except Exception:
                precio = PRECIO_PIEZA_DEFAULT
            if sabor not in todos:
                todos.append(sabor)
            if es_act and sabor not in activos:
                activos.append(sabor)
            precios[sabor] = precio
            tipos[sabor] = tipo_m

    if not activos:
        activos = list(SABORES_MENU)
    for s in SABORES_MENU:
        if s not in todos:
            todos.append(s)
        if s not in precios:
            precios[s] = PRECIO_PIEZA_DEFAULT
        if s not in tipos:
            tipos[s] = "Base"

    return {
        "activos": activos,
        "todos": todos,
        "precios": precios,
        "tipos": tipos,
    }


@st.cache_resource(ttl=600)
def obtener_recursos_fase2():
    """Obtiene o auto-crea las hojas Activos_Fijos y Movimientos_Caja para Fase 2."""
    doc, _, _, _, _, _, _ = obtener_recursos()
    if not doc:
        return None, None

    try:
        sheet_activos = doc.worksheet("Activos_Fijos")
    except Exception:
        sheet_activos = doc.add_worksheet(title="Activos_Fijos", rows=200, cols=8)
        sheet_activos.update("A1", [[
            "ID_Activo", "Nombre", "Categoria", "Fecha_Compra",
            "Costo_Adquisicion", "Vida_Util_Meses", "Valor_Rescate", "Estado"
        ]])

    try:
        sheet_mov_caja = doc.worksheet("Movimientos_Caja")
    except Exception:
        sheet_mov_caja = doc.add_worksheet(title="Movimientos_Caja", rows=500, cols=9)
        sheet_mov_caja.update("A1", [[
            "ID", "Fecha", "Tipo_Flujo", "Concepto",
            "Cuenta_Origen", "Cuenta_Destino", "Monto", "Referencia", "Usuario"
        ]])

    return sheet_activos, sheet_mov_caja


@st.cache_data(ttl=60)
def obtener_df_fase2(hoja):
    sheet_activos, sheet_mov_caja = obtener_recursos_fase2()
    sheet = sheet_activos if hoja == "Activos_Fijos" else sheet_mov_caja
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


COLUMNAS_INV_EXTENDIDAS = [
    "Producto", "Cantidad Actual", "Unidad", "Categoria",
    "Proveedor", "Unidad_Compra", "Precio_Presentacion",
    "Contenido_Presentacion", "Costo_Unitario_Real", "Peso_Equiv_g",
    "Stock_Minimo_Alerta", "Es_Critico", "Ultima_Actualizacion",
]


def asegurar_columnas_inventario(sheet_inv):
    """Extiende las columnas E-M de la hoja Inventario sin alterar los datos existentes en A-D."""
    if not sheet_inv:
        return False
    if sheet_inv.col_count < len(COLUMNAS_INV_EXTENDIDAS):
        ejecutar_con_reintento(sheet_inv.resize, cols=len(COLUMNAS_INV_EXTENDIDAS))
    fila1 = ejecutar_con_reintento(sheet_inv.row_values, 1)
    if len(fila1) < len(COLUMNAS_INV_EXTENDIDAS) or str(fila1[4] if len(fila1) > 4 else "").strip() == "":
        headers_nuevos = COLUMNAS_INV_EXTENDIDAS[4:]
        ejecutar_con_reintento(sheet_inv.update, "E1:M1", [headers_nuevos])
    return True


def sincronizar_semillas_insumos_excel(sheet_inv, sobrescribir_precios=False):
    """
    Carga/sincroniza los insumos del Excel (Costeo de QUE ROLLO_LISTO) en la hoja Inventario.
    Respeta SIEMPRE tu Cantidad Actual (columna B) y solo llena metadatos/precios en E-M
    (o agrega filas nuevas con stock 0 si el insumo aún no existe).
    """
    if not sheet_inv:
        return 0, 0
    asegurar_columnas_inventario(sheet_inv)
    valores = ejecutar_con_reintento(sheet_inv.get_all_values)
    hoy_txt = datetime.datetime.now().strftime("%Y-%m-%d")

    mapa_filas = {}
    for idx_r, fila in enumerate(valores[1:], start=2):
        if fila and str(fila[0]).strip():
            mapa_filas[normalizar_texto(fila[0])] = (idx_r, fila)

    actualizados = 0
    nuevas_filas = []

    for item in INSUMOS_SEED_EXCEL:
        clave = normalizar_texto(item["Producto"])
        precio = float(item["Precio_Presentacion"])
        cont = float(item["Contenido_Presentacion"])
        costo_u = round(precio / cont, 6) if cont > 0 else 0.0

        meta_em = [
            item["Proveedor"],
            item["Unidad_Compra"],
            round(precio, 2),
            round(cont, 2),
            costo_u,
            round(float(item["Peso_Equiv_g"]), 2),
            round(float(item["Stock_Minimo_Alerta"]), 2),
            item["Es_Critico"],
            hoy_txt,
        ]

        if clave in mapa_filas:
            row_idx, fila_exist = mapa_filas[clave]
            precio_exist = str(fila_exist[6]).strip() if len(fila_exist) > 6 else ""
            if sobrescribir_precios or not precio_exist or precio_exist in ("0", "0.0", ""):
                ejecutar_con_reintento(sheet_inv.update, f"E{row_idx}:M{row_idx}", [meta_em])
                actualizados += 1
        else:
            nuevas_filas.append([
                item["Producto"], 0.0, item["Unidad"], item["Categoria"], *meta_em
            ])

    if nuevas_filas:
        ejecutar_con_reintento(sheet_inv.append_rows, nuevas_filas)

    return actualizados, len(nuevas_filas)


def guardar_insumo_catalogo(
    sheet_inv, producto, unidad, categoria, proveedor, unidad_compra,
    precio_pres, contenido_pres, peso_equiv_g, stock_min, es_critico
):
    """Guarda o actualiza un insumo en el Catálogo Maestro conservando su Cantidad Actual."""
    if not sheet_inv or not str(producto).strip():
        return
    asegurar_columnas_inventario(sheet_inv)
    nombre_clean = str(producto).strip()
    costo_u = round(float(precio_pres) / float(contenido_pres), 6) if float(contenido_pres) > 0 else 0.0
    hoy_txt = datetime.datetime.now().strftime("%Y-%m-%d")

    valores = ejecutar_con_reintento(sheet_inv.get_all_values)
    objetivo = normalizar_texto(nombre_clean)
    for idx_r, fila in enumerate(valores[1:], start=2):
        if fila and normalizar_texto(fila[0]) == objetivo:
            stock_act = fila[1] if len(fila) > 1 and str(fila[1]).strip() != "" else 0.0
            try:
                stock_act_val = float(str(stock_act).replace(",", "").strip())
            except Exception:
                stock_act_val = 0.0
            fila_nueva = [
                nombre_clean, stock_act_val, unidad, categoria,
                proveedor, unidad_compra, round(float(precio_pres), 2),
                round(float(contenido_pres), 2), costo_u,
                round(float(peso_equiv_g), 2), round(float(stock_min), 2),
                "SI" if es_critico else "NO", hoy_txt,
            ]
            ejecutar_con_reintento(sheet_inv.update, f"A{idx_r}:M{idx_r}", [fila_nueva])
            return

    fila_nueva = [
        nombre_clean, 0.0, unidad, categoria,
        proveedor, unidad_compra, round(float(precio_pres), 2),
        round(float(contenido_pres), 2), costo_u,
        round(float(peso_equiv_g), 2), round(float(stock_min), 2),
        "SI" if es_critico else "NO", hoy_txt,
    ]
    ejecutar_con_reintento(sheet_inv.append_row, fila_nueva)


def reemplazar_hoja_completa(sheet, headers, filas):
    """Reescribe de forma limpia y en 1 sola operación una hoja de configuración/recetas."""
    if not sheet:
        return
    if sheet.col_count < len(headers):
        ejecutar_con_reintento(sheet.resize, cols=len(headers))
    ejecutar_con_reintento(sheet.clear)
    datos = [headers] + filas
    ejecutar_con_reintento(sheet.update, "A1", datos)


COLUMNAS_VENTAS_EXT = [
    "Folio", "Semana", "Fecha", "Cliente", "Cantidad", "Total", "Promedio",
    "Stock_Restante", "Metodo_Pago", "Pago_Con", "Estado", "Producto",
    "Vendedor", "Ref_Transfer", "Lugar_Entrega",
    "Canal", "Descuento", "Comision_Canal", "Ingreso_Envio",
    "Empaque_Usado", "COGS_Real", "Cuenta_Destino", "Detalle_Items_JSON",
]

COLUMNAS_GASTOS_EXT = [
    "Fecha", "Producto", "Costo Total", "Cantidad", "Categoria",
    "Tipo_Contable", "Subcategoria_OPEX", "Cuenta_Pago",
    "Proveedor", "Usuario", "Comprobante_Nota", "Costo_Merma_Real",
]

COLUMNAS_DEUDAS_EXT = [
    "Acreedor", "Monto Original", "Abonos Pagados", "Saldo Pendiente",
    "Tipo_Pasivo", "Plazo", "Fecha_Inicio", "Notas",
]


def _asegurar_columnas_hoja(sheet, columnas, start_col_idx, start_letter, end_letter, flag_key):
    """Extiende encabezados hacia la derecha una sola vez por sesión sin tocar historial."""
    if not sheet or st.session_state.get(flag_key):
        return
    try:
        if sheet.col_count < len(columnas):
            ejecutar_con_reintento(sheet.resize, cols=len(columnas))
        fila1 = ejecutar_con_reintento(sheet.row_values, 1)
        if len(fila1) < len(columnas) or str(fila1[start_col_idx] if len(fila1) > start_col_idx else "").strip() == "":
            ejecutar_con_reintento(sheet.update, f"{start_letter}1:{end_letter}1", [columnas[start_col_idx:]])
        st.session_state[flag_key] = True
    except Exception:
        pass


def asegurar_columnas_ventas(sheet_v):
    _asegurar_columnas_hoja(sheet_v, COLUMNAS_VENTAS_EXT, 14, "O", "W", "_cols_ventas_ok")


def asegurar_columnas_gastos(sheet_gas):
    _asegurar_columnas_hoja(sheet_gas, COLUMNAS_GASTOS_EXT, 5, "F", "L", "_cols_gastos_ok")


def asegurar_columnas_deudas(sheet_deudas):
    _asegurar_columnas_hoja(sheet_deudas, COLUMNAS_DEUDAS_EXT, 4, "E", "H", "_cols_deudas_ok")


def descontar_empaque_regla(sheet_inv, df_empaques, tipo_empaque, cantidad_empaques=1):
    """
    Descuenta del almacén los insumos definidos para un tipo de empaque (ej. Caja_4 o Caja_6)
    de forma no estricta (nunca bloquea la venta si no hay stock registrado).
    """
    if not sheet_inv or df_empaques is None or df_empaques.empty or cantidad_empaques <= 0:
        return []
    df_inv = obtener_df("Inventario")
    col_prod = buscar_columna(df_inv, ["Producto"])
    col_cant = buscar_columna(df_inv, ["Cantidad Actual", "Cantidad"])
    if df_inv.empty or not col_prod or not col_cant:
        return []

    fila_regla = df_empaques[df_empaques["Tipo_Empaque"].astype(str).str.strip().apply(normalizar_texto) == normalizar_texto(tipo_empaque)]
    if fila_regla.empty:
        return []

    try:
        insumos_lista = json.loads(str(fila_regla.iloc[0].get("Insumos_JSON", "[]") or "[]"))
    except Exception:
        insumos_lista = []

    resumen = []
    for it in insumos_lista:
        nom_i = str(it.get("insumo", "")).strip()
        q_i = float(it.get("cantidad", 0.0) or 0.0) * float(cantidad_empaques)
        if not nom_i or q_i <= 0:
            continue
        fila_inv = df_inv[df_inv[col_prod].astype(str).apply(normalizar_texto) == normalizar_texto(nom_i)]
        if fila_inv.empty:
            continue
        nombre_exacto = str(fila_inv[col_prod].iloc[0]).strip()
        try:
            stock_act = float(str(fila_inv[col_cant].iloc[0]).replace(",", "").strip() or 0)
        except Exception:
            stock_act = 0.0
        if stock_act > 0:
            a_desc = min(stock_act, q_i)
            ajustar_stock_hoja(sheet_inv, nombre_exacto, -a_desc, unidad="pz", categoria="Desechables")
            resumen.append(f"{nombre_exacto}: -{a_desc:g}")
    return resumen


def actualizar_costo_compra_insumo(sheet_inv, producto, costo_total, cantidad_comprada, proveedor=""):
    """Actualiza el precio de presentación, costo unitario y fecha en Inventario al registrar una compra."""
    if not sheet_inv or not producto or costo_total <= 0 or cantidad_comprada <= 0:
        return
    try:
        asegurar_columnas_inventario(sheet_inv)
        valores = ejecutar_con_reintento(sheet_inv.get_all_values)
        objetivo = normalizar_texto(producto)
        costo_u = round(float(costo_total) / float(cantidad_comprada), 6)
        hoy_txt = datetime.datetime.now().strftime("%Y-%m-%d")
        for idx_r, fila in enumerate(valores[1:], start=2):
            if fila and normalizar_texto(fila[0]) == objetivo:
                if proveedor and proveedor.strip():
                    ejecutar_con_reintento(sheet_inv.update_cell, idx_r, 5, proveedor.strip())
                ejecutar_con_reintento(sheet_inv.update_cell, idx_r, 7, round(float(costo_total), 2))
                ejecutar_con_reintento(sheet_inv.update_cell, idx_r, 8, round(float(cantidad_comprada), 2))
                ejecutar_con_reintento(sheet_inv.update_cell, idx_r, 9, costo_u)
                ejecutar_con_reintento(sheet_inv.update_cell, idx_r, 13, hoy_txt)
                return
    except Exception:
        pass


@st.cache_data(ttl=60)
def obtener_stock_base():
    """Stock físico total actual en Bodega Central (suma de todos los sabores sin asignar)."""
    sabores_map = obtener_stock_bodega_sabores()
    return sum(sabores_map.values())


@st.cache_data(ttl=60)
def obtener_stock_bodega_sabores():
    """Devuelve {sabor: cantidad} en Bodega Central para todos los sabores dinámicos."""
    df_inv = obtener_df("Inventario")
    sabores_todos = obtener_carta_dinamica()["todos"]
    resultado = {s: 0 for s in sabores_todos}
    if df_inv.empty:
        return resultado
    col_prod = buscar_columna(df_inv, ["Producto"])
    col_cant = buscar_columna(df_inv, ["Cantidad Actual", "Cantidad"])
    if not col_prod or not col_cant:
        return resultado

    mapa_norm = {normalizar_texto(s): s for s in sabores_todos}
    for _, fila in df_inv.iterrows():
        prod_norm = normalizar_texto(fila[col_prod])
        if prod_norm in mapa_norm:
            try:
                val = int(float(str(fila[col_cant]).replace(",", "").strip() or 0))
            except Exception:
                val = 0
            resultado[mapa_norm[prod_norm]] = max(0, val)
    return resultado


def ajustar_stock_sabores_lote(sheet_inv, deltas_por_sabor):
    """Ajusta en Google Sheets solo los sabores cuyo delta sea distinto de 0."""
    if not sheet_inv or not deltas_por_sabor:
        return
    for sabor, delta in deltas_por_sabor.items():
        if delta and int(delta) != 0:
            ajustar_stock_hoja(
                sheet_inv,
                sabor,
                int(delta),
                unidad="pza",
                categoria="Producto Terminado",
            )


def _buscar_fila_empaque(df_inv, col_prod, item_cfg):
    """Busca un desechable/etiqueta por nombre exacto o palabra clave (ej. 'domo', 'etiqueta')."""
    if df_inv.empty or not col_prod:
        return None
    objetivo_norm = normalizar_texto(item_cfg["nombre"])
    keywords = [normalizar_texto(k) for k in item_cfg.get("keywords", [])]

    for _, fila in df_inv.iterrows():
        if normalizar_texto(fila[col_prod]) == objetivo_norm:
            return str(fila[col_prod]).strip()
    for _, fila in df_inv.iterrows():
        p_norm = normalizar_texto(fila[col_prod])
        if any(k in p_norm for k in keywords):
            return str(fila[col_prod]).strip()
    return None


@st.cache_data(ttl=60)
def obtener_stock_desechables_empaque():
    """Devuelve lista con el stock actual en almacén de domos y etiquetas."""
    df_inv = obtener_df("Inventario")
    col_prod = buscar_columna(df_inv, ["Producto"])
    col_cant = buscar_columna(df_inv, ["Cantidad Actual", "Cantidad"])
    resultados = []

    for item in EMPAQUE_POR_ROL:
        nombre_en_hoja = _buscar_fila_empaque(df_inv, col_prod, item)
        cant_actual = 0
        if nombre_en_hoja and col_cant:
            fila_m = df_inv[df_inv[col_prod].astype(str).str.strip() == nombre_en_hoja]
            if not fila_m.empty:
                try:
                    cant_actual = max(0, int(float(str(fila_m[col_cant].iloc[0]).replace(",", "").strip() or 0)))
                except Exception:
                    cant_actual = 0
        resultados.append({
            "nombre_default": item["nombre"],
            "nombre_hoja": nombre_en_hoja or item["nombre"],
            "existe": nombre_en_hoja is not None,
            "stock": cant_actual,
            "por_rol": item.get("por_rol", 1),
        })
    return resultados


def descontar_empaque_por_roles(sheet_inv, cantidad_roles):
    """
    Descuenta domos y etiquetas por cada rol producido de forma NO estricta:
    - Si no existe en almacén o está en 0, NO bloquea ni marca error.
    - Si hay stock, descuenta hasta donde alcance (sin quedar en negativo).
    """
    if not sheet_inv or cantidad_roles <= 0:
        return []

    df_inv = obtener_df("Inventario")
    col_prod = buscar_columna(df_inv, ["Producto"])
    col_cant = buscar_columna(df_inv, ["Cantidad Actual", "Cantidad"])
    if df_inv.empty or not col_prod or not col_cant:
        return []

    resumen_desc = []
    for item in EMPAQUE_POR_ROL:
        nombre_en_hoja = _buscar_fila_empaque(df_inv, col_prod, item)
        if not nombre_en_hoja:
            continue
        fila_m = df_inv[df_inv[col_prod].astype(str).str.strip() == nombre_en_hoja]
        if fila_m.empty:
            continue
        try:
            stock_actual = int(float(str(fila_m[col_cant].iloc[0]).replace(",", "").strip() or 0))
        except Exception:
            stock_actual = 0

        if stock_actual > 0:
            necesario = int(cantidad_roles) * int(item.get("por_rol", 1))
            a_descontar = min(stock_actual, necesario)
            if a_descontar > 0:
                ajustar_stock_hoja(sheet_inv, nombre_en_hoja, -a_descontar, unidad="pza", categoria="Desechables")
                resumen_desc.append(f"{nombre_en_hoja}: -{a_descontar}")
    return resumen_desc


@st.cache_data(ttl=60)
def obtener_ventas_historial():
    _, _, sheet_v, _, _, _, _ = obtener_recursos()
    if sheet_v:
        try:
            return sheet_v.get_all_values()
        except Exception:
            return []
    return []


@st.cache_data(ttl=60)
def obtener_df(hoja):
    _, sheet_inv, sheet_v, sheet_gas, sheet_deudas, sheet_entregas, sheet_permisos = obtener_recursos()
    hojas_dict = {
        "Inventario": sheet_inv,
        "Ventas": sheet_v,
        "Gastos": sheet_gas,
        "Deudas": sheet_deudas,
        "Entregas": sheet_entregas,
        "Permisos": sheet_permisos,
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


def tiene_acceso_cocina(usuario):
    if usuario in ["Juan Ángel (Admin)", "Nelly Alba (Producción)"]:
        return True
    df_perm = obtener_df("Permisos")
    if not df_perm.empty and "Usuario" in df_perm.columns and "Acceso_Cocina" in df_perm.columns:
        fila = df_perm[df_perm["Usuario"].astype(str).str.strip() == usuario]
        if not fila.empty:
            return str(fila["Acceso_Cocina"].iloc[0]).strip().upper() == "SI"
    return False


def normalizar_texto(texto):
    s = str(texto).strip().lower()
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return s


def normalizar_folio(valor):
    s = str(valor).strip().lstrip("'").lstrip("#").strip()
    if "e+" in s.lower() or "e-" in s.lower():
        try:
            s = str(int(float(s)))
        except Exception:
            pass
    elif s.endswith(".0"):
        s = s[:-2]
    return s


def parsear_fecha_segura(texto_fecha):
    if not texto_fecha:
        return None
    parte = str(texto_fecha).strip().split(" ")[0]
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d", "%m/%d/%Y"):
        try:
            return datetime.datetime.strptime(parte, fmt).date()
        except Exception:
            pass
    return None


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


def generar_codigo_transferencia():
    """Genera un concepto corto y compatible con todos los bancos en México (ej. 'roles 482')."""
    return f"roles {random.randint(100, 999)}"


def ejecutar_con_reintento(func, *args, max_intentos=3, **kwargs):
    """Protege llamadas a Google Sheets contra errores temporales o límites de cuota (429)."""
    ultimo_error = None
    for intento in range(max_intentos):
        try:
            return func(*args, **kwargs)
        except Exception as e:
            ultimo_error = e
            if intento < max_intentos - 1:
                time.sleep(0.8 * (intento + 1))
    raise ultimo_error


def ajustar_stock_hoja(sheet_inv, producto, delta, unidad="g", categoria="Insumos", permitir_negativo=False):
    if not sheet_inv:
        return 0.0
    try:
        celda = ejecutar_con_reintento(sheet_inv.find, producto)
        actual_raw = ejecutar_con_reintento(sheet_inv.cell, celda.row, 2).value
        actual = float(str(actual_raw).replace(",", "").strip()) if actual_raw is not None and str(actual_raw).strip() != "" else 0.0
        nuevo = actual + float(delta)
        if not permitir_negativo and nuevo < 0:
            nuevo = 0.0
        ejecutar_con_reintento(sheet_inv.update_cell, celda.row, 2, round(nuevo, 2))
        return round(nuevo, 2)
    except Exception:
        inicial = float(delta) if permitir_negativo else max(0.0, float(delta))
        ejecutar_con_reintento(sheet_inv.append_row, [producto, round(inicial, 2), unidad, categoria])
        return round(inicial, 2)


def parsear_sabores_texto(texto_sabores):
    """
    Extrae {sabor: cantidad} desde textos como '2 Clásico, 3 Nutella Queso de Bola'
    o '2x Rol Clásico + 1x Promo (Rol Oreo + Café Vainilla)'.
    Ordena por longitud descendente para que nombres largos nunca se confundan con cortos.
    """
    sabores_todos = obtener_carta_dinamica()["todos"]
    conteo = {s: 0 for s in sabores_todos}
    if not texto_sabores or not str(texto_sabores).strip():
        return conteo

    sabores_ordenados = sorted(sabores_todos, key=lambda x: len(normalizar_texto(x)), reverse=True)
    partes = re.split(r",|\s*\+\s*(?=\d)", str(texto_sabores))

    for parte in partes:
        p = parte.strip()
        if not p:
            continue
        m = re.search(r"(\d+)", p)
        if not m:
            continue
        qty = int(m.group(1))
        if qty <= 0:
            continue
        p_norm = normalizar_texto(p)
        for s in sabores_ordenados:
            s_norm = normalizar_texto(s)
            s_corto = s_norm.replace("rol ", "", 1).strip()
            if s_norm in p_norm or (s_corto and s_corto in p_norm):
                conteo[s] += qty
                break
    return conteo


def registrar_ledger(
    sheet_gas, producto, costo_total, cantidad, categoria,
    tipo_contable="OPERATIVO_CERO", subcategoria_opex="",
    cuenta_pago="Caja_Chica", proveedor="", usuario="",
    comprobante_nota="", costo_merma_real=0.0
):
    if not sheet_gas:
        return
    asegurar_columnas_gastos(sheet_gas)
    fecha_hora = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ejecutar_con_reintento(
        sheet_gas.append_row,
        [
            fecha_hora,
            producto,
            round(float(costo_total), 2),
            round(float(cantidad), 2),
            categoria,
            tipo_contable,
            subcategoria_opex,
            cuenta_pago,
            proveedor,
            usuario,
            comprobante_nota,
            round(float(costo_merma_real), 2),
        ],
    )


def registrar_movimiento_caja(
    sheet_mov_caja, tipo_flujo, concepto, cuenta_origen,
    cuenta_destino, monto, referencia="", usuario=""
):
    if not sheet_mov_caja:
        return
    ahora = datetime.datetime.now()
    id_mov = ahora.strftime("%Y%m%d%H%M%S")
    fecha_txt = ahora.strftime("%Y-%m-%d %H:%M:%S")
    ejecutar_con_reintento(
        sheet_mov_caja.append_row,
        [
            f"'{id_mov}",
            fecha_txt,
            tipo_flujo,
            concepto,
            cuenta_origen,
            cuenta_destino,
            round(float(monto), 2),
            referencia,
            usuario,
        ],
    )


def registrar_activo_fijo(sheet_activos, nombre, categoria, fecha_compra, costo_adq, vida_util_meses, valor_rescate=0.0):
    if not sheet_activos:
        return
    id_act = "AF-" + datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    ejecutar_con_reintento(
        sheet_activos.append_row,
        [
            id_act,
            nombre.strip(),
            categoria,
            str(fecha_compra),
            round(float(costo_adq), 2),
            int(max(1, vida_util_meses)),
            round(float(valor_rescate), 2),
            "ACTIVO",
        ],
    )


def registrar_pasivo_deuda(sheet_deudas, acreedor, monto_original, tipo_pasivo="Proveedor", plazo="CORTO", notas=""):
    if not sheet_deudas:
        return
    asegurar_columnas_deudas(sheet_deudas)
    hoy_txt = datetime.date.today().strftime("%Y-%m-%d")
    ejecutar_con_reintento(
        sheet_deudas.append_row,
        [
            acreedor.strip(),
            round(float(monto_original), 2),
            0.0,
            round(float(monto_original), 2),
            tipo_pasivo,
            plazo,
            hoy_txt,
            notas.strip(),
        ],
    )


def calcular_saldos_tesoreria(df_v, df_g, df_mov_caja, df_deudas, cfg):
    """
    Calcula en tiempo real el saldo disponible en:
    - Caja_Chica, Banco (Mercado Pago), Saldo_Por_Liberar (Apps/Terminal),
    - Cuentas_Por_Cobrar (Apartados), Cuentas_Por_Pagar (Pasivos en Deudas).
    """
    saldos = {
        "Caja_Chica": float(cfg.get("saldo_inicial_caja", 0.0)),
        "Banco": float(cfg.get("saldo_inicial_banco", 0.0)),
        "Saldo_Por_Liberar": 0.0,
        "Cuentas_Por_Cobrar": 0.0,
        "Cuentas_Por_Pagar": 0.0,
        "Aportaciones_Capital": float(cfg.get("capital_inicial_aportado", 0.0)),
        "Retiros_Capital": 0.0,
    }

    # 1. Entradas por Ventas
    if df_v is not None and not df_v.empty:
        col_est = buscar_columna(df_v, ["Estado"])
        col_tot = buscar_columna(df_v, ["Total"])
        col_com = buscar_columna(df_v, ["Comision_Canal"])
        col_cta = buscar_columna(df_v, ["Cuenta_Destino"])
        col_mp = None
        for c in df_v.columns:
            nc = normalizar_texto(c)
            if "pago" in nc and "con" not in nc:
                col_mp = c
                break

        for _, r in df_v.iterrows():
            est = normalizar_texto(r.get(col_est, "activa")) if col_est else "activa"
            if est == "cancelado":
                continue
            try:
                tot = float(str(r.get(col_tot, 0)).replace("$", "").replace(",", "").strip() or 0)
            except Exception:
                tot = 0.0
            try:
                com = float(str(r.get(col_com, 0)).replace("$", "").replace(",", "").strip() or 0) if col_com else 0.0
            except Exception:
                com = 0.0

            if est == "apartado":
                saldos["Cuentas_Por_Cobrar"] += tot
                continue

            neto = max(0.0, tot - com)
            cta = str(r.get(col_cta, "")).strip() if col_cta else ""
            if not cta:
                mp_txt = normalizar_texto(r.get(col_mp, "efectivo")) if col_mp else "efectivo"
                if "transfer" in mp_txt:
                    cta = "Banco"
                elif "tarjeta" in mp_txt or "didi" in mp_txt or "uber" in mp_txt:
                    cta = "Saldo_Por_Liberar"
                else:
                    cta = "Caja_Chica"

            if cta in ("Caja_Chica", "Banco", "Saldo_Por_Liberar"):
                saldos[cta] += neto

    # 2. Salidas por Gastos, Compras, Equipos y Pagos de Deuda
    if df_g is not None and not df_g.empty:
        col_cos = buscar_columna(df_g, ["Costo Total", "Costo"])
        col_cta_p = buscar_columna(df_g, ["Cuenta_Pago"])
        col_tc = buscar_columna(df_g, ["Tipo_Contable"])

        for _, r in df_g.iterrows():
            try:
                costo = float(str(r.get(col_cos, 0)).replace("$", "").replace(",", "").strip() or 0) if col_cos else 0.0
            except Exception:
                costo = 0.0
            if costo <= 0:
                continue
            tc = str(r.get(col_tc, "")).strip().upper() if col_tc else ""
            if tc in ("APORTACION_CAPITAL", "RETIRO_CAPITAL"):
                # Estos flujos se contabilizan en Movimientos_Caja para evitar doble conteo
                continue
            cta_p = str(r.get(col_cta_p, "Caja_Chica")).strip() if col_cta_p else "Caja_Chica"
            if not cta_p:
                cta_p = "Caja_Chica"
            if cta_p in ("Caja_Chica", "Banco"):
                saldos[cta_p] -= costo

    # 3. Movimientos de Caja (Traspasos, Liberaciones de Apps/Terminal, Aportaciones y Retiros)
    if df_mov_caja is not None and not df_mov_caja.empty:
        for _, r in df_mov_caja.iterrows():
            tipo_f = str(r.get("Tipo_Flujo", "")).strip().upper()
            orig = str(r.get("Cuenta_Origen", "")).strip()
            dest = str(r.get("Cuenta_Destino", "")).strip()
            try:
                monto = float(str(r.get("Monto", 0)).replace("$", "").replace(",", "").strip() or 0)
            except Exception:
                monto = 0.0
            if monto <= 0:
                continue

            if orig in ("Caja_Chica", "Banco", "Saldo_Por_Liberar"):
                saldos[orig] -= monto
            if dest in ("Caja_Chica", "Banco", "Saldo_Por_Liberar"):
                saldos[dest] += monto

            if tipo_f == "APORTACION_CAPITAL":
                saldos["Aportaciones_Capital"] += monto
            elif tipo_f == "RETIRO_CAPITAL":
                saldos["Retiros_Capital"] += monto

    # 4. Cuentas por Pagar (Pasivos multilínea en Deudas)
    if df_deudas is not None and not df_deudas.empty:
        col_sa = buscar_columna(df_deudas, ["Saldo Pendiente"])
        if col_sa:
            saldos["Cuentas_Por_Pagar"] = float(limpiar_numero_serie(df_deudas[col_sa]).sum())

    return {k: round(v, 2) for k, v in saldos.items()}


def registrar_entrega_custodia(
    sheet_entregas, tipo, entrega_de, recibe_a, cant_roles,
    detalle_sabores, estado="PENDIENTE", monto_efectivo=0.0, notas=""
):
    if not sheet_entregas:
        return
    ahora = datetime.datetime.now()
    id_mov = ahora.strftime("%Y%m%d%H%M%S")
    fecha_txt = ahora.strftime("%d/%m/%Y %H:%M:%S")
    ejecutar_con_reintento(
        sheet_entregas.append_row,
        [
            f"'{id_mov}",
            fecha_txt,
            tipo,
            entrega_de,
            recibe_a,
            int(cant_roles),
            detalle_sabores,
            estado,
            round(float(monto_efectivo), 2),
            notas,
        ],
    )


def calcular_custodia_equipo(df_entregas):
    sabores_todos = obtener_carta_dinamica()["todos"]
    resumen = {
        u: {
            "recibidos": 0,
            "pendientes_aceptar": 0,
            "vendidos": 0,
            "devueltos": 0,
            "merma_ruta": 0,
            "cortesias": 0,
            "en_mano": 0,
            "efectivo_ventas": 0.0,
            "efectivo_entregado": 0.0,
            "efectivo_pendiente": 0.0,
            "sabores_en_mano": {s: 0 for s in sabores_todos},
            "sabores_pendientes": {s: 0 for s in sabores_todos},
        }
        for u in EQUIPO_QUERROLLO.keys()
    }
    if df_entregas.empty:
        return resumen

    for _, r in df_entregas.iterrows():
        tipo = str(r.get("Tipo", "")).strip().upper()
        de_u = str(r.get("Entrega_De", "")).strip()
        a_u = str(r.get("Recibe_A", "")).strip()
        est = str(r.get("Estado", "")).strip().upper()
        det_sab = str(r.get("Detalle_Sabores", "")).strip()
        sab_mov = parsear_sabores_texto(det_sab)
        try:
            cant = int(float(str(r.get("Cantidad_Roles", 0)).replace(",", "") or 0))
        except Exception:
            cant = 0
        try:
            monto = float(str(r.get("Monto_Efectivo", 0)).replace("$", "").replace(",", "") or 0)
        except Exception:
            monto = 0.0

        if tipo == "SALIDA_COCINA" and a_u in resumen:
            if est in ["PENDIENTE", "DISCREPANCIA"]:
                resumen[a_u]["pendientes_aceptar"] += cant
                for s, c_s in sab_mov.items():
                    resumen[a_u]["sabores_pendientes"][s] += c_s
            elif est == "CONFIRMADA":
                resumen[a_u]["recibidos"] += cant
                for s, c_s in sab_mov.items():
                    resumen[a_u]["sabores_en_mano"][s] += c_s
        elif tipo == "VENTA_VENDEDOR" and de_u in resumen and est != "CANCELADA":
            resumen[de_u]["vendidos"] += cant
            resumen[de_u]["efectivo_ventas"] += monto
            for s, c_s in sab_mov.items():
                resumen[de_u]["sabores_en_mano"][s] -= c_s
        elif tipo == "DEVOLUCION_COCINA" and de_u in resumen:
            resumen[de_u]["devueltos"] += cant
            for s, c_s in sab_mov.items():
                resumen[de_u]["sabores_en_mano"][s] -= c_s
        elif tipo == "MERMA_VENDEDOR" and de_u in resumen:
            resumen[de_u]["merma_ruta"] += cant
            for s, c_s in sab_mov.items():
                resumen[de_u]["sabores_en_mano"][s] -= c_s
        elif tipo == "CORTESIA_VENDEDOR" and de_u in resumen:
            resumen[de_u]["cortesias"] += cant
            for s, c_s in sab_mov.items():
                resumen[de_u]["sabores_en_mano"][s] -= c_s
        elif tipo == "ENTREGA_EFECTIVO" and de_u in resumen:
            resumen[de_u]["efectivo_entregado"] += monto

    for _, d in resumen.items():
        d["en_mano"] = max(0, d["recibidos"] - d["vendidos"] - d["devueltos"] - d["merma_ruta"] - d["cortesias"])
        d["efectivo_pendiente"] = max(0.0, d["efectivo_ventas"] - d["efectivo_entregado"])
        for s in sabores_todos:
            d["sabores_en_mano"][s] = max(0, d["sabores_en_mano"][s])

    return resumen


def calcular_resumen_stock_global(stock_bodega, custodia_map):
    sabores_todos = obtener_carta_dinamica()["todos"]
    if isinstance(stock_bodega, dict):
        por_sabor_bodega = {s: max(0, int(stock_bodega.get(s, 0))) for s in sabores_todos}
        bodega_limpio = sum(por_sabor_bodega.values())
    else:
        por_sabor_bodega = {s: 0 for s in sabores_todos}
        bodega_limpio = max(0, int(stock_bodega))

    por_sabor_equipo = {s: 0 for s in sabores_todos}
    por_sabor_transito = {s: 0 for s in sabores_todos}
    for d in custodia_map.values():
        for s in sabores_todos:
            por_sabor_equipo[s] += max(0, d.get("sabores_en_mano", {}).get(s, 0))
            por_sabor_transito[s] += max(0, d.get("sabores_pendientes", {}).get(s, 0))

    por_sabor_total = {
        s: por_sabor_bodega[s] + por_sabor_equipo[s] + por_sabor_transito[s]
        for s in sabores_todos
    }

    en_manos = sum(max(0, d["en_mano"]) for d in custodia_map.values())
    en_transito = sum(max(0, d["pendientes_aceptar"]) for d in custodia_map.values())
    return {
        "bodega": bodega_limpio,
        "en_manos": en_manos,
        "en_transito": en_transito,
        "total": bodega_limpio + en_manos + en_transito,
        "por_sabor_bodega": por_sabor_bodega,
        "por_sabor_equipo": por_sabor_equipo,
        "por_sabor_transito": por_sabor_transito,
        "por_sabor_total": por_sabor_total,
    }


def obtener_ultimo_desglose_vendedor(df_entregas, usuario):
    if df_entregas.empty or "Tipo" not in df_entregas.columns:
        return ""
    filtro = df_entregas[
        (df_entregas["Tipo"].astype(str).str.strip().str.upper() == "SALIDA_COCINA") &
        (df_entregas["Recibe_A"].astype(str).str.strip() == usuario) &
        (df_entregas["Estado"].astype(str).str.strip().str.upper() == "CONFIRMADA")
    ]
    if filtro.empty:
        return ""
    return str(filtro.iloc[-1].get("Detalle_Sabores", "")).strip()


def construir_link_whatsapp(
    telefono_raw, folio, cliente, total, metodo_pago, estado, producto,
    ref_transfer="", lugar_entrega=""
):
    digitos = "".join(ch for ch in str(telefono_raw or "") if ch.isdigit())
    if len(digitos) == 10:
        digitos = "52" + digitos

    cli_txt = cliente.strip() if cliente and cliente.strip() else "cliente"
    linea_entrega = f"📍 Entrega: {lugar_entrega}\n" if lugar_entrega and lugar_entrega.strip() else ""

    if estado == "APARTADO":
        if metodo_pago == "Transferencia":
            linea_ref = f"- Concepto (importante): {ref_transfer}\n" if ref_transfer else ""
            mensaje = (
                f"Hola {cli_txt}! Te saludamos de *Que Rollo*.\n"
                f"Aqui te enviamos tu comprobante en PDF del pedido *#{folio}* (apartado pendiente de transferencia).\n"
                f"{linea_entrega}\n"
                f"*Datos para transferir (${int(round(total)):,}):*\n"
                f"- CLABE: {DATOS_TRANSFERENCIA['clabe']}\n"
                f"- Beneficiario: {DATOS_TRANSFERENCIA['beneficiario']}\n"
                f"- Institucion: {DATOS_TRANSFERENCIA['institucion']}\n"
                f"{linea_ref}\n"
                f"En cuanto nos compartas tu comprobante lo confirmamos. Gracias por tu compra! @querollovhsa"
            )
        else:
            mensaje = (
                f"Hola {cli_txt}! Te saludamos de *Que Rollo*.\n"
                f"Confirmamos tu pedido apartado *#{folio}* por *${int(round(total)):,}* (Pago Pendiente al entregar).\n"
                f"Pedido: {producto}\n"
                f"{linea_entrega}"
                f"Enseguida te adjuntamos tu comprobante en PDF. Nos vemos pronto! @querollovhsa"
            )
    else:
        mensaje = (
            f"Hola {cli_txt}! Te saludamos de *Que Rollo*.\n"
            f"Muchas gracias por tu compra! Enseguida te adjuntamos tu comprobante en PDF del folio *#{folio}*.\n"
            f"Esperamos que lo disfrutes mucho! @querollovhsa"
        )

    texto_codificado = urllib.parse.quote(mensaje)
    if digitos:
        return f"https://api.whatsapp.com/send?phone={digitos}&text={texto_codificado}"
    return f"https://api.whatsapp.com/send?text={texto_codificado}"


def construir_link_whatsapp_datos_transferencia(
    telefono_raw, cliente, total, ref_transfer="", producto=""
):
    digitos = "".join(ch for ch in str(telefono_raw or "") if ch.isdigit())
    if len(digitos) == 10:
        digitos = "52" + digitos

    cli_txt = cliente.strip() if cliente and cliente.strip() else "hola"
    saludo = f"Hola {cli_txt}!" if cliente and cliente.strip() else "Hola!"
    linea_prod = f"Pedido: {producto}\n" if producto and producto.strip() else ""
    linea_monto = f"Monto a transferir: *${int(round(total)):,}*\n" if total and total > 0 else ""
    linea_ref = f"- Concepto (importante): *{ref_transfer}*\n" if ref_transfer else ""

    mensaje = (
        f"{saludo} Te comparto los datos para tu transferencia de *Que Rollo*:\n"
        f"{linea_prod}"
        f"{linea_monto}\n"
        f"- CLABE: {DATOS_TRANSFERENCIA['clabe']}\n"
        f"- Beneficiario: {DATOS_TRANSFERENCIA['beneficiario']}\n"
        f"- Banco / Institucion: {DATOS_TRANSFERENCIA['institucion']}\n"
        f"{linea_ref}\n"
        f"En cuanto hagas la transferencia nos avisas por aqui. Gracias! @querollovhsa"
    )

    texto_codificado = urllib.parse.quote(mensaje)
    if digitos:
        return f"https://api.whatsapp.com/send?phone={digitos}&text={texto_codificado}"
    return f"https://api.whatsapp.com/send?text={texto_codificado}"
