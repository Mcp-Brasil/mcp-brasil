"""Constants for the INPE feature.

Fontes atuais (pós-migração TerraBrasilis / dataserver-coids):
    - Queimadas (CSVs estáticos): https://dataserver-coids.inpe.br/queimadas/queimadas/focos/csv/
    - DETER e PRODES (OGC WFS 2.0.0): https://terrabrasilis.dpi.inpe.br/geoserver/{workspace}/wfs
"""

from __future__ import annotations

# --- Servidor estático de CSVs do Programa Queimadas (INPE) ---
QUEIMADAS_CSV_BASE = "https://dataserver-coids.inpe.br/queimadas/queimadas/focos/csv"
QUEIMADAS_DIARIO_URL = f"{QUEIMADAS_CSV_BASE}/diario/Brasil"
QUEIMADAS_MENSAL_URL = f"{QUEIMADAS_CSV_BASE}/mensal/Brasil"
QUEIMADAS_ANUAL_URL = f"{QUEIMADAS_CSV_BASE}/anual/Brasil_sat_ref"

# --- TerraBrasilis GeoServer (OGC WFS 2.0.0) ---
TERRABRASILIS_GEOSERVER = "https://terrabrasilis.dpi.inpe.br/geoserver"

# Workspaces e camadas WFS oficiais do DETER (tempo quase real)
DETER_LAYERS: dict[str, tuple[str, str]] = {
    "amazonia": ("deter-amz", "deter-amz:deter_amz"),
    "cerrado": ("deter-cerrado-nb", "deter-cerrado-nb:deter_cerrado"),
}

# Workspaces e camadas WFS oficiais do PRODES (desmatamento anual consolidado)
PRODES_LAYERS: dict[str, tuple[str, str]] = {
    "amazonia": ("prodes-legal-amz", "prodes-legal-amz:yearly_deforestation"),
    "cerrado": ("prodes-cerrado-nb", "prodes-cerrado-nb:yearly_deforestation"),
    "pantanal": ("prodes-pantanal-nb", "prodes-pantanal-nb:yearly_deforestation"),
    "caatinga": ("prodes-caatinga-nb", "prodes-caatinga-nb:yearly_deforestation"),
    "mata_atlantica": (
        "prodes-mata-atlantica-nb",
        "prodes-mata-atlantica-nb:yearly_deforestation",
    ),
    "pampa": ("prodes-pampa-nb", "prodes-pampa-nb:yearly_deforestation"),
}

# Propriedades solicitadas via WFS (exclui geometrias pesadas MultiPolygon)
DETER_PROPERTY_NAMES = "gid,classname,view_date,sensor,satellite,areamunkm,municipality,uf"
PRODES_PROPERTY_NAMES = "fid,state,year,area_km,class_name,satellite,image_date"

# Limites de retorno e janela de arquivos
DEFAULT_LIMIT = 50
MAX_LIMIT = 200
CSV_TIMEOUT_SECONDS = 60.0
DIARIO_WINDOW_DAYS = 28
MAX_DAILY_FILES = 7
MAX_MONTHLY_FILES = 3

# Sentinelas de valores ausentes nos CSVs do INPE
INPE_SENTINEL_MISSING = -999.0

BIOMAS: dict[str, str] = {
    "amazonia": "Amazônia",
    "cerrado": "Cerrado",
    "mata_atlantica": "Mata Atlântica",
    "caatinga": "Caatinga",
    "pampa": "Pampa",
    "pantanal": "Pantanal",
}

ESTADOS_AMAZONIA_LEGAL: list[str] = ["AC", "AM", "AP", "MA", "MT", "PA", "RO", "RR", "TO"]

