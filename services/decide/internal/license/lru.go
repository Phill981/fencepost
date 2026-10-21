package license

import (
	"container/list"
	"time"
)

// lru is a fixed-capacity LRU of entitlement answers keyed by the SHA-256 of
// the secret key (never the key itself). Not safe for concurrent use: the
// KeyValidator mutex guards it.
type lru struct {
	cap   int
	order *list.List // front = most recently used
	items map[[32]byte]*list.Element
}

type lruItem struct {
	key [32]byte
	val keyEntry
}

func newLRU(capacity int) *lru {
	return &lru{cap: capacity, order: list.New(), items: map[[32]byte]*list.Element{}}
}

func (c *lru) len() int { return len(c.items) }

func (c *lru) get(k [32]byte) (keyEntry, bool) {
	el, ok := c.items[k]
	if !ok {
		return keyEntry{}, false
	}
	c.order.MoveToFront(el)
	return el.Value.(*lruItem).val, true
}

// put stores an entry; when full it evicts an expired entry from the cold
// end if there is one, else the least recently used.
func (c *lru) put(k [32]byte, v keyEntry, now time.Time) {
	if el, ok := c.items[k]; ok {
		el.Value.(*lruItem).val = v
		c.order.MoveToFront(el)
		return
	}
	if len(c.items) >= c.cap {
		victim := c.order.Back()
		for el, n := c.order.Back(), 0; el != nil && n < 16; el, n = el.Prev(), n+1 {
			if !now.Before(el.Value.(*lruItem).val.expires) {
				victim = el
				break
			}
		}
		if victim != nil {
			delete(c.items, victim.Value.(*lruItem).key)
			c.order.Remove(victim)
		}
	}
	c.items[k] = c.order.PushFront(&lruItem{key: k, val: v})
}
