<?php

declare(strict_types=1);

namespace Fencepost;

/**
 * The client challenge: a tiny proof-of-work page served to unsure visitors
 * on HTML navigations when the site policy enables it. The browser hashes
 * until sha256(nonce + ":" + suffix) starts with N zero bits, stores the
 * solved token in the _fencepost cookie and reloads once. It raises the cost
 * of scraping; it is not a CAPTCHA. Byte-compatible with the Go, Node and
 * Python SDKs (the page below is copied from packages/sdk-go/challenge.go).
 */
final class Challenge
{
    /** Carries the solved token; it is read back as tok. */
    public const COOKIE = '_fencepost';
    /** The query marker proving we already reloaded once. */
    public const MARKER = '__fp_c';

    public const ASSET_EXTENSIONS = [
        'js', 'mjs', 'css', 'map', 'png', 'jpg', 'jpeg', 'gif', 'webp', 'avif', 'svg', 'ico',
        'woff', 'woff2', 'ttf', 'otf', 'mp4', 'webm', 'json', 'xml', 'txt', 'pdf', 'zip', 'wasm',
    ];

    private const TEMPLATE = <<<'FP_HTML'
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
FP_HTML;

    /** Whether $path looks like a subresource, not a document. */
    public static function isAssetPath(string $path): bool
    {
        $clean = explode('#', explode('?', $path, 2)[0], 2)[0];
        $dot = strrpos($clean, '.');
        if ($dot === false) {
            return false;
        }
        $slash = strrpos($clean, '/');
        if ($slash !== false && $dot < $slash) {
            return false;
        }
        return in_array(strtolower(substr($clean, $dot + 1)), self::ASSET_EXTENSIONS, true);
    }

    /**
     * Only an HTML document the visitor navigated to: never an API call,
     * never an asset, and never twice for one navigation. The marker is
     * looked for in the query too, where the page actually puts it.
     */
    public static function canChallenge(string $path, string $query, string $accept): bool
    {
        if (!str_contains(strtolower($accept), 'text/html')) {
            return false;
        }
        if (self::isAssetPath($path)) {
            return false;
        }
        return !str_contains($path, self::MARKER) && !str_contains($query, self::MARKER);
    }

    /**
     * Go's json.Marshal of the config: sorted keys, and <, >, &, U+2028,
     * U+2029 escaped so returnTo can never close the script element.
     *
     * @param array<string, mixed> $cfg
     */
    public static function goJson(array $cfg): string
    {
        ksort($cfg, SORT_STRING);
        $json = json_encode($cfg, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE | JSON_INVALID_UTF8_SUBSTITUTE | JSON_THROW_ON_ERROR);
        $u = static fn (string $hex): string => chr(92) . 'u' . $hex;
        return str_replace(
            ['<', '>', '&', "\u{2028}", "\u{2029}"],
            [$u('003c'), $u('003e'), $u('0026'), $u('2028'), $u('2029')],
            $json,
        );
    }

    /** The self-contained page: no external assets, one inline script. */
    public static function page(string $token, int $difficulty, string $returnTo): string
    {
        if ($difficulty <= 0) {
            $difficulty = 16;
        }
        $cfg = self::goJson([
            'token' => $token,
            'difficulty' => $difficulty,
            'returnTo' => Path::safeReturnTo($returnTo),
            'cookie' => self::COOKIE,
            'marker' => self::MARKER,
            'maxAge' => 1800,
            'secure' => true,
        ]);
        return str_replace('__FP_CHALLENGE_CONFIG__', $cfg, self::TEMPLATE);
    }
}
