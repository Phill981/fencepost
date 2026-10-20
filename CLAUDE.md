# Fencepost — project rules for Claude Code

## Git
- Never add `Co-Authored-By:` or any other AI-attribution trailer to commits or
  pull requests. Commits carry the repository owner's authorship only.
- Commit and push every meaningful step; the git history is the build log.
- GitHub Actions minutes are limited: CI does not run on push. Run the gates locally
  before every push; trigger the CI workflow by hand only when needed.
- Gate every commit on real exit codes (`cmd > log; rc=$?`), never on piped
  `tail`/`grep`.

## Product
- Desktop MVP: no phone layouts.
- Emails go out through Resend only when the owner has set `FENCEPOST_RESEND_API_KEY`
  (and the sender addresses) in their local/production `.env`. Never commit keys or
  real addresses; without a key everything falls back to the console emailer.
- No real Stripe keys anywhere; FakeStripe is the offline gateway.
- Schema changes go through Alembic migrations, never `create_all`.
- UI text goes into the i18n catalogue (en + de); the parity test fails otherwise.
