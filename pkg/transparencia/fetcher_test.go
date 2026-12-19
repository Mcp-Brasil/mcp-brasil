package transparencia

import (
	"context"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func TestFetcherProbeRecusaLoopbackSemConectar(t *testing.T) {
	var hits atomic.Int64
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { hits.Add(1) }))
	defer srv.Close()

	res := NewFetcher(2*time.Second).Probe(context.Background(), "local", srv.URL+"/")
	if res.Online || !strings.Contains(res.Erro, ErrURLRecusadaSSRF.Error()) {
		t.Errorf("resultado = %+v, esperava recusa da guarda", res)
	}
	if hits.Load() != 0 {
		t.Errorf("servidor recebeu %d requisições", hits.Load())
	}
}

func TestFetcherProbe(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch {
		case r.URL.Path == "/ok" && r.Method == http.MethodHead:
			w.WriteHeader(http.StatusOK)
		case r.URL.Path == "/so-get" && r.Method == http.MethodHead:
			w.WriteHeader(http.StatusMethodNotAllowed)
		case r.URL.Path == "/so-get":
			_, _ = io.WriteString(w, "dados")
		case r.URL.Path == "/off":
			w.WriteHeader(http.StatusGatewayTimeout)
		default:
			http.NotFound(w, r)
		}
	}))
	defer srv.Close()

	// DNS e dial falsos do ssrf_test.go: só o IP público validado é discado.
	resolver := resolverSSRF{ips: map[string][]string{"portal.example.com": {"93.184.216.34"}}}
	discador := &discadorSSRF{destino: strings.TrimPrefix(srv.URL, "http://")}
	f := &Fetcher{client: clientGuardadoTeste(nil, resolver, discador.dial)}

	casos := []struct {
		caminho string
		online  bool
		status  int
	}{
		{"/ok", true, http.StatusOK},
		{"/so-get", true, http.StatusOK}, // HEAD recusado com 405: cai para GET
		{"/off", false, http.StatusGatewayTimeout},
		{"/nao-existe", false, http.StatusNotFound},
	}
	for _, c := range casos {
		res := f.Probe(context.Background(), c.caminho, "http://portal.example.com"+c.caminho)
		if res.Online != c.online || res.StatusHTTP != c.status || res.Erro != "" {
			t.Errorf("Probe(%s) = %+v, esperava online=%v status=%d sem erro", c.caminho, res, c.online, c.status)
		}
	}
	// Todas as conexões saíram só para o IP público validado (keep-alive
	// pode reutilizar a mesma conexão entre casos).
	for _, addr := range discador.discados() {
		if addr != "93.184.216.34:80" {
			t.Errorf("endereco discado = %q, esperava só o IP público validado", addr)
		}
	}
}
