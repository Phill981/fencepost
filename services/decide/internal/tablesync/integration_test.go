package tablesync

import (
	"context"
	"crypto/ed25519"
	"encoding/base64"
	"fmt"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/redis/go-redis/v9"
)

// TestIntegrationMinIORedis runs the publisher path against a real MinIO and
// a real Redis in Docker: publish + notify → applied; a newer bundle without
// a notification → picked up by the poll; a tampered bundle → last good
// kept; and, when uv is installed, the control plane's own publisher
// (fencepost-control tables publish) → applied by this decide code. Skipped
// without Docker or with -short.
//
//	TABLES_IT_MINIO_IMAGE  default minio/minio:latest (bitnami images work too)
//	TABLES_IT_REDIS_IMAGE  default redis:7-alpine
func TestIntegrationMinIORedis(t *testing.T) {
	if testing.Short() {
		t.Skip("integration test (Docker) skipped with -short")
	}
	if _, err := exec.LookPath("docker"); err != nil {
		t.Skip("docker not installed")
	}
	if err := exec.Command("docker", "info").Run(); err != nil {
		t.Skip("docker daemon not running")
	}
	minioImage := envOr("TABLES_IT_MINIO_IMAGE", "minio/minio:latest")
	redisImage := envOr("TABLES_IT_REDIS_IMAGE", "redis:7-alpine")
	const user, pass = "fpminio", "fpminio-secret"

	args := []string{"-e", "MINIO_ROOT_USER=" + user, "-e", "MINIO_ROOT_PASSWORD=" + pass}
	var cmd []string
	if !strings.Contains(minioImage, "bitnami") {
		cmd = []string{"server", "/data"}
	}
	s3Addr := runContainer(t, "fp-it-minio", minioImage, "9000", args, cmd...)
	redisAddr := runContainer(t, "fp-it-redis", redisImage, "6379", nil)

	if strings.Contains(minioImage, "bitnami") {
		// Bitnami's entrypoint starts MinIO, configures it, stops it and
		// starts it again; wait for the final start.
		waitFor(t, "minio setup", func() bool {
			out, _ := exec.Command("docker", "logs", "fp-it-minio").CombinedOutput()
			return strings.Contains(string(out), "** Starting MinIO **")
		})
	}
	ctx := context.Background()
	s3 := &S3{Endpoint: "http://" + s3Addr, Bucket: "fp-tables", AccessKey: user, SecretKey: pass, PathStyle: true,
		HTTP: &http.Client{Timeout: 10 * time.Second}}
	waitFor(t, "minio", func() bool {
		resp, err := s3.Do(ctx, http.MethodPut, "", nil, nil) // create the bucket
		if err != nil {
			return false
		}
		resp.Body.Close()
		return resp.StatusCode/100 == 2 || resp.StatusCode == http.StatusConflict
	})
	rdb := redis.NewClient(&redis.Options{Addr: redisAddr})
	defer rdb.Close()
	waitFor(t, "redis", func() bool { return rdb.Ping(ctx).Err() == nil })

	pub, priv, _ := ed25519.GenerateKey(nil)
	const pfx = "fencepost/tables/"
	put := func(seq int64, bots, pols []byte, tamper bool) {
		m := &Manifest{Format: Format, Seq: seq, PublishedAt: time.Now().UTC().Format(time.RFC3339), Sites: 1}
		dir := fmt.Sprintf("bundles/%d/", seq)
		m.Files.Bots, m.Files.Policies = FileFor(dir+"bots.json", bots), FileFor(dir+"policies.json", pols)
		if tamper {
			bots = append([]byte(nil), botsDoc("v-tampered")...)
		}
		must(t, s3.Put(ctx, pfx+m.Files.Bots.Key, bots, "application/json"))
		must(t, s3.Put(ctx, pfx+m.Files.Policies.Key, pols, "application/json"))
		env, err := Seal(m, priv)
		must(t, err)
		must(t, s3.Put(ctx, pfx+"latest.json", env, "application/json"))
	}

	store, prov := newStores(t)
	syncer := New(Config{S3: s3, Prefix: pfx, PublicKey: pub, Poll: time.Second}, store, prov)
	runCtx, cancel := context.WithCancel(ctx)
	defer cancel()
	ps := rdb.Subscribe(runCtx, "fencepost:tables")
	defer ps.Close()
	if _, err := ps.Receive(runCtx); err != nil { // subscription confirmed
		t.Fatal(err)
	}
	notify := make(chan string, 1)
	go func() {
		for msg := range ps.Channel() {
			select {
			case notify <- msg.Payload:
			default:
			}
		}
	}()
	go syncer.Run(runCtx, notify)
	waitSeq := func(seq int64, within time.Duration) time.Duration {
		t.Helper()
		start := time.Now()
		for time.Since(start) < within {
			if syncer.Seq() == seq {
				return time.Since(start)
			}
			time.Sleep(5 * time.Millisecond)
		}
		t.Fatalf("seq %d not applied within %v (have %d)", seq, within, syncer.Seq())
		return 0
	}

	put(1000, botsDoc("v-it-1"), policiesDoc("site_it", "enforce"), false)
	must(t, rdb.Publish(ctx, "fencepost:tables", "1000").Err())
	took := waitSeq(1000, 900*time.Millisecond) // faster than the 1 s poll: the notification did it
	t.Logf("notification → applied in %v", took)
	if store.Current().Version != "v-it-1" || prov.Get("site_it").DefaultMode != "enforce" {
		t.Fatalf("bundle 1000 not live: %s", store.Current().Version)
	}

	put(1001, botsDoc("v-it-2"), policiesDoc("site_it", "monitor"), false) // no notification
	waitSeq(1001, 3*time.Second)

	put(1002, botsDoc("v-it-3"), policiesDoc("site_it", "enforce"), true)
	must(t, rdb.Publish(ctx, "fencepost:tables", "1002").Err())
	time.Sleep(1500 * time.Millisecond)
	if syncer.Seq() != 1001 || store.Current().Version != "v-it-2" {
		t.Fatalf("tampered bundle applied: seq %d tables %s", syncer.Seq(), store.Current().Version)
	}

	t.Run("control plane publisher", func(t *testing.T) {
		controlPublisher(t, s3Addr, redisAddr, user, pass)
	})
}

