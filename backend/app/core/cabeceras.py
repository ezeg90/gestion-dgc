"""Cabeceras de seguridad HTTP para todas las respuestas."""

# El panel usa scripts y estilos en línea; connect-src 'self' impide que un
# script inyectado mande datos a otro servidor. El panel abierto desde otro
# origen (GitHub Pages) no pasa por acá.
CSP = "; ".join((
    "default-src 'self'",
    "script-src 'self' 'unsafe-inline'",
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
    "font-src 'self' https://fonts.gstatic.com",
    "img-src 'self' data: blob:",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
))


class CabecerasSeguridadMiddleware:
    """Middleware ASGI puro (no altera las respuestas en streaming)."""

    def __init__(self, app, produccion: bool):
        self.app = app
        self.produccion = produccion

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        ruta = scope.get("path") or ""
        nuevas = [
            (b"x-content-type-options", b"nosniff"),
            (b"x-frame-options", b"DENY"),
            (b"referrer-policy", b"no-referrer"),
            (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
        ]
        if self.produccion:
            nuevas.append((b"strict-transport-security", b"max-age=31536000"))
        if ruta not in ("/docs", "/redoc"):  # Swagger carga de un CDN; solo existe en desarrollo
            nuevas.append((b"content-security-policy", CSP.encode()))

        async def _send(message):
            if message["type"] == "http.response.start":
                propias = list(message.get("headers") or [])
                # Datos del negocio: que no queden en cachés del navegador ni intermedias
                if ruta.startswith(("/api/", "/c/")) and not any(k.lower() == b"cache-control" for k, _ in propias):
                    propias.append((b"cache-control", b"no-store"))
                message = {**message, "headers": propias + nuevas}
            await send(message)

        await self.app(scope, receive, _send)
