# Which test to run before a deploy

Rule: run the script of the changed area and the smoke run. Run the full
suite only when the shared call path, the allowance, plans or packs change.

| Run | Command (inside `replit secrets exec --keys PLATFORM_TWILIO_ACCOUNT_SID,PLATFORM_TWILIO_AUTH_TOKEN --`) | Time |
| --- | --- | --- |
| Smoke: sign-up, phone check, one real call, one user cannot read another | `/root/run/verify.sh --smoke --out DIR` | about 4 min |
| Full suite (outbound), 45 checks | `/root/run/verify.sh --out DIR` | 14 min |
| Full suite with inbound checks (version 1 is outbound only) | `/root/run/verify.sh --inbound --out DIR` | 14 min, 49 checks |
| Limits of calls at the same time | `/root/run/call_limits_test.sh DIR` | 2 min |
| First conversation, web site open | `/root/run/first_conv_test.sh DIR` | 2 min |
| Setup by the assistant, end_call, billing link | `/root/run/setup_test.sh DIR` | 5 min |

The checks assert states and results (records, call counts, minutes, HTTP
codes, what the other phone heard). They do not assert the words of
instructions or refusals: those are in the evidence of each report for a
person to read.
