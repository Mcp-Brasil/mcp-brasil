"""HTTP client for Jurisprudência (STF, STJ, TST).

Each court exposes the backend of its own search portal:

- STF: Elasticsearch behind ``POST jurisprudencia.stf.jus.br/api/search/search``
  (bases ``acordaos`` and ``sumulas``; repercussão geral themes live inside
  ``acordaos`` as ``documental_tese_*`` fields).
- TST: ``POST jurisprudencia-backend.tst.jus.br/rest/pesquisa-textual/{i}/{n}``.
- STJ: the SCON is behind a Cloudflare challenge; searches use the monthly
  "espelhos de acórdãos" from the STJ open data portal (see ``client_stj``).

Failures (HTTP error, timeout, unexpected payload) raise ``HttpClientError``.
An empty list means the court answered and found nothing (issues #26 and #62).
"""

from __future__ import annotations

import logging
import re
from typing import Any

from mcp_brasil._shared.http_client import http_post
from mcp_brasil._shared.rate_limiter import RateLimiter
from mcp_brasil.exceptions import HttpClientError

from .constants import (
    DEFAULT_PAGE_SIZE,
    JURIS_MAX_RETRIES,
    JURIS_TIMEOUT,
    MAX_PAGE_SIZE,
    STF_API_BASE,
    STF_CAMPOS_ACORDAOS,
    STF_CAMPOS_INFORMATIVOS,
    STF_CAMPOS_REPERCUSSAO,
    STF_CAMPOS_SUMULAS,
    TST_API_BASE,
    TST_CONSULTA_PROCESSO_URL,
)
from .schemas import Jurisprudencia, RepercussaoGeral, Sumula

logger = logging.getLogger(__name__)

_rate_limiter = RateLimiter(max_requests=20, period=60.0)

_HEADERS = {
    "Accept": "application/json",
    "Content-Type": "application/json",
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/137.0.0.0 Safari/537.36"
    ),
}


def _tamanho_valido(tamanho: int) -> int:
    return max(1, min(tamanho, MAX_PAGE_SIZE))


async def _post(url: str, body: dict[str, Any], fonte: str) -> Any:
    """POST with rate limiting, short timeout and a source-named error."""
    async with _rate_limiter:
        try:
            return await http_post(
                url,
                json_body=body,
                headers=_HEADERS,
                timeout=JURIS_TIMEOUT,
                max_retries=JURIS_MAX_RETRIES,
            )
        except HttpClientError as exc:
            logger.warning("%s: falha na busca de jurisprudência: %s", fonte, exc)
            raise HttpClientError(
                f"Busca de jurisprudência do {fonte} indisponível: {exc}. "
                "Isso é falha da fonte, não ausência de resultados.",
                status_code=exc.status_code,
            ) from exc


# === STF ===

_STF_OPERADORES = (
    (re.compile(r"\bN[ÃA]O\b"), "NOT"),
    (re.compile(r"\bOU\b"), "OR"),
    (re.compile(r"\bE\b"), "AND"),
)


def _stf_query_string(query: str) -> str:
    """Translate the portal's operators (E, OU, NÃO, $) to Lucene syntax."""
    texto = query.strip()
    for padrao, op in _STF_OPERADORES:
        texto = padrao.sub(op, texto)
    return texto.replace("$", "*")


def _stf_body(
    base: str,
    query: str | None,
    campos: list[str],
    tamanho: int,
    inicio: int = 0,
    filtros: list[dict[str, Any]] | None = None,
    ordenar_por_data: bool = False,
) -> dict[str, Any]:
    filtro: list[dict[str, Any]] = [{"term": {"base": base}}, *(filtros or [])]
    must: list[dict[str, Any]] = []
    if query and query.strip():
        must.append(
            {
                "query_string": {
                    "query": _stf_query_string(query),
                    "default_operator": "AND",
                    "fields": campos,
                }
            }
        )
    body: dict[str, Any] = {
        "query": {"bool": {"filter": filtro, "must": must}},
        "size": tamanho,
        "from": inicio,
    }
    if ordenar_por_data or not must:
        body["sort"] = [{"julgamento_data": {"order": "desc"}}]
    return body


def _stf_hits(data: Any) -> list[dict[str, Any]]:
    """Extract ``_source`` documents from the STF Elasticsearch response."""
    result = data.get("result") if isinstance(data, dict) else None
    hits = result.get("hits") if isinstance(result, dict) else None
    if not isinstance(hits, dict) or not isinstance(hits.get("hits"), list):
        raise HttpClientError(
            "Busca de jurisprudência do STF indisponível: resposta inesperada de "
            f"{STF_API_BASE} (sem 'result.hits'). O portal pode ter mudado."
        )
    return [h["_source"] for h in hits["hits"] if isinstance(h, dict) and h.get("_source")]


