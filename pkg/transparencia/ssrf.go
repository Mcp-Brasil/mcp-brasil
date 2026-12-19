package transparencia

// Proteção contra SSRF (Server-Side Request Forgery) do motor de transparência.
//
// Contexto (review do PR #59 no upstream): o parâmetro `url` livre informado
// pelo usuário chegava ao motor Go sem nenhuma checagem, e um
// `http://127.0.0.1` fez 99 requisições contra serviços locais. Como o motor
// roda embarcado (MCP/CLI/servidor HTTP), qualquer URL vinda de fora precisa
// ser tratada como não confiável.
//
// Defesa em profundidade, em três camadas:
//  1. ValidatePublicURL na entrada (OverrideURL do usuário exige HTTPS e
//     host público; ver DiscoverPortal e cmd/transparencia-go).
//  2. Transporte guardado (SafeTransport/NewSafeHTTPClient) em todos os
//     clients default criados internamente: valida esquema/host a cada
//     requisição (inclusive cada redirect) e só disca IPs públicos.
//  3. Dial guardado anti DNS-rebinding/TOCTOU: resolve o hostname, filtra
//     apenas IPs públicos e disca o IP já validado diretamente — nunca
//     resolve de novo no momento da conexão, então uma resposta DNS que
//     muda entre a checagem e o dial não consegue apontar para a rede
//     interna. No TLS, o ServerName continua sendo o hostname original.
//
// Exceção documentada: URLs de portais conhecidas dos dados internos do
// catálogo (397 portais municipais ainda são http) podem ser http — não são
// entrada do usuário. Mesmo assim elas passam pelo transporte guardado, ou
// seja, o IP final precisa ser público. Só a URL livre do usuário
// (OverrideURL) exige HTTPS.
//
// Clients injetados por quem chama, com transporte próprio (ex.: testes com
// httptest em 127.0.0.1), NÃO são alterados: quem injeta o transporte assume
// a política de rede. Todos os defaults internos, porém, são guardados.

import (
	"context"
	"crypto/tls"
	"errors"
	"fmt"
	"net"
	"net/http"
	"net/netip"
	"net/url"
	"strconv"
	"strings"
	"time"
)

// ErrURLRecusadaSSRF marca uma URL recusada pela guarda anti-SSRF.
var ErrURLRecusadaSSRF = errors.New("URL recusada pela proteção SSRF")

// faixasIPBloqueadas são as faixas que nunca podem ser destino de uma
// requisição do motor: loopback, rede privada, link-local (inclui o
// endpoint de metadados de nuvem 169.254.169.254), CGNAT, documentação,
// benchmarking, multicast/reservado e túneis IPv6 que embutem um IPv4
// (NAT64/Teredo/6to4 poderiam embutir um endereço interno).
var faixasIPBloqueadas = []netip.Prefix{
	// IPv4
	netip.MustParsePrefix("0.0.0.0/8"),       // "esta rede" (RFC 1122), inclui 0.0.0.0
	netip.MustParsePrefix("10.0.0.0/8"),      // privado (RFC 1918)
	netip.MustParsePrefix("100.64.0.0/10"),   // CGNAT (RFC 6598)
	netip.MustParsePrefix("127.0.0.0/8"),     // loopback
	netip.MustParsePrefix("169.254.0.0/16"),  // link-local (RFC 3927), metadados de nuvem
	netip.MustParsePrefix("172.16.0.0/12"),   // privado (RFC 1918)
	netip.MustParsePrefix("192.0.2.0/24"),    // documentação TEST-NET-1 (RFC 5737)
	netip.MustParsePrefix("192.168.0.0/16"),  // privado (RFC 1918)
	netip.MustParsePrefix("198.18.0.0/15"),   // benchmarking (RFC 2544)
	netip.MustParsePrefix("198.51.100.0/24"), // documentação TEST-NET-2 (RFC 5737)
	netip.MustParsePrefix("203.0.113.0/24"),  // documentação TEST-NET-3 (RFC 5737)
	netip.MustParsePrefix("224.0.0.0/4"),     // multicast
	netip.MustParsePrefix("240.0.0.0/4"),     // reservado (inclui 255.255.255.255)
	// IPv6
	netip.MustParsePrefix("::/128"),         // unspecified
	netip.MustParsePrefix("::1/128"),        // loopback
	netip.MustParsePrefix("64:ff9b::/96"),   // NAT64 (RFC 6052): embute IPv4
	netip.MustParsePrefix("64:ff9b:1::/48"), // NAT64 local (RFC 8215): embute IPv4
	netip.MustParsePrefix("100::/64"),       // discard-only (RFC 6666)
	netip.MustParsePrefix("2001::/32"),      // Teredo (RFC 4380): embute IPv4
	netip.MustParsePrefix("2001:2::/48"),    // benchmarking (RFC 5180)
	netip.MustParsePrefix("2001:db8::/32"),  // documentação (RFC 3849)
	netip.MustParsePrefix("2001:20::/28"),   // ORCHIDv2 (RFC 7343)
	netip.MustParsePrefix("2002::/16"),      // 6to4 (RFC 3056): embute IPv4
	netip.MustParsePrefix("fc00::/7"),       // unique local (RFC 4193)
	netip.MustParsePrefix("fe80::/10"),      // link-local
	netip.MustParsePrefix("ff00::/8"),       // multicast
}

