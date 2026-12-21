package transparencia

// Testes da guarda anti-SSRF (ver ssrf.go). Nenhum teste usa rede externa:
// resolução DNS e dial são injetados (resolver/discador falsos) e os
// servidores são httptest locais.

import (
	"context"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/pem"
	"errors"
	"io"
	"math/big"
	"net"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

func TestIsPublicIP(t *testing.T) {
	casos := []struct {
		ip      string
		publico bool
	}{
		// Públicos
		{"8.8.8.8", true},
		{"1.1.1.1", true},
		{"93.184.216.34", true},
		{"100.128.0.1", true}, // logo fora do CGNAT 100.64/10
		{"172.15.0.1", true},  // logo fora do privado 172.16/12
		{"172.32.0.1", true},  // idem
		{"198.20.0.1", true},  // logo fora do benchmarking 198.18/15
		{"2606:4700:4700::1111", true},
		{"::ffff:8.8.8.8", true}, // IPv4-mapped público
		// Loopback / unspecified / "esta rede"
		{"127.0.0.1", false},
		{"127.53.0.1", false},
		{"::1", false},
		{"0.0.0.0", false},
		{"0.1.2.3", false},
		{"::", false},
		// Privado RFC 1918 + ULA
		{"10.0.0.5", false},
		{"172.16.0.1", false},
		{"172.31.255.255", false},
		{"192.168.1.1", false},
		{"fd00::1", false},
		{"fcab:1234::1", false},
		// Link-local (inclui metadados de nuvem)
		{"169.254.169.254", false},
		{"169.254.0.1", false},
		{"fe80::1", false},
		// CGNAT
		{"100.64.0.1", false},
		{"100.127.255.255", false},
		// Documentação / benchmarking
		{"192.0.2.1", false},
		{"198.51.100.1", false},
		{"203.0.113.1", false},
		{"192.0.0.1", false},   // atribuições IETF (RFC 6890)
		{"192.88.99.1", false}, // relay anycast 6to4 (obsoleto)
		{"2001:db8::1", false},
		{"3fff::1", false}, // documentação IPv6 (RFC 9637)
		{"198.18.0.1", false},
		{"198.19.255.1", false},
		// Multicast / reservado / broadcast
		{"224.0.0.1", false},
		{"240.0.0.1", false},
		{"255.255.255.255", false},
		{"ff02::1", false},
		// Túneis IPv6 que embutem IPv4 interno
		{"64:ff9b::7f00:1", false}, // NAT64 de 127.0.0.1
		{"2001::1", false},         // Teredo
		{"2001:10::1", false},      // ORCHID (obsoleto)
		{"2002:7f00:1::1", false},  // 6to4 de 127.0.0.1
		{"fec0::1", false},         // site-local (obsoleto)
		{"5f00::1", false},         // SRv6 SIDs
		// IPv4-mapped de endereço interno
		{"::ffff:127.0.0.1", false},
		{"::ffff:10.0.0.1", false},
		{"::ffff:169.254.169.254", false},
	}
	for _, c := range casos {
		ip := net.ParseIP(c.ip)
		if ip == nil {
			t.Fatalf("IP de teste inválido: %s", c.ip)
		}
		if got := IsPublicIP(ip); got != c.publico {
			t.Errorf("IsPublicIP(%s) = %v, esperava %v", c.ip, got, c.publico)
		}
	}
	if IsPublicIP(nil) {
		t.Error("IsPublicIP(nil) deveria ser false")
	}
}

func TestValidatePublicURL(t *testing.T) {
	casos := []struct {
		url          string
		requireHTTPS bool
		valida       bool
	}{
		{"https://transparencia.exemplo.gov.br/portal", true, true},
		{"https://transparencia.exemplo.gov.br/portal", false, true},
		{"http://transparencia.exemplo.gov.br/portal", false, true}, // portal conhecido http
		{"http://transparencia.exemplo.gov.br/portal", true, false}, // usuário precisa https
		{"https://8.8.8.8/portal", true, true},
		{"https://[2606:4700:4700::1111]/portal", true, true},
		{"https://exemplo.gov.br./portal", true, true},
		// Host interno
		{"https://localhost/admin", true, false},
		{"https://localhost:8080/admin", false, false},
		{"https://sub.localhost/admin", true, false},
		{"https://servidor.local/admin", true, false},
		{"https://api.internal/admin", true, false},
		// IP literal interno
		{"http://127.0.0.1/", false, false},
		{"https://127.0.0.1/", true, false},
		{"https://[::1]/", true, false},
		{"https://10.0.0.5/", true, false},
		{"https://192.168.0.1/", true, false},
		{"https://169.254.169.254/latest/meta-data/", true, false},
		{"https://192.0.0.1/", true, false},
		{"https://[::ffff:127.0.0.1]/", true, false},
		// IP em formato não canônico (alguns resolvedores leem como 127.0.0.1)
		{"https://2130706433/", true, false},
		{"https://0x7f000001/", true, false},
		{"https://0177.0.0.1/", true, false},
		// Credenciais embutidas
		{"https://usuario:senha@exemplo.gov.br/", true, false},
		{"https://usuario@exemplo.gov.br/", true, false},
		// Esquemas fora de http/https
		{"file:///etc/passwd", false, false},
		{"gopher://exemplo.gov.br/", false, false},
		{"ftp://exemplo.gov.br/", false, false},
		// Malformadas
		{"", true, false},
		{"exemplo.gov.br/portal", true, false},
		{"https:///portal", true, false},
		{"https://exemplo.gov.br:99999/portal", true, false},
	}
	for _, c := range casos {
		err := ValidatePublicURL(c.url, c.requireHTTPS)
		if c.valida && err != nil {
			t.Errorf("ValidatePublicURL(%q, %v) recusou URL válida: %v", c.url, c.requireHTTPS, err)
		}
		if !c.valida {
			if err == nil {
				t.Errorf("ValidatePublicURL(%q, %v) aceitou URL que deveria recusar", c.url, c.requireHTTPS)
			} else if !errors.Is(err, ErrURLRecusadaSSRF) {
				t.Errorf("ValidatePublicURL(%q, %v) erro sem ErrURLRecusadaSSRF: %v", c.url, c.requireHTTPS, err)
			}
		}
	}
}

// resolverSSRF é um DNS falso: devolve IPs fixos por hostname.
type resolverSSRF struct {
	ips map[string][]string
}

func (r resolverSSRF) LookupIPAddr(_ context.Context, host string) ([]net.IPAddr, error) {
	var out []net.IPAddr
	for _, s := range r.ips[host] {
		out = append(out, net.IPAddr{IP: net.ParseIP(s)})
	}
	if len(out) == 0 {
		return nil, &net.DNSError{Err: "no such host", Name: host, IsNotFound: true}
	}
	return out, nil
}

// discadorSSRF registra os endereços discados e conecta de fato no servidor
// httptest local, ignorando o IP validado (que é público e inalcançável no
// teste). Assim dá para provar qual IP a guarda mandou discar.
type discadorSSRF struct {
	destino   string
	mu        sync.Mutex
	enderecos []string
}

func (d *discadorSSRF) dial(ctx context.Context, _, addr string) (net.Conn, error) {
	d.mu.Lock()
	d.enderecos = append(d.enderecos, addr)
	d.mu.Unlock()
	var nd net.Dialer
	return nd.DialContext(ctx, "tcp", d.destino)
}

func (d *discadorSSRF) discados() []string {
	d.mu.Lock()
	defer d.mu.Unlock()
	return append([]string(nil), d.enderecos...)
}

// clientGuardadoTeste monta um client guardado com DNS e dial injetados.
func clientGuardadoTeste(base *http.Transport, resolver ipResolver, dial func(ctx context.Context, network, addr string) (net.Conn, error)) *http.Client {
	return &http.Client{
		Transport:     newSafeTransport(base, resolver, dial),
		CheckRedirect: safeCheckRedirect,
		Timeout:       5 * time.Second,
	}
}

func TestSafeClientRecusaLoopbackSemConectar(t *testing.T) {
	var hits atomic.Int64
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		hits.Add(1)
		_, _ = io.WriteString(w, "interno")
	}))
	defer srv.Close()

	client := NewSafeHTTPClient(5 * time.Second)
	for _, alvo := range []string{srv.URL + "/", "https://127.0.0.1/", "http://localhost/"} {
		resp, err := client.Get(alvo)
		if err == nil {
			resp.Body.Close()
			t.Errorf("GET %s deveria ser recusado", alvo)
			continue
		}
		if !errors.Is(err, ErrURLRecusadaSSRF) {
			t.Errorf("GET %s: erro deveria ser ErrURLRecusadaSSRF, foi %v", alvo, err)
		}
	}
	if hits.Load() != 0 {
		t.Errorf("servidor local recebeu %d requisições; a guarda deveria recusar antes de conectar", hits.Load())
	}
}

