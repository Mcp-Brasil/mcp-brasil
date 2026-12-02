"""Tests for the INPE client (Queimadas CSV + TerraBrasilis WFS)."""

from __future__ import annotations

import io
import zipfile
from datetime import date

import httpx
import pytest
import respx

from mcp_brasil.data.inpe import client
from mcp_brasil.data.inpe.constants import (
    QUEIMADAS_DIARIO_URL,
    QUEIMADAS_MENSAL_URL,
    TERRABRASILIS_GEOSERVER,
)

_SAMPLE_CSV = (
    "id,lat,lon,data_hora_gmt,satelite,municipio,estado,pais,"
    "municipio_id,estado_id,pais_id,numero_dias_sem_chuva,precipitacao,risco_fogo,bioma,frp\n"
    "foco-1, -3.326900, -50.450400,2024-08-15 14:30:00,AQUA_M-T,PORTEL,PARÁ,Brasil,"
    "1505809,15,33,12,0.0,0.85,Amazônia,73.6\n"
    "foco-2, -22.680000, -51.450000,2024-08-16 00:03:16,MSG-03,PORECATU,PARANÁ,Brasil,"
    "4119905,41,33,-999,-999,-999,Mata Atlântica,15.2\n"
    "foco-3, -10.500000, -55.200000,2024-08-18 18:10:00,NPP-375,SINOP,MATO GROSSO,Brasil,"
    "5107909,51,33,20,0.0,0.92,Amazônia,42.0\n"
)


def _zip_csv(csv_text: str, filename: str = "focos.csv") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(filename, csv_text.encode("latin-1"))
    return buf.getvalue()


# ---------------------------------------------------------------------------
# parse_focos_csv & source selection
# ---------------------------------------------------------------------------


class TestParseFocosCsv:
    def test_parses_all_rows_and_normalizes_uf(self) -> None:
        result = client.parse_focos_csv(_SAMPLE_CSV)
        assert len(result) == 3
        assert result[0].estado == "PA"
        assert result[0].municipio == "Portel"
        assert result[0].risco_fogo == 0.85
        assert result[0].dias_sem_chuva == 12
        assert result[1].estado == "PR"
        # Sentinelas -999 devem ser convertidos em None
        assert result[1].risco_fogo is None
        assert result[1].dias_sem_chuva is None

    def test_filters_by_uf_satelite_and_dates(self) -> None:
        result = client.parse_focos_csv(
            _SAMPLE_CSV,
            estado="pa",
            satelite="AQUA",
            data_inicio="2024-08-15",
            data_fim="2024-08-15",
        )
        assert len(result) == 1
        assert result[0].id == "foco-1"

    def test_respects_limite(self) -> None:
        result = client.parse_focos_csv(_SAMPLE_CSV, limite=2)
        assert len(result) == 2

    def test_select_sources_daily_vs_monthly(self) -> None:
        gran_d, groups_d = client._select_queimadas_sources(
            "2026-11-20", "2026-11-22", hoje=date(2026, 11, 24)
        )
        assert gran_d == "diario"
        assert len(groups_d) == 3
        assert groups_d[0][0].endswith("focos_diario_br_20261120.csv")

        gran_m, groups_m = client._select_queimadas_sources(
            "2024-08-01", "2024-08-31", hoje=date(2026, 11, 24)
        )
        assert gran_m == "mensal"
        assert groups_m[0][0] == f"{QUEIMADAS_MENSAL_URL}/focos_mensal_br_202408.csv"
        assert groups_m[0][1] == f"{QUEIMADAS_MENSAL_URL}/focos_mensal_br_202408.zip"

    def test_invalid_date_range_raises(self) -> None:
        with pytest.raises(ValueError, match="posterior"):
            client._select_queimadas_sources("2024-09-10", "2024-09-01")


# ---------------------------------------------------------------------------
# buscar_focos (HTTP mocked)
# ---------------------------------------------------------------------------


