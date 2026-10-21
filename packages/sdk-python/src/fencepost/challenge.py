"""The client challenge: a tiny proof-of-work page for unsure visitors.

The browser hashes until it finds a suffix whose SHA-256 starts with N zero
bits (milliseconds of work), stores the solved token in a cookie and reloads
once. A client that is not a browser has to implement that deliberately,
which is the point: it raises the cost of scraping. It is not a CAPTCHA and
does not claim to stop a determined adversary.

Mirrors ``@fencepost/node``'s challenge module, including the cookie name, so
both SDKs speak the same thing to the same decision API.
"""

from __future__ import annotations

import json
from urllib.parse import quote

from fencepost.paths import safe_return_to

#: Cookie carrying the solved token, sent back as ``tok`` on later decisions.
CHALLENGE_COOKIE = "_fencepost"

#: Query marker proving we already reloaded once, which stops a reload loop.
CHALLENGE_MARKER = "__fp_c"

#: Extensions a browser fetches as page subresources; never challenged.
ASSET_EXTENSIONS = frozenset(
    ["js", "mjs", "css", "map", "png", "jpg", "jpeg", "gif", "webp", "avif", "svg", "ico", "woff", "woff2", "ttf", "otf", "mp4", "webm", "json", "xml", "txt", "pdf", "zip", "wasm"]
)


def is_asset_path(path: str) -> bool:
    """True when the path looks like a subresource rather than a document."""
    clean = path.split("?")[0].split("#")[0]
    dot = clean.rfind(".")
    if dot < 0 or dot < clean.rfind("/"):
        return False
    return clean[dot + 1 :].lower() in ASSET_EXTENSIONS


def can_challenge(path: str, headers: list[list[str]]) -> bool:
    """Whether this request may be challenged at all.

    Only HTML documents the visitor navigated to: never an API call, never an
    asset, and never twice for the same navigation.
    """
    accept = ""
    for name, value in headers:
        if name.lower() == "accept":
            accept = value.lower()
            break
    if "text/html" not in accept:
        return False
    if is_asset_path(path):
        return False
    return CHALLENGE_MARKER not in path


def token_from_headers(headers: list[list[str]]) -> str | None:
    """Read a solved token from the request's header or cookie."""
    cookie = ""
    for name, value in headers:
        lowered = name.lower()
        if lowered == "x-fencepost-token" and value:
            return value
        if lowered == "cookie":
            cookie = value
    for part in cookie.split(";"):
        key, _, value = part.strip().partition("=")
        if key == CHALLENGE_COOKIE and value:
            from urllib.parse import unquote

            return unquote(value)
    return None


def script_json(value: object) -> str:
    """JSON that is safe inside an inline ``<script>``: ``<``, ``>`` and ``&``
    cannot close the element or open a comment, and U+2028/U+2029 are not raw
    line breaks."""
    text = json.dumps(value)
    for ch in ("<", ">", "&", "\u2028", "\u2029"):
        text = text.replace(ch, f"\\u{ord(ch):04x}")
    return text


def challenge_page(
    token: str,
    difficulty: int,
    return_to: str,
    max_age_seconds: int = 1800,
    secure: bool = True,
) -> str:
    """Build the self-contained challenge page: no external assets at all."""
    config = script_json(
        {
            "token": token,
            "difficulty": difficulty,
            "returnTo": safe_return_to(return_to),
            "cookie": CHALLENGE_COOKIE,
            "marker": CHALLENGE_MARKER,
            "maxAge": max_age_seconds,
            "secure": secure,
        }
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Checking your browser</title>
<style>
body{{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
background:#F6F4EF;color:#2B2B2B;font:15px/1.5 system-ui,-apple-system,sans-serif}}
main{{text-align:center;max-width:32rem;padding:24px}}
p{{color:#5A5A57;font-size:13px}}
</style></head><body><main>
<p id="s">Checking your browser&hellip;</p>
<noscript><p>This page needs JavaScript. Please enable it and reload.</p></noscript>
</main>
<script>
(function(){{
  var c = {config};
  function hex(buf){{var b=new Uint8Array(buf),o="";for(var i=0;i<b.length;i++){{o+=("0"+b[i].toString(16)).slice(-2);}}return o;}}
  function zeros(h){{var n=0;for(var i=0;i<h.length;i++){{var v=parseInt(h[i],16);
    if(v===0){{n+=4;continue;}}if(v<2){{return n+3;}}if(v<4){{return n+2;}}if(v<8){{return n+1;}}return n;}}return n;}}
  var nonce="";
  try{{
    var payload=c.token.split(".")[0].replace(/-/g,"+").replace(/_/g,"/");
    nonce=atob(payload).split("|")[5]||"";
  }}catch(e){{}}
  if(!nonce||!window.crypto||!crypto.subtle){{location.replace(c.returnTo);return;}}
  var i=0;
  function step(){{
    var batch=0;
    (function next(){{
      var s=String(i++);
      crypto.subtle.digest("SHA-256",new TextEncoder().encode(nonce+":"+s)).then(function(d){{
        if(zeros(hex(d))>=c.difficulty){{
          document.cookie=c.cookie+"="+encodeURIComponent(c.token+"."+s)+
            ";path=/;max-age="+c.maxAge+";samesite=lax"+(c.secure?";secure":"");
          var u=c.returnTo+(c.returnTo.indexOf("?")<0?"?":"&")+c.marker+"=1";
          location.replace(u);
          return;
        }}
        if(++batch>500){{setTimeout(step,0);return;}}
        next();
      }}).catch(function(){{location.replace(c.returnTo);}});
    }})();
  }}
  step();
}})();
</script></body></html>"""


def challenge_headers(request_id: str) -> list[tuple[bytes, bytes]]:
    """ASGI headers for a challenge response."""
    return [
        (b"cache-control", b"no-store"),
        (b"x-fencepost-request-id", quote(request_id).encode()),
    ]
