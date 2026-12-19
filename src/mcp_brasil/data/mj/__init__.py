"""Feature MJ — Ministério da Justiça e Segurança Pública (CKAN)."""

from mcp_brasil._shared.feature import FeatureMeta

FEATURE_META = FeatureMeta(
    name="mj",
    description=(
        "MJSP — SINESP (ocorrências criminais), INFOPEN (prisional), PROCONs (Sindec), "
        "armas e segurança pública nacional"
    ),
    version="0.1.0",
    api_base="https://dados.mj.gov.br/api/3",
    requires_auth=False,
    # Fora do ar desde dez/2026: o DNS de dados.mj.gov.br deixou de resolver (NXDOMAIN).
    # Desligada para não anunciar tools que só devolvem erro de conexão.
    # Para religar, ache a fonte nova, atualize api_base/constants e volte
    # para enabled=True (o canary só sonda features ligadas).
    enabled=False,
    tags=["mj", "mjsp", "sinesp", "infopen", "seguranca", "criminalidade", "prisional", "procon"],
)