func TestRedirectParaInternoRecusado(t *testing.T) {
	var segredoHits atomic.Int64
	var srv *httptest.Server
	srv = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/":
			// Portal público (simulado) redirecionando para a rede interna.
			http.Redirect(w, r, srv.URL+"/segredo", http.StatusFound)
		case "/segredo":
			segredoHits.Add(1)
			_, _ = io.WriteString(w, "segredo")
		case "/final":
			_, _ = io.WriteString(w, "ok")
		case "/downgrade":
			// Redirect https->http para host público é aceito (portal
			// municipal http legítimo).
			http.Redirect(w, r, "http://portal.example.com/final", http.StatusFound)
		default:
			http.NotFound(w, r)
		}
	}))
	defer srv.Close()

	resolver := resolverSSRF{ips: map[string][]string{"portal.example.com": {"93.184.216.34"}}}
	discador := &discadorSSRF{destino: strings.TrimPrefix(srv.URL, "http://")}
	client := clientGuardadoTeste(nil, resolver, discador.dial)

	resp, err := client.Get("http://portal.example.com/")
	if err == nil {
		resp.Body.Close()
		t.Fatal("redirect para 127.0.0.1 deveria ser recusado")
	}
	if !errors.Is(err, ErrURLRecusadaSSRF) {
		t.Errorf("erro deveria ser ErrURLRecusadaSSRF, foi %v", err)
	}
	if segredoHits.Load() != 0 {
		t.Errorf("destino interno do redirect recebeu %d requisições", segredoHits.Load())
	}
	// Só o primeiro hop (IP público validado) foi discado.
	if got := discador.discados(); len(got) != 1 || got[0] != "93.184.216.34:80" {
		t.Errorf("endereços discados = %v, esperava só [93.184.216.34:80]", got)
	}

	// Downgrade para http público continua funcionando.
	resp, err = client.Get("http://portal.example.com/downgrade")
	if err != nil {
		t.Fatalf("redirect para http público deveria funcionar: %v", err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		t.Errorf("status = %d, esperava 200", resp.StatusCode)
	}
}

