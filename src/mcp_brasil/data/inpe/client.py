"""HTTP client for the INPE data sources.

Sources:
    - Programa Queimadas (INPE/COIDS): static CSV/ZIP file server for fire hotspots
    - TerraBrasilis GeoServer WFS: GeoJSON endpoints for DETER and PRODES
    - Satélites: official catalog of active monitoring satellites
"""

from __future__ import annotations

import asyncio
import csv
import io
import logging
import math
import re
import unicodedata
import zipfile
from collections.abc import Iterable
from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx

from mcp_brasil._shared.http_client import create_client
from mcp_brasil.exceptions import HttpClientError
from mcp_brasil.settings import HTTP_BACKOFF_BASE, HTTP_MAX_RETRIES, HTTP_TIMEOUT

from .constants import (
    BIOMAS,
    DEFAULT_LIMIT,
    DEFAULT_WFS_COUNT,
    DETER_LAYERS,
    ESTADO_PARA_UF,
    MAX_QUEIMADAS_DAILY_DAYS,
    MAX_QUEIMADAS_MONTHLY_DAYS,
    MAX_QUEIMADAS_RANGE_DAYS,
    PRODES_FULL_STATE_BIOMES,
    PRODES_LAYERS,
    QUEIMADAS_ANUAL_URL,
    QUEIMADAS_DIARIO_URL,
    QUEIMADAS_MENSAL_URL,
    SATELITES_INPE,
    TERRABRASILIS_WFS_URL,
    UF_PARA_ESTADO,
)
from .schemas import AlertaDeter, DadosProdes, FocoQueimada, Satelite

logger = logging.getLogger(__name__)

_RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_BRT = timezone(timedelta(hours=-3))


def _today_brt() -> date:
    """Return current date in Brasília time (UTC-3)."""
    return datetime.now(_BRT).date()


def _strip_accents(text: str) -> str:
    """Remove diacritics from a Unicode string."""
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _build_bioma_lookup() -> dict[str, str]:
    lookup: dict[str, str] = {}
    for code, name in BIOMAS.items():
        lookup[code] = name
        lookup[_strip_accents(name).lower()] = name
        lookup[_strip_accents(name).lower().replace(" ", "_")] = name
        lookup[name.lower()] = name
    return lookup


_BIOMA_LOOKUP = _build_bioma_lookup()


def _resolve_bioma(bioma: str) -> str:
    """Validate and resolve a biome identifier or name to its canonical Portuguese name."""
    cleaned = bioma.strip()
    if not cleaned:
        raise ValueError("Nome do bioma não pode ser vazio.")
    key = _strip_accents(cleaned).lower().replace("-", "_").replace(" ", "_")
    resolved = _BIOMA_LOOKUP.get(key) or _BIOMA_LOOKUP.get(_strip_accents(cleaned).lower())
    if not resolved:
        valid = ", ".join(BIOMAS.values())
        raise ValueError(f"Bioma inválido: {bioma!r}. Biomas disponíveis: {valid}.")
    return resolved


def _resolve_estado(estado: str) -> tuple[str, str]:
    """Validate and resolve a state UF or name into ``(UF, UPPERCASE_NAME)``."""
    cleaned = estado.strip().upper()
    if cleaned in UF_PARA_ESTADO:
        return cleaned, UF_PARA_ESTADO[cleaned]

    no_accents = _strip_accents(cleaned)
    uf = ESTADO_PARA_UF.get(cleaned) or ESTADO_PARA_UF.get(no_accents)
    if uf:
        return uf, UF_PARA_ESTADO[uf]

    raise ValueError(f"Estado inválido: {estado!r}. Informe uma sigla UF válida (ex: PA, MT, AM).")


def _estado_para_uf(raw_estado: str) -> str:
    """Normalize an API/CSV state value (full name or UF) to its 2-letter UF."""
    cleaned = raw_estado.strip().upper()
    if not cleaned:
        return ""
    if cleaned in UF_PARA_ESTADO:
        return cleaned
    no_accents = _strip_accents(cleaned)
    return ESTADO_PARA_UF.get(cleaned) or ESTADO_PARA_UF.get(no_accents) or cleaned


def _parse_iso_date(value: str) -> date:
    """Strictly parse a YYYY-MM-DD date string (safe against CQL injection)."""
    cleaned = value.strip()
    if not _ISO_DATE_RE.match(cleaned):
        raise ValueError(f"Data inválida: {value!r}. Use o formato YYYY-MM-DD.")
    try:
        return date.fromisoformat(cleaned)
    except ValueError as exc:
        raise ValueError(f"Data inválida: {value!r}. Use o formato YYYY-MM-DD.") from exc


