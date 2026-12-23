"""Tool functions for the PNCP feature.

Rules (ADR-001):
    - tools.py NEVER makes HTTP directly — delegates to client.py
    - Returns formatted strings for LLM consumption

IMPORTANT: The PNCP API has NO text search parameter.
All text filtering is done client-side after fetching results.
Date format for all endpoints: YYYYMMDD (also accepts YYYY-MM-DD and DD/MM/YYYY).
"""

from __future__ import annotations

from fastmcp import Context

from mcp_brasil._shared.formatting import format_brl
from mcp_brasil._shared.validators import normalize_cnpj

from . import client
from .constants import MODALIDADES


def _nota_filtro(texto: str, examinados: int | None, total_fonte: int | None, pagina: int) -> str:
    """Rodapé do filtro local: deixa claro que só a página atual foi examinada."""
    nota = f"*Filtrado localmente por '{texto}'"
    if examinados is not None and total_fonte is not None:
        nota += f" entre {examinados} de {total_fonte} registros do período"
        if examinados < total_fonte:
            nota += f"; use pagina={pagina + 1} para examinar os próximos"
    return nota + ".*"


def _filtro_vazio(
    texto: str | None, examinados: int | None, total_fonte: int | None, pagina: int
) -> str:
    """Complemento da mensagem de "nenhum resultado" quando há filtro local.

    A API do PNCP não tem busca textual: o filtro olha só a página baixada, então
    "nada encontrado" precisa dizer quanto foi examinado e como seguir.
    """
    if not texto:
        return ""
    if examinados is None or total_fonte is None:
        return f" contendo '{texto}'"
    texto_base = (
        f" contendo '{texto}' entre os {examinados} registros examinados"
        f" (página {pagina}, de {total_fonte} no período)"
    )
    if examinados < total_fonte:
        texto_base += (
            f". A API do PNCP não tem busca textual: use pagina={pagina + 1}"
            " para examinar os próximos ou restrinja o período, a UF ou o órgão"
        )
    return texto_base


async def buscar_contratacoes(
    data_inicial: str,
    data_final: str,
    modalidade: int,
    ctx: Context,
    texto: str | None = None,
    uf: str | None = None,
    cnpj_orgao: str | None = None,
    modo_disputa: int | None = None,
    pagina: int = 1,
) -> str:
    """Busca licitações e contratações públicas no PNCP por período e modalidade.

    Pesquisa no Portal Nacional de Contratações Públicas (Lei 14.133/2021).
    Cobre contratações federais, estaduais e municipais.

    IMPORTANTE: A API PNCP não suporta busca textual. O parâmetro 'texto'
    filtra os resultados localmente após a consulta.

    Args:
        data_inicial: Data inicial no formato YYYYMMDD (ex: 20250101).
            Também aceita YYYY-MM-DD ou DD/MM/YYYY.
        data_final: Data final no formato YYYYMMDD (ex: 20250331).
            Máximo de 365 dias entre as datas.
        modalidade: Código da modalidade de contratação (obrigatório).
            Principais: 6=Pregão Eletrônico, 8=Dispensa, 9=Inexigibilidade,
            4=Concorrência Eletrônica, 12=Credenciamento.
            Use o resource 'data://modalidades' para ver todos os códigos.
        texto: Filtro textual local (opcional). Filtra por objeto, órgão
            ou fornecedor APÓS buscar os resultados da API.
        uf: UF do órgão contratante (ex: SP, RJ, DF). Opcional.
        cnpj_orgao: CNPJ do órgão contratante (opcional).
        modo_disputa: Código do modo de disputa (opcional).
            1=Aberto, 2=Fechado, 3=Aberto-Fechado, 4=Dispensa com Disputa.
        pagina: Página de resultados (padrão 1).

    Returns:
        Lista de contratações encontradas com objeto, valor e situação.
    """
    mod_nome = MODALIDADES.get(modalidade, f"Código {modalidade}")
    await ctx.info(f"Buscando contratações ({mod_nome})...")

    try:
        resultado = await client.buscar_contratacoes(
            data_inicial=data_inicial,
            data_final=data_final,
            modalidade=modalidade,
            texto=texto,
            uf=uf,
            cnpj_orgao=cnpj_orgao,
            modo_disputa=modo_disputa,
            pagina=pagina,
        )
    except ValueError as e:
        return f"Erro de validação: {e}"

    await ctx.info(f"{resultado.total} contratações encontradas")

    if not resultado.contratacoes:
        filtro = _filtro_vazio(texto, resultado.examinados, resultado.total_fonte, pagina)
        return (
            f"Nenhuma contratação encontrada para {mod_nome} "
            f"entre {data_inicial} e {data_final}{filtro}."
        )

    lines = [f"**Total:** {resultado.total} contratações\n"]
    for i, c in enumerate(resultado.contratacoes, 1):
        modalidade_desc = MODALIDADES.get(c.modalidade_id or 0, c.modalidade_nome or "N/A")
        valor_est = format_brl(c.valor_estimado) if c.valor_estimado else "N/A"
        valor_hom = format_brl(c.valor_homologado) if c.valor_homologado else "N/A"
        lines.extend(
            [
                f"### {i}. {c.objeto or 'Sem descrição'}",
                f"**Órgão:** {c.orgao_nome or 'N/A'} ({c.orgao_cnpj or 'N/A'})",
                f"**Modalidade:** {modalidade_desc}",
                f"**Situação:** {c.situacao_nome or 'N/A'}",
                f"**Valor estimado:** {valor_est} | **Homologado:** {valor_hom}",
                f"**Publicação:** {c.data_publicacao or 'N/A'}",
                f"**Local:** {c.municipio or 'N/A'}/{c.uf or 'N/A'} ({c.esfera or 'N/A'})",
            ]
        )
        if c.link_pncp:
            lines.append(f"[Ver no PNCP]({c.link_pncp})")
        lines.append("")

    if texto:
        lines.append(_nota_filtro(texto, resultado.examinados, resultado.total_fonte, pagina))
    elif resultado.total > len(resultado.contratacoes):
        lines.append(f"*Use pagina={pagina + 1} para mais resultados.*")
    return "\n".join(lines)