class TestBuscarFocos:
    @pytest.mark.asyncio
    @respx.mock
    async def test_fetches_monthly_csv_and_filters(self) -> None:
        url = f"{QUEIMADAS_MENSAL_URL}/focos_mensal_br_202408.csv"
        respx.get(url).mock(return_value=httpx.Response(200, content=_SAMPLE_CSV.encode("utf-8")))
        result = await client.buscar_focos(
            estado="PA",
            data_inicio="2024-08-01",
            data_fim="2024-08-31",
        )
        assert len(result) == 1
        assert result[0].municipio == "Portel"
        assert result[0].estado == "PA"
        assert result[0].frp == 73.6

    @pytest.mark.asyncio
    @respx.mock
    async def test_falls_back_to_zip_when_csv_404(self) -> None:
        csv_url = f"{QUEIMADAS_MENSAL_URL}/focos_mensal_br_202308.csv"
        zip_url = f"{QUEIMADAS_MENSAL_URL}/focos_mensal_br_202308.zip"
        respx.get(csv_url).mock(return_value=httpx.Response(404))
        respx.get(zip_url).mock(return_value=httpx.Response(200, content=_zip_csv(_SAMPLE_CSV)))
        result = await client.buscar_focos(
            data_inicio="2023-08-01",
            data_fim="2023-08-31",
        )
        # Rows in sample have date 2024-08-*, so date filter filters them out cleanly
        assert result == []

    @pytest.mark.asyncio
    @respx.mock
    async def test_returns_empty_when_all_candidates_404(self) -> None:
        respx.get(f"{QUEIMADAS_MENSAL_URL}/focos_mensal_br_202001.csv").mock(
            return_value=httpx.Response(404)
        )
        respx.get(f"{QUEIMADAS_MENSAL_URL}/focos_mensal_br_202001.zip").mock(
            return_value=httpx.Response(404)
        )
        result = await client.buscar_focos(data_inicio="2020-01-01", data_fim="2020-01-15")
        assert result == []


# ---------------------------------------------------------------------------
# buscar_alertas_deter (TerraBrasilis WFS)
# ---------------------------------------------------------------------------


