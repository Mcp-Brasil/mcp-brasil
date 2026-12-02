"""HTTP client for the INPE environmental monitoring sources.

Fontes oficiais utilizadas (pós-migração da API legada descontinuada):
    - BD Queimadas (CSVs estáticos): dataserver-coids.inpe.br/queimadas/queimadas/focos/csv/
    - TerraBrasilis DETER (OGC WFS 2.0.0): alertas de desmatamento (Amazônia e Cerrado)
    - TerraBrasilis PRODES (OGC WFS 2.0.0): desmatamento anual consolidado (todos os 6 biomas)
    - Catálogo de satélites: catálogo oficial enriquecido com detecções do CSV diário vigente
"""

from __future__ import annotations

import csv
import io
import logging
import unicodedata
import zipfile
from datetime import date, timedelta
from typing import Any

from mcp_brasil._shared.http_client import http_get, http_get_bytes
from mcp_brasil.exceptions import HttpClientError

from .constants import (
    BIOMAS,
    CSV_TIMEOUT_SECONDS,
    DEFAULT_LIMIT,
    DETER_LAYERS,
    DETER_PROPERTY_NAMES,
    DIARIO_WINDOW_DAYS,
    INPE_SENTINEL_MISSING,
    MAX_DAILY_FILES,
    MAX_LIMIT,
    MAX_MONTHLY_FILES,
    NOME_NORMALIZADO_PARA_UF,
    PRODES_LAYERS,
    PRODES_PROPERTY_NAMES,
    QUEIMADAS_ANUAL_URL,
    QUEIMADAS_DIARIO_URL,
    QUEIMADAS_MENSAL_URL,
    SATELITES_CATALOGO,
    TERRABRASILIS_GEOSERVER,
    UF_PARA_CODIGO_IBGE,
    UF_PARA_NOME,
)
from .schemas import AlertaDeter, DadosProdes, FocoQueimada, Satelite

logger = logging.getLogger(__name__)

_CODIGO_IBGE_PARA_UF: dict[str, str] = {v: k for k, v in UF_PARA_CODIGO_IBGE.items()}


def _strip_accents(text: str) -> str:
    """Remove diacritics and uppercase string for robust accent-insensitive matching."""
    nfkd = unicodedata.normalize("NFKD", text.strip())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).upper()


def _escape_cql(value: str) -> str:
    """Escape single quotes for GeoServer CQL_FILTER string literals."""
    return value.replace("'", "''")


def _parse_iso_date(raw: str) -> date:
    """Parse YYYY-MM-DD string into a date object."""
    try:
        return date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise ValueError(
            f"Data inválida: '{raw}'. Use o formato YYYY-MM-DD (ex: 2024-08-15)."
        ) from exc


def _parse_optional_float(raw: str | None) -> float | None:
    """Parse optional CSV float field, treating empty strings and -999 sentinels as None."""
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    try:
        val = float(cleaned)
    except ValueError:
        return None
    if val <= INPE_SENTINEL_MISSING:
        return None
    return val


def _parse_optional_int(raw: str | None) -> int | None:
    """Parse optional CSV int field, treating empty strings and -999 sentinels as None."""
    val = _parse_optional_float(raw)
    if val is None:
        return None
    return int(val)


def _normalize_uf(estado_raw: str, estado_id_raw: str = "") -> str:
    """Normalize INPE state name or IBGE state code into a 2-letter UF."""
    estado_id = estado_id_raw.strip()
    if estado_id in _CODIGO_IBGE_PARA_UF:
        return _CODIGO_IBGE_PARA_UF[estado_id]

    cleaned = _strip_accents(estado_raw)
    if len(cleaned) == 2 and cleaned in UF_PARA_NOME:
        return cleaned
    if cleaned in NOME_NORMALIZADO_PARA_UF:
        return NOME_NORMALIZADO_PARA_UF[cleaned]
    return estado_raw.strip()


