"""HTTP client for the Portal Brasileiro de Dados Abertos API.

All communication with https://dados.gov.br goes through this module.
Requires API key via DADOS_GOV_BR_API_KEY environment variable.

Failures (HTTP error, timeout, invalid JSON, unexpected payload, missing key)
raise ``HttpClientError``/``AuthError`` with a message naming the source.
Empty results only when the API answered with an empty list, and ``None`` on
detail lookups only when the API says the item does not exist (HTTP 404 or
empty body). Issue #62.
"""

from __future__ import annotations

import logging
import os
from typing import Any

from mcp_brasil._shared.http_client import http_get, source_failure, unexpected_response
from mcp_brasil.exceptions import AuthError, HttpClientError

from .constants import (
    AUTH_ENV_VAR,
    AUTH_HEADER_NAME,
    CONJUNTOS_URL,
    ORGANIZACAO_URL,
    REUSO_URL,
    REUSOS_URL,
    TAGS_URL,
    TEMAS_URL,
)
from .schemas import (
    ODS,
    ConjuntoDetalhe,
    ConjuntoIndice,
    ConjuntoResultado,
    ObservanciaLegal,
    OrganizacaoDetalhe,
    OrganizacaoIndice,
    OrganizacaoResultado,
    Recurso,
    ReusoDetalhe,
    ReusoIndice,
    Tag,
    Tema,
)

logger = logging.getLogger(__name__)


# --- Auth ---


def _get_api_key() -> str:
    """Return the API key or raise AuthError."""
    key = os.environ.get(AUTH_ENV_VAR, "")
    if not key:
        raise AuthError(
            f"Variável de ambiente {AUTH_ENV_VAR} não configurada. "
            "Acesse dados.gov.br com conta Gov.br e gere o token em 'Minha Conta'."
        )
    return key


def _auth_headers() -> dict[str, str]:
    """Build auth headers for API requests."""
    return {AUTH_HEADER_NAME: _get_api_key()}


FONTE = "Portal de Dados Abertos (dados.gov.br)"


async def _get(url: str, params: dict[str, Any] | None = None, *, ausencia: str = "dados") -> Any:
    """Make an authenticated GET request; failures name the source."""
    headers = _auth_headers()
    try:
        return await http_get(url, params=params, headers=headers)
    except HttpClientError as exc:
        if exc.status_code == 401:
            logger.warning(
                "Acesso negado (HTTP 401) para %s — verifique se a chave API (%s) é válida.",
                url,
                AUTH_ENV_VAR,
            )
        else:
            logger.warning("dados.gov.br API error (%s): %s", url, exc)
        raise source_failure(FONTE, exc, ausencia=ausencia) from exc


async def _get_detalhe(url: str, ausencia: str) -> Any | None:
    """GET a single item. ``None`` only when the API says it does not exist (404)."""
    try:
        return await _get(url, ausencia=ausencia)
    except HttpClientError as exc:
        if exc.status_code == 404:
            return None
        raise


def _paginado(data: Any, endpoint: str, ausencia: str) -> tuple[list[Any], int]:
    """Extract (items, total) from a list or a ``registros``/``result`` wrapper."""
    if not data:
        return [], 0
    if isinstance(data, list):
        return data, len(data)
    if isinstance(data, dict):
        raw_items = data.get("registros", data.get("result"))
        if isinstance(raw_items, list):
            raw_total = data.get("totalRegistros", data.get("count", len(raw_items)))
            total = int(raw_total) if raw_total is not None else len(raw_items)
            return raw_items, total
        raise unexpected_response(
            FONTE,
            f"{endpoint}: objeto sem 'registros' (chaves: {', '.join(sorted(data)[:5]) or '-'})",
            ausencia=ausencia,
        )
    raise unexpected_response(FONTE, f"{endpoint}: {type(data).__name__}", ausencia=ausencia)


def _lista(data: Any, endpoint: str, ausencia: str) -> list[Any]:
    """Require a JSON list (empty body counts as empty list)."""
    if data is None:
        return []
    if isinstance(data, list):
        return data
    raise unexpected_response(
        FONTE, f"{endpoint}: esperava lista, veio {type(data).__name__}", ausencia=ausencia
    )


def _objeto(data: Any, endpoint: str, ausencia: str) -> dict[str, Any] | None:
    """Require a JSON object; empty body or ``{}`` means not found."""
    if not data:
        return None
    if isinstance(data, dict):
        return data
    raise unexpected_response(
        FONTE, f"{endpoint}: esperava objeto, veio {type(data).__name__}", ausencia=ausencia
    )