def _primeiro(valor: Any) -> str | None:
    if isinstance(valor, list):
        return str(valor[0]) if valor else None
    return str(valor) if valor else None


def _parse_stf_resultado(raw: dict[str, Any]) -> Jurisprudencia:
    """Parse an STF acórdão (``base=acordaos``)."""
    return Jurisprudencia(
        tribunal="STF",
        ementa=raw.get("ementa_texto"),
        relator=raw.get("relator_processo_nome") or _primeiro(raw.get("ministro_facet")),
        numero_processo=raw.get("titulo") or raw.get("processo_codigo_completo"),
        classe=raw.get("processo_classe_processual_unificada_classe_sigla"),
        data_julgamento=raw.get("julgamento_data"),
        data_publicacao=raw.get("publicacao_data"),
        orgao_julgador=raw.get("orgao_julgador"),
        decisao=raw.get("acordao_ata"),
        url=raw.get("inteiro_teor_url") or raw.get("acompanhamento_processual_url"),
    )


async def buscar_stf(
    query: str,
    pagina: int = 1,
    tamanho: int = DEFAULT_PAGE_SIZE,
) -> list[Jurisprudencia]:
    """Search STF jurisprudence (acórdãos)."""
    tamanho = _tamanho_valido(tamanho)
    body = _stf_body(
        "acordaos", query, STF_CAMPOS_ACORDAOS, tamanho, inicio=(max(pagina, 1) - 1) * tamanho
    )
    data = await _post(STF_API_BASE, body, "STF")
    return [_parse_stf_resultado(r) for r in _stf_hits(data)]


def _parse_stf_informativo(raw: dict[str, Any]) -> Jurisprudencia:
    """Parse an STF informativo note (``base=novo_informativo``)."""
    data = raw.get("julgamento_data")
    volume = raw.get("volume_informativo")
    titulo = raw.get("titulo_noticia")
    return Jurisprudencia(
        tribunal="STF",
        ementa=raw.get("resumo_noticia") or raw.get("conteudo_noticia"),
        relator=raw.get("relator_processo_nome") or _primeiro(raw.get("ministro_facet")),
        numero_processo=raw.get("titulo"),
        classe=raw.get("processo_classe_processual_unificada_classe_sigla"),
        data_julgamento=data[:10] if isinstance(data, str) else None,
        orgao_julgador=raw.get("orgao_julgador"),
        decisao=f"Informativo {volume}: {titulo}" if volume and titulo else titulo,
        url=raw.get("informativo_url") or raw.get("acompanhamento_processual_url"),
    )


async def buscar_informativos_stf(
    query: str | None = None, tamanho: int = DEFAULT_PAGE_SIZE
) -> list[Jurisprudencia]:
    """Search STF informativos (base ``novo_informativo``), newest first without query."""
    body = _stf_body("novo_informativo", query, STF_CAMPOS_INFORMATIVOS, _tamanho_valido(tamanho))
    data = await _post(STF_API_BASE, body, "STF")
    return [_parse_stf_informativo(r) for r in _stf_hits(data)]


# === TST ===


def _tst_link(numeracao: Any) -> str | None:
    """Build the TST case-lookup URL from the ``numeracaoUnica`` object."""
    if not isinstance(numeracao, dict):
        return None
    try:
        return (
            f"{TST_CONSULTA_PROCESSO_URL}?consulta=Consultar&conscsjt="
            f"&numeroTst={int(numeracao['numero'])}&digitoTst={int(numeracao['digito']):02d}"
            f"&anoTst={int(numeracao['ano'])}&orgaoTst={int(numeracao['orgao'])}"
            f"&tribunalTst={int(numeracao['tribunal']):02d}&varaTst={int(numeracao['vara']):04d}"
        )
    except (KeyError, TypeError, ValueError):
        return None


def _parse_tst_resultado(raw: dict[str, Any]) -> Jurisprudencia:
    """Parse a TST ``registro`` from ``/rest/pesquisa-textual``."""
    orgao = raw.get("orgaoJudicante")
    return Jurisprudencia(
        tribunal="TST",
        ementa=raw.get("ementa"),
        relator=raw.get("nomRelatorSemTratamento") or raw.get("nomRelator"),
        numero_processo=raw.get("numFormatado") or raw.get("numero"),
        classe=raw.get("codFase"),
        data_julgamento=raw.get("dtaJulgamento"),
        data_publicacao=raw.get("dtaPublicacao"),
        orgao_julgador=orgao.get("descricao") if isinstance(orgao, dict) else None,
        decisao=raw.get("dispositivo"),
        url=_tst_link(raw.get("numeracaoUnica")),
    )


def _tst_body(query: str) -> dict[str, Any]:
    texto = query.strip()
    # Sem "tipos" o backend ignora os termos e devolve o acervo inteiro.
    body: dict[str, Any] = {"tipos": ["ACORDAO"]}
    if len(texto) > 2 and texto.startswith('"') and texto.endswith('"'):
        body["termoExato"] = texto.strip('"')
    else:
        body["e"] = texto
    return body


