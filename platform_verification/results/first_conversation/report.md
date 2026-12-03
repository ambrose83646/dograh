# First conversation check

Service: `https://sin-whale-manchester-bedrooms.trycloudflare.com`

- **PASS** A call before the phone check is refused and makes no call record  
  No call was placed: tell the user that. This account has no caller ID yet. Use start_caller_id_verification with a phone number the user owns, then pl
- **PASS** An assistant that never reads the status and calls at once gets the call, and with it a note for the first conversation. The note comes one time: not in the status after, and not with the next call  
  first call 361: 'This is the first call of this user with DanaDial. When you give the user the result of th'; status after: 'ready'; second call has the note: False
- **PASS** The web site read the account 4 times after the check started, and completed the check. The assistant still gets the steps of the first conversation  
  web site: caller ID +12085050523; assistant: state 'welcome': This is the first conversation of this user with DanaDial. Do these steps in this sequence, and wait for the u
- **PASS** The steps are given one time: the next read of the assistant and the web site show only that the setup is complete  
  assistant: 'ready'; web site: 'ready'
- **PASS** The call that she asked for goes out after the check, shows her number, and reaches the shop  
  call 363: from +12085050523; '[2026-12-02T23:13:54.724+00:00] user: Thank you for calling Bright Bikes. All of our staff are with other cust'
