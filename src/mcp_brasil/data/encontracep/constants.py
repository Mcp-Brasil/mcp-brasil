"""Constants for the Encontra CEP feature."""

ENCONTRACEP_BASE = "https://encontracep.com.br/api/v1"
CEP_URL = f"{ENCONTRACEP_BASE}/cep"
DOCUMENTACAO_URL = "https://encontracep.com.br/desenvolvedores/"

# Limite público documentado: 60 requisições por minuto por IP
RATE_LIMIT_REQUESTS = 60
RATE_LIMIT_PERIOD = 60.0
