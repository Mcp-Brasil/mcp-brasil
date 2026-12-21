"""Tool functions for the Jurisprudência feature (STF, STJ, TST).

Rules (ADR-001):
    - tools.py NEVER makes HTTP directly — delegates to client.py
    - Returns formatted strings for LLM consumption

Source failures raise ``HttpClientError`` from the client and reach the caller
as a tool error. "Nenhum ... encontrado" is only returned when the court
answered and the result list was empty (issues #26 and #62).

O STJ vem dos espelhos de acórdãos do Portal de Dados Abertos do STJ
(``client_stj``): o SCON bloqueia clientes automatizados.
"""

from __future__ import annotations

from . import client, client_stj
from .constants import (
    DEFAULT_PAGE_SIZE,
    STJ_DADOS_ABERTOS_URL,
    STJ_MESES_MAX,
    STJ_MESES_PADRAO,
    STJ_SCON_URL,
)
from .schemas import BuscaSTJ, Jurisprudencia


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


def _cabecalho_stj(busca: BuscaSTJ) -> str:
    meses = ", ".join(busca.meses) or "—"
    linha = (
        f"Fonte: espelhos de acórdãos do Portal de Dados Abertos do STJ, meses {meses} "
        f"({busca.acordaos_lidos} acórdãos lidos; {', '.join(busca.orgaos)})."
    )
    if busca.orgaos_com_falha:
        linha += (
            f"\n⚠️ Não foi possível ler: {', '.join(busca.orgaos_com_falha)} "
            "(falha da fonte). O resultado pode estar incompleto."
        )
    return linha


async def buscar_jurisprudencia_stj(
    query: str,
    pagina: int = 1,
    tamanho: int = DEFAULT_PAGE_SIZE,
    orgao: str | None = None,
    meses: int = STJ_MESES_PADRAO,
) -> str:
    """Busca jurisprudência no Superior Tribunal de Justiça (STJ).

    Pesquisa os espelhos de acórdãos publicados pelo STJ no Portal de Dados
    Abertos (licença CC-BY), que cobrem os acórdãos de todos os órgãos
    julgadores desde maio de 2022, um arquivo por mês. A busca olha os
    `meses` mais recentes já publicados (o STJ publica o mês anterior por volta
    do dia 10). Para acórdãos mais antigos, use o SCON no navegador.

    Todos os termos precisam aparecer (sem diferenciar acento), "trecho entre
    aspas" busca a expressão exata e -termo exclui. Os resultados vêm dos que
    mais citam os termos para os que menos citam.

    Exemplos: "dano moral", '"plano de saúde" reajuste', "FGTS -prescrição".

    Args:
        query: Termos de busca.
        pagina: Página de resultados (default: 1).
        tamanho: Resultados por página (default: 10).
        orgao: Órgão julgador (ex.: "Terceira Turma", "Corte Especial",
            "Segunda Seção"). Default: todos.
        meses: Quantos meses mais recentes pesquisar, de 1 a 6 (default: 1).
            Cada mês a mais baixa cerca de 11 MB na primeira consulta.

    Returns:
        Lista de acórdãos com ementa, relator, órgão e data.
    """
    try:
        busca = await client_stj.buscar_stj(query, pagina, tamanho, orgao, meses)
    except ValueError as exc:
        return str(exc)

    cabecalho = _cabecalho_stj(busca)
    if not busca.resultados:
        if busca.total:
            return (
                f"A página {pagina} passou do fim: são {busca.total} acórdãos do STJ "
                f"para '{query}'.\n{cabecalho}"
            )
        dica = (
            f" Tente ampliar `meses` (até {STJ_MESES_MAX}) ou consulte {STJ_SCON_URL}."
            if meses < STJ_MESES_MAX
            else f" Para períodos anteriores consulte {STJ_SCON_URL}."
        )
        return f"Nenhum acórdão do STJ encontrado para '{query}'.{dica}\n{cabecalho}"

    lines = [
        f"**Jurisprudência STJ** — '{query}' (página {pagina}, "
        f"{busca.total} acórdãos encontrados):",
        cabecalho,
        "",
    ]
    for i, r in enumerate(busca.resultados, 1):
        lines.append(f"**{i}. {_identificacao(r)}**")
        lines.append(f"   Relator: {r.relator or '—'}")
        lines.append(f"   Julgamento: {r.data_julgamento or '—'}")
        if r.data_publicacao:
            lines.append(f"   Publicação: {r.data_publicacao}")
        lines.append(f"   Órgão: {r.orgao_julgador or '—'}")
        lines.append(f"   Ementa: {_format_ementa(r.ementa)}")
        if r.url:
            lines.append(f"   Processo: {r.url}")
        lines.append("")

    if pagina * tamanho < busca.total:
        lines.append(f"> Use `pagina={pagina + 1}` para ver mais resultados.")
    lines.append(f"> Dados: {STJ_DADOS_ABERTOS_URL} (CC-BY, Superior Tribunal de Justiça).")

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
    No STJ, que não publica os informativos em dados abertos, pesquisa os
    acórdãos do último mês (mesma fonte de buscar_jurisprudencia_stj).

    Args:
        tribunal: Tribunal (stf, stj, tst). Default: stf.
        query: Termos de busca (opcional no STF, obrigatório no STJ e no TST).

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
        if not query:
            return "Informe `query` para buscar no STJ (ex.: 'dano moral')."
        return await buscar_jurisprudencia_stj(query)
    else:
        return f"Tribunal '{tribunal}' não suportado. Use: stf, stj ou tst."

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
