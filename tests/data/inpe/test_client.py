"""Tests for the INPE HTTP client (Queimadas CSV/ZIP and TerraBrasilis WFS)."""

from __future__ import annotations

import io
import zipfile
from datetime import date
from unittest.mock import patch

import httpx
import pytest
import respx

from mcp_brasil.data.inpe import client
from mcp_brasil.data.inpe.constants import (
    QUEIMADAS_ANUAL_URL,
    QUEIMADAS_DIARIO_URL,
    QUEIMADAS_MENSAL_URL,
    SATELITES_INPE,
    TERRABRASILIS_WFS_URL,
)
from mcp_brasil.exceptions import HttpClientError

_DAILY_CSV_SAMPLE = (
    "id,lat,lon,data_hora_gmt,satelite,municipio,estado,pais,"
    "municipio_id,estado_id,pais_id,numero_dias_sem_chuva,precipitacao,"
    "risco_fogo,bioma,frp\n"
    "uuid-1,  -1.347300, -54.537900,2026-12-04 00:00:00,AQUA_M-T,"
    "MONTE ALEGRE,PARÁ,Brasil,1504802,15,33,4,4.7,0.37,Amazônia,96.0\n"
    "uuid-2,  -2.503500, -48.352100,2026-12-04 12:30:00,NOAA-20,"
    "TOMÉ-AÇU,PARÁ,Brasil,1508001,15,33,-999,0.0,-999.0,Amazônia,\n"
    "uuid-3, -15.214500, -60.173901,2026-12-04 14:00:00,GOES-19,"
    "VILA BELA,MATO GROSSO,Brasil,5105507,51,33,10,0.0,0.85,Amazônia,42.5\n"
)

_ANNUAL_CSV_SAMPLE = (
    "latitude,longitude,data_pas,satelite,pais,estado,municipio,bioma,"
    "numero_dias_sem_chuva,precipitacao,risco_fogo,id_area_industrial,frp\n"
    "  -8.841200, -49.882900,2025-02-10 12:55:00,TERRA_M-T,Brasil,PARÁ,"
    "SANTA MARIA DAS BARREIRAS,Amazônia,7.0,0.0,0.65,0,\n"
    " -19.733400, -55.399899,2025-07-15 00:35:00,METOP-B,Brasil,"
    "MATO GROSSO DO SUL,AQUIDAUANA,Pantanal,4.0,0.0,0.74,0,18.2\n"
)


def _make_zip_bytes(filename: str, csv_text: str, encoding: str = "utf-8") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(filename, csv_text.encode(encoding))
    return buf.getvalue()


# ---------------------------------------------------------------------------
# buscar_focos
# ---------------------------------------------------------------------------


