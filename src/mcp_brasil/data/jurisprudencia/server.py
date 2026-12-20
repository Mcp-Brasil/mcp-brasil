"""Jurisprudência feature server — registers tools, resources, and prompts.

This file only registers components. Zero business logic (ADR-001 rule #4).
"""

from fastmcp import FastMCP

from .prompts import analise_tema, pesquisa_jurisprudencial
from .resources import info_api, operadores_busca, tribunais_superiores
from .tools import (
    buscar_informativos,
    buscar_jurisprudencia_stf,
    buscar_jurisprudencia_tst,
    buscar_repercussao_geral,
    buscar_sumulas,
)

mcp = FastMCP("mcp-brasil-jurisprudencia")

# Tools (5)
# buscar_jurisprudencia_stj não é registrada: o SCON do STJ bloqueia clientes
# automatizados com desafio do Cloudflare (HTTP 403, issue #26). Para religar,
# ache uma fonte de busca viável e volte a registrar a tool.
mcp.tool(buscar_jurisprudencia_stf, tags={"busca", "jurisprudencia", "stf"})
mcp.tool(buscar_jurisprudencia_tst, tags={"busca", "jurisprudencia", "tst", "trabalhista"})
mcp.tool(buscar_sumulas, tags={"busca", "sumulas", "stf"})
mcp.tool(buscar_repercussao_geral, tags={"busca", "repercussao-geral", "stf"})
mcp.tool(buscar_informativos, tags={"busca", "informativos", "jurisprudencia"})

# Resources
mcp.resource("data://tribunais-superiores", mime_type="application/json")(tribunais_superiores)
mcp.resource("data://operadores-busca", mime_type="application/json")(operadores_busca)
mcp.resource("data://info-api", mime_type="application/json")(info_api)

# Prompts
mcp.prompt(pesquisa_jurisprudencial)
mcp.prompt(analise_tema)
