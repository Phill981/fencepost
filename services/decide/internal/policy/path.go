package policy

import (
	"strings"
	"unicode/utf8"
)

// Path normalisation for rule matching.
//
// Every path rule (policy routes and their modes, charge routes, challenge
// routes, honeypots) matches against NormalizePath(request path), never the
// raw value, so the spellings a web framework routes to the same handler
// cannot dodge a rule:
//
//   - query and fragment are cut ("/pricing?x" matches "/pricing");
//   - percent-escapes are decoded when their bytes form valid UTF-8
//     ("/%62log/x" is "/blog/x"), except %2F (/), %3F (?), %23 (#), %25 (%)
//     and control characters (00-1F, 7F); every escape left encoded
//     (including bytes that are not valid UTF-8) is written with upper-case
//     hex, a malformed escape ("%zz") stays as it is, and a raw control or
//     non-UTF-8 byte is percent-encoded;
//   - runs of "/" collapse ("//blog///x" is "/blog/x");
//   - "." and ".." segments are resolved ("/x/../blog/y" is "/blog/y"),
//     never above the root;
//   - a trailing "/" is kept ("/blog/" stays "/blog/").
//
// Case is not folded here: matching is case-insensitive unless the site sets
// case_sensitive_paths (see Policy.CaseSensitivePaths and MatchPatternFold).
//
// These are the rules of the SDKs' shared vectors (packages/testdata/
// paths.json, "normalize"; copied to testdata/paths.json here until both
// branches are merged, then the test should read the shared file). SDKs send
// the normalised path for unsigned requests and the exact raw path for
// requests carrying a Web Bot Auth signature; decide verifies the signature
// over the path as received and normalises it (idempotently) before every
// rule match.
func NormalizePath(raw string) string {
	p := raw
	if i := strings.IndexAny(p, "?#"); i >= 0 {
		p = p[:i]
	}
	if p == "" {
		return "/"
	}
	if pathIsClean(p) {
		return p // the common case: no allocation
	}
	p = decodePath(p)

	trailing := strings.HasSuffix(p, "/")
	segs := strings.Split(p, "/")
	out := make([]string, 0, len(segs))
	for i, s := range segs {
		switch s {
		case "":
			continue
		case ".":
			if i == len(segs)-1 {
				trailing = true
			}
			continue
		case "..":
			if len(out) > 0 {
				out = out[:len(out)-1]
			}
			if i == len(segs)-1 {
				trailing = true
			}
			continue
		}
		out = append(out, s)
	}
	if len(out) == 0 {
		return "/"
	}
	res := "/" + strings.Join(out, "/")
	if trailing {
		res += "/"
	}
	return res
}

// pathIsClean reports whether p is already in normal form: absolute, no
// escapes, no empty, "." or ".." segments.
func pathIsClean(p string) bool {
	if p[0] != '/' {
		return false
	}
	for i := 0; i < len(p); i++ {
		if c := p[i]; c < 0x20 || c == 0x7f || c >= utf8.RuneSelf && !utf8.ValidString(p) {
			return false
		}
		switch p[i] {
		case '%':
			return false
		case '/':
			rest := p[i+1:]
			if strings.HasPrefix(rest, "/") || rest == "." || rest == ".." ||
				strings.HasPrefix(rest, "./") || strings.HasPrefix(rest, "../") {
				return false
			}
		}
	}
	return true
}

func unhex(c byte) (byte, bool) {
	switch {
	case c >= '0' && c <= '9':
		return c - '0', true
	case c >= 'a' && c <= 'f':
		return c - 'a' + 10, true
	case c >= 'A' && c <= 'F':
		return c - 'A' + 10, true
	}
	return 0, false
}

// keepEncoded are decoded bytes that would change the path's structure (or
// are control characters) and therefore stay percent-encoded.
func keepEncoded(b byte) bool {
	return b < 0x20 || b == 0x7f || b == '/' || b == '?' || b == '#' || b == '%'
}

const upperHex = "0123456789ABCDEF"

func writeEscaped(b *strings.Builder, v byte) {
	b.WriteByte('%')
	b.WriteByte(upperHex[v>>4])
	b.WriteByte(upperHex[v&15])
}

// decodePath decodes percent-escapes whose bytes form valid UTF-8 (except
// the keepEncoded ones), writes every escape it keeps with upper-case hex,
// leaves malformed escapes ("%zz", a lone "%") as they are and
// percent-encodes raw control bytes and raw bytes that are not valid UTF-8.
func decodePath(p string) string {
	// Pass 1: the byte string with escapes resolved, remembering which bytes
	// came from an escape.
	raw := make([]byte, 0, len(p))
	esc := make([]bool, 0, len(p))
	for i := 0; i < len(p); i++ {
		if p[i] == '%' && i+2 < len(p) {
			hi, ok1 := unhex(p[i+1])
			lo, ok2 := unhex(p[i+2])
			if ok1 && ok2 {
				raw = append(raw, hi<<4|lo)
				esc = append(esc, true)
				i += 2
				continue
			}
		}
		raw = append(raw, p[i])
		esc = append(esc, false)
	}
	// Pass 2: emit.
	var b strings.Builder
	b.Grow(len(p) + 1)
	if len(raw) == 0 || raw[0] != '/' {
		b.WriteByte('/')
	}
	for i := 0; i < len(raw); {
		c := raw[i]
		if c < utf8.RuneSelf {
			switch {
			case esc[i] && keepEncoded(c), !esc[i] && (c < 0x20 || c == 0x7f):
				writeEscaped(&b, c)
			default:
				b.WriteByte(c)
			}
			i++
			continue
		}
		if r, size := utf8.DecodeRune(raw[i:]); r != utf8.RuneError || size > 1 {
			b.Write(raw[i : i+size])
			i += size
			continue
		}
		writeEscaped(&b, c) // not valid UTF-8: stays (or becomes) encoded
		i++
	}
	return b.String()
}

// MatchPatternFold is MatchPattern with ASCII/Unicode case folding.
func MatchPatternFold(pattern, path string) bool {
	if prefix, ok := strings.CutSuffix(pattern, "/*"); ok {
		if len(path) < len(prefix) || !strings.EqualFold(path[:len(prefix)], prefix) {
			return false
		}
		return len(path) == len(prefix) || path[len(prefix)] == '/'
	}
	return strings.EqualFold(path, pattern) || strings.EqualFold(trimSlash(path), trimSlash(pattern))
}

// trimSlash drops one trailing "/" (never from "/" itself): an exact rule
// "/pricing" also covers "/pricing/", which routers commonly treat alike.
func trimSlash(p string) string {
	if len(p) > 1 && p[len(p)-1] == '/' {
		return p[:len(p)-1]
	}
	return p
}

// MatchPath matches a normalised request path against a rule pattern with
// the site's case rule: case-insensitive unless CaseSensitivePaths is set.
func (p *Policy) MatchPath(pattern, path string) bool {
	if p != nil && p.CaseSensitivePaths {
		return MatchPattern(pattern, path)
	}
	return MatchPatternFold(pattern, path)
}