class TestBuscarFocos:
    @pytest.mark.asyncio
    @respx.mock
    async def test_returns_parsed_focos_from_daily_csv(self) -> None:
        today = date(2026, 12, 5)
        url = f"{QUEIMADAS_DIARIO_URL}/focos_diario_br_20261205.csv"
        respx.get(url).mock(
            return_value=httpx.Response(200, content=_DAILY_CSV_SAMPLE.encode("utf-8"))
        )

        with patch("mcp_brasil.data.inpe.client._today_brt", return_value=today):
            result = await client.buscar_focos(estado="PA")

        assert len(result) == 2
        assert result[0].id == "uuid-1"
        assert result[0].latitude == pytest.approx(-1.3473)
        assert result[0].longitude == pytest.approx(-54.5379)
        assert result[0].estado == "PA"
        assert result[0].municipio == "MONTE ALEGRE"
        assert result[0].satelite == "AQUA_M-T"
        assert result[0].dias_sem_chuva == 4
        assert result[0].risco_fogo == pytest.approx(0.37)
        assert result[0].frp == pytest.approx(96.0)

        # -999 sentinels and empty frp become None
        assert result[1].estado == "PA"
        assert result[1].municipio == "TOMÉ-AÇU"
        assert result[1].dias_sem_chuva is None
        assert result[1].risco_fogo is None
        assert result[1].frp is None

    @pytest.mark.asyncio
    @respx.mock
    async def test_daily_404_falls_back_to_yesterday(self) -> None:
        today = date(2026, 12, 5)
        respx.get(f"{QUEIMADAS_DIARIO_URL}/focos_diario_br_20261205.csv").mock(
            return_value=httpx.Response(404)
        )
        respx.get(f"{QUEIMADAS_DIARIO_URL}/focos_diario_br_20261204.csv").mock(
            return_value=httpx.Response(200, content=_DAILY_CSV_SAMPLE.encode("utf-8"))
        )

        with patch("mcp_brasil.data.inpe.client._today_brt", return_value=today):
            result = await client.buscar_focos(estado="MT")

        assert len(result) == 1
        assert result[0].estado == "MT"
        assert result[0].municipio == "VILA BELA"

    @pytest.mark.asyncio
    @respx.mock
    async def test_latin1_encoding_fallback(self) -> None:
        today = date(2026, 12, 5)
        csv_latin1 = (
            "id,lat,lon,data_hora_gmt,satelite,municipio,estado,pais,"
            "numero_dias_sem_chuva,risco_fogo,bioma,frp\n"
            "1, -3.1000, -52.2000,2026-12-05 14:00:00,AQUA_M-T,"
            "SÃO FÉLIX DO XINGU,PARÁ,Brasil,5,0.9,Amazônia,55.0\n"
        ).encode("latin-1")
        respx.get(f"{QUEIMADAS_DIARIO_URL}/focos_diario_br_20261205.csv").mock(
            return_value=httpx.Response(200, content=csv_latin1)
        )

        with patch("mcp_brasil.data.inpe.client._today_brt", return_value=today):
            result = await client.buscar_focos(estado="pa")

        assert len(result) == 1
        assert result[0].municipio == "SÃO FÉLIX DO XINGU"
        assert result[0].estado == "PA"

    @pytest.mark.asyncio
    @respx.mock
    async def test_filters_by_satelite_case_insensitive_and_limite(self) -> None:
        today = date(2026, 12, 5)
        respx.get(f"{QUEIMADAS_DIARIO_URL}/focos_diario_br_20261205.csv").mock(
            return_value=httpx.Response(200, content=_DAILY_CSV_SAMPLE.encode("utf-8"))
        )

        with patch("mcp_brasil.data.inpe.client._today_brt", return_value=today):
            by_sat = await client.buscar_focos(satelite="noaa-20")
            capped = await client.buscar_focos(limite=2)

        assert len(by_sat) == 1
        assert by_sat[0].satelite == "NOAA-20"
        assert len(capped) == 2

    @pytest.mark.asyncio
    @respx.mock
    async def test_historical_single_day_falls_back_to_monthly_csv(self) -> None:
        respx.get(f"{QUEIMADAS_DIARIO_URL}/focos_diario_br_20240315.csv").mock(
            return_value=httpx.Response(404)
        )
        monthly_csv = (
            "id,lat,lon,data_hora_gmt,satelite,municipio,estado,pais,"
            "numero_dias_sem_chuva,risco_fogo,bioma,frp\n"
            "m1, -5.0, -50.0,2024-03-14 10:00:00,AQUA_M-T,ALTAMIRA,PARÁ,Brasil,2,0.5,Amazônia,10\n"
            "m2, -5.1, -50.1,2024-03-15 14:30:00,AQUA_M-T,ALTAMIRA,PARÁ,Brasil,3,0.8,Amazônia,20\n"
        )
        respx.get(f"{QUEIMADAS_MENSAL_URL}/focos_mensal_br_202403.csv").mock(
            return_value=httpx.Response(200, content=monthly_csv.encode("utf-8"))
        )

        result = await client.buscar_focos(
            estado="PA", data_inicio="2024-03-15", data_fim="2024-03-15"
        )

        assert len(result) == 1
        assert result[0].id == "m2"

    @pytest.mark.asyncio
    @respx.mock
    async def test_monthly_range_uses_monthly_zip_fallback(self) -> None:
        respx.get(f"{QUEIMADAS_MENSAL_URL}/focos_mensal_br_202312.csv").mock(
            return_value=httpx.Response(404)
        )
        monthly_csv = (
            "id,lat,lon,data_hora_gmt,satelite,municipio,estado,pais,"
            "numero_dias_sem_chuva,risco_fogo,bioma,frp\n"
            "z1, -9.79, -36.38,2023-12-05 12:00:00,TERRA_M-M,CAMPO ALEGRE,ALAGOAS,"
            "Brasil,12,0.9,Mata Atlântica,71.3\n"
            "z2, -9.80, -36.40,2023-12-28 12:00:00,TERRA_M-M,MACEIÓ,ALAGOAS,"
            "Brasil,10,0.8,Mata Atlântica,30.0\n"
        )
        zip_bytes = _make_zip_bytes("focos_mensal_br_202312.csv", monthly_csv)
        respx.get(f"{QUEIMADAS_MENSAL_URL}/focos_mensal_br_202312.zip").mock(
            return_value=httpx.Response(200, content=zip_bytes)
        )

        result = await client.buscar_focos(
            estado="AL", data_inicio="2023-12-01", data_fim="2023-12-20"
        )

        assert len(result) == 1
        assert result[0].id == "z1"
        assert result[0].estado == "AL"

    @pytest.mark.asyncio
    @respx.mock
    async def test_annual_range_extracts_zip_and_parses_annual_schema(self) -> None:
        zip_bytes = _make_zip_bytes("tmp/focos_br_todos-sats_2025.csv", _ANNUAL_CSV_SAMPLE)
        respx.get(f"{QUEIMADAS_ANUAL_URL}/focos_br_todos-sats_2025.zip").mock(
            return_value=httpx.Response(200, content=zip_bytes)
        )

        result = await client.buscar_focos(
            estado="PA", data_inicio="2025-01-01", data_fim="2025-06-30"
        )

        assert len(result) == 1
        assert result[0].id == ""
        assert result[0].latitude == pytest.approx(-8.8412)
        assert result[0].longitude == pytest.approx(-49.8829)
        assert result[0].data_hora == "2025-02-10 12:55:00"
        assert result[0].estado == "PA"
        assert result[0].dias_sem_chuva == 7
        assert result[0].frp is None

    @pytest.mark.asyncio
    @respx.mock
    async def test_annual_404_falls_back_to_monthly(self) -> None:
        respx.get(f"{QUEIMADAS_ANUAL_URL}/focos_br_todos-sats_2026.zip").mock(
            return_value=httpx.Response(404)
        )
        for month in (1, 2, 3, 4):
            csv_body = (
                "id,lat,lon,data_hora_gmt,satelite,municipio,estado,pais,"
                "numero_dias_sem_chuva,risco_fogo,bioma,frp\n"
                f"id-{month}, -1.5, -54.0,2026-{month:02d}-10 12:00:00,GOES-19,"
                "MONTE ALEGRE,PARÁ,Brasil,3,0.4,Amazônia,15.0\n"
            )
            respx.get(f"{QUEIMADAS_MENSAL_URL}/focos_mensal_br_2026{month:02d}.csv").mock(
                return_value=httpx.Response(200, content=csv_body.encode("utf-8"))
            )

        result = await client.buscar_focos(
            estado="PA", data_inicio="2026-01-01", data_fim="2026-04-30"
        )

        assert len(result) == 4
        assert [r.id for r in result] == ["id-1", "id-2", "id-3", "id-4"]

    @pytest.mark.asyncio
    @respx.mock
    async def test_retries_on_429_then_succeeds(self) -> None:
        today = date(2026, 12, 5)
        url = f"{QUEIMADAS_DIARIO_URL}/focos_diario_br_20261205.csv"
        route = respx.get(url).mock(
            side_effect=[
                httpx.Response(429),
                httpx.Response(200, content=_DAILY_CSV_SAMPLE.encode("utf-8")),
            ]
        )

        with (
            patch("mcp_brasil.data.inpe.client._today_brt", return_value=today),
            patch("mcp_brasil.data.inpe.client.HTTP_BACKOFF_BASE", 0.0),
        ):
            result = await client.buscar_focos(estado="PA")

        assert len(route.calls) == 2
        assert len(result) == 2

    @pytest.mark.asyncio
    @respx.mock
    async def test_persistent_503_raises_http_client_error(self) -> None:
        today = date(2026, 12, 5)
        url = f"{QUEIMADAS_DIARIO_URL}/focos_diario_br_20261205.csv"
        respx.get(url).mock(return_value=httpx.Response(503))

        with (
            patch("mcp_brasil.data.inpe.client._today_brt", return_value=today),
            patch("mcp_brasil.data.inpe.client.HTTP_BACKOFF_BASE", 0.0),
            patch("mcp_brasil.data.inpe.client.HTTP_MAX_RETRIES", 1),
            pytest.raises(HttpClientError),
        ):
            await client.buscar_focos()

    @pytest.mark.asyncio
    async def test_invalid_estado_or_dates_raise_value_error(self) -> None:
        with pytest.raises(ValueError, match="Estado inválido"):
            await client.buscar_focos(estado="XX")

        with pytest.raises(ValueError, match="Data inválida"):
            await client.buscar_focos(data_inicio="15/03/2024")

        with pytest.raises(ValueError, match="posterior"):
            await client.buscar_focos(data_inicio="2026-12-10", data_fim="2026-12-01")

        with pytest.raises(ValueError, match="muito amplo"):
            await client.buscar_focos(data_inicio="2020-01-01", data_fim="2025-12-31")


