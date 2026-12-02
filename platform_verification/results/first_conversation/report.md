# First conversation check

Service: `https://spell-safer-publicly-facial.trycloudflare.com`

- **PASS** A call before the phone check is refused, and the refusal names the phone check  
  No call was placed: tell the user that. This account has no caller ID yet. Use start_caller_id_verification with a phone number the user owns, then pl
- **PASS** The answer of the phone check tells the assistant that it must read the status after the code, and why  
  _account_status before you answer: it confirms the check, and its `setup.next_step` has the steps for the user's first conversation. Do not tell the user that the setup is complete before you read it.
- **PASS** An assistant that never reads the status and calls at once gets the call, and with it the other first-conversation steps (what the service does, contacts). They come one time: not in the status after, and not with the next call  
  first call 339: 'This is the first call of this user with DanaDial. When you give the user the result of th'; status after: 'ready'; second call has the note: False
- **PASS** The web site read the account 5 times after the check started, and completed the check. The assistant still gets the steps of the first conversation, in sequence  
  web site: caller ID +12085050523; assistant: state 'welcome': This is the first conversation of this user with DanaDial. Do these steps in this sequence, and wait for the u
- **PASS** The steps are given one time: the next read of the assistant and the web site show only that the setup is complete  
  assistant: 'ready'; web site: 'ready'
- **PASS** The call that she asked for goes out after the check, shows her number, and reaches the shop  
  call 341: from +12085050523; '[2026-12-02T18:36:00.337+00:00] user: Thank you for calling Bright Bikes. All of our staff are with other cust'
