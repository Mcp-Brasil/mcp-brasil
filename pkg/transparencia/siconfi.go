package transparencia

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"time"
)

const (
	siconfiBaseURL = "https://apidatalake.tesouro.gov.br/ords/siconfi/tt"
)

// ErrEnteInvalido é retornado quando idEnte não é um código IBGE válido.
var ErrEnteInvalido = errors.New("id_ente inválido: informe o código IBGE do ente (2 dígitos para UF, 7 para município)")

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
// Sem client injetado vale o client guardado: uma base em IP privado ou
// loopback é recusada pela proteção SSRF.
func NewSiconfiClientWithBaseURL(baseURL string, httpClient *http.Client) *SiconfiClient {
	if httpClient == nil {
		httpClient = NewSafeHTTPClient(15 * time.Second)
	}
	return &SiconfiClient{
		httpClient: httpClient,
		baseURL:    baseURL,
	}
}

type siconfiFiscalResponse struct {
	Items []FiscalItem `json:"items"`
}

type siconfiEntregasResponse struct {
	Items []EntregaItem `json:"items"`
}

// idEnteValido aceita só dígitos (2 para UF, até 7 para município). O valor é
// interpolado na query string, então qualquer outro formato é recusado antes
// de montar a URL.
func idEnteValido(idEnte string) bool {
	if len(idEnte) < 2 || len(idEnte) > 7 {
		return false
	}
	for i := 0; i < len(idEnte); i++ {
		if idEnte[i] < '0' || idEnte[i] > '9' {
			return false
		}
	}
	return true
}

// FetchDCA busca os dados da Declaração de Contas Anuais (Balanço Patrimonial e Orçamentário) no SICONFI.
func (c *SiconfiClient) FetchDCA(ctx context.Context, idEnte string, ano int) ([]FiscalItem, error) {
	if !idEnteValido(idEnte) {
		return nil, ErrEnteInvalido
	}
	if ano <= 0 {
		ano = time.Now().Year() - 1
	}

	url := fmt.Sprintf("%s/dca?an_exercicio=%d&id_ente=%s", c.baseURL, ano, idEnte)
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
	if err != nil {
		return nil, fmt.Errorf("erro ao criar requisição DCA: %w", err)
	}
	req.Header.Set("User-Agent", "mcp-brasil/1.0 (transparencia-go)")
	req.Header.Set("Accept", "application/json")

	resp, err := c.httpClient.Do(req)
	if err != nil {
		return nil, fmt.Errorf("falha ao consultar DCA no SICONFI: %w", err)
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		body, _ := io.ReadAll(io.LimitReader(resp.Body, 512))
		return nil, fmt.Errorf("SICONFI retornou status %d: %s", resp.StatusCode, string(body))
	}

	var res siconfiFiscalResponse
	if err := json.NewDecoder(resp.Body).Decode(&res); err != nil {
		return nil, fmt.Errorf("falha ao decodificar resposta JSON DCA: %w", err)
	}

	return res.Items, nil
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

	url := fmt.Sprintf("%s/rreo?an_exercicio=%d&nr_periodo=%d&co_tipo_demonstrativo=RREO&id_ente=%s",
		c.baseURL, ano, periodo, idEnte)
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
	if err != nil {
		return nil, fmt.Errorf("erro ao criar requisição RREO: %w", err)
	}
	req.Header.Set("User-Agent", "mcp-brasil/1.0 (transparencia-go)")
	req.Header.Set("Accept", "application/json")

	resp, err := c.httpClient.Do(req)
	if err != nil {
		return nil, fmt.Errorf("falha ao consultar RREO no SICONFI: %w", err)
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		body, _ := io.ReadAll(io.LimitReader(resp.Body, 512))
		return nil, fmt.Errorf("SICONFI retornou status %d: %s", resp.StatusCode, string(body))
	}

	var res siconfiFiscalResponse
	if err := json.NewDecoder(resp.Body).Decode(&res); err != nil {
		return nil, fmt.Errorf("falha ao decodificar resposta JSON RREO: %w", err)
	}

	return res.Items, nil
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
		return nil, errors.New("periodicidade inválida: use \"S\" (semestral) ou \"Q\" (trimestral)")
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
		attempts = append(attempts, attempt{per: periodicidade, nr: nr})
	} else {
		attempts = []attempt{
			{per: "S", nr: 2},
			{per: "Q", nr: 3},
			{per: "Q", nr: 1},
			{per: "S", nr: 1},
		}
	}

	var lastErr error
	semDados := false
	ultimoStatus := 0
	for _, a := range attempts {
		url := fmt.Sprintf("%s/rgf?an_exercicio=%d&in_periodicidade=%s&nr_periodo=%d&co_tipo_demonstrativo=RGF&co_poder=E&id_ente=%s",
			c.baseURL, ano, a.per, a.nr, idEnte)
		req, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
		if err != nil {
			lastErr = err
			continue
		}
		req.Header.Set("User-Agent", "mcp-brasil/1.0 (transparencia-go)")
		req.Header.Set("Accept", "application/json")

		resp, err := c.httpClient.Do(req)
		if err != nil {
			lastErr = err
			continue
		}
		if resp.StatusCode != http.StatusOK {
			ultimoStatus = resp.StatusCode
			resp.Body.Close()
			continue
		}
		var res siconfiFiscalResponse
		decErr := json.NewDecoder(resp.Body).Decode(&res)
		resp.Body.Close()
		if decErr != nil {
			return nil, fmt.Errorf("falha ao decodificar resposta JSON RGF: %w", decErr)
		}
		if len(res.Items) > 0 {
			return res.Items, nil
		}
		// 200 sem itens: sem dados neste período, tenta o próximo.
		semDados = true
	}

	switch {
	case semDados:
		return []FiscalItem{}, nil
	case ultimoStatus != 0:
		return nil, fmt.Errorf("SICONFI não respondeu o RGF em nenhum período tentado (último status %d)", ultimoStatus)
	case lastErr != nil:
		return nil, fmt.Errorf("falha ao consultar RGF no SICONFI: %w", lastErr)
	default:
		return []FiscalItem{}, nil
	}
}

// FetchEntregas busca o status de entrega dos relatórios fiscais obrigatórios pela LRF.
func (c *SiconfiClient) FetchEntregas(ctx context.Context, idEnte string, ano int) ([]EntregaItem, error) {
	if !idEnteValido(idEnte) {
		return nil, ErrEnteInvalido
	}
	if ano <= 0 {
		ano = time.Now().Year()
	}

	url := fmt.Sprintf("%s/extrato_entregas?an_referencia=%d&id_ente=%s", c.baseURL, ano, idEnte)
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
	if err != nil {
		return nil, fmt.Errorf("erro ao criar requisição Entregas: %w", err)
	}
	req.Header.Set("User-Agent", "mcp-brasil/1.0 (transparencia-go)")
	req.Header.Set("Accept", "application/json")

	resp, err := c.httpClient.Do(req)
	if err != nil {
		return nil, fmt.Errorf("falha ao consultar Extrato de Entregas no SICONFI: %w", err)
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		body, _ := io.ReadAll(io.LimitReader(resp.Body, 512))
		return nil, fmt.Errorf("SICONFI retornou status %d: %s", resp.StatusCode, string(body))
	}

	var res siconfiEntregasResponse
	if err := json.NewDecoder(resp.Body).Decode(&res); err != nil {
		return nil, fmt.Errorf("falha ao decodificar resposta JSON Entregas: %w", err)
	}

	return res.Items, nil
}
