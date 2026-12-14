"""Entrega 3: cartera de cheques recibidos."""
from datetime import date, timedelta


def _cheque(monto="500", dias=3, numero="00012345"):
    return {
        "tipo": "fisico", "banco": "Banco Nación", "sucursal": "Centro", "numero": numero,
        "cuit_librador": "20-11111111-1", "librador": "Juan Pérez", "monto": monto,
        "fecha_emision": date.today().isoformat(),
        "fecha_pago": (date.today() + timedelta(days=dias)).isoformat(),
    }


def _pedido(http, precio="250"):
    c = http.post("/api/v1/clientes/", json={"razon_social": "Cliente Cheques"}).json()
    p = http.post("/api/v1/productos/", json={"nombre": "Artículo cheques"}).json()
    ped = http.post("/api/v1/pedidos/", json={
        "cliente_id": c["id"], "items": [{"producto_id": p["id"], "cantidad": "2", "precio_unitario": precio}],
    }).json()
    return c["id"], ped


def _saldo(http, cliente_id):
    return float(http.get(f"/api/v1/cuentas-corrientes/cliente/{cliente_id}").json()["saldo_actual"])


def test_cobro_con_cheque_entra_a_cartera(http):
    cliente_id, ped = _pedido(http)
    # Sin datos del cheque no se acepta
    assert http.post("/api/v1/cobros/", json={"pedido_id": ped["id"], "forma_pago": "cheque"}).status_code == 422
    # Monto distinto al del cheque tampoco
    assert http.post("/api/v1/cobros/", json={
        "pedido_id": ped["id"], "forma_pago": "cheque", "monto": "100", "cheque": _cheque("500")}).status_code == 422

    r = http.post("/api/v1/cobros/", json={"pedido_id": ped["id"], "forma_pago": "cheque", "cheque": _cheque("500")})
    assert r.status_code == 201, r.text
    assert _saldo(http, cliente_id) == 0.0
    cartera = http.get("/api/v1/cheques-recibidos/", params={"cliente_id": cliente_id}).json()
    assert len(cartera) == 1 and cartera[0]["estado"] == "en_cartera"
    assert cartera[0]["cobro_id"] == r.json()["id"]
    alertas = http.get("/api/v1/cheques-recibidos/alertas").json()
    assert cartera[0]["id"] in [c["id"] for c in alertas["para_depositar"]]


def test_deposito_y_rechazo_vuelve_la_deuda(http):
    cliente_id, ped = _pedido(http)
    http.post("/api/v1/cobros/", json={"pedido_id": ped["id"], "forma_pago": "cheque", "cheque": _cheque("500")})
    cheque = http.get("/api/v1/cheques-recibidos/", params={"cliente_id": cliente_id}).json()[0]
    url = f"/api/v1/cheques-recibidos/{cheque['id']}/estado"
    assert http.patch(url, json={"estado": "acreditado"}).status_code == 400  # primero se deposita
    r = http.patch(url, json={"estado": "depositado"})
    assert r.status_code == 200 and r.json()["fecha_deposito"] == date.today().isoformat()
    assert http.patch(url, json={"estado": "rechazado"}).status_code == 200
    assert _saldo(http, cliente_id) == 500.0


def test_endoso_a_proveedor(http):
    cliente_id, ped = _pedido(http)
    http.post("/api/v1/cobros/", json={"pedido_id": ped["id"], "forma_pago": "cheque", "cheque": _cheque("500")})
    cheque = http.get("/api/v1/cheques-recibidos/", params={"cliente_id": cliente_id}).json()[0]
    url = f"/api/v1/cheques-recibidos/{cheque['id']}/estado"
    assert http.patch(url, json={"estado": "endosado"}).status_code == 422
    prov = http.post("/api/v1/proveedores/", json={"nombre": "Proveedor endoso"})
    assert prov.status_code == 201, prov.text
    r = http.patch(url, json={"estado": "endosado", "proveedor_id": prov.json()["id"]})
    assert r.status_code == 200 and r.json()["proveedor_id"] == prov.json()["id"]


def test_cobro_con_cheque_desde_cuenta_corriente(http):
    cliente_id, ped = _pedido(http)
    http.post("/api/v1/remitos/", json={"pedido_ids": [ped["id"]]})
    cc = http.get(f"/api/v1/cuentas-corrientes/cliente/{cliente_id}").json()
    r = http.post(f"/api/v1/cuentas-corrientes/{cc['id']}/cobrar",
                  json={"monto": "300", "forma_pago": "cheque", "cheque": _cheque("300", numero="999")})
    assert r.status_code == 200, r.text
    assert float(r.json()["saldo_actual"]) == 200.0
    assert len(http.get("/api/v1/cheques-recibidos/", params={"cliente_id": cliente_id}).json()) == 1


def test_sin_modulo_cheques_no_hay_cartera(crear_http):
    http = crear_http(modulos={"cheques": False})
    assert http.get("/api/v1/cheques-recibidos/").status_code == 404
