import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from passlib.context import CryptContext

from app.core.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


# Se compara contra este hash cuando el email no existe, para que la respuesta
# tarde lo mismo y no se pueda averiguar qué emails tienen usuario.
_HASH_SENUELO = pwd_context.hash(secrets.token_urlsafe(16))


def verificar_o_simular(plain_password: str, hashed_password: Optional[str]) -> bool:
    ok = verify_password(plain_password, hashed_password or _HASH_SENUELO)
    return ok and hashed_password is not None


MIN_PASSWORD = 10
_COMUNES = {
    "1234567890", "0123456789", "12345678910", "123456789a", "contraseña", "contrasena1", "contraseña1",
    "contraseña123", "contrasena123", "password12", "password123", "qwertyuiop", "administrador", "argentina1",
    "argentina123", "bocajuniors", "riverplate", "holahola123", "abcdefghij", "abc1234567",
}


def problema_password(password: str, email: str = "") -> Optional[str]:
    """Motivo por el que no se acepta la contraseña, o None si está bien.
    Se pide largo y que no sea obvia, no combinaciones de símbolos (NIST SP 800-63B)."""
    p = password.lower()
    if len(password) < MIN_PASSWORD:
        return f"La contraseña tiene que tener al menos {MIN_PASSWORD} caracteres"
    if len(password.encode()) > 72:  # bcrypt ignora lo que sigue
        return "La contraseña es demasiado larga (máximo 72 caracteres)"
    usuario = email.split("@")[0].lower()
    if p in _COMUNES or len(set(p)) < 5 or (len(usuario) >= 4 and usuario in p):
        return "La contraseña es muy fácil de adivinar. Probá con una frase de tres o cuatro palabras"
    return None


def generar_password_temporal() -> str:
    letras = "abcdefghjkmnpqrstuvwxyz23456789"  # sin caracteres que se confunden al dictarla
    return "-".join("".join(secrets.choice(letras) for _ in range(4)) for _ in range(4))


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_access_token(token: str) -> Optional[dict]:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        return payload
    except jwt.PyJWTError:
        return None
