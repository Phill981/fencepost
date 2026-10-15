package wba

import (
	"encoding/base64"
	"errors"
	"fmt"
	"strconv"
	"strings"
)

// This file is a deliberately small RFC 8941 (Structured Field Values)
// implementation: just enough to parse Signature-Input, Signature and
// Signature-Agent and to re-serialize inner lists and items for the
// RFC 9421 signature base. Decimals are parsed but kept as their textual
// form; nothing in the Web Bot Auth profile uses them.

// Token is an sf-token bare item (kept distinct from a string because the
// two serialize differently).
type Token string

// Param is one key/value parameter. Values are string, Token, int64, bool,
// []byte or Decimal.
type Param struct {
	Key   string
	Value any
}

// Params is an ordered parameter list.
type Params []Param

// Get returns the value for key (last occurrence wins, as RFC 8941 requires
// duplicates to overwrite while keeping the first position).
func (p Params) Get(key string) (any, bool) {
	for i := len(p) - 1; i >= 0; i-- {
		if p[i].Key == key {
			return p[i].Value, true
		}
	}
	return nil, false
}

// Decimal is an sf-decimal kept verbatim.
type Decimal string

// Item is a bare item with parameters.
type Item struct {
	Value  any
	Params Params
}

// InnerList is a parenthesised list of items with parameters.
type InnerList struct {
	Items  []Item
	Params Params
}

// Member is one dictionary member: either an Item or an InnerList.
type Member struct {
	Key   string
	Item  *Item
	Inner *InnerList
}

// Dictionary is an ordered sf-dictionary.
type Dictionary []Member

// Get returns the member for key.
func (d Dictionary) Get(key string) (Member, bool) {
	for _, m := range d {
		if m.Key == key {
			return m, true
		}
	}
	return Member{}, false
}

var errSF = errors.New("wba: malformed structured field")

type sfParser struct {
	s string
	i int
}

func (p *sfParser) eof() bool { return p.i >= len(p.s) }
func (p *sfParser) peek() byte {
	if p.eof() {
		return 0
	}
	return p.s[p.i]
}
func (p *sfParser) skipSP() {
	for !p.eof() && p.s[p.i] == ' ' {
		p.i++
	}
}
func (p *sfParser) skipOWS() {
	for !p.eof() && (p.s[p.i] == ' ' || p.s[p.i] == '\t') {
		p.i++
	}
}
func (p *sfParser) fail(what string) error {
	return fmt.Errorf("%w: %s at offset %d", errSF, what, p.i)
}

// ParseDictionary parses an RFC 8941 dictionary (RFC 8941 §4.2.2).
func ParseDictionary(s string) (Dictionary, error) {
	p := &sfParser{s: s}
	p.skipSP()
	var d Dictionary
	if p.eof() {
		return nil, p.fail("empty dictionary")
	}
	for !p.eof() {
		key, err := p.parseKey()
		if err != nil {
			return nil, err
		}
		m := Member{Key: key}
		if p.peek() == '=' {
			p.i++
			if p.peek() == '(' {
				il, err := p.parseInnerList()
				if err != nil {
					return nil, err
				}
				m.Inner = &il
			} else {
				it, err := p.parseItem()
				if err != nil {
					return nil, err
				}
				m.Item = &it
			}
		} else {
			params, err := p.parseParams()
			if err != nil {
				return nil, err
			}
			m.Item = &Item{Value: true, Params: params}
		}
		replaced := false
		for j := range d {
			if d[j].Key == key {
				d[j] = m
				replaced = true
				break
			}
		}
		if !replaced {
			d = append(d, m)
		}
		p.skipOWS()
		if p.eof() {
			return d, nil
		}
		if p.peek() != ',' {
			return nil, p.fail("expected ','")
		}
		p.i++
		p.skipOWS()
		if p.eof() {
			return nil, p.fail("trailing ','")
		}
	}
	return d, nil
}

// ParseItem parses a whole field value as a single sf-item (RFC 8941 §4.2).
func ParseItem(s string) (Item, error) {
	p := &sfParser{s: s}
	p.skipSP()
	it, err := p.parseItem()
	if err != nil {
		return Item{}, err
	}
	p.skipSP()
	if !p.eof() {
		return Item{}, p.fail("trailing characters")
	}
	return it, nil
}