def _resolve_bioma_key(bioma: str | None) -> str:
    """Resolve user biome input (key or display name) to canonical biome key."""
    if not bioma:
        return "amazonia"
    norm = _strip_accents(bioma).lower().replace(" ", "_")
    aliases = {
        "amazonia": "amazonia",
        "amazonia_legal": "amazonia",
        "cerrado": "cerrado",
        "mata_atlantica": "mata_atlantica",
        "caatinga": "caatinga",
        "pampa": "pampa",
        "pantanal": "pantanal",
    }
    if norm in aliases:
        return aliases[norm]
    raise ValueError(f"Bioma desconhecido: '{bioma}'. Biomas válidos: {', '.join(BIOMAS.keys())}.")


def _decode_csv_payload(raw: bytes) -> str:
    """Decode raw CSV (or ZIP containing a CSV) bytes using UTF-8 with latin-1 fallback."""
    payload = raw
    if raw[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            csv_names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
            if not csv_names:
                return ""
            payload = zf.read(csv_names[0])

    try:
        return payload.decode("utf-8-sig")
    except UnicodeDecodeError:
        return payload.decode("latin-1", errors="replace")


def _iter_months(start: date, end: date) -> list[tuple[int, int]]:
    """Return ordered list of (year, month) tuples covering [start, end]."""
    months: list[tuple[int, int]] = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        months.append((year, month))
        if month == 12:
            year += 1
            month = 1
        else:
            month += 1
    return months


def _select_queimadas_sources(
    data_inicio: str | None,
    data_fim: str | None,
    *,
    hoje: date | None = None,
) -> tuple[str, list[list[str]]]:
    """Select the most efficient INPE CSV source(s) for a requested date range.

    Returns:
        Tuple (granularity, candidate_groups) where each group is a list of
        fallback URLs for a single time slice (e.g. [.csv, .zip]).
    """
    today = hoje or date.today()

    if not data_inicio and not data_fim:
        yesterday = today - timedelta(days=1)
        return (
            "diario_recente",
            [
                [
                    f"{QUEIMADAS_DIARIO_URL}/focos_diario_br_{today:%Y%m%d}.csv",
                    f"{QUEIMADAS_DIARIO_URL}/focos_diario_br_{yesterday:%Y%m%d}.csv",
                ]
            ],
        )

    start = _parse_iso_date(data_inicio) if data_inicio else _parse_iso_date(data_fim or "")
    end = _parse_iso_date(data_fim) if data_fim else start

    if end < start:
        raise ValueError(
            f"Intervalo de datas inválido: data_inicio ({start}) é posterior a data_fim ({end})."
        )

    span_days = (end - start).days + 1
    oldest_daily = today - timedelta(days=DIARIO_WINDOW_DAYS)

    # Caso 1: janela curta e recente -> arquivos diários (~100-300 KB cada)
    if span_days <= MAX_DAILY_FILES and start >= oldest_daily and end <= today:
        groups: list[list[str]] = []
        current = start
        while current <= end:
            groups.append([f"{QUEIMADAS_DIARIO_URL}/focos_diario_br_{current:%Y%m%d}.csv"])
            current += timedelta(days=1)
        return ("diario", groups)

    # Caso 2: até 3 meses -> arquivos mensais (.csv com fallback .zip)
    months = _iter_months(start, end)
    if len(months) <= MAX_MONTHLY_FILES:
        groups = [
            [
                f"{QUEIMADAS_MENSAL_URL}/focos_mensal_br_{y:04d}{m:02d}.csv",
                f"{QUEIMADAS_MENSAL_URL}/focos_mensal_br_{y:04d}{m:02d}.zip",
            ]
            for y, m in months
        ]
        return ("mensal", groups)

    # Caso 3: intervalo longo (> 3 meses) -> arquivo anual do satélite de referência
    years = list(range(start.year, end.year + 1))[:2]
    groups = [
        [
            f"{QUEIMADAS_ANUAL_URL}/focos_br_ref_{y:04d}.zip",
            f"{QUEIMADAS_ANUAL_URL}/focos_br_ref_{y:04d}.csv",
        ]
        for y in years
    ]
    return ("anual", groups)


def parse_focos_csv(
    csv_text: str,
    *,
    estado: str | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    satelite: str | None = None,
    limite: int = DEFAULT_LIMIT,
    default_satelite: str = "",
) -> list[FocoQueimada]:
    """Parse INPE Queimadas CSV text in memory with streaming filters and early exit.

    Supports both daily/monthly CSVs (``id``, ``data_hora_gmt``, ``satelite``) and
    annual reference-satellite CSVs (``id_bdq``/``foco_id``, ``data_pas``).
    """
    if not csv_text.strip():
        return []

    target_uf = _normalize_uf(estado) if estado else None
    target_ibge = UF_PARA_CODIGO_IBGE.get(target_uf, "") if target_uf else ""
    target_sat = satelite.strip().upper() if satelite else None
    cap = max(1, min(limite, MAX_LIMIT))

    focos: list[FocoQueimada] = []
    reader = csv.DictReader(io.StringIO(csv_text))

    for row in reader:
        if len(focos) >= cap:
            break

        raw_estado = (row.get("estado") or "").strip()
        raw_estado_id = (row.get("estado_id") or "").strip()
        uf = _normalize_uf(raw_estado, raw_estado_id)

        if target_uf and uf != target_uf and raw_estado_id != target_ibge:
            continue

        row_sat = (row.get("satelite") or default_satelite).strip()
        if target_sat and target_sat not in row_sat.upper():
            continue

        data_hora = (
            row.get("data_hora_gmt") or row.get("data_hora") or row.get("data_pas") or ""
        ).strip()
        row_date = data_hora[:10]
        if data_inicio and row_date and row_date < data_inicio:
            continue
        if data_fim and row_date and row_date > data_fim:
            continue

        lat_val = _parse_optional_float(row.get("lat") or row.get("latitude"))
        lon_val = _parse_optional_float(row.get("lon") or row.get("longitude"))

        focos.append(
            FocoQueimada(
                id=(row.get("id") or row.get("foco_id") or row.get("id_bdq") or "").strip(),
                latitude=lat_val if lat_val is not None else 0.0,
                longitude=lon_val if lon_val is not None else 0.0,
                data_hora=data_hora,
                satelite=row_sat,
                municipio=(row.get("municipio") or "").strip().title(),
                estado=uf,
                bioma=(row.get("bioma") or "").strip(),
                dias_sem_chuva=_parse_optional_int(
                    row.get("numero_dias_sem_chuva") or row.get("dias_sem_chuva")
                ),
                precipitacao=_parse_optional_float(row.get("precipitacao")),
                risco_fogo=_parse_optional_float(row.get("risco_fogo")),
                frp=_parse_optional_float(row.get("frp")),
            )
        )

    return focos


async def _download_first_available(urls: list[str]) -> bytes | None:
    """Try candidate URLs in order and return bytes from the first HTTP 200 response."""
    last_exc: HttpClientError | None = None
    for url in urls:
        try:
            return await http_get_bytes(url, timeout=CSV_TIMEOUT_SECONDS)
        except HttpClientError as exc:
            last_exc = exc
            if "HTTP 404" in str(exc):
                logger.debug("INPE CSV candidate not found (404): %s", url)
                continue
            raise
    if last_exc is not None:
        logger.debug("No candidate URL available in group: %s", urls)
    return None


async def buscar_focos(
    *,
    estado: str | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    satelite: str | None = None,
    limite: int = DEFAULT_LIMIT,
) -> list[FocoQueimada]:
    """Fetch fire hotspots from INPE BD Queimadas CSV server.

    Downloads the appropriate daily, monthly, or annual CSV/ZIP file from
    ``dataserver-coids.inpe.br`` and filters rows in memory.

    Args:
        estado: 2-letter state code (e.g. "PA", "MT") or state name.
        data_inicio: Start date in YYYY-MM-DD format.
        data_fim: End date in YYYY-MM-DD format.
        satelite: Satellite name filter (e.g. "AQUA_M-T", "NPP-375", "GOES-19").
        limite: Maximum number of results (1..200).
    """
    cap = max(1, min(limite, MAX_LIMIT))
    granularity, candidate_groups = _select_queimadas_sources(data_inicio, data_fim)
    default_sat = "AQUA_M-T" if granularity == "anual" else ""

    focos: list[FocoQueimada] = []
    any_downloaded = False

    for group in candidate_groups:
        if len(focos) >= cap:
            break
        raw = await _download_first_available(group)
        if raw is None:
            continue
        any_downloaded = True
        csv_text = _decode_csv_payload(raw)
        remaining = cap - len(focos)
        focos.extend(
            parse_focos_csv(
                csv_text,
                estado=estado,
                data_inicio=data_inicio,
                data_fim=data_fim,
                satelite=satelite,
                limite=remaining,
                default_satelite=default_sat,
            )
        )

    if not any_downloaded:
        return []

    return focos[:cap]


async def buscar_alertas_deter(
    *,
    bioma: str | None = None,
    estado: str | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    limite: int = DEFAULT_LIMIT,
) -> list[AlertaDeter]:
    """Fetch DETER deforestation alerts via TerraBrasilis OGC WFS 2.0.0.

    Args:
        bioma: Biome key or name ("amazonia" or "cerrado"). Defaults to "amazonia".
        estado: 2-letter state code (e.g. "PA", "MT").
        data_inicio: Start date in YYYY-MM-DD format.
        data_fim: End date in YYYY-MM-DD format.
        limite: Maximum number of alerts to fetch (1..200).
    """
    bioma_key = _resolve_bioma_key(bioma)
    if bioma_key not in DETER_LAYERS:
        raise ValueError(
            f"O sistema DETER monitora apenas os biomas Amazônia e Cerrado "
            f"(recebido: '{bioma}'). Para {BIOMAS.get(bioma_key, bioma_key)}, "
            "utilize a consulta anual do PRODES (consultar_desmatamento)."
        )

    workspace, layer_name = DETER_LAYERS[bioma_key]
    wfs_url = f"{TERRABRASILIS_GEOSERVER}/{workspace}/wfs"
    cap = max(1, min(limite, MAX_LIMIT))

    clauses: list[str] = []
    if estado:
        uf = _normalize_uf(estado)
        clauses.append(f"uf='{_escape_cql(uf)}'")
    if data_inicio:
        d_ini = _parse_iso_date(data_inicio)
        clauses.append(f"view_date >= {d_ini.isoformat()}")
    if data_fim:
        d_fim = _parse_iso_date(data_fim)
        clauses.append(f"view_date <= {d_fim.isoformat()}")

    params: dict[str, Any] = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeNames": layer_name,
        "outputFormat": "application/json",
        "propertyName": DETER_PROPERTY_NAMES,
        "sortBy": "view_date D",
        "count": str(cap),
    }
    if clauses:
        params["CQL_FILTER"] = " AND ".join(clauses)

    try:
        data: dict[str, Any] = await http_get(wfs_url, params=params, timeout=CSV_TIMEOUT_SECONDS)
    except HttpClientError as exc:
        if "HTTP 400" not in str(exc) or "propertyName" not in params:
            raise
        # Workspaces como Pantanal, Caatinga e Mata Atlântica retornam HTTP 400
        # no GeoServer quando propertyName exclui a geometria na projeção GeoJSON.
        logger.debug(
            "TerraBrasilis WFS %s rejeitou propertyName (HTTP 400); tentando sem propertyName",
            workspace,
        )
        fallback_params = {k: v for k, v in params.items() if k != "propertyName"}
        data = await http_get(wfs_url, params=fallback_params, timeout=CSV_TIMEOUT_SECONDS)
    features: list[dict[str, Any]] = data.get("features", []) if isinstance(data, dict) else []
    bioma_label = BIOMAS[bioma_key]

    alertas: list[AlertaDeter] = []
    for feat in features:
        props = feat.get("properties") or {}
        area = props.get("areamunkm")
        if area is None:
            area = props.get("areatotalkm") or 0.0
        alertas.append(
            AlertaDeter(
                id=str(props.get("gid") or feat.get("id") or ""),
                data=str(props.get("view_date") or ""),
                area_km2=float(area),
                municipio=str(props.get("municipality") or "").strip().title(),
                estado=_normalize_uf(str(props.get("uf") or "")),
                bioma=bioma_label,
                classe=str(props.get("classname") or ""),
                satelite=str(props.get("satellite") or ""),
                sensor=str(props.get("sensor") or ""),
            )
        )

    return alertas


