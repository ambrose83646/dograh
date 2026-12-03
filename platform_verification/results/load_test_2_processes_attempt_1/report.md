# Load test: calls at the same time

Service: `https://app.danadial.com`  
Start: 2026-12-03T18:36:02+00:00  
Each step: 120 s of measure time after the calls are open.

**Largest step with good quality: 5 calls.**  
Stop: bad quality at 7 calls: the agent did not answer in 26 of 55 turns

| Calls set | Calls open (mean) | Turns | Wait for agent, usual (s) | Wait, 1 in 10 (s) | Longest wait (s) | Turns with no reply | Voice breaks per 10 s | Health p95 (s) | Calls refused | API CPU % (mean / max) | Quality |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 5 | 4.9 | 36 | 1.42 | 1.78 | 1.98 | 0 | 17.98 | 0.03 | 0 of 6 | 99.1 / 154.75 | good |
| 7 | 6.6 | 55 | 2.3 | 2.98 | 4.5 | 26 | 16.32 | 0.07 | 0 of 10 | 107.0 / 110.21 | BAD: the agent did not answer in 26 of 55 turns |

## Calls

- Requests to place a call: 19; accepted: 19.
- Calls that got to the test phone: 18; total time 26 minutes.
- Calls in which the agent asked about 6 or 7 days: 5 of 19 (calls that the run ended at the end are in the rest).
- State of the calls in the service: completed / end_call: 5, completed / failed: 1, completed / machine_timeout: 1, completed / user_hangup: 6, completed / user_idle_max_duration_exceeded: 6

## How to read this

- *Wait for agent*: the silence from the end of the other person's words to the first sound of the agent, measured in recordings on the other phone. A wait of more than 5 s is a turn with no reply.
- *Voice breaks*: periods of 40 to 160 ms with no sound inside the agent's speech. Normal speech has some. Compare the steps.
- Quality is bad when 1 turn in 10 waits more than 4.0 s (or 2 times the first step), the agent does not answer in more than 5 % of the turns, the health check is slow or fails, or more than 10 % of the calls are refused.
- Account 67: {"can_call": true, "daily_call_limit": 1000, "minutes_total": 900.0, "max_call_minutes": 10.0}
