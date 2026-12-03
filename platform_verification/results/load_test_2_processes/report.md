# Load test: calls at the same time

Service: `https://app.danadial.com`  
Start: 2026-12-03T18:49:19+00:00  
Each step: 120 s of measure time after the calls are open.

**Largest step with good quality: 9 calls.**  
Stop: bad quality at 11 calls: 1 turn in 10 waits more than 4.02 s for the agent (limit 4.0 s); the agent did not answer in 21 of 75 turns

| Calls set | Calls open (mean) | Turns | Wait for agent, usual (s) | Wait, 1 in 10 (s) | Longest wait (s) | Turns with no reply | Voice breaks per 10 s | Health p95 (s) | Calls refused | API CPU % (mean / max) | Quality |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 5 | 5 | 37 | 1.52 | 2.12 | 2.84 | 1 | 16.67 | 0.03 | 0 of 5 | 125.6 / 187.34 | good |
| 7 | 6.9 | 52 | 1.5 | 1.92 | 2.68 | 0 | 17.33 | 0.04 | 0 of 8 | 159.7 / 176.73 | good |
| 9 | 8.9 | 68 | 1.66 | 2.54 | 4.56 | 2 | 17.32 | 0.04 | 0 of 7 | 173.2 / 185.31 | good |
| 11 | 10.7 | 75 | 1.82 | 4.02 | 4.66 | 21 | 17.38 | 0.06 | 0 of 10 | 177.6 / 187.48 | BAD: 1 turn in 10 waits more than 4.02 s for the agent (limit 4.0 s); the agent did not answer in 21 of 75 turns |

## Calls

- Requests to place a call: 39; accepted: 39.
- Calls that got to the test phone: 37; total time 75 minutes.
- Calls in which the agent asked about 6 or 7 days: 30 of 39 (calls that the run ended at the end are in the rest).
- State of the calls in the service: completed / end_call: 27, completed / failed: 2, completed / machine_timeout: 1, completed / user_hangup: 7, completed / user_idle_max_duration_exceeded: 2

## How to read this

- *Wait for agent*: the silence from the end of the other person's words to the first sound of the agent, measured in recordings on the other phone. A wait of more than 5 s is a turn with no reply.
- *Voice breaks*: periods of 40 to 160 ms with no sound inside the agent's speech. Normal speech has some. Compare the steps.
- Quality is bad when 1 turn in 10 waits more than 4.0 s (or 2 times the first step), the agent does not answer in more than 5 % of the turns, the health check is slow or fails, or more than 10 % of the calls are refused.
- Account 68: {"can_call": true, "daily_call_limit": 1000, "minutes_total": 900.0, "max_call_minutes": 10.0}

## Setup of this run: 2 web processes

- The API container ran 2 web processes (`FASTAPI_WORKERS=2`, ports 8000 and 8001) on the same server with 2 processor cores. The proxy divided the connections between them (`lb_policy least_conn`). Both were temporary and were removed after the run.
- Samples on the server during the run (processor use of process 1 / process 2, idle part of the server):
  5 calls: 58 % / 45 %, 14 to 30 % idle. 7 calls: 86 % / 70 %, 13 % idle. 9 calls: 93 % / 80 %, 5 % idle. 11 calls: 82 % / 81 %, 6 % idle.
- Result: 9 calls with good quality, against 5 calls with 1 process on the same server and the same day. The server had no free processor at 9 calls. Thus the processor is the limit, and more cores with more processes give more calls: about 4.5 calls for each core.
- Attempt 1 (`load_test_2_processes_attempt_1`): the proxy did not load its new setting, so all calls went to one of the 2 processes. Result: good at 5, bad at 7, the same as the run with 1 process.
- Not ready for permanent use with more than 1 process: the progress of a running call (`get_call_result`), the conference (bring the user into the call) and two locks (minute packs, plan upgrade) live in the memory of one process (`live_calls.py`, `conference.py`, `packs.py`, `provisioning.py`).
- After the run: 1 web process, proxy with 1 target, daily call limit 20, account limit 3, service limit 4, test account closed.
