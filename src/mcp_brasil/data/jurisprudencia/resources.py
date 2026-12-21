"""Resources for the Jurisprudência feature — static reference data for LLM context."""

from __future__ import annotations

import json

from .constants import OPERADORES_BUSCA, TRIBUNAIS_SUPERIORES


def tribunais_superiores() -> str:
    """Informações sobre os tribunais superiores (STF, STJ, TST)."""
    return json.dumps(TRIBUNAIS_SUPERIORES, ensure_ascii=False)


def operadores_busca() -> str:
    """Operadores de busca disponíveis por tribunal para pesquisa jurisprudencial."""
    return json.dumps(OPERADORES_BUSCA, ensure_ascii=False)


def info_api() -> str:
    """Informações gerais sobre as APIs de jurisprudência."""
    data = {
        "nome": "APIs de Jurisprudência — STF, STJ e TST",
        "tribunais": ["STF", "STJ", "TST"],
        "autenticacao": "Não requer autenticação",
        "formato": "REST (JSON) — backends dos portais de pesquisa (APIs não oficiais)",
        "disponibilidade": {
            "STF": "acórdãos, súmulas, repercussão geral e informativos",
            "TST": "acórdãos",
            "STJ": (
                "acórdãos dos meses mais recentes, via espelhos de acórdãos do Portal de "
                "Dados Abertos do STJ (CC-BY); o SCON bloqueia clientes automatizados"
            ),
        },
        "tipos_busca": [
            "Acórdãos (decisões colegiadas)",
            "Súmulas (enunciados vinculantes e não vinculantes)",
            "Repercussão Geral (temas de alcance geral — STF)",
            "Informativos (resumos periódicos de decisões)",
        ],
        "observacao": (
            "As APIs são baseadas nos sistemas de pesquisa dos tribunais. "
            "Falha da fonte aparece como erro da tool, nunca como lista vazia."
        ),
    }
    return json.dumps(data, ensure_ascii=False)
