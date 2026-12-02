# Limits for calls at the same time

Service: `https://spell-safer-publicly-facial.trycloudflare.com`. Limits: 3 calls for one account, 4 calls for all accounts.

- **PASS** The account status shows the most calls at the same time  
  max_calls_at_the_same_time: 3
- **PASS** An account starts 3 calls at the same time, and the next call is refused with the cause and what to do  
  3 started; open now: 3; refusal: This account has 3 calls in progress, which is the most that it can have at the same time. Wait until one of them ends, or end one
- **PASS** A second account starts call number 4 of the service. Its next call is refused, with 1 call of its own open, and the refusal says that the service is full, not the account  
  open: 3 + 1; refusal: All phone lines of DanaDial are in use at this moment. Tell the user, and try again in one minute. No minutes were used.
- **PASS** The refused calls made no call record and used no minutes, and 3 more refused requests do not change that  
  records of the second account: 1; minutes used: 0.0; 3 more requests: 0 started
- **PASS** After one call ended, the service takes one more call in a few seconds, and is full again with 4 calls open  
  new call after 3 s; open calls: 2 + 2; next request: All phone lines of DanaDial are in use at this moment. Tell the user, 
- **PASS** With all calls ended, an account can call again  
  after 3 s: {'call_id': 326, 'status': 'ringing', 'to': '+12088864742', 'from': '+12085050523', 'minutes_remaini
