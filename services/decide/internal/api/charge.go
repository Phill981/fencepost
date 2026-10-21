package api

import (
	"context"
	"crypto/rand"
	"encoding/base32"
	"encoding/json"
	"net/http"
	"slices"
	"strings"
	"time"

	"github.com/fencepost-dev/fencepost/services/decide/internal/paycrawl"
	"github.com/fencepost-dev/fencepost/services/decide/internal/policy"
	"github.com/fencepost-dev/fencepost/services/decide/internal/score"
)

// Pay-per-crawl (beta) on the decide response.
//
// SDK compatibility: the shipped SDKs (node, python, go) only know the five
// verdicts allow|limit|cache|tarpit|block — Go and Node treat any other
// verdict as an invalid response and fail OPEN (the crawler would get the
// page for free), Python falls through to a pass. So decide never emits a
// "charge" verdict. A payment demand is sent as verdict "block" with status
// 402, which every SDK already enforces with the given status. The price
// headers travel in the additive `headers` map (and the explanation in
// `body`); today's SDKs ignore both fields, newer SDKs set them on the
// response. Charge outcomes carry ttl 0, and every SDK only caches a verdict
// whose ttl > 0, so each request reaches decide and is ledgered.

// ChargeInfo describes the pay-per-crawl evaluation of one request.
type ChargeInfo struct {
	// Outcome: charged | payment_required | would_charge | unverified.
	Outcome  string  `json:"outcome"`
	PriceUSD float64 `json:"price_usd"`
	Currency string  `json:"currency"`
	// OfferUSD is what the crawler declared (crawler-max-price or
	// crawler-exact-price), 0 when it declared nothing parseable.
	OfferUSD float64 `json:"offer_usd,omitempty"`
	// Beta is always true: nothing is settled, charged means "would be billed".
	Beta bool `json:"beta"`
	// Receipt is the ledger receipt id of a billable charge (also sent as
	// the crawler-receipt header); empty for every other outcome.
	Receipt string `json:"receipt,omitempty"`
}

// Ledger outcomes (also the crawl_ledger.outcome column values).
const (
	outcomeCharged         = "charged"
	outcomePaymentRequired = "payment_required"
	outcomeWouldCharge     = "would_charge"
	outcomeUnverified      = "unverified"
)

const paymentRequiredBody = "Payment required (Fencepost pay-per-crawl, beta).\n" +
	"This content is available to verified crawlers for the price in the crawler-price header.\n" +
	"Retry with crawler-exact-price set to that value, or with crawler-max-price at or above it.\n"

const signatureRequiredBody = "Paid access needs a Web Bot Auth signature (RFC 9421) that covers\n" +
	"@authority and @path and carries a nonce; a verified IP range alone cannot be billed.\n"

// chargeable reports whether the classified identity can be priced: verified
// (published IP range or Web Bot Auth) and a real, non-spoofed family.
func chargeable(res score.Result) bool {
	fam := strings.ToLower(res.Family)
	return res.Verified && fam != "" && fam != "unknown" && !strings.HasPrefix(fam, "spoofed:") &&
		policy.Chargeable(res.Group)
}

// applyCharge turns a policy "charge" decision into a concrete response and
// records a ledger row. dec.Action must be "charge" (PriceMicros > 0).
func (s *Server) applyCharge(
	ctx context.Context, resp *DecideResponse, dec policy.Decision, res score.Result,
	hdr map[string]string, site string, req *DecideRequest,
) {
	info := &ChargeInfo{
		PriceUSD: paycrawl.MicrosToUSD(dec.PriceMicros), Currency: "USD", Beta: true,
	}
	resp.Charge = info
	resp.TTL = 0 // never cached by an SDK: every request is priced and ledgered

	if !chargeable(res) {
		// Unidentified party: cannot bill, so the configured fallback applies.
		info.Outcome = outcomeUnverified
		resp.Verdict = dec.Fallback
		resp.Status = verdictStatus(dec.Fallback)
		resp.Reason += ";charge:unverified_fallback"
		resp.TTL = decideTTLSeconds // a fallback is an ordinary verdict
		if dec.Mode == "monitor" {
			resp.Status = http.StatusOK
		}
		s.ledger(ctx, site, req, res, dec, info, 0)
		return
	}

	ev := paycrawl.Evaluate(hdr, dec.PriceMicros)
	info.OfferUSD = paycrawl.MicrosToUSD(ev.OfferMicros)
	if ev.Outcome == paycrawl.Charged && !signed(res) {
		// Verified by IP range only: nobody is billable for this request
		// (no receipt), so a price header must not buy access. It gets the
		// payment demand, with a reason it can act on.
		ev.Outcome, ev.ErrorCode = paycrawl.PaymentRequired, paycrawl.ErrSignatureRequired
	}

	if dec.Mode == "monitor" {
		// Would-have-charged: report what enforcement would do, pass through,
		// set no headers (monitor never changes the response).
		info.Outcome = outcomeWouldCharge
		resp.Status = http.StatusOK
		if ev.Outcome == paycrawl.Charged {
			resp.Verdict = "allow"
			resp.Reason += ";charge:would_charge"
		} else {
			resp.Verdict = "block"
			resp.Reason += ";charge:would_require_payment"
		}
		s.ledger(ctx, site, req, res, dec, info, ev.OfferMicros)
		return
	}

	price := paycrawl.FormatPrice(dec.PriceMicros)
	if ev.Outcome == paycrawl.Charged {
		info.Outcome = outcomeCharged
		resp.Verdict = "allow"
		resp.Status = http.StatusOK
		resp.Charged = true
		resp.Reason += ";charge:charged"
		// Only a signed request reaches this branch (see above).
		info.Receipt = newReceiptID()
		resp.Headers = map[string]string{paycrawl.HeaderCharged: price, paycrawl.HeaderReceipt: info.Receipt}
	} else {
		info.Outcome = outcomePaymentRequired
		resp.Verdict = "block" // see the SDK compatibility note above
		resp.Status = http.StatusPaymentRequired
		resp.Reason += ";charge:payment_required"
		resp.Headers = map[string]string{paycrawl.HeaderPrice: price}
		if ev.ErrorCode != "" {
			resp.Headers[paycrawl.HeaderError] = ev.ErrorCode
		}
		resp.Body = paymentRequiredBody
		if ev.ErrorCode == paycrawl.ErrSignatureRequired {
			resp.Body += signatureRequiredBody
		}
	}
	s.ledger(ctx, site, req, res, dec, info, ev.OfferMicros)
}

