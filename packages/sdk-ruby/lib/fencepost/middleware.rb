# frozen_string_literal: true

require_relative "client"

module Fencepost
  # Rack middleware: Rails, Sinatra, Hanami, Roda and anything else on Rack.
  #
  #   use Fencepost::Middleware, key: ENV["FENCEPOST_KEY"], routes: ["/blog/:path*"]
  #
  # Pass +client:+ to share one Fencepost::Client between several stacks;
  # any other keyword is a Client option. Enforced verdicts terminate the
  # request; everything else (including every SDK failure) reaches the app.
  # Exceptions raised by the app itself are never swallowed.
  class Middleware
    ENV_KEY = "fencepost.decision"

    attr_reader :client

    def initialize(app, client: nil, **options)
      @app = app
      @client = client || Client.new(**options)
    end

    def call(env)
      return @app.call(env) if @client.off? # Mode "off": out of the path entirely.

      decision = guarded { @client.decide(env) }
      env[ENV_KEY] = decision if decision
      response = guarded { @client.apply(env, decision) } if decision
      return response if response

      status, headers, body = @app.call(env)
      guarded { add_headers(headers, decision.plan.headers) } if decision
      [status, headers, body]
    end

    private

    # Rack 3 wants lower-case response header names; Rack 2 accepts them too.
    def add_headers(headers, extra)
      return if extra.nil? || extra.empty? || headers.nil? || headers.frozen?

      extra.each { |k, v| headers[k.downcase] = v }
    end

    def guarded
      yield
    rescue Exception => e # rubocop:disable Lint/RescueException
      raise if Fencepost.fatal?(e)

      nil
    end
  end
end
