"""Límite de peticiones por IP: frena robots que recorren la API o prueban links al azar.

Cuenta en memoria, en ventanas de un minuto. Alcanza porque cada cliente corre
en una sola instancia; con varias, cada una contaría por su lado.
El bloqueo por contraseñas mal puestas es aparte (app/modules/usuarios/intentos.py).
"""
import json
import time
from typing import Dict, Tuple

from app.core.auditoria import ip_cliente

VENTANA = 60
# (prefijo de ruta, peticiones por minuto): gana el primero que coincide.
# El general es amplio porque un negocio entero puede salir por la misma IP.
LIMITES = (
    ("/api/v1/usuarios/login", 30),
    ("/c/", 60),
    ("/api/", 600),
)


class LimitePeticionesMiddleware:
    def __init__(self, app, limites=LIMITES):
        self.app = app
        self.limites = limites
        self.cuentas: Dict[Tuple[str, str], int] = {}
        self.ventana = 0

    def _excedido(self, ip: str, ruta: str) -> bool:
        limite = next(((p, n) for p, n in self.limites if ruta.startswith(p)), None)
        if limite is None:
            return False
        ventana = int(time.time() // VENTANA)
        if ventana != self.ventana:  # al cambiar de minuto se olvida todo: la memoria no crece
            self.ventana, self.cuentas = ventana, {}
        clave = (ip, limite[0])
        self.cuentas[clave] = self.cuentas.get(clave, 0) + 1
        return self.cuentas[clave] > limite[1]

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not self._excedido(ip_cliente(scope) or "?", scope.get("path") or ""):
            await self.app(scope, receive, send)
            return
        espera = VENTANA - int(time.time() % VENTANA)
        cuerpo = json.dumps({"detail": f"Demasiadas peticiones seguidas. Probá de nuevo en {espera} segundos"},
                            ensure_ascii=False).encode()
        await send({"type": "http.response.start", "status": 429, "headers": [
            (b"content-type", b"application/json"), (b"retry-after", str(espera).encode())]})
        await send({"type": "http.response.body", "body": cuerpo})