# Mapeamento UF <-> código IBGE (coluna estado_id nos CSVs do INPE)
UF_PARA_CODIGO_IBGE: dict[str, str] = {
    "RO": "11",
    "AC": "12",
    "AM": "13",
    "RR": "14",
    "PA": "15",
    "AP": "16",
    "TO": "17",
    "MA": "21",
    "PI": "22",
    "CE": "23",
    "RN": "24",
    "PB": "25",
    "PE": "26",
    "AL": "27",
    "SE": "28",
    "BA": "29",
    "MG": "31",
    "ES": "32",
    "RJ": "33",
    "SP": "35",
    "PR": "41",
    "SC": "42",
    "RS": "43",
    "MS": "50",
    "MT": "51",
    "GO": "52",
    "DF": "53",
}

# Mapeamento UF -> Nome oficial (usado nos CSVs de Queimadas e no PRODES Cerrado/demais biomas)
UF_PARA_NOME: dict[str, str] = {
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

# Nome sem acento -> UF (para normalização na leitura de CSVs e WFS)
NOME_NORMALIZADO_PARA_UF: dict[str, str] = {
    "ACRE": "AC",
    "ALAGOAS": "AL",
    "AMAPA": "AP",
    "AMAZONAS": "AM",
    "BAHIA": "BA",
    "CEARA": "CE",
    "DISTRITO FEDERAL": "DF",
    "ESPIRITO SANTO": "ES",
    "GOIAS": "GO",
    "MARANHAO": "MA",
    "MATO GROSSO": "MT",
    "MATO GROSSO DO SUL": "MS",
    "MINAS GERAIS": "MG",
    "PARA": "PA",
    "PARAIBA": "PB",
    "PARANA": "PR",
    "PERNAMBUCO": "PE",
    "PIAUI": "PI",
    "RIO DE JANEIRO": "RJ",
    "RIO GRANDE DO NORTE": "RN",
    "RIO GRANDE DO SUL": "RS",
    "RONDONIA": "RO",
    "RORAIMA": "RR",
    "SANTA CATARINA": "SC",
    "SAO PAULO": "SP",
    "SERGIPE": "SE",
    "TOCANTINS": "TO",
}

# Catálogo de satélites operacionais no BD Queimadas e TerraBrasilis (DETER/PRODES)
SATELITES_CATALOGO: tuple[tuple[str, str], ...] = (
    ("AQUA_M-T", "EOS/NASA — Satélite de Referência (sensor MODIS, passagem tarde)"),
    ("AQUA_M-M", "EOS/NASA — Sensor MODIS (passagem manhã)"),
    ("TERRA_M-T", "EOS/NASA — Sensor MODIS (passagem tarde)"),
    ("TERRA_M-M", "EOS/NASA — Sensor MODIS (passagem manhã)"),
    ("NPP-375", "Suomi NPP (NASA/NOAA) — Sensor VIIRS 375m (alta resolução)"),
    ("NPP-375D", "Suomi NPP (NASA/NOAA) — Sensor VIIRS 375m (passagem diurna)"),
    ("NOAA-20", "JPSS-1 (NOAA) — Sensor VIIRS 375m"),
    ("NOAA-21", "JPSS-2 (NOAA) — Sensor VIIRS 375m"),
    ("GOES-16", "NOAA Geoestacionário — Sensor ABI (atualização a cada 10 min)"),
    ("GOES-19", "NOAA Geoestacionário — Sensor ABI (GOES-East, atualização contínua)"),
    ("MSG-03", "EUMETSAT Meteosat — Sensor SEVIRI (geoestacionário)"),
    ("METOP-B", "EUMETSAT — Sensor AVHRR (órbita polar)"),
    ("METOP-C", "EUMETSAT — Sensor AVHRR (órbita polar)"),
    ("CBERS-4", "INPE/CRESDA — Sensor AWFI (monitoramento DETER)"),
    ("CBERS-4A", "INPE/CRESDA — Sensor WFI (monitoramento DETER)"),
    ("AMAZONIA-1", "INPE — Sensor WFI (monitoramento DETER e PRODES)"),
    ("LANDSAT-8", "USGS/NASA — Sensor OLI (monitoramento PRODES)"),
    ("LANDSAT-9", "USGS/NASA — Sensor OLI-2 (monitoramento PRODES)"),
    ("SENTINEL-2", "ESA Copernicus — Sensor MSI (apoio PRODES/DETER)"),
)
