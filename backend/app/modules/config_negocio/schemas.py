from typing import Optional
from decimal import Decimal
from pydantic import BaseModel, Field


class ConfigNegocioOut(BaseModel):
    nombre_fantasia: Optional[str] = None
    aplica_iva:      bool
    tasa_iva:        Decimal
    validez_presupuesto_dias: int = 15

    class Config:
        from_attributes = True


class ConfigNegocioUpdate(BaseModel):
    nombre_fantasia: Optional[str] = None
    aplica_iva:      Optional[bool] = None
    tasa_iva:        Optional[Decimal] = None
    validez_presupuesto_dias: Optional[int] = Field(None, ge=1, le=365)