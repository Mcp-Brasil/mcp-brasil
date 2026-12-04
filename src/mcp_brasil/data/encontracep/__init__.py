"""Feature Encontra CEP — endereço, coordenadas e entorno de um CEP."""

from mcp_brasil._shared.feature import FeatureMeta

FEATURE_META = FeatureMeta(
    name="encontracep",
    description=(
        "Encontra CEP: endereço do CEP com município e código IBGE, coordenadas "
        "(CNEFE/Censo 2022), contagem de endereços e escolas/unidades de saúde próximas."
    ),
    version="0.1.0",
    api_base="https://encontracep.com.br/api/v1",
    requires_auth=False,
    tags=["cep", "endereco", "geolocalizacao", "ibge", "escolas", "saude"],
)
