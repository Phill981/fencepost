package tablesync

import (
	"bytes"
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"sort"
	"strings"
	"time"
)

// S3 is a minimal S3-compatible client (AWS Signature V4, GET and PUT of
// whole objects): enough for MinIO, Hetzner Object Storage, R2 or AWS S3
// without pulling an SDK into the hot-path binary.
type S3 struct {
	Endpoint  string // e.g. https://fsn1.your-objectstorage.com or http://127.0.0.1:9000
	Bucket    string
	Region    string // default us-east-1
	AccessKey string
	SecretKey string
	// PathStyle addresses objects as <endpoint>/<bucket>/<key>; false uses
	// <bucket>.<endpoint host>/<key>.
	PathStyle bool
	HTTP      *http.Client
	now       func() time.Time
}

// ErrNotFound is a 404 from the store.
var ErrNotFound = errors.New("tablesync: object not found")

const emptySHA256 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"

func (c *S3) client() *http.Client {
	if c.HTTP != nil {
		return c.HTTP
	}
	return http.DefaultClient
}

func (c *S3) objectURL(key string) (*url.URL, error) {
	u, err := url.Parse(strings.TrimRight(c.Endpoint, "/"))
	if err != nil || u.Host == "" {
		return nil, fmt.Errorf("tablesync: bad S3 endpoint %q", c.Endpoint)
	}
	path := "/" + strings.TrimLeft(key, "/")
	if c.PathStyle {
		path = "/" + c.Bucket + path
	} else {
		u.Host = c.Bucket + "." + u.Host
	}
	u.Path = strings.TrimRight(u.Path, "/") + path
	return u, nil
}

// Get fetches key. With etag set, a 304 returns notModified and no body.
func (c *S3) Get(ctx context.Context, key, etag string) (body []byte, newETag string, notModified bool, err error) {
	h := http.Header{}
	if etag != "" {
		h.Set("If-None-Match", etag)
	}
	resp, err := c.Do(ctx, http.MethodGet, key, nil, h)
	if err != nil {
		return nil, "", false, err
	}
	defer resp.Body.Close()
	switch {
	case resp.StatusCode == http.StatusNotModified:
		return nil, etag, true, nil
	case resp.StatusCode == http.StatusNotFound:
		return nil, "", false, ErrNotFound
	case resp.StatusCode != http.StatusOK:
		msg, _ := io.ReadAll(io.LimitReader(resp.Body, 512))
		return nil, "", false, fmt.Errorf("tablesync: GET %s: HTTP %d: %s", key, resp.StatusCode, bytes.TrimSpace(msg))
	}
	body, err = io.ReadAll(io.LimitReader(resp.Body, maxObjectBytes+1))
	if err != nil {
		return nil, "", false, err
	}
	if len(body) > maxObjectBytes {
		return nil, "", false, fmt.Errorf("tablesync: %s larger than %d bytes", key, maxObjectBytes)
	}
	return body, resp.Header.Get("ETag"), false, nil
}

// Put uploads body to key (used by tests and tooling; decide only reads).
func (c *S3) Put(ctx context.Context, key string, body []byte, contentType string) error {
	h := http.Header{}
	if contentType != "" {
		h.Set("Content-Type", contentType)
	}
	resp, err := c.Do(ctx, http.MethodPut, key, body, h)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	if resp.StatusCode/100 != 2 {
		msg, _ := io.ReadAll(io.LimitReader(resp.Body, 512))
		return fmt.Errorf("tablesync: PUT %s: HTTP %d: %s", key, resp.StatusCode, bytes.TrimSpace(msg))
	}
	return nil
}

// Do sends one signed request for key ("" addresses the bucket itself).
func (c *S3) Do(ctx context.Context, method, key string, body []byte, h http.Header) (*http.Response, error) {
	u, err := c.objectURL(key)
	if err != nil {
		return nil, err
	}
	req, err := http.NewRequestWithContext(ctx, method, u.String(), bytes.NewReader(body))
	if err != nil {
		return nil, err
	}
	for k, vs := range h {
		for _, v := range vs {
			req.Header.Add(k, v)
		}
	}
	payload := emptySHA256
	if len(body) > 0 {
		sum := sha256.Sum256(body)
		payload = hex.EncodeToString(sum[:])
	}
	now := time.Now
	if c.now != nil {
		now = c.now
	}
	region := c.Region
	if region == "" {
		region = "us-east-1"
	}
	t := now().UTC()
	req.Header.Set("X-Amz-Date", t.Format("20060102T150405Z"))
	req.Header.Set("X-Amz-Content-Sha256", payload)
	signed := map[string]string{
		"host":                 u.Host,
		"x-amz-content-sha256": payload,
		"x-amz-date":           t.Format("20060102T150405Z"),
	}
	req.Header.Set("Authorization", signV4(method, u.EscapedPath(), signed, payload, t, region, c.AccessKey, c.SecretKey))
	return c.client().Do(req)
}

// signV4 returns the Authorization header value for an S3 request whose
// signed headers (lower-case names) and payload hash are given.
func signV4(method, escapedPath string, headers map[string]string, payloadHash string, t time.Time,
	region, accessKey, secretKey string) string {
	names := make([]string, 0, len(headers))
	for k := range headers {
		names = append(names, k)
	}
	sort.Strings(names)
	var canonHeaders strings.Builder
	for _, k := range names {
		canonHeaders.WriteString(k + ":" + strings.TrimSpace(headers[k]) + "\n")
	}
	signedHeaders := strings.Join(names, ";")
	if escapedPath == "" {
		escapedPath = "/"
	}
	canonical := strings.Join([]string{method, escapedPath, "", canonHeaders.String(), signedHeaders, payloadHash}, "\n")
	date := t.Format("20060102")
	scope := date + "/" + region + "/s3/aws4_request"
	sum := sha256.Sum256([]byte(canonical))
	toSign := "AWS4-HMAC-SHA256\n" + t.Format("20060102T150405Z") + "\n" + scope + "\n" + hex.EncodeToString(sum[:])
	key := hmacSHA256([]byte("AWS4"+secretKey), date)
	key = hmacSHA256(key, region)
	key = hmacSHA256(key, "s3")
	key = hmacSHA256(key, "aws4_request")
	sig := hex.EncodeToString(hmacSHA256(key, toSign))
	return "AWS4-HMAC-SHA256 Credential=" + accessKey + "/" + scope + ", SignedHeaders=" + signedHeaders + ", Signature=" + sig
}

func hmacSHA256(key []byte, data string) []byte {
	m := hmac.New(sha256.New, key)
	m.Write([]byte(data))
	return m.Sum(nil)
}