def _parse_required_float(raw: Any) -> float | None:
    """Parse a required float field from CSV/JSON, returning None if malformed."""
    if raw is None:
        return None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        val = float(raw)
        return val if math.isfinite(val) else None
    cleaned = str(raw).strip()
    if not cleaned:
        return None
    try:
        val = float(cleaned)
    except ValueError:
        return None
    return val if math.isfinite(val) else None


def _parse_optional_float(raw: Any) -> float | None:
    """Parse an optional numeric metric, treating empty strings and -999 sentinels as None."""
    val = _parse_required_float(raw)
    if val is None or val <= -999.0:
        return None
    return val


def _parse_optional_int(raw: Any) -> int | None:
    """Parse an optional integer metric (also handles '7.0' in annual CSVs and -999)."""
    val = _parse_optional_float(raw)
    if val is None:
        return None
    return int(val)


def _first_float(props: dict[str, Any], keys: tuple[str, ...]) -> float:
    """Return the first present numeric property in ``keys``, defaulting to 0.0."""
    for key in keys:
        if key in props and props[key] is not None:
            parsed = _parse_required_float(props[key])
            if parsed is not None:
                return parsed
    return 0.0


def _iter_days(start: date, end: date) -> list[date]:
    days: list[date] = []
    current = start
    while current <= end:
        days.append(current)
        current += timedelta(days=1)
    return days


def _iter_months(start: date, end: date) -> list[tuple[int, int]]:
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


async def _request_with_retry(
    http: httpx.AsyncClient,
    url: str,
    *,
    params: dict[str, str] | None = None,
    allow_404: bool = False,
) -> httpx.Response | None:
    """Perform an async GET with retry on 429/5xx/network errors."""
    retries = HTTP_MAX_RETRIES
    last_error: Exception | None = None

    for attempt in range(retries + 1):
        try:
            response = await http.get(url, params=params)

            if allow_404 and response.status_code == 404:
                return None

            if response.status_code in _RETRYABLE_STATUS_CODES:
                if attempt < retries:
                    wait = HTTP_BACKOFF_BASE * (2**attempt)
                    logger.warning(
                        "Retry %d/%d for %s (HTTP %d), waiting %.1fs",
                        attempt + 1,
                        retries,
                        url,
                        response.status_code,
                        wait,
                    )
                    await asyncio.sleep(wait)
                    continue
                raise HttpClientError(
                    f"Request to {url} failed after {retries + 1} attempts "
                    f"(last: HTTP {response.status_code})"
                )

            response.raise_for_status()
            return response

        except httpx.HTTPStatusError as exc:
            raise HttpClientError(
                f"HTTP {exc.response.status_code} from {url}: {exc.response.text[:200]}"
            ) from exc

        except (httpx.TimeoutException, httpx.ConnectError) as exc:
            last_error = exc
            if attempt < retries:
                wait = HTTP_BACKOFF_BASE * (2**attempt)
                logger.warning(
                    "Request to %s failed (attempt %d/%d): %s, waiting %.1fs",
                    url,
                    attempt + 1,
                    retries,
                    type(exc).__name__,
                    wait,
                )
                await asyncio.sleep(wait)
                continue

    raise HttpClientError(f"Request to {url} failed after {retries + 1} attempts") from last_error


def _parse_focos_rows(
    lines: Iterable[str],
    *,
    target_uf: str | None,
    start_iso: str | None,
    end_iso: str | None,
    satelite_lower: str | None,
    limit: int,
) -> list[FocoQueimada]:
    """Stream-parse CSV rows into ``FocoQueimada`` models with filtering and limit cap."""
    results: list[FocoQueimada] = []
    reader = csv.DictReader(lines)

    for row in reader:
        row_uf = _estado_para_uf(row.get("estado") or "")
        if target_uf and row_uf != target_uf:
            continue

        row_sat = (row.get("satelite") or "").strip()
        if satelite_lower and row_sat.lower() != satelite_lower:
            continue

        data_hora = (row.get("data_hora_gmt") or row.get("data_pas") or "").strip()
        row_date = data_hora[:10]
        if start_iso or end_iso:
            if not _ISO_DATE_RE.match(row_date):
                continue
            if start_iso and row_date < start_iso:
                continue
            if end_iso and row_date > end_iso:
                continue

        raw_lat = row.get("lat") if row.get("lat") is not None else row.get("latitude")
        raw_lon = row.get("lon") if row.get("lon") is not None else row.get("longitude")
        lat = _parse_required_float(raw_lat)
        lon = _parse_required_float(raw_lon)
        if lat is None or lon is None:
            continue

        results.append(
            FocoQueimada(
                id=(row.get("id") or "").strip(),
                latitude=lat,
                longitude=lon,
                data_hora=data_hora,
                satelite=row_sat,
                municipio=(row.get("municipio") or "").strip(),
                estado=row_uf,
                bioma=(row.get("bioma") or "").strip(),
                dias_sem_chuva=_parse_optional_int(
                    row.get("numero_dias_sem_chuva") or row.get("dias_sem_chuva")
                ),
                risco_fogo=_parse_optional_float(row.get("risco_fogo")),
                frp=_parse_optional_float(row.get("frp")),
            )
        )
        if len(results) >= limit:
            break

    return results