func TestSafeCheckRedirectLimiteEValidacao(t *testing.T) {
	mkReq := func(raw string) *http.Request {
		req, err := http.NewRequest(http.MethodGet, raw, nil)
		if err != nil {
			t.Fatalf("NewRequest(%s): %v", raw, err)
		}
		return req
	}
	if err := safeCheckRedirect(mkReq("https://portal.example.com/"), nil); err != nil {
		t.Errorf("redirect público recusado: %v", err)
	}
	if err := safeCheckRedirect(mkReq("http://portal.example.com/"), nil); err != nil {
		t.Errorf("redirect http público recusado: %v", err)
	}
	for _, alvo := range []string{"http://127.0.0.1/", "https://localhost/", "file:///etc/passwd", "https://169.254.169.254/"} {
		if err := safeCheckRedirect(mkReq(alvo), nil); !errors.Is(err, ErrURLRecusadaSSRF) {
			t.Errorf("redirect para %s: esperava ErrURLRecusadaSSRF, foi %v", alvo, err)
		}
	}
	via := make([]*http.Request, 10)
	if err := safeCheckRedirect(mkReq("https://portal.example.com/"), via); err == nil {
		t.Error("cadeia com 10 redirects deveria ser recusada")
	}
}

func TestDNSRebindingRecusado(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		_, _ = io.WriteString(w, "ok")
	}))
	defer srv.Close()
	destino := strings.TrimPrefix(srv.URL, "http://")

	// Hostname público resolvendo só para IPs internos: nada pode ser discado.
	for _, ips := range [][]string{
		{"127.0.0.1"},
		{"10.0.0.5", "169.254.169.254"},
		{"::1"},
		{"192.168.1.10"},
	} {
		resolver := resolverSSRF{ips: map[string][]string{"portal.example.com": ips}}
		discador := &discadorSSRF{destino: destino}
		client := clientGuardadoTeste(nil, resolver, discador.dial)
		resp, err := client.Get("http://portal.example.com/")
		if err == nil {
			resp.Body.Close()
			t.Errorf("DNS %v: requisição deveria ser recusada", ips)
			continue
		}
		if !errors.Is(err, ErrURLRecusadaSSRF) {
			t.Errorf("DNS %v: erro deveria ser ErrURLRecusadaSSRF, foi %v", ips, err)
		}
		if got := discador.discados(); len(got) != 0 {
			t.Errorf("DNS %v: discou %v, não deveria discar nada", ips, got)
		}
	}

	// Resposta mista: só o IP público é discado, direto (sem re-resolver).
	resolver := resolverSSRF{ips: map[string][]string{"portal.example.com": {"10.0.0.5", "93.184.216.34", "127.0.0.1"}}}
	discador := &discadorSSRF{destino: destino}
	client := clientGuardadoTeste(nil, resolver, discador.dial)
	resp, err := client.Get("http://portal.example.com/")
	if err != nil {
		t.Fatalf("DNS misto com IP público deveria funcionar: %v", err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		t.Errorf("status = %d, esperava 200", resp.StatusCode)
	}
	if got := discador.discados(); len(got) != 1 || got[0] != "93.184.216.34:80" {
		t.Errorf("endereços discados = %v, esperava só [93.184.216.34:80]", got)
	}
}

