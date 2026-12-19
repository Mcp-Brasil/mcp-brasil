"""Feature SINESP — dados de segurança pública via portal CKAN do MJSP."""

from mcp_brasil._shared.feature import FeatureMeta

FEATURE_META = FeatureMeta(
    name="sinesp",
    description=(
        "SINESP/MJSP: datasets de segurança pública (homicídios, estupros, "
        "roubos, furtos, tráfico, sistema penitenciário) via API CKAN do "
        "Ministério da Justiça e Segurança Pública."
    ),
    version="0.1.0",
    api_base="https://dados.mj.gov.br/api/3/action",
    requires_auth=False,
    # Fora do ar desde dez/2026: o DNS de dados.mj.gov.br deixou de resolver (NXDOMAIN).
    # Desligada para não anunciar tools que só devolvem erro de conexão.
    # Para religar, ache a fonte nova, atualize api_base/constants e volte
    # para enabled=True (o canary só sonda features ligadas).
    enabled=False,
    tags=[
        "seguranca-publica",
        "sinesp",
        "mjsp",
        "ckan",
        "crimes",
        "penitenciario",
    ],
)