# ---------------------------------------------------------------------------
# buscar_alertas_deter
# ---------------------------------------------------------------------------


class TestBuscarAlertasDeter:
    @pytest.mark.asyncio
    @respx.mock
    async def test_returns_parsed_alerts_amazonia(self) -> None:
        route = respx.get(TERRABRASILIS_WFS_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "id": "deter_amz.54847_curr",
                            "properties": {
                                "gid": "54847_curr",
                                "classname": "MINERACAO",
                                "view_date": "2026-11-27",
                                "sensor": "WFI",
                                "satellite": "CBERS-4A",
                                "areamunkm": 0.74,
                                "areauckm": 0,
                                "municipality": "Jacareacanga",
                                "uf": "PA",
                            },
                        }
                    ],
                },
            )
        )

        result = await client.buscar_alertas_deter(
            bioma="Amazônia",
            estado="pa",
            data_inicio="2026-10-01",
            data_fim="2026-12-05",
        )

        assert len(result) == 1
        assert result[0].id == "54847_curr"
        assert result[0].data == "2026-11-27"
        assert result[0].area_km2 == pytest.approx(0.74)
        assert result[0].municipio == "Jacareacanga"
        assert result[0].estado == "PA"
        assert result[0].bioma == "Amazônia"
        assert result[0].classe == "MINERACAO"
        assert result[0].satelite == "CBERS-4A"

        params = dict(route.calls[0].request.url.params)
        assert params["typeNames"] == "deter-amz:deter_amz"
        assert params["outputFormat"] == "application/json"
        assert params["sortBy"] == "view_date D"
        assert params["CQL_FILTER"] == (
            "uf='PA' AND view_date >= '2026-10-01' AND view_date <= '2026-12-05'"
        )

    @pytest.mark.asyncio
    @respx.mock
    async def test_cerrado_uses_deter_cerrado_and_areatotalkm(self) -> None:
        route = respx.get(TERRABRASILIS_WFS_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "id": "deter_cerrado.72799_curr",
                            "properties": {
                                "gid": "72799_curr",
                                "classname": "DESMATAMENTO_CR",
                                "view_date": "2026-11-23",
                                "sensor": "WFI",
                                "satellite": "AMAZONIA-1",
                                "areatotalkm": 1.58,
                                "areamunkm": 1.58,
                                "municipality": "COCALINHO",
                                "uf": "MT",
                            },
                        }
                    ],
                },
            )
        )

        result = await client.buscar_alertas_deter(bioma="cerrado", estado="MT")

        assert len(result) == 1
        assert result[0].bioma == "Cerrado"
        assert result[0].area_km2 == pytest.approx(1.58)
        assert result[0].satelite == "AMAZONIA-1"
        params = dict(route.calls[0].request.url.params)
        assert params["typeNames"] == "deter-cerrado-nb:deter_cerrado"
        assert params["CQL_FILTER"] == "uf='MT'"

    @pytest.mark.asyncio
    @respx.mock
    async def test_biomes_without_deter_return_empty_without_http(self) -> None:
        for bioma in ("caatinga", "mata_atlantica", "pampa", "pantanal"):
            result = await client.buscar_alertas_deter(bioma=bioma)
            assert result == []

    @pytest.mark.asyncio
    @respx.mock
    async def test_empty_features_returns_empty_list(self) -> None:
        respx.get(TERRABRASILIS_WFS_URL).mock(
            return_value=httpx.Response(200, json={"type": "FeatureCollection", "features": []})
        )
        result = await client.buscar_alertas_deter()
        assert result == []

    @pytest.mark.asyncio
    async def test_rejects_invalid_estado_or_cql_injection(self) -> None:
        with pytest.raises(ValueError, match="Estado inválido"):
            await client.buscar_alertas_deter(estado="PA' OR '1'='1")

        with pytest.raises(ValueError, match="Data inválida"):
            await client.buscar_alertas_deter(data_inicio="2026-01-01' OR 1=1")


