<div align="center">

<img src="docs/assets/logo.png" alt="mcp-brasil logo" width="100">

# mcp-brasil

Servidor MCP para dados públicos brasileiros

[![PyPI](https://img.shields.io/pypi/v/mcp-brasil)](https://pypi.org/project/mcp-brasil/) [![Python](https://img.shields.io/pypi/pyversions/mcp-brasil)](https://pypi.org/project/mcp-brasil/)

</div>

O mcp-brasil liga agentes de IA (Claude, GPT, Copilot e outros clientes MCP) a APIs e bases do governo brasileiro: economia, legislativo, transparência, judiciário, eleições, meio ambiente, saúde, educação, segurança pública, compras públicas, fiscal de estados e municípios, aviação e energia.

São 69 features ligadas, com 524 tools, 126 resources e 97 prompts, mais 5 meta-tools no servidor raiz. Quatro features exigem chave de API (todas gratuitas) e 15 são datasets locais que só carregam quando ativados. As contagens saem do código com `scripts/contagens.py`.

## O que o servidor faz

- Expõe 524 tools em 69 features. A lista completa está em [Fontes de dados](#fontes-de-dados).
- Baixa datasets grandes para um DuckDB local e responde com SQL: SIAPA (cerca de 813 mil imóveis da União), TSE de 2014 a 2024 (candidatos, bens, votação, redes sociais, FEFC), preços de combustíveis da ANP, Censo Escolar e ENEM do INEP, segurança pública do ISP-RJ, fundos da CVM, aeronaves, voos, pontualidade e tarifas da ANAC. Cada dataset só é ativado se estiver em `MCP_BRASIL_DATASETS`.
- `planejar_consulta` monta um plano que combina várias APIs, por exemplo gastos de um deputado com as votações e proposições dele. Ela e `recomendar_tools` usam a API da Anthropic e precisam do extra `mcp-brasil[llm]` e de `ANTHROPIC_API_KEY`.
- `executar_lote` roda várias consultas em paralelo numa chamada só.
- Por padrão, a busca BM25 mostra ao cliente só as tools relevantes para a pergunta, em vez das 524.
- `MCP_BRASIL_FEATURES` e `MCP_BRASIL_FEATURES_DISABLED` escolhem quais features o servidor carrega. Veja [Configuração](#configuração).

## O que mudou na 0.15.0

A 0.15.0 é a primeira versão no PyPI desde a 0.14.0, de abril. A lista completa está no [CHANGELOG](CHANGELOG.md) e na [página da versão](https://github.com/Mcp-Brasil/mcp-brasil/releases/tag/v0.15.0).

Mudanças que pedem atenção:

- O Python mínimo passou a ser 3.11. O pacote é testado do 3.11 ao 3.14.
- As dependências subiram para fastmcp 4.2 ou mais novo (abaixo do 5) e mcp 2.3 ou mais novo, com suporte à revisão 2026-07-28 do protocolo MCP.
- O pacote instala o comando `mcp-brasil`, que inicia o servidor stdio. Com ele funcionam `uvx mcp-brasil` e `pipx install mcp-brasil`.
- `mj`, `sinesp`, `ibama` e `spu_geo` foram desligadas porque as fontes saíram do ar. As tools delas não são mais registradas.

Features novas desde a 0.14.0: `b3`, `noticias`, `governadores`, `bcb_olinda`, `siconfi`, `ipeadata`, `aneel`, `antt`, `opensky`, `encontracep` (com `consultar_cep_detalhado`) e os datasets `anp_precos`, `inep_censo_escolar`, `inep_enem`, `isp_rj`, `cvm_fundos`, `anac_rab`, `anac_vra`, `anac_pontualidade` e `anac_tarifas`. `ibama` e `mj` também entraram nesse período, mas estão desligadas.

Fontes corrigidas:

- `tce_ce` usa a API SIM 2.0. A antiga respondia 404 desde março. Os contratos agora trazem o contratado.
- `inpe` busca os focos de queimadas no servidor de CSV e o DETER/PRODES no WFS do TerraBrasilis.
- `transparencia` teve os endpoints de pessoa jurídica e de contrato por id corrigidos, valida CPF e CNPJ e trata respostas vazias.
- `brasilapi` usa o boletim de fechamento da PTAX em `consultar_cotacao`, e a PTAX do `bcb_olinda` voltou a responder (dava HTTP 500 em todas as tools).
- `diario_oficial` usa o host novo do Querido Diário, `api.queridodiario.org.br`, e a busca do DOU devolve o erro em vez de "nenhum resultado".
- `compras`: a busca no PCA do PNCP (`pncp_buscar_pca`) voltou a funcionar.

## Instalação

Requer Python 3.11 ou mais novo.

Para rodar sem instalar, com o [uv](https://docs.astral.sh/uv/):

```bash
uvx mcp-brasil
```

Para instalar o comando `mcp-brasil`:

```bash
pipx install mcp-brasil
```

Como dependência de um projeto:

```bash
pip install mcp-brasil
# ou
uv add mcp-brasil
```

O comando `mcp-brasil` inicia o servidor em stdio, que é o que os clientes abaixo esperam. `python -m mcp_brasil.server` faz o mesmo.

Se o `uvx` responder `Package mcp-brasil does not provide any executables`, ele está usando uma versão anterior à 0.15.0 guardada em cache. Rode `uvx mcp-brasil@latest` uma vez para atualizar.

As chaves no bloco `env` dos exemplos são opcionais. Sem elas, as features que dependem de chave não são carregadas e as outras 65 funcionam normalmente. Veja [Chaves de API](#chaves-de-api).

### Claude Desktop

Adicione ao `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "mcp-brasil": {
      "command": "uvx",
      "args": ["mcp-brasil"],
      "env": {
        "TRANSPARENCIA_API_KEY": "sua-chave-aqui",
        "DATAJUD_API_KEY": "sua-chave-aqui",
        "META_ACCESS_TOKEN": "seu-token-aqui"
      }
    }
  }
}
```

### Claude Code

```bash
claude mcp add mcp-brasil -- uvx mcp-brasil
```

Para passar chaves, use `-e`, por exemplo `claude mcp add mcp-brasil -e TRANSPARENCIA_API_KEY=sua-chave -- uvx mcp-brasil`.

### VS Code

Crie `.vscode/mcp.json` na raiz do projeto:

```json
{
  "servers": {
    "mcp-brasil": {
      "command": "uvx",
      "args": ["mcp-brasil"],
      "env": {
        "TRANSPARENCIA_API_KEY": "sua-chave-aqui",
        "DATAJUD_API_KEY": "sua-chave-aqui",
        "META_ACCESS_TOKEN": "seu-token-aqui"
      }
    }
  }
}
```

### Cursor

Crie `.cursor/mcp.json` na raiz do projeto (ou `~/.cursor/mcp.json` para todos os projetos) com o mesmo bloco do Claude Desktop, usando a chave `mcpServers`.

### Google Antigravity

Adicione o bloco do Claude Desktop ao `mcp_config.json`. O arquivo abre em **MCP Servers > Manage MCP Servers > View raw config**, ou pode ser editado direto em `~/.gemini/config/mcp_config.json` (global) ou `.agents/mcp_config.json` (workspace).

### Claude.ai (web)

Veja o guia [mcp-brasil no Claude.ai Web](docs/guide/claude-ai.md).

### HTTP (outros clientes)

```bash
python -c "from mcp_brasil.server import mcp; mcp.run(transport='http', port=8000)"
```

O servidor fica em `http://localhost:8000/mcp`. Num clone do repositório, `make serve` faz o mesmo.

## Exemplos de perguntas

Com o servidor conectado, pergunte em linguagem natural:

- Legislativo: "Quais projetos de lei sobre inteligência artificial tramitaram na Câmara em 2024? Quem foram os autores?"
- Economia: "Qual a tendência da Selic nos últimos 12 meses? Compare com o IPCA no mesmo período."
- Transparência: "Quais os 10 maiores contratos do governo federal em 2024? Quem são os fornecedores?"
- Várias fontes: "Compare os gastos per capita com saúde em São Paulo e Minas Gerais cruzando dados do TCE-SP e do IBGE."
- Judiciário: "Busque processos sobre licitação irregular no TCU. Quais foram as penalidades aplicadas?"
- Eleitoral: "Quais os maiores doadores da campanha do candidato X? Qual o total arrecadado?"

## Fontes de dados

Contagens geradas do código na 0.15.0. A coluna Status fica vazia quando a fonte responde normalmente. Os motivos de cada status estão em [Fontes desligadas e instáveis](#fontes-desligadas-e-instáveis).

### Economia e finanças

| Feature | Fonte | Tools | Status |
|---------|-------|:-----:|--------|
| `bacen` | Banco Central: Selic, IPCA, câmbio, PIB e mais de 190 séries temporais (SGS) | 9 |  |
| `bcb_olinda` | Banco Central: PTAX (câmbio oficial), expectativas Focus, taxas de juros bancárias | 8 |  |
| `bndes` | BNDES: operações de financiamento, desembolsos, instituições credenciadas | 4 |  |
| `ipeadata` | IPEADATA/Ipea: séries históricas macroeconômicas, regionais e sociais (OData) | 5 |  |

### Geografia e estatística

| Feature | Fonte | Tools | Status |
|---------|-------|:-----:|--------|
| `ibge` | IBGE: estados, municípios, nomes, agregados estatísticos | 9 |  |

### Legislativo e executivo

| Feature | Fonte | Tools | Status |
|---------|-------|:-----:|--------|
| `camara` | Câmara dos Deputados: deputados, proposições, votações, despesas | 11 |  |
| `senado` | Senado Federal: senadores, matérias, votações, comissões | 26 |  |
| `governadores` | Governadores em exercício de todos os estados e do DF (nome, partido, mandato, vice) | 4 |  |

### Transparência e fiscalização

| Feature | Fonte | Tools | Status |
|---------|-------|:-----:|--------|
| `transparencia` | Portal da Transparência: contratos, despesas, servidores, sanções, imóveis funcionais, renúncias fiscais, órgãos, COVID-19 | 54 |  |
| `tcu` | Tribunal de Contas da União: acórdãos, inidôneos, débitos, pautas | 9 |  |
| `tce_sp` | TCE-SP: despesas e receitas de 645 municípios paulistas | 3 |  |
| `tce_rj` | TCE-RJ: licitações, contratos, obras, penalidades, concessões | 7 |  |
| `tce_rs` | TCE-RS: educação, saúde, gestão fiscal (LRF) | 5 |  |
| `tce_pe` | TCE-PE: licitações, contratos, despesas, fornecedores | 5 |  |
| `tce_ce` | TCE-CE: licitações, contratos (com contratado), empenhos (SIM 2.0) | 4 |  |
| `tce_es` | TCE-ES: licitações, contratos, obras públicas | 4 |  |
| `tce_rn` | TCE-RN: jurisdicionados, licitações, contratos | 5 |  |
| `tce_pi` | TCE-PI: prefeituras, despesas, receitas | 5 |  |
| `tce_sc` | TCE-SC: municípios e unidades gestoras | 2 |  |
| `tce_to` | TCE-TO: processos, pautas de sessões | 3 |  |
| `tce_pa` | TCE-PA: Diário Oficial, sessões plenárias, jurisprudência (acórdãos, resoluções, portarias, prejulgados) e conteúdo informativo | 4 |  |
| `spu_geo` | SPU GeoPortal: terrenos de marinha, acrescidos, marginais, ilhas federais, praias, manguezais e localização de imóveis da União | 4 | desligada |
| `spu_imoveis` | Imóveis da União (Raio-X APF / Gov360): busca por órgão, UF, município, regime e agregações institucionais | 4 |  |
| `siconfi` | SICONFI/Tesouro Nacional: RREO, RGF, DCA e MSC de municípios e estados (LRF, LC 101) | 7 |  |
| `mj` | MJSP (CKAN): SINESP, INFOPEN, PROCONs/Sindec, armas, sistema prisional | 4 | desligada |

### Judiciário

| Feature | Fonte | Tools | Status |
|---------|-------|:-----:|--------|
| `datajud` | DataJud/CNJ: processos judiciais, movimentações | 12 |  |
| `jurisprudencia` | STF, STJ e TST: acórdãos, súmulas, decisões | 6 | instável ([#26](https://github.com/Mcp-Brasil/mcp-brasil/issues/26)) |

### Eleitoral

| Feature | Fonte | Tools | Status |
|---------|-------|:-----:|--------|
| `tse` | TSE: eleições, candidatos, prestação de contas | 15 |  |
| `anuncios_eleitorais` | Biblioteca de Anúncios da Meta: propaganda eleitoral na internet | 6 |  |

### Meio ambiente

| Feature | Fonte | Tools | Status |
|---------|-------|:-----:|--------|
| `inpe` | INPE: focos de queimadas, desmatamento DETER/PRODES | 4 |  |
| `ana` | ANA: estações hidrológicas, telemetria, reservatórios | 3 | instável ([#37](https://github.com/Mcp-Brasil/mcp-brasil/issues/37)) |
| `ibama` | IBAMA (CKAN): autos de infração, CTF/APP, TCFA, biomas | 4 | desligada |

### Energia e infraestrutura

| Feature | Fonte | Tools | Status |
|---------|-------|:-----:|--------|
| `aneel` | ANEEL (CKAN): SIGA, geração distribuída, tarifas, bandeiras | 4 |  |
| `antt` | ANTT (CKAN): rodovias concedidas, acidentes, cargas, passageiros | 4 |  |

### Aviação

| Feature | Fonte | Tools | Status |
|---------|-------|:-----:|--------|
| `opensky` | OpenSky Network: voos ao vivo via ADS-B (rastreamento, trajetórias) | 6 |  |

### Saúde

| Feature | Fonte | Tools | Status |
|---------|-------|:-----:|--------|
| `saude` | CNES/DataSUS: estabelecimentos, profissionais, leitos | 15 |  |
| `opendatasus` | OpenDataSUS: datasets de saúde pública | 7 | instável |
| `anvisa` | ANVISA: bulário, medicamentos, preços CMED, registros | 10 | instável |
| `denasus` | DENASUS: auditorias do SUS | 5 |  |
| `imunizacao` | SI-PNI: vacinação, calendário, cobertura vacinal, SRAG | 10 | instável |
| `bps` | BPS: preços de medicamentos e dispositivos médicos no SUS | 3 |  |
| `farmacia_popular` | Farmácia Popular: medicamentos gratuitos, farmácias credenciadas | 8 |  |
| `rename` | RENAME: medicamentos essenciais do SUS por princípio ativo | 5 |  |

### Segurança pública

| Feature | Fonte | Tools | Status |
|---------|-------|:-----:|--------|
| `atlas_violencia` | Atlas da Violência (IPEA/FBSP): homicídios, violência por gênero e raça, armas de fogo | 7 |  |
| `sinesp` | SINESP/MJSP: datasets de segurança pública, sistema penitenciário | 6 | desligada |
| `forum_seguranca` | Fórum Brasileiro de Segurança Pública: publicações, Anuário | 4 |  |

### Educação

| Feature | Fonte | Tools | Status |
|---------|-------|:-----:|--------|
| `inep` | INEP: índices educacionais (IDEB, indicadores) e pesquisas | 4 |  |
| `fnde` | FNDE: repasses, merenda escolar, PNATE, transporte | 4 |  |

### Compras públicas

| Feature | Fonte | Tools | Status |
|---------|-------|:-----:|--------|
| `compras` | PNCP e ComprasNet/SIASG: licitações, contratos, pregões, CATMAT | 29 |  |
| `transferegov` | TransfereGov: emendas parlamentares PIX | 5 |  |

### Mercado financeiro e notícias

| Feature | Fonte | Tools | Status |
|---------|-------|:-----:|--------|
| `b3` | Bolsa B3 (brapi.dev): cotações de ações, FIIs, BDRs e criptomoedas, históricos, índices | 6 |  |
| `noticias` | RSS agregado: Câmara, Senado, Agência Brasil, BCB | 4 |  |

### Dados abertos e utilidades

| Feature | Fonte | Tools | Status |
|---------|-------|:-----:|--------|
| `brasilapi` | BrasilAPI: CEP, CNPJ, DDD, bancos, câmbio, FIPE, PIX | 16 |  |
| `encontracep` | Encontra CEP: CEP com coordenadas, código IBGE, endereços do Censo 2022 e escolas e unidades de saúde próximas | 1 |  |
| `dados_gov_br` | Portal de Dados Abertos (dados.gov.br): datasets, organizações, temas, tags e reusos (exige chave) | 11 |  |
| `diario_oficial` | Querido Diário e DOU: diários oficiais de mais de 5.000 cidades e da União | 11 | instável ([#22](https://github.com/Mcp-Brasil/mcp-brasil/issues/22)) |
| `tabua_mares` | Tábua de Marés: previsão de marés para portos do litoral | 7 |  |

### Fontes desligadas e instáveis

Uma feature **desligada** está com `enabled=False` porque a fonte saiu do ar. As tools dela não são registradas e ficam fora das contagens. O código continua no repositório, e o `FEATURE_META` de cada uma diz o que fazer para religar.

- `mj` e `sinesp`: o DNS de `dados.mj.gov.br` não resolve mais.
- `ibama`: o DNS de `dadosabertos.ibama.gov.br` não resolve mais.
- `spu_geo`: o GeoServer da SPU (`geoportal-spunet.gestao.gov.br`) não aceita conexão.

Uma feature **instável** está ligada, mas a fonte responde mal ou só em parte.

- `jurisprudencia`: os três tribunais estão atrás de WAF e as buscas voltam vazias ([#26](https://github.com/Mcp-Brasil/mcp-brasil/issues/26)).
- `ana`: o Hidroweb passou a exigir token e o SAR virou HTML ([#37](https://github.com/Mcp-Brasil/mcp-brasil/issues/37)).
- `diario_oficial`: a busca do DOU está fora do ar ([#22](https://github.com/Mcp-Brasil/mcp-brasil/issues/22)). O Querido Diário funciona.
- `opendatasus`: a API CKAN foi removida, o host redireciona para `dadosabertos.saude.gov.br` e as tools avisam.
- `imunizacao`: as consultas ao CKAN do OpenDataSUS degradam com aviso.
- `anvisa`: o Cloudflare da ANVISA bloqueia até IP residencial brasileiro.

### Datasets locais

Estas features baixam CSVs e ZIPs grandes (de 100 MB a 1,6 GB) para um DuckDB local e respondem com SQL por meio de tools prontas. Só são ativadas quando listadas em `MCP_BRASIL_DATASETS`. A primeira carga leva minutos (download e ingestão); as seguintes, milissegundos.

| Feature | Fonte | Período | Tools |
|---------|-------|---------|:-----:|
| `spu_siapa` | SPU: imóveis da União (SIAPA completo, 813 mil imóveis, dominiais e de uso especial) | snapshot de 2026 | 8 |  |
| `tse_candidatos` | TSE: candidatos de todas as eleições (cerca de 4 milhões de registros) | 2014-2024 | 8 |  |
| `tse_bens` | TSE: bens declarados por candidatos, com join por `sq_candidato` | 2014-2024 | 5 |  |
| `tse_votacao` | TSE: votos por candidato, município e zona | 2014-2024 | 6 |  |
| `tse_redes_sociais` | TSE: URLs de Instagram, Facebook e Twitter dos candidatos | 2018-2024 | 4 |  |
| `tse_fefc` | TSE: Fundo Especial de Financiamento de Campanha (distribuição por partido e gênero) | 2020, 2024 | 4 |  |
| `anp_precos` | ANP: preços semanais de combustíveis nos postos (gasolina, etanol, diesel, GNV, GLP) | 2024 inteiro | 7 |  |
| `inep_censo_escolar` | INEP: Censo Escolar da Educação Básica (cerca de 180 mil escolas, infraestrutura, matrículas) | 2023 | 7 |  |
| `inep_enem` | INEP: microdados do ENEM (cerca de 3,9 milhões de inscritos, notas, perfil socioeconômico) | 2023 | 6 |  |
| `isp_rj` | ISP-RJ: estatísticas criminais mensais por CISP do Rio de Janeiro | 1991 até hoje | 6 |  |
| `anac_rab` | ANAC: Registro Aeronáutico Brasileiro (cerca de 75 mil aeronaves civis) | snapshot semanal | 6 |  |
| `anac_vra` | ANAC: Voos Regulares Ativos (pontualidade, atrasos, origem e destino) | 2024 | 6 |  |
| `anac_pontualidade` | ANAC: percentual de atrasos (acima de 30 e de 60 min) e cancelamentos por empresa e rota (Res. 218) | mensal | 5 |  |
| `anac_tarifas` | ANAC: microdados de tarifas aéreas (cerca de 4,3 milhões de bilhetes por ano) | anual | 6 |  |
| `cvm_fundos` | CVM: cadastro de fundos de investimento (cerca de 40 mil fundos, PL, taxa de administração, gestor) | snapshot diário | 6 |  |

Para ativar, liste os datasets no `.env`:

```bash
MCP_BRASIL_DATASETS=tse_candidatos,tse_bens,tse_votacao
```

O [guia de datasets locais](docs/guide/datasets.md) explica o uso.

### Agentes

| Feature | Fonte | Tools | Status |
|---------|-------|:-----:|--------|
| `redator` | Redação oficial: ofício, despacho, portaria, parecer, nota técnica | 5 |  |

### Meta-tools

O servidor raiz expõe mais 5 tools: `listar_features`, `recomendar_tools`, `planejar_consulta`, `executar_lote` e `listar_datasets_disponiveis`.

## Chaves de API

Quatro features só são carregadas quando a chave está definida. A do brapi.dev é opcional: sem ela, a feature `b3` funciona com menos recursos. As outras 65 features não usam chave.

| API | Variável | Sem a chave | Como obter |
|-----|----------|-------------|------------|
| Portal da Transparência | `TRANSPARENCIA_API_KEY` | `transparencia` não carrega | [Cadastro gratuito](https://portaldatransparencia.gov.br/api-de-dados/cadastrar-email) |
| DataJud/CNJ | `DATAJUD_API_KEY` | `datajud` não carrega | [Cadastro gratuito](https://datajud-wiki.cnj.jus.br/api-publica/acesso) |
| Anúncios Eleitorais (Meta) | `META_ACCESS_TOKEN` | `anuncios_eleitorais` não carrega | [Meta Ad Library API](https://www.facebook.com/ads/library/api/) |
| Dados Abertos (dados.gov.br) | `DADOS_GOV_BR_API_KEY` | `dados_gov_br` não carrega | Token gerado no [portal dados.gov.br](https://dados.gov.br) com login Gov.br |
| brapi.dev (B3) | `BRAPI_TOKEN` | `b3` carrega, sem índices e sem consulta de várias ações | [Token gratuito](https://brapi.dev/dashboard) |

Defina as chaves como variáveis de ambiente ou num arquivo `.env`:

```bash
TRANSPARENCIA_API_KEY=sua-chave
DATAJUD_API_KEY=sua-chave
META_ACCESS_TOKEN=seu-token
DADOS_GOV_BR_API_KEY=sua-chave
BRAPI_TOKEN=seu-token
```

## Configuração

| Variável | Padrão | Descrição |
|----------|--------|-----------|
| `TRANSPARENCIA_API_KEY` | | Chave do Portal da Transparência |
| `DATAJUD_API_KEY` | | Chave do DataJud/CNJ |
| `META_ACCESS_TOKEN` | | Token da [Meta Ad Library API](https://www.facebook.com/ads/library/api/) |
| `DADOS_GOV_BR_API_KEY` | | Chave do Portal de Dados Abertos (dados.gov.br) |
| `BRAPI_TOKEN` | | Token do brapi.dev (B3) |
| `ANTHROPIC_API_KEY` | | Usada por `recomendar_tools` e `planejar_consulta` (com o extra `[llm]`) |
| `MCP_BRASIL_DOTENV` | `./.env` | Caminho do arquivo `.env` |
| `MCP_BRASIL_FEATURES` | | Lista CSV das features a expor. Vazia, expõe todas. Ex.: `ibge,brasilapi,bacen` |
| `MCP_BRASIL_FEATURES_DISABLED` | | Lista CSV das features a não registrar. Tem precedência sobre `MCP_BRASIL_FEATURES` |
| `MCP_BRASIL_TOOL_SEARCH` | `bm25` | Modo de descoberta de tools: `bm25`, `code_mode` ou `none` |
| `MCP_BRASIL_HTTP_TIMEOUT` | `30.0` | Timeout HTTP em segundos |
| `MCP_BRASIL_HTTP_MAX_RETRIES` | `3` | Máximo de novas tentativas HTTP |
| `MCP_BRASIL_DATASETS` | | Lista CSV dos datasets locais a ativar. Ex.: `tse_candidatos,tse_bens` |
| `MCP_BRASIL_DATASET_CACHE_DIR` | `~/.cache/mcp-brasil` | Diretório do cache DuckDB |
| `MCP_BRASIL_DATASET_REFRESH` | `auto` | `auto` (pelo TTL), `never` (só cache) ou `force` (sempre baixa) |
| `MCP_BRASIL_DATASET_TIMEOUT` | `600` | Timeout em segundos do download de datasets grandes |
| `MCP_BRASIL_DATASET_MAX_CACHE_GB` | `20` | Limite do cache total em GB |
| `MCP_BRASIL_LGPD_ALLOW_PII` | | Lista CSV dos datasets com dados pessoais liberados. Ex.: `tse_candidatos` |

Para carregar só algumas features, ou tirar algumas, use as listas no `.env`:

```bash
# Só estas três
MCP_BRASIL_FEATURES=ibge,bacen,brasilapi

# Todas, menos estas
MCP_BRASIL_FEATURES_DISABLED=opensky,tabua_mares
```

Uma feature que está nas duas listas fica de fora. As meta-tools do servidor raiz aparecem sempre.

A [referência de configuração](docs/reference/configuration.md) detalha os modos de busca de tools, o retry e o rate limiting.

## Documentação

| Página | Conteúdo |
|--------|----------|
| [Início rápido](docs/guide/quickstart.md) | Instalação e configuração |
| [Claude.ai Web](docs/guide/claude-ai.md) | Uso no Claude.ai pelo navegador |
| [Arquitetura](docs/concepts/architecture.md) | Como o projeto funciona por dentro |
| [Catálogo de features](docs/reference/features.md) | Todas as features e tools |
| [Datasets locais (DuckDB)](docs/guide/datasets.md) | SIAPA, TSE 2014-2024 e outros datasets via SQL local |
| [Smart tools](docs/reference/smart-tools.md) | Meta-tools: planejador, lote, descoberta |
| [Adicionando features](docs/guide/adding-features.md) | Como contribuir com novas APIs |
| [Configuração](docs/reference/configuration.md) | Variáveis de ambiente e opções |
| [Meta Ad Library API](docs/reference/meta-ad-library-api.md) | Referência da API de anúncios eleitorais da Meta |
| [Code mode](docs/reference/code-mode.md) | Descoberta programática e sandbox Python (experimental) |
| [Desenvolvimento](docs/guide/development.md) | Ambiente de desenvolvimento, testes, lint, CI |
| [CHANGELOG](CHANGELOG.md) | Mudanças de cada versão |
| [Releases](https://github.com/Mcp-Brasil/mcp-brasil/releases) | Versões publicadas |

## Desenvolvimento

```bash
git clone https://github.com/Mcp-Brasil/mcp-brasil.git
cd mcp-brasil
make dev                  # Instala as dependências (produção e dev)
make test                 # Roda todos os testes
make test-feature F=ibge  # Testes de uma feature
make lint                 # Lint e checagem de formato
make fix                  # Corrige lint e formato
make types                # mypy strict
make ci                   # lint, types e test
make run                  # Servidor stdio
make serve                # Servidor HTTP na porta 8000
make inspect              # Lista as features ativas e as puladas
```

Para recontar features, tools, resources e prompts depois de mudar o código:

```bash
uv run python scripts/contagens.py
```

## Arquitetura

O código é organizado por feature, e cada feature é uma pasta independente. O registry do servidor raiz encontra as features sozinho; não há lista para manter à mão.

```
src/mcp_brasil/
├── server.py              # Servidor raiz com o auto-registry (não se edita à mão)
├── _shared/               # Utilitários compartilhados
│   └── datasets/          # Infraestrutura do DuckDB local
├── data/                  # 57 features de consulta a APIs (4 desligadas)
│   ├── ibge/
│   │   ├── __init__.py    # FEATURE_META
│   │   ├── server.py      # Instância FastMCP
│   │   ├── tools.py       # Lógica das tools
│   │   ├── client.py      # Cliente HTTP async
│   │   ├── schemas.py     # Modelos Pydantic
│   │   └── constants.py   # URLs, códigos
│   ├── bacen/
│   └── ...
├── datasets/              # 15 features com cache local DuckDB (ativadas por env)
│   ├── spu_siapa/         # SIAPA, 813 mil imóveis
│   ├── tse_candidatos/    # Candidatos do TSE, 2014-2024
│   └── ...
└── agentes/               # 1 feature de agente
    └── redator/
```

Há três tipos de feature:

- **`data/`**: consulta a API. Cliente HTTP async (httpx), resposta validada com Pydantic v2 e formatada pela tool, com rate limiting e backoff.
- **`datasets/`**: DuckDB local. Baixa CSVs e ZIPs grandes e responde com SQL. Só carrega com `MCP_BRASIL_DATASETS`, e o cache fica em `~/.cache/mcp-brasil/`.
- **`agentes/`**: tools, prompts e resources que juntos conduzem uma tarefa maior, como a redação oficial.

Para adicionar uma feature, crie o diretório seguindo essa convenção e o registry a encontra.

## Contribuindo

O [CONTRIBUTING.md](CONTRIBUTING.md) tem o guia completo. Em resumo:

1. Faça um fork do repositório.
2. Crie a feature em `src/mcp_brasil/data/{feature}/` ou `src/mcp_brasil/agentes/{feature}/`.
3. Exporte `FEATURE_META` no `__init__.py` e `mcp: FastMCP` no `server.py`.
4. Adicione testes em `tests/data/{feature}/`.
5. Rode `make ci` e abra um PR.

## Aviso legal

Muitas APIs do governo têm documentação incompleta ou inconsistente. Alguns endpoints podem devolver resultados inesperados ou aceitar só parte dos parâmetros. Se encontrar algo quebrado ou que possa melhorar, abra uma issue ou envie um PR.

Os dados vêm das APIs oficiais e o servidor não os gera, altera nem interpreta. Os modelos de IA que usam o servidor, porém, podem inventar, distorcer ou interpretar mal as respostas. **Confira na fonte oficial antes de usar em reportagem, processo judicial, saúde ou decisão.**

### Não oficialidade

O mcp-brasil é um projeto independente. Não é serviço, programa ou parceria do Governo Federal, de ministérios, agências, tribunais ou de nenhuma das instituições cujos dados acessa. Também não tem endosso da Anthropic, da OpenAI, do GitHub nem dos fornecedores dos modelos de IA que o usam. "Brasil" no nome se refere ao assunto (dados públicos brasileiros), não a vínculo institucional.

### Conformidade legal

Antes de operar o servidor, principalmente em uso comercial, com volume alto, em período eleitoral ou com dados sensíveis (saúde, judicial, eleitoral), leia:

- [SOURCES.md](SOURCES.md): licença e aviso de cada fonte
- [ACCEPTABLE_USE.md](ACCEPTABLE_USE.md): Política de Uso Aceitável (vedações com base na LGPD art. 11 §4, na Lei 9.504/97, na Res. CNJ 446/2022 e outras)
- [NOTICE](NOTICE): escopo da licença MIT e atribuições

## Licença

- Código deste repositório: [MIT](LICENSE)
- Dados retornados pelas APIs: licenças variadas, listadas em [SOURCES.md](SOURCES.md)
- Uso do servidor: sujeito à [Política de Uso Aceitável](ACCEPTABLE_USE.md)
- Atribuições e avisos: [NOTICE](NOTICE)

## Star history

<a href="https://www.star-history.com/?repos=Mcp-Brasil%2Fmcp-brasil&type=date&legend=top-left">
 <picture>
   <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/chart?repos=Mcp-Brasil/mcp-brasil&type=date&theme=dark&legend=top-left" />
   <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/chart?repos=Mcp-Brasil/mcp-brasil&type=date&legend=top-left" />
   <img alt="Star History Chart" src="https://api.star-history.com/chart?repos=Mcp-Brasil/mcp-brasil&type=date&legend=top-left" />
 </picture>
</a>

---

Projeto independente. O mcp-brasil não é serviço oficial do governo brasileiro nem de nenhuma das instituições cujos dados acessa. A licença MIT cobre só o código. Cada fonte de dados tem a sua licença, listada em [SOURCES.md](SOURCES.md), e o uso do servidor segue a [Política de Uso Aceitável](ACCEPTABLE_USE.md). Leia os dois antes de uso comercial, jornalístico ou para tomar decisões.
