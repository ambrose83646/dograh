# Hold time does not use the account's minutes

Service: `https://need-perth-mother-successfully.trycloudflare.com`

- **PASS** With a limit of 60 seconds for a call, a call with a hold of about 123 seconds is not cut: the agent gets the answer from the person  
  true hold 123 s; recorded hold 120 s in [{'from_second': 7, 'seconds': 120}]; call 156 s, counted 36 s
- **PASS** A hold that does not end: the service ends the call at the limit of 168 seconds for a call with a hold, 10 seconds more at most, and counts only the time before the hold  
  recorded hold 165 s in [{'from_second': 7, 'seconds': 165}]; call 172 s, counted 7 s; call_duration_exceeded
- **PASS** A call with no hold: the service ends it at the limit of 60 seconds, 10 seconds more at most  
  recorded hold 0 s in []; call 62 s, counted 62 s; call_duration_exceeded
