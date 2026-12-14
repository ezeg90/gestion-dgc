"""Configuración por cliente (clientes/<id>.yaml).

Cada instancia del sistema corre para un solo cliente. La variable de entorno
CLIENTE_ID elige el archivo; si no está definida se usa la configuración por
defecto (modo mixto, todos los módulos salvo presupuestos).
"""
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Literal, Optional

import yaml
from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import settings

ModoVenta = Literal["productos", "servicios", "mixto"]

# Módulos que se pueden prender/apagar por cliente y su valor por defecto.
# Usuarios, clientes, categorías, productos, precios, pedidos y configuración
# son el núcleo y siempre están activos.
MODULOS_OPCIONALES: Dict[str, bool] = {
    "presupuestos": False,
    "remitos": True,
    "cuentas_corrientes": True,
    "cheques": True,
    "proveedores": True,
    "gastos": True,
    "reportes": True,
    "contabilidad": True,
}


class Emisor(BaseModel):
    """Datos del negocio que se imprimen en presupuestos, pedidos y remitos."""
    model_config = ConfigDict(extra="forbid")

    razon_social:  Optional[str] = None
    rubro:         Optional[str] = None
    direccion:     Optional[str] = None
    localidad:     Optional[str] = None
    cuit:          Optional[str] = None
    condicion_iva: Optional[str] = None
    telefono:      Optional[str] = None
    email:         Optional[str] = None


class ClienteConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = "default"
    nombre: str = "Sistema de Gestión"
    modo_venta: ModoVenta = "mixto"
    modulos: Dict[str, bool] = Field(default_factory=dict)
    cors_origins: List[str] = Field(default_factory=list)
    emisor: Emisor = Field(default_factory=Emisor)
    # Logo del cliente: archivo dentro de clientes/logos/ (png, jpg o svg)
    logo: Optional[str] = None
    # Datos de operación (los usan los workflows y el tablero, no la API)
    url: Optional[str] = None             # URL pública del panel/API del cliente
    render_servicio: Optional[str] = None  # nombre del servicio en Render si no es sgi-<id>

    @field_validator("modulos")
    @classmethod
    def _validar_modulos(cls, v: Dict[str, bool]) -> Dict[str, bool]:
        desconocidos = set(v) - set(MODULOS_OPCIONALES)
        if desconocidos:
            raise ValueError(
                f"Módulos desconocidos: {sorted(desconocidos)}. "
                f"Válidos: {sorted(MODULOS_OPCIONALES)}"
            )
        return v

    def model_post_init(self, __context) -> None:
        # Completa los módulos no mencionados con su valor por defecto
        self.modulos = {**MODULOS_OPCIONALES, **self.modulos}

    def modulo_activo(self, nombre: str) -> bool:
        return self.modulos.get(nombre, True)

    @property
    def tipos_permitidos(self) -> List[str]:
        return {
            "productos": ["producto"],
            "servicios": ["servicio"],
            "mixto": ["producto", "servicio"],
        }[self.modo_venta]

    @property
    def tipo_por_defecto(self) -> str:
        return "servicio" if self.modo_venta == "servicios" else "producto"


def cargar_cliente_config(cliente_id: Optional[str] = None, directorio: Optional[Path] = None) -> ClienteConfig:
    cliente_id = settings.CLIENTE_ID if cliente_id is None else cliente_id
    if not cliente_id:
        return ClienteConfig()
    directorio = directorio or settings.CLIENTES_DIR
    ruta = Path(directorio) / f"{cliente_id}.yaml"
    if not ruta.is_file():
        raise RuntimeError(f"No existe la configuración del cliente '{cliente_id}' ({ruta})")
    with ruta.open(encoding="utf-8") as f:
        datos = yaml.safe_load(f) or {}
    datos.setdefault("id", cliente_id)
    if datos["id"] != cliente_id:
        raise RuntimeError(f"{ruta}: el id '{datos['id']}' no coincide con el nombre del archivo")
    return ClienteConfig(**datos)


@lru_cache
def get_cliente_config() -> ClienteConfig:
    return cargar_cliente_config()


def get_cliente(request: Request) -> ClienteConfig:
    """Dependency: configuración del cliente con la que se creó la app."""
    return getattr(request.app.state, "cliente", None) or get_cliente_config()


def ruta_logo(cliente: ClienteConfig) -> Optional[Path]:
    if not cliente.logo:
        return None
    ruta = (Path(settings.CLIENTES_DIR) / "logos" / cliente.logo).resolve()
    base = (Path(settings.CLIENTES_DIR) / "logos").resolve()
    if base not in ruta.parents or not ruta.is_file():
        return None
    return ruta
