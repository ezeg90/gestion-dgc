from uuid import UUID
from typing import Annotated, Dict, Literal, Optional
from pydantic import AfterValidator, BaseModel, EmailStr, Field
from datetime import datetime

Rol = Literal["admin", "administracion", "ventas", "consulta"]
Email = Annotated[EmailStr, AfterValidator(str.lower)]
Nombre = Annotated[str, Field(min_length=1, max_length=150)]


class UsuarioCreate(BaseModel):
    nombre: Nombre
    email: Email
    rol: Rol = "ventas"
    # Sin contraseña, el sistema genera una temporal y la devuelve una sola vez
    password: Optional[str] = None


class UsuarioUpdate(BaseModel):
    nombre: Optional[Nombre] = None
    email: Optional[Email] = None
    rol: Optional[Rol] = None
    activo: Optional[bool] = None


class UsuarioOut(BaseModel):
    id: UUID
    nombre: str
    email: str
    rol: str
    activo: bool
    clave_temporal: bool
    created_at: datetime

    class Config:
        from_attributes = True


class UsuarioConClaveOut(UsuarioOut):
    password_temporal: Optional[str] = None


class LoginRequest(BaseModel):
    email: Email
    password: str = Field(max_length=200)


class CambioPasswordRequest(BaseModel):
    actual: str = Field(max_length=200)
    nueva: str = Field(max_length=200)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    usuario: UsuarioOut
    permisos: Dict[str, str]  # {modulo: "ver" | "editar"}: el panel oculta el resto
