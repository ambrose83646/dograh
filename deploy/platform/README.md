# Deploy the calling service (platform mode)

This stack runs the shared calling service on one server: Postgres, Redis,
MinIO, the API, and Caddy for HTTPS. Users sign up on the account page at `/`
and connect an AI assistant to the MCP server at `/mcp`.

## What you need

- A server with Ubuntu 24.04, 2 vCPU, 4 GB memory, and ports 80 and 443 open.
- Docker with the Compose plugin (`curl -fsSL https://get.docker.com | sh`).
- A Twilio account, an OpenAI key, and a Deepgram key. The operator pays for
  these. An xAI key is optional: with it, the agent speaks with a Grok voice.
- No phone number for each user. Each new account gets its own Twilio
  subaccount, which is free, and the user verifies a phone they own as their
  caller ID. A user needs a Twilio number only to receive calls. The operator
  assigns that number from a pool (see "Numbers for inbound calls").

## Steps

```bash
git clone --recurse-submodules https://github.com/ambrose83646/dograh.git
cd dograh/deploy/platform
./setup.sh                 # or: ./setup.sh calls.example.com
```

`setup.sh` writes `.env` with random secrets. With no argument it uses
`<server-ip>.sslip.io`, a free name that points at the server, so HTTPS works
before you have a domain. Add the provider values to `.env`:

```
PLATFORM_TWILIO_ACCOUNT_SID=
PLATFORM_TWILIO_AUTH_TOKEN=
PLATFORM_OPENAI_API_KEY=
PLATFORM_DEEPGRAM_API_KEY=
PLATFORM_XAI_API_KEY=                       # optional, for Grok voices
PLATFORM_TWILIO_NUMBER_POOL=+15550100       # optional, numbers for inbound calls
```

The Twilio values must be those of the main account. Subaccounts are made from
it and their usage is billed to it.

Then start the stack and check it:

```bash
./setup.sh && docker compose up -d --build
curl -s https://$(grep ^PUBLIC_HOST= .env | cut -d= -f2)/api/v1/health
```

The first build takes about 10 minutes.

## Settings

| Variable | Default | Effect |
| --- | --- | --- |
| `ENABLE_SIGNUP` | `false` | `true` opens registration to the public. |
| `ENABLE_CALL_RECORDING_UPLOAD` | `false` | `true` stores the audio of each call. The agent gives no recording notice, so check the consent law first. |
| `PLATFORM_FREE_SECONDS` | `600` | Free call time for each new account. It does not renew. After it, the account needs a monthly plan. |
| `PLATFORM_SMS_FROM` | empty | Sender of the sign-in codes: a phone number of the main Twilio account, or a Messaging Service SID (`MG…`). It must be registered for text messages (A2P 10DLC). Do not use a number from the pool. Empty: phone sign-in is off. |
| `PLATFORM_CONFERENCE_FROM` | empty | A phone number of the main Twilio account. The agent uses it to phone a user and connect them with the other party of their call. Do not use a number from the pool. Empty: the agent cannot bring the user into a call. |
| `PLATFORM_OTP_DAILY_PER_NUMBER` | `6` | Sign-in codes that one phone number can get in 24 hours. |
| `PLATFORM_OTP_HOURLY_PER_ADDRESS` | `20` | Sign-in codes that one client address can request in one hour. |
| `PLATFORM_OTP_EXEMPT_NUMBERS` | empty | Phone numbers in E.164 form, with commas between them. The day limit of sign-in codes does not apply to them. The one-minute wait and the limit for a client address stay. |
| `PLATFORM_BILLING_URL` | empty | Page where a user starts the monthly plan and sets the limit of minute packs. The agent gets this address when the minutes are low or used. |
| `PLATFORM_ACCOUNT_CONSENT_URL` | empty | Page of the web site where a person signs in with their phone and connects an assistant to their account. The consent address sends the browser there with `?request=<id>`, and the service makes no account with no phone. Empty: each "Allow" makes a new account. Set it only after the page is on the web site. See "Connect an assistant with the sign-in of the web site" in `MCP.md`. |
| `PLATFORM_BILLING_WEBHOOK_URL` | empty | Address of the billing system. The service sends `pack_needed` there when an account has fewer than 5 minutes. Empty: nothing is sent. |
| `PLATFORM_BILLING_WEBHOOK_SECRET` | empty | Signs each `pack_needed` request (HMAC SHA-256 of the body, header `X-Platform-Signature`). |
| `PLATFORM_MAX_CALL_SECONDS` | `600` | Longest single call. Time on hold does not count. |
| `PLATFORM_MAX_CALL_SECONDS_WITH_HOLD` | `1800` | Longest single call when a part of it was on hold. The provider bills the hold time; the account does not pay for it. |
| `PLATFORM_DAILY_CALL_LIMIT` | `20` | Calls for each account in 24 hours. |
| `PLATFORM_TRANSCRIPT_DAYS` | `30` | The words of a call are deleted when the call is this old. The privacy policy of the site gives the same time. |
| `PLATFORM_ALLOWED_PREFIXES` | `+1` | Number prefixes that users can call. |
| `PLATFORM_LLM_MODEL` | `gpt-4.1` | OpenAI model that holds the conversation. Tested: `gpt-4.1` and `gpt-6-sol`. `gpt-6-luna` ends calls too early. An account gets a new value on its next use. |
| `PLATFORM_STT_MODEL` | `flux-general-multi` | Deepgram speech recognition model. |
| `PLATFORM_TTS_VOICE` | `eve` | Grok voice: `eve`, `ara`, `leo`, `rex`, or `sal`. Used when `PLATFORM_XAI_API_KEY` is set. |
| `PLATFORM_CALLER_ID_DAILY_ATTEMPTS` | `3` | Caller ID checks for each account in 24 hours. Each check is a phone call. |
| `PLATFORM_DESTINATION_ALLOWLIST` | empty | When set, users can call only these numbers and the pool. A caller ID check is a call, so the same list applies. Use it for a test period. |