async def buscar_contratos(
    data_inicial: str,
    data_final: str,
    ctx: Context,
    texto: str | None = None,
    cnpj_orgao: str | None = None,
    pagina: int = 1,
) -> str:
    """Busca contratos públicos no PNCP por período.

    Retorna contratos publicados no Portal Nacional de Contratações Públicas.

    IMPORTANTE: A API PNCP não suporta busca textual em contratos.
    O parâmetro 'texto' filtra os resultados localmente.

    Args:
        data_inicial: Data inicial no formato YYYYMMDD (ex: 20250101).
            Também aceita YYYY-MM-DD ou DD/MM/YYYY.
        data_final: Data final no formato YYYYMMDD (ex: 20250331).
            Máximo de 365 dias entre as datas.
        texto: Filtro textual local (opcional). Filtra por objeto,
            órgão ou fornecedor APÓS buscar os resultados da API.
        cnpj_orgao: CNPJ do órgão contratante (opcional).
        pagina: Página de resultados (padrão 1).

    Returns:
        Lista de contratos encontrados.
    """
    await ctx.info(f"Buscando contratos ({data_inicial} a {data_final})...")

    try:
        resultado = await client.buscar_contratos(
            data_inicial=data_inicial,
            data_final=data_final,
            texto=texto,
            cnpj_orgao=cnpj_orgao,
            pagina=pagina,
        )
    except ValueError as e:
        return f"Erro de validação: {e}"

    await ctx.info(f"{resultado.total} contratos encontrados")

    if not resultado.contratos:
        filtro = _filtro_vazio(texto, resultado.examinados, resultado.total_fonte, pagina)
        return f"Nenhum contrato encontrado entre {data_inicial} e {data_final}{filtro}."

    lines = [f"**Total:** {resultado.total} contratos\n"]
    for i, c in enumerate(resultado.contratos, 1):
        raw_valor = c.valor_final or c.valor_inicial
        valor = format_brl(raw_valor) if raw_valor else "N/A"
        lines.extend(
            [
                f"### {i}. {c.objeto or 'Sem descrição'}",
                f"**Órgão:** {c.orgao_nome or 'N/A'}",
                f"**Fornecedor:** {c.fornecedor_nome or 'N/A'} ({c.fornecedor_cnpj or 'N/A'})",
                f"**Contrato nº:** {c.numero_contrato or 'N/A'}",
                f"**Valor:** {valor}",
                f"**Vigência:** {c.vigencia_inicio or 'N/A'} a {c.vigencia_fim or 'N/A'}",
                *([f"**Situação:** {c.situacao}"] if c.situacao else []),
                "",
            ]
        )

    if texto:
        lines.append(_nota_filtro(texto, resultado.examinados, resultado.total_fonte, pagina))
    elif resultado.total > len(resultado.contratos):
        lines.append(f"*Use pagina={pagina + 1} para mais resultados.*")
    return "\n".join(lines)


