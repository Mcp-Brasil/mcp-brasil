"""HTTP client for the DOU (Diário Oficial da União) via Imprensa Nacional.

Source: the Imprensa Nacional search portal (pesquisa.in.gov.br), the only
public full-text search left after www.in.gov.br started redirecting every
path to the gov.br/imprensanacional home page (issue #22).

Endpoints:
    - POST /core/consulta.action   → buscar_dou (full-text search, HTML)
    - GET  /core/jornalList.action → listar_edicoes (editions of a date, HTML)

The portal indexes edition *pages*, not individual acts: each hit is
"Seção 1, edição 238 de 18/12/2026, página 397" plus a text excerpt, with a
link to the page viewer. It shows 10 hits per page and keeps the query in a
session cookie, so pages > 1 need the first request in the same client.

Failures (HTTP error, timeout, page without the expected markers) raise
``HttpClientError``; an empty result only comes from the portal's own
"Nenhum item encontrado" message.
"""

from __future__ import annotations

import asyncio
import html as html_lib
import logging
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from mcp_brasil._shared.http_client import create_client
from mcp_brasil.exceptions import HttpClientError

from .constants import (
    DOU_EDICOES_URL,
    DOU_PAGINA_URL,
    DOU_PERIODS,
    DOU_RESULTADOS_POR_PAGINA,
    DOU_SEARCH_URL,
    DOU_SECTIONS,
)
from .schemas import EdicaoDOU, PublicacaoDOU, ResultadoDOU

logger = logging.getLogger(__name__)

_FUSO = ZoneInfo("America/Sao_Paulo")
_TIMEOUT = 40.0

_HEADERS = {
    "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/137.0.0.0 Safari/537.36"
    ),
}

_TOTAL_RE = re.compile(r"([\d.]+)\s+(?:item|itens)\s+encontrados?")
# O portal fica atrás de um WAF (F5) que às vezes devolve esta página curta.
_WAF_REJEITADO = "Request Rejected"
_WAF_TENTATIVAS = 3
_WAF_ESPERA = 2.0
_VAZIO_BUSCA = "Nenhum item encontrado"
_VAZIO_EDICOES = "Nenhum registro encontrado"
_HIT_RE = re.compile(
    r"<a[^>]*class=\"titulo_jornal\"[^>]*href='\.\./jsp/visualiza/index\.jsp\?"
    r"jornal=(?P<jornal>\d+)&amp;pagina=(?P<pagina>\d+)&amp;data=(?P<data>[\d/]+)'>"
    r"(?P<titulo>.*?)</a>\s*</nav>(?P<trecho>.*?)</td>",
    re.DOTALL,
)
_EDICAO_RE = re.compile(
    r"index\.jsp\?jornal=(?P<jornal>\d+)&pagina=1&data=(?P<data>[\d/]+)"
    r"&totalArquivos=(?P<paginas>\d+)'\);\">\s*(?P<texto>[^<]*?)\s*</a>",
)
_TITULO_RE = re.compile(r"^(?P<nome>.*?)\s+Edição nr\s+(?P<edicao>\S+)\s+de\s+[\d/]+")


def _hoje() -> date:
    return datetime.now(_FUSO).date()


def _texto(fragmento: str) -> str:
    """HTML fragment → plain text (tags out, entities decoded, spaces collapsed)."""
    sem_tags = re.sub(r"<[^>]+>", " ", fragmento)
    return re.sub(r"\s+", " ", html_lib.unescape(sem_tags)).strip()


def _parse_data(valor: str) -> date:
    """Accept YYYY-MM-DD or DD/MM/YYYY."""
    for formato in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(valor.strip(), formato).date()
        except ValueError:
            continue
    raise ValueError(f"Data inválida: '{valor}'. Use o formato AAAA-MM-DD.")


def resolver_periodo(
    periodo: str,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    hoje: date | None = None,
) -> tuple[date, date, str | None]:
    """Turn the tool's period arguments into a (start, end, warning) range.

    The portal only searches inside a single calendar year, so a range that
    crosses January 1st is cut to the end date's year, with a warning.
    """
    hoje = hoje or _hoje()
    if data_inicio and data_fim:
        inicio, fim = _parse_data(data_inicio), _parse_data(data_fim)
    elif data_inicio or data_fim:
        unica = _parse_data(data_inicio or data_fim or "")
        inicio = fim = unica
    else:
        chave = periodo.upper()
        if chave not in DOU_PERIODS and chave != "PERSONALIZADO":
            raise ValueError(f"Período inválido: '{periodo}'. Use DIA, SEMANA, MES ou ANO.")
        dias = DOU_PERIODS.get(chave)
        fim = hoje
        inicio = date(hoje.year, 1, 1) if dias is None else hoje - timedelta(days=dias)

    if inicio > fim:
        inicio, fim = fim, inicio
    aviso = None
    if inicio.year != fim.year:
        aviso = (
            f"O portal de pesquisa da Imprensa Nacional só busca dentro de um mesmo ano; "
            f"o período foi limitado a 01/01/{fim.year} a {fim:%d/%m/%Y}."
        )
        inicio = date(fim.year, 1, 1)
    return inicio, fim, aviso


