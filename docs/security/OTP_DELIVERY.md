# One-time code delivery (M1)

Codes are sent through a replaceable `OtpSender` (`backend/app/integrations/otp/`), chosen by
`MEALTH_OTP_PROVIDER`.

| Provider | Use | Behaviour |
|---|---|---|
| `development` | local, test, CI | Logs `DEVELOPMENT OTP (never enabled in production): code … for <channel>` at WARNING. The destination is **not** logged. Configuration validation **refuses this provider in staging and production**, so a real user's code can never end up in a log. |
| `webhook` | staging, production | POSTs the message to your relay (an internal service or a function that calls the SMS/email vendor). |

No API response ever contains a code, in any environment. Tests read codes from an in-memory
recording sender; the Android end-to-end test and `scripts/smoke-auth.sh` read the development
log line.

## Webhook contract

`POST MEALTH_OTP_WEBHOOK_URL` (HTTPS required outside local/test), 5 s timeout, body:

```json
{"channel":"sms","destination":"+919876543210","code":"123456","purpose":"sign_in","expires_in_seconds":600}
```

Header `X-Mealth-Signature: t=<unix seconds>,v1=<hex HMAC-SHA256(secret, "<t>.<raw body>")>`.
The relay must verify the signature in constant time, reject timestamps older than ~5 minutes,
not log the body, and return 2xx only after the vendor accepted the message. A failed delivery
returns `503 otp_delivery_failed` to the app and no challenge is stored.

## Production configuration

```
MEALTH_OTP_PROVIDER=webhook
MEALTH_OTP_WEBHOOK_URL=https://otp-relay.internal.example/send
MEALTH_OTP_WEBHOOK_SECRET=<32+ random bytes from the secret manager>
MEALTH_OTP_TTL_SECONDS=600
MEALTH_OTP_RESEND_COOLDOWN_SECONDS=30
MEALTH_OTP_MAX_REQUESTS_PER_IDENTIFIER_PER_HOUR=5
MEALTH_OTP_MAX_REQUESTS_PER_IP_PER_HOUR=30
```

Also in front of the API: a per-IP rate limit at the load balancer / WAF, and provider-side
fraud controls (SMS pumping protection, country allow-list: start with India only).

## Vendor options and costs

**These figures are rough planning estimates, not quotes.** They are not verified for this
document; prices change often and depend on volume, route and contract. Confirm with each
vendor before choosing.

| Channel | Options | Indicative cost per message | Notes |
|---|---|---|---|
| SMS, India domestic | MSG91, Gupshup, Kaleyra, Exotel; AWS SNS / Twilio for international reach | roughly ₹0.15–₹0.30 via Indian aggregators; international platforms are usually several times more for Indian numbers | TRAI rules require **DLT registration** of the sender (principal entity), header and the exact OTP template before any SMS is delivered; plan 1–3 weeks. |
| SMS, international | Twilio, AWS SNS, Vonage, MessageBird | roughly US$0.01–0.10+ depending on country | Turn on fraud / pumping protection. |
| Email | AWS SES, Postmark, SendGrid, Mailgun | roughly US$0.10–1.50 per 1,000 | Needs SPF, DKIM and DMARC on the sending domain. |
| WhatsApp (optional) | Meta Cloud API via a BSP | per-conversation "authentication" pricing | Many Indian users prefer it; needs an approved template. |

Expected volume is about 1–3 codes per active user per month (new devices, expired 60-day
sessions, resends), so SMS cost is dominated by abuse unless rate limits stay on.

## Future

Phone-number verification via SMS Retriever / one-tap autofill on Android (the code field
already accepts autofill), passkeys as a passwordless alternative, and a second provider for
failover.