// signed reports whether the identity was proven by a verified Web Bot Auth
// signature bound to this request (nonce, covered request target, a
// registered @authority: "wba:bound"), not only a published IP range or a
// reusable signature. Only a signed request can be charged, is billable and
// gets a receipt: an IP range names a network, a bound signature names the
// operator who agreed to the price for this very request.
func signed(res score.Result) bool {
	return res.Verified && slices.Contains(res.Evidence, "wba:verified") && slices.Contains(res.Evidence, "wba:bound")
}

// receiptEncoding is lower-case RFC 4648 base32 without padding: header-,
// URL- and CSV-safe, case-insensitive when read back.
var receiptEncoding = base32.NewEncoding("abcdefghijklmnopqrstuvwxyz234567").WithPadding(base32.NoPadding)

// newReceiptID returns "fpr_" + 120 random bits. It is generated once, at the
// charge, and stored in the ledger row, so the header, the ledger, the
// statement and its exports all carry the same id; it encodes nothing, so it
// cannot be guessed or derived from the request.
func newReceiptID() string {
	var b [15]byte
	_, _ = rand.Read(b[:]) // crypto/rand.Read never fails on supported platforms
	return paycrawl.ReceiptPrefix + receiptEncoding.EncodeToString(b[:])
}

// ledgerRow is one crawl_ledger row (infra/clickhouse/004_crawl_ledger.sql,
// receipt_id / signed / currency from 007_crawl_receipts.sql). No IP and no
// UA are stored; the family is the billing identity.
type ledgerRow struct {
	TS          string `json:"ts"`
	SiteID      string `json:"site_id"`
	RequestID   string `json:"request_id"`
	Route       string `json:"route"`
	Family      string `json:"family"`
	Group       string `json:"family_group"`
	Verified    uint8  `json:"verified"`
	Mode        string `json:"mode"`
	Outcome     string `json:"outcome"`
	PriceMicros int64  `json:"price_micros"`
	OfferMicros int64  `json:"offer_micros"`
	Rule        string `json:"rule"`
	SampleRate  int    `json:"sample_rate"`
	ReceiptID   string `json:"receipt_id"`
	Signed      uint8  `json:"signed"`
	Currency    string `json:"currency"`
}

func (s *Server) ledger(
	ctx context.Context, site string, req *DecideRequest, res score.Result, dec policy.Decision,
	info *ChargeInfo, offer int64,
) {
	if s.Ledger == nil {
		return
	}
	verified, sig := uint8(0), uint8(0)
	if res.Verified {
		verified = 1
	}
	if signed(res) {
		sig = 1
	}
	row, err := json.Marshal(ledgerRow{
		TS:     time.Now().UTC().Format("2006-01-02 15:04:05.000"),
		SiteID: site, RequestID: req.RID, Route: routePath(req.Path),
		Family: res.Family, Group: res.Group, Verified: verified, Mode: dec.Mode,
		Outcome: info.Outcome, PriceMicros: dec.PriceMicros,
		OfferMicros: offer, Rule: dec.Rule,
		SampleRate: 1, // every charge decision is ledgered, none sampled
		ReceiptID:  info.Receipt, Signed: sig, Currency: info.Currency,
	})
	if err != nil {
		return
	}
	s.Ledger.PushRegion(regionOf(ctx), []json.RawMessage{row}) // the site's own region only
}