# --- Conjuntos de dados ---


def _parse_conjunto_indice(item: dict[str, Any]) -> ConjuntoIndice:
    """Parse a dataset index item from the API response."""
    return ConjuntoIndice.model_validate(item)


async def buscar_conjuntos(
    pagina: int = 1,
    nome: str | None = None,
    id_organizacao: str | None = None,
    dados_abertos: bool | None = None,
) -> ConjuntoResultado:
    """Search datasets in the portal catalog.

    Args:
        pagina: Page number (1-based).
        nome: Filter by dataset name.
        id_organizacao: Filter by organization ID.
        dados_abertos: Filter only open data.

    Returns:
        Paginated result with matching datasets.
    """
    params: dict[str, str] = {
        "pagina": str(pagina),
        "isPrivado": "false",
    }
    if nome:
        params["nomeConjuntoDados"] = nome
    if id_organizacao:
        params["idOrganizacao"] = id_organizacao
    if dados_abertos is not None:
        params["dadosAbertos"] = str(dados_abertos).lower()

    data: Any = await _get(CONJUNTOS_URL, params=params, ausencia="conjuntos de dados")
    # API may return list directly or paginated wrapper
    items, total = _paginado(data, "conjuntos-dados", "conjuntos de dados")
    conjuntos = [_parse_conjunto_indice(i) for i in items if isinstance(i, dict)]
    return ConjuntoResultado(total=total, conjuntos=conjuntos)


async def detalhar_conjunto(conjunto_id: str) -> ConjuntoDetalhe | None:
    """Get full details of a dataset including its resources.

    Args:
        conjunto_id: Dataset ID.

    Returns:
        Dataset details or None if not found.
    """
    url = f"{CONJUNTOS_URL}/{conjunto_id}"
    data = _objeto(
        await _get_detalhe(url, "conjunto de dados"), "conjuntos-dados/{id}", "conjunto de dados"
    )
    if data is None:
        return None

    # Parse recursos from embedded array
    recursos_raw = data.get("recursos", []) or []
    recursos = [Recurso.model_validate(r) for r in recursos_raw if isinstance(r, dict)]

    # Parse tags
    tags_raw = data.get("tags", []) or []
    tags = [Tag.model_validate(t) for t in tags_raw if isinstance(t, dict)]

    # Parse temas
    temas_raw = data.get("temas", []) or []
    temas: list[dict[str, str]] = []
    for t in temas_raw:
        if isinstance(t, dict):
            temas.append(t)
        elif isinstance(t, str):
            temas.append({"name": t, "title": t})

    return ConjuntoDetalhe(
        id=data.get("id"),
        titulo=data.get("titulo"),
        nome=data.get("nome"),
        descricao=data.get("descricao"),
        organizacao=data.get("organizacao"),
        licenca=data.get("licenca"),
        periodicidade=data.get("periodicidade"),
        responsavel=data.get("responsavel"),
        emailResponsavel=data.get("emailResponsavel"),
        versao=data.get("versao"),
        visibilidade=data.get("visibilidade"),
        coberturaEspacial=data.get("coberturaEspacial"),
        coberturaTemporalInicio=data.get("coberturaTemporalInicio"),
        coberturaTemporalFim=data.get("coberturaTemporalFim"),
        temas=temas,
        tags=tags,
        recursos=recursos,
        dadosAbertos=data.get("dadosAbertos"),
        descontinuado=data.get("descontinuado"),
        dataUltimaAtualizacaoMetadados=data.get("dataUltimaAtualizacaoMetadados"),
        dataUltimaAtualizacaoArquivo=data.get("dataUltimaAtualizacaoArquivo"),
        dataCatalogacao=data.get("dataCatalogacao"),
        observanciaLegal=data.get("observanciaLegal"),
        ods=data.get("ods", []) or [],
    )


async def listar_tags_conjunto(conjunto_id: str) -> list[Tag]:
    """List tags of a specific dataset.

    Args:
        conjunto_id: Dataset ID.

    Returns:
        List of tags.
    """
    url = f"{CONJUNTOS_URL}/{conjunto_id}/tag"
    data = _lista(await _get(url, ausencia="tags"), "conjuntos-dados/{id}/tag", "tags")
    return [Tag.model_validate(t) for t in data if isinstance(t, dict)]


