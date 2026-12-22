"""Roles y permisos.

Cada router se registra en app/main.py con el nombre de su módulo y pasa por
autorizar(modulo): leer (GET) pide nivel "ver"; cualquier otra cosa, "editar".
Lo que no está en la tabla está prohibido, así un módulo nuevo nace cerrado
hasta que se decide quién lo usa. El panel recibe la misma tabla en el login
para ocultar lo que el rol no puede usar, pero quien decide es siempre la API.

Solo del administrador (require_admin en su router): usuarios, configuración
del negocio, auditoría, importación y copia de seguridad.
"""
from typing import Dict

from fastapi import Depends, HTTPException, Request, status

from app.core.dependencies import get_current_user

ROLES: Dict[str, str] = {
    "admin": "Administrador",
    "administracion": "Administración",
    "ventas": "Ventas",
    "consulta": "Solo consulta",
}

MODULOS = (
    "clientes", "catalogo", "pedidos", "presupuestos", "remitos", "comprobantes",
    "cobros", "cuentas", "cheques_recibidos", "cheques_emitidos",
    "proveedores", "gastos", "reportes", "contabilidad",
    # Permisos puntuales dentro de un módulo
    "ajustes_cuenta",  # ajuste manual, límite y estado de una cuenta corriente
    "costos",          # costo de los productos
)

_VER, _EDITAR = "ver", "editar"

PERMISOS: Dict[str, Dict[str, str]] = {
    "admin": {m: _EDITAR for m in MODULOS},
    "administracion": {m: _EDITAR for m in MODULOS},
    "ventas": {
        "clientes": _EDITAR, "catalogo": _VER, "pedidos": _EDITAR, "presupuestos": _EDITAR,
        "remitos": _EDITAR, "comprobantes": _EDITAR, "cobros": _EDITAR, "cuentas": _EDITAR,
        "cheques_recibidos": _VER,
    },
    "consulta": {m: _VER for m in MODULOS},
}


def puede(rol: str, modulo: str, nivel: str = _VER) -> bool:
    otorgado = PERMISOS.get(rol, {}).get(modulo)
    return otorgado == _EDITAR or (otorgado == _VER and nivel == _VER)


def autorizar(modulo: str):
    """Dependency para un router o endpoint: exige permiso sobre el módulo según el método HTTP."""
    if modulo not in MODULOS:
        raise ValueError(f"Módulo sin permisos definidos: {modulo}")

    def _autorizar(request: Request, usuario=Depends(get_current_user)):
        nivel = _VER if request.method in ("GET", "HEAD") else _EDITAR
        if not puede(usuario.rol, modulo, nivel):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Tu usuario no tiene permiso para esta acción")
        return usuario

    return _autorizar
