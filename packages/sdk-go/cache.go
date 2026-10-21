package fencepost

import (
	"container/list"
	"sync"
	"time"
)

// verdictCache is a bounded LRU with per-entry TTL, keyed by client (ip +
// ua) and route (method + normalised path).
type verdictCache struct {
	mu    sync.Mutex
	max   int
	ll    *list.List
	items map[string]*list.Element
	now   func() time.Time
}

type cacheEntry struct {
	key       string
	value     verdictInfo
	expiresAt time.Time
}

func newVerdictCache(max int, now func() time.Time) *verdictCache {
	if max <= 0 {
		max = 10_000
	}
	return &verdictCache{max: max, ll: list.New(), items: make(map[string]*list.Element), now: now}
}

// cacheKey: the decision API's answer depends on the path (route rules and
// their mode, honeypots, challenge and charge routes) but not on the query,
// so a verdict for "/" is never reused for "/blog/x" while repeat requests
// for one page stay cached.
func cacheKey(ip, ua, method, path string) string {
	return ip + "\x00" + ua + "\x00" + method + "\x00" + path
}

func (c *verdictCache) get(key string) (verdictInfo, bool) {
	c.mu.Lock()
	defer c.mu.Unlock()
	el, ok := c.items[key]
	if !ok {
		return verdictInfo{}, false
	}
	e := el.Value.(*cacheEntry)
	if !c.now().Before(e.expiresAt) {
		c.ll.Remove(el)
		delete(c.items, key)
		return verdictInfo{}, false
	}
	c.ll.MoveToFront(el)
	return e.value, true
}

func (c *verdictCache) set(key string, v verdictInfo, ttlSeconds int) {
	if ttlSeconds <= 0 {
		return
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	exp := c.now().Add(time.Duration(ttlSeconds) * time.Second)
	if el, ok := c.items[key]; ok {
		e := el.Value.(*cacheEntry)
		e.value, e.expiresAt = v, exp
		c.ll.MoveToFront(el)
		return
	}
	if c.ll.Len() >= c.max {
		if oldest := c.ll.Back(); oldest != nil {
			c.ll.Remove(oldest)
			delete(c.items, oldest.Value.(*cacheEntry).key)
		}
	}
	c.items[key] = c.ll.PushFront(&cacheEntry{key: key, value: v, expiresAt: exp})
}

func (c *verdictCache) len() int {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.ll.Len()
}
