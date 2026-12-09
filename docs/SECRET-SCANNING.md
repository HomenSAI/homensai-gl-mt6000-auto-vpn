# Secret scanning and test fixtures

The pre-commit hook (`.githooks/pre-commit`) runs `scripts/secret_scan.py --staged`. It refuses, among others, Telegram bot
tokens (`<5-12 digits>:<30+ characters of A-Za-z0-9_->`), GitHub and cloud API keys, PEM keys and WireGuard keys. Values are never
printed. Known placeholders are allow-listed with a reason in `scripts/secret_scan_allowlist.json`, or on one line with the
comment marker `secret-scan: allow`.

Rule for tests and fixtures: **a fixture must not contain a token-shaped literal**, not even an obviously fake one. GitHub secret
scanning flags such shapes (alpha10 `gl_sensors_cases.json` was flagged this way; the history is not rewritten). Build the value at
run time from parts (`'1234567' + ':' + 'FAKE' * 8`), and when it must be written to a JSON fixture, write the colon as the escape
`:` (see `router/tests/gen_gl_sensors_cases.py`). The product masking regex must still treat the value as a token, so the test
keeps proving that masking works. The marker `secret-scan: allow` is only for a case where this is impossible, with the reason in a comment.