func (p *sfParser) parseInnerList() (InnerList, error) {
	var il InnerList
	if p.peek() != '(' {
		return il, p.fail("expected '('")
	}
	p.i++
	for !p.eof() {
		p.skipSP()
		if p.peek() == ')' {
			p.i++
			params, err := p.parseParams()
			if err != nil {
				return il, err
			}
			il.Params = params
			return il, nil
		}
		it, err := p.parseItem()
		if err != nil {
			return il, err
		}
		il.Items = append(il.Items, it)
		if c := p.peek(); c != ' ' && c != ')' {
			return il, p.fail("expected ' ' or ')' in inner list")
		}
	}
	return il, p.fail("unterminated inner list")
}

func (p *sfParser) parseItem() (Item, error) {
	v, err := p.parseBareItem()
	if err != nil {
		return Item{}, err
	}
	params, err := p.parseParams()
	if err != nil {
		return Item{}, err
	}
	return Item{Value: v, Params: params}, nil
}

func (p *sfParser) parseParams() (Params, error) {
	var ps Params
	for p.peek() == ';' {
		p.i++
		p.skipSP()
		key, err := p.parseKey()
		if err != nil {
			return nil, err
		}
		var v any = true
		if p.peek() == '=' {
			p.i++
			v, err = p.parseBareItem()
			if err != nil {
				return nil, err
			}
		}
		replaced := false
		for j := range ps {
			if ps[j].Key == key {
				ps[j].Value = v
				replaced = true
				break
			}
		}
		if !replaced {
			ps = append(ps, Param{Key: key, Value: v})
		}
	}
	return ps, nil
}

func isLCAlpha(c byte) bool { return c >= 'a' && c <= 'z' }
func isDigit(c byte) bool   { return c >= '0' && c <= '9' }
func isAlpha(c byte) bool   { return isLCAlpha(c) || (c >= 'A' && c <= 'Z') }

func isTChar(c byte) bool {
	if isAlpha(c) || isDigit(c) {
		return true
	}
	return strings.IndexByte("!#$%&'*+-.^_`|~", c) >= 0
}

func (p *sfParser) parseKey() (string, error) {
	c := p.peek()
	if !isLCAlpha(c) && c != '*' {
		return "", p.fail("bad key start")
	}
	start := p.i
	for !p.eof() {
		c := p.s[p.i]
		if isLCAlpha(c) || isDigit(c) || c == '_' || c == '-' || c == '.' || c == '*' {
			p.i++
			continue
		}
		break
	}
	return p.s[start:p.i], nil
}

func (p *sfParser) parseBareItem() (any, error) {
	c := p.peek()
	switch {
	case c == '-' || isDigit(c):
		return p.parseNumber()
	case c == '"':
		return p.parseString()
	case c == '*' || isAlpha(c):
		return p.parseToken()
	case c == ':':
		return p.parseBytes()
	case c == '?':
		return p.parseBool()
	default:
		return nil, p.fail("unexpected character")
	}
}

func (p *sfParser) parseNumber() (any, error) {
	start := p.i
	if p.peek() == '-' {
		p.i++
	}
	if !isDigit(p.peek()) {
		return nil, p.fail("expected digit")
	}
	dot := -1
	for !p.eof() {
		c := p.s[p.i]
		if isDigit(c) {
			p.i++
		} else if c == '.' && dot < 0 {
			dot = p.i
			p.i++
		} else {
			break
		}
	}
	num := p.s[start:p.i]
	digits := strings.TrimPrefix(num, "-")
	if dot < 0 {
		if len(digits) > 15 {
			return nil, p.fail("integer too long")
		}
		n, err := strconv.ParseInt(num, 10, 64)
		if err != nil {
			return nil, p.fail("bad integer")
		}
		return n, nil
	}
	intPart, frac, _ := strings.Cut(digits, ".")
	if len(intPart) > 12 || len(frac) == 0 || len(frac) > 3 {
		return nil, p.fail("bad decimal")
	}
	return Decimal(num), nil
}

func (p *sfParser) parseString() (string, error) {
	p.i++ // opening quote
	var b strings.Builder
	for !p.eof() {
		c := p.s[p.i]
		p.i++
		switch {
		case c == '\\':
			if p.eof() {
				return "", p.fail("dangling escape")
			}
			n := p.s[p.i]
			if n != '"' && n != '\\' {
				return "", p.fail("bad escape")
			}
			b.WriteByte(n)
			p.i++
		case c == '"':
			return b.String(), nil
		case c < 0x20 || c > 0x7e:
			return "", p.fail("bad string character")
		default:
			b.WriteByte(c)
		}
	}
	return "", p.fail("unterminated string")
}