async def buscar_dados_prodes(
    *,
    bioma: str | None = None,
    estado: str | None = None,
    ano: int | None = None,
    limite: int = DEFAULT_LIMIT,
) -> list[DadosProdes]:
    """Fetch PRODES annual deforestation polygons via TerraBrasilis OGC WFS 2.0.0.

    Supports all 6 Brazilian biomes (Amazônia, Cerrado, Pantanal, Caatinga,
    Mata Atlântica, and Pampa). Handles upstream schema differences where
    Amazônia stores 2-letter UF codes while other biomes store full state names.

    Args:
        bioma: Biome key or name (e.g. "amazonia", "cerrado", "pantanal").
        estado: 2-letter state code (e.g. "PA", "MT", "GO").
        ano: Reference year (e.g. 2023).
        limite: Maximum number of records returned (ordered by largest area_km).
    """
    bioma_key = _resolve_bioma_key(bioma)
    workspace, layer_name = PRODES_LAYERS[bioma_key]
    wfs_url = f"{TERRABRASILIS_GEOSERVER}/{workspace}/wfs"
    cap = max(1, min(limite, MAX_LIMIT))

    clauses: list[str] = []
    if estado:
        uf = _normalize_uf(estado)
        nome_oficial = UF_PARA_NOME.get(uf, uf)
        nome_sem_acento = _strip_accents(nome_oficial)
        candidatos = sorted({uf, nome_oficial, nome_sem_acento})
        in_list = ",".join(f"'{_escape_cql(c)}'" for c in candidatos)
        clauses.append(f"state IN ({in_list})")
    if ano is not None:
        clauses.append(f"year={int(ano)}")

    params: dict[str, Any] = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeNames": layer_name,
        "outputFormat": "application/json",
        "propertyName": PRODES_PROPERTY_NAMES,
        "sortBy": "area_km D",
        "count": str(cap),
    }
    if clauses:
        params["CQL_FILTER"] = " AND ".join(clauses)

    try:
        data: dict[str, Any] = await http_get(wfs_url, params=params, timeout=CSV_TIMEOUT_SECONDS)
    except HttpClientError as exc:
        if "HTTP 400" not in str(exc) or "propertyName" not in params:
            raise
        # Workspaces como Pantanal, Caatinga e Mata Atlântica retornam HTTP 400
        # no GeoServer quando propertyName exclui a geometria na projeção GeoJSON.
        logger.debug(
            "TerraBrasilis WFS %s rejeitou propertyName (HTTP 400); tentando sem propertyName",
            workspace,
        )
        fallback_params = {k: v for k, v in params.items() if k != "propertyName"}
        data = await http_get(wfs_url, params=fallback_params, timeout=CSV_TIMEOUT_SECONDS)
    features: list[dict[str, Any]] = data.get("features", []) if isinstance(data, dict) else []
    bioma_label = BIOMAS[bioma_key]

    resultados: list[DadosProdes] = []
    for feat in features:
        props = feat.get("properties") or {}
        resultados.append(
            DadosProdes(
                ano=int(props.get("year") or 0),
                bioma=bioma_label,
                area_km2=float(props.get("area_km") or 0.0),
                estado=_normalize_uf(str(props.get("state") or "")),
                municipio=str(props.get("municipality") or "—"),
                classe=str(props.get("class_name") or ""),
                satelite=str(props.get("satellite") or ""),
            )
        )

    return resultados


async def listar_satelites() -> list[Satelite]:
    """Return monitoring satellites used by INPE (Queimadas, DETER, and PRODES).

    Uses the authoritative satellite catalog and enriches it with any new
    satellite identifiers observed in the latest daily BD Queimadas CSV.
    """
    catalogo: dict[str, str] = dict(SATELITES_CATALOGO)

    # Enriquecimento best-effort com satélites ativos no CSV diário mais recente
    try:
        _, groups = _select_queimadas_sources(None, None)
        raw = await _download_first_available(groups[0])
        if raw:
            csv_text = _decode_csv_payload(raw)
            reader = csv.DictReader(io.StringIO(csv_text))
            ativos: set[str] = set()
            for row in reader:
                sat = (row.get("satelite") or "").strip()
                if sat:
                    ativos.add(sat)
            for sat in sorted(ativos):
                if sat not in catalogo:
                    catalogo[sat] = "Detectado no CSV diário do Programa Queimadas/INPE"
    except HttpClientError as exc:
        logger.debug("Enriquecimento de satélites via CSV diário ignorado: %s", exc)

    return [Satelite(nome=nome, descricao=desc) for nome, desc in catalogo.items()]
