# Load test: calls at the same time

Service: `https://app.danadial.com`  
Start: 2026-12-03T07:56:02+00:00  
Each step: 120 s of measure time after the calls are open.

**Largest step with good quality: 5 calls.**  
Stop: bad quality at 7 calls: the agent did not answer in 32 of 62 turns

| Calls set | Calls open (mean) | Turns | Wait for agent, usual (s) | Wait, 1 in 10 (s) | Longest wait (s) | Turns with no reply | Voice breaks per 10 s | Health p95 (s) | Calls refused | API CPU % (mean / max) | Quality |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 5 | 4.9 | 38 | 1.48 | 2.14 | 2.52 | 0 | 17.11 | 0.03 | 0 of 7 | 92.9 / 114.04 | good |
| 7 | 6.9 | 62 | 2.06 | 2.98 | 4.7 | 32 | 14.49 | 0.07 | 0 of 4 | 108.4 / 137.78 | BAD: the agent did not answer in 32 of 62 turns |

## Calls

- Requests to place a call: 17; accepted: 17.
- Calls that got to the test phone: 14; total time 27 minutes.
- Calls in which the agent asked about 6 or 7 days: 5 of 17 (calls that the run ended at the end are in the rest).
- State of the calls in the service: completed / end_call: 5, completed / failed: 3, completed / user_hangup: 4, completed / user_idle_max_duration_exceeded: 5

## How to read this

- *Wait for agent*: the silence from the end of the other person's words to the first sound of the agent, measured in recordings on the other phone. A wait of more than 5 s is a turn with no reply.
- *Voice breaks*: periods of 40 to 160 ms with no sound inside the agent's speech. Normal speech has some. Compare the steps.
- Quality is bad when 1 turn in 10 waits more than 4.0 s (or 2 times the first step), the agent does not answer in more than 5 % of the turns, the health check is slow or fails, or more than 10 % of the calls are refused.
- Account 66: {"can_call": true, "daily_call_limit": 1000, "minutes_total": 900.0, "max_call_minutes": 10.0}

## Cause of the bad step (from the server log of this run, which was saved this time)

- The speech recognition provider is not the cause. Each of the 17 calls connected to it; the log has no refused connection, no rate-limit answer and no error from it.
- From the first seconds of the step of 7 calls, the log shows "heartbeat frame not received for more than 10.0 seconds": 2 in the first minute, 11 in the second, 32 in the third, in all 9 calls of that step. There are none at 5 calls. The heartbeat is a control message that each call sends through its own audio pipeline one time each second. Its absence means that the pipeline could not move its messages in time.
- At the same time the main thread of the API process used 82 % of one processor core (sample at 07:59:37 UTC, 7 calls open) and the container used 108 % (mean) to 138 % (max). The process has one worker; the server has 2 cores.
- Thus the limit is the one processor core of the one API process: about 5 calls. A run with 2 worker processes is necessary to prove that more cores give more calls.
- 3 calls show the state "failed" at the provider in the last 2 seconds of the run, when the run ended. Their cause was not examined.
- After the run: daily call limit 20, account limit 3, service limit 4, no concurrency override, test account closed.
