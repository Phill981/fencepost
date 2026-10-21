package fencepost

import (
	"strings"
	"unicode/utf8"
)

// Request-path normalisation, the same in every Fencepost SDK and pinned by
// packages/testdata/paths.json. The normalised path is what the decision API
// sees, what Routes matches, what the verdict cache is keyed by and what
// events report: "/%62log/x", "//blog//x" and "/a/../blog/x" are all
// "/blog/x", so an encoding trick cannot dodge a route rule.

const upperHex = "0123456789ABCDEF"

func unhex(c byte) int {
	switch {
	case c >= '0' && c <= '9':
		return int(c - '0')
	case c >= 'a' && c <= 'f':
		return int(c-'a') + 10
	case c >= 'A' && c <= 'F':
		return int(c-'A') + 10
	}
	return -1
}

// keepEncoded: escapes that would change the path's structure (% / ? #).
func keepEncoded(b byte) bool { return b == '%' || b == '/' || b == '?' || b == '#' }

func isControlByte(b byte) bool { return b < 0x20 || b == 0x7f }

func decodeEscapes(raw string) string {
	data := make([]byte, 0, len(raw))
	escaped := make([]bool, 0, len(raw))
	for i := 0; i < len(raw); i++ {
		if raw[i] == '%' && i+2 < len(raw) {
			if h, l := unhex(raw[i+1]), unhex(raw[i+2]); h >= 0 && l >= 0 {
				data = append(data, byte(h<<4|l))
				escaped = append(escaped, true)
				i += 2
				continue
			}
		}
		data = append(data, raw[i])
		escaped = append(escaped, false)
	}
	var out strings.Builder
	pct := func(b byte) {
		out.WriteByte('%')
		out.WriteByte(upperHex[b>>4])
		out.WriteByte(upperHex[b&15])
	}
	for i := 0; i < len(data); {
		b := data[i]
		if b < utf8.RuneSelf {
			if isControlByte(b) || (escaped[i] && keepEncoded(b)) {
				pct(b)
			} else {
				out.WriteByte(b)
			}
			i++
			continue
		}
		// utf8.DecodeRune rejects overlong forms and surrogates, as the
		// shared vectors require.
		r, n := utf8.DecodeRune(data[i:])
		if r == utf8.RuneError && n <= 1 {
			pct(b)
			i++
			continue
		}
		out.Write(data[i : i+n])
		i += n
	}
	return out.String()
}

func resolveDots(p string) string {
	segs := strings.Split(p, "/")
	stack := make([]string, 0, len(segs))
	trailing := false
	for i := 1; i < len(segs); i++ {
		s := segs[i]
		last := i == len(segs)-1
		if s == "" || s == "." || s == ".." {
			if s == ".." && len(stack) > 0 {
				stack = stack[:len(stack)-1]
			}
			if last {
				trailing = true
			}
			continue
		}
		stack = append(stack, s)
	}
	if len(stack) == 0 {
		return "/"
	}
	out := "/" + strings.Join(stack, "/")
	if trailing {
		out += "/"
	}
	return out
}

// NormalizePath returns the normalised form of a request path (no query).
func NormalizePath(raw string) string {
	if raw == "" {
		return "/"
	}
	d := decodeEscapes(raw)
	if !strings.HasPrefix(d, "/") {
		d = "/" + d
	}
	return resolveDots(d)
}

// safeReturnTo keeps the challenge page's return address on this site: a
// leading "//" or "/\" is another host to the browser, and browsers drop
// tabs and newlines before parsing ("/\t/evil.com" is "//evil.com").
func safeReturnTo(target string) string {
	if !strings.HasPrefix(target, "/") {
		return "/"
	}
	if len(target) > 1 && (target[1] == '/' || target[1] == '\\') {
		return "/"
	}
	for i := 0; i < len(target); i++ {
		if isControlByte(target[i]) {
			return "/"
		}
	}
	return target
}