async def buscar_atas(
    data_inicial: str,
    data_final: str,
    ctx: Context,
    texto: str | None = None,
    cnpj_orgao: str | None = None,
    pagina: int = 1,
) -> str:
    """Busca atas de registro de preço no PNCP por período de vigência.

    Atas de registro de preço são documentos que registram preços praticados
    em licitações para aquisições futuras. A busca filtra por período de
    vigência (não por data de publicação).

    IMPORTANTE: A API PNCP não suporta busca textual.
    O parâmetro 'texto' filtra os resultados localmente.

    Args:
        data_inicial: Data inicial no formato YYYYMMDD (ex: 20250101).
            Também aceita YYYY-MM-DD ou DD/MM/YYYY.
        data_final: Data final no formato YYYYMMDD (ex: 20250331).
            Máximo de 365 dias entre as datas.
        texto: Filtro textual local (opcional). Filtra por objeto,
            órgão ou fornecedor APÓS buscar os resultados da API.
        cnpj_orgao: CNPJ do órgão contratante (opcional).
        pagina: Página de resultados (padrão 1).

    Returns:
        Lista de atas de registro de preço encontradas.
    """
    await ctx.info(f"Buscando atas de registro de preço ({data_inicial} a {data_final})...")

    try:
        resultado = await client.buscar_atas(
            data_inicial=data_inicial,
            data_final=data_final,
            texto=texto,
            cnpj_orgao=cnpj_orgao,
            pagina=pagina,
        )
    except ValueError as e:
        return f"Erro de validação: {e}"

    await ctx.info(f"{resultado.total} atas encontradas")

    if not resultado.atas:
        filtro = _filtro_vazio(texto, resultado.examinados, resultado.total_fonte, pagina)
        return (
            f"Nenhuma ata de registro de preço encontrada "
            f"entre {data_inicial} e {data_final}{filtro}."
        )

    lines = [f"**Total:** {resultado.total} atas\n"]
    for i, a in enumerate(resultado.atas, 1):
        lines.extend(
            [
                f"### {i}. {a.objeto or 'Sem descrição'}",
                f"**Órgão:** {a.orgao_nome or 'N/A'} ({a.orgao_cnpj or 'N/A'})",
                f"**Ata nº:** {a.numero_ata or 'N/A'}",
                f"**Vigência:** {a.vigencia_inicio or 'N/A'} a {a.vigencia_fim or 'N/A'}",
                f"**Situação:** {a.situacao or 'N/A'}",
            ]
        )
        # A API atual de atas não traz fornecedor nem valor; só mostra se vier.
        if a.fornecedor_nome or a.fornecedor_cnpj:
            lines.append(
                f"**Fornecedor:** {a.fornecedor_nome or 'N/A'} ({a.fornecedor_cnpj or 'N/A'})"
            )
        if a.valor_total:
            lines.append(f"**Valor total:** {format_brl(a.valor_total)}")
        lines.append("")

    if texto:
        lines.append(_nota_filtro(texto, resultado.examinados, resultado.total_fonte, pagina))
    elif resultado.total > len(resultado.atas):
        lines.append(f"*Use pagina={pagina + 1} para mais resultados.*")
    return "\n".join(lines)


async def consultar_orgao(
    cnpj: str,
    ctx: Context,
) -> str:
    """Consulta um órgão contratante no PNCP pelo CNPJ.

    Retorna dados cadastrais do órgão público que realiza contratações.
    Útil para verificar informações de um órgão antes de filtrar
    contratações, contratos ou atas.

    NOTA: A API PNCP só permite consulta por CNPJ exato. Para descobrir
    o CNPJ de um órgão, use a tool de buscar_contratacoes e observe
    o campo orgao_cnpj nos resultados.

    Args:
        cnpj: CNPJ do órgão contratante (14 caracteres, com ou sem formatação).

    Returns:
        Dados cadastrais do órgão encontrado.
    """
    cnpj_limpo = normalize_cnpj(cnpj)
    if len(cnpj_limpo) != 14 or not cnpj_limpo[-2:].isdigit():
        return f"CNPJ inválido: '{cnpj}'. Informe os 14 caracteres do CNPJ."

    await ctx.info(f"Consultando órgão CNPJ {cnpj_limpo}...")
    resultado = await client.consultar_orgao(cnpj=cnpj_limpo)

    if not resultado.orgaos:
        return f"Nenhum órgão encontrado com CNPJ {cnpj}."

    o = resultado.orgaos[0]
    lines = [
        f"## {o.razao_social or 'N/A'}",
        f"**CNPJ:** {o.cnpj or 'N/A'}",
        f"**Esfera:** {o.esfera or 'N/A'} | **Poder:** {o.poder or 'N/A'}",
    ]
    # O cadastro de órgãos do PNCP não traz município/UF; só mostra se vier.
    if o.municipio or o.uf:
        lines.append(f"**Local:** {o.municipio or 'N/A'}/{o.uf or 'N/A'}")
    return "\n".join(lines)


