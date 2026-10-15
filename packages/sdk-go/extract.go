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
}

// clientIP returns the socket peer, or the leftmost X-Forwarded-For entry
// when trustProxy is set. X-Forwarded-For is client-controlled: trusting it
// without a proxy in front lets anyone pick the IP the fast path verifies
// against a crawler's published ranges.
func clientIP(r *http.Request, trustProxy bool) string {
	if trustProxy {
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
func extract(r *http.Request, trustProxy bool) Features {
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
		IP:     clientIP(r, trustProxy),
		UA:     r.Header.Get("User-Agent"),
		Hdr:    hdr,
		Path:   requestPath(r),
		Method: method,
		Tok:    tokenFrom(r),
	}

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
