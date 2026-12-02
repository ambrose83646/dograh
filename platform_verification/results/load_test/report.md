# Load test: calls at the same time

Service: `https://app.danadial.com`  
Start: 2026-12-02T08:01:48+00:00  
Each step: 180 s of measure time after the calls are open.

**Largest step with good quality: 5 calls.**  
Stop: bad quality at 10 calls: the usual wait for the agent is 2.76 s, 1.44 s at the start; the agent did not answer in 75 of 79 turns

| Calls set | Calls open (mean) | Turns | Wait for agent, usual (s) | Wait, 1 in 10 (s) | Longest wait (s) | Turns with no reply | Voice breaks per 10 s | Health p95 (s) | Calls refused | API CPU % (mean / max) | Quality |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 5 | 4.8 | 52 | 1.44 | 2.14 | 3.5 | 0 | 18.73 | 0.03 | 0 of 10 | 93.7 / 109.91 | good |
| 10 | 8.8 | 79 | 2.76 | 3.54 | 3.54 | 75 | 18.52 | 0.12 | 0 of 23 | 105.3 / 117.69 | BAD: the usual wait for the agent is 2.76 s, 1.44 s at the start; the agent did not answer in 75 of 79 turns |

## Calls

- Requests to place a call: 35; accepted: 35.
- Calls that got to the test phone: 35; total time 46 minutes.
- Calls in which the agent asked about 6 or 7 days: 5 of 35 (calls that the run ended at the end are in the rest).
- State of the calls in the service: completed / None: 1, completed / end_call: 5, completed / machine_timeout: 19, completed / user_hangup: 6, completed / user_idle_max_duration_exceeded: 4

## How to read this

- *Wait for agent*: the silence from the end of the other person's words to the first sound of the agent, measured in recordings on the other phone. A wait of more than 5 s is a turn with no reply.
- *Voice breaks*: periods of 40 to 160 ms with no sound inside the agent's speech. Normal speech has some. Compare the steps.
- Quality is bad when 1 turn in 10 waits more than 4.0 s (or 2 times the first step), the agent does not answer in more than 5 % of the turns, the health check is slow or fails, or more than 10 % of the calls are refused.
- Account 60: {"can_call": true, "daily_call_limit": 1000, "minutes_total": 900.0, "max_call_minutes": 10.0}

## What happened at the step of 10 calls

- The first 5 calls used about 94 % of one processor core in the API process. The process has one worker.
- With about 9 calls open, new calls got no words from the speech recognition: the record of each call shows an empty transcript for 25 seconds, and the service ended the call as "machine_timeout". The agent did not speak in 19 of the last 25 calls.
- The time of a `place_call` request went from about 3 s to about 10 s.
- The cause is not confirmed. The two candidates are the one processor core, and a connection limit of the speech recognition provider. The server log of the run was lost: the restart that put the daily limit back made a new container.
- After the run: daily call limit 20, no concurrency override, test account closed, no open calls.
