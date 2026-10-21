/**
 * The client challenge: a tiny proof-of-work page served to unsure visitors
 * on HTML routes when the site policy enables it.
 *
 * The browser hashes until it finds a suffix whose sha256 starts with N zero
 * bits (milliseconds of work), stores the solved token in a cookie and
 * reloads once. A client that is not a browser has to implement that on
 * purpose, which is the whole point: it raises the cost of scraping. It is
 * not a CAPTCHA and makes no claim to stop a determined adversary.
 *
 * Nothing here can break a request: the page is only ever served when the
 * server asked for it, and the caller treats any error as "pass through".
 */

import { safeReturnTo } from "./path.js";

/**
 * Cookie the solved token travels in. It is the same cookie `extract` already
 * reads as `tok`, so a solved challenge flows back to the decision API on the
 * next request with no extra plumbing.
 */
export const CHALLENGE_COOKIE = "_fencepost";

/** Query marker that proves we already reloaded once, to stop a loop. */
export const CHALLENGE_MARKER = "__fp_c";

/** File extensions that are never challenged — a browser fetches these. */
const ASSET_EXTENSIONS = new Set([
  "js", "mjs", "css", "map", "png", "jpg", "jpeg", "gif", "webp", "avif",
  "svg", "ico", "woff", "woff2", "ttf", "otf", "mp4", "webm", "json", "xml",
  "txt", "pdf", "zip", "wasm",
]);

/** True when the path looks like a page subresource rather than a document. */
export function isAssetPath(path: string): boolean {
  const clean = (path.split("?")[0] ?? "").split("#")[0] ?? "";
  const dot = clean.lastIndexOf(".");
  if (dot < 0 || dot < clean.lastIndexOf("/")) return false;
  return ASSET_EXTENSIONS.has(clean.slice(dot + 1).toLowerCase());
}

/**
 * Whether this request may be challenged at all. Only HTML documents the
 * visitor actually navigated to: never an API call, never an asset, and
 * never twice for the same navigation.
 */
export function canChallenge(
  path: string,
  headers: Record<string, string>,
): boolean {
  const accept = (headers["accept"] ?? "").toLowerCase();
  if (!accept.includes("text/html")) return false;
  if (isAssetPath(path)) return false;
  if (path.includes(CHALLENGE_MARKER)) return false;
  return true;
}

/** Read the solved token a previous challenge stored. */
export function tokenFromRequest(
  headers: Record<string, string>,
): string | null {
  const direct = headers["x-fencepost-token"];
  if (direct) return direct;
  const cookie = headers["cookie"];
  if (!cookie) return null;
  for (const part of cookie.split(";")) {
    const [name, ...rest] = part.trim().split("=");
    if (name === CHALLENGE_COOKIE && rest.length) {
      return decodeURIComponent(rest.join("="));
    }
  }
  return null;
}

export interface ChallengePageOptions {
  /** The unsolved token issued by the decision API. */
  token: string;
  /** Required leading zero bits. */
  difficulty: number;
  /** Path (with query) to return to once solved. */
  returnTo: string;
  /** Cookie lifetime in seconds. Defaults to the token's 30 minutes. */
  maxAgeSeconds?: number;
  /** Set the Secure cookie attribute. Defaults to true. */
  secure?: boolean;
}

/**
 * JSON that is safe inside an inline <script>: "<", ">" and "&" cannot close
 * the element or open a comment, and U+2028/U+2029 are not raw line breaks.
 */
export function scriptJson(value: unknown): string {
  return JSON.stringify(value).replace(
    /[<>&\u2028\u2029]/g,
    (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, "0")}`
  );
}

/**
 * Build the self-contained challenge page. No external assets, no frameworks:
 * one inline script that solves the proof, sets the cookie and reloads once.
 */
export function challengePage(options: ChallengePageOptions): string {
  const {
    token,
    difficulty,
    returnTo,
    maxAgeSeconds = 1800,
    secure = true,
  } = options;

  // The nonce lives in the token's first segment, which is base64url of
  // "site|network|issued|expiry|difficulty|nonce".
  const json = scriptJson({
    token,
    difficulty,
    returnTo: safeReturnTo(returnTo),
    cookie: CHALLENGE_COOKIE,
    marker: CHALLENGE_MARKER,
    maxAge: maxAgeSeconds,
    secure,
  });

  return `<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Checking your browser</title>
<style>
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
background:#F6F4EF;color:#2B2B2B;font:15px/1.5 system-ui,-apple-system,sans-serif}
main{text-align:center;max-width:32rem;padding:24px}
p{color:#5A5A57;font-size:13px}
</style></head><body><main>
<p id="s">Checking your browser…</p>
<noscript><p>This page needs JavaScript. Please enable it and reload.</p></noscript>
</main>
<script>
(function(){
  var c = ${json};
  function hex(buf){var b=new Uint8Array(buf),o="";for(var i=0;i<b.length;i++){o+=("0"+b[i].toString(16)).slice(-2);}return o;}
  function zeros(h){var n=0;for(var i=0;i<h.length;i++){var v=parseInt(h[i],16);
    if(v===0){n+=4;continue;}if(v<2){return n+3;}if(v<4){return n+2;}if(v<8){return n+1;}return n;}return n;}
  var nonce="";
  try{
    var payload=c.token.split(".")[0].replace(/-/g,"+").replace(/_/g,"/");
    nonce=atob(payload).split("|")[5]||"";
  }catch(e){}
  if(!nonce||!window.crypto||!crypto.subtle){location.replace(c.returnTo);return;}
  var i=0;
  function step(){
    var batch=0;
    (function next(){
      var s=String(i++);
      crypto.subtle.digest("SHA-256",new TextEncoder().encode(nonce+":"+s)).then(function(d){
        if(zeros(hex(d))>=c.difficulty){
          document.cookie=c.cookie+"="+encodeURIComponent(c.token+"."+s)+
            ";path=/;max-age="+c.maxAge+";samesite=lax"+(c.secure?";secure":"");
          var u=c.returnTo+(c.returnTo.indexOf("?")<0?"?":"&")+c.marker+"=1";
          location.replace(u);
          return;
        }
        if(++batch>500){setTimeout(step,0);return;}
        next();
      }).catch(function(){location.replace(c.returnTo);});
    })();
  }
  step();
})();
</script></body></html>`;
}

/** The Set-Cookie-less headers the challenge response carries. */
export function challengeHeaders(): Record<string, string> {
  return {
    "content-type": "text/html; charset=utf-8",
    "cache-control": "no-store",
  };
}