// IsPublicIP informa se o IP é um endereço público roteável na internet,
// ou seja, um destino aceitável para as requisições do motor. Bloqueia
// loopback, privado (RFC 1918 + ULA), link-local, multicast, unspecified,
// CGNAT, documentação, benchmarking e reservados — incluindo as formas
// IPv4-mapped em IPv6 (::ffff:127.0.0.1 é tratado como 127.0.0.1).
func IsPublicIP(ip net.IP) bool {
	addr, ok := netip.AddrFromSlice(ip)
	if !ok {
		return false
	}
	return isPublicAddr(addr)
}

func isPublicAddr(addr netip.Addr) bool {
	addr = addr.Unmap().WithZone("")
	if !addr.IsValid() ||
		addr.IsUnspecified() ||
		addr.IsLoopback() ||
		addr.IsPrivate() ||
		addr.IsLinkLocalUnicast() ||
		addr.IsLinkLocalMulticast() ||
		addr.IsMulticast() ||
		addr.IsInterfaceLocalMulticast() {
		return false
	}
	for _, faixa := range faixasIPBloqueadas {
		if faixa.Contains(addr) {
			return false
		}
	}
	return true
}

// hostnameInterno informa se o hostname é um nome sabidamente interno/local,
// que nunca deve ser resolvido nem discado.
func hostnameInterno(host string) bool {
	h := strings.TrimSuffix(strings.ToLower(strings.TrimSpace(host)), ".")
	return h == "localhost" ||
		strings.HasSuffix(h, ".localhost") ||
		strings.HasSuffix(h, ".local") ||
		strings.HasSuffix(h, ".internal")
}