def _decode_csv_bytes(
    content: bytes,
    *,
    target_uf: str | None,
    start_iso: str | None,
    end_iso: str | None,
    satelite_lower: str | None,
    limit: int,
) -> list[FocoQueimada]:
    """Decode raw CSV bytes (utf-8-sig with latin-1 fallback) and parse filtered rows."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("latin-1")
    return _parse_focos_rows(
        io.StringIO(text),
        target_uf=target_uf,
        start_iso=start_iso,
        end_iso=end_iso,
        satelite_lower=satelite_lower,
        limit=limit,
    )


def _decode_zip_bytes(
    content: bytes,
    url: str,
    *,
    target_uf: str | None,
    start_iso: str | None,
    end_iso: str | None,
    satelite_lower: str | None,
    limit: int,
) -> list[FocoQueimada]:
    """Extract CSV from a Queimadas ZIP archive and parse filtered rows."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise HttpClientError(f"Arquivo ZIP inválido em {url}: {exc}") from exc

    with zf:
        csv_members = [
            name
            for name in zf.namelist()
            if name.lower().endswith(".csv") and not name.startswith("__MACOSX/")
        ]
        if not csv_members:
            raise HttpClientError(f"Nenhum CSV encontrado dentro do ZIP em {url}")

        target_member = csv_members[0]
        for encoding in ("utf-8-sig", "latin-1"):
            try:
                with zf.open(target_member) as member:
                    text_stream = io.TextIOWrapper(member, encoding=encoding)
                    return _parse_focos_rows(
                        text_stream,
                        target_uf=target_uf,
                        start_iso=start_iso,
                        end_iso=end_iso,
                        satelite_lower=satelite_lower,
                        limit=limit,
                    )
            except UnicodeDecodeError:
                continue

    return []


async def _fetch_monthly_focos(
    http: httpx.AsyncClient,
    year: int,
    month: int,
    *,
    target_uf: str | None,
    start_iso: str | None,
    end_iso: str | None,
    satelite_lower: str | None,
    limit: int,
) -> list[FocoQueimada] | None:
    """Fetch and parse a monthly CSV (or .zip for 2023 archives). Returns None on 404."""
    csv_url = f"{QUEIMADAS_MENSAL_URL}/focos_mensal_br_{year}{month:02d}.csv"
    resp = await _request_with_retry(http, csv_url, allow_404=True)
    if resp is not None:
        return _decode_csv_bytes(
            resp.content,
            target_uf=target_uf,
            start_iso=start_iso,
            end_iso=end_iso,
            satelite_lower=satelite_lower,
            limit=limit,
        )

    zip_url = f"{QUEIMADAS_MENSAL_URL}/focos_mensal_br_{year}{month:02d}.zip"
    zip_resp = await _request_with_retry(http, zip_url, allow_404=True)
    if zip_resp is not None:
        return _decode_zip_bytes(
            zip_resp.content,
            zip_url,
            target_uf=target_uf,
            start_iso=start_iso,
            end_iso=end_iso,
            satelite_lower=satelite_lower,
            limit=limit,
        )

    return None


