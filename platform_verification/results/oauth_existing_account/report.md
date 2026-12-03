# Existing account consent check

Service: `https://civil-stolen-storm-packets.trycloudflare.com`

- **PASS** The consent address sends the browser to the sign-in page of the web site, with the consent step. "Allow" with no sign-in gives no code and makes no account: it goes to the same page  
  page: HTTP 303 to https://site.example/connect?request=3CDTmV2; "Allow" with no sign-in: HTTP 303 to https://site.example/connect?request=3CDTmV2
- **PASS** The web site gets the name of the assistant and where the browser goes after, and can ask two times  
  HTTP 200: {"client_name":"Grok Bot <b>","returns_to":"anysphere.cursor-mcp"}
- **PASS** A request with no session or with a made-up session is refused, and the consent step stays valid for Maria  
  no session 401, made-up 401; step after: HTTP 200
- **PASS** "Allow" of a signed-in person sends the code to the callback of the host with its state, and makes no new account  
  HTTP 200 to cursor://anysphere.cursor-mcp/oauth/callback; tokens HTTP 200; new accounts: []
- **PASS** The assistant reads Maria's account: her plan and her minutes  
  assistant: plan 'Existing account check plan', 50.0 minutes; web site: plan 'Existing account check plan', 50.0 minutes
- **PASS** The token of Maria's assistant cannot connect one more assistant to her account  
  HTTP 401
- **PASS** A consent step that Maria used cannot be used again, by the web site or by the page of the service, and its code works one time  
  web site again 404; page 400; form 400; code again 401
- **PASS** "Cancel" on the web site tells the host and gives no tokens  
  HTTP 200: cursor://anysphere.cursor-mcp/oauth/callback?error=access_denied&error_descripti; tokens HTTP 401
- **PASS** After Maria signs out of the web site, her session cannot connect an assistant, and the assistant that she connected still works  
  sign-out 204; request after 401
- **PASS** The owner of a closed account cannot connect an assistant to it  
  same account after a new sign-in: True; HTTP 403
- **PASS** A new person signs in on the web site and gets one account: the assistant and the web site read the same account, which is not Maria's, and no account with no phone is made  
  account 500121 (Maria's was 500120); assistant: plan None, 10.0 minutes, setup verify_phone
