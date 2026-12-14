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


# ── Etapa 1: precios editables, validez, versiones ──────────────────────────

def _item(producto_id, cantidad="1", precio=None):
    d = {"producto_id": producto_id, "cantidad": cantidad}
    if precio is not None:
        d["precio_unitario"] = precio
    return d


def test_precio_de_lista_y_precio_editado(http):
    cliente_id, producto_id = _cliente_y_producto(http)
    lista = http.post("/api/v1/precios/", json={"nombre": "Lista presupuestos", "tipo": "minorista"})
    assert lista.status_code == 201, lista.text
    lista_id = lista.json()["id"]
    r = http.put(f"/api/v1/precios/{lista_id}/items", json={"producto_id": producto_id, "precio": "200"})
    assert r.status_code in (200, 201), r.text
    assert http.patch(f"/api/v1/clientes/{cliente_id}", json={"lista_precios_id": lista_id}).status_code == 200

    # Sin precio: lo toma de la lista. Con precio: manda el del vendedor.
    pres = http.post("/api/v1/presupuestos/", json={
        "cliente_id": cliente_id, "items": [_item(producto_id, "2"), _item(producto_id, "1", "150")],
    }).json()
    precios = sorted(float(i["precio_unitario"]) for i in pres["items"])
    assert precios == [150.0, 200.0]
    assert float(pres["total"]) == 550.0


def test_validez_por_defecto_y_configurable(http):
    from datetime import date, timedelta
    cliente_id, producto_id = _cliente_y_producto(http)
    assert http.patch("/api/v1/config-negocio/", json={"validez_presupuesto_dias": 7}).status_code == 200
    pres = http.post("/api/v1/presupuestos/", json={
        "cliente_id": cliente_id, "items": [_item(producto_id, "1", "10")],
    }).json()
    assert pres["valido_hasta"] == (date.today() + timedelta(days=7)).isoformat()
    assert pres["vencido"] is False
    assert http.patch("/api/v1/config-negocio/", json={"validez_presupuesto_dias": 0}).status_code == 422
    http.patch("/api/v1/config-negocio/", json={"validez_presupuesto_dias": 15})


def test_borrador_se_edita_enviado_se_versiona(http):
    cliente_id, producto_id = _cliente_y_producto(http)
    v1 = http.post("/api/v1/presupuestos/", json={
        "cliente_id": cliente_id, "items": [_item(producto_id, "3", "100")],
    }).json()
    assert v1["version"] == 1 and v1["numero"] >= 1

    # En borrador se edita en el lugar
    r = http.put(f"/api/v1/presupuestos/{v1['id']}", json={"items": [_item(producto_id, "2", "100")]})
    assert r.status_code == 200, r.text
    assert float(r.json()["total"]) == 200.0 and r.json()["version"] == 1

    # Enviado ya no se edita: se crea la versión 2
    http.patch(f"/api/v1/presupuestos/{v1['id']}", json={"estado": "enviado"})
    assert http.put(f"/api/v1/presupuestos/{v1['id']}", json={"items": [_item(producto_id)]}).status_code == 400
    r = http.post(f"/api/v1/presupuestos/{v1['id']}/nueva-version",
                  json={"items": [_item(producto_id, "1", "90")], "observaciones": "Solo una unidad"})
    assert r.status_code == 201, r.text
    v2 = r.json()
    assert v2["numero"] == v1["numero"] and v2["version"] == 2
    assert v2["presupuesto_anterior_id"] == v1["id"] and v2["estado"] == "borrador"

    # La versión 1 queda reemplazada: no se aprueba ni aparece en el listado normal
    assert http.get(f"/api/v1/presupuestos/{v1['id']}").json()["estado"] == "reemplazado"
    assert http.post(f"/api/v1/presupuestos/{v1['id']}/aprobar").status_code == 400
    ids = [p["id"] for p in http.get("/api/v1/presupuestos/").json()]
    assert v2["id"] in ids and v1["id"] not in ids
    versiones = http.get(f"/api/v1/presupuestos/{v2['id']}/versiones").json()
    assert [p["version"] for p in versiones] == [1, 2]

    # Se aprueba entera la última versión
    r = http.post(f"/api/v1/presupuestos/{v2['id']}/aprobar")
    assert r.status_code == 200, r.text
    pedido = http.get(f"/api/v1/pedidos/{r.json()['pedido_id']}").json()
    assert float(pedido["total"]) == 90.0


def test_vencido_no_se_aprueba(http):
    cliente_id, producto_id = _cliente_y_producto(http)
    pres = http.post("/api/v1/presupuestos/", json={
        "cliente_id": cliente_id, "valido_hasta": "2020-01-01", "items": [_item(producto_id, "1", "10")],
    }).json()
    assert pres["vencido"] is True
    r = http.post(f"/api/v1/presupuestos/{pres['id']}/aprobar")
    assert r.status_code == 400 and "vencido" in r.json()["detail"]
    # Se retoma con una versión nueva, que vuelve a tener validez
    v2 = http.post(f"/api/v1/presupuestos/{pres['id']}/nueva-version",
                   json={"items": [_item(producto_id, "1", "12")]}).json()
    assert v2["vencido"] is False


def test_modo_venta_filtra_catalogo_y_ventas(crear_http):
    mixto = crear_http(modulos={"presupuestos": True})
    serv = mixto.post("/api/v1/productos/", json={"nombre": "Instalación", "tipo": "servicio"}).json()
    cli = mixto.post("/api/v1/clientes/", json={"razon_social": "Cliente modo venta"}).json()

    solo_prod = crear_http(modo_venta="productos", modulos={"presupuestos": True})
    tipos = {p["tipo"] for p in solo_prod.get("/api/v1/productos/").json()}
    assert tipos <= {"producto"}
    body = {"cliente_id": cli["id"], "items": [_item(serv["id"], "1", "10")]}
    assert solo_prod.post("/api/v1/pedidos/", json=body).status_code == 422
    assert solo_prod.post("/api/v1/presupuestos/", json=body).status_code == 422
