# Changelog

Todas as mudanças notáveis do mcp-brasil estão documentadas neste arquivo.

## [0.16.0] - 2026-12-21

Eleições de 2026 no TSE e busca no STJ de volta.

### Features

- **tse:** eleições gerais de 2026 no CDN de resultados (presidente 6257/6258; governador, senador e deputados 6259/6260). `resultado_nacional`, `resultado_por_estado`, `mapa_resultado_estados`, `apuracao_status`, `resultado_por_municipio` e `listar_municipios_eleitorais` aceitam `ano=2026`. A partir de 2026 o resultado por UF e nacional sai em `dados/<uf>/...-u.json` (o CDN não publica mais `dados-simplificados/...-r.json`); vice e coligação passam a vir preenchidos nesse formato
- **tse:** eleição ainda não publicada (ex.: 2028) responde "ainda não publicados pelo TSE"; cargo sem 2º turno (deputados, senador) ou fora da eleição do ano diz o motivo em vez de só "não mapeada". HTTP 403 do DivulgaCandContas vira erro que diz que é bloqueio da fonte
- **tse_candidatos, tse_bens, tse_votacao, tse_redes_sociais:** arquivos de 2026 do portal de dados abertos do TSE (mesmo schema de 2024). **tse_fefc:** 2022 e 2026, que o TSE passou a publicar
- **jurisprudencia:** `buscar_jurisprudencia_stj` volta, agora sobre os espelhos de acórdãos do Portal de Dados Abertos do STJ (`dadosabertos.web.stj.jus.br`, CKAN, licença CC-BY, sem cadastro). Mantém `query`, `pagina` e `tamanho` e ganha `orgao` (ex.: "Terceira Turma") e `meses` (1 a 6, padrão 1). A fonte publica um JSON por mês e por órgão julgador e não tem busca no servidor: a tool baixa os meses mais recentes, guarda em cache e filtra localmente (todos os termos, "frase exata", `-termo`, sem diferenciar acento). Falha da fonte é erro; falha de só alguns órgãos vira aviso na resposta. `buscar_informativos(tribunal="stj")` pesquisa a mesma base. O total passa de 521 para 522 tools (#26)

## [0.15.2] - 2026-12-21

Falha da fonte deixa de parecer resultado vazio em mais quatro features.

### Bug Fixes

- **falha de fonte vira erro (continuação do #62, #74):** `dados_gov_br`, `saude`, `transparencia` e `senado` deixam de responder "nenhum resultado" quando a API de origem falha (erro HTTP, timeout, bloqueio 403, resposta não JSON ou em formato inesperado). A mensagem diz qual fonte falhou, o que aconteceu e se vale tentar de novo; resultado realmente vazio continua como "nenhum resultado". Helpers `source_failure`, `unexpected_response` e `retry_hint` em `_shared/http_client.py`
- **dados_gov_br:** as 12 funções do client engoliam qualquer erro, inclusive a falta de `DADOS_GOV_BR_API_KEY`, e devolviam lista vazia ou "não encontrado". Agora a falha vira erro da tool; "não encontrado" só com HTTP 404 ou corpo vazio
- **transparencia:** `buscar_sancoes` dizia "nenhuma sanção" quando CEIS, CNEP, CEPIM ou CEAF falhavam, ou quando faltava a chave. Agora avisa quais bases não foram consultadas e dá erro se nenhuma respondeu. Resposta 200 em formato inesperado deixa de virar lista vazia em todas as listagens, e as falhas sem status HTTP conhecido dizem que são falha da fonte
- **saude:** CNES/DataSUS, InfoDengue e InfoGripe dizem qual fonte falhou e por quê, no lugar da mensagem genérica. Objeto sem lista, resposta do InfoDengue que não é lista e arquivo do InfoGripe que não é o CSV esperado viram erro. `resumo_rede_municipal` e `comparar_municipios` mostram "indisponível" em vez de 0 quando uma consulta falha, e `resumo_rede_municipal` deixa de dizer "API indisponível" para município realmente sem dados
- **senado:** erros nomeiam a API do Senado, e resposta sem o envelope esperado (ou um objeto de erro no lugar da lista) vira erro em vez de lista vazia ou de uma linha em branco. `obter_senador`, `obter_materia` e `obter_comissao` tratam HTTP 404 como "não encontrado"

## [0.15.1] - 2026-12-20

Correções de fontes que voltavam vazias ou quebradas e o README novo.

### ⚠️ Mudanças que exigem atenção

- **Tools removidas** porque o endpoint de origem deixou de existir: `jurisprudencia_buscar_jurisprudencia_stj` (o SCON do STJ fica atrás de desafio do Cloudflare e o tribunal não tem API pública de busca), `diario_oficial_dou_ler_publicacao` (o portal de pesquisa do DOU devolve a página do jornal, não a matéria) e `compras_pncp_consultar_fornecedor` (`/v1/fornecedores` não existe na API do PNCP; use `compras_dadosabertos_consultar_fornecedor`). O total passa de 524 para 521 tools (#71).

### Bug Fixes

- **jurisprudencia:** STF e TST nas APIs que os portais usam hoje (`jurisprudencia.stf.jus.br/api/search` e `jurisprudencia-backend.tst.jus.br`); antes as buscas davam 404 e voltavam vazias. Súmulas, repercussão geral e informativos do STF voltam a funcionar (#26, #71)
- **diario_oficial:** busca do DOU no portal de pesquisa da Imprensa Nacional (`pesquisa.in.gov.br`), com paginação, filtro por seção e edições do dia; o endpoint antigo dava 404 (#22, #71)
- **ibge:** `buscar_cnae` aceita código de qualquer nível (divisão, grupo, classe, subclasse), com ou sem pontuação; antes falhava com `'list' object has no attribute 'get'` (#61, #71)
- **compras:** PNCP no formato atual da API: fornecedor dos contratos, órgão e situação das atas, local das contratações, detalhe de contratação na rota nova (a antiga responde 301) e resposta 204 tratada como lista vazia. O filtro `texto` examina 50 registros por página e diz quantos examinou do total (#23, #71)
- **falha de fonte vira erro:** `jurisprudencia`, `tse`, `diario_oficial` (Querido Diário e DOU) e `compras` (PNCP) deixam de responder "nenhum resultado" quando a API de origem falha; a mensagem diz que é falha da fonte. `HttpClientError` passa a carregar o status HTTP (#62, #71)

### Documentação

- README reescrito em texto direto, com chaves e configuração completas, coluna de status por feature e contagens geradas do código por `scripts/contagens.py`; sai o gráfico de star history (#70)
- Docs trocam o `fastmcp run`, quebrado no fastmcp 4, pelo `mcp.run` em HTTP (#70)

## [0.15.0] - 2026-12-19

Primeira versão publicada desde abril. Junta as features criadas logo depois da v0.14.0 (que nunca chegaram ao PyPI, como o `b3`, #38), as correções de agosto, a leva de PRs da comunidade de dezembro e a manutenção do #68.

### ⚠️ Mudanças que exigem atenção

- **Python 3.11 ou mais novo.** O 3.10 chegou ao fim de vida em out/2026; o pacote agora testa e declara 3.11 a 3.14 (#68).
- **fastmcp ≥ 4.2,<5 e mcp ≥ 2.3.** Suporte à revisão 2026-07-28 do protocolo MCP (`server/discover`, #40). O lockfile saiu de fastmcp 3.2.3 / mcp 1.26.0 para fastmcp 4.2.10 / mcp 2.4.0 e zerou as 74 vulnerabilidades conhecidas das dependências de produção (#68).
- **Features desligadas** (`enabled=False`) porque a fonte saiu do ar: `mj`, `sinesp` (DNS de `dados.mj.gov.br` morto), `ibama` (DNS de `dadosabertos.ibama.gov.br` morto) e `spu_geo` (GeoServer da SPU sem conexão). As tools delas deixam de ser registradas (#68).

### Features

- **b3:** cotações de ações, FIIs, BDRs e cripto via brapi.dev, com token opcional
- **noticias:** agregador RSS (Câmara, Senado, Agência Brasil, BCB)
- **governadores:** governadores em exercício (nome, partido, mandato, vice)
- **bcb_olinda:** PTAX e Expectativas Focus via OData
- **siconfi:** finanças subnacionais (RREO, RGF, DCA)
- **ipeadata, aneel, ibama, antt, mj:** novas fontes via OData e CKAN
- **opensky:** voos ao vivo via ADS-B
- **datasets:** ANP preços de combustíveis, INEP Censo Escolar e ENEM, ISP-RJ, CVM fundos, ANAC (RAB, VRA, pontualidade e tarifas); o loader passa a aceitar Parquet e XLSX
- **deploy:** warmup de datasets no entrypoint e `scripts/warmup_datasets.py`
- **encontracep:** tool `consultar_cep_detalhado`, com coordenadas, código IBGE, endereços do Censo 2022 e escolas e unidades de saúde próximas (#64, @pauloribeirobr)
- **registry:** selecionar features por variável de ambiente (`MCP_BRASIL_FEATURES` e `MCP_BRASIL_FEATURES_DISABLED`) (#46, @dasgltd)
- **pacote:** comando `mcp-brasil` (`uvx mcp-brasil`), marcador `py.typed` e links do projeto na página do PyPI (#68)
- **ci:** canary semanal de saúde das fontes de dados, com issue automática (#33, @jxnxts); endpoints reais para `tce_ce`, `camara` e `b3` (#49, @LucasLeao18); nuvem e região do runner no relatório, redirect para outro host e resposta não-JSON tratados como falha, e endpoints reais para a PTAX e o OpenDataSUS (#68)

### Bug Fixes

- **tce_ce:** migrar para a API SIM 2.0 (a antiga respondia 404 em tudo desde março) e trazer o contratado nos contratos (#56, @LucasAbreu01)
- **inpe:** migrar os focos de queimadas para o servidor de CSV e o DETER/PRODES para o WFS do TerraBrasilis (#66, @vstiago)
- **transparencia:** corrigir os endpoints de pessoa jurídica e de contrato por id, validar CPF/CNPJ e tratar respostas vazias (#65, @vstiago)
- **diario_oficial:** propagar falhas da busca do DOU em vez de devolver "nenhum resultado" (#47, @LucasLeao18); Querido Diário no host novo `api.queridodiario.org.br` (#68)
- **brasilapi:** usar o boletim de fechamento da PTAX em `consultar_cotacao` (#57, @leopranzl)
- **bcb_olinda:** a PTAX respondia HTTP 500 em todas as tools porque `params={}` apagava a query string (#68)
- **compras:** `pncp_buscar_pca` com barra final na URL (`/v1/pca` devolvia 403) (#68)
- **tcu:** aceitar `null` nos campos de texto das certidões (#45, @dasgltd)
- **server:** tolerar `arguments`/`consultas` enviados como string JSON (#19, @Rodrigorm33)
- **cache:** preservar resultados `None` no `ttl_cache` (#20, @joaoclaudio82)
- **batch:** tolerar `args` aninhado como string JSON no `executar_lote` (#29, @jxnxts)
- **server:** anunciar a versão do pacote no `serverInfo`, não a do FastMCP (#30, @jxnxts)
- **tabua_mares:** migrar para tabuamare.api.br e corrigir o tipo de `id` (#31, @jxnxts)
- **foundry:** remover o fallback `DEFAULT_ENDPOINT` em `test` e `delete` (#42, @Anai-Guo)
- **siconfi:** aceitar campos nulos no schema de Ente
- **ipeadata:** ordenar séries no cliente (o OData ignora `$orderby`)
- **anac_rab:** extrair a UF corretamente do campo de operadores
- **tse_redes_sociais:** remover o fallback morto de `ANO_ELEICAO`
- **datasets/loader:** limitar a memória do DuckDB, gravar em tmpfs e isolar o warmup por subprocesso

### Miscellaneous

- **startup:** dotenv restrito ao cwd e banner desligado no stdio (#32, @jxnxts)
- **legal:** NOTICE, SOURCES.md e ACCEPTABLE_USE.md; repositório movido para Mcp-Brasil/mcp-brasil

### CI/CD

- Remover o deploy Azure do release (#50, @jxnxts) e os workflows Azure desativados (#68)
- Job `ci (latest deps)`, que testa sem o lock, com as versões mais novas que os pisos permitem (#68)

### Documentation

- README com contagens conferidas contra o código (69 features ligadas, 524 tools), fontes desligadas e instáveis marcadas (#68)
- Seção Google Antigravity no README (#17, @vyolla)

## [0.14.0] - 2026-04-24

### Bug Fixes

- **spu_siapa:** Accent-insensitive filters + real categorical values + valores_distintos tool

### Documentation

- **datasets:** Add SIAPA smoke-test report (20 real queries)
- Refresh counters + add datasets guide

### Features

- **datasets:** ADR-004 local DuckDB cache infrastructure + spu_siapa
- **tse_candidatos, tse_bens:** Electoral datasets via DuckDB + cross-DB joins
- **tse:** Multi-year TSE datasets (2014-2024) + redes sociais + FEFC

## [0.13.0] - 2026-04-24

### Documentation

- Add tce_pa to README, update counters to 42 features / 367 tools
- **spu:** Add live smoke-test report for new SPU tools

### Features

- **tce_pa:** Add Diário Oficial publications feature
- **tce_pa:** Add sessões plenárias, jurisprudência and pesquisa integrada
- **spu_geo:** Add GeoPortal SPU integration via WMS GetFeatureInfo
- **spu_imoveis:** Add Raio-X APF patrimônio-da-união integration
- **pncp:** Add alienacoes_imoveis_spu prompt for SPU leilões

## [0.12.1] - 2026-04-14

### Bug Fixes

- **denasus:** Update scraper for new gov.br page structure

## [0.12.0] - 2026-04-14

### Bug Fixes

- **deps:** Upgrade fastmcp to 3.2.3 for oauth-protected-resource endpoint
- **docker:** Allow logo.png through dockerignore

### Documentation

- **foundry:** Rewrite Teams guide with full setup from scratch
- **guide:** Add Claude.ai web connector guide

### Features

- **server:** Add logo to consent page and MCP server metadata
- **foundry:** Add agent setup script and Teams deployment guide
- **auth:** Add multi mode for OAuth + static token simultaneously
- **dados_gov_br:** Replace dados_abertos with expanded dados.gov.br integration
- **educação:** Add inep and fnde education features
- **saude:** Add epidemiology tools (InfoDengue, InfoGripe, SINAN, DATASUS catalog)

## [0.11.0] - 2026-04-10

### Documentation

- Update tool counts to 363 and expand transparencia catalog

### Refactoring

- **auth:** Introduce configurable auth strategy (none|static|oauth)

## [0.10.0] - 2026-04-09

### Features

- **transparencia:** Port missing endpoints and fix API parsers

## [0.9.0] - 2026-04-03

### Bug Fixes

- **farmacia_popular:** Handle CNES API envelope and address fields

### Features

- **camara:** Support id_deputado_autor in buscar_proposicao (#4)
- **datajud:** Add MPU tools for medidas protetivas de urgência

## [0.8.0] - 2026-03-29

### Documentation

- Update README and features catalog with 41 features and 326 tools

### Features

- **server:** Add optional Bearer token auth and health check endpoint
- **docker:** Add Dockerfile and docker-compose for HTTP deployment

### Refactoring

- **prompts:** Update prompt templates for citizen-focused queries

## [0.7.3] - 2026-03-29

### Documentation

- Update .env.example with META_ACCESS_TOKEN and current version
- Update features catalog and README with 41 features and 326 tools
- Remove showcase test file

### Miscellaneous

- Move showcase files to tests/

## [0.7.2] - 2026-03-28

### Documentation

- Add showcase with 51 real API tests (92.2% success rate)

## [0.7.1] - 2026-03-28

### Bug Fixes

- **saude:** Handle unexpected API response types from DataSUS
- Handle broken API endpoints across 6 features
- Handle broken API endpoints across 3 features

### Documentation

- **anuncios_eleitorais:** Add Meta Ad Library API reference
- Add Code Mode reference and update smart-tools docs

### Features

- **seguranca:** Add atlas_violencia and sinesp features
- **atlas_violencia:** Add IPEA violence statistics feature with 7 tools
- **sinesp:** Add MJSP CKAN portal feature with 6 tools

## [0.7.0] - 2026-03-28

### Bug Fixes

- **compras:** Handle nested API format and list responses in contratosgovbr
- **tcu:** Handle None sumario in mypy strict mode
- **imunizacao:** Fix mypy strict errors with proper Any typing

### Documentation

- Update README and docs with new features and tool counts

### Features

- **saude:** Add 6 new CNES tools for urgency, type search, detail, coordinates, municipal summary and comparison
- **farmacia_popular:** Add feature with 6 tools, resources and prompts
- **compras:** Add contratosgovbr submodule
- **anvisa:** Add bulario tools for medication search, bulas and categories
- **tcu:** Add certidoes, pautas and solicitations tools
- **tcu:** Add all 8 tools with full test coverage
- **rename:** Add RENAME essential medicines catalog with 5 tools
- **bndes:** Add CKAN integration with 4 tools for financing data
- **opendatasus:** Add CNES health facility tools
- **opendatasus:** Add OpenDataSUS CKAN API with 5 tools
- **tcu:** Add search filters to consultar_acordaos
- **denasus:** Add DENASUS audit scraping with 5 tools
- **anvisa:** Add 5 new tools (category, generics, registry, company, summary)
- **bps:** Add BPS health pricing tools
- **farmacia_popular:** Add municipios_atendidos and farmacia_mais_proxima tools
- **opendatasus:** Add consultar_vacinacao and consultar_srag dedicated tools
- **tcu:** Add consultar_pautas_sessao tool
- **imunizacao:** Add PNI vaccination feature with 10 tools
- **diario_oficial:** Add DOU federal, unified search, and fix QD bugs
- **diario_oficial:** Add listar_diarios_recentes tool and orgaos_federais_dou resource
- **pncp:** Add 9 new tools covering all PNCP API endpoints
- **forum_seguranca:** Add public safety publications feature via DSpace API

### Refactoring

- **tcu:** Simplify schemas, client and tools

### Styling

- **compras:** Apply ruff formatting

## [0.6.0] - 2026-03-28

### Bug Fixes

- **batch:** Replace AsyncMock with real function in ctx test

### Features

- **tce_es:** Add TCE-ES integration via dados.es.gov.br CKAN API (#2)

## [0.5.0] - 2026-03-27

### Bug Fixes

- **anuncios_eleitorais:** Align client with Meta Graph API format

### Documentation

- Remove ADR references and documentation section from CONTRIBUTING
- Update README with tabua_mares feature and correct counts
- Remove raio-x-parlamentar example

### Features

- **anuncios_eleitorais:** Add Meta Ad Library feature with 6 tools, 3 resources, and 3 prompts

## [0.4.0] - 2026-03-26

### Features

- **tabua_mares:** Add tide table feature with 7 tools, resource, and prompts

## [0.3.4] - 2026-03-26

### Features

- **camara:** Add detalhar_proposicao tool and improve buscar_proposicao

## [0.3.3] - 2026-03-26

### Bug Fixes

- **transparencia,dados_abertos,diario_oficial:** Address API limitations

## [0.3.2] - 2026-03-26

### Miscellaneous

- Add PyPI keywords and classifiers

## [0.3.1] - 2026-03-26

### Bug Fixes

- **code-mode:** Graceful fallback to BM25 when pydantic-monty missing
- **pncp:** Rewrite client to match real API spec
- **.gitignore:** Remove temporary files from Claude directory
- **batch:** Fix AsyncMock spec for ctx inspection in test

### Build

- **deps:** Add fastmcp[code-mode] extra to dependencies
- **deps:** Move anthropic to main dependencies

### Documentation

- Rewrite README for public launch and add MIT license
- **examples:** Add 11 use case guides for different professional contexts
- **readme:** Update tool count from 205 to 204

### Features

- **batch:** Add executar_lote tool for parallel multi-query execution
- **planner:** Add planejar_consulta tool with structured execution plans

### Miscellaneous

- Update build config and architecture docs
- Add logo, update README and gitignore
- Remove internal files from git tracking
- Add white logo variant

### Performance

- **tse:** Cache state data in _enrich_candidate_names

## [0.3.0] - 2026-03-23

### Bug Fixes

- **tse:** Resolve CDN election codes per cargo type
- **tests:** Set TOOL_SEARCH=none in conftest.py before any import

### Documentation

- **contributing:** Add release, CI/CD, testing patterns and stack info
- Add tool search and LLM discovery env vars to .env.example
- **tech-debt:** Add comprasnet deprecation and TCE features status

### Features

- **compras:** Add Dados Abertos Compras.gov.br with 8 tools
- **tse:** Add CDN election results with 4 new tools
- **tcu:** Add TCU with 8 tools, 1 resource, 1 prompt
- **tce_rj:** Add TCE-RJ with 7 tools, 1 resource, 1 prompt
- **tools:** Add semantic tags to all tool registrations
- **tools:** Add semantic tags to brasilapi and datajud tools
- **tools:** Add semantic tags to compras, jurisprudencia, tcu tools
- **tools:** Add semantic tags to pncp and transferegov tools
- **tools:** Add semantic tags to dados_abertos, diario_oficial, saude
- **tools:** Add semantic tags to redator, ana, inpe tools
- **tce_sp:** Add TCE-SP with 3 tools, 1 resource, 1 prompt
- **tse:** Add federal election results via CDN -v.json format
- **discovery:** Add BM25 search, code_mode, and recomendar_tools
- **tce_ce:** Add TCE-CE with 4 tools, 1 resource, 1 prompt
- **tce_pe:** Add TCE-PE with 5 tools, 1 resource, 1 prompt
- **tce_rs:** Add TCE-RS with 5 tools, 1 resource, 1 prompt
- **tce_sc:** Add TCE-SC with 2 tools, 1 resource, 1 prompt
- **tce_rn:** Add TCE-RN with 5 tools, 1 resource, 1 prompt
- **tce_to:** Add TCE-TO with 3 tools, 1 resource, 1 prompt
- **tce_pi:** Add TCE-PI with 5 tools, 1 resource, 1 prompt

## [0.2.2] - 2026-03-23

### Documentation

- **release:** Add release rules to CLAUDE.md and AGENTS.md

### Testing

- **compras:** Update tests for pncp subpackage

## [0.2.0] - 2026-03-23

### Bug Fixes

- **transparencia:** Add safe parsing, rate limiting, and bolsa guards
- **senado:** Migrate votação endpoints to new API
- **datajud:** Replace try-except-pass with contextlib.suppress
- **transferegov,transparencia:** Correct API mapping and number parsing
- **diario_oficial:** Strip HTML tags from excerpts
- **ibge:** Correct aggregate IDs for pib_per_capita and area_territorial
- **datajud,transparencia:** Remove STF from DataJud, fix PEP endpoint

### Documentation

- **tech-debt:** Update resolved items and fix header typo
- Add commit-on-green and tech-debt rules
- **adrs,skills:** Update patterns with resources, prompts, context, and middleware
- Add CONTRIBUTING.md

### Features

- **shared:** Add http client and formatting utilities
- **core:** Add TTL cache and migrate to dependency-groups
- **ibge,bacen:** Add ibge feature and bacen scaffold
- **ibge,bacen,transparencia:** Add malha, CNAE, bacen client, and transparencia feature
- Add lifespan, context, resources, prompts, and middleware
- **transparencia:** Add resources, prompts, and integration tests
- **_shared:** Add async RateLimiter with sliding window
- **transparencia:** Add pagination hints to tool responses
- **camara:** Add deputies and legislation tools
- **senado:** Add senators and legislation tools
- **legislativo:** Add rate limiting to camara and senado clients
- **senado:** Add partidos_senado and ufs_senado tools
- **judiciario:** Add datajud, tse and jurisprudencia features
- **phase4:** Add brasilapi, diario_oficial and compras features
- **tse:** Add supplementary elections tools
- **datajud:** Add TREs, TJMs, bool queries and search_after pagination
- **transparencia,transferegov:** Expand to 18 tools + new transferegov feature
- **senado:** Add 4 dados_abertos tools (emendas, blocos, liderancas, relatorias)
- **tse:** Add resultado_eleicao tool with vote totalization
- Complete mcp-brasil with 4 new features + expand 3 existing
- **tse:** Add CDN election results with 4 new tools
- **release:** Add release management infrastructure

### Miscellaneous

- Bootstrap project structure
- Add claude code skills (commit, fastmcp, skill-creator)
- **config:** Switch from justfile to Makefile
- Update Makefile, README, gitignore, and env example
- Mark all transparencia tech debt as resolved
- Add ibge tests, drop cursor config
- Resolve pagination tech debt as by-design
- **transparencia:** Add new schemas and constants
- Load .env file automatically via dotenv

### Refactoring

- Rename docs/ to plan/ and create empty docs/
- **registry:** Fix mount API and add core modules
- Reorganize features into data/ and agentes/ packages

### Testing

- **shared:** Add test suite for core and shared modules
- Add integration tests for resources, prompts, and full server
- **redator:** Add 3ª edição integration tests for ofício and pronomes

<!-- generated by git-cliff -->
