"""Feature Jurisprudência — Busca em tribunais superiores (STF, STJ, TST)."""

from mcp_brasil._shared.feature import FeatureMeta

FEATURE_META = FeatureMeta(
    name="jurisprudencia",
    description=(
        "Jurisprudência: acórdãos, súmulas, repercussão geral e informativos do STF, "
        "acórdãos do STJ (dados abertos) e do TST"
    ),
    version="0.1.0",
    api_base="https://jurisprudencia.stf.jus.br",
    requires_auth=False,
    tags=["judiciario", "jurisprudencia", "stf", "stj", "tst", "sumulas"],
)
