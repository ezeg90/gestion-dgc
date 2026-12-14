"""Plan de cuentas estándar para pymes (Etapa 1). Cada cliente puede sumar cuentas."""
PLAN_BASICO = [
    ("1", "Activo", "activo", False),
    ("1.1", "Activo corriente", "activo", False),
    ("1.1.01", "Caja", "activo", True),
    ("1.1.02", "Banco", "activo", True),
    ("1.1.03", "Valores a depositar", "activo", True),
    ("1.1.04", "Deudores por ventas", "activo", True),
    ("1.1.05", "Mercaderías", "activo", True),
    ("2", "Pasivo", "pasivo", False),
    ("2.1", "Pasivo corriente", "pasivo", False),
    ("2.1.01", "Proveedores y gastos a pagar", "pasivo", True),
    ("2.1.02", "Cheques diferidos a pagar", "pasivo", True),
    ("2.1.03", "IVA débito fiscal", "pasivo", True),
    ("2.1.04", "Otras deudas fiscales", "pasivo", True),
    ("3", "Patrimonio neto", "patrimonio", False),
    ("3.1.01", "Capital", "patrimonio", True),
    ("3.1.02", "Resultados acumulados", "patrimonio", True),
    ("4", "Ingresos", "ingreso", False),
    ("4.1.01", "Ventas de productos", "ingreso", True),
    ("4.1.02", "Ventas de servicios", "ingreso", True),
    ("5", "Egresos", "egreso", False),
    ("5.1.01", "Costo de mercadería vendida", "egreso", True),
    ("5.2", "Gastos", "egreso", False),
    ("5.2.01", "Gastos: materias primas", "egreso", True),
    ("5.2.02", "Gastos: servicios", "egreso", True),
    ("5.2.03", "Gastos: fletes", "egreso", True),
    ("5.2.04", "Gastos: impuestos", "egreso", True),
    ("5.2.05", "Gastos: mantenimiento", "egreso", True),
    ("5.2.06", "Gastos: otros", "egreso", True),
]

CAJA, BANCO, VALORES, DEUDORES = "1.1.01", "1.1.02", "1.1.03", "1.1.04"
RESULTADOS_ACUMULADOS = "3.1.02"
PROVEEDORES, CHEQUES_DIFERIDOS = "2.1.01", "2.1.02"
VENTAS_PRODUCTOS, VENTAS_SERVICIOS = "4.1.01", "4.1.02"
CUENTA_GASTO = {
    "materias_primas": "5.2.01", "servicios": "5.2.02", "fletes": "5.2.03",
    "impuestos": "5.2.04", "mantenimiento": "5.2.05", "otros": "5.2.06",
}
# Dónde entra la plata de un cobro según su forma de pago
CUENTA_COBRO = {
    "efectivo": CAJA, "transferencia": BANCO, "tarjeta": BANCO,
    "cheque": VALORES, "otro": CAJA,
}
# Con qué se paga un gasto
CUENTA_PAGO_GASTO = {
    "efectivo": CAJA, "transferencia": BANCO, "cheque": CHEQUES_DIFERIDOS,
}
