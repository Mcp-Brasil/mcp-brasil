"""Tool functions for DOU (Diário Oficial da União) — federal.

Rules (ADR-001):
    - tools.py NEVER makes HTTP directly — delegates to client_dou.py
    - Returns formatted strings for LLM consumption

Fonte: portal de pesquisa da Imprensa Nacional (pesquisa.in.gov.br), que
indexa as páginas das edições. Cada resultado é uma página do DOU com um
trecho do texto e o link para a página (issue #22).
"""

from __future__ import annotations

from fastmcp import Context

from mcp_brasil.exceptions import HttpClientError

from . import client_dou
from .schemas import PublicacaoDOU, ResultadoDOU


def _erro_fonte_indisponivel(exc: HttpClientError) -> str:
    """Format a source-outage error for LLM consumption.

    Distinct from "no results" messages: an outage must never look like
    an empty search, otherwise endpoint removals go unnoticed (issue #22).
    """
    return (
        "A fonte DOU (portal de pesquisa da Imprensa Nacional, pesquisa.in.gov.br) "
        f"está indisponível no momento. Detalhe: {exc} "
        "Isso indica instabilidade ou mudança no portal da Imprensa Nacional, "
        "não ausência de resultados. Tente novamente mais tarde."
    )


def _formatar_hits(
    resultado: ResultadoDOU, pagina: int, max_trecho: int = 400, cabecalho: str = ""
) -> str:
    por_pagina = len(resultado.publicacoes)
    lines = [cabecalho or f"**Total:** {resultado.total} páginas do DOU com o termo\n"]
    if resultado.aviso:
        lines.append(f"*{resultado.aviso}*\n")
    inicio = pagina * 10
    for i, p in enumerate(resultado.publicacoes, inicio + 1):
        lines.extend(_formatar_hit(i, p, max_trecho))
    if resultado.total > inicio + por_pagina:
        lines.append(
            f"*Mostrando {inicio + 1} a {inicio + por_pagina} de {resultado.total}. "
            f"Use pagina={pagina + 1} para mais resultados.*"
        )
    return "\n".join(lines)


def _formatar_hit(i: int, p: PublicacaoDOU, max_trecho: int) -> list[str]:
    lines = [f"### {i}. {p.titulo or 'Página do DOU'}"]
    if p.resumo:
        trecho = p.resumo if len(p.resumo) <= max_trecho else p.resumo[:max_trecho] + "..."
        lines.append(f"> {trecho}")
    if p.url:
        lines.append(f"[Abrir a página no DOU]({p.url})")
    lines.append("")
    return lines


async def dou_buscar(
    termo: str,
    ctx: Context,
    secao: str = "TODOS",
    periodo: str = "MES",
    orgao: str | None = None,
    tipo: str | None = None,
    campo: str = "TUDO",
    pagina: int = 0,
) -> str:
    """Busca texto no Diário Oficial da União (federal).

    Pesquisa no texto integral das edições do DOU: leis, decretos, portarias,
    nomeações, licitações, contratos e demais atos federais. Cada resultado é
    uma página de edição que contém o termo, com um trecho e o link da página.
    Use aspas para expressão exata (ex.: '"liquidação extrajudicial"').

    Args:
        termo: Texto para buscar (nome, CNPJ, assunto, número de lei).
        secao: Seção do DOU — SECAO_1, SECAO_2, SECAO_3, EDICAO_EXTRA, TODOS.
        periodo: Período até hoje — DIA, SEMANA, MES (30 dias), ANO (desde 1º/jan).
        orgao: Nome do órgão (opcional); entra na busca como expressão exata.
        tipo: Tipo de ato (opcional, ex: "Portaria"); entra como expressão exata.
        campo: Mantido por compatibilidade; a busca é sempre no texto integral.
        pagina: Página de resultados (0-indexada, 10 por página).

    Returns:
        Páginas do DOU com o termo, com trecho e link.
    """
    await ctx.info(f"Buscando no DOU: '{termo}' (seção={secao}, período={periodo})")
    try:
        resultado = await client_dou.buscar_dou(
            termo=termo,
            secao=secao,
            periodo=periodo,
            orgao=orgao,
            tipo_publicacao=tipo,
            campo=campo,
            pagina=pagina,
        )
    except ValueError as exc:
        return str(exc)
    except HttpClientError as exc:
        return _erro_fonte_indisponivel(exc)
    await ctx.info(f"{resultado.total} páginas encontradas no DOU")

    if not resultado.publicacoes:
        if resultado.total and pagina > 0:
            return f"Não há página {pagina} de resultados ({resultado.total} no total)."
        return f"Nenhuma publicação encontrada no DOU para '{termo}' ({periodo})."
    return _formatar_hits(resultado, pagina)