// certificadoTeste gera uma CA e um certificado de servidor para hostname,
// para provar que o TLS verifica o hostname original mesmo discando o IP.
func certificadoTeste(t *testing.T, hostname string) (tls.Certificate, *x509.CertPool) {
	t.Helper()
	caKey, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	caTpl := &x509.Certificate{
		SerialNumber:          big.NewInt(1),
		Subject:               pkix.Name{CommonName: "CA de teste SSRF"},
		NotBefore:             time.Now().Add(-time.Hour),
		NotAfter:              time.Now().Add(time.Hour),
		IsCA:                  true,
		KeyUsage:              x509.KeyUsageCertSign,
		BasicConstraintsValid: true,
	}
	caDER, err := x509.CreateCertificate(rand.Reader, caTpl, caTpl, &caKey.PublicKey, caKey)
	if err != nil {
		t.Fatal(err)
	}
	pool := x509.NewCertPool()
	if !pool.AppendCertsFromPEM(pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: caDER})) {
		t.Fatal("AppendCertsFromPEM falhou")
	}

	srvKey, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	srvTpl := &x509.Certificate{
		SerialNumber: big.NewInt(2),
		Subject:      pkix.Name{CommonName: hostname},
		DNSNames:     []string{hostname},
		NotBefore:    time.Now().Add(-time.Hour),
		NotAfter:     time.Now().Add(time.Hour),
		KeyUsage:     x509.KeyUsageDigitalSignature,
		ExtKeyUsage:  []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth},
	}
	srvDER, err := x509.CreateCertificate(rand.Reader, srvTpl, caTpl, &srvKey.PublicKey, caKey)
	if err != nil {
		t.Fatal(err)
	}
	return tls.Certificate{Certificate: [][]byte{srvDER, caDER}, PrivateKey: srvKey}, pool
}