// pareceIPLiteralNaoCanonico detecta hosts só com rótulos numéricos/hex
// (ex.: 2130706433, 0x7f000001, 0177.0.0.1). Alguns resolvedores (glibc via
// cgo) interpretam essas formas como 127.0.0.1, então elas só são aceitas se
// forem um IP canônico público. Um hostname legítimo nunca tem TLD numérico.
func pareceIPLiteralNaoCanonico(host string) bool {
	for _, rotulo := range strings.Split(host, ".") {
		if rotulo == "" {
			return false
		}
		hex := strings.HasPrefix(rotulo, "0x") || strings.HasPrefix(rotulo, "0X")
		digitos := rotulo
		if hex {
			digitos = rotulo[2:]
			if digitos == "" {
				return false
			}
		}
		for _, c := range digitos {
			if c >= '0' && c <= '9' {
				continue
			}
			if hex && ((c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F')) {
				continue
			}
			return false
		}
	}
	return true
}

// ValidatePublicURL valida sintaticamente uma URL de destino: esquema
// http/https (somente https se requireHTTPS), host presente, sem
// credenciais embutidas, hostname não interno (localhost/*.local/
// *.internal) e IP literal público. A checagem de DNS (hostname que resolve
// para IP interno) acontece no dial do transporte guardado — validar a URL
// sozinha não basta contra DNS rebinding.
func ValidatePublicURL(raw string, requireHTTPS bool) error {
	raw = strings.TrimSpace(raw)
	if raw == "" {
		return fmt.Errorf("%w: URL vazia", ErrURLRecusadaSSRF)
	}
	u, err := url.Parse(raw)
	if err != nil {
		return fmt.Errorf("%w: URL inválida: %v", ErrURLRecusadaSSRF, err)
	}
	esquema := strings.ToLower(u.Scheme)
	if esquema != "http" && esquema != "https" {
		return fmt.Errorf("%w: esquema %q não permitido (apenas http/https)", ErrURLRecusadaSSRF, u.Scheme)
	}
	if requireHTTPS && esquema != "https" {
		return fmt.Errorf("%w: URL informada pelo usuário precisa ser https", ErrURLRecusadaSSRF)
	}
	if u.User != nil {
		return fmt.Errorf("%w: credenciais embutidas na URL não são permitidas", ErrURLRecusadaSSRF)
	}
	host := u.Hostname()
	if host == "" {
		return fmt.Errorf("%w: URL sem host", ErrURLRecusadaSSRF)
	}
	if porta := u.Port(); porta != "" {
		n, err := strconv.Atoi(porta)
		if err != nil || n < 1 || n > 65535 {
			return fmt.Errorf("%w: porta inválida %q", ErrURLRecusadaSSRF, porta)
		}
	}
	if hostnameInterno(host) {
		return fmt.Errorf("%w: host interno %q não é permitido", ErrURLRecusadaSSRF, host)
	}
	if ip := net.ParseIP(host); ip != nil {
		if !IsPublicIP(ip) {
			return fmt.Errorf("%w: IP %s não é público", ErrURLRecusadaSSRF, host)
		}
	} else if pareceIPLiteralNaoCanonico(host) {
		return fmt.Errorf("%w: host %q parece um IP em formato não canônico", ErrURLRecusadaSSRF, host)
	}
	return nil
}

// ipResolver abstrai a resolução DNS para permitir testes sem rede externa.
type ipResolver interface {
	LookupIPAddr(ctx context.Context, host string) ([]net.IPAddr, error)
}

// safeDialer disca apenas IPs públicos já validados (anti DNS-rebinding).
type safeDialer struct {
	resolver ipResolver
	// dialTCP disca o endereço IP:porta já validado; injetável em testes.
	dialTCP func(ctx context.Context, network, addr string) (net.Conn, error)
}

// enderecosPublicos resolve o host e devolve somente os IPs públicos, na
// ordem retornada pelo DNS. IP literal é validado diretamente, sem DNS.
func (d *safeDialer) enderecosPublicos(ctx context.Context, network, host string) ([]netip.Addr, error) {
	if hostnameInterno(host) {
		return nil, fmt.Errorf("%w: host interno %q não é permitido", ErrURLRecusadaSSRF, host)
	}
	if ip := net.ParseIP(host); ip != nil {
		addr, _ := netip.AddrFromSlice(ip)
		addr = addr.Unmap()
		if !isPublicAddr(addr) {
			return nil, fmt.Errorf("%w: IP %s não é público", ErrURLRecusadaSSRF, host)
		}
		return []netip.Addr{addr}, nil
	}
	if pareceIPLiteralNaoCanonico(host) {
		return nil, fmt.Errorf("%w: host %q parece um IP em formato não canônico", ErrURLRecusadaSSRF, host)
	}
	resolvidos, err := d.resolver.LookupIPAddr(ctx, host)
	if err != nil {
		return nil, err
	}
	var publicos []netip.Addr
	for _, r := range resolvidos {
		addr, ok := netip.AddrFromSlice(r.IP)
		if !ok {
			continue
		}
		addr = addr.Unmap().WithZone("")
		// Respeita a família pedida pela rede (tcp4/tcp6); "tcp" aceita ambas.
		if network == "tcp4" && !addr.Is4() {
			continue
		}
		if network == "tcp6" && !addr.Is6() {
			continue
		}
		if isPublicAddr(addr) {
			publicos = append(publicos, addr)
		}
	}
	if len(publicos) == 0 {
		return nil, fmt.Errorf("%w: host %q não resolve para nenhum IP público", ErrURLRecusadaSSRF, host)
	}
	return publicos, nil
}

// DialContext resolve, filtra IPs públicos e disca o IP validado
// diretamente (sem nova resolução, sem janela para rebinding).
func (d *safeDialer) DialContext(ctx context.Context, network, addr string) (net.Conn, error) {
	host, porta, err := net.SplitHostPort(addr)
	if err != nil {
		return nil, err
	}
	publicos, err := d.enderecosPublicos(ctx, network, host)
	if err != nil {
		return nil, err
	}
	var ultimoErro error
	for _, ip := range publicos {
		conn, err := d.dialTCP(ctx, network, net.JoinHostPort(ip.String(), porta))
		if err == nil {
			return conn, nil
		}
		ultimoErro = err
		if ctx.Err() != nil {
			break
		}
	}
	return nil, ultimoErro
}

// dialTLSContext disca o IP público validado e faz o handshake TLS com
// ServerName = hostname original (não o IP), com verificação de
// certificado padrão da configuração base.
func (d *safeDialer) dialTLSContext(baseTLS *tls.Config) func(ctx context.Context, network, addr string) (net.Conn, error) {
	return func(ctx context.Context, network, addr string) (net.Conn, error) {
		host, _, err := net.SplitHostPort(addr)
		if err != nil {
			return nil, err
		}
		conn, err := d.DialContext(ctx, network, addr)
		if err != nil {
			return nil, err
		}
		var cfg *tls.Config
		if baseTLS != nil {
			cfg = baseTLS.Clone()
		} else {
			cfg = &tls.Config{MinVersion: tls.VersionTLS12}
		}
		if cfg.ServerName == "" {
			// Hostname original: é contra ele que o certificado é verificado,
			// mesmo discando o IP validado diretamente.
			cfg.ServerName = host
		}
		if len(cfg.NextProtos) == 0 {
			cfg.NextProtos = []string{"h2", "http/1.1"}
		}
		tlsConn := tls.Client(conn, cfg)
		if err := tlsConn.HandshakeContext(ctx); err != nil {
			_ = conn.Close()
			return nil, err
		}
		return tlsConn, nil
	}
}

// safeTransport valida cada requisição antes de delegar ao transporte real.
type safeTransport struct {
	next http.RoundTripper
}

// RoundTrip recusa esquema fora de http/https, credenciais embutidas, host
// interno e IP literal não público antes de qualquer conexão. Hostnames são
// conferidos no dial guardado, após a resolução DNS.
func (t *safeTransport) RoundTrip(req *http.Request) (*http.Response, error) {
	if req.URL == nil {
		return nil, fmt.Errorf("%w: requisição sem URL", ErrURLRecusadaSSRF)
	}
	// Sem exigir https aqui: portais municipais conhecidos dos dados
	// internos podem ser http (ver exceção no topo do arquivo). Host/IP
	// interno é sempre recusado, em qualquer esquema.
	if err := ValidatePublicURL(req.URL.String(), false); err != nil {
		return nil, err
	}
	return t.next.RoundTrip(req)
}

// safeCheckRedirect limita a cadeia a 10 redirects e valida cada hop.
// Redirect para http é aceito (portais municipais http legítimos), mas
// redirect para host/IP interno é sempre recusado — e, mesmo se passasse,
// o RoundTrip e o dial guardado recusariam a conexão.
func safeCheckRedirect(req *http.Request, via []*http.Request) error {
	if len(via) >= 10 {
		return fmt.Errorf("%w: muitos redirects (máximo 10)", ErrURLRecusadaSSRF)
	}
	if err := ValidatePublicURL(req.URL.String(), false); err != nil {
		return fmt.Errorf("redirect recusado: %w", err)
	}
	return nil
}

// newSafeTransport monta o transporte guardado sobre uma cópia de base
// (ou do transporte padrão, se base for nil). Proxy, DialContext e
// DialTLSContext da base são substituídos de propósito: com proxy, quem
// resolve e disca o destino é o proxy, fora do alcance da guarda; com dial
// próprio, a checagem de IP público seria contornada. Os demais ajustes da
// base (pool, timeouts, TLS) são preservados.
func newSafeTransport(base *http.Transport, resolver ipResolver, dialTCP func(ctx context.Context, network, addr string) (net.Conn, error)) http.RoundTripper {
	var tr *http.Transport
	if base != nil {
		tr = base.Clone()
	} else if padrao, ok := http.DefaultTransport.(*http.Transport); ok {
		tr = padrao.Clone()
	} else {
		tr = &http.Transport{}
	}
	d := &safeDialer{resolver: resolver, dialTCP: dialTCP}
	tr.Proxy = nil
	tr.Dial = nil
	tr.DialTLS = nil
	tr.DialContext = d.DialContext
	tr.DialTLSContext = d.dialTLSContext(tr.TLSClientConfig)
	tr.ForceAttemptHTTP2 = true
	return &safeTransport{next: tr}
}

// SafeTransport devolve um http.RoundTripper guardado contra SSRF a partir
// de base (nil usa os padrões do http.DefaultTransport). Ver newSafeTransport
// para o que é preservado e o que é substituído.
func SafeTransport(base *http.Transport) http.RoundTripper {
	dialer := &net.Dialer{Timeout: 30 * time.Second, KeepAlive: 30 * time.Second}
	return newSafeTransport(base, net.DefaultResolver, dialer.DialContext)
}

// NewSafeHTTPClient cria um http.Client com transporte guardado contra SSRF
// e CheckRedirect que valida cada hop (máximo 10). É o client default de
// todos os conectores quando nenhum client é injetado por quem chama.
func NewSafeHTTPClient(timeout time.Duration) *http.Client {
	return &http.Client{
		Transport:     SafeTransport(nil),
		CheckRedirect: safeCheckRedirect,
		Timeout:       timeout,
	}
}

// clientComTransporteGuardado informa se o client usa o transporte guardado
// (ou seja, se a política anti-SSRF está ativa para ele).
func clientComTransporteGuardado(c *http.Client) bool {
	if c == nil {
		return false
	}
	_, ok := c.Transport.(*safeTransport)
	return ok
}

// garantirClientGuardado normaliza o client de entrada do DiscoverPortal:
// nil vira um client guardado novo; client com Transport nil (que usaria o
// http.DefaultTransport sem guarda) é clonado com transporte guardado, sem
// mutar o client de quem chamou. Client com transporte próprio injetado é
// devolvido como está — quem injeta assume a política de rede (testes com
// httptest em 127.0.0.1 dependem disso).
func garantirClientGuardado(c *http.Client, timeout time.Duration) *http.Client {
	if c == nil {
		return NewSafeHTTPClient(timeout)
	}
	if c.Transport == nil {
		clone := *c
		clone.Transport = SafeTransport(nil)
		if clone.CheckRedirect == nil {
			clone.CheckRedirect = safeCheckRedirect
		}
		return &clone
	}
	return c
}
