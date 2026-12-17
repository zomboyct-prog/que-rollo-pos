import os
import base64
import streamlit as st

# ==========================================
#      CONSTANTES, RECETA Y PALETA DE MARCA
# ==========================================
NOMBRE_SHEET = os.getenv("SHEET_NAME", "Ventas_RolesCanela")
PRODUCTO_BASE = "Rol de Canela Base"
RENDIMIENTO_LOTE = 12
GRAMAJE_PORCION_DEFAULT = 125.0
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

# Receta exacta solo de la Masa para 12 roles (según Costeo de QUE ROLLO_LISTO - ROLE.csv)
RECETA_MASA = {
    "Harina de trigo": 570.0,
    "Leche en polvo": 30.0,
    "Levadura seca": 15.0,
    "Leche": 270.0,
    "Vainilla": 15.0,
    "Azúcar blanca": 60.0,
    "Sal": 5.0,
    "Huevo": 2.0,
    "Mantequilla": 85.0,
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

# Carta base por defecto (la app lee dinámicamente los sabores activos desde Carta_Sabores en Google Sheets)
SABORES_MENU = [
    "Rol Clásico",
    "Rol Nutella Queso de Bola",
    "Rol Pistache",
    "Rol Dulce de Leche con Nuez",
    "Rol Oreo",
]

# Desechables y etiquetas asociados a cada rol (se descuentan al producir solo si hay stock)
EMPAQUE_POR_ROL = [
    {"nombre": "Domo para rol", "keywords": ["domo", "caja individual", "cajas"], "por_rol": 1},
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

# Catálogos Contables y Canales (Fase 2 CFO)
CANALES_VENTA = [
    "Mostrador",
    "Envío Propio",
    "DiDi Food",
    "Uber Eats",
    "Eventos / Mayoreo",
]

TIPOS_CONTABLES_GASTO = {
    "COMPRA_INVENTARIO": "📦 Compra de Inventario (Entra a Activo/Bodega, no a gasto inmediato)",
    "OPEX": "⚙️ Gasto Operativo / OPEX (Gas, CFE, Gasolina, Renta, Publicidad, Nómina)",
    "ACTIVO_FIJO": "🏭 Compra de Equipo / Activo Fijo (Horno, batidora, mobiliario)",
    "PAGO_DEUDA": "💳 Pago de Deuda / Tarjeta (Reduce Pasivo y Caja, no afecta utilidad)",
    "RETIRO_CAPITAL": "💼 Retiro de Utilidad del Dueño (Afecta Capital, no la utilidad operativa)",
    "APORTACION_CAPITAL": "💰 Aportación de Capital / Inversión (Suma a Caja/Banco y Capital)",
}

SUBCATEGORIAS_OPEX = [
    "Gas_LP",
    "CFE",
    "Gasolina_Surtido",
    "Gasolina_Reparto",
    "Limpieza",
    "Publicidad",
    "Renta",
    "Nomina",
    "Mantenimiento",
    "Otros_Fijos",
]

CUENTAS_TESORERIA = [
    "Caja_Chica",
    "Banco",
    "Saldo_Por_Liberar",
    "Tarjeta_Credito",
    "Credito_Proveedor",
]


# ==========================================
#   SEMILLAS EXACTAS DEL EXCEL (FASE 1 CFO)
# ==========================================
# Columnas Inventario extendidas:
# Producto, Cantidad Actual, Unidad, Categoria, Proveedor, Unidad_Compra,
# Precio_Presentacion, Contenido_Presentacion, Costo_Unitario_Real,
# Peso_Equiv_g, Stock_Minimo_Alerta, Es_Critico, Ultima_Actualizacion
INSUMOS_SEED_EXCEL = [
    # --- INSUMOS BASE (Valores exactos de tu pestaña 'Ingredientes' — Sams / Walmart) ---
    {"Producto": "Harina de trigo", "Unidad": "g", "Categoria": "Insumos", "Proveedor": "Sams (Selecta)", "Unidad_Compra": "kg", "Precio_Presentacion": 72.00, "Contenido_Presentacion": 4000.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 1140.0, "Es_Critico": "NO"},
    {"Producto": "Leche en polvo", "Unidad": "g", "Categoria": "Insumos", "Proveedor": "Walmart (Nutri Rindes)", "Unidad_Compra": "kg", "Precio_Presentacion": 208.00, "Contenido_Presentacion": 1700.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 60.0, "Es_Critico": "NO"},
    {"Producto": "Levadura seca", "Unidad": "g", "Categoria": "Insumos", "Proveedor": "Sams (Magidely)", "Unidad_Compra": "kg", "Precio_Presentacion": 62.00, "Contenido_Presentacion": 450.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 45.0, "Es_Critico": "NO"},
    {"Producto": "Leche", "Unidad": "ml", "Categoria": "Insumos", "Proveedor": "Sams", "Unidad_Compra": "L", "Precio_Presentacion": 300.00, "Contenido_Presentacion": 12000.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 540.0, "Es_Critico": "NO"},
    {"Producto": "Vainilla", "Unidad": "ml", "Categoria": "Insumos", "Proveedor": "Sams (Posa)", "Unidad_Compra": "L", "Precio_Presentacion": 51.00, "Contenido_Presentacion": 1000.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 74.0, "Es_Critico": "NO"},
    {"Producto": "Azúcar blanca", "Unidad": "g", "Categoria": "Insumos", "Proveedor": "Sams (Zulka 10kg)", "Unidad_Compra": "kg", "Precio_Presentacion": 265.00, "Contenido_Presentacion": 10000.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 200.0, "Es_Critico": "NO"},
    {"Producto": "Sal", "Unidad": "g", "Categoria": "Insumos", "Proveedor": "Walmart (Great Value)", "Unidad_Compra": "kg", "Precio_Presentacion": 24.00, "Contenido_Presentacion": 1000.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 50.0, "Es_Critico": "NO"},
    {"Producto": "Huevo", "Unidad": "pz", "Categoria": "Insumos", "Proveedor": "Sams (San Juan)", "Unidad_Compra": "pz", "Precio_Presentacion": 75.00, "Contenido_Presentacion": 30.0, "Peso_Equiv_g": 50.0, "Stock_Minimo_Alerta": 6.0, "Es_Critico": "NO"},
    {"Producto": "Mantequilla", "Unidad": "g", "Categoria": "Insumos", "Proveedor": "Sams (Gloria)", "Unidad_Compra": "kg", "Precio_Presentacion": 257.00, "Contenido_Presentacion": 1080.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 420.0, "Es_Critico": "SI"},
    {"Producto": "Queso crema", "Unidad": "g", "Categoria": "Insumos", "Proveedor": "Sams (Philadelphia)", "Unidad_Compra": "kg", "Precio_Presentacion": 168.00, "Contenido_Presentacion": 720.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 320.0, "Es_Critico": "SI"},
    {"Producto": "Canela molida", "Unidad": "g", "Categoria": "Insumos", "Proveedor": "Sams (McCormick)", "Unidad_Compra": "kg", "Precio_Presentacion": 165.00, "Contenido_Presentacion": 400.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 30.0, "Es_Critico": "NO"},
    {"Producto": "Azúcar mascabado", "Unidad": "g", "Categoria": "Insumos", "Proveedor": "Sams (Zulka)", "Unidad_Compra": "kg", "Precio_Presentacion": 72.00, "Contenido_Presentacion": 2000.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 240.0, "Es_Critico": "NO"},
    {"Producto": "Azúcar pulverizada", "Unidad": "g", "Categoria": "Insumos", "Proveedor": "Sams (Zulka - Azúcar glass)", "Unidad_Compra": "kg", "Precio_Presentacion": 118.00, "Contenido_Presentacion": 3000.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 180.0, "Es_Critico": "NO"},
    # --- EMPAQUES INDIVIDUALES (Valores exactos de tu Excel: $5.57 + $1.40 = $6.97) ---
    {"Producto": "Domo para rol", "Unidad": "pz", "Categoria": "Desechables", "Proveedor": "Empaques", "Unidad_Compra": "paquete", "Precio_Presentacion": 557.00, "Contenido_Presentacion": 100.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 25.0, "Es_Critico": "SI"},
    {"Producto": "Etiqueta Qué Rollo", "Unidad": "pz", "Categoria": "Desechables", "Proveedor": "Imprenta", "Unidad_Compra": "paquete", "Precio_Presentacion": 140.00, "Contenido_Presentacion": 100.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 25.0, "Es_Critico": "NO"},
    # --- TOPPINGS E INSUMOS ESPECIALES (Precios reales Sam's / Walmart) ---
    {"Producto": "Crema de avellana", "Unidad": "g", "Categoria": "Toppings", "Proveedor": "Sam's Club", "Unidad_Compra": "kg", "Precio_Presentacion": 120.00, "Contenido_Presentacion": 1000.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 250.0, "Es_Critico": "SI"},
    {"Producto": "Queso de Bola", "Unidad": "g", "Categoria": "Toppings", "Proveedor": "Sam's / Supermercado", "Unidad_Compra": "kg", "Precio_Presentacion": 480.00, "Contenido_Presentacion": 1900.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 200.0, "Es_Critico": "SI"},
    {"Producto": "Galleta Oreo", "Unidad": "g", "Categoria": "Toppings", "Proveedor": "Sam's Club (14 pzas x 114g)", "Unidad_Compra": "paquete", "Precio_Presentacion": 176.00, "Contenido_Presentacion": 1596.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 200.0, "Es_Critico": "NO"},
    {"Producto": "Dulce de Leche", "Unidad": "g", "Categoria": "Toppings", "Proveedor": "Walmart", "Unidad_Compra": "pz", "Precio_Presentacion": 35.00, "Contenido_Presentacion": 360.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 150.0, "Es_Critico": "NO"},
    {"Producto": "Nuez picada", "Unidad": "g", "Categoria": "Toppings", "Proveedor": "Supermercado (Editable)", "Unidad_Compra": "kg", "Precio_Presentacion": 165.00, "Contenido_Presentacion": 500.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 100.0, "Es_Critico": "NO"},
    {"Producto": "Clara de huevo", "Unidad": "g", "Categoria": "Toppings", "Proveedor": "Supermercado", "Unidad_Compra": "kg", "Precio_Presentacion": 47.00, "Contenido_Presentacion": 1000.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 180.0, "Es_Critico": "NO"},
    {"Producto": "Pistache tostado", "Unidad": "g", "Categoria": "Toppings", "Proveedor": "Sam's Club", "Unidad_Compra": "paquete", "Precio_Presentacion": 292.00, "Contenido_Presentacion": 340.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 200.0, "Es_Critico": "SI"},
    {"Producto": "Chocolate blanco Hershey's", "Unidad": "g", "Categoria": "Toppings", "Proveedor": "Sam's Club (18 pzas x 20g)", "Unidad_Compra": "paquete", "Precio_Presentacion": 137.00, "Contenido_Presentacion": 360.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 100.0, "Es_Critico": "SI"},
    {"Producto": "Aceite de coco", "Unidad": "ml", "Categoria": "Toppings", "Proveedor": "Supermercado", "Unidad_Compra": "L", "Precio_Presentacion": 85.00, "Contenido_Presentacion": 473.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 100.0, "Es_Critico": "NO"},
    # --- TOPPINGS DE TEMPORADA (Listos para activar cuando roten sabores) ---
    {"Producto": "Mermelada Frutos Rojos", "Unidad": "g", "Categoria": "Toppings", "Proveedor": "Supermercado", "Unidad_Compra": "kg", "Precio_Presentacion": 75.00, "Contenido_Presentacion": 450.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 100.0, "Es_Critico": "NO"},
    {"Producto": "Malvavisco Mini", "Unidad": "g", "Categoria": "Toppings", "Proveedor": "Supermercado", "Unidad_Compra": "kg", "Precio_Presentacion": 48.00, "Contenido_Presentacion": 400.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 100.0, "Es_Critico": "NO"},
    {"Producto": "Chocolate Semiamargo", "Unidad": "g", "Categoria": "Toppings", "Proveedor": "Repostería", "Unidad_Compra": "kg", "Precio_Presentacion": 120.00, "Contenido_Presentacion": 500.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 100.0, "Es_Critico": "NO"},
    {"Producto": "Crema Lotus Biscoff", "Unidad": "g", "Categoria": "Toppings", "Proveedor": "Supermercado", "Unidad_Compra": "kg", "Precio_Presentacion": 145.00, "Contenido_Presentacion": 400.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 100.0, "Es_Critico": "NO"},
    {"Producto": "Galleta Lotus Biscoff", "Unidad": "pz", "Categoria": "Toppings", "Proveedor": "Supermercado", "Unidad_Compra": "paquete", "Precio_Presentacion": 88.00, "Contenido_Presentacion": 32.0, "Peso_Equiv_g": 8.0, "Stock_Minimo_Alerta": 10.0, "Es_Critico": "NO"},
    {"Producto": "Cocoa en Polvo", "Unidad": "g", "Categoria": "Toppings", "Proveedor": "Repostería", "Unidad_Compra": "kg", "Precio_Presentacion": 90.00, "Contenido_Presentacion": 250.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 50.0, "Es_Critico": "NO"},
    {"Producto": "Café Soluble Espresso", "Unidad": "g", "Categoria": "Toppings", "Proveedor": "Supermercado", "Unidad_Compra": "kg", "Precio_Presentacion": 115.00, "Contenido_Presentacion": 200.0, "Peso_Equiv_g": 1.0, "Stock_Minimo_Alerta": 40.0, "Es_Critico": "NO"},
]

# Sub-recetas de Preparaciones / Toppings Caseros (ej. Pistache tipo Dubai)
# Columnas: Preparacion, Rendimiento_g, Ingrediente, Cantidad, Unidad
PREPARACIONES_SEED = [
    # 1. Crocante Dubai (90g c/u = 360g crudos; puedes ajustar Rendimiento_g al peso exacto horneado)
    ("Crocante Dubai", 360.0, "Azúcar blanca", 90.0, "g"),
    ("Crocante Dubai", 360.0, "Clara de huevo", 90.0, "g"),
    ("Crocante Dubai", 360.0, "Mantequilla", 90.0, "g"),
    ("Crocante Dubai", 360.0, "Harina de trigo", 90.0, "g"),
    # 2. Crema de Pistache Dubai (200g pistache + 100g choc blanco + 35g aceite de coco = 335g)
    ("Crema de Pistache Dubai", 335.0, "Pistache tostado", 200.0, "g"),
    ("Crema de Pistache Dubai", 335.0, "Chocolate blanco Hershey's", 100.0, "g"),
    ("Crema de Pistache Dubai", 335.0, "Aceite de coco", 35.0, "ml"),
]

# Sub-recetas exactas del Rol Base (Masa + Relleno + Frosting = 12 roles)
RECETA_BASE_SUBRECETAS_SEED = [
    # MASA
    ("R01", PRODUCTO_BASE, "Masa", "Harina de trigo", 570.0, "g"),
    ("R02", PRODUCTO_BASE, "Masa", "Leche en polvo", 30.0, "g"),
    ("R03", PRODUCTO_BASE, "Masa", "Levadura seca", 15.0, "g"),
    ("R04", PRODUCTO_BASE, "Masa", "Leche", 270.0, "ml"),
    ("R05", PRODUCTO_BASE, "Masa", "Vainilla", 15.0, "ml"),
    ("R06", PRODUCTO_BASE, "Masa", "Azúcar blanca", 60.0, "g"),
    ("R07", PRODUCTO_BASE, "Masa", "Sal", 5.0, "g"),
    ("R08", PRODUCTO_BASE, "Masa", "Huevo", 2.0, "pz"),
    ("R09", PRODUCTO_BASE, "Masa", "Mantequilla", 85.0, "g"),
    # RELLENO
    ("R10", PRODUCTO_BASE, "Relleno", "Azúcar mascabado", 80.0, "g"),
    ("R11", PRODUCTO_BASE, "Relleno", "Mantequilla", 70.0, "g"),
    ("R12", PRODUCTO_BASE, "Relleno", "Canela molida", 10.0, "g"),
    # FROSTING
    ("R13", PRODUCTO_BASE, "Frosting", "Queso crema", 160.0, "g"),
    ("R14", PRODUCTO_BASE, "Frosting", "Mantequilla", 55.0, "g"),
    ("R15", PRODUCTO_BASE, "Frosting", "Vainilla", 22.0, "ml"),
    ("R16", PRODUCTO_BASE, "Frosting", "Azúcar pulverizada", 60.0, "g"),
    ("R17", PRODUCTO_BASE, "Frosting", "Sal", 2.0, "g"),
]

# Carta modular: 5 sabores Base activos + sabores de Temporada listos para prender en 1 clic
# Columnas: Sabor, Activo, Tipo_Menu, Usa_Frosting_Base, Toppings_JSON, Merma_Topping_Pct,
#           Precio_Mostrador, Margen_Meta_Pct, Comision_DiDi_Pct, Comision_Uber_Pct
CARTA_SABORES_SEED = [
    ("Rol Clásico", "SI", "Base", "SI", "[]", 6.0, 55.0, 60.0, 30.0, 30.0),
    ("Rol Nutella Queso de Bola", "SI", "Base", "SI", '[{"insumo": "Crema de avellana", "cantidad": 20.0, "unidad": "g"}, {"insumo": "Queso de Bola", "cantidad": 15.0, "unidad": "g"}]', 6.0, 60.0, 60.0, 30.0, 30.0),
    ("Rol Pistache", "SI", "Base", "SI", '[{"insumo": "Crema de Pistache Dubai", "cantidad": 20.0, "unidad": "g"}, {"insumo": "Crocante Dubai", "cantidad": 15.0, "unidad": "g"}]', 6.0, 75.0, 55.0, 30.0, 30.0),
    ("Rol Dulce de Leche con Nuez", "SI", "Base", "SI", '[{"insumo": "Dulce de Leche", "cantidad": 22.0, "unidad": "g"}, {"insumo": "Nuez picada", "cantidad": 10.0, "unidad": "g"}]', 6.0, 60.0, 60.0, 30.0, 30.0),
    ("Rol Oreo", "SI", "Base", "SI", '[{"insumo": "Galleta Oreo", "cantidad": 20.0, "unidad": "g"}]', 6.0, 55.0, 60.0, 30.0, 30.0),
    # Sabores de temporada desactivados (actívalos en 1 clic desde Costeo y Recetas)
    ("Rol Frutos Rojos", "NO", "Temporada", "SI", '[{"insumo": "Mermelada Frutos Rojos", "cantidad": 25.0, "unidad": "g"}]', 6.0, 55.0, 60.0, 30.0, 30.0),
    ("Rol S'mores", "NO", "Temporada", "SI", '[{"insumo": "Malvavisco Mini", "cantidad": 15.0, "unidad": "g"}, {"insumo": "Chocolate Semiamargo", "cantidad": 12.0, "unidad": "g"}]', 6.0, 60.0, 60.0, 30.0, 30.0),
    ("Rol Lotus", "NO", "Temporada", "SI", '[{"insumo": "Crema Lotus Biscoff", "cantidad": 18.0, "unidad": "g"}, {"insumo": "Galleta Lotus Biscoff", "cantidad": 1.0, "unidad": "pz"}]', 6.0, 65.0, 60.0, 30.0, 30.0),
    ("Rol Tiramisú", "NO", "Temporada", "SI", '[{"insumo": "Cocoa en Polvo", "cantidad": 5.0, "unidad": "g"}, {"insumo": "Café Soluble Espresso", "cantidad": 3.0, "unidad": "g"}]', 6.0, 60.0, 60.0, 30.0, 30.0),
]

# Empaques dinámicos: hoy solo Individual activo, pero motor listo para Caja 4 y Caja 6
EMPAQUES_REGLAS_SEED = [
    ("Individual", "Presentación individual (1 Domo/Caja + 1 Etiqueta)", 1, "SI", '[{"insumo": "Domo para rol", "cantidad": 1.0}, {"insumo": "Etiqueta Qué Rollo", "cantidad": 1.0}]'),
    ("Caja_4", "Combo Caja de 4 Roles (Activar cuando lancen cajas)", 4, "NO", '[{"insumo": "Etiqueta Qué Rollo", "cantidad": 1.0}]'),
    ("Caja_6", "Combo Caja de 6 Roles (Activar cuando lancen cajas)", 6, "NO", '[{"insumo": "Etiqueta Qué Rollo", "cantidad": 1.0}]'),
]

# Configuración inicial de Costos Operativos, Logística y Parámetros Financieros
CONFIG_COSTOS_OP_SEED = [
    # Producción y Receta
    ("gramaje_porcion_g", "Receta", 125.0, "g", "Peso objetivo de cada rol crudo para calcular FLOOR(peso/gramaje)"),
    ("merma_conservadora_pct", "Receta", 10.0, "%", "% de merma alternativo si no se usa Recargo Panadero"),
    ("roles_mes_estimados", "Produccion", 200.0, "roles/mes", "Producción mensual estimada para prorrateo de gastos fijos y CFE"),
    # 1. Gas LP (Horno)
    ("gas_precio_tanque", "Gas_LP", 420.0, "$", "Precio de recarga del tanque de Gas LP"),
    ("gas_kg_tanque", "Gas_LP", 20.0, "kg", "Capacidad del tanque de Gas LP en kg"),
    ("gas_consumo_kg_hr", "Gas_LP", 0.45, "kg/hr", "Consumo estimado del horno de gas por hora"),
    ("gas_minutos_horneada", "Gas_LP", 40.0, "min", "Minutos totales por horneada (precalentado + horneado)"),
    ("gas_roles_por_horneada", "Gas_LP", 12.0, "roles", "Cantidad de roles que caben por horneada"),
    # 2. Electricidad (CFE)
    ("cfe_recibo_bimestral", "Electricidad", 1200.0, "$", "Monto del recibo bimestral de CFE"),
    ("cfe_pct_negocio", "Electricidad", 25.0, "%", "Porcentaje del consumo eléctrico asignado a ¡Qué Rollo!"),
    ("cfe_usar_horno_electrico", "Electricidad", 0.0, "bool", "1 = sumar costo extra de horno eléctrico por kWh, 0 = solo gas"),
    ("cfe_kwh_por_horneada", "Electricidad", 1.8, "kWh", "Consumo en kWh por horneada si se usa horno eléctrico"),
    ("cfe_precio_kwh", "Electricidad", 3.5, "$/kWh", "Tarifa promedio del kWh"),
    # 3A. Gasolina de Surtido / Compras (se prorratea en costo operativo del rol)
    ("gasolina_precio_litro", "Gasolina", 24.5, "$/L", "Precio actual del litro de gasolina"),
    ("gasolina_rendimiento_km_l", "Gasolina", 11.0, "km/L", "Rendimiento promedio del vehículo"),
    ("surtido_vueltas_mes", "Gasolina_Surtido", 4.0, "vueltas/mes", "Vueltas mensuales a Sam's, Walmart, mercado"),
    ("surtido_km_vuelta", "Gasolina_Surtido", 14.0, "km", "Kilómetros ida y vuelta por viaje de surtido"),
    # 3B. Gasolina de Reparto / Envío Propio (CUENTA SEPARADA, NO se mezcla con mostrador)
    ("reparto_km_ida_vuelta", "Gasolina_Reparto", 10.0, "km", "Distancia promedio ida y vuelta por entrega a domicilio"),
    ("reparto_desgaste_por_km", "Gasolina_Reparto", 1.5, "$/km", "Desgaste estimado de llantas/aceite/mantenimiento por km"),
    ("reparto_tarifa_cobrada", "Gasolina_Reparto", 35.0, "$/envio", "Tarifa de envío que le cobras al cliente en reparto propio"),
    # 4. Gastos Fijos e Invisibles mensuales
    ("fijo_limpieza_papel_mes", "Fijos_Invisibles", 250.0, "$/mes", "Limpieza, jabón, papel encerado, aluminio, guantes"),
    ("fijo_agua_internet_mes", "Fijos_Invisibles", 150.0, "$/mes", "Prorrateo de agua potable e internet"),
    ("fijo_renta_mes", "Fijos_Invisibles", 0.0, "$/mes", "Renta mensual de espacio o cocina"),
    ("fijo_publicidad_mes", "Fijos_Invisibles", 200.0, "$/mes", "Publicidad en Instagram / Facebook Ads / volantes"),
    ("fijo_mantenimiento_mes", "Fijos_Invisibles", 100.0, "$/mes", "Mantenimiento preventivo de equipo"),
    ("fijo_depreciacion_mes", "Fijos_Invisibles", 250.0, "$/mes", "Depreciación mensual estimada de horno, batidora y refri"),
    # 5. Mano de Obra / Sueldo Propio (con interruptor)
    ("mo_horas_por_lote", "Mano_Obra", 2.0, "hrs/lote", "Horas efectivas de trabajo por lote de 12 roles"),
    ("mo_tarifa_hora", "Mano_Obra", 65.0, "$/hr", "Tarifa objetivo por hora de trabajo"),
    ("mo_incluir_en_precio", "Mano_Obra", 1.0, "bool", "1 = incluir sueldo propio en cálculo de precios, 0 = excluir"),
    # 6. Apps e Impuestos
    ("apps_retencion_impuestos_pct", "Impuestos", 10.1, "%", "Retención estimada ISR+IVA en plataformas digitales (DiDi/Uber)"),
    ("tasa_impuesto_utilidad_pct", "Impuestos", 2.0, "%", "Provisión estimada de impuestos sobre utilidad/RESICO"),
    # 7. Comisiones y Saldos Iniciales de Tesorería (Fase 2)
    ("comision_terminal_pct", "Comisiones", 3.5, "%", "Comisión promedio de terminal bancaria (Mercado Pago / Clip)"),
    ("saldo_inicial_caja", "Tesoreria", 0.0, "$", "Saldo inicial real en Caja Chica al arrancar control financiero"),
    ("saldo_inicial_banco", "Tesoreria", 0.0, "$", "Saldo inicial real en Cuenta Bancaria / Mercado Pago"),
    ("capital_inicial_aportado", "Tesoreria", 0.0, "$", "Capital inicial o inversión propia aportada al negocio"),
]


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
                <p class="qr-banner-sub">Mucho rollo, mucho sabor • Roles de Canela, Cafés, Costeo CFO y Finanzas</p>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def boton_info(titulo, texto):
    with st.popover("ℹ️"):
        st.markdown(f"**{titulo}**")
        st.write(texto)