async def buscar_contratacoes_abertas(
    data_final: str,
    ctx: Context,
    texto: str | None = None,
    modalidade: int | None = None,
    uf: str | None = None,
    cnpj_orgao: str | None = None,
    pagina: int = 1,
) -> str:
    """Busca licitações com prazo de proposta aberto no PNCP.

    Retorna contratações cujo período de submissão de propostas ainda não
    encerrou até a data informada. Útil para fornecedores encontrarem
    oportunidades de participação.

    Args:
        data_final: Data limite para propostas abertas, formato YYYYMMDD.
            Também aceita YYYY-MM-DD ou DD/MM/YYYY.
        texto: Filtro textual local (opcional). Filtra por objeto ou órgão.
        modalidade: Código da modalidade (opcional). Ex: 6=Pregão Eletrônico.
        uf: UF do órgão contratante (ex: SP, RJ). Opcional.
        cnpj_orgao: CNPJ do órgão contratante (opcional).
        pagina: Página de resultados (padrão 1).

    Returns:
        Lista de contratações com propostas abertas.
    """
    await ctx.info(f"Buscando contratações com propostas abertas até {data_final}...")

    try:
        resultado = await client.buscar_contratacoes_abertas(
            data_final=data_final,
            texto=texto,
            modalidade=modalidade,
            uf=uf,
            cnpj_orgao=cnpj_orgao,
            pagina=pagina,
        )
    except ValueError as e:
        return f"Erro de validação: {e}"

    await ctx.info(f"{resultado.total} contratações com propostas abertas")

    if not resultado.contratacoes:
        filtro = _filtro_vazio(texto, resultado.examinados, resultado.total_fonte, pagina)
        return f"Nenhuma contratação com proposta aberta encontrada até {data_final}{filtro}."

    lines = [f"**Total:** {resultado.total} contratações com propostas abertas\n"]
    for i, c in enumerate(resultado.contratacoes, 1):
        mod = MODALIDADES.get(c.modalidade_id or 0, c.modalidade_nome or "N/A")
        valor_est = format_brl(c.valor_estimado) if c.valor_estimado else "N/A"
        lines.extend(
            [
                f"### {i}. {c.objeto or 'Sem descrição'}",
                f"**Órgão:** {c.orgao_nome or 'N/A'} ({c.orgao_cnpj or 'N/A'})",
                f"**Modalidade:** {mod}",
                f"**Situação:** {c.situacao_nome or 'N/A'}",
                f"**Valor estimado:** {valor_est}",
                f"**Abertura propostas:** {c.data_abertura or 'N/A'}",
                f"**Local:** {c.municipio or 'N/A'}/{c.uf or 'N/A'}",
            ]
        )
        if c.link_pncp:
            lines.append(f"[Ver no PNCP]({c.link_pncp})")
        lines.append("")

    if texto:
        lines.append(_nota_filtro(texto, resultado.examinados, resultado.total_fonte, pagina))
    elif resultado.total > len(resultado.contratacoes):
        lines.append(f"*Use pagina={pagina + 1} para mais resultados.*")
    return "\n".join(lines)


