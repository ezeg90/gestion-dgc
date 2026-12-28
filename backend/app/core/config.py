from pathlib import Path
from typing import List, Optional

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> raíz del repo (en Docker: /srv)
REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    DATABASE_URL: str
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480
    ENVIRONMENT: str = "development"

    # ── Multi-cliente ─────────────────────────────────────────
    # Id del cliente: se carga clientes/<CLIENTE_ID>.yaml. Vacío = configuración por defecto.
    CLIENTE_ID: str = ""
    CLIENTES_DIR: Path = REPO_ROOT / "clientes"

    # Orígenes permitidos para CORS, separados por coma. El panel servido
    # por la propia API (/panel) no necesita estar acá (mismo origen).
    CORS_ORIGINS: str = (
        "https://ezeg90.github.io,http://localhost:3000,"
        "http://localhost:5173,http://localhost:8080"
    )

    # Versión desplegada (tag de la imagen). La pone el CI al construir la imagen;
    # el tablero de clientes la lee de /health para saber quién está al día.
    APP_VERSION: str = "dev"
    # Render la define sola en servicios creados desde el repo (caso DGC)
    RENDER_GIT_COMMIT: str = ""
    # Render define RENDER=true: aunque falte ENVIRONMENT, se trata como producción
    RENDER: bool = False

    # Carpeta del panel web que sirve la API en /panel
    PANEL_DIR: Path = REPO_ROOT / "docs"

    # Primer usuario admin: se crea al arrancar solo si la tabla usuarios está vacía
    ADMIN_EMAIL: Optional[str] = None
    ADMIN_PASSWORD: Optional[str] = None
    ADMIN_NOMBRE: str = "Administrador"

    @property
    def es_produccion(self) -> bool:
        return self.ENVIRONMENT == "production" or self.RENDER

    @property
    def secret_key_debil(self) -> bool:
        return len(self.SECRET_KEY) < 32 or self.SECRET_KEY.startswith("cambiar_por")

    @property
    def version(self) -> str:
        """Versión desplegada: la de la imagen, o el commit si Render compiló desde el repo."""
        if self.APP_VERSION == "dev" and self.RENDER_GIT_COMMIT:
            return f"sha-{self.RENDER_GIT_COMMIT[:7]}"
        return self.APP_VERSION

    @property
    def cors_origins_list(self) -> List[str]:
        origenes = [o.strip().rstrip("/") for o in self.CORS_ORIGINS.split(",") if o.strip()]
        if self.es_produccion:  # los de desarrollo no tienen nada que hacer en un cliente
            origenes = [o for o in origenes if not o.startswith("http://localhost")]
        return origenes


settings = Settings()