async def _fetch_annual_focos(
    http: httpx.AsyncClient,
    year: int,
    *,
    target_uf: str | None,
    start_iso: str | None,
    end_iso: str | None,
    satelite_lower: str | None,
    limit: int,
) -> list[FocoQueimada] | None:
    """Fetch and parse an annual ZIP archive. Returns None on 404."""
    zip_url = f"{QUEIMADAS_ANUAL_URL}/focos_br_todos-sats_{year}.zip"
    resp = await _request_with_retry(http, zip_url, allow_404=True)
    if resp is None:
        return None
    return _decode_zip_bytes(
        resp.content,
        zip_url,
        target_uf=target_uf,
        start_iso=start_iso,
        end_iso=end_iso,
        satelite_lower=satelite_lower,
        limit=limit,
    )


async def buscar_focos(
    *,
    estado: str | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    satelite: str | None = None,
    limite: int = DEFAULT_LIMIT,
) -> list[FocoQueimada]:
    """Fetch fire hotspots from the INPE Queimadas CSV server.

    Automatically chooses daily CSVs, monthly CSVs/ZIPs, or annual ZIPs
    depending on the requested date range, with graceful fallback on 404.

    Args:
        estado: 2-letter state code or state name (e.g. "PA", "MT", "Pará").
        data_inicio: Start date in YYYY-MM-DD format.
        data_fim: End date in YYYY-MM-DD format.
        satelite: Satellite name (e.g. "AQUA_M-T", "NOAA-20"). Case-insensitive.
        limite: Maximum number of results.
    """
    target_uf: str | None = _resolve_estado(estado)[0] if estado else None
    parsed_start = _parse_iso_date(data_inicio) if data_inicio else None
    parsed_end = _parse_iso_date(data_fim) if data_fim else None

    if parsed_start and parsed_end and parsed_start > parsed_end:
        raise ValueError("data_inicio não pode ser posterior a data_fim.")

    satelite_lower = satelite.strip().lower() if satelite and satelite.strip() else None
    cap = max(1, limite)
    today = _today_brt()
    timeout = max(HTTP_TIMEOUT, 120.0)
    headers = {"Accept": "text/csv,application/zip,application/octet-stream,*/*"}

    async with create_client(timeout=timeout, headers=headers) as http:
        if parsed_start is None and parsed_end is None:
            for candidate in (today, today - timedelta(days=1)):
                daily_url = f"{QUEIMADAS_DIARIO_URL}/focos_diario_br_{candidate:%Y%m%d}.csv"
                resp = await _request_with_retry(http, daily_url, allow_404=True)
                if resp is not None:
                    return _decode_csv_bytes(
                        resp.content,
                        target_uf=target_uf,
                        start_iso=None,
                        end_iso=None,
                        satelite_lower=satelite_lower,
                        limit=cap,
                    )
            return []

        if parsed_start is not None and parsed_end is None:
            days_ago = (today - parsed_start).days
            parsed_end = today if 0 <= days_ago <= 90 else parsed_start
        elif parsed_start is None and parsed_end is not None:
            parsed_start = parsed_end

        assert parsed_start is not None and parsed_end is not None
        span_days = (parsed_end - parsed_start).days + 1
        if span_days > MAX_QUEIMADAS_RANGE_DAYS:
            raise ValueError(
                f"Intervalo de datas muito amplo ({span_days} dias). "
                f"O máximo permitido é {MAX_QUEIMADAS_RANGE_DAYS} dias (2 anos)."
            )

        start_iso = parsed_start.isoformat()
        end_iso = parsed_end.isoformat()
        results: list[FocoQueimada] = []

        if span_days <= MAX_QUEIMADAS_DAILY_DAYS:
            missing_months: list[tuple[int, int]] = []
            for day in _iter_days(parsed_start, parsed_end):
                remaining = cap - len(results)
                if remaining <= 0:
                    break
                daily_url = f"{QUEIMADAS_DIARIO_URL}/focos_diario_br_{day:%Y%m%d}.csv"
                resp = await _request_with_retry(http, daily_url, allow_404=True)
                if resp is None:
                    ym = (day.year, day.month)
                    if ym not in missing_months:
                        missing_months.append(ym)
                    continue
                results.extend(
                    _decode_csv_bytes(
                        resp.content,
                        target_uf=target_uf,
                        start_iso=start_iso,
                        end_iso=end_iso,
                        satelite_lower=satelite_lower,
                        limit=remaining,
                    )
                )

            missing_years: list[int] = []
            for year, month in missing_months:
                remaining = cap - len(results)
                if remaining <= 0:
                    break
                monthly_rows = await _fetch_monthly_focos(
                    http,
                    year,
                    month,
                    target_uf=target_uf,
                    start_iso=start_iso,
                    end_iso=end_iso,
                    satelite_lower=satelite_lower,
                    limit=remaining,
                )
                if monthly_rows is None:
                    if year not in missing_years:
                        missing_years.append(year)
                else:
                    results.extend(monthly_rows)

            for year in missing_years:
                remaining = cap - len(results)
                if remaining <= 0:
                    break
                annual_rows = await _fetch_annual_focos(
                    http,
                    year,
                    target_uf=target_uf,
                    start_iso=start_iso,
                    end_iso=end_iso,
                    satelite_lower=satelite_lower,
                    limit=remaining,
                )
                if annual_rows:
                    results.extend(annual_rows)

            return results[:cap]

        if span_days <= MAX_QUEIMADAS_MONTHLY_DAYS:
            missing_years = []
            for year, month in _iter_months(parsed_start, parsed_end):
                remaining = cap - len(results)
                if remaining <= 0:
                    break
                monthly_rows = await _fetch_monthly_focos(
                    http,
                    year,
                    month,
                    target_uf=target_uf,
                    start_iso=start_iso,
                    end_iso=end_iso,
                    satelite_lower=satelite_lower,
                    limit=remaining,
                )
                if monthly_rows is None:
                    if year not in missing_years:
                        missing_years.append(year)
                else:
                    results.extend(monthly_rows)

            for year in missing_years:
                remaining = cap - len(results)
                if remaining <= 0:
                    break
                annual_rows = await _fetch_annual_focos(
                    http,
                    year,
                    target_uf=target_uf,
                    start_iso=start_iso,
                    end_iso=end_iso,
                    satelite_lower=satelite_lower,
                    limit=remaining,
                )
                if annual_rows:
                    results.extend(annual_rows)

            return results[:cap]

        for year in range(parsed_start.year, parsed_end.year + 1):
            remaining = cap - len(results)
            if remaining <= 0:
                break
            annual_rows = await _fetch_annual_focos(
                http,
                year,
                target_uf=target_uf,
                start_iso=start_iso,
                end_iso=end_iso,
                satelite_lower=satelite_lower,
                limit=remaining,
            )
            if annual_rows is not None:
                results.extend(annual_rows)
                continue

            year_start = max(parsed_start, date(year, 1, 1))
            year_end = min(parsed_end, date(year, 12, 31))
            for m_year, month in _iter_months(year_start, year_end):
                remaining = cap - len(results)
                if remaining <= 0:
                    break
                monthly_rows = await _fetch_monthly_focos(
                    http,
                    m_year,
                    month,
                    target_uf=target_uf,
                    start_iso=start_iso,
                    end_iso=end_iso,
                    satelite_lower=satelite_lower,
                    limit=remaining,
                )
                if monthly_rows:
                    results.extend(monthly_rows)

        return results[:cap]