async def buscar_contratacoes_atualizadas(
    data_inicial: str,
    data_final: str,
    modalidade: int,
    ctx: Context,
    texto: str | None = None,
    uf: str | None = None,
    cnpj_orgao: str | None = None,
    modo_disputa: int | None = None,
    pagina: int = 1,
) -> str:
    """Busca contratações atualizadas no PNCP por período de atualização.

    Diferente de buscar_contratacoes (que filtra por data de publicação),
    esta tool filtra pela data de última atualização global da contratação.
    Útil para acompanhar mudanças em processos já publicados.

    Args:
        data_inicial: Data inicial de atualização, formato YYYYMMDD.
        data_final: Data final de atualização, formato YYYYMMDD.
            Máximo de 365 dias.
        modalidade: Código da modalidade de contratação (obrigatório).
        texto: Filtro textual local (opcional).
        uf: UF do órgão contratante (opcional).
        cnpj_orgao: CNPJ do órgão contratante (opcional).
        modo_disputa: Código do modo de disputa (opcional).
        pagina: Página de resultados (padrão 1).

    Returns:
        Lista de contratações atualizadas no período.
    """
    mod_nome = MODALIDADES.get(modalidade, f"Código {modalidade}")
    await ctx.info(f"Buscando contratações atualizadas ({mod_nome})...")

    try:
        resultado = await client.buscar_contratacoes_atualizadas(
            data_inicial=data_inicial,
            data_final=data_final,
            modalidade=modalidade,
            texto=texto,
            uf=uf,
            cnpj_orgao=cnpj_orgao,
            modo_disputa=modo_disputa,
            pagina=pagina,
        )
    except ValueError as e:
        return f"Erro de validação: {e}"

    await ctx.info(f"{resultado.total} contratações atualizadas")

    if not resultado.contratacoes:
        filtro = _filtro_vazio(texto, resultado.examinados, resultado.total_fonte, pagina)
        return (
            f"Nenhuma contratação atualizada para {mod_nome} "
            f"entre {data_inicial} e {data_final}{filtro}."
        )

    lines = [f"**Total:** {resultado.total} contratações atualizadas\n"]
    for i, c in enumerate(resultado.contratacoes, 1):
        modalidade_desc = MODALIDADES.get(c.modalidade_id or 0, c.modalidade_nome or "N/A")
        valor_est = format_brl(c.valor_estimado) if c.valor_estimado else "N/A"
        valor_hom = format_brl(c.valor_homologado) if c.valor_homologado else "N/A"
        lines.extend(
            [
                f"### {i}. {c.objeto or 'Sem descrição'}",
                f"**Órgão:** {c.orgao_nome or 'N/A'} ({c.orgao_cnpj or 'N/A'})",
                f"**Modalidade:** {modalidade_desc}",
                f"**Situação:** {c.situacao_nome or 'N/A'}",
                f"**Valor estimado:** {valor_est} | **Homologado:** {valor_hom}",
                f"**Publicação:** {c.data_publicacao or 'N/A'}",
                f"**Local:** {c.municipio or 'N/A'}/{c.uf or 'N/A'}",
            ]
        )
        if c.link_pncp:
            lines.append(f"[Ver no PNCP]({c.link_pncp})")
        lines.append("")

    if texto:
        lines.append(_nota_filtro(texto, resultado.examinados, resultado.total_fonte, pagina))
    elif resultado.total > len(resultado.contratacoes):
        lines.append(f"*Use pagina={pagina + 1} para mais resultados.*")
    return "\n".join(lines)


async def buscar_contratos_atualizados(
    data_inicial: str,
    data_final: str,
    ctx: Context,
    texto: str | None = None,
    cnpj_orgao: str | None = None,
    pagina: int = 1,
) -> str:
    """Busca contratos atualizados no PNCP por período de atualização.

    Diferente de buscar_contratos (que filtra por data de publicação),
    esta tool filtra pela data de última atualização do contrato.

    Args:
        data_inicial: Data inicial de atualização, formato YYYYMMDD.
        data_final: Data final de atualização, formato YYYYMMDD.
            Máximo de 365 dias.
        texto: Filtro textual local (opcional).
        cnpj_orgao: CNPJ do órgão contratante (opcional).
        pagina: Página de resultados (padrão 1).

    Returns:
        Lista de contratos atualizados no período.
    """
    await ctx.info(f"Buscando contratos atualizados ({data_inicial} a {data_final})...")

    try:
        resultado = await client.buscar_contratos_atualizados(
            data_inicial=data_inicial,
            data_final=data_final,
            texto=texto,
            cnpj_orgao=cnpj_orgao,
            pagina=pagina,
        )
    except ValueError as e:
        return f"Erro de validação: {e}"

    await ctx.info(f"{resultado.total} contratos atualizados")

    if not resultado.contratos:
        filtro = _filtro_vazio(texto, resultado.examinados, resultado.total_fonte, pagina)
        return (
            f"Nenhum contrato atualizado encontrado entre {data_inicial} e {data_final}{filtro}."
        )

    lines = [f"**Total:** {resultado.total} contratos atualizados\n"]
    for i, c in enumerate(resultado.contratos, 1):
        raw_valor = c.valor_final or c.valor_inicial
        valor = format_brl(raw_valor) if raw_valor else "N/A"
        lines.extend(
            [
                f"### {i}. {c.objeto or 'Sem descrição'}",
                f"**Órgão:** {c.orgao_nome or 'N/A'}",
                f"**Fornecedor:** {c.fornecedor_nome or 'N/A'} ({c.fornecedor_cnpj or 'N/A'})",
                f"**Contrato nº:** {c.numero_contrato or 'N/A'}",
                f"**Valor:** {valor}",
                f"**Vigência:** {c.vigencia_inicio or 'N/A'} a {c.vigencia_fim or 'N/A'}",
                *([f"**Situação:** {c.situacao}"] if c.situacao else []),
                "",
            ]
        )

    if texto:
        lines.append(_nota_filtro(texto, resultado.examinados, resultado.total_fonte, pagina))
    elif resultado.total > len(resultado.contratos):
        lines.append(f"*Use pagina={pagina + 1} para mais resultados.*")
    return "\n".join(lines)


