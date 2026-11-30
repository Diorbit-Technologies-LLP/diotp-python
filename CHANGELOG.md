# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses
[Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-11-30

### Added

- `DiOTP` (sync) and `AsyncDiOTP` (async) clients built on httpx, usable as context managers.
- `send_otp`, `verify_otp`, `resend_otp` (a helper over `POST /otp/send`), `me`, `usage` and `is_test_mode`.
- Typed, frozen dataclass results: `SendResult`, `VerifyResult`, `Account`, `Usage`, `WebhookEvent`.
- A typed exception for every documented error code, under `DiOTPError`.
- Automatic retries with exponential backoff and full jitter on network errors and 5xx responses; `verify_otp`
  retries only on network errors and 502, 503 and 504.
- An `Idempotency-Key` (UUID v4) on every send, reused across that call's retries.
- API key from the `DIOTP_API_KEY` environment variable, masked in every repr.
- Webhook verification: `verify_webhook` and `verify_webhook_headers`, with a constant-time compare and a
  timestamp tolerance.

[1.0.0]: https://github.com/Diorbit-Technologies-LLP/diotp-python/releases/tag/v1.0.0
