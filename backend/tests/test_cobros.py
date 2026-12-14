"""Entrega 2: cobros con forma de pago, venta de contado y deuda sin remito."""


def _setup(http, precio="100"):
    c = http.post("/api/v1/clientes/", json={"razon_social": "Cliente Cobros"}).json()
    p = http.post("/api/v1/productos/", json={"nombre": "Artículo cobros"}).json()
    ped = http.post("/api/v1/pedidos/", json={
        "cliente_id": c["id"], "items": [{"producto_id": p["id"], "cantidad": "2", "precio_unitario": precio}],
    })
    assert ped.status_code == 201, ped.text
    return c["id"], ped.json()


def _saldo(http, cliente_id):
    return float(http.get(f"/api/v1/cuentas-corrientes/cliente/{cliente_id}").json()["saldo_actual"])


def test_remito_genera_deuda_y_cobro_la_baja(http):
    cliente_id, ped = _setup(http)
    r = http.post("/api/v1/remitos/", json={"pedido_ids": [ped["id"]]})
    assert r.status_code == 201, r.text
    assert _saldo(http, cliente_id) == 200.0

    r = http.post("/api/v1/cobros/", json={"pedido_id": ped["id"], "monto": "50", "forma_pago": "transferencia"})
    assert r.status_code == 201, r.text
    assert _saldo(http, cliente_id) == 150.0
    p = http.get(f"/api/v1/pedidos/{ped['id']}").json()
    assert float(p["cobrado"]) == 50.0 and p["deuda_registrada"] is True

    # Sin monto: cobra lo que falta. No se puede cobrar de más.
    assert http.post("/api/v1/cobros/", json={"pedido_id": ped["id"], "monto": "999", "forma_pago": "efectivo"}).status_code == 400
    assert http.post("/api/v1/cobros/", json={"pedido_id": ped["id"], "forma_pago": "efectivo"}).status_code == 201
    assert _saldo(http, cliente_id) == 0.0


def test_venta_de_contado_no_duplica_deuda_con_el_remito(http):
    cliente_id, ped = _setup(http)
    assert http.post("/api/v1/cobros/", json={"pedido_id": ped["id"], "forma_pago": "efectivo"}).status_code == 201
    assert _saldo(http, cliente_id) == 0.0
    # El remito posterior no vuelve a generar deuda
    assert http.post("/api/v1/remitos/", json={"pedido_ids": [ped["id"]]}).status_code == 201
    assert _saldo(http, cliente_id) == 0.0


def test_anular_remito_devuelve_la_deuda(http):
    cliente_id, ped = _setup(http)
    rem = http.post("/api/v1/remitos/", json={"pedido_ids": [ped["id"]]}).json()
    assert _saldo(http, cliente_id) == 200.0
    assert http.patch(f"/api/v1/remitos/{rem['id']}", json={"estado": "anulado"}).status_code == 200
    assert _saldo(http, cliente_id) == 0.0
    # El pedido queda libre para un remito nuevo
    assert http.post("/api/v1/remitos/", json={"pedido_ids": [ped["id"]]}).status_code == 201
    assert _saldo(http, cliente_id) == 200.0


def test_sin_remitos_la_deuda_nace_al_entregar(crear_http):
    http = crear_http(modulos={"remitos": False, "cuentas_corrientes": False, "cheques": False})
    cliente_id, ped = _setup(http, "300")
    assert http.get("/api/v1/cuentas-corrientes/").status_code == 404  # módulo apagado
    assert http.patch(f"/api/v1/pedidos/{ped['id']}", json={"estado": "entregado"}).status_code == 200
    p = http.get(f"/api/v1/pedidos/{ped['id']}").json()
    assert p["deuda_registrada"] is True and float(p["cobrado"]) == 0
    r = http.post("/api/v1/cobros/", json={"pedido_id": ped["id"], "forma_pago": "cheque"})
    assert r.status_code == 201 and float(r.json()["monto"]) == 600.0
    cobros = http.get("/api/v1/cobros/", params={"cliente_id": cliente_id}).json()
    assert [c["forma_pago"] for c in cobros] == ["cheque"]


def test_cobro_a_cuenta_desde_cuenta_corriente(http):
    cliente_id, ped = _setup(http)
    http.post("/api/v1/remitos/", json={"pedido_ids": [ped["id"]]})
    cc = http.get(f"/api/v1/cuentas-corrientes/cliente/{cliente_id}").json()
    r = http.post(f"/api/v1/cuentas-corrientes/{cc['id']}/cobrar", json={"monto": "80", "forma_pago": "tarjeta"})
    assert r.status_code == 200, r.text
    assert float(r.json()["saldo_actual"]) == 120.0
    assert http.get("/api/v1/cobros/", params={"cliente_id": cliente_id}).json()[0]["forma_pago"] == "tarjeta"
    # forma de pago inválida
    assert http.post("/api/v1/cobros/", json={"cliente_id": cliente_id, "monto": "1", "forma_pago": "bitcoin"}).status_code == 422
