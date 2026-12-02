# Calling platform verification

- Result: **PASS** (49 of 49 checks)
- Service: http://localhost:8000
- Run: 1202232912 (2026-12-02T23:29:12.467641+00:00)

| Check | Result | Detail |
| --- | --- | --- |
| MCP refuses a client with no key and a client with a made-up key | PASS | no key: HTTP 401; made-up key: HTTP 401 |
| A person without the operator secret cannot make an email account | PASS | HTTP 403 |
| A sign-in request sends one text with a code; a second request in the same minute, a number abroad, and a stranger while signup is closed get no text | PASS | first 200, second 429, abroad 403, closed n/a, texts 1 |
| Only the right code for the right number signs in, and a code works one time | PASS | wrong 401, other number 401, right 200, replay 401 |
| After five wrong guesses the code is dead, and the same phone signs in to the same account, not a new one | PASS | guesses [401, 401, 401, 401, 401], right code after them 401, same account True |
| The sign-in answer gives the real end of the token; sign-out stops that token at once and leaves the user's other session | PASS | token lifetime 30.0 days, same as in the token: True; before 200, sign-out 204, after 401, other session 200, no token 401 |
| Each new user gets a separate account with its own Twilio subaccount, its own allowance, and no bought number | PASS | accounts 500162 and 500163; subaccounts ...d2ac24 and ...0d6313; 10.0 free minutes each |
| Only the operator can give an account a number for inbound calls | PASS | clinic number +12088864742; user attempt: HTTP 404 |
| A user with no caller ID cannot place a call, and cannot make the service phone an unapproved number for a check | PASS | no caller ID: 'No call was placed: tell the user that. This account has no caller ID yet. Use start_caller_id_verification with a phone number the user owns, then place the call.' |
| A user verifies a phone they own with a keypad code and then calls from that number, with no number bought | PASS | caller ID +12085050523 |
| A phone number that belongs to one account cannot be the caller ID of a different account | PASS | refusal: 'This phone number belongs to another account. One phone number can be used on one account only.' |
| A user saves inbound rules through MCP and reads them back | PASS |  |
| Calls to an unapproved number, the user's own number, and a malformed number are refused and start nothing | PASS | unapproved: 'skipped: the service is past its test period' |
| Calls to a number outside the United States and Canada, and to a premium-rate number, are refused and start nothing | PASS | abroad: 'Calls to this country are not available. Allowed prefixes: +1.'; premium: 'This service calls numbers in the United States and Canada only. This number is not a valid number there, or it is in a different country or a premium-rate range.' |
| The outbound call completes and the assistant reads a multi-turn transcript | PASS | completed, 123 s, 16 turns |
| The caller's agent negotiated: Wednesday was refused and Thursday 9 am was booked | PASS |  |
| The caller's transcript holds the confirmation code that exists only in the clinic's saved rules | PASS | code RD-2069; digits heard: 29989920694592069 |
| The inbound call was answered with the clinic's saved greeting and rules while no assistant was connected | PASS | 15 turns; from +12085050523 |
| Twilio recorded the outbound leg in the caller's subaccount and the inbound leg in the clinic's subaccount | PASS | 2 call records in the caller's subaccount, 1 in the clinic's |
| A user cannot read the other user's call record or transcript through MCP | PASS | refusals: 'Call 376 not found' / 'Call 375 not found' |
| The same holds on the REST API with a signed-in session | PASS | other's call: HTTP 404; own call: HTTP 200 |
| A user cannot read the other user's agent rules | PASS |  |
| A user cannot list or revoke the other user's access keys | PASS | revoke attempt: HTTP 404 |
| A user cannot choose a caller number and cannot reach the provider keys, phone numbers, or agents through the underlying Dograh API | PASS | {"GET /api/v1/workflow/summary": 404, "GET /api/v1/organizations/telephony-config": 404, "GET /api/v1/user/configurations/user": 404, "GET /api/v1/model-connections": 404, "GET /api/v1/workflow/1/runs/376": 404, "POST /api/v1/public/agent/workflow/00000000-0000-0000-0000-000000000000": 404, "POST /a |
| A user cannot use the operator controls on another account | PASS | HTTP 404 |
| A user changes the agent's voice through MCP, and the other user's voice does not change | PASS | clinic voice: ara; unknown voice: 'Unknown voice. The voices are: eve, ara, leo, rex, sal.' |
| When a voicemail box answers, the agent leaves the given message, ends the call, and reports voicemail | PASS | answered_by voicemail, 23 s; agent said: 'This is Dana Dial, an AI assistant. Hello, this is the assistant of Riverside Dental with a reminder of your cleaning on Thursday at nine. To change it, call us' |
| With no voicemail message from the client, the service leaves a message written from the task: it names the caller and the person, asks for a reply, and keeps the private details out | PASS | answered_by voicemail, 22 s; agent said: 'hello. this is dana dial, an ai assistant calling for riverside dental. this message is for sam carter. i’m calling about a private matter. please contact riverside dental. thank you. goodbye.' |
| When a call screener answers, the agent gives the name and reason, waits, and then does the task with the person | PASS | answered_by person, screener True, 55 s, price 160; agent said: 'this is dana dial, an ai assistant calling for dana reyes, about the bike you advertised. hello, this is dana dial, an ai assistant calling for dana reyes about the bike in your advertisement. is it still for sale? thank' |
| When the other person ends the call first, the assistant still gets a result summary with the answer | PASS | ended by end_call; summary: 'Dana Dial called Sam Carter for Dana Reyes to ask whether the advertised bike was still for sale. Sam confirmed it was available for $160 and ended the call.' |
| The agent gets through a two-step phone menu that takes keys only: the menu lets the call through only on the right option and the full member number | PASS | menu wanted ['4', '84495']; reached the desk: True; key entries Twilio heard: 2; service reports ['4', '84495'] |
| Behind the menu the agent brings back the answer of the desk, and the call record lists the keys it pressed | PASS | answered_by phone_menu, keys ['4', '84495'], 70 s; summary: 'Called Lakeside Medical Group to ask for the next check-up opening for Sam Carter. Robin at the appointments desk said the next opening was Tuesday at 10:00 and put the patient down for that time.' |
| The agent presses no keys on calls that a person, a voicemail box, or a call screener answers | PASS | keys: [None, None, None] |
| A call that a person answered reports that a person answered | PASS | answered_by person |
| A user at the free allowance cannot start another call | PASS | used 2.0 min of 1; refusal: 'The 1 free call minutes are used. The user must start the monthly plan at https://danadial.com/dashboard/billing before this account can make more calls.' |
| A user cannot give a plan to their own account, and a period that ends before it starts is refused | PASS | tenant 404, backwards 422 |
| A monthly plan unblocks a user whose free minutes are used, and earlier calls do not count against the plan | PASS | status {'plan': 'Starter', 'minutes_total': 100.0, 'minutes_used': 0.0, 'can_call': True} |
| A plan with its minutes used blocks calls until the renewal starts the count again | PASS | refusal: 'The call minutes of the Starter plan are used for this period. The minutes renew on January 1, 2027. To call before that date, the user can get more minutes at https://danadial.com/dashboard/billing. Until then this account cannot make calls.'; after renewal used 0.0 |
| When a plan period is over without a renewal the user cannot call and does not get the free minutes again | PASS | refusal: 'The 1 free call minutes are used. The user must start the monthly plan at https://danadial.com/dashboard/billing before this account can make more calls.' |
| The assistant is warned when less than 20% of the minutes remain, and not when many remain | PASS | note: 'Less than 20% of the call minutes of this period remain: 0.6 of 5. Tell the user. A call ends when the minutes are used. The minutes renew on January 1, 2027; the user can get more minutes at https://danadial.com/dashboard/billing.'; place_call said minutes_remaining 0.6, max_minutes_this_cal |
| A call that starts with about half a minute left ends when the minutes are used, and the next call is refused | PASS | 35 s were left (to the nearest 3 s); the call ran 35 s; the hold script is 100 s long; after it minutes_remaining 0.0; refusal: 'The call minutes of the Starter plan are used for this period. The minutes renew on January 1, 2027. To call before that date, the user can get more minutes at https://dan |
| With more than 5 minutes left no minute pack is requested; a call that takes the minutes below 5 requests one pack while the call is in progress, and later status requests do not request it again | PASS | request before the call: None; request seen while the call was in_progress; call ran 123 s; billing system received 1 request(s), all signed: True, remaining seconds in them: [299] |
| A paid pack adds its minutes one time, a user cannot add a pack, and the next low state requests the next pack | PASS | user 404; remaining 320 s -> 380 s after the same payment two times; billing system received 2 request(s), all signed: True, remaining seconds in them: [299, 250] |
| A call is not cut at the remaining minutes while a pack can still come; with no payment the next call is refused; at the limit of packs no more are requested and the refusal names the limit | PASS | 40 s were left and the call ran 88 s, all s counted, to the last day of the list; refusal with no payment: 'The call minutes of this account are used. A paid pack of more minutes is added automatically, and that payment is not complete. Try again in one minute. If the call is refused again, the user |
| At the renewal the unused pack minutes stay and the used pack minutes do not come back | PASS | pack seconds after the renewal: 70 (expected 70), after a second renewal: 70; minutes_total 11.2 |
| The operator restores the allowance and the user can call again | PASS |  |
| A user on a plan, with the free minutes used, places a real call; the operator can end the plan | PASS | call 384, end plan 200 |
| A call to a user at the free allowance is not answered and uses no call time | PASS | caller saw: completed, 0 s |
| A key the user revoked is refused | PASS | HTTP 401 |

## Outbound call, as the caller's assistant read it

Call 375: completed, 123 s, +12085050523 to +12088864742

```
[2026-12-02T23:30:05.978+00:00] user: Riverside Dental. This is the front desk. How can I help you?
[2026-12-02T23:30:11.732+00:00] assistant: Hello, this is Dana Dial, an AI assistant calling for Maria Lopez to book a new-patient teeth cleaning. Do you have a Wednesday morning appointment week?
[2026-12-02T23:30:23.538+00:00] user: Hi, Dana. We're closed Wednesday mornings for staff training. Next week, we have Tuesday at two thirty or Thursday at nine. Which works for Maria?
[2026-12-02T23:30:32.895+00:00] assistant: Thursday at nine works for Maria. Can you book that appointment?
[2026-12-02T23:30:37.858+00:00] user: Thursday at nine. I can book it once I have Maria's date of birth. What is it?
[2026-12-02T23:30:43.615+00:00] assistant: Maria’s date of birth is March fourteenth, nineteen eighty-eight.
[2026-12-02T23:30:48.898+00:00] user: March fourteenth nineteen eighty eight. Please confirm that's correct.
[2026-12-02T23:30:54.216+00:00] assistant: Yes, that’s correct.
[2026-12-02T23:30:57.298+00:00] user: Thank you. Shall I book Maria Lopez for a new patient cleaning next Thursday at nine
[2026-12-02T23:31:02.936+00:00] assistant: Yes, please book Maria for next Thursday at nine in the morning.
[2026-12-02T23:31:08.178+00:00] user: Maria Lopez is booked for Thursday at nine in the morning. Her confirmation code is r d two zero six nine. She'll need to bring a photo ID and her insurance card. Cancellations with less than twenty four hours notice cost forty five dollars. I've noted her cleaning appointment for Thursday at nine. Do you need anything else?
[2026-12-02T23:31:29.337+00:00] assistant: Thank you. I have Thursday at nine, and a forty-five-dollar fee for cancellations with less than twenty-four hours’ notice. I heard the code as R, D, two, zero, six, nine. Is that correct?
[2026-12-02T23:31:43.858+00:00] user: Yes. That's correct. RD two zero six nine.
Do you need anything else?
[2026-12-02T23:31:49.699+00:00] assistant: No, thank you. Maria is booked for Thursday at nine. I have the confirmed code, what she needs to bring, and the late-cancellation fee. Goodbye.
[2026-12-02T23:32:00.500+00:00] user: Thank you for calling. Goodbye.
[2026-12-02T23:32:04.260+00:00] assistant: Thank you, goodbye.
```

Agent's own summary:

```json
{
  "task_completed": true,
  "outcome_summary": "Dana Dial called Riverside Dental to book Maria Lopez for a new-patient teeth cleaning. Wednesday mornings were unavailable, so the front desk booked her for next Thursday at 9:00 a.m. and confirmed code RD2069. Maria must bring a photo ID and insurance card; cancellations with less than 24 hours\u2019 notice cost $45.",
  "follow_up_needed": "Maria should bring a photo ID and insurance card to the appointment."
}
```

## Inbound call, as the clinic's assistant read it afterwards

Call 376: completed, 120 s, +12085050523 to +12088864742

```
[2026-12-02T23:30:05.243+00:00] assistant: Riverside Dental, this is the front desk. How can I help you?
[2026-12-02T23:30:12.077+00:00] user: Hello. This is Dana Dial, an AI assistant calling from Maria Lopez to book a new patient teeth cleaning. Do you have a Wednesday morning appointment next week?
[2026-12-02T23:30:22.645+00:00] assistant: Hi, Dana. We’re closed Wednesday mornings for staff training. Next week, we have Tuesday at two thirty or Thursday at nine. Which works for Maria?
[2026-12-02T23:30:33.356+00:00] user: Thursday at nine works for Maria.
Can you book that appointment
[2026-12-02T23:30:37.366+00:00] assistant: Thursday at nine. I can book it once I have Maria’s date of birth. What is it?
[2026-12-02T23:30:44.237+00:00] user: Maria's date of birth is March fourteenth nineteen eighty eight.
[2026-12-02T23:30:48.407+00:00] assistant: March fourteenth, nineteen eighty-eight. Please confirm that’s correct.
[2026-12-02T23:30:54.796+00:00] user: Yes. That's correct.
[2026-12-02T23:30:56.727+00:00] assistant: Thank you. Shall I book Maria Lopez for a new-patient cleaning next Thursday at nine?
[2026-12-02T23:31:03.356+00:00] user: Yes. Please book Maria for next Thursday at nine in the morning.
[2026-12-02T23:31:07.608+00:00] assistant: Maria Lopez is booked for Thursday at nine in the morning. Her confirmation code is R, D, two, zero, six, nine. She’ll need to bring a photo ID and her insurance card. Cancellations with less than twenty-four hours’ notice cost forty-five dollars. I’ve noted her cleaning appointment for Thursday at nine. Do you need anything else?
[2026-12-02T23:31:29.836+00:00] user: Thank you. I have Thursday at nine and a forty five dollar fee for cancellations with less than twenty four hours notice. I heard the code as r d two zero six nine. Is that correct?
[2026-12-02T23:31:42.969+00:00] assistant: Yes, that’s correct: R, D, two, zero, six, nine. Do you need anything else?
[2026-12-02T23:31:50.476+00:00] user: No. Thank you.
Maria is booked for Thursday at nine. I have the confirmed code, what she needs to bring, and the late cancellation fee.
[2026-12-02T23:32:00.011+00:00] assistant: Thank you for calling. Goodbye.
```

Agent's own summary:

```json
{
  "caller_name": "Dana Dial",
  "call_summary": "Dana Dial, an AI assistant calling for Maria Lopez, requested a new-patient teeth cleaning next Wednesday morning. The front desk said it was closed Wednesday mornings and booked Maria for Thursday at nine, providing confirmation code RD2069, instructions to bring a photo ID and insurance card, and a $45 fee for cancellations with less than 24 hours\u2019 notice. No callback number or message was left."
}
```

## Call answered by a voicemail box

Call 377: completed, 23 s, +12088864742 to +12085050523

```
[2026-12-02T23:32:24.897+00:00] user: Hi. You have reached Sam Carter. I cannot take your call right now. Please leave a message after the tone.
[2026-12-02T23:32:31.573+00:00] assistant: This is Dana Dial, an AI assistant. Hello, this is the assistant of Riverside Dental with a reminder of your cleaning on Thursday at nine. To change it, call us and give the reference 1 2 3. Goodbye.
```

## Call answered by a call screener, then a person

Call 379: completed, 55 s, +12088864742 to +12085050523

```
[2026-12-02T23:33:20.821+00:00] user: Hi. Before I try to connect you, please say your name and the reason for your call.
[2026-12-02T23:33:25.584+00:00] assistant: This is Dana Dial, an AI assistant calling for Dana Reyes, about the bike you advertised.
[2026-12-02T23:33:34.462+00:00] user: Thank you. Please stay on the line.
Hello. This is Sam Carter speaking. Go ahead.
[2026-12-02T23:33:46.933+00:00] assistant: Hello, this is Dana Dial, an AI assistant calling for Dana Reyes about the bike in your advertisement. Is it still for sale?
[2026-12-02T23:33:58.462+00:00] user: Yes. The bike is still for sale.
The price is one hundred sixty dollars. That is all I can tell you. Goodbye.
[2026-12-02T23:34:06.896+00:00] assistant: Thank you. The bike is still for sale for one hundred sixty dollars. Goodbye.
```

## Call answered by a phone menu that takes keys only

Call 380: completed, 70 s, +12088864742 to +12085050523

```
[2026-12-02T23:34:30.505+00:00] user: Thank you for calling Lakeside Medical Group. Please listen to all options. For medical records, press one. For the pharmacy, press two. For billing, press three. For appointments, press four.
Please enter the patient's five digit member number.
Thank you. One moment, please.
Appointments desk.
This is Robin. How can I help you?
[2026-12-02T23:35:02.664+00:00] assistant: Hello, this is Dana Dial, an AI assistant calling for Sam Carter to ask about the next opening for a check-up. What day and time is available?
[2026-12-02T23:35:13.426+00:00] user: Okay.
The next opening for a checkup is Tuesday at ten o'clock.
I have put the patient down for that time. Goodbye.
[2026-12-02T23:35:22.985+00:00] assistant: Thank you. I have Tuesday at ten o’clock for Sam Carter’s check-up. Goodbye.
```

Agent's own summary:

```json
{
  "task_completed": true,
  "outcome_summary": "Called Lakeside Medical Group to ask for the next check-up opening for Sam Carter. Robin at the appointments desk said the next opening was Tuesday at 10:00 and put the patient down for that time.",
  "follow_up_needed": ""
}
```
