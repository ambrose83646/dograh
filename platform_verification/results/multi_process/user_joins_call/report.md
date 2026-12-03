# Calling platform verification

- Result: **PASS** (7 of 7 checks)
- Service: http://localhost:8011
- Run: 1203221957 (2026-12-03T22:19:57.613257+00:00)

| Check | Result | Detail |
| --- | --- | --- |
| Maria has a verified phone, and place_call lets her assistant turn the join feature off | PASS | caller ID +12085050523 |
| The agent phones the user's verified number from the service line, and the user joins with key 1 | PASS | calls to the user's phone: [{'from': '+16508443262', 'status': 'completed', 'seconds': 64, 'created': '2026-12-03T22:21:04+00:00'}] |
| The user and the other party talk directly: each side's words are in the audio of the correct channel | PASS | 13 lines in 63 s: other_party: Hello, Maria. / other_party: This is Dana at card services. / other_party: Please tell me the last four digits of the damaged card. / user: Hello, Dana. / user: This is Maria Lopez. / user: The last four digits are 1260. / other_party: Thank you. / other_party: That is |
| The agent heard the direct talk: its result has the reference and the day, which were said only there | PASS | summary: 'Maria Lopez requested a replacement for her damaged Riverside Bank card. Dana at card services verified Maria’s identity and confirmed that the new card ships Thursday; the order reference is 8231.' |
| The agent took no part in the direct talk: the words were not spoken to it, and it did not answer them | PASS | agent heard: 'am sorry. I cannot order a card with an assistant. I must speak with Maria Lopez herself. to check her identity. Can you get her on the line? I will hold. Yes. That is all correct. Thank you. Goodbye.' |
| The transcript is one record: the words of the direct talk are in it at the correct place, each with the correct speaker | PASS | speakers in order: ['user', 'assistant', 'user', 'talk:other person', 'talk:other person', 'talk:other person', 'talk:your user', 'talk:your user', 'talk:your user', 'talk:other person', 'talk:other person', 'talk:other person', 'talk:other person', 'talk:your user', 'talk:your user', 'talk:your use |
| When the user hangs up, the agent continues with the other party and closes the call | PASS | 148 s; agent after the talk: ', and i heard the order reference as eight, two, three, one. is that correct? hello, are you still thank you. maria’s replacement card ships thursday, and the confirmed order reference is eight, two, three, one. goodbye.' |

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