async def buscar_atas_atualizadas(
    data_inicial: str,
    data_final: str,
    ctx: Context,
    cnpj_orgao: str | None = None,
    pagina: int = 1,
) -> str:
    """Busca atas de registro de preço atualizadas no PNCP por período.

    Diferente de buscar_atas (que filtra por vigência), esta tool filtra
    pela data de última atualização da ata.

    Args:
        data_inicial: Data inicial de atualização, formato YYYYMMDD.
        data_final: Data final de atualização, formato YYYYMMDD.
            Máximo de 365 dias.
        cnpj_orgao: CNPJ do órgão contratante (opcional).
        pagina: Página de resultados (padrão 1).

    Returns:
        Lista de atas atualizadas no período.
    """
    await ctx.info(f"Buscando atas atualizadas ({data_inicial} a {data_final})...")

    try:
        resultado = await client.buscar_atas_atualizadas(
            data_inicial=data_inicial,
            data_final=data_final,
            cnpj_orgao=cnpj_orgao,
            pagina=pagina,
        )
    except ValueError as e:
        return f"Erro de validação: {e}"

    await ctx.info(f"{resultado.total} atas atualizadas")

    if not resultado.atas:
        return f"Nenhuma ata atualizada encontrada entre {data_inicial} e {data_final}."

    lines = [f"**Total:** {resultado.total} atas atualizadas\n"]
    for i, a in enumerate(resultado.atas, 1):
        lines.extend(
            [
                f"### {i}. {a.objeto or 'Sem descrição'}",
                f"**Órgão:** {a.orgao_nome or 'N/A'} ({a.orgao_cnpj or 'N/A'})",
                f"**Ata nº:** {a.numero_ata or 'N/A'}",
                f"**Vigência:** {a.vigencia_inicio or 'N/A'} a {a.vigencia_fim or 'N/A'}",
                "",
            ]
        )

    if resultado.total > len(resultado.atas):
        lines.append(f"*Use pagina={pagina + 1} para mais resultados.*")
    return "\n".join(lines)


async def consultar_contratacao_detalhe(
    cnpj: str,
    ano: int,
    sequencial: int,
    ctx: Context,
) -> str:
    """Consulta detalhes de uma contratação específica no PNCP.

    Busca uma contratação individual usando o CNPJ do órgão, ano e número
    sequencial. Útil quando se conhece o identificador exato da contratação.

    Args:
        cnpj: CNPJ do órgão contratante.
        ano: Ano da compra.
        sequencial: Número sequencial da compra no ano.

    Returns:
        Detalhes da contratação.
    """
    await ctx.info(f"Consultando contratação {cnpj}/{ano}/{sequencial}...")
    c = await client.consultar_contratacao_detalhe(cnpj=cnpj, ano=ano, sequencial=sequencial)
    if c is None:
        return f"Contratação {cnpj}/{ano}/{sequencial} não encontrada no PNCP."

    modalidade_desc = MODALIDADES.get(c.modalidade_id or 0, c.modalidade_nome or "N/A")
    valor_est = format_brl(c.valor_estimado) if c.valor_estimado else "N/A"
    valor_hom = format_brl(c.valor_homologado) if c.valor_homologado else "N/A"
    lines = [
        f"## {c.objeto or 'Sem descrição'}",
        f"**Órgão:** {c.orgao_nome or 'N/A'} ({c.orgao_cnpj or 'N/A'})",
        f"**Nº controle PNCP:** {c.numero_controle_pncp or 'N/A'}",
        f"**Modalidade:** {modalidade_desc}",
        f"**Situação:** {c.situacao_nome or 'N/A'}",
        f"**Valor estimado:** {valor_est}",
        f"**Valor homologado:** {valor_hom}",
        f"**Data publicação:** {c.data_publicacao or 'N/A'}",
        f"**Abertura propostas:** {c.data_abertura or 'N/A'}",
        f"**Local:** {c.municipio or 'N/A'}/{c.uf or 'N/A'} ({c.esfera or 'N/A'})",
    ]
    if c.link_pncp:
        lines.append(f"[Ver no PNCP]({c.link_pncp})")
    return "\n".join(lines)


