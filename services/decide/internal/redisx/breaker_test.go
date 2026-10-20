package redisx

import (
	"bufio"
	"context"
	"errors"
	"net"
	"strconv"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/redis/go-redis/v9"
)

// fakeRedis speaks just enough RESP for PING; frozen makes it read requests
// and never answer, like a paused container.
type fakeRedis struct {
	ln     net.Listener
	frozen atomic.Bool
}

func newFakeRedis(t *testing.T) *fakeRedis {
	t.Helper()
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	f := &fakeRedis{ln: ln}
	t.Cleanup(func() { ln.Close() })
	go func() {
		for {
			c, err := ln.Accept()
			if err != nil {
				return
			}
			go f.serve(c)
		}
	}()
	return f
}

func (f *fakeRedis) serve(c net.Conn) {
	defer c.Close()
	r := bufio.NewReader(c)
	for {
		args, err := readCommand(r)
		if err != nil {
			return
		}
		if f.frozen.Load() {
			continue
		}
		var reply string
		switch strings.ToUpper(args[0]) {
		case "HELLO":
			reply = "-ERR unknown command\r\n"
		case "PING":
			reply = "+PONG\r\n"
		default:
			reply = "+OK\r\n"
		}
		if _, err := c.Write([]byte(reply)); err != nil {
			return
		}
	}
}

func readCommand(r *bufio.Reader) ([]string, error) {
	line, err := r.ReadString('\n')
	if err != nil {
		return nil, err
	}
	n, err := strconv.Atoi(strings.TrimSpace(strings.TrimPrefix(line, "*")))
	if err != nil || n <= 0 {
		return nil, errors.New("bad array")
	}
	args := make([]string, 0, n)
	for range n {
		if _, err := r.ReadString('\n'); err != nil { // $len
			return nil, err
		}
		v, err := r.ReadString('\n')
		if err != nil {
			return nil, err
		}
		args = append(args, strings.TrimRight(v, "\r\n"))
	}
	return args, nil
}

func ping(rdb *redis.Client, budget time.Duration) (time.Duration, error) {
	ctx, cancel := context.WithTimeout(context.Background(), budget)
	defer cancel()
	t := time.Now()
	err := rdb.Ping(ctx).Err()
	return time.Since(t), err
}

func TestBreakerFailsFastWhileRedisIsFrozenAndRecovers(t *testing.T) {
	f := newFakeRedis(t)
	rdb := redis.NewClient(HotPathOptions(&redis.Options{Addr: f.ln.Addr().String(), Protocol: 2}))
	defer rdb.Close()
	b := NewBreaker("test", 5, 50*time.Millisecond)
	rdb.AddHook(b)

	if _, err := ping(rdb, time.Second); err != nil {
		t.Fatalf("healthy ping: %v", err)
	}

	f.frozen.Store(true)
	time.Sleep(MinOutage)
	for i := 0; i < 5; i++ {
		if d, err := ping(rdb, 5*time.Millisecond); err == nil || d > 100*time.Millisecond {
			t.Fatalf("frozen ping %d: %v after %v, want a deadline error", i, err, d)
		}
	}
	if !b.Open() || b.Trips() != 1 {
		t.Fatalf("breaker not open after 5 failures (open %v, trips %d)", b.Open(), b.Trips())
	}
	d, err := ping(rdb, 5*time.Millisecond)
	if !errors.Is(err, ErrOpen) || d > time.Millisecond {
		t.Fatalf("open breaker: %v after %v, want ErrOpen at once", err, d)
	}

	// After the cooldown calls go through again; still frozen, it reopens
	// after another threshold of failures.
	time.Sleep(60 * time.Millisecond)
	for i := 0; i < 5; i++ {
		if _, err := ping(rdb, 5*time.Millisecond); errors.Is(err, ErrOpen) || err == nil {
			t.Fatalf("half-open call %d: %v, want a real attempt that fails", i, err)
		}
	}
	if !b.Open() || b.Trips() != 2 {
		t.Fatalf("still frozen after the cooldown: must reopen (open %v, trips %d)", b.Open(), b.Trips())
	}

	// Redis answers again: the first call after the cooldown closes it.
	f.frozen.Store(false)
	time.Sleep(60 * time.Millisecond)
	if _, err := ping(rdb, time.Second); err != nil {
		t.Fatalf("recovered ping: %v", err)
	}
	if b.Open() {
		t.Fatal("breaker still open after a success")
	}
	// A healthy client with an occasional failure never trips.
	for range 20 {
		ping(rdb, time.Second)
	}
	if b.Trips() != 2 {
		t.Errorf("trips = %d after healthy traffic", b.Trips())
	}
}

func TestBreakerIgnoresRepliesCancellationAndShortHiccups(t *testing.T) {
	now := time.Unix(1000, 0)
	b := NewBreaker("test", 2, time.Second)
	b.now = func() time.Time { return now }
	b.lastSuccess.Store(now.UnixNano())
	for range 10 {
		b.record(redis.Nil)
		b.record(context.Canceled)
		b.record(nil)
	}
	if b.Open() {
		t.Fatal("misses, cancellations and successes must not open the breaker")
	}
	// A burst of failures right after a success is a hiccup, not an outage.
	for range 10 {
		b.record(context.DeadlineExceeded)
	}
	if b.Open() {
		t.Fatal("failures within MinOutage of a success must not open the breaker")
	}
	now = now.Add(MinOutage)
	b.record(errors.New("EOF"))
	if !b.Open() {
		t.Fatal("failures with no success for MinOutage must open the breaker")
	}
	now = now.Add(time.Second)
	if b.Open() {
		t.Fatal("cooldown over: calls must go through again")
	}
}
