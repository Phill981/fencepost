package fencepost

import (
	"encoding/json"
	"strings"
)

// The client challenge: a tiny proof-of-work page served to unsure visitors
// on HTML navigations when the site policy enables it. The browser hashes
// until sha256(nonce + ":" + suffix) starts with N zero bits, stores the
// solved token in the _fencepost cookie and reloads once. It raises the cost
// of scraping; it is not a CAPTCHA. Byte-compatible with @fencepost/node.

const (
	// ChallengeCookie carries the solved token; it is read back as tok.
	ChallengeCookie = "_fencepost"
	// ChallengeMarker is the query marker proving we already reloaded once.
	ChallengeMarker = "__fp_c"
)

var assetExtensions = map[string]bool{
	"js": true, "mjs": true, "css": true, "map": true, "png": true, "jpg": true,
	"jpeg": true, "gif": true, "webp": true, "avif": true, "svg": true, "ico": true,
	"woff": true, "woff2": true, "ttf": true, "otf": true, "mp4": true, "webm": true,
	"json": true, "xml": true, "txt": true, "pdf": true, "zip": true, "wasm": true,
}

// isAssetPath reports whether path looks like a subresource, not a document.
func isAssetPath(path string) bool {
	clean, _, _ := strings.Cut(path, "?")
	clean, _, _ = strings.Cut(clean, "#")
	dot := strings.LastIndex(clean, ".")
	if dot < 0 || dot < strings.LastIndex(clean, "/") {
		return false
	}
	return assetExtensions[strings.ToLower(clean[dot+1:])]
}

// canChallenge: only an HTML document the visitor navigated to — never an
// API call, never an asset, and never twice for one navigation. The marker
// is looked for in the query too, where the page actually puts it.
func canChallenge(path, query, accept string) bool {
	if !strings.Contains(strings.ToLower(accept), "text/html") {
		return false
	}
	if isAssetPath(path) {
		return false
	}
	if strings.Contains(path, ChallengeMarker) || strings.Contains(query, ChallengeMarker) {
		return false
	}
	return true
}

// challengePage builds the self-contained page: no external assets, one
// inline script. json.Marshal escapes <, >, &, U+2028 and U+2029, so
// returnTo cannot close the script element; safeReturnTo keeps it on site.
func challengePage(token string, difficulty int, returnTo string) (string, error) {
	if difficulty <= 0 {
		difficulty = 16
	}
	cfg, err := json.Marshal(map[string]any{
		"token":      token,
		"difficulty": difficulty,
		"returnTo":   safeReturnTo(returnTo),
		"cookie":     ChallengeCookie,
		"marker":     ChallengeMarker,
		"maxAge":     1800,
		"secure":     true,
	})
	if err != nil {
		return "", err
	}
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
  var c = ` + string(cfg) + `;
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
</script></body></html>`, nil
}
