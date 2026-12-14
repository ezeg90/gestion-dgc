from typing import Dict, List

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.core.cliente_config import ClienteConfig, get_cliente, ruta_logo

router = APIRouter(prefix="/config-cliente", tags=["Configuración"])


class ConfigClienteOut(BaseModel):
    id: str
    nombre: str
    modo_venta: str
    tipos_permitidos: List[str]
    modulos: Dict[str, bool]
    tiene_logo: bool = False


@router.get("/", response_model=ConfigClienteOut)
def obtener_config_cliente(c: ClienteConfig = Depends(get_cliente)):
    """Configuración pública de la instancia: el panel la usa para mostrar
    solo los módulos activos. No requiere login (no expone datos sensibles)."""
    return ConfigClienteOut(
        id=c.id, nombre=c.nombre, modo_venta=c.modo_venta,
        tipos_permitidos=c.tipos_permitidos, modulos=c.modulos,
        tiene_logo=ruta_logo(c) is not None,
    )


@router.get("/logo", include_in_schema=False)
def logo(c: ClienteConfig = Depends(get_cliente)):
    """Logo del negocio (público: se muestra en comprobantes compartidos)."""
    ruta = ruta_logo(c)
    if not ruta:
        raise HTTPException(status_code=404, detail="Este cliente no tiene logo cargado")
    return FileResponse(ruta, headers={"Cache-Control": "public, max-age=3600"})
