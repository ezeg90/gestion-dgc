"""Camino feliz de presupuestos: se crea, se envía y al aprobarlo genera el pedido."""


def _cliente_y_producto(http):
    c = http.post("/api/v1/clientes/", json={"razon_social": "Cliente Presupuesto SA"})
    assert c.status_code == 201, c.text
    p = http.post("/api/v1/productos/", json={"nombre": "Dispenser", "costo_unitario": "1000"})
    assert p.status_code == 201, p.text
    return c.json()["id"], p.json()["id"]


def test_presupuesto_aprobado_genera_pedido(http):
    cliente_id, producto_id = _cliente_y_producto(http)

    r = http.post("/api/v1/presupuestos/", json={
        "cliente_id": cliente_id,
        "forma_pago": "transferencia",
        "observaciones": "Entrega en local",
        "items": [{"producto_id": producto_id, "cantidad": "2", "precio_unitario": "1500.50"}],
    })
    assert r.status_code == 201, r.text
    pres = r.json()
    assert pres["estado"] == "borrador" and pres["pedido_id"] is None
    assert float(pres["total"]) == 3001.0

    r = http.patch(f"/api/v1/presupuestos/{pres['id']}", json={"estado": "enviado"})
    assert r.status_code == 200 and r.json()["estado"] == "enviado"

    r = http.post(f"/api/v1/presupuestos/{pres['id']}/aprobar", json={"fecha_entrega": "2030-01-15"})
    assert r.status_code == 200, r.text
    aprobado = r.json()
    assert aprobado["estado"] == "aprobado" and aprobado["pedido_id"]

    pedido = http.get(f"/api/v1/pedidos/{aprobado['pedido_id']}").json()
    assert pedido["cliente_id"] == cliente_id
    assert pedido["estado"] == "pendiente"
    assert pedido["forma_pago"] == "transferencia"
    assert pedido["fecha_entrega"] == "2030-01-15"
    assert float(pedido["total"]) == 3001.0
    assert len(pedido["items"]) == 1 and float(pedido["items"][0]["precio_unitario"]) == 1500.50

    # Un presupuesto aprobado no se aprueba dos veces ni se modifica
    assert http.post(f"/api/v1/presupuestos/{pres['id']}/aprobar").status_code == 400
    assert http.patch(f"/api/v1/presupuestos/{pres['id']}", json={"observaciones": "x"}).status_code == 400


def test_no_se_puede_aprobar_por_patch(http):
    cliente_id, producto_id = _cliente_y_producto(http)
    pres = http.post("/api/v1/presupuestos/", json={
        "cliente_id": cliente_id,
        "items": [{"producto_id": producto_id, "cantidad": "1", "precio_unitario": "10"}],
    }).json()
    assert http.patch(f"/api/v1/presupuestos/{pres['id']}", json={"estado": "aprobado"}).status_code == 422


def test_presupuesto_rechazado_no_se_aprueba(http):
    cliente_id, producto_id = _cliente_y_producto(http)
    pres = http.post("/api/v1/presupuestos/", json={
        "cliente_id": cliente_id,
        "items": [{"producto_id": producto_id, "cantidad": "1", "precio_unitario": "10"}],
    }).json()
    http.patch(f"/api/v1/presupuestos/{pres['id']}", json={"estado": "rechazado"})
    assert http.post(f"/api/v1/presupuestos/{pres['id']}/aprobar").status_code == 400
    assert len(http.get("/api/v1/presupuestos/", params={"estado": "rechazado"}).json()) >= 1
