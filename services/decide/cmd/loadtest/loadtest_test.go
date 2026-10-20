package main

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"testing"
	"time"
)

const botsJSON = "../../../../packages/bots/bots.json"

// TestMixAgainstInProcess checks that every class of the mix is what it
// claims to be against the in-process decide: signed agents verify by
// signature, bots from their ranges verify, browsers stay unknown.
func TestMixAgainstInProcess(t *testing.T) {
	ctx := context.Background()
	p, err := startInProcess(ctx, botsJSON, "", 10*time.Millisecond, 0)
	if err != nil {
		t.Fatal(err)
	}
	defer p.Close()
	bots, err := botClaims(botsJSON)
	if err != nil {
		t.Fatal(err)
	}
	post := func(body []byte) map[string]any {
		req, _ := http.NewRequest(http.MethodPost, p.URL+"/v1/decide", bytes.NewReader(body))
		req.Header.Set("Authorization", "Bearer "+p.JWT)
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		defer resp.Body.Close()
		var out map[string]any
		if err := json.NewDecoder(resp.Body).Decode(&out); err != nil {
			t.Fatal(err)
		}
		return out
	}
	only := func(class string) *Mix {
		cum, err := parseMix(class + "=1")
		if err != nil {
			t.Fatal(err)
		}
		return newMix(cum, 1, 100, bots, p.Signer, "site_dev")
	}

	_, body := only(classSigned).Next(1)
	if out := post(body); out["verified"] != true || out["family"] != "openai:chatgpt-user" {
		t.Errorf("signed: %v", out)
	}
	m := only(classBot)
	verified := 0
	for i := range 60 {
		_, body := m.Next(uint64(i))
		if post(body)["verified"] == true {
			verified++
		}
	}
	if verified == 0 || verified == 60 {
		t.Errorf("bot class: %d/60 verified, want a mix of verified and spoofed/unverifiable", verified)
	}
	_, body = only(classHuman).Next(2)
	if out := post(body); out["family"] != "unknown" || out["verified"] == true {
		t.Errorf("human: %v", out)
	}
	if _, err := parseMix("robot=1"); err == nil {
		t.Error("unknown class accepted")
	}
}
