"""Entrega 6: plan de cuentas y asientos automáticos."""
from datetime import date, timedelta


def _asientos_de(http, desde_numero):
    return [a for a in http.get("/api/v1/contabilidad/diario").json() if a["numero"] > desde_numero]


def _ultimo(http):
    d = http.get("/api/v1/contabilidad/diario").json()
    return d[-1]["numero"] if d else 0


def _lineas(asiento):
    return {(l["cuenta_codigo"], float(l["debe"]), float(l["haber"])) for l in asiento["lineas"]}


def test_plan_basico_cargado(http):
    plan = {c["codigo"]: c for c in http.get("/api/v1/contabilidad/plan").json()}
    assert plan["1.1.04"]["nombre"] == "Deudores por ventas"
    assert plan["4.1.02"]["tipo"] == "ingreso"
    r = http.post("/api/v1/contabilidad/plan", json={"codigo": "5.2.07", "nombre": "Gastos: alquiler", "tipo": "egreso"})
    assert r.status_code == 201
    assert http.post("/api/v1/contabilidad/plan", json={"codigo": "5.2.07", "nombre": "Repetida", "tipo": "egreso"}).status_code == 400


def test_venta_mixta_cobro_y_cheque(http):
    inicio = _ultimo(http)
    c = http.post("/api/v1/clientes/", json={"razon_social": "Cliente contable"}).json()
    prod = http.post("/api/v1/productos/", json={"nombre": "Cable contable", "tipo": "producto"}).json()
    serv = http.post("/api/v1/productos/", json={"nombre": "Instalación contable", "tipo": "servicio"}).json()
    ped = http.post("/api/v1/pedidos/", json={"cliente_id": c["id"], "items": [
        {"producto_id": prod["id"], "cantidad": "2", "precio_unitario": "100"},
        {"producto_id": serv["id"], "cantidad": "1", "precio_unitario": "300"},
    ]}).json()
    http.post("/api/v1/remitos/", json={"pedido_ids": [ped["id"]]})
    http.post("/api/v1/cobros/", json={"pedido_id": ped["id"], "monto": "100", "forma_pago": "efectivo"})
    r = http.post("/api/v1/cobros/", json={"pedido_id": ped["id"], "forma_pago": "cheque", "cheque": {
        "banco": "Banco Test", "numero": "1", "monto": "400",
        "fecha_pago": (date.today() + timedelta(days=5)).isoformat()}})
    assert r.status_code == 201, r.text
    cheque = http.get("/api/v1/cheques-recibidos/", params={"cliente_id": c["id"]}).json()[0]
    http.patch(f"/api/v1/cheques-recibidos/{cheque['id']}/estado", json={"estado": "depositado"})
    http.patch(f"/api/v1/cheques-recibidos/{cheque['id']}/estado", json={"estado": "acreditado"})

    venta, cobro_ef, cobro_ch, acreditado = _asientos_de(http, inicio)
    assert _lineas(venta) == {("1.1.04", 500.0, 0.0), ("4.1.01", 0.0, 200.0), ("4.1.02", 0.0, 300.0)}
    assert _lineas(cobro_ef) == {("1.1.01", 100.0, 0.0), ("1.1.04", 0.0, 100.0)}
    assert _lineas(cobro_ch) == {("1.1.03", 400.0, 0.0), ("1.1.04", 0.0, 400.0)}
    assert _lineas(acreditado) == {("1.1.02", 400.0, 0.0), ("1.1.03", 0.0, 400.0)}


def test_gasto_pago_y_anulacion(http):
    inicio = _ultimo(http)
    g = http.post("/api/v1/gastos/", json={
        "fecha": date.today().isoformat(), "tipo_comprobante": "ticket", "concepto": "Flete prueba",
        "categoria": "fletes", "monto": "250", "forma_pago": "transferencia"})
    assert g.status_code == 201, g.text
    gid = g.json()["id"]
    if g.json()["estado"] != "pagado":
        assert http.patch(f"/api/v1/gastos/{gid}/pagar").status_code == 200
    assert http.patch(f"/api/v1/gastos/{gid}/anular").status_code == 200
    asientos = _asientos_de(http, inicio)
    assert _lineas(asientos[0]) == {("5.2.03", 250.0, 0.0), ("2.1.01", 0.0, 250.0)}
    assert _lineas(asientos[1]) == {("2.1.01", 250.0, 0.0), ("1.1.02", 0.0, 250.0)}
    # Anular revierte gasto y pago: el saldo de la cuenta de gastos vuelve a cero
    sys = http.get("/api/v1/contabilidad/sumas-y-saldos").json()
    assert sys["total_debe"] == sys["total_haber"]


def test_exportar_diario_csv(http):
    r = http.get("/api/v1/contabilidad/diario.csv")
    assert r.status_code == 200 and "text/csv" in r.headers["content-type"]
    assert r.text.lstrip("﻿").startswith("Asiento;Fecha;Descripción;Cuenta")
