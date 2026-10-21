# frozen_string_literal: true

require "test_helper"

# Shared client-IP vectors (packages/testdata/client-ip.json).
class ClientIpTest < Minitest::Test
  VECTORS = JSON.parse(File.read(File.expand_path("../../testdata/client-ip.json", __dir__)))

  def self.env_for(c)
    env = { "REQUEST_METHOD" => "GET", "PATH_INFO" => "/", "REMOTE_ADDR" => c["peer"] }
    # Rack servers join repeated headers with ", ".
    c["headers"].each do |name, value|
      key = Fencepost::ClientIp.env_key(name)
      env[key] = env.key?(key) ? "#{env[key]}, #{value}" : value
    end
    env
  end

  def test_presets_match_the_shared_table
    assert_equal VECTORS["presets"], Fencepost::ClientIp::PRESETS
    assert_equal VECTORS["platforms"], Fencepost::ClientIp::PLATFORM_HEADERS
  end

  def test_platform_ranges_match_the_shared_table
    shared = JSON.parse(File.read(File.expand_path("../../testdata/platform-ranges.json", __dir__)))["platforms"]
    assert_equal(shared.transform_values { |p| p["ranges"] }, Fencepost::ClientIp::PLATFORM_RANGES)
    assert_equal(shared.transform_values { |p| p["header"] }, Fencepost::ClientIp::PLATFORM_HEADERS)
    Fencepost::ClientIp::PLATFORM_RANGES.each_value do |ranges|
      assert_empty Fencepost::ClientIp.compile(ranges).invalid
    end
  end

  VECTORS["cases"].each_with_index do |c, i|
    if c["trustedProxies"].nil?
      define_method("test_vector_#{i}_peer_only") do
        assert_equal c["want"], Fencepost::Extract.extract(self.class.env_for(c)).ip, c["name"]
      end

      define_method("test_vector_#{i}_warns") do
        logs = []
        client = Fencepost::Client.new(logger: ->(m) { logs << m })
        2.times { client.decide(self.class.env_for(c)) }
        hits = logs.count { |m| m.include?("X-Forwarded-For") }

        assert_equal (c["warns"] ? 1 : 0), hits, c["name"]
      end
    else
      define_method("test_vector_#{i}") do
        trust = Fencepost::ClientIp.compile(c["trustedProxies"])
        ip = Fencepost::Extract.extract(self.class.env_for(c), trust).ip

        assert_equal c["want"], ip, c["name"]
      end
    end
  end

  def test_configured_trust_is_silent_and_reports_invalid_entries_once
    logs = []
    client = Fencepost::Client.new(trusted_proxies: %w[loopback nope], logger: ->(m) { logs << m })
    client.decide({ "REQUEST_METHOD" => "GET", "PATH_INFO" => "/", "REMOTE_ADDR" => "127.0.0.1",
                    "HTTP_X_FORWARDED_FOR" => "203.0.113.7" })

    refute(logs.any? { |m| m.include?("X-Forwarded-For") })
    assert_equal 1, logs.count { |m| m.include?('"nope"') }
  end
end
