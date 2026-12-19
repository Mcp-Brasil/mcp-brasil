"""Encontra CEP feature server — registers tools only.

This file only registers components. Zero business logic (ADR-001 rule #4).
"""

from fastmcp import FastMCP

from .tools import consultar_cep_detalhado

mcp = FastMCP("mcp-brasil-encontracep")

# Tools (1)
mcp.tool(consultar_cep_detalhado, tags={"consulta", "cep", "endereco", "geolocalizacao"})