async def _fetch_wfs_features(
    *,
    layer: str,
    cql_filter: str | None,
    count: int,
    sort_by: str | None = None,
) -> list[dict[str, Any]]:
    """Query TerraBrasilis GeoServer WFS and return GeoJSON features."""
    params: dict[str, str] = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeNames": layer,
        "count": str(max(1, count)),
        "outputFormat": "application/json",
    }
    if sort_by:
        params["sortBy"] = sort_by
    if cql_filter:
        params["CQL_FILTER"] = cql_filter

    timeout = max(HTTP_TIMEOUT, 60.0)
    async with create_client(timeout=timeout) as http:
        resp = await _request_with_retry(http, TERRABRASILIS_WFS_URL, params=params)
        assert resp is not None

    try:
        payload: Any = resp.json()
    except ValueError as exc:
        raise HttpClientError(
            f"Resposta inválida (não JSON) do GeoServer WFS para {layer}"
        ) from exc

    if not isinstance(payload, dict):
        raise HttpClientError(f"Formato GeoJSON inesperado do GeoServer WFS para {layer}")

    features = payload.get("features")
    if not isinstance(features, list):
        return []
    return [f for f in features if isinstance(f, dict)]


async def buscar_alertas_deter(
    *,
    bioma: str | None = None,
    estado: str | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    limite: int = DEFAULT_WFS_COUNT,
) -> list[AlertaDeter]:
    """Fetch DETER deforestation alerts from TerraBrasilis GeoServer WFS.

    Args:
        bioma: Biome name or code (e.g. "Amazônia", "Cerrado"). Defaults to "Amazônia".
        estado: 2-letter state code or state name (e.g. "PA", "MT").
        data_inicio: Start date in YYYY-MM-DD format.
        data_fim: End date in YYYY-MM-DD format.
        limite: Maximum number of features to retrieve.
    """
    bioma_nome = _resolve_bioma(bioma) if bioma else "Amazônia"
    layer = DETER_LAYERS.get(bioma_nome)
    if not layer:
        # DETER monitors only Amazônia and Cerrado; other biomes return empty cleanly.
        return []

    cql_parts: list[str] = []
    if estado:
        uf, _ = _resolve_estado(estado)
        cql_parts.append(f"uf='{uf}'")

    start_date = _parse_iso_date(data_inicio) if data_inicio else None
    end_date = _parse_iso_date(data_fim) if data_fim else None
    if start_date and end_date and start_date > end_date:
        raise ValueError("data_inicio não pode ser posterior a data_fim.")

    if start_date:
        cql_parts.append(f"view_date >= '{start_date.isoformat()}'")
    if end_date:
        cql_parts.append(f"view_date <= '{end_date.isoformat()}'")

    cql_filter = " AND ".join(cql_parts) if cql_parts else None
    features = await _fetch_wfs_features(
        layer=layer,
        cql_filter=cql_filter,
        count=limite,
        sort_by="view_date D",
    )

    alerts: list[AlertaDeter] = []
    for feature in features:
        raw_props = feature.get("properties")
        props: dict[str, Any] = raw_props if isinstance(raw_props, dict) else {}
        alerts.append(
            AlertaDeter(
                id=str(props.get("gid") or props.get("id") or feature.get("id") or ""),
                data=str(props.get("view_date") or props.get("data") or ""),
                area_km2=_first_float(
                    props, ("areatotalkm", "areamunkm", "area_km2", "area", "areauckm")
                ),
                municipio=str(props.get("municipality") or props.get("municipio") or ""),
                estado=_estado_para_uf(str(props.get("uf") or props.get("estado") or "")),
                bioma=bioma_nome,
                classe=str(props.get("classname") or props.get("classe") or ""),
                satelite=str(
                    props.get("satellite") or props.get("satelite") or props.get("sensor") or ""
                ),
            )
        )
    return alerts


