# What the log of each web process says

Requests that came with /w/<index>, counted by the process that got them.
The menu call (22:08 UTC) ran on process 0. The call that brings the user in (22:21 UTC) ran on process 1.

## Process 0

```
22:08:38 "WebSocket /w/0/api/v1/telephony/ws/352/500167/387/<signature>" [accepted]
22:08:45 "WebSocket /w/0/api/v1/telephony/ws/352/500167/387/<signature>" [accepted]
```

Requests for a different process that came here: 1 (step 4 of the test sends it, and it is refused)

## Process 1

```
22:09:46 "GET /w/1/api/v1/platform/internal/live-calls/1 HTTP/1.1" 404
22:21:11 "POST /w/1/api/v1/platform/conference/<token>/user HTTP/1.1" 200
22:21:12 "POST /w/1/api/v1/platform/conference/<token>/join HTTP/1.1" 200
22:21:12 "WebSocket /w/1/api/v1/platform/conference/<token>/media" [accepted]
22:22:15 "POST /w/1/api/v1/platform/conference/<token>/status HTTP/1.1" 204
```

Requests for a different process that came here: 0

