// Package chaos is the plan's chaos test (build plan §11: "chaos test in CI
// that kills the PoP mid-request"): every SDK runs against a fake decision
// API that is killed, hangs, stalls, answers garbage or resets connections,
// and must fail open within its timeout. See README.md.
package chaos

import (
	"encoding/base64"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"time"
)

// Modes of the fake PoP's /v1/decide (and /v1/events).
const (
	ModeOK      = "ok"      // a valid decision (block in monitor mode, ttl 0)
	ModeKill    = "kill"    // read the request, then SIGKILL the whole process
	ModeHang    = "hang"    // read the request, never answer
	ModeSlow    = "slow"    // answer correctly after 200 ms
	ModeStall   = "stall"   // send status + headers + half a body, then nothing
	ModeGarbage = "garbage" // 200 application/json with random bytes
	ModeBadJSON = "badjson" // 200, valid JSON of the wrong shape
	ModeHTTP500 = "http500" // 500 with an HTML error page
	ModeReset   = "reset"   // read the request, close with RST
)

// okDecision is a monitor-mode block with ttl 0: the SDK must call decide for
// every request (nothing cached) and still pass the request (monitor).
const okDecision = `{"verdict":"block","score":95,"family":"unknown","verified":false,"ttl":0,` +
	`"reason":"chaos:ok","status":403,"mode":"monitor"}`

// Tables served to the SDKs: no families, so no request is settled by the
// local fast path and every one reaches decide.
const tablesDoc = `{"version":"v-chaos","families":[],"search_engines":[]}`

// PoP is the fake decision API.
type PoP struct {
	mode    atomic.Value // string
	licMode atomic.Value // "ok" | "hang" | "503"
	hbMode  atomic.Value // the mode of /v1/heartbeat, set apart from decide's
	hits    sync.Map     // path -> *atomic.Int64
}

func (p *PoP) count(path string) {
	v, _ := p.hits.LoadOrStore(path, new(atomic.Int64))
	v.(*atomic.Int64).Add(1)
}

func fakeJWT() string {
	enc := base64.RawURLEncoding
	payload, _ := json.Marshal(map[string]any{"site": "site_chaos", "plan": "growth", "region": "eu",
		"tables": "v-chaos", "exp": time.Now().Add(24 * time.Hour).Unix()})
	return enc.EncodeToString([]byte(`{"alg":"HS256","typ":"JWT"}`)) + "." + enc.EncodeToString(payload) + ".c2ln"
}

func (p *PoP) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	path := r.URL.Path
	switch {
	case path == "/_chaos":
		if m := r.URL.Query().Get("mode"); m != "" {
			p.mode.Store(m)
		}
		if m := r.URL.Query().Get("license"); m != "" {
			p.licMode.Store(m)
		}
		if m := r.URL.Query().Get("hb"); m != "" {
			p.hbMode.Store(m)
		}
		hits := map[string]int64{}
		p.hits.Range(func(k, v any) bool { hits[k.(string)] = v.(*atomic.Int64).Load(); return true })
		json.NewEncoder(w).Encode(map[string]any{"mode": p.mode.Load(), "hits": hits})
		return
	case path == "/healthz":
		io.WriteString(w, `{"ok":true}`)
		return
	}
	p.count(path)
	switch {
	case path == "/v1/license":
		switch p.licMode.Load() {
		case "hang":
			<-r.Context().Done()
			return
		case "503":
			http.Error(w, `{"error":"entitlements unavailable"}`, http.StatusServiceUnavailable)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		fmt.Fprintf(w, `{"jwt":%q,"tables":"v-chaos"}`, fakeJWT())
	case strings.HasPrefix(path, "/v1/tables/"):
		w.Header().Set("Content-Type", "application/json")
		w.Header().Set("X-Fencepost-Tables", "v-chaos")
		io.WriteString(w, tablesDoc)
	case path == "/v1/decide" || path == "/v1/events":
		io.Copy(io.Discard, r.Body)
		mode, _ := p.mode.Load().(string)
		p.misbehave(w, r, mode, path == "/v1/events")
	case path == "/v1/heartbeat":
		io.Copy(io.Discard, r.Body)
		mode, _ := p.hbMode.Load().(string)
		p.misbehave(w, r, mode, true)
	default:
		http.NotFound(w, r)
	}
}

func (p *PoP) misbehave(w http.ResponseWriter, r *http.Request, mode string, events bool) {
	switch mode {
	case ModeKill:
		// The request is read, the response never starts: the PoP dies with
		// the request in flight (and every later connection is refused).
		syscall.Kill(os.Getpid(), syscall.SIGKILL)
		select {}
	case ModeHang:
		<-r.Context().Done()
	case ModeSlow:
		time.Sleep(200 * time.Millisecond)
		p.ok(w, events)
	case ModeStall:
		conn, buf := hijack(w)
		if conn == nil {
			return
		}
		buf.WriteString("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 400\r\n\r\n{\"verdict\":\"bl")
		buf.Flush()
		// Hold the connection until the client gives up.
		io.Copy(io.Discard, conn)
		conn.Close()
	case ModeGarbage:
		w.Header().Set("Content-Type", "application/json")
		w.Write([]byte("\x00\xffnot json at all \x1b[31m}{]["))
	case ModeBadJSON:
		w.Header().Set("Content-Type", "application/json")
		io.WriteString(w, `{"verdict":"explode","score":"high","ttl":-5,"status":"teapot","mode":7}`)
	case ModeHTTP500:
		w.Header().Set("Content-Type", "text/html")
		w.WriteHeader(http.StatusInternalServerError)
		io.WriteString(w, "<html><body><h1>502 Bad Gateway</h1></body></html>")
	case ModeReset:
		conn, _ := hijack(w)
		if conn == nil {
			return
		}
		if tc, ok := conn.(*net.TCPConn); ok {
			tc.SetLinger(0) // close sends RST instead of FIN
		}
		conn.Close()
	default:
		p.ok(w, events)
	}
}

func (p *PoP) ok(w http.ResponseWriter, events bool) {
	if events { // events (202) and heartbeats (204) carry no body
		w.WriteHeader(http.StatusAccepted)
		return
	}
	w.Header().Set("Content-Type", "application/json")
	io.WriteString(w, okDecision)
}

func hijack(w http.ResponseWriter) (net.Conn, *bufioWriter) {
	hj, ok := w.(http.Hijacker)
	if !ok {
		return nil, nil
	}
	conn, rw, err := hj.Hijack()
	if err != nil {
		return nil, nil
	}
	return conn, &bufioWriter{rw.Writer}
}

type bufioWriter struct {
	w interface {
		WriteString(string) (int, error)
		Flush() error
	}
}

func (b *bufioWriter) WriteString(s string) { b.w.WriteString(s) }
func (b *bufioWriter) Flush()               { b.w.Flush() }

// ServePoP runs the fake PoP on addr until the process dies. It is the body
// of the PoP child process (see TestMain).
func ServePoP(addr, mode, licMode string) {
	p := &PoP{}
	p.mode.Store(mode)
	p.licMode.Store(licMode)
	ln, err := net.Listen("tcp", addr)
	if err != nil {
		log.Fatalf("chaos pop: %v", err)
	}
	fmt.Println("listening", ln.Addr())
	log.Fatal(http.Serve(ln, p))
}
