package tablesync

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// The bundle in testdata/fixture was written by the control plane's
// publisher (apps/control tests/test_table_publisher.py checks it is still
// byte-for-byte what it produces): decide must open it.
func TestControlPlaneFixtureVerifies(t *testing.T) {
	dir := filepath.Join("testdata", "fixture")
	read := func(name string) []byte {
		b, err := os.ReadFile(filepath.Join(dir, name))
		if err != nil {
			t.Fatal(err)
		}
		return b
	}
	pub, err := ParsePublicKey(strings.TrimSpace(string(read("public_key.txt"))))
	if err != nil {
		t.Fatal(err)
	}
	f, s3 := newFakeS3(t)
	f.set(prefix+"latest.json", read("latest.json"))
	f.set(prefix+"bundles/1760000000000/bots.json", read("bots.json"))
	f.set(prefix+"bundles/1760000000000/policies.json", read("policies.json"))
	store, prov := newStores(t)
	s := New(Config{S3: s3, Prefix: prefix, PublicKey: pub}, store, prov)
	if err := s.Sync(context.Background(), "fixture"); err != nil {
		t.Fatal(err)
	}
	if s.Seq() != 1760000000000 || store.Current().Version != "v-fixture.1" || prov.Get("site_fixture").Version != 4 {
		t.Fatalf("fixture not applied: seq %d tables %s", s.Seq(), store.Current().Version)
	}
}
