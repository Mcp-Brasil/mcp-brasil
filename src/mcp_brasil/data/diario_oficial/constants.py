"""Constants for the Diário Oficial feature."""

# =============================================================================
# Querido Diário (municipal) — Open Knowledge Brasil
# =============================================================================

# API base URL (canônica — sem redirect). O host antigo,
# api.queridodiario.ok.org.br, parou de completar o handshake TLS em 2026.
QUERIDO_DIARIO_API = "https://api.queridodiario.org.br"

# Endpoints
GAZETTES_URL = f"{QUERIDO_DIARIO_API}/gazettes"
CITIES_URL = f"{QUERIDO_DIARIO_API}/cities"

# Limites de paginação
DEFAULT_PAGE_SIZE = 10
MAX_PAGE_SIZE = 100

# Capitais com cobertura confirmada (IBGE codes)
CAPITAIS_COBERTAS = {
    "2408102": "Natal/RN",
    "5208707": "Goiânia/GO",
    "2927408": "Salvador/BA",
    "5002704": "Campo Grande/MS",
    "4205407": "Florianópolis/SC",
    "1721000": "Palmas/TO",
    "3304557": "Rio de Janeiro/RJ",
    "2507507": "João Pessoa/PB",
    "2211001": "Teresina/PI",
    "1400100": "Boa Vista/RR",
    "2704302": "Maceió/AL",
    "1302603": "Manaus/AM",
    "3550308": "São Paulo/SP",
    "4106902": "Curitiba/PR",
    "5300108": "Brasília/DF",
    "3106200": "Belo Horizonte/MG",
    "4314902": "Porto Alegre/RS",
    "2304400": "Fortaleza/CE",
    "2611606": "Recife/PE",
    "1501402": "Belém/PA",
}

# UFs cobertas (derivado das capitais — para filtros regionais)
UFS_COBERTAS = sorted({v.split("/")[1] for v in CAPITAIS_COBERTAS.values()})

# =============================================================================
# DOU — Diário Oficial da União (Imprensa Nacional / in.gov.br)
# =============================================================================

# Desde dez/2026 todo o www.in.gov.br (busca /consulta/-/buscar/dou, leitura
# /web/dou/-/..., leiturajornal) redireciona para a home de
# gov.br/imprensanacional, sem API. A busca textual que continua no ar é a do
# portal de pesquisa da Imprensa Nacional (pesquisa.in.gov.br), que indexa as
# PÁGINAS das edições (não os atos um a um) e devolve HTML. Issue #22.
DOU_API_BASE = "https://pesquisa.in.gov.br/imprensa"
DOU_SEARCH_URL = f"{DOU_API_BASE}/core/consulta.action"
DOU_EDICOES_URL = f"{DOU_API_BASE}/core/jornalList.action"
DOU_PAGINA_URL = f"{DOU_API_BASE}/jsp/visualiza/index.jsp"
DOU_RESULTADOS_POR_PAGINA = 10  # fixo no portal

# Códigos de "jornal" do portal por seção (copiados do formulário de pesquisa
# avançada). 515/529/530 são as seções 1/2/3 do dia; 600-677 são as edições
# extras (A, B, C...) de cada seção.
_JORNAIS_SECAO_1 = (
    "1,1000,1010,1020,515,521,522,531,535,536,523,532,600,601,602,603,612,613,614,"
    "615,616,617,618,619,620,621,622,623,624,625,626,627,628,629,630,631,632,633,701"
)
_JORNAIS_SECAO_2 = (
    "2,2000,529,525,604,605,606,607,634,635,636,637,638,639,640,641,642,643,644,645,"
    "646,647,648,649,650,651,652,653,654,655,702"
)
_JORNAIS_SECAO_3 = (
    "3,3000,3020,1040,526,530,608,609,610,611,656,657,658,659,660,661,662,663,664,"
    "665,666,667,668,669,670,671,672,673,674,675,676,677"
)
_JORNAIS_EXTRA = ",".join(
    ["1000", "1010", "1020", "2000", "3000", "3020", "701", "702"]
    + [str(c) for c in range(600, 678)]
)

DOU_SECTIONS = {
    "SECAO_1": _JORNAIS_SECAO_1,
    "SECAO_2": _JORNAIS_SECAO_2,
    "SECAO_3": _JORNAIS_SECAO_3,
    "EDICAO_EXTRA": _JORNAIS_EXTRA,
    "TODOS": ",".join([_JORNAIS_SECAO_1, _JORNAIS_SECAO_2, _JORNAIS_SECAO_3]),
}

# Período relativo → dias para trás a partir de hoje (ANO = desde 1º de janeiro).
DOU_PERIODS = {
    "DIA": 0,
    "SEMANA": 6,
    "MES": 30,
    "ANO": None,
}

# Seções com descrição (para resources)
DOU_SECTIONS_INFO = {
    "do1": "Seção 1 — Leis, decretos, medidas provisórias, resoluções",
    "do2": "Seção 2 — Atos de pessoal (nomeações, exonerações, aposentadorias)",
    "do3": "Seção 3 — Contratos, licitações, avisos, editais",
    "doe": "Edição Extra — Atos urgentes publicados fora do calendário regular",
    "dos": "Edição Suplementar — Atos complementares",
}

# Tipos de publicação comuns no DOU
DOU_TIPOS_PUBLICACAO = [
    "Decreto",
    "Lei",
    "Medida Provisória",
    "Portaria",
    "Resolução",
    "Instrução Normativa",
    "Despacho",
    "Aviso de Licitação",
    "Extrato de Contrato",
    "Extrato de Convênio",
    "Nomeação",
    "Exoneração",
    "Edital",
    "Parecer",
]
