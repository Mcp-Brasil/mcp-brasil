"""Tool functions for the Jurisprudência feature (STF, STJ, TST).

Rules (ADR-001):
    - tools.py NEVER makes HTTP directly — delegates to client.py
    - Returns formatted strings for LLM consumption

Source failures raise ``HttpClientError`` from the client and reach the caller
as a tool error. "Nenhum ... encontrado" is only returned when the court
answered and the result list was empty (issues #26 and #62).

A busca no STJ não é exposta: o SCON bloqueia clientes automatizados
(ver ``constants.STJ_INDISPONIVEL``).
"""

from __future__ import annotations

from mcp_brasil.exceptions import HttpClientError

from . import client
from .constants import DEFAULT_PAGE_SIZE, STJ_INDISPONIVEL
from .schemas import Jurisprudencia


def _identificacao(r: Jurisprudencia) -> str:
    """Classe + número, sem repetir a classe quando o número já a traz ("HC 123")."""
    numero = (r.numero_processo or "").strip()
    classe = (r.classe or "").strip()
    if classe and not numero.startswith(classe):
        return f"{classe} {numero}".strip()
    return numero or classe


def _format_ementa(ementa: str | None, max_len: int = 300) -> str:
    """Truncate ementa for table display."""
    if not ementa:
        return "—"
    text = ementa.strip().replace("\n", " ")
    if len(text) > max_len:
        return text[:max_len] + "..."
    return text


async def buscar_jurisprudencia_stf(
    query: str,
    pagina: int = 1,
    tamanho: int = DEFAULT_PAGE_SIZE,
) -> str:
    """Busca jurisprudência no Supremo Tribunal Federal (STF).

    Pesquisa acórdãos do STF por ementa, tema ou termos jurídicos.
    Suporta operadores: E, OU, NÃO, aspas para expressão exata,
    ~ para busca fuzzy, $ para curinga.

    Exemplos: "direito E privacidade", "súmula vinculante", "ADPF 153".

    Args:
        query: Termos de busca (suporta operadores lógicos).
        pagina: Página de resultados (default: 1).
        tamanho: Resultados por página (default: 10).

    Returns:
        Lista de acórdãos com ementa, relator e data.
    """
    resultados = await client.buscar_stf(query, pagina, tamanho)
    if not resultados:
        return f"Nenhum acórdão do STF encontrado para '{query}'."

    lines = [f"**Jurisprudência STF** — '{query}' (página {pagina}):\n"]
    for i, r in enumerate(resultados, 1):
        lines.append(f"**{i}. {_identificacao(r)}**")
        lines.append(f"   Relator: {r.relator or '—'}")
        lines.append(f"   Julgamento: {r.data_julgamento or '—'}")
        lines.append(f"   Órgão: {r.orgao_julgador or '—'}")
        lines.append(f"   Ementa: {_format_ementa(r.ementa)}")
        if r.url:
            lines.append(f"   Link: {r.url}")
        lines.append("")

    if len(resultados) >= tamanho:
        lines.append(f"> Use `pagina={pagina + 1}` para ver mais resultados.")

    return "\n".join(lines)


async def buscar_jurisprudencia_tst(
    query: str,
    pagina: int = 1,
    tamanho: int = DEFAULT_PAGE_SIZE,
) -> str:
    """Busca jurisprudência no Tribunal Superior do Trabalho (TST).

    Pesquisa acórdãos do TST por ementa ou termos trabalhistas. Todos os
    termos precisam aparecer; a consulta inteira entre aspas busca a
    expressão exata.

    Exemplos: "horas extras", "dano moral trabalhista", "FGTS".

    Args:
        query: Termos de busca.
        pagina: Página de resultados (default: 1).
        tamanho: Resultados por página (default: 10).

    Returns:
        Lista de acórdãos com ementa, relator e data.
    """
    resultados = await client.buscar_tst(query, pagina, tamanho)
    if not resultados:
        return f"Nenhum acórdão do TST encontrado para '{query}'."

    lines = [f"**Jurisprudência TST** — '{query}' (página {pagina}):\n"]
    for i, r in enumerate(resultados, 1):
        lines.append(f"**{i}. {_identificacao(r)}**")
        lines.append(f"   Relator: {r.relator or '—'}")
        lines.append(f"   Julgamento: {r.data_julgamento or '—'}")
        lines.append(f"   Órgão: {r.orgao_julgador or '—'}")
        lines.append(f"   Ementa: {_format_ementa(r.ementa)}")
        if r.url:
            lines.append(f"   Link: {r.url}")
        lines.append("")

    if len(resultados) >= tamanho:
        lines.append(f"> Use `pagina={pagina + 1}` para ver mais resultados.")

    return "\n".join(lines)


