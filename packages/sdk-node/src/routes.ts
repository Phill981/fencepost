/**
 * Tiny route matcher.
 *
 * Supported pattern segments:
 *   literal        matches that exact segment
 *   :name          matches exactly one segment
 *   :name*         matches zero or more remaining segments (must be last)
 *   :name+         matches one or more remaining segments (must be last)
 *   *              as last segment: one or more remaining segments;
 *                  mid-pattern: exactly one segment
 *
 * No configured routes (undefined or []) means every path matches. Matching
 * is case-insensitive and expects the normalised path (path.ts), so
 * "/BLOG/x" and "/%62log/x" cannot slip past a "/blog/*" filter.
 */

function segments(p: string): string[] {
  return p.split("/").filter((s) => s.length > 0);
}

function matchOne(pattern: string[], path: string[]): boolean {
  for (let i = 0; i < pattern.length; i++) {
    const seg = pattern[i] as string;
    const isLast = i === pattern.length - 1;

    if (seg === "*") {
      if (isLast) return path.length >= i + 1; // one or more remaining
      if (i >= path.length) return false; // mid-pattern: exactly one segment
      continue;
    }
    if (seg.startsWith(":")) {
      if (seg.endsWith("*")) return true; // zero or more remaining
      if (seg.endsWith("+")) return path.length >= i + 1; // one or more
      if (i >= path.length) return false; // single named segment
      continue;
    }
    if (path[i] !== seg) return false;
  }
  return path.length === pattern.length;
}

/** True when `path` matches any pattern, or when no patterns are configured. */
export function matchesRoute(
  path: string,
  patterns: readonly string[] | undefined
): boolean {
  try {
    if (!patterns || patterns.length === 0) return true;
    const pathSegs = segments(path.toLowerCase());
    for (const pattern of patterns) {
      if (matchOne(segments(pattern.toLowerCase()), pathSegs)) return true;
    }
    return false;
  } catch {
    return true; // fail-open: when in doubt, process the request
  }
}
