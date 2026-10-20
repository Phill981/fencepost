# frozen_string_literal: true

# A tiny Rack app behind Fencepost.
#
#   FENCEPOST_KEY=fp_test_dev FENCEPOST_API_URL=http://localhost:8100 \
#   FENCEPOST_TRUSTED_PROXIES=loopback rackup -I lib examples/config.ru -p 9292
#   curl -A 'GPTBot/1.1' -H 'X-Forwarded-For: 203.0.113.10' localhost:9292/blog/x
require "fencepost"

use Fencepost::Middleware,
    key: ENV.fetch("FENCEPOST_KEY", nil),
    mode: ENV.fetch("FENCEPOST_MODE", "monitor"),
    routes: ["/blog/:path*", "/docs/*"],
    # e.g. "loopback" or "private,cloudflare"; unset keeps the legacy rule.
    trusted_proxies: ENV["FENCEPOST_TRUSTED_PROXIES"]&.split(",")&.map(&:strip)

run ->(_env) { [200, { "content-type" => "text/plain" }, ["hello from the origin\n"]] }
