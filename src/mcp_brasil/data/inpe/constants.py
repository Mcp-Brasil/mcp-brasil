"""Constants for the INPE feature."""

# Programa Queimadas — Servidor de arquivos CSV (INPE / COIDS)
QUEIMADAS_CSV_BASE = "https://dataserver-coids.inpe.br/queimadas/queimadas/focos/csv"
QUEIMADAS_DIARIO_URL = f"{QUEIMADAS_CSV_BASE}/diario/Brasil"
QUEIMADAS_MENSAL_URL = f"{QUEIMADAS_CSV_BASE}/mensal/Brasil"
QUEIMADAS_ANUAL_URL = f"{QUEIMADAS_CSV_BASE}/anual/Brasil_todos_sats"

# TerraBrasilis — GeoServer WFS (DETER e PRODES)
TERRABRASILIS_WFS_BASE = "https://terrabrasilis.dpi.inpe.br/geoserver"
TERRABRASILIS_WFS_URL = f"{TERRABRASILIS_WFS_BASE}/wfs"

PRODES_LAYERS: dict[str, str] = {
    "Amazônia": "prodes-amazon-nb:yearly_deforestation_biome",
    "Cerrado": "prodes-cerrado-nb:yearly_deforestation",
    "Mata Atlântica": "prodes-mata-atlantica-nb:yearly_deforestation",
    "Caatinga": "prodes-caatinga-nb:yearly_deforestation",
    "Pampa": "prodes-pampa-nb:yearly_deforestation",
    "Pantanal": "prodes-pantanal-nb:yearly_deforestation",
}

# Biomas em que a coluna `state` do PRODES usa nome completo em vez de UF de 2 letras
PRODES_FULL_STATE_BIOMES: frozenset[str] = frozenset({"Cerrado"})

DETER_LAYERS: dict[str, str] = {
    "Amazônia": "deter-amz:deter_amz",
    "Cerrado": "deter-cerrado-nb:deter_cerrado",
}

DEFAULT_LIMIT = 50
DEFAULT_WFS_COUNT = 100
MAX_QUEIMADAS_DAILY_DAYS = 7
MAX_QUEIMADAS_MONTHLY_DAYS = 92
MAX_QUEIMADAS_RANGE_DAYS = 731

BIOMAS: dict[str, str] = {
    "amazonia": "Amazônia",
    "cerrado": "Cerrado",
    "mata_atlantica": "Mata Atlântica",
    "caatinga": "Caatinga",
    "pampa": "Pampa",
    "pantanal": "Pantanal",
}

ESTADOS_AMAZONIA_LEGAL: list[str] = ["AC", "AM", "AP", "MA", "MT", "PA", "RO", "RR", "TO"]

UF_PARA_ESTADO: dict[str, str] = {
    "AC": "ACRE",
    "AL": "ALAGOAS",
    "AP": "AMAPÁ",
    "AM": "AMAZONAS",
    "BA": "BAHIA",
    "CE": "CEARÁ",
    "DF": "DISTRITO FEDERAL",
    "ES": "ESPÍRITO SANTO",
    "GO": "GOIÁS",
    "MA": "MARANHÃO",
    "MT": "MATO GROSSO",
    "MS": "MATO GROSSO DO SUL",
    "MG": "MINAS GERAIS",
    "PA": "PARÁ",
    "PB": "PARAÍBA",
    "PR": "PARANÁ",
    "PE": "PERNAMBUCO",
    "PI": "PIAUÍ",
    "RJ": "RIO DE JANEIRO",
    "RN": "RIO GRANDE DO NORTE",
    "RS": "RIO GRANDE DO SUL",
    "RO": "RONDÔNIA",
    "RR": "RORAIMA",
    "SC": "SANTA CATARINA",
    "SP": "SÃO PAULO",
    "SE": "SERGIPE",
    "TO": "TOCANTINS",
}

# Mapeamento reverso com suporte a nomes acentuados e não acentuados
ESTADO_PARA_UF: dict[str, str] = {
    "ACRE": "AC",
    "ALAGOAS": "AL",
    "AMAPÁ": "AP",
    "AMAPA": "AP",
    "AMAZONAS": "AM",
    "BAHIA": "BA",
    "CEARÁ": "CE",
    "CEARA": "CE",
    "DISTRITO FEDERAL": "DF",
    "ESPÍRITO SANTO": "ES",
    "ESPIRITO SANTO": "ES",
    "GOIÁS": "GO",
    "GOIAS": "GO",
    "MARANHÃO": "MA",
    "MARANHAO": "MA",
    "MATO GROSSO": "MT",
    "MATO GROSSO DO SUL": "MS",
    "MINAS GERAIS": "MG",
    "PARÁ": "PA",
    "PARA": "PA",
    "PARAÍBA": "PB",
    "PARAIBA": "PB",
    "PARANÁ": "PR",
    "PARANA": "PR",
    "PERNAMBUCO": "PE",
    "PIAUÍ": "PI",
    "PIAUI": "PI",
    "RIO DE JANEIRO": "RJ",
    "RIO GRANDE DO NORTE": "RN",
    "RIO GRANDE DO SUL": "RS",
    "RONDÔNIA": "RO",
    "RONDONIA": "RO",
    "RORAIMA": "RR",
    "SANTA CATARINA": "SC",
    "SÃO PAULO": "SP",
    "SAO PAULO": "SP",
    "SERGIPE": "SE",
    "TOCANTINS": "TO",
}

# Catálogo oficial dos satélites ativos no Programa Queimadas / INPE (BDQueimadas)
SATELITES_INPE: list[dict[str, str]] = [
    {
        "nome": "AQUA_M-T",
        "descricao": (
            "Satélite de referência (Aqua Tarde) — sensor MODIS, EOS/NASA (ativo desde 2002)"
        ),
    },
    {
        "nome": "AQUA_M-M",
        "descricao": "Aqua Manhã — sensor MODIS, EOS/NASA (ativo desde 2002)",
    },
    {
        "nome": "TERRA_M-T",
        "descricao": "Terra Tarde — sensor MODIS, EOS/NASA (ativo desde 2000)",
    },
    {
        "nome": "TERRA_M-M",
        "descricao": "Terra Manhã — sensor MODIS, EOS/NASA (ativo desde 2000)",
    },
    {
        "nome": "NOAA-20",
        "descricao": "NOAA-20 (JPSS-1) — sensor VIIRS 375m, NASA/NOAA (ativo desde 2019)",
    },
    {
        "nome": "NOAA-21",
        "descricao": "NOAA-21 (JPSS-2) — sensor VIIRS 375m, NASA/NOAA (ativo desde 2024)",
    },
    {
        "nome": "GOES-19",
        "descricao": "GOES-19 — sensor ABI geoestacionário, NOAA (ativo desde 2025)",
    },
    {
        "nome": "METOP-B",
        "descricao": "METOP-B — sensor AVHRR, EUMETSAT (ativo desde 2016)",
    },
    {
        "nome": "METOP-C",
        "descricao": "METOP-C — sensor AVHRR, EUMETSAT (ativo desde 2019)",
    },
    {
        "nome": "MSG-03",
        "descricao": (
            "MSG-03 (Meteosat-10) — sensor SEVIRI geoestacionário, EUMETSAT (ativo desde 2013)"
        ),
    },
]