After a change to `.env`, run `docker compose up -d`.

## More calls at the same time

One web process uses one processor core. In the load test, one core held 4 to
5 calls with good sound (`platform_verification/results/load_test`). For more
calls, start more web processes, at most one for each core and at most 10:

```
FASTAPI_WORKERS=2
API_UPSTREAMS=api:8000 api:8001
```

Process `i` listens on port `8000 + i`. `API_UPSTREAMS` gives the proxy one
address for each process. Then run `docker compose up -d`. Set the call limits
of the service to match.

A call lives in one process. Requests that Twilio sends for that call have
`/w/<index>` at the start of the path, and the proxy sends them to the process
with that index. `platform_verification/multi_process.py` checks this.

After a change to `Caddyfile`, run `docker compose up -d --force-recreate caddy`.

## While signup is closed

The operator can create an account with the operator secret:

```bash
curl -X POST https://HOST/api/v1/auth/signup \
  -H "X-Operator-Token: $PLATFORM_OPERATOR_TOKEN" -H "Content-Type: application/json" \
  -d '{"email":"user@example.com","password":"a-long-password","name":"User"}'
```

## Numbers for inbound calls

A user receives calls only after the operator assigns a number. The number
moves from the main Twilio account into the user's subaccount:

```bash
H="X-Operator-Token: $PLATFORM_OPERATOR_TOKEN"
curl -X POST -H "$H" https://HOST/api/v1/platform/operator/accounts/ORG_ID/assign-number
curl -X POST -H "$H" https://HOST/api/v1/platform/operator/accounts/ORG_ID/release-number
```

`release-number` moves the number back to the pool. To stop an account, use
`.../suspended` with `{"suspended": true}`. To end it for good, use
`.../close`: Twilio cannot reopen a closed subaccount.

## A phone that cannot get a sign-in code

A phone number gets `PLATFORM_OTP_DAILY_PER_NUMBER` codes in 24 hours. After
that the service answers "Too many codes were requested." To let the phone
get codes again:

```bash
curl -X POST -H "$H" -H "Content-Type: application/json" \
  https://HOST/api/v1/platform/operator/phone-identities/reset-code-limit \
  -d '{"phone_number":"+14155550123"}'
```

The answer is `{"phone_number": "+14155550123", "reset": true}`. The phone
stays connected to its account. Do not use `phone-identities/release` for
this: it disconnects the phone from its account.

For numbers that must never reach the day limit, such as the owner's phone,
set `PLATFORM_OTP_EXEMPT_NUMBERS`.

## Change the domain

Point the new name at the server, then:

```bash
./setup.sh calls.example.com && docker compose up -d
```

New accounts use the new address at once. For each account that already has a
number, the Twilio webhook keeps the old address until the number is released
and assigned again, so change the domain before you open signup.

## Verify

`platform_verification/README.md` describes the end-to-end run. It makes real
calls between two new accounts and closes both accounts at the end.

## Backups

All state is in the `postgres_data` and `minio_data` volumes:

```bash
docker compose exec -T postgres pg_dump -U postgres postgres | gzip > backup.sql.gz
```