async def buscar_dados_prodes(
    *,
    bioma: str | None = None,
    estado: str | None = None,
    ano: int | None = None,
    limite: int = DEFAULT_WFS_COUNT,
) -> list[DadosProdes]:
    """Fetch PRODES historical deforestation data from TerraBrasilis GeoServer WFS.

    Args:
        bioma: Biome name or code (e.g. "Amazônia", "Cerrado"). Defaults to "Amazônia".
        estado: 2-letter state code or state name (e.g. "PA", "MT").
        ano: Year to query (e.g. 2024).
        limite: Maximum number of features to retrieve.
    """
    bioma_nome = _resolve_bioma(bioma) if bioma else "Amazônia"
    layer = PRODES_LAYERS[bioma_nome]

    cql_parts: list[str] = []
    if estado:
        uf, full_name = _resolve_estado(estado)
        state_val = full_name if bioma_nome in PRODES_FULL_STATE_BIOMES else uf
        cql_parts.append(f"state='{state_val}'")

    if ano is not None:
        if isinstance(ano, bool) or not isinstance(ano, int) or ano < 1988 or ano > 2100:
            raise ValueError(f"Ano inválido: {ano!r}. Informe um ano inteiro entre 1988 e 2100.")
        cql_parts.append(f"year={ano}")

    cql_filter = " AND ".join(cql_parts) if cql_parts else None
    features = await _fetch_wfs_features(
        layer=layer,
        cql_filter=cql_filter,
        count=limite,
        sort_by="year D",
    )

    records: list[DadosProdes] = []
    for feature in features:
        raw_props = feature.get("properties")
        props: dict[str, Any] = raw_props if isinstance(raw_props, dict) else {}
        raw_year = props.get("year") if props.get("year") is not None else props.get("ano")
        parsed_year = _parse_optional_int(raw_year) or 0
        records.append(
            DadosProdes(
                ano=parsed_year,
                bioma=bioma_nome,
                area_km2=_first_float(props, ("area_km", "area_km2", "area")),
                estado=_estado_para_uf(str(props.get("state") or props.get("estado") or "")),
                municipio=str(props.get("municipality") or props.get("municipio") or ""),
            )
        )
    return records


async def listar_satelites() -> list[Satelite]:
    """Return the official catalog of active INPE monitoring satellites."""
    return [Satelite(nome=item["nome"], descricao=item["descricao"]) for item in SATELITES_INPE]
