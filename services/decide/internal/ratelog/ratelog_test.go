package ratelog

import (
	"bytes"
	"log/slog"
	"strings"
	"testing"
	"time"
)

func TestWarnOncePerKeyPerInterval(t *testing.T) {
	var buf bytes.Buffer
	prev := slog.Default()
	slog.SetDefault(slog.New(slog.NewTextHandler(&buf, nil)))
	t.Cleanup(func() { slog.SetDefault(prev) })

	now := time.Unix(1_700_000_000, 0)
	l := New(10 * time.Second)
	l.now = func() time.Time { return now }

	for range 100 {
		l.Warn("ja4", "ja4: redis error", "err", "timeout")
	}
	l.Warn("behaviour", "behaviour: redis error")
	if got := strings.Count(buf.String(), "\n"); got != 2 {
		t.Fatalf("lines = %d, want one per key:\n%s", got, buf.String())
	}
	if l.Suppressed("ja4") != 99 || l.Suppressed("behaviour") != 0 {
		t.Fatalf("suppressed ja4=%d behaviour=%d", l.Suppressed("ja4"), l.Suppressed("behaviour"))
	}

	now = now.Add(9 * time.Second)
	l.Warn("ja4", "ja4: redis error")
	if strings.Count(buf.String(), "\n") != 2 {
		t.Fatal("logged again inside the interval")
	}

	buf.Reset()
	now = now.Add(time.Second)
	l.Warn("ja4", "ja4: redis error")
	out := buf.String()
	if !strings.Contains(out, "suppressed=100") || !strings.Contains(out, "total=102") {
		t.Fatalf("line after the interval = %q, want suppressed=100 total=102", out)
	}
	if l.Suppressed("ja4") != 0 {
		t.Fatal("counter not reset after a line")
	}
}
