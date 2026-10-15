package paycrawl

import "testing"

func TestParsePrice(t *testing.T) {
	cases := []struct {
		in   string
		want int64
		ok   bool
	}{
		{"USD 0.01", 10_000, true},
		{"usd 0.002", 2_000, true},
		{"  USD   1.00 ", 1_000_000, true},
		{"0.05", 50_000, true},
		{"EUR 0.01", 0, false},
		{"USD -0.01", 0, false},
		{"USD 1e-3", 0, false},
		{"USD abc", 0, false},
		{"", 0, false},
		{"USD ", 0, false},
	}
	for _, c := range cases {
		got, ok := ParsePrice(c.in)
		if got != c.want || ok != c.ok {
			t.Errorf("ParsePrice(%q) = %d,%v want %d,%v", c.in, got, ok, c.want, c.ok)
		}
	}
}

func TestFormatPrice(t *testing.T) {
	cases := map[int64]string{
		10_000:    "USD 0.01",
		2_000:     "USD 0.002",
		500_000:   "USD 0.50",
		1_000_000: "USD 1.00",
		1_234:     "USD 0.001234",
	}
	for in, want := range cases {
		if got := FormatPrice(in); got != want {
			t.Errorf("FormatPrice(%d) = %q, want %q", in, got, want)
		}
		if back, ok := ParsePrice(FormatPrice(in)); !ok || back != in {
			t.Errorf("round trip %d -> %q -> %d", in, FormatPrice(in), back)
		}
	}
}

func TestEvaluate(t *testing.T) {
	const price = 2_000 // USD 0.002
	cases := []struct {
		name    string
		hdr     map[string]string
		outcome Outcome
		errCode string
		both    bool
	}{
		{"no intent", map[string]string{}, PaymentRequired, "", false},
		{"max above price", map[string]string{HeaderMaxPrice: "USD 0.01"}, Charged, "", false},
		{"max equal price", map[string]string{HeaderMaxPrice: "USD 0.002"}, Charged, "", false},
		{"max below price", map[string]string{HeaderMaxPrice: "USD 0.001"}, PaymentRequired, "", false},
		{"max unparseable", map[string]string{HeaderMaxPrice: "lots"}, PaymentRequired, "", false},
		{"exact match", map[string]string{HeaderExactPrice: "USD 0.002"}, Charged, "", false},
		{"exact mismatch", map[string]string{HeaderExactPrice: "USD 0.01"}, PaymentRequired, ErrInvalidExactPrice, false},
		{"both declared", map[string]string{HeaderExactPrice: "USD 0.002", HeaderMaxPrice: "USD 1"}, PaymentRequired, "", true},
	}
	for _, c := range cases {
		r := Evaluate(c.hdr, price)
		if r.Outcome != c.outcome || r.ErrorCode != c.errCode || r.BothDeclared != c.both {
			t.Errorf("%s: got %+v", c.name, r)
		}
	}
}
