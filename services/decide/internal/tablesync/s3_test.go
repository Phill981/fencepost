package tablesync

import (
	"testing"
	"time"
)

// The "GET Object" example of the AWS Signature V4 documentation
// (examplebucket, test.txt, Range: bytes=0-9).
func TestSignV4AWSExample(t *testing.T) {
	ts := time.Date(2013, 5, 24, 0, 0, 0, 0, time.UTC)
	got := signV4("GET", "/test.txt", map[string]string{
		"host":                 "examplebucket.s3.amazonaws.com",
		"range":                "bytes=0-9",
		"x-amz-content-sha256": emptySHA256,
		"x-amz-date":           "20130524T000000Z",
	}, emptySHA256, ts, "us-east-1", "AKIAIOSFODNN7EXAMPLE", "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY")
	want := "AWS4-HMAC-SHA256 Credential=AKIAIOSFODNN7EXAMPLE/20130524/us-east-1/s3/aws4_request, " +
		"SignedHeaders=host;range;x-amz-content-sha256;x-amz-date, " +
		"Signature=f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41"
	if got != want {
		t.Errorf("signature mismatch:\n got %s\nwant %s", got, want)
	}
}

func TestObjectURL(t *testing.T) {
	c := &S3{Endpoint: "https://fsn1.example.com/", Bucket: "b", PathStyle: true}
	u, _ := c.objectURL("fencepost/tables/latest.json")
	if u.String() != "https://fsn1.example.com/b/fencepost/tables/latest.json" {
		t.Errorf("path style: %s", u)
	}
	c.PathStyle = false
	u, _ = c.objectURL("x/y.json")
	if u.String() != "https://b.fsn1.example.com/x/y.json" {
		t.Errorf("virtual host: %s", u)
	}
	if _, err := (&S3{Endpoint: "not a url"}).objectURL("k"); err == nil {
		t.Error("bad endpoint accepted")
	}
}