func TestTLSVerificaHostnameOriginalDiscandoIP(t *testing.T) {
	cert, pool := certificadoTeste(t, "portal.example.com")
	srv := httptest.NewUnstartedServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		_, _ = io.WriteString(w, "ok")
	}))
	srv.TLS = &tls.Config{Certificates: []tls.Certificate{cert}}
	srv.StartTLS()
	defer srv.Close()

	resolver := resolverSSRF{ips: map[string][]string{
		"portal.example.com": {"93.184.216.34"},
		"outro.example.com":  {"93.184.216.34"},
	}}
	discador := &discadorSSRF{destino: strings.TrimPrefix(srv.URL, "https://")}
	base := &http.Transport{TLSClientConfig: &tls.Config{RootCAs: pool}}
	client := clientGuardadoTeste(base, resolver, discador.dial)

	// O certificado só vale para portal.example.com (sem SAN de IP): se o
	// ServerName fosse o IP discado, a verificação falharia.
	resp, err := client.Get("https://portal.example.com/")
	if err != nil {
		t.Fatalf("HTTPS com hostname original deveria verificar: %v", err)
	}
	resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		t.Errorf("status = %d, esperava 200", resp.StatusCode)
	}
	if got := discador.discados(); len(got) != 1 || got[0] != "93.184.216.34:443" {
		t.Errorf("endereços discados = %v, esperava só [93.184.216.34:443]", got)
	}

	// Hostname diferente do certificado continua sendo recusado.
	if resp, err := client.Get("https://outro.example.com/"); err == nil {
		resp.Body.Close()
		t.Error("certificado para outro hostname deveria ser recusado")
	}
}

func TestFaixasIPv6QueEmbutemIPv4(t *testing.T) {
	for _, ip := range []string{"::127.0.0.1", "::10.0.0.1", "::8.8.8.8", "::ffff:0:127.0.0.1", "::ffff:0:10.0.0.1", "::ffff:0:8.8.8.8"} {
		if IsPublicIP(net.ParseIP(ip)) {
			t.Errorf("IsPublicIP(%s) = true, esperava false (faixa que embute IPv4)", ip)
		}
		if err := ValidatePublicURL("https://["+ip+"]/", true); !errors.Is(err, ErrURLRecusadaSSRF) {
			t.Errorf("ValidatePublicURL([%s]): erro = %v, esperava recusa SSRF", ip, err)
		}
	}
}

func TestValidatePublicURLHostForaDoASCII(t *testing.T) {
	for _, raw := range []string{
		"https://１２７.０.０.１/",     // dígitos fullwidth
		"https://127。0。0。1/",     // ponto ideográfico
		"https://ｌｏｃａｌｈｏｓｔ/",     // localhost fullwidth
		"https://[::1%25lo0]/",   // zone ID
		"https://exemplo%2ecom/", // % no host
	} {
		if err := ValidatePublicURL(raw, true); !errors.Is(err, ErrURLRecusadaSSRF) {
			t.Errorf("ValidatePublicURL(%q): erro = %v, esperava recusa SSRF", raw, err)
		}
	}
	// Punycode legítimo continua aceito.
	if err := ValidatePublicURL("https://xn--exmple-cua.com/", true); err != nil {
		t.Errorf("punycode recusado: %v", err)
	}
}

func TestRedirectDowngradeHTTPSRecusado(t *testing.T) {
	via := []*http.Request{{URL: mustParseURL(t, "https://exemplo.com/")}}
	req := &http.Request{URL: mustParseURL(t, "http://exemplo.com/")}
	if err := safeCheckRedirect(req, via); !errors.Is(err, ErrURLRecusadaSSRF) {
		t.Errorf("downgrade https->http: erro = %v, esperava recusa SSRF", err)
	}
	// http -> http (portal municipal sem https) segue aceito.
	viaHTTP := []*http.Request{{URL: mustParseURL(t, "http://exemplo.com/")}}
	if err := safeCheckRedirect(req, viaHTTP); err != nil {
		t.Errorf("http->http recusado: %v", err)
	}
}

func mustParseURL(t *testing.T, raw string) *url.URL {
	t.Helper()
	u, err := url.Parse(raw)
	if err != nil {
		t.Fatalf("url.Parse(%q): %v", raw, err)
	}
	return u
}
