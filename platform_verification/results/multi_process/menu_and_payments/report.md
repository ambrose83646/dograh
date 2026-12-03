# Calling platform verification

- Result: **PASS** (6 of 6 checks)
- Service: http://localhost:8011
- Run: 1203220811 (2026-12-03T22:08:11.410060+00:00)

| Check | Result | Detail |
| --- | --- | --- |
| Step 1: four first requests of a new account, two to each process at the same moment, set the account up one time | PASS | 1 Twilio subaccount(s); answers: ['ok', 'ok', 'ok', 'ok'] |
| Step 2: during the call, the process that does not run it shows the seconds and the words so far, the same as the process that runs it | PASS | the call ran on process [0]; 17 samples during the call; the other process showed [(3, 0), (7, 0), (11, 0), (15, 0), (19, 0), (23, 0), (28, 0), (32, 0), (36, 0), (40, 0), (44, 0), (48, 84), (52, 84), (56, 84), (60, 84), (64, 122), (68, 122)] (seconds, words) |
| Step 2: after each of the two key entries the call continues on its process: the agent hears the desk behind the menu and brings back the answer | PASS | keys ['4', '36618'] (right: ['4', '36618']); key entries Twilio heard: 2; right answer Friday at two; summary: 'Dana Dial called Lakeside Medical Group for Sam Carter to ask about the next check-up opening. Robin at the appointments desk said the next opening was Friday at 2:00 and put Sam down for  |
| Step 2: after the call no entry for it stays in the shared store | PASS | entries: [] |
| Step 3: 16 different payments, 8 to each process at the same moment, add 16 packs; one payment that is reported 8 times adds one pack | PASS | {'added_of_16_different': 16, 'added_of_8_same': 1, 'pack_seconds': 1020, 'packs_added': 17} |
| Step 4: the proxy sends an address of a process to that process; process 0 refuses an address of process 1; the progress address between processes refuses a request with no proof or a wrong proof | PASS | by the proxy: HTTP [200, 200]; wrong process: HTTP 421; no proof: HTTP 404; wrong proof: HTTP 404 |

## Outbound call, as the caller's assistant read it

Call None: None, None s, None to None

```
(no transcript)
```

## Inbound call, as the clinic's assistant read it afterwards

Call None: None, None s, None to None

```
(no transcript)
```

## Call answered by a voicemail box

Call None: None, None s, None to None

```
(no transcript)
```

## Call answered by a call screener, then a person

Call None: None, None s, None to None

```
(no transcript)
```

## Call answered by a phone menu that takes keys only

Call None: None, None s, None to None

```
(no transcript)
```
