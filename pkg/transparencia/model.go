package transparencia

// Tipos de resultado desta fatia. Cada tipo entra junto com o conector que
// o usa, para o contrato ser revisado com o código (review do PR #72):
// FiscalItem/EntregaItem são do SICONFI, ProbeResult é do fetcher.

// FiscalItem representa uma linha de dado contábil/fiscal do SICONFI
// (DCA, RREO ou RGF). Periodo/Periodicidade dizem de qual período a linha
// veio — no FetchRGF automático, que tenta vários períodos, é assim que
// quem chama sabe qual respondeu.
type FiscalItem struct {
	Exercicio     int     `json:"exercicio"`
	Periodo       int     `json:"periodo"`
	Periodicidade string  `json:"periodicidade"`
	Instituicao   string  `json:"instituicao"`
	CodIBGE       int     `json:"cod_ibge"`
	UF            string  `json:"uf"`
	Demonstrativo string  `json:"demonstrativo"`
	Anexo         string  `json:"anexo"`
	Rotulo        string  `json:"rotulo"`
	Conta         string  `json:"conta"`
	CodConta      string  `json:"cod_conta"`
	Coluna        string  `json:"coluna"`
	Valor         float64 `json:"valor"`
	Populacao     int     `json:"populacao"`
}

// EntregaItem representa o status de entrega de demonstrativos da Lei de Responsabilidade Fiscal.
type EntregaItem struct {
	Exercicio       int    `json:"exercicio"`
	CodIBGE         int    `json:"cod_ibge"`
	Instituicao     string `json:"instituicao"`
	Entregavel      string `json:"entregavel"`
	Periodo         int    `json:"periodo"`
	Periodicidade   string `json:"periodicidade"`
	StatusRelatorio string `json:"status_relatorio,omitempty"`
	DataStatus      string `json:"data_status"`
	FormaEnvio      string `json:"forma_envio"`
}

// ProbeResult representa o resultado do teste de conectividade de um portal.
type ProbeResult struct {
	Alvo       string `json:"alvo"`
	URL        string `json:"url"`
	StatusHTTP int    `json:"status_http,omitempty"`
	TempoMs    int64  `json:"tempo_ms"`
	Online     bool   `json:"online"`
	Erro       string `json:"erro,omitempty"`
}
