package fencepost

import (
	"net"
	"net/http"
	"net/url"
	"strings"
)

// selectedHeaders are forwarded to the decision API in this fixed order.
var selectedHeaders = []string{
	"accept",
	"accept-language",
	"accept-encoding",
	"referer",
	"sec-fetch-dest",
	"sec-fetch-mode",
	"sec-fetch-site",
	"sec-fetch-user",
	// Web Bot Auth (RFC 9421): forwarded verbatim so the decision API can
	// verify a signed crawler. Absent on ordinary traffic.
	"signature",
	"signature-input",
	"signature-agent",
	// Pay-per-crawl (beta): the price a crawler declares it will pay,
	// forwarded verbatim so the decision API can let it through.
	"crawler-max-price",
	"crawler-exact-price",
}

const (
	tokenHeader = "X-Fencepost-Token"
	tokenCookie = "_fencepost"
)

// Features is the compact feature set extracted from a request.
type Features struct {
	IP     string
	UA     string
	Hdr    [][2]string
	Path   string
	Method string
	// Tok is the solved challenge token (header or cookie), "" if absent.
	Tok string
	// Authority is the Host — set only for Web Bot Auth signed requests.
	Authority string
	// Query (without "?") — set only for Web Bot Auth signed requests.
	Query string
	// RefererHost is the cross-site Referer's host only ("" when none).
	RefererHost string
}

// ipPolicy is how the client IP is chosen: TrustedProxies when set
// (trust != nil), else the legacy TrustProxy switch.
type ipPolicy struct {
	trustProxy bool
	trust      *trustConfig
}

// clientIP applies TrustedProxies when configured. Otherwise (legacy) it is
// the socket peer, or the leftmost X-Forwarded-For entry when trustProxy is
// set. X-Forwarded-For is client-controlled: trusting its leftmost entry lets
// anyone pick the IP the fast path verifies against a crawler's ranges.
func clientIP(r *http.Request, p ipPolicy) string {
	if p.trust != nil {
		return p.trust.resolve(r.RemoteAddr, r.Header)
	}
	if p.trustProxy {
		if xff := r.Header.Get("X-Forwarded-For"); xff != "" {
			if left := strings.TrimSpace(strings.Split(xff, ",")[0]); left != "" {
				return left
			}
		}
	}
	host, _, err := net.SplitHostPort(r.RemoteAddr)
	if err != nil {
		return strings.TrimSpace(r.RemoteAddr)
	}
	return host
}

// requestPath is the escaped path, as the client sent it.
func requestPath(r *http.Request) string {
	if r.URL == nil {
		return "/"
	}
	p := r.URL.EscapedPath()
	if p == "" {
		return "/"
	}
	return p
}

func tokenFrom(r *http.Request) string {
	if t := r.Header.Get(tokenHeader); t != "" {
		return t
	}
	c, err := r.Cookie(tokenCookie)
	if err != nil || c.Value == "" {
		return ""
	}
	if v, err := url.PathUnescape(c.Value); err == nil {
		return v
	}
	return c.Value
}

// extract is behaviour 1: the compact feature set of the request.
func extract(r *http.Request, p ipPolicy) Features {
	hdr := make([][2]string, 0, len(selectedHeaders))
	for _, name := range selectedHeaders {
		// Repeated lines are joined with ", ", as RFC 9421 and fetch's
		// Headers.get both do.
		if vals := r.Header.Values(name); len(vals) > 0 {
			hdr = append(hdr, [2]string{name, strings.Join(vals, ", ")})
		}
	}

	method := strings.ToUpper(r.Method)
	if method == "" {
		method = http.MethodGet
	}

	f := Features{
		IP:     clientIP(r, p),
		UA:     r.Header.Get("User-Agent"),
		Hdr:    hdr,
		Path:   requestPath(r),
		Method: method,
		Tok:    tokenFrom(r),
	}
	requestHost := r.Header.Get("X-Forwarded-Host")
	if requestHost == "" {
		requestHost = r.Host
	}
	f.RefererHost = refererHost(r.Header.Get("Referer"), requestHost)

	// Only a signed request needs the host and query: the signature base
	// covers them. Everything else keeps sending the bare path (data
	// minimisation — query strings can carry personal parameters).
	if len(r.Header.Values("Signature-Input")) > 0 {
		f.Authority = r.Host
		if f.Authority == "" {
			f.Authority = r.Header.Get("X-Forwarded-Host")
		}
		if r.URL != nil {
			f.Query = r.URL.RawQuery
		}
	}
	return f
}

func headerValue(hdr [][2]string, name string) string {
	for _, h := range hdr {
		if h[0] == name {
			return h[1]
		}
	}
	return ""
}

// normalizeHost lowercases a host and drops a port, a trailing dot and a
// leading "www.". IPv6 literals keep their brackets.
func normalizeHost(h string) string {
	h = strings.ToLower(strings.TrimSpace(h))
	if strings.HasPrefix(h, "[") {
		end := strings.Index(h, "]")
		if end == -1 {
			return ""
		}
		h = h[:end+1]
	} else if i := strings.IndexByte(h, ':'); i != -1 {
		h = h[:i]
	}
	h = strings.TrimSuffix(h, ".")
	return strings.TrimPrefix(h, "www.")
}

// refererHost is the data-minimised Referer: only the HOST of a cross-site
// referer. "" when absent, unparsable, not http(s), or pointing at the
// request's own host. Path, query, fragment, userinfo, scheme and port are
// never kept — the same rule as the Node and Python SDKs.
func refererHost(referer, requestHost string) string {
	referer = strings.TrimSpace(referer)
	if referer == "" || len(referer) > 4096 {
		return ""
	}
	u, err := url.Parse(referer)
	if err != nil || (u.Scheme != "http" && u.Scheme != "https") {
		return ""
	}
	host := normalizeHost(u.Host)
	if host == "" || strings.ContainsAny(host, "@/ ") {
		return ""
	}
	// X-Forwarded-Host may carry a proxy chain: the first entry is the client's.
	first, _, _ := strings.Cut(requestHost, ",")
	if requestHost != "" && normalizeHost(first) == host {
		return ""
	}
	return host
}
