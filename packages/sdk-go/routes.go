package fencepost

import "strings"

// Route patterns (same grammar as @fencepost/node):
//
//	literal   matches that exact segment
//	:name     exactly one segment
//	:name*    zero or more remaining segments (must be last)
//	:name+    one or more remaining segments (must be last)
//	*         as last segment: one or more remaining; mid-pattern: exactly one
//
// No configured routes means every path matches. Matching is
// case-insensitive and expects the normalised path (path.go), so "/BLOG/x"
// and "/%62log/x" cannot slip past a "/blog/*" filter.

func segments(p string) []string {
	parts := strings.Split(p, "/")
	out := parts[:0]
	for _, s := range parts {
		if s != "" {
			out = append(out, s)
		}
	}
	return out
}

func matchOne(pattern, path []string) bool {
	for i, seg := range pattern {
		isLast := i == len(pattern)-1
		if seg == "*" {
			if isLast {
				return len(path) >= i+1
			}
			if i >= len(path) {
				return false
			}
			continue
		}
		if strings.HasPrefix(seg, ":") {
			if strings.HasSuffix(seg, "*") {
				return true
			}
			if strings.HasSuffix(seg, "+") {
				return len(path) >= i+1
			}
			if i >= len(path) {
				return false
			}
			continue
		}
		if i >= len(path) || path[i] != seg {
			return false
		}
	}
	return len(path) == len(pattern)
}

// matchesRoute reports whether path matches any pattern (or none are set).
func matchesRoute(path string, patterns []string) (ok bool) {
	defer func() {
		if recover() != nil {
			ok = true // fail open: when in doubt, process the request
		}
	}()
	if len(patterns) == 0 {
		return true
	}
	segs := segments(strings.ToLower(path))
	for _, p := range patterns {
		if matchOne(segments(strings.ToLower(p)), segs) {
			return true
		}
	}
	return false
}