class TestBuscarAlertasDeter:
    @pytest.mark.asyncio
    @respx.mock
    async def test_returns_parsed_wfs_alerts(self) -> None:
        wfs_url = f"{TERRABRASILIS_GEOSERVER}/deter-amz/wfs"
        route = respx.get(wfs_url).mock(
            return_value=httpx.Response(
                200,
                json={
                    "type": "FeatureCollection",
                    "totalFeatures": 1,
                    "features": [
                        {
                            "id": "deter_amz.1",
                            "properties": {
                                "gid": "36729_hist",
                                "classname": "DESMATAMENTO_CR",
                                "view_date": "2024-03-30",
                                "sensor": "WFI",
                                "satellite": "AMAZONIA-1",
                                "areamunkm": 1.5,
                                "municipality": "ALTAMIRA",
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
            data_inicio="2024-03-01",
            data_fim="2024-03-31",
        )
        assert len(result) == 1
        assert result[0].municipio == "Altamira"
        assert result[0].estado == "PA"
        assert result[0].area_km2 == 1.5
        assert result[0].classe == "DESMATAMENTO_CR"
        assert result[0].satelite == "AMAZONIA-1"

        req_url = str(route.calls[0].request.url)
        assert "deter-amz%3Adeter_amz" in req_url or "deter-amz:deter_amz" in req_url
        assert "CQL_FILTER=" in req_url

    @pytest.mark.asyncio
    async def test_unsupported_biome_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="Amazônia e Cerrado"):
            await client.buscar_alertas_deter(bioma="pampa")


# ---------------------------------------------------------------------------
# buscar_dados_prodes (TerraBrasilis WFS)
# ---------------------------------------------------------------------------


class TestBuscarDadosProdes:
    @pytest.mark.asyncio
    @respx.mock
    async def test_returns_parsed_prodes_wfs_cerrado(self) -> None:
        wfs_url = f"{TERRABRASILIS_GEOSERVER}/prodes-cerrado-nb/wfs"
        route = respx.get(wfs_url).mock(
            return_value=httpx.Response(
                200,
                json={
                    "type": "FeatureCollection",
                    "totalFeatures": 1,
                    "features": [
                        {
                            "id": "yearly_deforestation.1",
                            "properties": {
                                "fid": 1766576,
                                "state": "GOIÁS",
                                "year": 2023,
                                "area_km": 13.38,
                                "class_name": "d2023",
                                "satellite": "Landsat8",
                            },
                        }
                    ],
                },
            )
        )
        result = await client.buscar_dados_prodes(bioma="Cerrado", estado="go", ano=2023)
        assert len(result) == 1
        assert result[0].ano == 2023
        assert result[0].estado == "GO"
        assert result[0].bioma == "Cerrado"
        assert result[0].area_km2 == 13.38

        req_url = str(route.calls[0].request.url)
        assert "year%3D2023" in req_url or "year=2023" in req_url

    @pytest.mark.asyncio
    @respx.mock
    async def test_falls_back_without_property_name_on_http_400(self) -> None:
        wfs_url = f"{TERRABRASILIS_GEOSERVER}/prodes-pantanal-nb/wfs"
        route = respx.get(wfs_url).mock(
            side_effect=[
                httpx.Response(
                    400, text="<ows:ExceptionReport>ArrayIndexOutOfBounds</ows:ExceptionReport>"
                ),
                httpx.Response(
                    200,
                    json={
                        "type": "FeatureCollection",
                        "features": [
                            {
                                "id": "yearly_deforestation.1",
                                "properties": {
                                    "state": "MATO GROSSO DO SUL",
                                    "year": 2023,
                                    "area_km": 4.25,
                                    "class_name": "d2023",
                                    "satellite": "Landsat8",
                                },
                            }
                        ],
                    },
                ),
            ]
        )

        result = await client.buscar_dados_prodes(bioma="pantanal", estado="MS", ano=2023)

        assert route.call_count == 2
        assert "propertyName" in str(route.calls[0].request.url)
        assert "propertyName" not in str(route.calls[1].request.url)
        assert len(result) == 1
        assert result[0].estado == "MS"
        assert result[0].bioma == "Pantanal"
        assert result[0].area_km2 == 4.25


class TestParseFocosAnualCsv:
    def test_parses_annual_schema_with_data_pas_and_default_satelite(self) -> None:
        annual_csv = (
            "id_bdq,foco_id,lat,lon,data_pas,pais,estado,municipio,bioma\n"
            "1666218617,fad5577f-02dc-3339-807e-5828b10f4ef4,-15.89,-38.89,"
            "2024-01-02 17:04:00,Brasil,BAHIA,BELMONTE,Mata Atlântica\n"
            "1666218597,178ca94b-abf3-30d0-893a-4f2263fcbb11,-12.55,-51.95,"
            "2024-05-10 17:06:00,Brasil,MATO GROSSO,RIBEIRÃO CASCALHEIRA,Amazônia\n"
        )
        focos = client.parse_focos_csv(
            annual_csv,
            estado="MT",
            data_inicio="2024-02-01",
            data_fim="2024-06-01",
            satelite="AQUA_M-T",
            default_satelite="AQUA_M-T",
        )
        assert len(focos) == 1
        assert focos[0].id == "178ca94b-abf3-30d0-893a-4f2263fcbb11"
        assert focos[0].data_hora == "2024-05-10 17:06:00"
        assert focos[0].satelite == "AQUA_M-T"
        assert focos[0].estado == "MT"


# ---------------------------------------------------------------------------
# listar_satelites
# ---------------------------------------------------------------------------


class TestListarSatelites:
    @pytest.mark.asyncio
    @respx.mock
    async def test_returns_catalog_enriched_with_live_csv(self) -> None:
        respx.get(url__startswith=QUEIMADAS_DIARIO_URL).mock(
            return_value=httpx.Response(
                200,
                content=(
                    "id,lat,lon,data_hora_gmt,satelite,municipio,estado,pais,"
                    "municipio_id,estado_id,pais_id,numero_dias_sem_chuva,"
                    "precipitacao,risco_fogo,bioma,frp\n"
                    "1,-5.0,-50.0,2026-11-24 00:00:00,SAT-NOVO-99,PORTEL,PARÁ,Brasil,"
                    "1505809,15,33,,,,Amazônia,10.0\n"
                ).encode(),
            )
        )
        result = await client.listar_satelites()
        nomes = {s.nome for s in result}
        assert "AQUA_M-T" in nomes
        assert "GOES-19" in nomes
        assert "SAT-NOVO-99" in nomes

    @pytest.mark.asyncio
    @respx.mock
    async def test_returns_catalog_even_if_daily_csv_unavailable(self) -> None:
        respx.get(url__startswith=QUEIMADAS_DIARIO_URL).mock(return_value=httpx.Response(404))
        result = await client.listar_satelites()
        assert len(result) >= 10
        assert any(s.nome == "AQUA_M-T" for s in result)