async def buscar_pca(
    ano: int,
    ctx: Context,
    codigo_classificacao: str = "0",
    pagina: int = 1,
) -> str:
    """Busca Planos de Contratações Anuais (PCA) no PNCP.

    O PCA é o documento que os órgãos públicos elaboram anualmente listando
    todas as contratações previstas para o exercício (Lei 14.133/2021).

    Args:
        ano: Ano do PCA (ex: 2025, 2026).
        codigo_classificacao: Código de classificação superior (padrão "0").
        pagina: Página de resultados (padrão 1).

    Returns:
        Lista de PCAs encontrados.
    """
    await ctx.info(f"Buscando PCAs do ano {ano}...")
    resultado = await client.buscar_pca(
        ano=ano, codigo_classificacao=codigo_classificacao, pagina=pagina
    )
    await ctx.info(f"{resultado.total} PCAs encontrados")

    if not resultado.pcas:
        return f"Nenhum PCA encontrado para o ano {ano}."

    lines = [f"**Total:** {resultado.total} PCAs\n"]
    for i, p in enumerate(resultado.pcas, 1):
        lines.extend(
            [
                f"### {i}. {p.orgao_nome or 'N/A'}",
                f"**CNPJ:** {p.orgao_cnpj or 'N/A'}",
                f"**Ano:** {p.ano or 'N/A'}",
                f"**Unidade:** {p.unidade_nome or 'N/A'}",
                f"**ID PCA:** {p.id_pca or 'N/A'}",
                f"**Publicação:** {p.data_publicacao or 'N/A'}",
                f"**Itens:** {len(p.itens)}",
                "",
            ]
        )

    if resultado.total > len(resultado.pcas):
        lines.append(f"*Use pagina={pagina + 1} para mais resultados.*")
    return "\n".join(lines)


async def buscar_pca_atualizacao(
    data_inicial: str,
    data_final: str,
    ctx: Context,
    cnpj_orgao: str | None = None,
    pagina: int = 1,
) -> str:
    """Busca PCAs atualizados no PNCP por período de atualização.

    Retorna Planos de Contratações Anuais que foram atualizados no período.

    Args:
        data_inicial: Data inicial de atualização, formato YYYYMMDD.
        data_final: Data final de atualização, formato YYYYMMDD.
            Máximo de 365 dias.
        cnpj_orgao: CNPJ do órgão contratante (opcional).
        pagina: Página de resultados (padrão 1).

    Returns:
        Lista de PCAs atualizados no período.
    """
    await ctx.info(f"Buscando PCAs atualizados ({data_inicial} a {data_final})...")

    try:
        resultado = await client.buscar_pca_atualizacao(
            data_inicio=data_inicial,
            data_fim=data_final,
            cnpj_orgao=cnpj_orgao,
            pagina=pagina,
        )
    except ValueError as e:
        return f"Erro de validação: {e}"

    await ctx.info(f"{resultado.total} PCAs atualizados")

    if not resultado.pcas:
        return f"Nenhum PCA atualizado encontrado entre {data_inicial} e {data_final}."

    lines = [f"**Total:** {resultado.total} PCAs atualizados\n"]
    for i, p in enumerate(resultado.pcas, 1):
        lines.extend(
            [
                f"### {i}. {p.orgao_nome or 'N/A'}",
                f"**CNPJ:** {p.orgao_cnpj or 'N/A'}",
                f"**Ano:** {p.ano or 'N/A'}",
                f"**Unidade:** {p.unidade_nome or 'N/A'}",
                f"**Publicação:** {p.data_publicacao or 'N/A'}",
                f"**Itens:** {len(p.itens)}",
                "",
            ]
        )

    if resultado.total > len(resultado.pcas):
        lines.append(f"*Use pagina={pagina + 1} para mais resultados.*")
    return "\n".join(lines)


