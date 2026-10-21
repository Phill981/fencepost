// Package paycrawl implements the wire side of pay-per-crawl (beta): reading
// the price a crawler declares it will pay and writing the price / charged
// headers. Header names and the "USD 0.01" value format follow Cloudflare's
// published pay-per-crawl convention (the most established public one; there
// is no IETF standard for it — see services/decide/README.md for sources):
//
//	402 response   crawler-price: USD 0.01
//	request        crawler-max-price: USD 0.05     (ceiling, any price <= it)
//	request        crawler-exact-price: USD 0.01   (must equal the price)
//	200 response   crawler-charged: USD 0.01
//	402 response   crawler-error: InvalidCrawlerExactPrice
//	200 response   crawler-receipt: fpr_…     (Fencepost, not Cloudflare)
//
// Only one of the two request headers may be sent per request. Settlement
// (actually moving money) is out of scope: "charged" means "would be billed".
package paycrawl

import (
	"strconv"
	"strings"
)

// Header names (lowercase, as the decide request carries them).
const (
	HeaderPrice      = "crawler-price"
	HeaderMaxPrice   = "crawler-max-price"
	HeaderExactPrice = "crawler-exact-price"
	HeaderCharged    = "crawler-charged"
	HeaderError      = "crawler-error"
	// HeaderReceipt is Fencepost's own addition (no published convention has
	// one): the ledger receipt id of a billable (Web Bot Auth signed) charged
	// request. It uses the crawler- prefix so every shipped SDK forwards it
	// through its crawler-* response-header allowlist unchanged.
	HeaderReceipt = "crawler-receipt"
)

// ReceiptPrefix starts every receipt id.
const ReceiptPrefix = "fpr_"

// ErrInvalidExactPrice is the crawler-error value Cloudflare documents for an
// exact price that does not match. Other error codes are not published, so
// no other crawler-error value is emitted.
const ErrInvalidExactPrice = "InvalidCrawlerExactPrice"

// ErrSignatureRequired is Fencepost's crawler-error value for a payment
// intent from a crawler verified by its IP range only: an IP range names a
// network, not an operator who agreed to the price, so only a Web Bot Auth
// signed request can be charged (and let through for that charge).
const ErrSignatureRequired = "SignatureRequired"

// Outcome of evaluating a crawler's payment intent against a price.
type Outcome string

const (
	// Charged: the crawler declared it will pay at least the price.
	Charged Outcome = "charged"
	// PaymentRequired: no (valid) intent, or the intent is below the price.
	PaymentRequired Outcome = "payment_required"
)

// Result is the evaluation of one request.
type Result struct {
	Outcome      Outcome
	OfferMicros  int64  // what the crawler declared (0 = none / unparseable)
	ErrorCode    string // crawler-error value to send with the 402, "" for none
	BothDeclared bool   // sent max AND exact (not allowed)
}

// Evaluate compares the declared payment headers (lowercased names) with the
// price in micro-USD.
func Evaluate(headers map[string]string, priceMicros int64) Result {
	maxRaw, hasMax := headers[HeaderMaxPrice]
	exactRaw, hasExact := headers[HeaderExactPrice]
	switch {
	case hasMax && hasExact:
		return Result{Outcome: PaymentRequired, BothDeclared: true}
	case hasExact:
		offer, ok := ParsePrice(exactRaw)
		if !ok || offer != priceMicros {
			return Result{Outcome: PaymentRequired, OfferMicros: offer, ErrorCode: ErrInvalidExactPrice}
		}
		return Result{Outcome: Charged, OfferMicros: offer}
	case hasMax:
		offer, ok := ParsePrice(maxRaw)
		if !ok || offer < priceMicros {
			return Result{Outcome: PaymentRequired, OfferMicros: offer}
		}
		return Result{Outcome: Charged, OfferMicros: offer}
	default:
		return Result{Outcome: PaymentRequired}
	}
}

// ParsePrice reads "USD 0.01" (currency code, space, decimal amount) into
// micro-USD. A bare decimal ("0.01") is accepted as USD. Any other currency,
// a negative or non-numeric amount fails. Precision beyond 6 decimals is
// rounded.
func ParsePrice(v string) (int64, bool) {
	v = strings.TrimSpace(v)
	if cur, amt, ok := strings.Cut(v, " "); ok {
		if !strings.EqualFold(cur, "USD") {
			return 0, false
		}
		v = strings.TrimSpace(amt)
	}
	if v == "" || strings.ContainsAny(v, "eE+-") {
		return 0, false
	}
	f, err := strconv.ParseFloat(v, 64)
	if err != nil || f < 0 || f > 1e6 {
		return 0, false
	}
	return int64(f*1e6 + 0.5), true
}

// FormatPrice renders micro-USD as "USD 0.002": at least two decimals (the
// documented examples use "USD 0.01"), more only when the price needs them.
// Whether third-party crawlers accept sub-cent precision is NOT verified.
func FormatPrice(micros int64) string {
	if micros < 0 {
		micros = 0
	}
	s := strconv.FormatFloat(float64(micros)/1e6, 'f', 6, 64)
	s = strings.TrimRight(s, "0")
	if dot := strings.IndexByte(s, '.'); dot >= 0 && len(s)-dot-1 < 2 {
		s += strings.Repeat("0", 2-(len(s)-dot-1))
	}
	return "USD " + s
}

// MicrosToUSD converts back for JSON / ledger output.
func MicrosToUSD(micros int64) float64 {
	return float64(micros) / 1e6
}
