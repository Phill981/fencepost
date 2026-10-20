// Command basic is a stdlib net/http server protected by Fencepost.
//
//	FENCEPOST_KEY=fp_test_dev FENCEPOST_API_URL=http://localhost:8100 go run ./examples/basic
//	curl -A 'GPTBot/1.1' localhost:8080/blog/hello
package main

import (
	"flag"
	"fmt"
	"log"
	"net/http"
	"os"
	"strings"

	fencepost "github.com/fencepost-dev/fencepost/packages/sdk-go"
)

func main() {
	addr := flag.String("addr", ":8080", "listen address")
	mode := flag.String("mode", "enforce", "monitor | enforce | off")
	trusted := flag.String("trusted-proxies", "", "comma-separated TrustedProxies (e.g. loopback, private, cloudflare, 10.0.0.0/8)")
	flag.Parse()

	var trustedProxies []string
	if *trusted != "" {
		for _, e := range strings.Split(*trusted, ",") {
			trustedProxies = append(trustedProxies, strings.TrimSpace(e))
		}
	}

	fp := fencepost.New(fencepost.Config{
		Key:            os.Getenv("FENCEPOST_KEY"),
		Site:           "site_dev",
		Mode:           *mode,
		Routes:         []string{"/blog/:path*", "/docs/*"},
		OnError:        "allow-flagged",
		TrustedProxies: trustedProxies,
	})
	defer fp.Close()

	mux := http.NewServeMux()
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprintf(w, "hello from %s\n", r.URL.Path)
	})

	// fp.Middleware(mux) is all most apps need. This example uses Decide +
	// Apply instead so it can log every decision.
	handler := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		d := fp.Decide(r)
		log.Printf("%s %-14s ua=%-28q -> verdict=%-6s source=%-8s enforced=%-5v family=%q reason=%q",
			r.Method, r.URL.Path, trim(r.UserAgent(), 28), d.Verdict, d.Source, d.Enforced, d.Family, d.Reason)
		if fp.Apply(w, r, d) {
			return
		}
		mux.ServeHTTP(w, r)
	})

	log.Printf("listening on %s (mode %s)", *addr, *mode)
	log.Fatal(http.ListenAndServe(*addr, handler))
}

func trim(s string, n int) string {
	s = strings.TrimSpace(s)
	if len(s) > n {
		return s[:n]
	}
	return s
}
