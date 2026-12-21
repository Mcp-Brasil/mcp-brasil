"""Constants for the TSE (Tribunal Superior Eleitoral) feature."""

# API base URL — DivulgaCandContas (candidatos, prestação de contas)
TSE_API_BASE = "https://divulgacandcontas.tse.jus.br/divulga/rest/v1"

# Endpoints — DivulgaCandContas
ELEICAO_URL = f"{TSE_API_BASE}/eleicao"
CANDIDATURA_URL = f"{TSE_API_BASE}/candidatura"
PRESTADOR_URL = f"{TSE_API_BASE}/prestador"

# Default pagination
DEFAULT_PAGE_SIZE = 50

# ---------------------------------------------------------------------------
# CDN de Resultados — arquivos JSON estáticos pré-gerados pelo TSE
# https://resultados.tse.jus.br/oficial/
# ---------------------------------------------------------------------------
RESULTADOS_CDN_BASE = "https://resultados.tse.jus.br/oficial"
RESULTADOS_CONFIG_URL = f"{RESULTADOS_CDN_BASE}/comum/config/ele-c.json"

# Sufixo das respostas "não encontrado" do CDN: o arquivo não existe lá (HTTP 404).
# O TSE tira do CDN as eleições antigas quando publica as novas (em dez/2026 o
# config lista 2024 e 2026; os arquivos de 2022 respondem 404). Num 2º turno, o
# 404 também aparece nas UFs onde não houve 2º turno.
CDN_SEM_ARQUIVO = (
    " O CDN de resultados do TSE (resultados.tse.jus.br) não tem esse arquivo "
    "(HTTP 404). O TSE retira do CDN as eleições antigas quando publica as novas; "
    "confira as eleições publicadas em " + RESULTADOS_CONFIG_URL + "."
)

# Mapeamento cargo → código CDN (formato 4 dígitos zero-padded)
CARGO_CODES_CDN: dict[str, str] = {
    "presidente": "0001",
    "vice_presidente": "0002",
    "governador": "0003",
    "vice_governador": "0004",
    "senador": "0005",
    "deputado_federal": "0006",
    "deputado_estadual": "0007",
    "deputado_distrital": "0008",
    "prefeito": "0011",
    "vice_prefeito": "0012",
    "vereador": "0013",
}

# UFs brasileiras para iteração
UFS_BRASIL = [
    "ac",
    "al",
    "am",
    "ap",
    "ba",
    "ce",
    "df",
    "es",
    "go",
    "ma",
    "mg",
    "ms",
    "mt",
    "pa",
    "pb",
    "pe",
    "pi",
    "pr",
    "rj",
    "rn",
    "ro",
    "rr",
    "rs",
    "sc",
    "se",
    "sp",
    "to",
]

# Mapeamento (ano, turno, cargo_code) → (ciclo, padded, unpadded)
# O CDN do TSE usa election codes separados por tipo de cargo:
#   2022: 544/545 = presidente, 546/547 = governador+senador+deputados
#   2024: 619/620 = prefeito+vereador
#   2026: 6257/6258 = presidente, 6259/6260 = governador+senador+deputados
# - padded: usado em filenames (e000544)
# - unpadded: usado em paths do CDN (/544/)
ELEICOES_CDN: dict[tuple[int, int, str], tuple[str, str, str]] = {
    # 2022 — Presidente
    (2022, 1, "0001"): ("ele2022", "000544", "544"),
    (2022, 2, "0001"): ("ele2022", "000545", "545"),
    # 2022 — Governador, Senador, Deputados (eleição separada)
    (2022, 1, "0003"): ("ele2022", "000546", "546"),
    (2022, 2, "0003"): ("ele2022", "000547", "547"),
    (2022, 1, "0005"): ("ele2022", "000546", "546"),
    (2022, 1, "0006"): ("ele2022", "000546", "546"),
    (2022, 1, "0007"): ("ele2022", "000546", "546"),
    (2022, 1, "0008"): ("ele2022", "000546", "546"),
    # 2024 — Prefeito, Vereador
    (2024, 1, "0011"): ("ele2024", "000619", "619"),
    (2024, 2, "0011"): ("ele2024", "000620", "620"),
    (2024, 1, "0013"): ("ele2024", "000619", "619"),
    (2024, 2, "0013"): ("ele2024", "000620", "620"),
    # 2026 — Presidente
    (2026, 1, "0001"): ("ele2026", "006257", "6257"),
    (2026, 2, "0001"): ("ele2026", "006258", "6258"),
    # 2026 — Governador, Senador, Deputados (eleição separada)
    (2026, 1, "0003"): ("ele2026", "006259", "6259"),
    (2026, 2, "0003"): ("ele2026", "006260", "6260"),
    (2026, 1, "0005"): ("ele2026", "006259", "6259"),
    (2026, 1, "0006"): ("ele2026", "006259", "6259"),
    (2026, 1, "0007"): ("ele2026", "006259", "6259"),
    (2026, 1, "0008"): ("ele2026", "006259", "6259"),
}

# A partir de 2026 o CDN não publica mais ``dados-simplificados/...-r.json``: o
# resultado por UF e nacional (br) sai em ``dados/<uf>/<uf>-c<cargo>-e<eleicao>-u.json``,
# no mesmo formato unificado dos arquivos por município.
ANO_RESULTADO_REGIONAL_UNIFICADO = 2026

# Cargos proporcionais: não têm 2º turno.
CARGOS_PROPORCIONAIS_CDN = frozenset({"0006", "0007", "0008", "0013"})

# Códigos de cargos eleitorais
CARGOS_ELEITORAIS: list[dict[str, str | int]] = [
    {"codigo": 1, "nome": "Presidente", "tipo": "Federal"},
    {"codigo": 2, "nome": "Vice-Presidente", "tipo": "Federal"},
    {"codigo": 3, "nome": "Governador", "tipo": "Estadual"},
    {"codigo": 4, "nome": "Vice-Governador", "tipo": "Estadual"},
    {"codigo": 5, "nome": "Senador", "tipo": "Federal"},
    {"codigo": 6, "nome": "Deputado Federal", "tipo": "Federal"},
    {"codigo": 7, "nome": "Deputado Estadual", "tipo": "Estadual"},
    {"codigo": 8, "nome": "Deputado Distrital", "tipo": "Distrital"},
    {"codigo": 9, "nome": "1º Suplente Senador", "tipo": "Federal"},
    {"codigo": 10, "nome": "2º Suplente Senador", "tipo": "Federal"},
    {"codigo": 11, "nome": "Prefeito", "tipo": "Municipal"},
    {"codigo": 12, "nome": "Vice-Prefeito", "tipo": "Municipal"},
    {"codigo": 13, "nome": "Vereador", "tipo": "Municipal"},
]
