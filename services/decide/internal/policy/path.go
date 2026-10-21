package policy

import "strings"

// Path normalisation for rule matching.
//
// Every path rule (policy routes and their modes, charge routes, challenge
// routes, honeypots) matches against NormalizePath(request path), never the
// raw value, so the spellings a web framework routes to the same handler
// cannot dodge a rule:
//
//   - query and fragment are cut ("/pricing?x" matches "/pricing");
//   - percent-escapes are decoded ("/%62log/x" is "/blog/x"), except the
//     ones whose decoded byte would change the path's structure or is a
//     control character: %2F (/), %5C (\), %3F (?), %23 (#), %25 (%) and
//     bytes below 0x20 or 0x7F stay encoded, with upper-case hex;
//   - runs of "/" collapse ("//blog///x" is "/blog/x");
//   - "." and ".." segments are resolved ("/x/../blog/y" is "/blog/y"),
//     never above the root;
//   - a trailing "/" is kept ("/blog/" stays "/blog/").
//
// Case is not folded here: matching is case-insensitive unless the site sets
// case_sensitive_paths (see Policy.CaseSensitivePaths and MatchPatternFold).
//
// SDKs send the request target as it arrived (raw, still percent-encoded,
// with the query): Web Bot Auth signatures cover @path / @query exactly as
// the client sent them, so the SDK must not decode it. Decide normalises for
// matching only.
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
	return b < 0x20 || b == 0x7f || b == '/' || b == '\\' || b == '?' || b == '#' || b == '%'
}

const upperHex = "0123456789ABCDEF"

func decodePath(p string) string {
	var b strings.Builder
	b.Grow(len(p) + 1)
	if p[0] != '/' {
		b.WriteByte('/')
	}
	for i := 0; i < len(p); i++ {
		c := p[i]
		if c == '%' && i+2 < len(p) {
			hi, ok1 := unhex(p[i+1])
			lo, ok2 := unhex(p[i+2])
			if ok1 && ok2 {
				v := hi<<4 | lo
				if keepEncoded(v) {
					b.WriteByte('%')
					b.WriteByte(upperHex[v>>4])
					b.WriteByte(upperHex[v&15])
				} else {
					b.WriteByte(v)
				}
				i += 2
				continue
			}
		}
		b.WriteByte(c)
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
	return strings.EqualFold(path, pattern)
}

// MatchPath matches a normalised request path against a rule pattern with
// the site's case rule: case-insensitive unless CaseSensitivePaths is set.
func (p *Policy) MatchPath(pattern, path string) bool {
	if p != nil && p.CaseSensitivePaths {
		return MatchPattern(pattern, path)
	}
	return MatchPatternFold(pattern, path)
}