def _montar_consulta(termo: str, orgao: str | None, tipo_publicacao: str | None) -> str:
    partes = [termo.strip()] if termo and termo.strip() not in ("", "*") else []
    for extra in (orgao, tipo_publicacao):
        if extra and extra.strip():
            texto = extra.strip()
            partes.append(texto if texto.startswith('"') else f'"{texto}"')
    return " ".join(partes)


def _url_pagina(jornal: str, pagina: str | int, data_br: str) -> str:
    return f"{DOU_PAGINA_URL}?jornal={jornal}&pagina={pagina}&data={data_br}"


def _parse_busca(html: str) -> ResultadoDOU:
    """Parse the consulta.action results page."""
    if _VAZIO_BUSCA in html:
        return ResultadoDOU(total=0, publicacoes=[])
    total_match = _TOTAL_RE.search(html)
    if not total_match:
        raise HttpClientError(
            f"Busca DOU indisponível: {DOU_SEARCH_URL} respondeu sem a lista de "
            "resultados esperada. O portal de pesquisa da Imprensa Nacional pode ter mudado."
        )
    total = int(total_match.group(1).replace(".", ""))
    publicacoes: list[PublicacaoDOU] = []
    for m in _HIT_RE.finditer(html):
        titulo = _texto(m.group("titulo"))
        nome_edicao = _TITULO_RE.match(titulo)
        trecho = _texto(m.group("trecho")).strip(". ").strip()
        publicacoes.append(
            PublicacaoDOU(
                titulo=titulo,
                resumo=trecho or None,
                secao=nome_edicao.group("nome") if nome_edicao else None,
                edicao=nome_edicao.group("edicao") if nome_edicao else None,
                data_publicacao=m.group("data"),
                pagina=m.group("pagina"),
                url=_url_pagina(m.group("jornal"), m.group("pagina"), m.group("data")),
            )
        )
    return ResultadoDOU(total=total, publicacoes=publicacoes)


async def _requisitar(client: httpx.AsyncClient, metodo: str, url: str, **kwargs: object) -> str:
    """Request with retries when the portal's WAF rejects the call."""
    for tentativa in range(_WAF_TENTATIVAS):
        response = await client.request(metodo, url, **kwargs)  # type: ignore[arg-type]
        response.raise_for_status()
        if _WAF_REJEITADO not in response.text[:2000]:
            return response.text
        logger.warning("DOU: WAF rejeitou a requisição (tentativa %d)", tentativa + 1)
        if tentativa + 1 < _WAF_TENTATIVAS:
            await asyncio.sleep(_WAF_ESPERA * (tentativa + 1))
    raise HttpClientError(
        f"Busca DOU indisponível: o firewall do portal de pesquisa da Imprensa Nacional "
        f'({url}) rejeitou a requisição {_WAF_TENTATIVAS} vezes ("Request Rejected"). '
        "Tente novamente em alguns minutos."
    )


def _erro_conexao(url: str, exc: Exception) -> HttpClientError:
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        return HttpClientError(
            f"Busca DOU indisponível (HTTP {status} em {url}). O portal de pesquisa "
            "da Imprensa Nacional pode estar fora do ar. Tente novamente mais tarde.",
            status_code=status,
        )
    return HttpClientError(
        f"Busca DOU indisponível (falha de conexão com {url}: {type(exc).__name__}). "
        "Tente novamente mais tarde."
    )