async def buscar_pca_usuario(
    ano: int,
    id_usuario: int,
    ctx: Context,
    cnpj_orgao: str | None = None,
    codigo_classificacao: str | None = None,
    pagina: int = 1,
) -> str:
    """Busca itens de PCA por usuário responsável no PNCP.

    Retorna itens do Plano de Contratações Anual associados a um
    usuário específico do sistema.

    Args:
        ano: Ano do PCA (ex: 2025, 2026).
        id_usuario: ID do usuário no sistema PNCP.
        cnpj_orgao: CNPJ do órgão contratante (opcional).
        codigo_classificacao: Código de classificação superior (opcional).
        pagina: Página de resultados (padrão 1).

    Returns:
        Lista de PCAs do usuário.
    """
    await ctx.info(f"Buscando PCAs do usuário {id_usuario} (ano {ano})...")
    resultado = await client.buscar_pca_usuario(
        ano=ano,
        id_usuario=id_usuario,
        cnpj_orgao=cnpj_orgao,
        codigo_classificacao=codigo_classificacao,
        pagina=pagina,
    )
    await ctx.info(f"{resultado.total} PCAs encontrados")

    if not resultado.pcas:
        return f"Nenhum PCA encontrado para o usuário {id_usuario} no ano {ano}."

    lines = [f"**Total:** {resultado.total} PCAs\n"]
    for i, p in enumerate(resultado.pcas, 1):
        lines.extend(
            [
                f"### {i}. {p.orgao_nome or 'N/A'}",
                f"**CNPJ:** {p.orgao_cnpj or 'N/A'}",
                f"**Ano:** {p.ano or 'N/A'}",
                f"**Unidade:** {p.unidade_nome or 'N/A'}",
                f"**Publicação:** {p.data_publicacao or 'N/A'}",
                f"**Itens:** {len(p.itens)}",
                "",
            ]
        )

    if resultado.total > len(resultado.pcas):
        lines.append(f"*Use pagina={pagina + 1} para mais resultados.*")
    return "\n".join(lines)


async def buscar_instrumentos_cobranca(
    data_inicial: str,
    data_final: str,
    ctx: Context,
    tipo: int | None = None,
    cnpj_orgao: str | None = None,
    pagina: int = 1,
) -> str:
    """Busca instrumentos de cobrança (notas fiscais) no PNCP.

    Retorna notas fiscais e outros instrumentos de cobrança vinculados a
    contratos públicos, por data de inclusão no sistema.

    Args:
        data_inicial: Data inicial de inclusão, formato YYYYMMDD.
        data_final: Data final de inclusão, formato YYYYMMDD.
            Máximo de 365 dias.
        tipo: Tipo de instrumento de cobrança (opcional).
        cnpj_orgao: CNPJ do órgão contratante (opcional).
        pagina: Página de resultados (padrão 1).

    Returns:
        Lista de instrumentos de cobrança encontrados.
    """
    await ctx.info(f"Buscando instrumentos de cobrança ({data_inicial} a {data_final})...")

    try:
        resultado = await client.buscar_instrumentos_cobranca(
            data_inicial=data_inicial,
            data_final=data_final,
            tipo=tipo,
            cnpj_orgao=cnpj_orgao,
            pagina=pagina,
        )
    except ValueError as e:
        return f"Erro de validação: {e}"

    await ctx.info(f"{resultado.total} instrumentos encontrados")

    if not resultado.instrumentos:
        return f"Nenhum instrumento de cobrança encontrado entre {data_inicial} e {data_final}."

    lines = [f"**Total:** {resultado.total} instrumentos de cobrança\n"]
    for i, ic in enumerate(resultado.instrumentos, 1):
        valor = ic.valor_nf or "N/A"
        lines.extend(
            [
                f"### {i}. {ic.objeto_contrato or 'Sem descrição'}",
                f"**Órgão CNPJ:** {ic.cnpj_orgao or 'N/A'}",
                f"**Tipo:** {ic.tipo_nome or 'N/A'}",
                f"**Nº instrumento:** {ic.numero_instrumento or 'N/A'}",
                f"**Fornecedor:** {ic.fornecedor_nome or 'N/A'} ({ic.fornecedor_cnpj or 'N/A'})",
                f"**Valor NF:** {valor}",
                f"**Emissão:** {ic.data_emissao or 'N/A'}",
                "",
            ]
        )

    if resultado.total > len(resultado.instrumentos):
        lines.append(f"*Use pagina={pagina + 1} para mais resultados.*")
    return "\n".join(lines)
