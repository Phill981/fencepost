# frozen_string_literal: true

require "test_helper"

class KeepAliveTest < Minitest::Test
  include FencepostTestHelpers

  def test_pings_while_idle_and_stops_on_close
    c = new_client(keep_alive_interval: 0.02)
    wait_for("2 heartbeats") { @api.count(:heartbeat) >= 2 }
    c.close
    n = @api.count(:heartbeat)
    sleep 0.08
    assert_equal n, @api.count(:heartbeat)
  end

  def test_skips_while_decide_was_reached_recently
    c = new_client(keep_alive_interval: 3600)
    ka = c.instance_variable_get(:@keep_alive)
    serve(c, env_for("GET", "/", BROWSER_UA))
    ka.tick
    assert_equal 0, @api.count(:heartbeat)
    c.instance_variable_set(:@last_decide_at, Process.clock_gettime(Process::CLOCK_MONOTONIC) - 7200)
    ka.tick
    assert_equal 1, @api.count(:heartbeat)
  end

  def test_fails_silently
    http = Fencepost::Http.new("http://127.0.0.1:1")
    ka = Fencepost::KeepAlive.new(http: http, jwt: -> { "jwt" }, last_contact: -> {}, timeout: 0.05)
    ka.tick
    assert_equal 1, ka.failed
    none = Fencepost::KeepAlive.new(http: http, jwt: -> {}, last_contact: -> {})
    none.tick
    assert_equal 0, none.sent
  end

  def test_off_switch_and_serverless
    c = new_client(keep_alive: false)
    assert_equal "keep_alive: false", c.keep_alive_reason
    assert_nil c.instance_variable_get(:@keep_alive)
    assert_match(/\Aserverless/, Fencepost::KeepAlive.unavailable_reason("AWS_LAMBDA_FUNCTION_NAME" => "f"))
    assert_nil Fencepost::KeepAlive.unavailable_reason({})
  end

  def test_boot_license_retried_with_backoff
    @api.license_status = 503
    c = new_client(license_retry: 0.01, ready_timeout: 0.02)
    lic = c.instance_variable_get(:@license)
    wait_for("a retry") { @api.count(:license) >= 2 }
    @api.license_status = 200
    wait_for("a license") { !lic.jwt.nil? }
    n = @api.count(:license)
    sleep 0.08
    assert_equal n, @api.count(:license), "no more bootstrap retries once licensed"
  end

  def test_a_late_license_still_warms_the_decide_connection
    @api.license_status = 503
    c = new_client(license_retry: 0.01, ready_timeout: 0.02)
    http = c.instance_variable_get(:@http)
    http.close
    @api.license_status = 200
    wait_for("a warmed connection") { !http.instance_variable_get(:@pool).empty? }
  end

  def test_retry_delay_is_capped_doubling
    lic = Fencepost::License.new(key: "k", http: nil, clock: -> { 0 }, logger: ->(_) {})
    [5, 10, 20, 40, 80, 160, 300, 300].each_with_index do |want, attempt|
      20.times do
        d = lic.retry_delay(attempt)
        assert_operator d, :>=, want * 0.8
        assert_operator d, :<=, want * 1.2
      end
    end
  end

  # The first failing decide call must not pay for loading openssl (30-60 ms).
  def test_openssl_is_loaded_with_the_sdk
    assert($LOADED_FEATURES.any? { |f| f.end_with?("/openssl.rb") })
  end
end