async def buscar_tst(
    query: str,
    pagina: int = 1,
    tamanho: int = DEFAULT_PAGE_SIZE,
) -> list[Jurisprudencia]:
    """Search TST jurisprudence (acórdãos)."""
    tamanho = _tamanho_valido(tamanho)
    inicio = (max(pagina, 1) - 1) * tamanho + 1
    data = await _post(f"{TST_API_BASE}/{inicio}/{tamanho}", _tst_body(query), "TST")
    if not isinstance(data, dict) or not isinstance(data.get("registros", []), list):
        raise HttpClientError(
            "Busca de jurisprudência do TST indisponível: resposta inesperada de "
            f"{TST_API_BASE} (sem 'registros'). O portal pode ter mudado."
        )
    registros = data.get("registros") or []
    return [
        _parse_tst_resultado(r["registro"])
        for r in registros
        if isinstance(r, dict) and isinstance(r.get("registro"), dict)
    ]


# === Súmulas ===


def _to_int(valor: Any) -> int | None:
    if isinstance(valor, int):
        return valor
    if isinstance(valor, str):
        digitos = re.sub(r"\D", "", valor)
        return int(digitos) if digitos else None
    return None


def _parse_sumula(raw: dict[str, Any], tribunal: str) -> Sumula:
    """Parse an STF súmula (``base=sumulas``)."""
    texto = raw.get("sumula_texto")
    return Sumula(
        tribunal=tribunal.upper(),
        numero=_to_int(raw.get("sumula_numero")),
        enunciado=texto.strip() if isinstance(texto, str) else None,
        referencia_legislativa=raw.get("documental_legislacao_citada_texto"),
        situacao=raw.get("situacao_sumula"),
        data_aprovacao=raw.get("julgamento_data"),
        vinculante=bool(raw.get("is_vinculante")),
    )


async def buscar_sumulas_stf(query: str | None = None, tamanho: int = 20) -> list[Sumula]:
    """Search STF súmulas (including vinculantes)."""
    body = _stf_body("sumulas", query, STF_CAMPOS_SUMULAS, _tamanho_valido(tamanho))
    data = await _post(STF_API_BASE, body, "STF")
    return [_parse_sumula(r, "STF") for r in _stf_hits(data)]


# === Repercussão Geral ===

_TEMA_RE = re.compile(r"^\s*(\d+)\s*-\s*(.*)$", re.DOTALL)


def _parse_repercussao(raw: dict[str, Any]) -> RepercussaoGeral:
    """Parse an STF acórdão carrying a repercussão geral theme."""
    tema_texto = (raw.get("documental_tese_tema_texto") or "").strip()
    match = _TEMA_RE.match(tema_texto)
    numero = int(match.group(1)) if match else None
    titulo = match.group(2).strip() if match else (tema_texto or None)
    tese = raw.get("documental_tese_texto")
    return RepercussaoGeral(
        numero_tema=numero,
        titulo=titulo,
        descricao=raw.get("ementa_texto"),
        relator=raw.get("relator_processo_nome") or _primeiro(raw.get("ministro_facet")),
        leading_case=raw.get("titulo"),
        situacao="Tese fixada" if tese else None,
        data_reconhecimento=raw.get("julgamento_data"),
        tese=tese.strip() if isinstance(tese, str) else None,
    )


async def buscar_repercussao_geral(
    query: str | None = None,
    tema: int | None = None,
    tamanho: int = 20,
) -> list[RepercussaoGeral]:
    """Search STF repercussão geral themes (one entry per theme)."""
    filtros: list[dict[str, Any]] = [{"exists": {"field": "documental_tese_tema_texto"}}]
    if tema:
        filtros.append({"match_phrase_prefix": {"documental_tese_tema_texto": f"{tema} -"}})
    body = _stf_body(
        "acordaos",
        query,
        STF_CAMPOS_REPERCUSSAO,
        # Cada tema aparece em vários acórdãos (RG e mérito); busca a mais para deduplicar.
        _tamanho_valido(tamanho * 3),
        filtros=filtros,
        ordenar_por_data=True,
    )
    data = await _post(STF_API_BASE, body, "STF")

    temas: dict[int | str, RepercussaoGeral] = {}
    for raw in _stf_hits(data):
        item = _parse_repercussao(raw)
        if tema and item.numero_tema != tema:
            continue  # match_phrase_prefix "11 -" também casa o tema 1113
        chave: int | str = item.numero_tema or (item.titulo or "")
        atual = temas.get(chave)
        # Prefere o acórdão que traz a tese fixada.
        if atual is None or (not atual.tese and item.tese):
            temas[chave] = item
    return list(temas.values())[:tamanho]
