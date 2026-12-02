"""Pydantic models for INPE data responses (Queimadas CSV + TerraBrasilis WFS)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class FocoQueimada(BaseModel):
    """Foco de queimada detectado por satélite (BD Queimadas / INPE)."""

    id: str = ""
    latitude: float = 0.0
    longitude: float = 0.0
    data_hora: str = ""
    satelite: str = ""
    municipio: str = ""
    estado: str = ""
    bioma: str = ""
    dias_sem_chuva: int | None = None
    precipitacao: float | None = Field(default=None, description="Precipitação estimada (mm)")
    risco_fogo: float | None = None
    frp: float | None = Field(default=None, description="Fire Radiative Power (MW)")


class AlertaDeter(BaseModel):
    """Alerta de desmatamento DETER (TerraBrasilis WFS)."""

    id: str = ""
    data: str = ""
    area_km2: float = 0.0
    municipio: str = ""
    estado: str = ""
    bioma: str = ""
    classe: str = ""
    satelite: str = ""
    sensor: str = ""


class DadosProdes(BaseModel):
    """Registro anual de desmatamento PRODES (TerraBrasilis WFS)."""

    ano: int = 0
    bioma: str = ""
    area_km2: float = 0.0
    estado: str = ""
    municipio: str = ""
    classe: str = ""
    satelite: str = ""


class Satelite(BaseModel):
    """Satélite de monitoramento ambiental utilizado pelo INPE."""

    nome: str
    descricao: str = ""
