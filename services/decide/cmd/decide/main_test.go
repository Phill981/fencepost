package main

import (
	"slices"
	"testing"
)

func TestInsecureDefaults(t *testing.T) {
	cases := []struct {
		jwt, tok string
		want     []string
	}{
		{devJWTSecret, devInternalToken, []string{"FENCEPOST_JWT_SECRET", "INTERNAL_TOKEN"}},
		{"", "tok-1", []string{"FENCEPOST_JWT_SECRET"}},
		{"from-vault", devInternalToken, []string{"INTERNAL_TOKEN"}},
		{"from-vault", "tok-1", nil},
	}
	for _, c := range cases {
		if got := insecureDefaults(c.jwt, c.tok); !slices.Equal(got, c.want) {
			t.Errorf("insecureDefaults(%q, %q) = %v, want %v", c.jwt, c.tok, got, c.want)
		}
	}
	if devEnvironments["production"] || !devEnvironments["test"] {
		t.Error("devEnvironments must allow dev/test only")
	}
}