async def dou_edicao_do_dia(
    data: str,
    ctx: Context,
    secao: str = "TODOS",
) -> str:
    """Lista as edições do DOU publicadas numa data.

    Mostra cada jornal do dia (Seções 1, 2 e 3 e edições extras) com o número
    da edição, a quantidade de páginas e o link para ler. Útil para
    monitoramento diário; para achar atos específicos, use dou_buscar.

    Args:
        data: Data da edição no formato YYYY-MM-DD.
        secao: Filtra por seção — SECAO_1, SECAO_2, SECAO_3, EDICAO_EXTRA, TODOS.

    Returns:
        Edições do dia com páginas e links.
    """
    await ctx.info(f"Listando edições do DOU de {data} (seção={secao})")
    try:
        edicoes = await client_dou.listar_edicoes(data)
    except ValueError as exc:
        return str(exc)
    except HttpClientError as exc:
        return _erro_fonte_indisponivel(exc)

    filtro = secao.upper()
    if filtro == "EDICAO_EXTRA":
        edicoes = [e for e in edicoes if "Extra" in e.nome]
    elif filtro.startswith("SECAO_"):
        numero = filtro.removeprefix("SECAO_")
        edicoes = [e for e in edicoes if f"Seção {numero}" in e.nome]

    if not edicoes:
        return f"Nenhuma edição do DOU publicada em {data} (seção={secao})."

    lines = [f"**Edições do DOU de {data}** ({len(edicoes)}):\n"]
    for e in edicoes:
        paginas = f"{e.paginas} páginas" if e.paginas else "páginas: —"
        lines.append(f"- **{e.nome}** — edição {e.edicao or '—'}, {paginas}: {e.url}")
    lines.append("\n*Para achar atos dessas edições, use dou_buscar com o termo e a data.*")
    return "\n".join(lines)


async def dou_buscar_por_orgao(
    orgao: str,
    ctx: Context,
    periodo: str = "MES",
    secao: str = "TODOS",
) -> str:
    """Busca páginas do DOU que citam um órgão.

    Procura o nome do órgão como expressão exata no texto das edições.
    Útil para monitorar ministérios, agências e autarquias.

    Args:
        orgao: Nome do órgão (ex: "Ministério da Saúde", "Banco Central do Brasil").
        periodo: Período até hoje — DIA, SEMANA, MES, ANO.
        secao: Seção do DOU (SECAO_1, SECAO_2, SECAO_3, EDICAO_EXTRA, TODOS).

    Returns:
        Páginas do DOU que citam o órgão, com trecho e link.
    """
    await ctx.info(f"Buscando publicações de '{orgao}' no DOU ({periodo})")
    try:
        resultado = await client_dou.buscar_dou(
            termo="", secao=secao, periodo=periodo, orgao=orgao
        )
    except ValueError as exc:
        return str(exc)
    except HttpClientError as exc:
        return _erro_fonte_indisponivel(exc)
    await ctx.info(f"{resultado.total} páginas citam '{orgao}'")

    if not resultado.publicacoes:
        return f"Nenhuma publicação de '{orgao}' encontrada no período ({periodo})."
    cabecalho = f"**{orgao}** — {resultado.total} páginas do DOU ({periodo})\n"
    return _formatar_hits(resultado, 0, max_trecho=300, cabecalho=cabecalho)


async def dou_buscar_avancado(
    ctx: Context,
    termo: str = "",
    secao: str = "TODOS",
    orgao: str | None = None,
    tipo: str | None = None,
    campo: str = "TUDO",
    data_inicio: str | None = None,
    data_fim: str | None = None,
    pagina: int = 0,
) -> str:
    """Busca avançada no DOU com filtros combinados.

    Combina texto, seção, órgão, tipo de ato e intervalo de datas. O portal
    só busca dentro de um mesmo ano: intervalos que cruzam 1º de janeiro são
    limitados ao ano da data final.

    Args:
        termo: Texto para buscar (pode ficar vazio se houver órgão ou tipo).
        secao: Seção do DOU — SECAO_1, SECAO_2, SECAO_3, EDICAO_EXTRA, TODOS.
        orgao: Nome do órgão (opcional); entra como expressão exata.
        tipo: Tipo de ato (opcional, ex: "Portaria"); entra como expressão exata.
        campo: Mantido por compatibilidade; a busca é sempre no texto integral.
        data_inicio: Data inicial YYYY-MM-DD (opcional; sem datas, busca no ano).
        data_fim: Data final YYYY-MM-DD (opcional).
        pagina: Página de resultados (0-indexada, 10 por página).

    Returns:
        Páginas do DOU filtradas, com trecho e link.
    """
    filtros = []
    if termo:
        filtros.append(f"termo='{termo}'")
    if orgao:
        filtros.append(f"órgão='{orgao}'")
    if tipo:
        filtros.append(f"tipo='{tipo}'")
    if data_inicio:
        filtros.append(f"de {data_inicio}")
    if data_fim:
        filtros.append(f"até {data_fim}")
    desc = ", ".join(filtros) if filtros else "todos"
    await ctx.info(f"Busca avançada no DOU: {desc}")

    try:
        resultado = await client_dou.buscar_dou(
            termo=termo,
            secao=secao,
            periodo="ANO",
            data_inicio=data_inicio,
            data_fim=data_fim,
            orgao=orgao,
            tipo_publicacao=tipo,
            campo=campo,
            pagina=pagina,
        )
    except ValueError as exc:
        return str(exc)
    except HttpClientError as exc:
        return _erro_fonte_indisponivel(exc)
    await ctx.info(f"{resultado.total} páginas encontradas")

    if not resultado.publicacoes:
        return f"Nenhuma publicação encontrada com os filtros: {desc}."
    cabecalho = f"**Busca avançada DOU** ({desc}) — {resultado.total} páginas\n"
    return _formatar_hits(resultado, pagina, max_trecho=300, cabecalho=cabecalho)
