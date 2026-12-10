# Imagen única para todos los clientes. La configuración de cada uno
# (CLIENTE_ID, DATABASE_URL, SECRET_KEY, ...) va por variables de entorno.
FROM python:3.12-slim

# Versión de la imagen (sha corto del commit); la expone /health.
ARG APP_VERSION=dev
ENV APP_VERSION=${APP_VERSION} \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

WORKDIR /srv/backend

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ /srv/backend/
COPY clientes/ /srv/clientes/
COPY docs/index.html /srv/docs/index.html

RUN useradd --create-home --uid 10001 app && chown -R app /srv
USER app

EXPOSE 8000

# Al arrancar: migraciones (+ admin inicial si corresponde) y luego la API.
# Render inyecta $PORT.
CMD ["sh", "-c", "python -m app.bootstrap && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
