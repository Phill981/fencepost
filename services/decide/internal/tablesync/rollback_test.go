package tablesync

import (
	"context"
	"crypto/ed25519"
	"errors"
	"fmt"
	"testing"
	"time"
)

// publishManifest is publish with extra manifest fields.
func publishManifest(t *testing.T, f *fakeS3, priv ed25519.PrivateKey, seq int64, bots, pols []byte, edit func(*Manifest)) {
	t.Helper()
	m := &Manifest{Format: Format, Seq: seq, PublishedAt: time.Now().UTC().Format(time.RFC3339), Sites: 1}
	dir := fmt.Sprintf("bundles/%d/", seq)
	m.Files.Bots = FileFor(dir+"bots.json", bots)
	m.Files.Policies = FileFor(dir+"policies.json", pols)
	edit(m)
	f.set(prefix+m.Files.Bots.Key, bots)
	f.set(prefix+m.Files.Policies.Key, pols)
	env, err := Seal(m, priv)
	if err != nil {
		t.Fatal(err)
	}
	f.set(prefix+"latest.json", env)
}

// Regression (audit M6): after a restart, an older validly signed bundle
// served by the store is a rollback and must be refused.
func TestRollbackRefusedAcrossRestart(t *testing.T) {
	ctx := context.Background()
	f, s3 := newFakeS3(t)
	pub, priv := keys(t)
	dir := t.TempDir()
	cfg := Config{S3: s3, Prefix: prefix, PublicKey: pub, CacheDir: dir}

	// Capture an old signed bundle, then publish and apply a newer one.
	publish(t, f, priv, 100, botsDoc("v-old"), policiesDoc("site_a", "monitor"))
	f.mu.Lock()
	old := map[string][]byte{}
	for k, v := range f.objects {
		old[k] = v
	}
	f.mu.Unlock()
	publish(t, f, priv, 200, botsDoc("v-new"), policiesDoc("site_a", "enforce"))
	store, prov := newStores(t)
	if err := New(cfg, store, prov).Sync(ctx, "t"); err != nil || store.Current().Version != "v-new" {
		t.Fatalf("apply new: %v %s", err, store.Current().Version)
	}

	// The attacker restores the old objects; decide restarts.
	for k, v := range old {
		f.set(k, v)
	}
	store2, prov2 := newStores(t)
	s2 := New(cfg, store2, prov2)
	if s2.Floor() != 200 {
		t.Fatalf("persisted floor = %d, want 200", s2.Floor())
	}
	if err := s2.Sync(ctx, "boot"); !errors.Is(err, ErrStale) {
		t.Fatalf("rollback after restart: err %v, want ErrStale", err)
	}
	if store2.Current().Version == "v-old" {
		t.Fatal("old bundle applied after restart")
	}
	// The same (newest) bundle re-applies after a restart.
	publish(t, f, priv, 200, botsDoc("v-new"), policiesDoc("site_a", "enforce"))
	if err := s2.Sync(ctx, "t"); err != nil || store2.Current().Version != "v-new" {
		t.Fatalf("re-apply newest: %v %s", err, store2.Current().Version)
	}
}

func TestExpiredOrForeignEnvironmentManifestRefused(t *testing.T) {
	ctx := context.Background()
	f, s3 := newFakeS3(t)
	pub, priv := keys(t)
	store, prov := newStores(t)
	s := New(Config{S3: s3, Prefix: prefix, PublicKey: pub, Environment: "production"}, store, prov)

	publishManifest(t, f, priv, 10, botsDoc("v-exp"), policiesDoc("a", "enforce"), func(m *Manifest) {
		m.NotAfter = time.Now().Add(-time.Hour).UTC().Format(time.RFC3339)
	})
	if err := s.Sync(ctx, "t"); !errors.Is(err, ErrExpired) {
		t.Errorf("expired manifest: err %v", err)
	}
	publishManifest(t, f, priv, 11, botsDoc("v-stg"), policiesDoc("a", "enforce"), func(m *Manifest) {
		m.NotAfter = time.Now().Add(time.Hour).UTC().Format(time.RFC3339)
		m.Environment = "staging"
	})
	if err := s.Sync(ctx, "t"); !errors.Is(err, ErrEnvironment) {
		t.Errorf("staging manifest in production: err %v", err)
	}
	publishManifest(t, f, priv, 12, botsDoc("v-ok"), policiesDoc("a", "enforce"), func(m *Manifest) {
		m.NotAfter = time.Now().Add(time.Hour).UTC().Format(time.RFC3339)
		m.Environment = "production"
	})
	if err := s.Sync(ctx, "t"); err != nil || store.Current().Version != "v-ok" {
		t.Errorf("valid manifest: %v %s", err, store.Current().Version)
	}
}
