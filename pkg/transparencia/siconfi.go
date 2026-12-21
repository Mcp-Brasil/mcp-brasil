package transparencia

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strconv"
	"time"
)

const (
	siconfiBaseURL = "https://apidatalake.tesouro.gov.br/ords/siconfi/tt"
	// siconfiMaxPaginas é o teto de páginas por consulta (a API pagina em
	// até 5000 itens): protege contra uma resposta com hasMore=true sem fim.
	siconfiMaxPaginas = 50
	// siconfiMaxBytesPagina é o teto de bytes por página: uma página cheia
	// (5000 itens) fica bem abaixo disso; acima, a resposta é recusada em
	// vez de decodificada sem limite.
	siconfiMaxBytesPagina = 32 << 20
)

// ErrEnteInvalido é retornado quando idEnte não é um código IBGE válido.
var ErrEnteInvalido = errors.New("id_ente inválido: informe o código IBGE do ente (2 dígitos para UF, 7 para município)")

// SiconfiStatusError é retornado quando a API responde com HTTP diferente de 200.
type SiconfiStatusError struct {
	Operacao string
	Status   int
	Corpo    string
}

func (e *SiconfiStatusError) Error() string {
	return fmt.Sprintf("SICONFI retornou status %d em %s: %s", e.Status, e.Operacao, e.Corpo)
}

// SiconfiClient é o cliente HTTP nativo em Go para a API pública do Tesouro Nacional (SICONFI).
type SiconfiClient struct {
	httpClient *http.Client
	baseURL    string
}

// NewSiconfiClient cria uma nova instância de cliente SICONFI.
func NewSiconfiClient() *SiconfiClient {
	return &SiconfiClient{
		httpClient: NewSafeHTTPClient(15 * time.Second),
		baseURL:    siconfiBaseURL,
	}
}

// NewSiconfiClientWithBaseURL cria um cliente SICONFI com URL base customizada (útil para testes).
// Sem client injetado vale o client guardado: uma base em loopback ou IP
// privado é recusada pela proteção SSRF.
func NewSiconfiClientWithBaseURL(baseURL string, httpClient *http.Client) *SiconfiClient {
	if httpClient == nil {
		httpClient = NewSafeHTTPClient(15 * time.Second)
	}
	return &SiconfiClient{
		httpClient: httpClient,
		baseURL:    baseURL,
	}
}

// siconfiPage é o envelope paginado da API (ORDS): itens + controle de página.
type siconfiPage[T any] struct {
	Items   []T  `json:"items"`
	HasMore bool `json:"hasMore"`
	Offset  int  `json:"offset"`
	Limit   int  `json:"limit"`
}

// idEnteValido aceita só dígitos, nos tamanhos do IBGE (2 para UF, 7 para
// município). O valor é interpolado na query string, então qualquer outro
// formato é recusado antes de montar a URL.
func idEnteValido(idEnte string) bool {
	if len(idEnte) != 2 && len(idEnte) != 7 {
		return false
	}
	for i := 0; i < len(idEnte); i++ {
		if idEnte[i] < '0' || idEnte[i] > '9' {
			return false
		}
	}
	return true
}

// siconfiFetchAll consulta a URL e segue a paginação da API (hasMore +
// offset) até trazer todos os itens. Só o parâmetro offset é usado, na mesma
// URL base: os links "next" da resposta apontam para um hostname interno do
// Tesouro e nunca são seguidos. Sem a paginação, uma resposta acima de 5000
// itens viraria resultado truncado sem aviso.
func siconfiFetchAll[T any](ctx context.Context, httpClient *http.Client, rawURL, operacao string) ([]T, error) {
	u, err := url.Parse(rawURL)
	if err != nil {
		return nil, fmt.Errorf("erro ao montar URL %s: %w", operacao, err)
	}
	query := u.Query()
	var out []T
	for pagina := 0; pagina < siconfiMaxPaginas; pagina++ {
		u.RawQuery = query.Encode()
		req, err := http.NewRequestWithContext(ctx, http.MethodGet, u.String(), nil)
		if err != nil {
			return nil, fmt.Errorf("erro ao criar requisição %s: %w", operacao, err)
		}
		req.Header.Set("User-Agent", "mcp-brasil/1.0 (transparencia-go)")
		req.Header.Set("Accept", "application/json")

		resp, err := httpClient.Do(req)
		if err != nil {
			return nil, fmt.Errorf("falha ao consultar %s no SICONFI: %w", operacao, err)
		}
		if resp.StatusCode != http.StatusOK {
			corpo, _ := io.ReadAll(io.LimitReader(resp.Body, 512))
			resp.Body.Close()
			return nil, &SiconfiStatusError{Operacao: operacao, Status: resp.StatusCode, Corpo: string(corpo)}
		}
		corpo, err := io.ReadAll(io.LimitReader(resp.Body, siconfiMaxBytesPagina+1))
		resp.Body.Close()
		if err != nil {
			return nil, fmt.Errorf("falha ao ler resposta %s: %w", operacao, err)
		}
		if len(corpo) > siconfiMaxBytesPagina {
			return nil, fmt.Errorf("SICONFI %s: página acima do limite de %d bytes", operacao, siconfiMaxBytesPagina)
		}
		var page siconfiPage[T]
		if err := json.Unmarshal(corpo, &page); err != nil {
			return nil, fmt.Errorf("falha ao decodificar resposta JSON %s: %w", operacao, err)
		}
		out = append(out, page.Items...)
		if !page.HasMore || len(page.Items) == 0 {
			return out, nil
		}
		query.Set("offset", strconv.Itoa(page.Offset+len(page.Items)))
	}
	return nil, fmt.Errorf("SICONFI %s: paginação passou de %d páginas", operacao, siconfiMaxPaginas)
}

