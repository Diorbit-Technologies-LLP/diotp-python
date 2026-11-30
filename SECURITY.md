# Security policy

## Reporting a vulnerability

Please report security vulnerabilities by email to **otp-support@diorbit.com**.

Do not open a public GitHub issue, discussion or pull request for a vulnerability. Include a description of the
issue, the steps to reproduce it, the affected version, and its impact as you understand it. We will acknowledge
your report, keep you informed while we work on a fix, and credit you if you wish.

## Supported versions

| Version | Supported |
|---|---|
| 1.x | Yes |

## Handling your API key

Keep your DiOTP API key on your server, in an environment variable such as `DIOTP_API_KEY`. Never ship it in a
mobile app or browser code. This SDK never logs the key and masks it in every repr. If a key leaks, revoke it in
the dashboard and create a new one.
