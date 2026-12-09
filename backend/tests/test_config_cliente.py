"""Configuración por cliente: carga de clientes/<id>.yaml, módulos y modo de venta."""
from pathlib import Path

import pytest
import yaml

from app.core.cliente_config import ClienteConfig, MODULOS_OPCIONALES, cargar_cliente_config
from app.core.config import settings


def test_sin_cliente_id_usa_configuracion_por_defecto():
    c = cargar_cliente_config("")
    assert c.modo_venta == "mixto"
    assert c.modulos == MODULOS_OPCIONALES
    assert c.modulo_activo("presupuestos") is False


def test_carga_demo_yaml():
    c = cargar_cliente_config("demo")
    assert c.id == "demo"
    assert c.modulo_activo("presupuestos") is True
    assert c.modulo_activo("remitos") is True  # no nombrado: toma el default


def test_todos_los_yaml_del_repo_son_validos():
    archivos = [p for p in Path(settings.CLIENTES_DIR).glob("*.yaml") if not p.name.startswith("_")]
    assert archivos, "no hay clientes configurados"
    for p in archivos:
        cargar_cliente_config(p.stem)


def test_plantilla_es_valida():
    datos = yaml.safe_load((Path(settings.CLIENTES_DIR) / "_plantilla.yaml").read_text(encoding="utf-8"))
    ClienteConfig(**datos)


def test_errores_claros(tmp_path):
    with pytest.raises(RuntimeError, match="No existe"):
        cargar_cliente_config("no_existe", tmp_path)
    (tmp_path / "x.yaml").write_text("modo_venta: mixto\nmodulos:\n  facturacion: true\n")
    with pytest.raises(ValueError, match="Módulos desconocidos"):
        cargar_cliente_config("x", tmp_path)
    (tmp_path / "y.yaml").write_text("modo_venta: alquiler\n")
    with pytest.raises(ValueError):
        cargar_cliente_config("y", tmp_path)


def test_endpoint_config_cliente(crear_http):
    http = crear_http(id="acme", nombre="ACME", modo_venta="servicios", modulos={"cheques": False})
    r = http.get("/api/v1/config-cliente/")
    assert r.status_code == 200
    body = r.json()
    assert body["nombre"] == "ACME"
    assert body["tipos_permitidos"] == ["servicio"]
    assert body["modulos"]["cheques"] is False


def test_modulos_apagados_no_exponen_endpoints(crear_http):
    http = crear_http(modulos={"presupuestos": False, "cheques": False})
    assert http.get("/api/v1/presupuestos/").status_code == 404
    assert http.get("/api/v1/cheques/").status_code == 404
    assert http.get("/api/v1/pedidos/").status_code == 200  # núcleo siempre activo


def test_modo_servicios(crear_http):
    http = crear_http(modo_venta="servicios")
    r = http.post("/api/v1/productos/", json={"nombre": "Mantenimiento mensual", "unidad_medida": "trabajo"})
    assert r.status_code == 201, r.text
    assert r.json()["tipo"] == "servicio"  # tipo por defecto según el modo
    r = http.post("/api/v1/productos/", json={"nombre": "Bidón 20L", "tipo": "producto"})
    assert r.status_code == 422


def test_modo_productos_y_mixto(crear_http):
    prod = crear_http(modo_venta="productos")
    assert prod.post("/api/v1/productos/", json={"nombre": "Soda", "tipo": "servicio"}).status_code == 422
    r = prod.post("/api/v1/productos/", json={"nombre": "Soda"})
    assert r.status_code == 201 and r.json()["tipo"] == "producto"
    mixto = crear_http(modo_venta="mixto")
    assert mixto.post("/api/v1/productos/", json={"nombre": "Instalación", "tipo": "servicio"}).status_code == 201
