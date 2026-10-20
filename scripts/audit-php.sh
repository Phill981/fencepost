#!/usr/bin/env bash
# Dependency audit of the PHP SDK (packages/sdk-php) with `composer audit`.
# The SDK is a library and keeps no composer.lock in git, so this resolves
# composer.json (require-dev included) to today's versions in a scratch copy —
# nothing in the package directory changes — and audits that lock against
# Packagist's advisory database (abandoned packages fail too).
# Usage: scripts/audit-php.sh   (CI: .github/workflows/ci.yml)
# Accepted advisories go into composer.json `config.audit.ignore`
# ({"<advisory id>": "<reason, date>"}).
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

cp "$root/packages/sdk-php/composer.json" "$work/"
cd "$work"
COMPOSER_ROOT_VERSION=dev-main composer update --no-install --no-interaction --no-progress --no-plugins --quiet
COMPOSER_ROOT_VERSION=dev-main composer audit --locked --no-interaction --abandoned=fail
