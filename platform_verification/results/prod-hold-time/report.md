# Hold time does not use the account's minutes

Service: `https://app.danadial.com`

- **PASS** A queue that plays one message and then 3 minutes of music with no words: the recorded hold is the true hold, 15 seconds less at most and 5 seconds more at most  
  true hold 215 s; recorded hold 214 s in [{'from_second': 7, 'seconds': 214}]; call 253 s, counted 39 s
- **PASS** After the music, the agent talks to the person and gets the answer  
  {'task_completed': True, 'outcome_summary': 'Lena Fischer asked whether Bright Bikes is open Saturday and what its hours are. Sam confirmed that the store is open Saturday from 9 a.m. to 5 p.m.', 'fol
- **PASS** A queue that plays a message each 20 seconds: the messages do not end the hold. The recorded hold is the true hold, 15 seconds less at most and 5 seconds more at most, in one period  
  true hold 99 s; recorded hold 96 s in [{'from_second': 7, 'seconds': 96}]; call 135 s, counted 39 s
- **PASS** An employee is quiet for 8 seconds with no word about a hold, and later asks the agent to hold for 40 seconds: only the hold that was asked is recorded, as one period that starts after the quiet time  
  true hold 40 s; recorded hold 40 s in [{'from_second': 34, 'seconds': 40}]; call 89 s, counted 49 s
- **PASS** A phone menu, and 20 seconds of silence while the menu connects the call, are not a hold: the full call counts  
  recorded hold 0 s in []; call 66 s, counted 66 s
- **PASS** In each record, the time that counts plus the hold time is the length of the call, and each hold period is in the call  
  {'call_duration_seconds': 253, 'billable_seconds': 39, 'hold_seconds_excluded': 214, 'hold_periods': [{'from_second': 7, 'seconds': 214}]}; {'call_duration_seconds': 135, 'billable_seconds': 39, 'hold_seconds_excluded': 96, 'hold_periods': [{'from_second': 7, 'seconds': 96}]}; {'call_duration_seconds': 89, 'billable_seconds': 49, 'hold_seconds_excluded': 40, 'hold_periods': [{'from_second': 34, 'seconds': 40}]}; {'call_duration_seconds': 66, 'billable_seconds': 66, 'hold_seconds_excluded': None, 'hold_periods': None}
- **PASS** The account's used minutes are the counted time of its calls, not their full length  
  account: 3.2 minutes used (192 s); calls: 193 s counted, 543 s full length
- **PASS** With 70 seconds of minutes left, a call with a hold of about 123 seconds is not cut during the hold: the agent gets to the person and talks to him  
  true hold 123 s; recorded hold 120 s in [{'from_second': 7, 'seconds': 120}]; call 193 s, counted 73 s
- **PASS** The minutes count again after the hold: the call is ended when its counted time gets to the 70 seconds that were left, 10 seconds more at most  
  true hold 123 s; recorded hold 120 s in [{'from_second': 7, 'seconds': 120}]; call 193 s, counted 73 s; ended by: None, call_duration_exceeded
- **PASS** After that call the account has no minutes left and cannot call  
  can_call False, minutes_remaining 0.0