// controlPublisher runs `fencepost-control tables publish` (SQLite, migrated
// with Alembic) against the same MinIO and Redis, and checks this decide code
// applies what it wrote.
func controlPublisher(t *testing.T, s3Addr, redisAddr, user, pass string) {
	if _, err := exec.LookPath("uv"); err != nil {
		t.Skip("uv not installed")
	}
	control, _ := filepath.Abs(filepath.Join("..", "..", "..", "..", "apps", "control"))
	seed := make([]byte, 32)
	for i := range seed {
		seed[i] = byte(i + 7)
	}
	priv := ed25519.NewKeyFromSeed(seed)
	env := append(os.Environ(),
		"FENCEPOST_ENV_FILE=",
		"FENCEPOST_ENVIRONMENT=test",
		"FENCEPOST_DATABASE_URL=sqlite+aiosqlite:///"+filepath.Join(t.TempDir(), "control.db"),
		"FENCEPOST_REDIS_URL=redis://"+redisAddr+"/0",
		"FENCEPOST_TABLES_S3_ENDPOINT=http://"+s3Addr,
		"FENCEPOST_TABLES_S3_BUCKET=fp-tables",
		"FENCEPOST_TABLES_S3_ACCESS_KEY="+user,
		"FENCEPOST_TABLES_S3_SECRET_KEY="+pass,
		"FENCEPOST_TABLES_S3_PREFIX=control/tables/",
		"FENCEPOST_TABLES_SIGNING_KEY="+base64.StdEncoding.EncodeToString(seed),
	)
	run := func(args ...string) string {
		c := exec.Command("uv", append([]string{"run", "--quiet"}, args...)...)
		c.Dir, c.Env = control, env
		out, err := c.CombinedOutput()
		if err != nil {
			t.Fatalf("%v: %v\n%s", args, err, out)
		}
		return string(out)
	}
	run("alembic", "upgrade", "head")

	s3 := &S3{Endpoint: "http://" + s3Addr, Bucket: "fp-tables", AccessKey: user, SecretKey: pass, PathStyle: true}
	store, prov := newStores(t)
	syncer := New(Config{S3: s3, Prefix: "control/tables/", PublicKey: priv.Public().(ed25519.PublicKey)}, store, prov)
	out := run("fencepost-control", "tables", "publish")
	if !strings.Contains(out, `"published": true`) {
		t.Fatalf("publish: %s", out)
	}
	if err := syncer.Sync(context.Background(), "control"); err != nil {
		t.Fatal(err)
	}
	if syncer.Seq() == 0 || !store.Published() || !strings.HasPrefix(store.Current().Version, "v") {
		t.Fatalf("control bundle not applied: seq %d tables %s", syncer.Seq(), store.Current().Version)
	}
	t.Logf("control plane bundle seq %d, tables %s, %d published sites", syncer.Seq(), store.Current().Version,
		prov.PublishedSites())
	if out := run("fencepost-control", "tables", "publish"); !strings.Contains(out, `"unchanged"`) {
		t.Errorf("a second publish must be skipped as unchanged: %s", out)
	}
}

func runContainer(t *testing.T, name, image, port string, args []string, cmd ...string) string {
	t.Helper()
	exec.Command("docker", "rm", "-f", "-v", name).Run()
	full := append([]string{"run", "-d", "--rm", "--name", name, "-p", "127.0.0.1::" + port}, args...)
	full = append(append(full, image), cmd...)
	if out, err := exec.Command("docker", full...).CombinedOutput(); err != nil {
		t.Skipf("docker run %s: %v: %s", image, err, out)
	}
	t.Cleanup(func() { exec.Command("docker", "rm", "-f", "-v", name).Run() })
	out, err := exec.Command("docker", "port", name, port).Output()
	if err != nil {
		t.Fatal(err)
	}
	addr := strings.TrimSpace(strings.Split(string(out), "\n")[0])
	if _, _, err := net.SplitHostPort(addr); err != nil {
		t.Fatalf("docker port %s: %q", name, out)
	}
	return addr
}

func waitFor(t *testing.T, what string, ok func() bool) {
	t.Helper()
	deadline := time.Now().Add(60 * time.Second)
	for time.Now().Before(deadline) {
		if ok() {
			return
		}
		time.Sleep(250 * time.Millisecond)
	}
	t.Fatalf("%s did not come up", what)
}

func must(t *testing.T, err error) {
	t.Helper()
	if err != nil {
		t.Fatal(err)
	}
}

func envOr(k, def string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return def
}