async def listar_formatos() -> list[str]:
    """List available resource formats in the portal.

    Returns:
        List of format strings.
    """
    url = f"{CONJUNTOS_URL}/formatos"
    data = _lista(await _get(url, ausencia="formatos"), "formatos", "formatos")
    return [str(f) for f in data]


async def listar_observancia_legal() -> list[ObservanciaLegal]:
    """List legal compliance options.

    Returns:
        List of legal compliance options.
    """
    url = f"{CONJUNTOS_URL}/observancia-legal"
    data = _lista(
        await _get(url, ausencia="opções de observância legal"),
        "observancia-legal",
        "opções de observância legal",
    )
    return [ObservanciaLegal.model_validate(item) for item in data if isinstance(item, dict)]


async def listar_ods() -> list[ODS]:
    """List Sustainable Development Goals (ODS) options.

    Returns:
        List of ODS options.
    """
    url = f"{CONJUNTOS_URL}/objetivos-desenvolvimento-sustentavel"
    data = _lista(await _get(url, ausencia="ODS"), "objetivos-desenvolvimento-sustentavel", "ODS")
    return [ODS.model_validate(item) for item in data if isinstance(item, dict)]


# --- Organizações ---


async def listar_organizacoes(
    pagina: int = 1,
    nome: str | None = None,
) -> OrganizacaoResultado:
    """List organizations that publish datasets.

    Args:
        pagina: Page number (1-based).
        nome: Filter by organization name.

    Returns:
        Paginated result with organizations.
    """
    params: dict[str, str] = {"pagina": str(pagina)}
    if nome:
        params["nome"] = nome

    data: Any = await _get(ORGANIZACAO_URL, params=params, ausencia="organizações")
    items, total = _paginado(data, "organizacao", "organizações")
    orgs = [OrganizacaoIndice.model_validate(i) for i in items if isinstance(i, dict)]
    return OrganizacaoResultado(total=total, organizacoes=orgs)


async def detalhar_organizacao(org_id: str) -> OrganizacaoDetalhe | None:
    """Get full details of an organization.

    Args:
        org_id: Organization ID.

    Returns:
        Organization details or None if not found.
    """
    url = f"{ORGANIZACAO_URL}/{org_id}"
    data = _objeto(await _get_detalhe(url, "organização"), "organizacao/{id}", "organização")
    if data is None:
        return None
    return OrganizacaoDetalhe.model_validate(data)


# --- Temas ---


async def listar_temas() -> list[Tema]:
    """List all themes (thematic groups).

    Returns:
        List of themes.
    """
    data = _lista(await _get(TEMAS_URL, ausencia="temas"), "temas", "temas")
    return [Tema.model_validate(t) for t in data if isinstance(t, dict)]


# --- Tags ---


async def buscar_tags(nome: str) -> list[Tag]:
    """Search tags by name.

    Args:
        nome: Tag name to search for.

    Returns:
        List of matching tags.
    """
    data = _lista(await _get(TAGS_URL, params={"nome": nome}, ausencia="tags"), "tags", "tags")
    return [Tag.model_validate(t) for t in data if isinstance(t, dict)]


# --- Reusos ---


async def listar_reusos(
    nome_reuso: str | None = None,
    nome_autor: str | None = None,
    id_organizacao: str | None = None,
) -> list[ReusoIndice]:
    """List data reuses.

    Args:
        nome_reuso: Filter by reuse name.
        nome_autor: Filter by author name.
        id_organizacao: Filter by organization ID.

    Returns:
        List of reuses.
    """
    params: dict[str, str] = {}
    if nome_reuso:
        params["nomeReuso"] = nome_reuso
    if nome_autor:
        params["nomeAutor"] = nome_autor
    if id_organizacao:
        params["idOrganizacao"] = id_organizacao

    data: Any = await _get(REUSOS_URL, params=params, ausencia="reusos")
    items, _total = _paginado(data, "reusos", "reusos")
    return [ReusoIndice.model_validate(r) for r in items if isinstance(r, dict)]


async def detalhar_reuso(reuso_id: str) -> ReusoDetalhe | None:
    """Get full details of a data reuse.

    Args:
        reuso_id: Reuse ID.

    Returns:
        Reuse details or None if not found.
    """
    url = f"{REUSO_URL}/{reuso_id}"
    data = _objeto(await _get_detalhe(url, "reuso"), "reuso/{id}", "reuso")
    if data is None:
        return None
    return ReusoDetalhe.model_validate(data)