// FetchDCA busca os dados da Declaração de Contas Anuais (Balanço Patrimonial e Orçamentário) no SICONFI.
func (c *SiconfiClient) FetchDCA(ctx context.Context, idEnte string, ano int) ([]FiscalItem, error) {
	if !idEnteValido(idEnte) {
		return nil, ErrEnteInvalido
	}
	if ano <= 0 {
		ano = time.Now().Year() - 1
	}

	rawURL := fmt.Sprintf("%s/dca?an_exercicio=%d&id_ente=%s", c.baseURL, ano, idEnte)
	return siconfiFetchAll[FiscalItem](ctx, c.httpClient, rawURL, "DCA")
}

// FetchRREO busca o Relatório Resumido da Execução Orçamentária bimestral no SICONFI.
func (c *SiconfiClient) FetchRREO(ctx context.Context, idEnte string, ano int, periodo int) ([]FiscalItem, error) {
	if !idEnteValido(idEnte) {
		return nil, ErrEnteInvalido
	}
	if ano <= 0 {
		ano = time.Now().Year()
	}
	if periodo <= 0 {
		periodo = 1
	}
	if periodo > 6 {
		return nil, errors.New("nr_periodo inválido para o RREO: bimestre de 1 a 6")
	}

	rawURL := fmt.Sprintf("%s/rreo?an_exercicio=%d&nr_periodo=%d&co_tipo_demonstrativo=RREO&id_ente=%s",
		c.baseURL, ano, periodo, idEnte)
	return siconfiFetchAll[FiscalItem](ctx, c.httpClient, rawURL, "RREO")
}

// FetchRGF busca o Relatório de Gestão Fiscal (Despesa com Pessoal LRF, Dívida e Limites) no SICONFI.
// Sem periodicidade informada, tenta os períodos mais recentes primeiro. Se
// algum período responder 200 (mesmo sem itens), é "sem dados"; se todos
// falharem, o erro é explícito — nunca lista vazia silenciosa.
func (c *SiconfiClient) FetchRGF(ctx context.Context, idEnte string, ano int, periodicidade string, periodo int) ([]FiscalItem, error) {
	if !idEnteValido(idEnte) {
		return nil, ErrEnteInvalido
	}
	if periodicidade != "" && periodicidade != "S" && periodicidade != "Q" {
		return nil, errors.New("periodicidade inválida: use \"S\" (semestral) ou \"Q\" (quadrimestral)")
	}
	if ano <= 0 {
		ano = time.Now().Year() - 1
	}

	type attempt struct {
		per string
		nr  int
	}
	var attempts []attempt
	if periodicidade != "" {
		nr := periodo
		if nr <= 0 {
			nr = 1
		}
		maxNr := 3 // quadrimestral: Q1..Q3
		if periodicidade == "S" {
			maxNr = 2 // semestral: S1..S2
		}
		if nr > maxNr {
			return nil, fmt.Errorf("nr_periodo inválido para periodicidade %q: de 1 a %d", periodicidade, maxNr)
		}
		attempts = append(attempts, attempt{per: periodicidade, nr: nr})
	} else {
		// Do período mais recente para o mais antigo no ano: S2/Q3 fecham
		// em dezembro, Q2 em agosto, S1 em junho, Q1 em abril. Quem chama
		// sabe de qual período vieram os dados pelos campos periodo e
		// periodicidade de cada FiscalItem.
		attempts = []attempt{
			{per: "S", nr: 2},
			{per: "Q", nr: 3},
			{per: "Q", nr: 2},
			{per: "S", nr: 1},
			{per: "Q", nr: 1},
		}
	}

	semDados := false
	var ultimoStatus *SiconfiStatusError
	for _, a := range attempts {
		rawURL := fmt.Sprintf("%s/rgf?an_exercicio=%d&in_periodicidade=%s&nr_periodo=%d&co_tipo_demonstrativo=RGF&co_poder=E&id_ente=%s",
			c.baseURL, ano, a.per, a.nr, idEnte)
		itens, err := siconfiFetchAll[FiscalItem](ctx, c.httpClient, rawURL, "RGF")
		if err == nil {
			if len(itens) > 0 {
				return itens, nil
			}
			// 200 sem itens: sem dados neste período, tenta o próximo.
			semDados = true
			continue
		}
		var st *SiconfiStatusError
		if !errors.As(err, &st) {
			// Erro de rede ou de decodificação: não melhora em outro período.
			return nil, err
		}
		ultimoStatus = st
	}

	if semDados {
		return []FiscalItem{}, nil
	}
	if ultimoStatus != nil {
		return nil, fmt.Errorf("SICONFI não respondeu o RGF em nenhum período tentado (último status %d)", ultimoStatus.Status)
	}
	return []FiscalItem{}, nil
}

// FetchEntregas busca o status de entrega dos relatórios fiscais obrigatórios pela LRF.
func (c *SiconfiClient) FetchEntregas(ctx context.Context, idEnte string, ano int) ([]EntregaItem, error) {
	if !idEnteValido(idEnte) {
		return nil, ErrEnteInvalido
	}
	if ano <= 0 {
		ano = time.Now().Year()
	}

	rawURL := fmt.Sprintf("%s/extrato_entregas?an_referencia=%d&id_ente=%s", c.baseURL, ano, idEnte)
	return siconfiFetchAll[EntregaItem](ctx, c.httpClient, rawURL, "Entregas")
}
