package wba

import (
	"errors"
	"fmt"
	"strings"
)

// Request is the part of an HTTP request a signature can cover, as the
// decide service sees it: the customer's SDK forwards method, path,
// authority and selected header fields.
type Request struct {
	Method    string
	Scheme    string // "https" when empty
	Authority string // Host the customer's server saw
	Path      string // absolute path, optionally with "?query"
	// Headers are [name, value] pairs in arrival order. Repeated names are
	// combined per RFC 9421 §2.1 (trimmed values joined with ", ").
	Headers [][2]string
}

// header returns the combined value of a field, or ok=false when absent.
func (r Request) header(name string) (string, bool) {
	var vals []string
	for _, kv := range r.Headers {
		if strings.EqualFold(kv[0], name) {
			vals = append(vals, strings.TrimSpace(kv[1]))
		}
	}
	if len(vals) == 0 {
		return "", false
	}
	return strings.Join(vals, ", "), true
}

func (r Request) scheme() string {
	if r.Scheme == "" {
		return "https"
	}
	return strings.ToLower(r.Scheme)
}

// authority normalizes the Host per RFC 9421 §2.2.3: lower-cased, default
// port for the scheme removed.
func (r Request) authority() string {
	a := strings.ToLower(strings.TrimSpace(r.Authority))
	switch r.scheme() {
	case "https":
		a = strings.TrimSuffix(a, ":443")
	case "http":
		a = strings.TrimSuffix(a, ":80")
	}
	return a
}

func (r Request) pathQuery() (path, query string, hasQuery bool) {
	p := r.Path
	path, query, hasQuery = strings.Cut(p, "?")
	if path == "" {
		path = "/"
	}
	return path, query, hasQuery
}

// Signature is one labelled signature: the Signature-Input member plus the
// matching Signature bytes.
type Signature struct {
	Label      string
	Components []Item // covered component identifiers (sf-strings + params)
	Params     Params // created, expires, keyid, alg, tag, nonce, ...
	Sig        []byte
}

func (s Signature) intParam(k string) (int64, bool) {
	v, ok := s.Params.Get(k)
	if !ok {
		return 0, false
	}
	n, ok := v.(int64)
	return n, ok
}

func (s Signature) strParam(k string) (string, bool) {
	v, ok := s.Params.Get(k)
	if !ok {
		return "", false
	}
	str, ok := v.(string)
	return str, ok
}

// ParseSignatures pairs the Signature-Input and Signature dictionaries by
// label. Labels present in only one of the two are dropped; a malformed
// member is an error for the whole header (RFC 8941 parsing is all or
// nothing).
func ParseSignatures(sigInput, sig string) ([]Signature, error) {
	in, err := ParseDictionary(sigInput)
	if err != nil {
		return nil, fmt.Errorf("signature-input: %w", err)
	}
	sd, err := ParseDictionary(sig)
	if err != nil {
		return nil, fmt.Errorf("signature: %w", err)
	}
	var out []Signature
	for _, m := range in {
		if m.Inner == nil {
			return nil, fmt.Errorf("signature-input: member %q is not an inner list", m.Key)
		}
		comps := m.Inner.Items
		for _, c := range comps {
			if _, ok := c.Value.(string); !ok {
				return nil, fmt.Errorf("signature-input: member %q has a non-string component", m.Key)
			}
		}
		sm, ok := sd.Get(m.Key)
		if !ok {
			continue
		}
		if sm.Item == nil {
			return nil, fmt.Errorf("signature: member %q is not an item", m.Key)
		}
		b, ok := sm.Item.Value.([]byte)
		if !ok {
			return nil, fmt.Errorf("signature: member %q is not a byte sequence", m.Key)
		}
		out = append(out, Signature{Label: m.Key, Components: comps, Params: m.Inner.Params, Sig: b})
	}
	return out, nil
}

var errComponent = errors.New("wba: cannot build signature base")

// componentValue resolves one covered component against the request
// (RFC 9421 §2.1 for fields, §2.2 for derived components).
func componentValue(r Request, c Item) (string, error) {
	name := c.Value.(string)
	if strings.HasPrefix(name, "@") {
		if len(c.Params) > 0 {
			return "", fmt.Errorf("%w: unsupported parameters on %s", errComponent, name)
		}
		path, query, _ := r.pathQuery()
		switch name {
		case "@method":
			if r.Method == "" {
				return "", fmt.Errorf("%w: method unknown", errComponent)
			}
			return r.Method, nil
		case "@authority":
			if r.authority() == "" {
				return "", fmt.Errorf("%w: authority unknown", errComponent)
			}
			return r.authority(), nil
		case "@scheme":
			return r.scheme(), nil
		case "@path":
			return path, nil
		case "@query":
			return "?" + query, nil
		case "@request-target":
			if query != "" {
				return path + "?" + query, nil
			}
			return path, nil
		case "@target-uri":
			if r.authority() == "" {
				return "", fmt.Errorf("%w: authority unknown", errComponent)
			}
			u := r.scheme() + "://" + r.authority() + path
			if query != "" {
				u += "?" + query
			}
			return u, nil
		default:
			return "", fmt.Errorf("%w: unsupported derived component %s", errComponent, name)
		}
	}
	if name != strings.ToLower(name) {
		return "", fmt.Errorf("%w: component %q must be lower-case", errComponent, name)
	}
	val, ok := r.header(name)
	if !ok {
		return "", fmt.Errorf("%w: covered field %q not forwarded", errComponent, name)
	}
	for _, p := range c.Params {
		if p.Key != "key" {
			return "", fmt.Errorf("%w: unsupported parameter %q on %s", errComponent, p.Key, name)
		}
	}
	if kv, ok := c.Params.Get("key"); ok {
		key, ok := kv.(string)
		if !ok {
			return "", fmt.Errorf("%w: key parameter must be a string", errComponent)
		}
		d, err := ParseDictionary(val)
		if err != nil {
			return "", fmt.Errorf("%w: %s is not a dictionary", errComponent, name)
		}
		m, ok := d.Get(key)
		if !ok {
			return "", fmt.Errorf("%w: %s has no member %q", errComponent, name, key)
		}
		return serializeMember(m)
	}
	return val, nil
}

// SignatureBase builds the RFC 9421 §2.5 signature base: one line per
// covered component `"<id>": <value>` terminated by LF, then the
// `"@signature-params": <inner list>` line without a trailing LF. The
// signature-params value is the canonical RFC 8941 re-serialization of the
// parsed Signature-Input member.
func SignatureBase(r Request, s Signature) (string, error) {
	var b strings.Builder
	seen := make(map[string]bool, len(s.Components))
	for _, c := range s.Components {
		id, err := SerializeItem(c)
		if err != nil {
			return "", err
		}
		if seen[id] {
			return "", fmt.Errorf("%w: duplicate component %s", errComponent, id)
		}
		seen[id] = true
		if c.Value.(string) == "@signature-params" {
			return "", fmt.Errorf("%w: @signature-params cannot be covered", errComponent)
		}
		v, err := componentValue(r, c)
		if err != nil {
			return "", err
		}
		if strings.ContainsAny(v, "\r\n") {
			return "", fmt.Errorf("%w: newline in %s", errComponent, id)
		}
		b.WriteString(id)
		b.WriteString(": ")
		b.WriteString(v)
		b.WriteByte('\n')
	}
	params, err := SerializeInnerList(InnerList{Items: s.Components, Params: s.Params})
	if err != nil {
		return "", err
	}
	b.WriteString(`"@signature-params": `)
	b.WriteString(params)
	return b.String(), nil
}
