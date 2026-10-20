// Command godriver is the chaos driver for the Go SDK (net/http middleware),
// see ../../README.md.
//
//	godriver <api url>
package main

import (
	"bufio"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"strconv"
	"time"

	fencepost "github.com/fencepost-dev/fencepost/packages/sdk-go"
)

type request struct {
	ID int    `json:"id"`
	IP string `json:"ip"`
	UA string `json:"ua"`
}

func main() {
	envMs := func(name string) time.Duration {
		n, _ := strconv.Atoi(os.Getenv(name))
		return time.Duration(n) * time.Millisecond
	}
	fp := fencepost.New(fencepost.Config{Key: "fp_test_chaos", APIURL: os.Args[1], Mode: "enforce", OnError: "allow",
		KeepAliveInterval: envMs("CHAOS_KEEPALIVE_MS"), LicenseRetry: envMs("CHAOS_LICENSE_RETRY_MS")})
	defer fp.Close()
	reached := false
	h := fp.Middleware(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		reached = true
		w.Write([]byte("ok"))
	}))
	out := json.NewEncoder(os.Stdout)
	out.Encode(map[string]bool{"ready": true})

	in := bufio.NewScanner(os.Stdin)
	for in.Scan() {
		var req request
		if err := json.Unmarshal(in.Bytes(), &req); err != nil {
			continue
		}
		r := httptest.NewRequest(http.MethodGet, "https://shop.example/blog/post", nil)
		r.RemoteAddr = req.IP + ":40000"
		r.Header.Set("User-Agent", req.UA)
		r.Header.Set("Accept", "text/html")
		w := httptest.NewRecorder()
		reached = false
		t := time.Now()
		res := map[string]any{"id": req.ID}
		func() {
			defer func() {
				if p := recover(); p != nil {
					res["passed"], res["err"] = false, "panic"
				}
			}()
			h.ServeHTTP(w, r)
			res["passed"], res["status"] = reached, w.Code
		}()
		res["ms"] = float64(time.Since(t).Microseconds()) / 1000
		out.Encode(res)
	}
}
