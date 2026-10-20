# frozen_string_literal: true

# Chaos driver for the Ruby SDK (Rack middleware), see ../README.md.
#
#   ruby -I packages/sdk-ruby/lib ruby_driver.rb <api url>
require "json"
require "fencepost"

reached = false
app = lambda do |_env|
  reached = true
  [200, { "content-type" => "text/plain" }, ["ok"]]
end
seconds = ->(name) { ENV[name].to_s.empty? ? nil : ENV[name].to_f / 1000 }
mw = Fencepost::Middleware.new(app, key: "fp_test_chaos", api_url: ARGV.fetch(0), mode: "enforce", on_error: "allow",
                                    keep_alive_interval: seconds.call("CHAOS_KEEPALIVE_MS"),
                                    license_retry: seconds.call("CHAOS_LICENSE_RETRY_MS"))
$stdout.sync = true
puts JSON.generate("ready" => true)

$stdin.each_line do |line|
  req = JSON.parse(line)
  env = {
    "REQUEST_METHOD" => "GET", "PATH_INFO" => "/blog/post", "QUERY_STRING" => "", "SCRIPT_NAME" => "",
    "SERVER_NAME" => "shop.example", "SERVER_PORT" => "443", "HTTP_HOST" => "shop.example",
    "rack.url_scheme" => "https", "REMOTE_ADDR" => req["ip"],
    "HTTP_USER_AGENT" => req["ua"], "HTTP_ACCEPT" => "text/html"
  }
  reached = false
  t = Process.clock_gettime(Process::CLOCK_MONOTONIC)
  res =
    begin
      status, = mw.call(env)
      d = env[Fencepost::Middleware::ENV_KEY]
      { "passed" => reached, "status" => status, "source" => d&.source&.to_s, "verdict" => d&.verdict&.to_s }
    rescue Exception => e # rubocop:disable Lint/RescueException
      { "passed" => false, "err" => e.inspect }
    end
  res["ms"] = (Process.clock_gettime(Process::CLOCK_MONOTONIC) - t) * 1000
  res["id"] = req["id"]
  puts JSON.generate(res)
end
