"""Cliente do STJ: espelhos de acórdãos do Portal de Dados Abertos (CKAN).

O SCON (scon.stj.jus.br) bloqueia clientes automatizados com desafio do
Cloudflare. O Portal de Dados Abertos do STJ publica os "Espelhos de
acórdãos" de cada órgão julgador em um JSON por mês, com licença CC-BY e sem
cadastro. Não há busca no servidor, então este módulo:

1. lista os arquivos mensais de cada órgão (``package_show`` do CKAN);
2. baixa os N meses mais recentes (gzip, ~11 MB por mês somando os 10 órgãos);
3. filtra localmente por termos (AND), frases entre aspas e exclusões (``-termo``),
   sem diferenciar acentos nem maiúsculas.

Arquivos mensais não mudam depois de publicados: ficam num cache LRU em
memória. Falha da fonte vira ``HttpClientError``; lista vazia só quando os
arquivos foram lidos e nada casou.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

from mcp_brasil._shared.http_client import http_get
from mcp_brasil._shared.rate_limiter import RateLimiter
from mcp_brasil.exceptions import HttpClientError

from .constants import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    STJ_CACHE_ARQUIVOS_MAX,
    STJ_CACHE_LISTA_TTL,
    STJ_CKAN_PACKAGE_SHOW,
    STJ_DATASET_PREFIXO,
    STJ_FONTE_FALHOU,
    STJ_MESES_MAX,
    STJ_MESES_PADRAO,
    STJ_ORGAOS,
    STJ_PROCESSO_URL,
    STJ_TIMEOUT,
)
from .schemas import BuscaSTJ, Jurisprudencia

logger = logging.getLogger(__name__)

_rate_limiter = RateLimiter(max_requests=120, period=60.0)

_ARQUIVO_MENSAL = re.compile(r"^(\d{4})(\d{2})(\d{2})\.json$")


@dataclass(frozen=True)
class _Arquivo:
    nome: str
    url: str

    @property
    def mes(self) -> str:
        m = _ARQUIVO_MENSAL.match(self.nome)
        return f"{m.group(1)}-{m.group(2)}" if m else self.nome


@dataclass(frozen=True)
class _Registro:
    acordao: Jurisprudencia
    texto: str  # texto normalizado para busca
    data: str  # AAAAMMDD, para ordenar


# url do arquivo mensal → registros
_cache_arquivos: OrderedDict[str, list[_Registro]] = OrderedDict()
# slug do órgão → (instante, arquivos mensais em ordem crescente)
_cache_listas: dict[str, tuple[float, list[_Arquivo]]] = {}


def limpar_cache() -> None:
    """Esvazia os caches (usado nos testes)."""
    _cache_arquivos.clear()
    _cache_listas.clear()


def _normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto)
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sem_acento.lower()).strip()


def resolver_orgaos(orgao: str | None) -> list[str]:
    """Converte o nome do órgão julgador nos slugs dos datasets.

    Aceita "Terceira Turma", "terceira-turma", "3ª turma", "corte especial".
    ``None`` ou vazio significa todos os órgãos.

    Raises:
        ValueError: órgão desconhecido.
    """
    if not orgao or not orgao.strip():
        return list(STJ_ORGAOS)
    ordinais = {
        "1": "primeira",
        "2": "segunda",
        "3": "terceira",
        "4": "quarta",
        "5": "quinta",
        "6": "sexta",
    }
    chave = _normalizar(orgao).replace("ª", "a").replace("º", "o")
    chave = re.sub(r"\b([1-6])\s*[ao]?\b", lambda m: ordinais[m.group(1)], chave)
    chave = re.sub(r"[^a-z]+", "-", chave).strip("-")
    if chave in STJ_ORGAOS:
        return [chave]
    disponiveis = ", ".join(STJ_ORGAOS.values())
    raise ValueError(f"Órgão julgador '{orgao}' não reconhecido. Use um de: {disponiveis}.")


def _parse_consulta(query: str) -> tuple[list[str], list[str]]:
    """Separa a consulta em termos obrigatórios e excluídos (já normalizados).

    Trechos entre aspas viram um termo só (frase exata).
    """
    obrigatorios: list[str] = []
    excluidos: list[str] = []
    for m in re.finditer(r'(-?)"([^"]+)"|(-?)(\S+)', query):
        negado = (m.group(1) or m.group(3)) == "-"
        termo = _normalizar(m.group(2) or m.group(4) or "").strip('"')
        if not termo or termo in {"e", "and"}:
            continue
        (excluidos if negado else obrigatorios).append(termo)
    return obrigatorios, excluidos


def _texto(valor: Any) -> str:
    if valor is None:
        return ""
    if isinstance(valor, list):
        return " ".join(_texto(v) for v in valor)
    return str(valor)


def _data_br(aaaammdd: str) -> str | None:
    if len(aaaammdd) == 8 and aaaammdd.isdigit():
        return f"{aaaammdd[6:]}/{aaaammdd[4:6]}/{aaaammdd[:4]}"
    return aaaammdd or None


def _parse_espelho(raw: dict[str, Any]) -> _Registro:
    sigla = (raw.get("siglaClasse") or "").strip()
    numero = (raw.get("numeroProcesso") or "").strip()
    registro = (raw.get("numeroRegistro") or "").strip()
    data = str(raw.get("dataDecisao") or "").strip()
    publicacao = _texto(raw.get("dataPublicacao"))
    acordao = Jurisprudencia(
        tribunal="STJ",
        ementa=raw.get("ementa"),
        relator=raw.get("ministroRelator"),
        numero_processo=numero or None,
        classe=sigla or raw.get("descricaoClasse"),
        data_julgamento=_data_br(data),
        data_publicacao=re.sub(r"\s+", " ", publicacao).strip() or None,
        orgao_julgador=raw.get("nomeOrgaoJulgador"),
        decisao=raw.get("decisao"),
        url=STJ_PROCESSO_URL.format(registro=registro) if registro else None,
    )
    campos = [
        raw.get("ementa"),
        raw.get("teseJuridica"),
        raw.get("tema"),
        raw.get("termosAuxiliares"),
        raw.get("descricaoClasse"),
        f"{sigla} {numero}",
        raw.get("ministroRelator"),
        raw.get("referenciasLegislativas"),
    ]
    return _Registro(acordao=acordao, texto=_normalizar(_texto(campos)), data=data)


def _erro_fonte(exc: BaseException) -> HttpClientError:
    status = exc.status_code if isinstance(exc, HttpClientError) else None
    return HttpClientError(STJ_FONTE_FALHOU.format(erro=exc), status_code=status)


async def _get(url: str, params: dict[str, Any] | None = None) -> Any:
    async with _rate_limiter:
        return await http_get(url, params=params, timeout=STJ_TIMEOUT, max_retries=1)


async def _listar_arquivos(slug: str) -> list[_Arquivo]:
    """Arquivos mensais do órgão, do mais antigo ao mais recente."""
    em_cache = _cache_listas.get(slug)
    if em_cache and time.monotonic() - em_cache[0] < STJ_CACHE_LISTA_TTL:
        return em_cache[1]
    try:
        data = await _get(STJ_CKAN_PACKAGE_SHOW, params={"id": STJ_DATASET_PREFIXO + slug})
    except HttpClientError as exc:
        raise _erro_fonte(exc) from exc
    if not isinstance(data, dict) or not data.get("success"):
        raise _erro_fonte(ValueError(f"resposta inesperada do CKAN para {slug}"))
    recursos = data.get("result", {}).get("resources", [])
    arquivos = sorted(
        (
            _Arquivo(nome=r["name"], url=r["url"])
            for r in recursos
            if isinstance(r, dict)
            and _ARQUIVO_MENSAL.match(str(r.get("name") or ""))
            and r.get("url")
        ),
        key=lambda a: a.nome,
    )
    if not arquivos:
        raise _erro_fonte(ValueError(f"o dataset {STJ_DATASET_PREFIXO + slug} não lista arquivos"))
    _cache_listas[slug] = (time.monotonic(), arquivos)
    return arquivos


async def _carregar(arquivo: _Arquivo) -> list[_Registro]:
    if arquivo.url in _cache_arquivos:
        _cache_arquivos.move_to_end(arquivo.url)
        return _cache_arquivos[arquivo.url]
    try:
        data = await _get(arquivo.url)
    except HttpClientError as exc:
        raise _erro_fonte(exc) from exc
    if not isinstance(data, list):
        raise _erro_fonte(ValueError(f"{arquivo.nome} não é uma lista de acórdãos"))
    registros = [_parse_espelho(d) for d in data if isinstance(d, dict)]
    _cache_arquivos[arquivo.url] = registros
    while len(_cache_arquivos) > STJ_CACHE_ARQUIVOS_MAX:
        _cache_arquivos.popitem(last=False)
    return registros


async def _registros_do_orgao(slug: str, meses: int) -> tuple[list[_Registro], list[str]]:
    arquivos = (await _listar_arquivos(slug))[-meses:]
    lotes = await asyncio.gather(*(_carregar(a) for a in arquivos))
    return [r for lote in lotes for r in lote], [a.mes for a in arquivos]


def _pontuar(texto: str, obrigatorios: list[str], excluidos: list[str]) -> int:
    """Ocorrências dos termos; 0 quando falta algum ou aparece um excluído."""
    if any(t in texto for t in excluidos):
        return 0
    total = 0
    for termo in obrigatorios:
        n = texto.count(termo)
        if n == 0:
            return 0
        total += n
    return total


async def buscar_stj(
    query: str,
    pagina: int = 1,
    tamanho: int = DEFAULT_PAGE_SIZE,
    orgao: str | None = None,
    meses: int = STJ_MESES_PADRAO,
) -> BuscaSTJ:
    """Busca acórdãos do STJ nos espelhos mensais mais recentes.

    Raises:
        ValueError: consulta vazia ou órgão desconhecido.
        HttpClientError: nenhum órgão pôde ser lido (falha da fonte).
    """
    obrigatorios, excluidos = _parse_consulta(query)
    if not obrigatorios:
        raise ValueError("Informe ao menos um termo de busca (ex.: 'dano moral').")
    slugs = resolver_orgaos(orgao)
    meses = max(1, min(meses, STJ_MESES_MAX))
    tamanho = max(1, min(tamanho, MAX_PAGE_SIZE))
    pagina = max(1, pagina)

    respostas = await asyncio.gather(
        *(_registros_do_orgao(s, meses) for s in slugs), return_exceptions=True
    )
    registros: list[_Registro] = []
    meses_lidos: set[str] = set()
    falhas: list[str] = []
    primeiro_erro: BaseException | None = None
    for slug, resposta in zip(slugs, respostas, strict=True):
        if isinstance(resposta, BaseException):
            logger.warning("STJ %s: %s", slug, resposta)
            falhas.append(STJ_ORGAOS[slug])
            primeiro_erro = primeiro_erro or resposta
            continue
        lote, lidos = resposta
        registros.extend(lote)
        meses_lidos.update(lidos)

    if len(falhas) == len(slugs):
        if isinstance(primeiro_erro, HttpClientError):
            raise primeiro_erro
        raise _erro_fonte(primeiro_erro or RuntimeError("sem resposta"))

    pontuados = [(p, r) for r in registros if (p := _pontuar(r.texto, obrigatorios, excluidos))]
    pontuados.sort(key=lambda pr: (pr[0], pr[1].data), reverse=True)
    inicio = (pagina - 1) * tamanho
    return BuscaSTJ(
        resultados=[r.acordao for _, r in pontuados[inicio : inicio + tamanho]],
        total=len(pontuados),
        acordaos_lidos=len(registros),
        meses=sorted(meses_lidos),
        orgaos=[STJ_ORGAOS[s] for s in slugs if STJ_ORGAOS[s] not in falhas],
        orgaos_com_falha=falhas,
    )
