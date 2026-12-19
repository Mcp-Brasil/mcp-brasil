"""Tool functions for the Encontra CEP feature.

Rules (ADR-001):
    - tools.py NEVER makes HTTP directly — delegates to client.py
    - Returns formatted strings for LLM consumption
"""

from __future__ import annotations

from fastmcp import Context

from mcp_brasil._shared.formatting import format_number_br
from mcp_brasil.exceptions import HttpClientError

from . import client
from .constants import DOCUMENTACAO_URL
from .schemas import PontoProximo


def _formatar_pontos(titulo: str, pontos: list[PontoProximo]) -> list[str]:
    if not pontos:
        return [f"**{titulo}:** nenhum registro a até 500 m"]
    linhas = [f"**{titulo}:**"]
    for p in pontos:
        tipo = f" ({p.tipo})" if p.tipo else ""
        dist = f" — ~{p.distancia_m} m" if p.distancia_m is not None else ""
        linhas.append(f"- {p.nome}{tipo}{dist}")
    return linhas


async def consultar_cep_detalhado(cep: str, ctx: Context) -> str:
    """Consulta um CEP com endereço, coordenadas e entorno (escolas e saúde).

    Além de logradouro, bairro, município, UF e código IBGE, retorna a
    latitude/longitude do centro do CEP (CNEFE/Censo 2022), o raio que
    contém metade dos endereços, a contagem de endereços do Censo 2022 e
    até 3 escolas e 3 unidades de saúde a até 500 m. Use quando precisar
    de localização ou contexto do entorno; para só o endereço, qualquer
    consulta de CEP simples basta.

    Args:
        cep: CEP com 8 dígitos, com ou sem hífen (ex: 01310100 ou 01310-100).

    Returns:
        Endereço, localização e pontos próximos, com as fontes dos dados.
    """
    await ctx.info(f"Consultando CEP {cep} no Encontra CEP...")
    try:
        info = await client.consultar_cep(cep)
    except ValueError as exc:
        return str(exc)
    except HttpClientError as exc:
        if "HTTP 404" in str(exc):
            return f"CEP {cep} não encontrado no Encontra CEP."
        return f"Não foi possível consultar o CEP {cep} no Encontra CEP agora. Detalhe: {exc}"

    end = info.endereco
    mun = info.municipio
    linhas = [
        f"**CEP:** {info.cep_formatado or info.cep}",
        f"**Logradouro:** {(end and end.logradouro) or 'N/A'}",
    ]
    if end and end.complemento:
        linhas.append(f"**Complemento:** {end.complemento}")
    linhas += [
        f"**Bairro:** {(end and end.bairro) or 'N/A'}",
        f"**Município/UF:** {mun.nome}/{mun.uf}",
        f"**Código IBGE:** {mun.ibge or 'N/A'}",
    ]
    if info.localizacao:
        loc = info.localizacao
        raio = f" (metade dos endereços em ~{loc.raio_m} m)" if loc.raio_m else ""
        linhas.append(f"**Coordenadas:** {loc.lat}, {loc.lon}{raio}")
    if info.enderecos_censo_2022 is not None:
        linhas.append(
            f"**Endereços no Censo 2022:** {format_number_br(info.enderecos_censo_2022, 0)}"
        )
    linhas += _formatar_pontos("Escolas próximas", info.escolas)
    linhas += _formatar_pontos("Unidades de saúde próximas", info.saude)
    if info.fontes:
        linhas.append("**Fontes:** " + "; ".join(info.fontes))
    linhas.append(f"Fonte: Encontra CEP — {DOCUMENTACAO_URL}")
    return "\n".join(linhas)
