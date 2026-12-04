"""Pydantic schemas for the Encontra CEP feature."""

from __future__ import annotations

from pydantic import BaseModel, Field


class Endereco(BaseModel):
    """Logradouro, complemento e bairro (DNE/Correios)."""

    logradouro: str | None = None
    complemento: str | None = None
    bairro: str | None = None


class Municipio(BaseModel):
    """Município do CEP."""

    nome: str
    uf: str = Field(description="Sigla do estado (UF)")
    ibge: int | None = Field(default=None, description="Código IBGE do município")


class Localizacao(BaseModel):
    """Ponto central do CEP (CNEFE/Censo 2022)."""

    lat: float
    lon: float
    raio_m: int | None = Field(
        default=None,
        alias="raioM",
        description="Raio em metros que contém metade dos endereços do CEP",
    )


class PontoProximo(BaseModel):
    """Escola ou unidade de saúde próxima ao CEP."""

    nome: str
    tipo: str | None = None
    distancia_m: int | None = Field(default=None, alias="distanciaM")
    mesmo_cep: bool | None = Field(default=None, alias="mesmoCep")
    lat: float | None = None
    lon: float | None = None


class CepInfo(BaseModel):
    """Resposta completa da consulta de CEP."""

    cep: str
    cep_formatado: str | None = Field(default=None, alias="cepFormatado")
    endereco: Endereco | None = None
    municipio: Municipio
    localizacao: Localizacao | None = None
    enderecos_censo_2022: int | None = Field(default=None, alias="enderecosCenso2022")
    escolas: list[PontoProximo] = Field(default_factory=list)
    saude: list[PontoProximo] = Field(default_factory=list)
    fontes: list[str] = Field(default_factory=list)
