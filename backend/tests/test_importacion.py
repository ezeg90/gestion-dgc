"""Entrega 7: planilla modelo e importador de datos iniciales."""
import io

from openpyxl import load_workbook

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _subir(http, tipo, contenido, nombre="datos.xlsx", confirmar=False):
    return http.post(f"/api/v1/importacion/{tipo}", params={"confirmar": confirmar},
                     files={"archivo": (nombre, contenido, XLSX if nombre.endswith("xlsx") else "text/csv")})


def test_planilla_modelo_completa_paso_a_paso(http):
    r = http.get("/api/v1/importacion/planilla-modelo")
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Cómo completar", "1 Productos", "2 Precios", "3 Clientes", "4 Saldos iniciales"]
    # La fila de ejemplo se deja y se ignora; se agregan datos reales debajo
    wb["1 Productos"].append(["Chorizo imp", "producto", "Kilos", "Embutidos imp", "1.234,50", None])
    wb["1 Productos"].append(["Bondiola imp", None, None, "Embutidos imp", None, None])
    wb["1 Productos"].append(["Sin unidad imp", "producto", "metros", None, None, None])
    wb["2 Precios"].append(["Mayorista imp", "Chorizo imp", "2500"])
    wb["2 Precios"].append(["Mayorista imp", "No existe imp", "10"])
    wb["3 Clientes"].append(["Almacén Importado", "20-11222333-4", "Monotributo", None, None, None, "SF", "Mayorista imp"])
    wb["3 Clientes"].append(["Kiosco Importado", None, "RI", None, None, None, None, None])
    wb["4 Saldos iniciales"].append(["20112223334", "125.000,00", "01/12/2026", None])
    wb["4 Saldos iniciales"].append(["Kiosco Importado", "-500", None, "A favor"])
    buf = io.BytesIO(); wb.save(buf); planilla = buf.getvalue()

    # Vista previa: no guarda nada
    prev = _subir(http, "productos", planilla).json()
    assert (prev["a_crear"], prev["con_errores"], prev["confirmado"]) == (2, 1, False)
    assert "unidad 'metros'" in [f for f in prev["filas"] if f["errores"]][0]["errores"][0]
    assert not [p for p in http.get("/api/v1/productos/").json() if p["nombre"] == "Chorizo imp"]

    ok = _subir(http, "productos", planilla, confirmar=True).json()
    assert ok["a_crear"] == 2
    chorizo = [p for p in http.get("/api/v1/productos/").json() if p["nombre"] == "Chorizo imp"][0]
    assert chorizo["unidad_medida"] == "kg" and float(chorizo["costo_unitario"]) == 1234.5

    # Precios: el producto inexistente queda con error y el resto se carga
    pr = _subir(http, "precios", planilla, confirmar=True).json()
    assert (pr["a_crear"], pr["con_errores"]) == (1, 1)

    cl = _subir(http, "clientes", planilla, confirmar=True).json()
    assert cl["a_crear"] == 2, cl
    # Repetir la carga actualiza en vez de duplicar
    assert _subir(http, "clientes", planilla).json()["a_actualizar"] == 2
    alm = [c for c in http.get("/api/v1/clientes/").json() if c["razon_social"] == "Almacén Importado"][0]
    alm = http.get(f"/api/v1/clientes/{alm['id']}").json()
    assert alm["cuit"] == "20-11222333-4" and alm["condicion_iva"] == "monotributo"

    sa = _subir(http, "saldos", planilla, confirmar=True).json()
    assert sa["a_crear"] == 2, sa
    assert _subir(http, "saldos", planilla).json()["con_errores"] == 2  # no se cargan dos veces
    diario = http.get("/api/v1/contabilidad/diario", params={"desde": "2026-01-01"}).json()
    saldo = [a for a in diario if a["descripcion"] == "Saldo inicial: Almacén Importado"][0]
    assert {(l["cuenta_codigo"], float(l["debe"])) for l in saldo["lineas"]} == {("1.1.04", 125000.0), ("3.1.02", 0.0)}


def test_csv_con_punto_y_coma_y_errores_de_formato(http):
    csv = "razon_social;cuit;condicion_iva\nCSV Uno;20-1;Monotributo\nCSV Dos;;cualquiera\nCSV Tres;;\n"
    r = _subir(http, "clientes", csv.encode("latin-1"), "clientes.csv").json()
    errores = {f["datos"]["razon_social"]: f["errores"] for f in r["filas"]}
    assert errores["CSV Uno"] == ["el CUIT debe tener 11 números"]
    assert "no válida" in errores["CSV Dos"][0]
    assert errores["CSV Tres"] == []
    sin_col = _subir(http, "clientes", b"nombre;cuit\nX;1\n", "c.csv")
    assert sin_col.status_code == 422 and "razon_social" in sin_col.json()["detail"]
    assert _subir(http, "clientes", b"hola", "c.pdf").status_code == 422
