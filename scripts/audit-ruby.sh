#!/usr/bin/env bash
# Dependency audit of the Ruby SDK (packages/sdk-ruby) with bundler-audit.
# The SDK is a library and keeps no Gemfile.lock in git, so this resolves the
# Gemfile + gemspec (development group included) to today's versions — what a
# fresh `bundle install` would get — and checks that set against an updated
# ruby-advisory-db. Usage: scripts/audit-ruby.sh   (CI: .github/workflows/ci.yml)
# Accepted advisories go into packages/sdk-ruby/.bundler-audit.yml
# (`ignore: [CVE-…]`) with the reason and date in a comment.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root/packages/sdk-ruby"

bundle lock --update > /dev/null
bundle install --quiet
bundle exec bundle-audit check --update