# ---------------------------------------------------------------------------
# buscar_dados_prodes
# ---------------------------------------------------------------------------


class TestBuscarDadosProdes:
    @pytest.mark.asyncio
    @respx.mock
    async def test_amazonia_uses_uf_and_parses_geojson(self) -> None:
        route = respx.get(TERRABRASILIS_WFS_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "id": "yearly_deforestation_biome.1",
                            "properties": {
                                "uuid": "abc",
                                "state": "PA",
                                "year": 2024,
                                "area_km": 12.34,
                            },
                        }
                    ],
                },
            )
        )

        result = await client.buscar_dados_prodes(bioma="Amazônia", estado="pa", ano=2024)

        assert len(result) == 1
        assert result[0].ano == 2024
        assert result[0].bioma == "Amazônia"
        assert result[0].estado == "PA"
        assert result[0].area_km2 == pytest.approx(12.34)
        assert result[0].municipio == ""

        params = dict(route.calls[0].request.url.params)
        assert params["typeNames"] == "prodes-amazon-nb:yearly_deforestation_biome"
        assert params["CQL_FILTER"] == "state='PA' AND year=2024"

    @pytest.mark.asyncio
    @respx.mock
    async def test_cerrado_maps_uf_to_full_state_name_and_normalizes_output(self) -> None:
        route = respx.get(TERRABRASILIS_WFS_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "id": "yearly_deforestation.1",
                            "properties": {
                                "state": "MATO GROSSO",
                                "year": 2024,
                                "area_km": 4.5,
                            },
                        }
                    ],
                },
            )
        )

        result = await client.buscar_dados_prodes(bioma="Cerrado", estado="mt", ano=2024)

        assert len(result) == 1
        assert result[0].estado == "MT"
        assert result[0].bioma == "Cerrado"
        assert result[0].area_km2 == pytest.approx(4.5)

        params = dict(route.calls[0].request.url.params)
        assert params["typeNames"] == "prodes-cerrado-nb:yearly_deforestation"
        assert params["CQL_FILTER"] == "state='MATO GROSSO' AND year=2024"

    @pytest.mark.asyncio
    @respx.mock
    async def test_other_biomes_route_to_correct_layers(self) -> None:
        expected_layers = {
            "caatinga": ("prodes-caatinga-nb:yearly_deforestation", "BA"),
            "mata_atlantica": ("prodes-mata-atlantica-nb:yearly_deforestation", "PR"),
            "pantanal": ("prodes-pantanal-nb:yearly_deforestation", "MS"),
            "pampa": ("prodes-pampa-nb:yearly_deforestation", "RS"),
        }
        route = respx.get(TERRABRASILIS_WFS_URL).mock(
            return_value=httpx.Response(200, json={"type": "FeatureCollection", "features": []})
        )

        for idx, (bioma_code, (layer, uf)) in enumerate(expected_layers.items()):
            await client.buscar_dados_prodes(bioma=bioma_code, estado=uf, ano=2024)
            params = dict(route.calls[idx].request.url.params)
            assert params["typeNames"] == layer
            assert params["CQL_FILTER"] == f"state='{uf}' AND year=2024"

    @pytest.mark.asyncio
    async def test_invalid_prodes_params_raise_value_error(self) -> None:
        with pytest.raises(ValueError, match="Bioma inválido"):
            await client.buscar_dados_prodes(bioma="deserto")

        with pytest.raises(ValueError, match="Estado inválido"):
            await client.buscar_dados_prodes(estado="ZZ")

        with pytest.raises(ValueError, match="Ano inválido"):
            await client.buscar_dados_prodes(ano=1900)


# ---------------------------------------------------------------------------
# listar_satelites
# ---------------------------------------------------------------------------


class TestListarSatelites:
    @pytest.mark.asyncio
    async def test_returns_official_satellite_catalog(self) -> None:
        result = await client.listar_satelites()
        assert len(result) == len(SATELITES_INPE)
        names = {s.nome for s in result}
        assert "AQUA_M-T" in names
        assert "NOAA-20" in names
        assert "GOES-19" in names
        assert all(s.descricao for s in result)
