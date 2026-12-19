"""Feature IBAMA — dados ambientais (multas, autuações, biomas)."""

from mcp_brasil._shared.feature import FeatureMeta

FEATURE_META = FeatureMeta(
    name="ibama",
    description=(
        "IBAMA — autuações ambientais, CTF, ADA, arrecadação TCFA, biomas extra-amazônicos"
    ),
    version="0.1.0",
    api_base="https://dadosabertos.ibama.gov.br/api/3",
    requires_auth=False,
    # Fora do ar desde dez/2026: o DNS de dadosabertos.ibama.gov.br deixou de resolver (NXDOMAIN).
    # Desligada para não anunciar tools que só devolvem erro de conexão.
    # Para religar, ache a fonte nova, atualize api_base/constants e volte
    # para enabled=True (o canary só sonda features ligadas).
    enabled=False,
    tags=["ibama", "meio-ambiente", "multas", "fiscalizacao", "biomas", "desmatamento"],
)
