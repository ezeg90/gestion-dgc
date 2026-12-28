from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import DataError

from app.core.config import settings
from app.core.auditoria import AuditoriaMiddleware
from app.core.cabeceras import CabecerasSeguridadMiddleware
from app.core.limites import LimitePeticionesMiddleware
from app.core.permisos import autorizar
from typing import Optional

from app.core.cliente_config import ClienteConfig, get_cliente_config

# Importar TODOS los modelos para que SQLAlchemy los registre al arrancar
import app.models  # noqa: F401

# Routers
from app.modules.usuarios.router import router as usuarios_router
from app.modules.clientes.router import router as clientes_router
from app.modules.categorias.router import router as categorias_router
from app.modules.productos.router import router as productos_router
from app.modules.precios.router import router as precios_router
from app.modules.pedidos.router import router as pedidos_router
from app.modules.remitos.router import router as remitos_router
from app.modules.cuentas_corrientes.router import router as cuentas_router
from app.modules.cheques.router import router as cheques_router
from app.modules.cheques.recibidos_router import router as cheques_recibidos_router
from app.modules.proveedores.router import router as proveedores_router
from app.modules.gastos.router import router as gastos_router
from app.modules.config_negocio.router import router as config_negocio_router
from app.modules.reportes.router import router as reportes_router
from app.modules.presupuestos.router import router as presupuestos_router
from app.modules.config_cliente.router import router as config_cliente_router
from app.modules.auditoria.router import router as auditoria_router
from app.modules.cobros.router import router as cobros_router
from app.modules.contabilidad.router import router as contabilidad_router
from app.modules.comprobantes.router import router as comprobantes_router, publico as comprobantes_publico
from app.modules.importacion.router import router as importacion_router
from app.modules.respaldo.router import router as respaldo_router


def create_app(cliente: Optional[ClienteConfig] = None) -> FastAPI:
    """Arma la app para un cliente (por defecto, el de CLIENTE_ID)."""
    cliente = cliente or get_cliente_config()

    app = FastAPI(
        title=f"{cliente.nombre} — API",
        description="API REST para gestión de distribución, clientes y finanzas",
        version="1.0.0",
        docs_url=None if settings.es_produccion else "/docs",
        redoc_url=None if settings.es_produccion else "/redoc",
        openapi_url=None if settings.es_produccion else "/openapi.json",
    )

    # CORS: orígenes de la variable CORS_ORIGINS + los del yaml del cliente.
    # El panel servido en /panel es del mismo origen y no lo necesita.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(set(settings.cors_origins_list) | {o.rstrip("/") for o in cliente.cors_origins}),
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(AuditoriaMiddleware)
    app.add_middleware(LimitePeticionesMiddleware)
    app.add_middleware(CabecerasSeguridadMiddleware, produccion=settings.es_produccion)

    @app.exception_handler(DataError)
    def dato_invalido(request: Request, exc: DataError):
        """Un id mal formado o un texto más largo que la columna es un pedido inválido, no una caída."""
        return JSONResponse({"detail": "Hay un dato con formato inválido o demasiado largo"}, status_code=422)

    def incluir(router, modulo: Optional[str] = None):
        """modulo: qué permiso exige (app/core/permisos.py). None: el router resuelve su propio acceso."""
        deps = [Depends(autorizar(modulo))] if modulo else []
        app.include_router(router, prefix="/api/v1", dependencies=deps)

    # Núcleo: siempre activo
    for r in (usuarios_router, config_negocio_router, config_cliente_router,
              auditoria_router, importacion_router, respaldo_router):
        incluir(r)
    for r, permiso in (
        (clientes_router, "clientes"), (categorias_router, "catalogo"), (productos_router, "catalogo"),
        (precios_router, "catalogo"), (pedidos_router, "pedidos"), (cobros_router, "cobros"),
        (comprobantes_router, "comprobantes"),
    ):
        incluir(r, permiso)

    app.include_router(comprobantes_publico)  # /c/{token}: comprobante compartido, sin login

    # Módulos opcionales: se activan desde clientes/<id>.yaml. módulo -> [(router, permiso)]
    MODULOS = {
        "remitos": [(remitos_router, "remitos")],
        "cuentas_corrientes": [(cuentas_router, "cuentas")],
        "cheques": [(cheques_router, "cheques_emitidos"), (cheques_recibidos_router, "cheques_recibidos")],
        "proveedores": [(proveedores_router, "proveedores")],
        "gastos": [(gastos_router, "gastos")],
        "reportes": [(reportes_router, "reportes")],
        "presupuestos": [(presupuestos_router, "presupuestos")],
        "contabilidad": [(contabilidad_router, "contabilidad")],
    }
    for nombre, routers in MODULOS.items():
        if cliente.modulo_activo(nombre):
            for r, permiso in routers:
                incluir(r, permiso)

    # Panel web servido por la misma API (sin hosting aparte ni CORS)
    if (settings.PANEL_DIR / "index.html").is_file():
        app.mount("/panel", StaticFiles(directory=settings.PANEL_DIR, html=True), name="panel")
    app.state.cliente = cliente

    @app.get("/health", tags=["Health"])
    def health_check():
        return {"status": "ok", "version": settings.version, "cliente": cliente.id}

    @app.get("/", include_in_schema=False)
    def raiz():
        return RedirectResponse(url="/panel/")

    return app


app = create_app()
