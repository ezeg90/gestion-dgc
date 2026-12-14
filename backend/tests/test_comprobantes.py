"""Entrega 5: comprobantes imprimibles con datos del negocio y links para compartir por WhatsApp."""
from app.modules.comprobantes.router import telefono_whatsapp


def _pedido(http, telefono="0351 15-123-4567"):
    c = http.post("/api/v1/clientes/", json={"razon_social": "Cliente <Comprobante>", "telefono": telefono}).json()
    p = http.post("/api/v1/productos/", json={"nombre": "Artículo comprobante"}).json()
    return c, http.post("/api/v1/pedidos/", json={
        "cliente_id": c["id"], "items": [{"producto_id": p["id"], "cantidad": "1.5", "precio_unitario": "1234.5"}],
    }).json()


def test_telefono_whatsapp():
    assert telefono_whatsapp("0351 15-123-4567") == "5493511234567"
    assert telefono_whatsapp("+54 9 351 123-4567") == "5493511234567"
    assert telefono_whatsapp("3564508470") == "5493564508470"
    assert telefono_whatsapp("123") is None and telefono_whatsapp(None) is None


def test_pedido_imprimible_con_datos_del_emisor(crear_http):
    http = crear_http(nombre="Negocio Prueba", emisor={"razon_social": "Negocio Prueba SRL", "cuit": "30-1-9"})
    _, ped = _pedido(http)
    r = http.get(f"/api/v1/comprobantes/pedido/{ped['id']}")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    html = r.text
    assert "Negocio Prueba SRL" in html and "CUIT 30-1-9" in html
    assert "$1.851,75" in html            # 1,5 x 1.234,50 con formato argentino
    assert "Cliente &lt;Comprobante&gt;" in html  # escapado
    assert "Don Gim" not in html            # nada fijo de otro cliente


def test_presupuesto_imprime_validez(http):
    c, ped = _pedido(http)
    pres = http.post("/api/v1/presupuestos/", json={
        "cliente_id": c["id"], "items": [{"producto_id": ped["items"][0]["producto_id"], "cantidad": "1", "precio_unitario": "10"}],
    }).json()
    html = http.get(f"/api/v1/comprobantes/presupuesto/{pres['id']}").text
    assert "Validez de este presupuesto: 15 días" in html


def test_compartir_por_whatsapp_y_link_publico(http):
    _, ped = _pedido(http)
    r = http.post(f"/api/v1/comprobantes/pedido/{ped['id']}/compartir")
    assert r.status_code == 200, r.text
    enlace = r.json()
    assert enlace["whatsapp_url"].startswith("https://wa.me/5493511234567?text=")
    token_path = enlace["url"].split("://", 1)[1].split("/", 1)[1]
    # El link público se ve sin login
    anonimo = http.get("/" + token_path, headers={"Authorization": ""})
    assert anonimo.status_code == 200 and "PEDIDO" in anonimo.text
    assert http.get("/c/token-inventado").status_code == 404
    # Sin login no se ve el comprobante por la API
    assert http.get(f"/api/v1/comprobantes/pedido/{ped['id']}", headers={"Authorization": ""}).status_code in (401, 403)


def test_remito_imprimible(http):
    _, ped = _pedido(http)
    rem = http.post("/api/v1/remitos/", json={"pedido_ids": [ped["id"]]}).json()
    html = http.get(f"/api/v1/comprobantes/remito/{rem['id']}").text
    assert "Documento no válido como factura" in html and rem["numero"] in html
