package transparencia

// Testes do cliente SICONFI com servidor local (httptest) e client injetado.
// O último teste prova que, sem client injetado, o default guardado recusa
// uma base em loopback — a proteção SSRF cobre os conectores.

import (
	"context"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
)

const corpoDCA = `{"items":[{"exercicio":2024,"instituicao":"Prefeitura","cod_ibge":5300108,"uf":"DF",` +
	`"anexo":"DCA-Anexo I","conta":"Ativo Total","cod_conta":"1","coluna":"Fim_Exercicio","valor":10.5,"populacao":100}]}`

func TestSiconfiFetchDCA(t *testing.T) {
	var reqs atomic.Int64
	var uri atomic.Value
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		reqs.Add(1)
		uri.Store(r.URL.RequestURI())
		w.Header().Set("Content-Type", "application/json")
		_, _ = io.WriteString(w, corpoDCA)
	}))
	defer srv.Close()

	client := NewSiconfiClientWithBaseURL(srv.URL, srv.Client())
	itens, err := client.FetchDCA(context.Background(), "5300108", 2024)
	if err != nil {
		t.Fatalf("FetchDCA: %v", err)
	}
	if len(itens) != 1 || itens[0].CodIBGE != 5300108 || itens[0].Valor != 10.5 {
		t.Errorf("itens = %+v", itens)
	}
	if got, _ := uri.Load().(string); got != "/dca?an_exercicio=2024&id_ente=5300108" {
		t.Errorf("request = %q", got)
	}
	if reqs.Load() != 1 {
		t.Errorf("requisições = %d, esperava 1", reqs.Load())
	}
}

func TestSiconfiSeguePaginacao(t *testing.T) {
	var mu sync.Mutex
	var offsets []string
	item := `{"exercicio":2024,"instituicao":"X","cod_ibge":53,"uf":"DF","anexo":"A","conta":"C","coluna":"F","valor":1}`
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		offsets = append(offsets, r.URL.Query().Get("offset"))
		mu.Unlock()
		w.Header().Set("Content-Type", "application/json")
		if r.URL.Query().Get("offset") == "" {
			_, _ = io.WriteString(w, `{"items":[`+item+`,`+item+`],"hasMore":true,"offset":0,"limit":2}`)
			return
		}
		_, _ = io.WriteString(w, `{"items":[`+item+`],"hasMore":false,"offset":2,"limit":2,"count":1}`)
	}))
	defer srv.Close()

	client := NewSiconfiClientWithBaseURL(srv.URL, srv.Client())
	itens, err := client.FetchDCA(context.Background(), "53", 2024)
	if err != nil {
		t.Fatalf("FetchDCA paginado: %v", err)
	}
	if len(itens) != 3 {
		t.Errorf("itens = %d, esperava 3 (duas páginas)", len(itens))
	}
	mu.Lock()
	defer mu.Unlock()
	if len(offsets) != 2 || offsets[0] != "" || offsets[1] != "2" {
		t.Errorf("offsets pedidos = %v, esperava [\"\" \"2\"]", offsets)
	}
}

func TestSiconfiPaginacaoSemFimRetornaErro(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = io.WriteString(w, `{"items":[{}],"hasMore":true,"offset":0,"limit":1}`)
	}))
	defer srv.Close()

	client := NewSiconfiClientWithBaseURL(srv.URL, srv.Client())
	_, err := client.FetchEntregas(context.Background(), "53", 2025)
	var st *SiconfiStatusError
	if err == nil || errors.As(err, &st) || !strings.Contains(err.Error(), "paginação") {
		t.Errorf("erro = %v, esperava erro de paginação sem fim", err)
	}
}

func TestSiconfiErroDeStatus(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusBadGateway)
		_, _ = io.WriteString(w, "erro")
	}))
	defer srv.Close()

	client := NewSiconfiClientWithBaseURL(srv.URL, srv.Client())
	_, errDCA := client.FetchDCA(context.Background(), "53", 2024)
	_, errRREO := client.FetchRREO(context.Background(), "53", 2024, 1)
	_, errEntregas := client.FetchEntregas(context.Background(), "53", 2024)
	for nome, err := range map[string]error{"DCA": errDCA, "RREO": errRREO, "Entregas": errEntregas} {
		if err == nil || !strings.Contains(err.Error(), "502") {
			t.Errorf("%s: erro = %v, esperava status 502 explícito", nome, err)
		}
	}
}

func TestSiconfiRecusaParametrosInvalidosAntesDeRequisitar(t *testing.T) {
	var reqs atomic.Int64
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { reqs.Add(1) }))
	defer srv.Close()
	client := NewSiconfiClientWithBaseURL(srv.URL, srv.Client())

	for _, id := range []string{"", "5", "53001081", "abc", "5300108&an_exercicio=2000", "5300108 "} {
		if _, err := client.FetchDCA(context.Background(), id, 2024); !errors.Is(err, ErrEnteInvalido) {
			t.Errorf("idEnte %q: erro = %v, esperava ErrEnteInvalido", id, err)
		}
	}
	if _, err := client.FetchRGF(context.Background(), "5300108", 2024, "S&x=1", 1); err == nil {
		t.Error("periodicidade inválida deveria ser recusada")
	}
	if reqs.Load() != 0 {
		t.Errorf("servidor recebeu %d requisições; nada deveria ser enviado", reqs.Load())
	}
}