async def buscar_dou(
    termo: str,
    secao: str = "TODOS",
    periodo: str = "MES",
    data_inicio: str | None = None,
    data_fim: str | None = None,
    orgao: str | None = None,
    tipo_publicacao: str | None = None,
    campo: str = "TUDO",
    pagina: int = 0,
    tamanho: int = DOU_RESULTADOS_POR_PAGINA,
) -> ResultadoDOU:
    """Full-text search in the DOU pages.

    Args:
        termo: Search text. Quote it for an exact phrase.
        secao: SECAO_1, SECAO_2, SECAO_3, EDICAO_EXTRA or TODOS.
        periodo: DIA, SEMANA, MES or ANO (ignored when dates are given).
        data_inicio: Start date YYYY-MM-DD.
        data_fim: End date YYYY-MM-DD.
        orgao: Publishing body; added to the query as an exact phrase.
        tipo_publicacao: Act type (Portaria, Decreto...); added as a phrase.
        campo: Kept for compatibility; the portal always searches the full text.
        pagina: Result page, 0-indexed (10 hits per page, fixed by the portal).
        tamanho: Kept for compatibility; the portal returns 10 hits per page.
    """
    del campo, tamanho  # o portal não oferece esses filtros
    consulta = _montar_consulta(termo, orgao, tipo_publicacao)
    if not consulta:
        raise ValueError("Informe um termo de busca, órgão ou tipo de publicação.")
    jornais = DOU_SECTIONS.get(secao.upper())
    if jornais is None:
        opcoes = ", ".join(DOU_SECTIONS)
        raise ValueError(f"Seção inválida: '{secao}'. Use {opcoes}.")
    inicio, fim, aviso = resolver_periodo(periodo, data_inicio, data_fim)

    form = {
        "edicao.txtPesquisa": consulta,
        "edicao.jornal": jornais,
        "edicao.dtInicio": f"{inicio:%d/%m}",
        "edicao.dtFim": f"{fim:%d/%m}",
        "edicao.ano": str(fim.year),
        "edicao.paginaAtual": "1",
    }
    try:
        async with create_client(timeout=_TIMEOUT, headers=_HEADERS) as client:
            html = await _requisitar(client, "POST", DOU_SEARCH_URL, data=dict(form))
            if pagina > 0 and _VAZIO_BUSCA not in html:
                # O portal guarda a consulta na sessão (cookie) e pagina sobre ela.
                form["edicao.paginaAtual"] = str(pagina + 1)
                html = await _requisitar(client, "POST", DOU_SEARCH_URL, data=dict(form))
    except (httpx.HTTPStatusError, httpx.TimeoutException, httpx.ConnectError) as exc:
        logger.warning("DOU search failed for '%s': %s", consulta, exc)
        raise _erro_conexao(DOU_SEARCH_URL, exc) from exc

    resultado = _parse_busca(html)
    if resultado.total and not resultado.publicacoes and pagina == 0:
        raise HttpClientError(
            f"Busca DOU indisponível: {DOU_SEARCH_URL} informou {resultado.total} resultados "
            "mas a lista veio num formato desconhecido. O portal pode ter mudado."
        )
    resultado.aviso = aviso
    return resultado


def _parse_edicoes(html: str) -> list[EdicaoDOU]:
    if _VAZIO_EDICOES in html:
        return []
    if not _TOTAL_RE.search(html):
        raise HttpClientError(
            f"Lista de edições do DOU indisponível: {DOU_EDICOES_URL} respondeu sem a "
            "tabela esperada. O portal de pesquisa da Imprensa Nacional pode ter mudado."
        )
    edicoes: dict[str, EdicaoDOU] = {}
    textos: dict[str, list[str]] = {}
    for m in _EDICAO_RE.finditer(html):
        jornal = m.group("jornal")
        textos.setdefault(jornal, []).append(m.group("texto").strip())
        if jornal not in edicoes:
            edicoes[jornal] = EdicaoDOU(
                jornal=jornal,
                nome="",
                data=m.group("data"),
                paginas=int(m.group("paginas")),
                url=_url_pagina(jornal, 1, m.group("data")),
            )
    for jornal, edicao in edicoes.items():
        # Colunas da linha: nome do jornal, nº da edição, data, nº de páginas.
        colunas = textos[jornal]
        edicao.nome = colunas[0] if colunas else jornal
        edicao.edicao = colunas[1] if len(colunas) > 1 else None
    return list(edicoes.values())


async def listar_edicoes(data: str) -> list[EdicaoDOU]:
    """List the DOU editions (sections and extra editions) published on a date."""
    dia = _parse_data(data)
    params = {
        "edicao.dtInicio": f"{dia:%d/%m}",
        "edicao.dtFim": f"{dia:%d/%m}",
        "edicao.ano": str(dia.year),
        "d-7825134-p": "1",
    }
    try:
        async with create_client(timeout=_TIMEOUT, headers=_HEADERS) as client:
            html = await _requisitar(client, "GET", DOU_EDICOES_URL, params=params)
    except (httpx.HTTPStatusError, httpx.TimeoutException, httpx.ConnectError) as exc:
        logger.warning("DOU editions list failed for %s: %s", data, exc)
        raise _erro_conexao(DOU_EDICOES_URL, exc) from exc
    return _parse_edicoes(html)
