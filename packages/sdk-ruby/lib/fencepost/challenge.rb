# frozen_string_literal: true

require "json"
require_relative "path"

module Fencepost
  # The client challenge: a tiny proof-of-work page served to unsure visitors
  # on HTML navigations when the site policy enables it. The browser hashes
  # until sha256(nonce + ":" + suffix) starts with N zero bits, stores the
  # solved token in the _fencepost cookie and reloads once. It raises the cost
  # of scraping; it is not a CAPTCHA. Byte-compatible with the Go, Node and
  # Python SDKs (the page below is copied from packages/sdk-go/challenge.go).
  module Challenge
    # Carries the solved token; it is read back as tok.
    COOKIE = "_fencepost"
    # The query marker proving we already reloaded once.
    MARKER = "__fp_c"

    ASSET_EXTENSIONS = %w[
      js mjs css map png jpg jpeg gif webp avif svg ico woff woff2 ttf otf
      mp4 webm json xml txt pdf zip wasm
    ].freeze

    TEMPLATE = <<'HTML'.chomp.freeze
<!doctype html>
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
  var c = __FP_CHALLENGE_CONFIG__;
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
</script></body></html>
HTML

    module_function

    # Whether path looks like a subresource, not a document.
    def asset_path?(path)
      clean = path.to_s.split("?", 2).first.to_s.split("#", 2).first.to_s
      dot = clean.rindex(".")
      return false if dot.nil? || dot < (clean.rindex("/") || -1)

      ASSET_EXTENSIONS.include?(clean[(dot + 1)..].downcase)
    end

    # Only an HTML document the visitor navigated to: never an API call,
    # never an asset, and never twice for one navigation. The marker is
    # looked for in the query too, where the page actually puts it.
    def can_challenge?(path, query, accept)
      return false unless accept.to_s.downcase.include?("text/html")
      return false if asset_path?(path)
      return false if path.to_s.include?(MARKER) || query.to_s.include?(MARKER)

      true
    end

    # Go's json.Marshal: sorted keys, and <, >, &, U+2028, U+2029 escaped so
    # return_to can never close the script element.
    def go_json(hash)
      JSON.generate(hash.sort.to_h)
          .gsub("<", "\\u003c").gsub(">", "\\u003e").gsub("&", "\\u0026")
          .gsub("\u2028", "\\u2028").gsub("\u2029", "\\u2029")
    end

    # The self-contained page: no external assets, one inline script.
    def page(token, difficulty, return_to)
      difficulty = 16 unless difficulty.is_a?(Integer) && difficulty.positive?
      cfg = go_json(
        "token" => token.to_s.scrub("\uFFFD"),
        "difficulty" => difficulty,
        "returnTo" => Path.safe_return_to(return_to.to_s.scrub("\uFFFD")),
        "cookie" => COOKIE,
        "marker" => MARKER,
        "maxAge" => 1800,
        "secure" => true
      )
      TEMPLATE.sub("__FP_CHALLENGE_CONFIG__") { cfg }
    end
  end
end