func (p *sfParser) parseToken() (Token, error) {
	start := p.i
	p.i++
	for !p.eof() {
		c := p.s[p.i]
		if isTChar(c) || c == ':' || c == '/' {
			p.i++
			continue
		}
		break
	}
	return Token(p.s[start:p.i]), nil
}

func (p *sfParser) parseBytes() ([]byte, error) {
	p.i++ // opening colon
	end := strings.IndexByte(p.s[p.i:], ':')
	if end < 0 {
		return nil, p.fail("unterminated byte sequence")
	}
	enc := p.s[p.i : p.i+end]
	for i := 0; i < len(enc); i++ {
		c := enc[i]
		if !(isAlpha(c) || isDigit(c) || c == '+' || c == '/' || c == '=') {
			return nil, p.fail("bad base64 character")
		}
	}
	p.i += end + 1
	b, err := base64.StdEncoding.DecodeString(enc)
	if err != nil {
		// RFC 8941 lets parsers accept missing padding.
		b, err = base64.RawStdEncoding.DecodeString(strings.TrimRight(enc, "="))
		if err != nil {
			return nil, p.fail("bad base64")
		}
	}
	return b, nil
}

func (p *sfParser) parseBool() (bool, error) {
	p.i++
	switch p.peek() {
	case '1':
		p.i++
		return true, nil
	case '0':
		p.i++
		return false, nil
	}
	return false, p.fail("bad boolean")
}

// ---- serialization (RFC 8941 §4.1) ----

func serializeBare(v any) (string, error) {
	switch x := v.(type) {
	case int64:
		return strconv.FormatInt(x, 10), nil
	case int:
		return strconv.Itoa(x), nil
	case Decimal:
		return string(x), nil
	case string:
		var b strings.Builder
		b.WriteByte('"')
		for i := 0; i < len(x); i++ {
			c := x[i]
			if c < 0x20 || c > 0x7e {
				return "", fmt.Errorf("%w: unserializable string", errSF)
			}
			if c == '"' || c == '\\' {
				b.WriteByte('\\')
			}
			b.WriteByte(c)
		}
		b.WriteByte('"')
		return b.String(), nil
	case Token:
		return string(x), nil
	case []byte:
		return ":" + base64.StdEncoding.EncodeToString(x) + ":", nil
	case bool:
		if x {
			return "?1", nil
		}
		return "?0", nil
	}
	return "", fmt.Errorf("%w: unsupported value %T", errSF, v)
}

func serializeParams(ps Params) (string, error) {
	var b strings.Builder
	for _, p := range ps {
		b.WriteByte(';')
		b.WriteString(p.Key)
		if bv, ok := p.Value.(bool); ok && bv {
			continue
		}
		s, err := serializeBare(p.Value)
		if err != nil {
			return "", err
		}
		b.WriteByte('=')
		b.WriteString(s)
	}
	return b.String(), nil
}

// SerializeItem serializes a bare item with its parameters.
func SerializeItem(it Item) (string, error) {
	s, err := serializeBare(it.Value)
	if err != nil {
		return "", err
	}
	ps, err := serializeParams(it.Params)
	if err != nil {
		return "", err
	}
	return s + ps, nil
}

// SerializeInnerList serializes an inner list with its parameters.
func SerializeInnerList(il InnerList) (string, error) {
	var b strings.Builder
	b.WriteByte('(')
	for i, it := range il.Items {
		if i > 0 {
			b.WriteByte(' ')
		}
		s, err := SerializeItem(it)
		if err != nil {
			return "", err
		}
		b.WriteString(s)
	}
	b.WriteByte(')')
	ps, err := serializeParams(il.Params)
	if err != nil {
		return "", err
	}
	b.WriteString(ps)
	return b.String(), nil
}

func serializeMember(m Member) (string, error) {
	if m.Inner != nil {
		return SerializeInnerList(*m.Inner)
	}
	if m.Item != nil {
		return SerializeItem(*m.Item)
	}
	return "", fmt.Errorf("%w: empty member", errSF)
}
