"""Constants for the Jurisprudência feature (STF, STJ, TST)."""

# === STF — Supremo Tribunal Federal ===
# O portal (jurisprudencia.stf.jus.br) é um front Angular que consulta um
# Elasticsearch via POST em /api/search/search. A rota antiga
# GET /api/search/pesquisar responde 404 desde 2026.
STF_API_BASE = "https://jurisprudencia.stf.jus.br/api/search/search"
STF_PORTAL_URL = "https://jurisprudencia.stf.jus.br/pages/search"

# Campos pesquisados por base (com peso). Mesma ideia do portal com
# "pesquisa_inteiro_teor=false": ementa, indexação e decisão, sem o inteiro teor.
STF_CAMPOS_ACORDAOS = [
    "titulo^3",
    "ementa_texto^2",
    "documental_indexacao_texto",
    "acordao_ata",
    "documental_tese_texto",
    "documental_tese_tema_texto",
]
STF_CAMPOS_SUMULAS = ["titulo^2", "sumula_texto^2", "documental_indexacao_texto"]
STF_CAMPOS_INFORMATIVOS = [
    "titulo_noticia^3",
    "resumo_noticia^2",
    "materia_noticia^2",
    "conteudo_noticia",
    "titulo",
]
STF_CAMPOS_REPERCUSSAO = ["documental_tese_tema_texto^2", "documental_tese_texto", "titulo"]

# === STJ — Superior Tribunal de Justiça ===
# O SCON (scon.stj.jus.br) fica atrás de um desafio do Cloudflare
# (HTTP 403 com "cf-mitigated: challenge") para qualquer cliente que não
# execute JavaScript. A fonte usada é o Portal de Dados Abertos do STJ (CKAN):
# os "Espelhos de acórdãos" de cada órgão julgador saem em um JSON por mês
# (``AAAAMMDD.json``, desde 2022-05), com ementa, decisão, relator e classe.
# Licença CC-BY. Não há busca no servidor: a tool baixa os arquivos mais
# recentes e filtra localmente.
STJ_DADOS_ABERTOS_URL = "https://dadosabertos.web.stj.jus.br"
STJ_CKAN_PACKAGE_SHOW = f"{STJ_DADOS_ABERTOS_URL}/api/3/action/package_show"
STJ_SCON_URL = "https://scon.stj.jus.br/SCON/"
STJ_PROCESSO_URL = (
    "https://processo.stj.jus.br/processo/pesquisa/"
    "?tipoPesquisa=tipoPesquisaNumeroRegistro&termo={registro}"
)

# Órgão julgador → dataset CKAN ("espelhos-de-acordaos-<slug>").
STJ_ORGAOS: dict[str, str] = {
    "corte-especial": "Corte Especial",
    "primeira-secao": "Primeira Seção",
    "segunda-secao": "Segunda Seção",
    "terceira-secao": "Terceira Seção",
    "primeira-turma": "Primeira Turma",
    "segunda-turma": "Segunda Turma",
    "terceira-turma": "Terceira Turma",
    "quarta-turma": "Quarta Turma",
    "quinta-turma": "Quinta Turma",
    "sexta-turma": "Sexta Turma",
}
STJ_DATASET_PREFIXO = "espelhos-de-acordaos-"

# Janela de busca em meses (arquivos mensais por órgão). Cada mês dos 10
# órgãos soma ~60 MB de JSON (~11 MB com gzip).
STJ_MESES_PADRAO = 1
STJ_MESES_MAX = 6
STJ_TIMEOUT = 60.0
# Os arquivos mensais não mudam depois de publicados; a lista de arquivos de
# cada órgão muda uma vez por mês.
STJ_CACHE_ARQUIVOS_MAX = 30
STJ_CACHE_LISTA_TTL = 6 * 3600.0

STJ_FONTE_FALHOU = (
    "Portal de Dados Abertos do STJ (dadosabertos.web.stj.jus.br) indisponível: {erro}. "
    "Isso é falha da fonte, não ausência de resultados."
)

# === TST — Tribunal Superior do Trabalho ===
# Backend do portal jurisprudencia.tst.jus.br. A busca é
# POST /rest/pesquisa-textual/{inicio}/{quantidade} com corpo JSON.
# A rota antiga GET /rest/documentos responde 404.
TST_API_BASE = "https://jurisprudencia-backend.tst.jus.br/rest/pesquisa-textual"
TST_PORTAL_URL = "https://jurisprudencia.tst.jus.br/"
TST_CONSULTA_PROCESSO_URL = (
    "https://consultaprocessual.tst.jus.br/consultaProcessual/consultaTstNumUnica.do"
)

# Timeout das buscas (s). Os tribunais respondem em 1-2 s; um valor curto
# evita segurar a chamada por minutos quando o host trava (já aconteceu no STF).
JURIS_TIMEOUT = 20.0
JURIS_MAX_RETRIES = 1

# Tamanhos padrão
DEFAULT_PAGE_SIZE = 10
MAX_PAGE_SIZE = 50

# Operadores de busca disponíveis por tribunal
OPERADORES_BUSCA: dict[str, dict[str, str]] = {
    "stf": {
        "E": "Operador AND (ambos os termos)",
        "OU": "Operador OR (qualquer termo)",
        "NÃO": "Operador NOT (excluir termo)",
        "~": "Busca fuzzy (variações de escrita)",
        "$": "Curinga (múltiplos caracteres)",
        "?": "Curinga (um caractere)",
        '""': "Expressão exata",
    },
    "stj": {
        '""': "Expressão exata (trecho entre aspas)",
        "termos soltos": "Todos os termos precisam aparecer (AND), sem diferenciar acento",
        "-termo": "Exclui acórdãos que tenham o termo",
    },
    "tst": {
        '""': "Expressão exata (a consulta inteira entre aspas)",
        "termos soltos": "Todos os termos precisam aparecer (AND)",
    },
}

# Informações sobre os tribunais
TRIBUNAIS_SUPERIORES: dict[str, dict[str, str]] = {
    "stf": {
        "nome": "Supremo Tribunal Federal",
        "competencia": "Guarda da Constituição Federal. Julga questões constitucionais.",
        "tipos_decisao": "Acórdãos, Súmulas Vinculantes, Repercussão Geral",
        "site": "https://portal.stf.jus.br",
        "disponivel": "sim",
    },
    "stj": {
        "nome": "Superior Tribunal de Justiça",
        "competencia": "Uniformização da legislação infraconstitucional federal.",
        "tipos_decisao": "Acórdãos, Súmulas, Informativos",
        "site": "https://www.stj.jus.br",
        "disponivel": "sim (espelhos de acórdãos do Portal de Dados Abertos do STJ)",
    },
    "tst": {
        "nome": "Tribunal Superior do Trabalho",
        "competencia": "Uniformização da jurisprudência trabalhista.",
        "tipos_decisao": "Acórdãos, Súmulas, Orientações Jurisprudenciais",
        "site": "https://www.tst.jus.br",
        "disponivel": "sim",
    },
}
