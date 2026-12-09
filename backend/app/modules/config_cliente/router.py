from typing import Dict, List

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.cliente_config import ClienteConfig, get_cliente

router = APIRouter(prefix="/config-cliente", tags=["Configuración"])


class ConfigClienteOut(BaseModel):
    id: str
    nombre: str
    modo_venta: str
    tipos_permitidos: List[str]
    modulos: Dict[str, bool]


@router.get("/", response_model=ConfigClienteOut)
def obtener_config_cliente(c: ClienteConfig = Depends(get_cliente)):
    """Configuración pública de la instancia: el panel la usa para mostrar
    solo los módulos activos. No requiere login (no expone datos sensibles)."""
    return ConfigClienteOut(
        id=c.id, nombre=c.nombre, modo_venta=c.modo_venta,
        tipos_permitidos=c.tipos_permitidos, modulos=c.modulos,
    )
