"""Regras de classificação do canary (scripts/canary_sources.py), sem rede."""

from __future__ import annotations

import importlib.util
import pathlib
import sys
from types import ModuleType
from typing import Any

import httpx
import pytest

_CANARY_PATH = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "canary_sources.py"


def _carregar() -> ModuleType:
    spec = importlib.util.spec_from_file_location("canary_sources", _CANARY_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # O @dataclass resolve as anotações via sys.modules: registrar antes.
    sys.modules["canary_sources"] = module
    spec.loader.exec_module(module)
    return module


canary = _carregar()


def _r(**kw: object) -> Any:
    base: dict[str, object] = {"feature": "x", "url": "https://a.gov.br/api"}
    base.update(kw)
    return canary.Resultado(**base)


class TestNivel:
    def test_endpoint_real_json_ok(self) -> None:
        r = _r(status=200, endpoint_real=True, content_type="application/json; charset=utf-8")
        assert r.nivel == "ok"

    def test_endpoint_real_html_e_falha(self) -> None:
        r = _r(status=200, endpoint_real=True, content_type="text/html")
        assert r.nivel == "falha"
        assert "não é JSON" in r.motivo

    def test_endpoint_real_redirect_para_outro_host_e_falha(self) -> None:
        r = _r(
            status=200,
            endpoint_real=True,
            content_type="application/json",
            redirecionou_para="dadosabertos.saude.gov.br",
        )
        assert r.nivel == "falha"
        assert "dadosabertos.saude.gov.br" in r.motivo

    def test_api_base_redirect_para_outro_host_e_atencao(self) -> None:
        r = _r(status=200, content_type="text/html", redirecionou_para="outro.gov.br")
        assert r.nivel == "atencao"

    def test_api_base_html_continua_ok(self) -> None:
        """Na api_base qualquer resposta HTTP prova só que o host está vivo."""
        r = _r(status=404, content_type="text/html")
        assert r.nivel == "ok"


class TestOutroHost:
    def test_mesmo_host(self) -> None:
        assert canary._outro_host("http://a.gov.br/x", "https://a.gov.br/x/") is None

    def test_www_nao_conta(self) -> None:
        assert canary._outro_host("https://a.gov.br/x", "https://www.a.gov.br/x") is None

    def test_host_diferente(self) -> None:
        assert canary._outro_host("https://a.gov.br/x", "https://b.gov.br/") == "b.gov.br"


class TestFontes:
    def test_inep_nao_e_sondada(self) -> None:
        nomes = {f[0] for f in canary._coletar_fontes()}
        assert "inep" in canary.SEM_SONDA
        assert "inep" not in nomes

    def test_tce_rj_sonda_com_barra_final(self) -> None:
        """/api/v1 responde 307 para http://localhost/api/v1/."""
        urls = {f[0]: f[1] for f in canary._coletar_fontes()}
        assert urls["tce_rj"].endswith("/api/v1/")

    def test_cobre_ptax_e_opendatasus_com_endpoint_real(self) -> None:
        reais = {f[0] for f in canary._coletar_fontes() if f[3]}
        assert {"bcb_olinda", "opendatasus"} <= reais
        assert "CotacaoDolarDia" in canary.CANARY_URLS["bcb_olinda"]


class TestRede:
    @pytest.mark.asyncio
    async def test_override_por_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("CANARY_REDE", "Mac em São Paulo (Vivo)")
        async with httpx.AsyncClient() as c:
            assert await canary._detectar_rede(c) == "Mac em São Paulo (Vivo)"

    @pytest.mark.asyncio
    async def test_fora_do_actions(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("CANARY_REDE", raising=False)
        monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
        async with httpx.AsyncClient() as c:
            assert (await canary._detectar_rede(c)).startswith("local")

    def test_relatorio_mostra_a_rede(self) -> None:
        rel = canary.Relatorio(rede="GitHub Actions, AWS us-east-1", sem_sonda={"inep": "x"})
        md = canary._markdown(rel)
        assert "AWS us-east-1" in md
        assert "`inep`" in md