async def buscar_sumulas(
    tribunal: str = "stf",
    query: str | None = None,
) -> str:
    """Busca súmulas dos tribunais superiores.

    Pesquisa súmulas do STF (incluindo vinculantes). Sem filtro, lista as
    mais recentes.

    Args:
        tribunal: Tribunal (stf). Default: stf.
        query: Filtro por texto da súmula (opcional), ex.: "prisão", "vinculante".

    Returns:
        Lista de súmulas com número e enunciado.
    """
    if tribunal.lower() != "stf":
        return "Busca de súmulas atualmente disponível apenas para o STF."

    sumulas = await client.buscar_sumulas_stf(query)
    if not sumulas:
        msg = "Nenhuma súmula encontrada"
        if query:
            msg += f" para '{query}'"
        return msg + "."

    lines = [f"**Súmulas {tribunal.upper()}** ({len(sumulas)} resultados):\n"]
    for s in sumulas:
        vinc = " [VINCULANTE]" if s.vinculante else ""
        lines.append(f"**Súmula {s.numero or '?'}{vinc}**")
        lines.append(f"  {_format_ementa(s.enunciado, 500)}")
        if s.situacao:
            lines.append(f"  Situação: {s.situacao}")
        lines.append("")

    return "\n".join(lines)


async def buscar_repercussao_geral(
    query: str | None = None,
    tema: int | None = None,
) -> str:
    """Busca temas de repercussão geral do STF.

    Repercussão geral são temas que o STF reconhece como relevantes
    e cuja decisão se aplica a todos os processos similares. Traz os temas
    com tese fixada, do mais recente para o mais antigo.

    Args:
        query: Busca por texto no tema (opcional).
        tema: Número do tema específico (opcional).

    Returns:
        Lista de temas com tese fixada e situação.
    """
    temas = await client.buscar_repercussao_geral(query, tema)
    if not temas:
        msg = "Nenhum tema de repercussão geral encontrado"
        if query:
            msg += f" para '{query}'"
        if tema:
            msg += f" (tema {tema})"
        return msg + "."

    lines = [f"**Repercussão Geral STF** ({len(temas)} temas):\n"]
    for t in temas:
        lines.append(f"**Tema {t.numero_tema or '?'}:** {t.titulo or '—'}")
        lines.append(f"  Relator: {t.relator or '—'}")
        lines.append(f"  Leading case: {t.leading_case or '—'}")
        lines.append(f"  Situação: {t.situacao or '—'}")
        if t.tese:
            lines.append(f"  Tese: {_format_ementa(t.tese, 400)}")
        lines.append("")

    return "\n".join(lines)


async def buscar_informativos(
    tribunal: str = "stf",
    query: str | None = None,
) -> str:
    """Busca informativos de jurisprudência dos tribunais superiores.

    Informativos são resumos periódicos das decisões mais relevantes.
    No STF, pesquisa a base de informativos (sem termo, traz os mais recentes).
    No TST, pesquisa os acórdãos pelo termo informado.
    O STJ está indisponível (o SCON bloqueia clientes automatizados).

    Args:
        tribunal: Tribunal (stf, tst). Default: stf.
        query: Termos de busca (opcional no STF, obrigatório no TST).

    Returns:
        Lista de decisões relevantes dos informativos.
    """
    tribunal_lower = tribunal.lower()

    if tribunal_lower == "stf":
        resultados = await client.buscar_informativos_stf(query)
    elif tribunal_lower == "tst":
        if not query:
            return "Informe `query` para buscar no TST (ex.: 'horas extras')."
        resultados = await client.buscar_tst(query)
    elif tribunal_lower == "stj":
        raise HttpClientError(STJ_INDISPONIVEL)
    else:
        return f"Tribunal '{tribunal}' não suportado. Use: stf ou tst."

    if not resultados:
        alvo = f" para '{query}'" if query else ""
        return f"Nenhum informativo encontrado no {tribunal.upper()}{alvo}."

    lines = [f"**Informativos {tribunal.upper()}** ({len(resultados)} resultados):\n"]
    for i, r in enumerate(resultados, 1):
        lines.append(f"**{i}. {_identificacao(r)}**")
        if r.decisao and tribunal_lower == "stf":
            lines.append(f"   {r.decisao}")
        lines.append(f"   Relator: {r.relator or '—'}")
        lines.append(f"   Julgamento: {r.data_julgamento or '—'}")
        lines.append(f"   Ementa: {_format_ementa(r.ementa)}")
        if r.url:
            lines.append(f"   Link: {r.url}")
        lines.append("")

    return "\n".join(lines)
