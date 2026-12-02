"""Feature INPE — dados de queimadas (CSV) e desmatamento DETER/PRODES (WFS)."""

from mcp_brasil._shared.feature import FeatureMeta

FEATURE_META = FeatureMeta(
    name="inpe",
    description=(
        "INPE — Instituto Nacional de Pesquisas Espaciais: focos de queimadas "
        "(CSVs do Programa Queimadas), alertas de desmatamento DETER, dados "
        "históricos PRODES (TerraBrasilis WFS) e catálogo de satélites."
    ),
    version="0.2.0",
    api_base="https://terrabrasilis.dpi.inpe.br",
    requires_auth=False,
    tags=["queimadas", "desmatamento", "amazonia", "cerrado", "meio-ambiente", "inpe"],
)
