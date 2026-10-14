package ratelimit

import (
	"context"
	"testing"
	"time"
)

func TestMemoryCountsWithinMinute(t *testing.T) {
	m := NewMemory()
	now := time.Date(2026, 10, 14, 12, 0, 0, 0, time.UTC)
	m.now = func() time.Time { return now }

	ctx := context.Background()
	var last int
	for i := 0; i < 50; i++ {
		last = m.Hit(ctx, "site:1.2.3.4")
	}
	if last != 50 {
		t.Errorf("rate after 50 hits = %d, want 50", last)
	}
	if got := m.Hit(ctx, "site:other"); got != 1 {
		t.Errorf("independent key = %d, want 1", got)
	}
}

func TestMemorySlidingWindowDecaysAndResets(t *testing.T) {
	m := NewMemory()
	now := time.Date(2026, 10, 14, 12, 0, 0, 0, time.UTC)
	m.now = func() time.Time { return now }
	ctx := context.Background()

	for i := 0; i < 60; i++ {
		m.Hit(ctx, "k")
	}
	// 30 s into the next minute: previous bucket weighted by ~0.5.
	now = now.Add(90 * time.Second)
	got := m.Hit(ctx, "k")
	if got < 25 || got > 40 {
		t.Errorf("sliding estimate = %d, want roughly 31 (60*0.5 + 1)", got)
	}
	// Two full minutes idle: window resets.
	now = now.Add(3 * time.Minute)
	if got := m.Hit(ctx, "k"); got != 1 {
		t.Errorf("after idle = %d, want 1", got)
	}
}
