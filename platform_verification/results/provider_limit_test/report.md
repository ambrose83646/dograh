# Provider limit test (no phone calls)

Date: 2026-12-03, 21:10 to 21:25 UTC. Run from the sandbox with the same keys as the live service.

Question: can Deepgram (speech recognition) and xAI (agent voice) carry 1,000 calls at the same time?
Answer: no, not with the present account limits. Both refuse new streams with HTTP 429.

Each stream copies one call. See the top of `provider_limit_test.py`.

## xAI voice (new streams: 8 each second)

| Streams asked | Connected | Refused | Sentences answered | First audio (median / p95) |
| --- | --- | --- | --- | --- |
| 100 | 100 | 0 | 202 of 202 | 0.14 s / 0.29 s |
| 300 | 208 | 92 | 736 of 736 | 0.15 s / 0.36 s |

Refusal text: "Too many concurrent TTS sessions for team … Limit: 200."

## Deepgram Flux

| New streams each second | Streams asked | Connected | Refused | Sentences answered | End of turn (median / p95) |
| --- | --- | --- | --- | --- | --- |
| 25 | 100 | 100 | 0 | 548 of 548 | 0.30 s / 0.41 s |
| 25 | 300 | 212 | 88 | 1241 of 1241 | 0.41 s / 0.42 s |
| 8 | 300 | 290 | 10 | 1223 of 1223 | 0.29 s / 0.41 s |
| 8 | 1000 | 535 | 465 | 5574 of 5574 | 0.29 s / 0.42 s |

Refusal text: "Too Many Requests. Please try again later."
The refusals came in groups (for example 400 in sequence during 50 s), with accepted streams
before and after. The test does not show if the limit is on open streams or on new streams for
each minute. The first refusal came after 150 to 310 new streams. The largest number of open
streams was 535.

## Facts

- An open stream had no loss of quality at any load: all sentences got an answer, and the times did not change.
- No open stream was dropped.
- Usage: Deepgram approximately 1,400 stream minutes; xAI approximately 230 stream minutes with one short sentence each 12 s.

## Repeat

    replit secrets exec --keys PLATFORM_DEEPGRAM_API_KEY,PLATFORM_XAI_API_KEY -- \
      venv/bin/python provider_limit_test.py sample OUT
    ... provider_limit_test.py deepgram OUT --steps 300,1000 --hold 30 --rate 8
    ... provider_limit_test.py xai OUT --steps 100,300,1000 --hold 30 --rate 8