func TestSiconfiRGF(t *testing.T) {
	var tentativas atomic.Int64
	todosFalham := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		tentativas.Add(1)
		w.WriteHeader(http.StatusServiceUnavailable)
	}))
	defer todosFalham.Close()

	// Todos os períodos em erro: nunca lista vazia silenciosa.
	client := NewSiconfiClientWithBaseURL(todosFalham.URL, todosFalham.Client())
	itens, err := client.FetchRGF(context.Background(), "5300108", 2024, "", 0)
	if err == nil || !strings.Contains(err.Error(), "503") {
		t.Errorf("RGF com todos os períodos em 503: itens=%v err=%v, esperava erro explícito", itens, err)
	}
	if tentativas.Load() != 5 {
		t.Errorf("tentativas = %d, esperava 5 (S2, Q3, Q2, S1, Q1)", tentativas.Load())
	}

	// 200 sem itens: sem dados, sem erro.
	semDados := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = io.WriteString(w, `{"items":[]}`)
	}))
	defer semDados.Close()
	client = NewSiconfiClientWithBaseURL(semDados.URL, semDados.Client())
	itens, err = client.FetchRGF(context.Background(), "5300108", 2024, "Q", 1)
	if err != nil || len(itens) != 0 {
		t.Errorf("RGF 200 sem itens: itens=%v err=%v, esperado lista vazia sem erro", itens, err)
	}
}

func TestSiconfiBaseInternaRecusadaPelaGuarda(t *testing.T) {
	var reqs atomic.Int64
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { reqs.Add(1) }))
	defer srv.Close()

	// Sem client injetado vale o client guardado: a base em loopback é recusada.
	client := NewSiconfiClientWithBaseURL(srv.URL, nil)
	_, err := client.FetchDCA(context.Background(), "5300108", 2024)
	if !errors.Is(err, ErrURLRecusadaSSRF) {
		t.Errorf("erro = %v, esperava ErrURLRecusadaSSRF", err)
	}
	if reqs.Load() != 0 {
		t.Errorf("servidor recebeu %d requisições", reqs.Load())
	}
}

func TestSiconfiFiscalItemPeriodoPeriodicidadeRotulo(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		// Só responde com itens no Q2: prova que a sequência automática
		// não pula o quadrimestre 2 e que o item carrega o período.
		if r.URL.Query().Get("in_periodicidade") == "Q" && r.URL.Query().Get("nr_periodo") == "2" {
			_, _ = io.WriteString(w, `{"items":[{"exercicio":2024,"periodo":2,"periodicidade":"Q","rotulo":"Poder Executivo","instituicao":"Prefeitura","cod_ibge":5300108,"uf":"DF","anexo":"RGF-Anexo 01","conta":"Despesa","valor":1}]}`)
			return
		}
		_, _ = io.WriteString(w, `{"items":[]}`)
	}))
	defer srv.Close()
	client := NewSiconfiClientWithBaseURL(srv.URL, srv.Client())
	itens, err := client.FetchRGF(context.Background(), "5300108", 2024, "", 0)
	if err != nil || len(itens) != 1 {
		t.Fatalf("FetchRGF automático: itens=%v err=%v", itens, err)
	}
	if itens[0].Periodo != 2 || itens[0].Periodicidade != "Q" || itens[0].Rotulo != "Poder Executivo" {
		t.Errorf("item sem período/periodicidade/rótulo: %+v", itens[0])
	}
}

func TestSiconfiPaginaAcimaDoLimite(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = io.WriteString(w, `{"items":[{"conta":"`+strings.Repeat("x", siconfiMaxBytesPagina)+`"}]}`)
	}))
	defer srv.Close()
	client := NewSiconfiClientWithBaseURL(srv.URL, srv.Client())
	_, err := client.FetchDCA(context.Background(), "53", 2024)
	if err == nil || !strings.Contains(err.Error(), "limite") {
		t.Errorf("erro = %v, esperava página acima do limite de bytes", err)
	}
}

func TestSiconfiValidaNrPeriodoEIdEnte(t *testing.T) {
	var reqs atomic.Int64
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { reqs.Add(1) }))
	defer srv.Close()
	client := NewSiconfiClientWithBaseURL(srv.URL, srv.Client())
	// idEnte só 2 ou 7 dígitos
	for _, id := range []string{"530", "5300", "53001", "530010"} {
		if _, err := client.FetchDCA(context.Background(), id, 2024); !errors.Is(err, ErrEnteInvalido) {
			t.Errorf("idEnte %q: erro = %v, esperava ErrEnteInvalido", id, err)
		}
	}
	if _, err := client.FetchRREO(context.Background(), "53", 2024, 7); err == nil {
		t.Error("RREO nr_periodo=7 deveria ser recusado")
	}
	if _, err := client.FetchRGF(context.Background(), "53", 2024, "Q", 4); err == nil {
		t.Error("RGF Q nr_periodo=4 deveria ser recusado")
	}
	if _, err := client.FetchRGF(context.Background(), "53", 2024, "S", 3); err == nil {
		t.Error("RGF S nr_periodo=3 deveria ser recusado")
	}
	if reqs.Load() != 0 {
		t.Errorf("servidor recebeu %d requisições; nada deveria ser enviado", reqs.Load())
	}
}
