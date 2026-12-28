# Sistema de Gestión DGC

API REST para gestión de distribución, clientes y finanzas.

## Stack

- **Backend**: FastAPI + Python 3.12
- **Base de datos**: PostgreSQL 16 (Render)
- **ORM**: SQLAlchemy 2.0 + Alembic
- **Auth**: JWT con python-jose
- **Deploy**: imagen Docker en Render; el panel lo sirve la misma API en `/panel`

## Estructura

```
backend/
├── app/
│   ├── core/           # config, BD, auth, dependencies
│   └── modules/        # un módulo por dominio de negocio
│       ├── usuarios/
│       ├── clientes/
│       ├── productos/
│       ├── precios/
│       ├── pedidos/
│       ├── rutas/
│       ├── remitos/
│       ├── cobranzas/
│       ├── cuentas_corrientes/
│       ├── cheques/
│       ├── proveedores/
│       └── gastos/
├── Dockerfile
└── requirements.txt
```

## Multi-cliente

Una sola imagen Docker sirve a todos los clientes. Cada instancia (un servicio
web + una base Postgres en la cuenta de Render del cliente) se configura con
variables de entorno:

| Variable | Para qué |
|---|---|
| `DATABASE_URL` | Base del cliente |
| `SECRET_KEY` | Clave para firmar los tokens (una por cliente) |
| `CLIENTE_ID` | Elige `clientes/<id>.yaml` (modo de venta y módulos) |
| `CORS_ORIGINS` | Orígenes extra separados por coma (el panel en `/panel` no lo necesita) |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | Primer usuario admin, se crea solo si no hay usuarios |
| `ENVIRONMENT` | `production` oculta `/docs` |

Al arrancar, el contenedor corre `python -m app.bootstrap` (migraciones con
Alembic y admin inicial) y luego la API. Una base creada antes de las
migraciones se marca en la revisión inicial sin tocar datos.

- Panel web: cada cliente usa el panel que sirve **su propia API** en
  `https://<servicio-del-cliente>/panel/` (o su dominio). La raíz redirige ahí.
  El panel toma la API del mismo origen y muestra el nombre del cliente de
  `clientes/<id>.yaml`, así que no hay URLs fijas. La copia de GitHub Pages
  queda solo para desarrollo: pide la URL de la API y recuerda la última.
- Salud: `GET /health` (incluye la versión desplegada). Configuración pública del cliente: `GET /api/v1/config-cliente/`.
- Alta de un cliente: copiar `clientes/_plantilla.yaml` como `clientes/<id>.yaml`.
- Imagen: `ghcr.io/ezeg90/gestion-dgc` (`sha-xxxxxxx` en cada push a `main`, `v1.2.3` con cada tag).
- Alta, versiones, rollback y tablero de clientes: ver [operacion/README.md](operacion/README.md).

### Migraciones

```bash
cd backend
alembic revision --autogenerate -m "descripcion"   # después de cambiar un modelo
alembic upgrade head
```

Sumar los modelos nuevos a `app/models.py`. Un test falla si los modelos y las
migraciones no coinciden.

### Tests

Necesitan un Postgres de pruebas (se borra su esquema `public`):

```bash
cd backend
DATABASE_URL=postgresql://test_user:test_pass@localhost:5432/test_db pytest
```

## Levantar en local (Windows)

```bash
# 1. Clonar el repo
git clone https://github.com/ezeg90/gestion-dgc.git
cd gestion-dgc/backend

# 2. Crear entorno virtual
python -m venv .venv
.venv\Scripts\activate

# 3. Instalar dependencias
pip install -r requirements-dev.txt

# 4. Configurar variables de entorno
copy .env.example .env
# Editar .env con tus credenciales de Render

# 5. Levantar el servidor
uvicorn app.main:app --reload
```

Documentación disponible en: http://localhost:8000/docs

## Deploy en Render

Servicio web de tipo **imagen existente** con `ghcr.io/ezeg90/gestion-dgc:latest`
y las variables de la tabla de arriba. No hace falta build ni start command:
la imagen ya corre migraciones y levanta la API en `$PORT`.
