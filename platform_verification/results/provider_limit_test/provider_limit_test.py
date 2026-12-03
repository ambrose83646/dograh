"""Provider-only load test: opens N streams to Deepgram Flux or xAI voice, with no phone calls.

Usage (keys come from the environment, never from arguments):
  python provider_limit_test.py sample OUT_DIR
  python provider_limit_test.py deepgram OUT_DIR --steps 100,300,1000 --hold 60
  python provider_limit_test.py xai OUT_DIR --steps 100,300,1000 --hold 60

A stream copies one call of the live service:
  deepgram: one websocket to /v2/listen (flux-general-multi, linear16, 8 kHz), audio sent in
            real time: a spoken sentence, then silence, repeated. Good = the stream stays open
            and each sentence gets an end-of-turn with text.
  xai:      one websocket to /v1/tts (voice eve, pcm), one sentence each 12 s. Good = each
            sentence gets audio and audio.done.
A step stops the run when more than 20 % of its streams fail.
"""

import argparse
import asyncio
import base64
import json
import multiprocessing as mp
import os
import random
import statistics
import sys
import time
import urllib.request
from pathlib import Path

import websockets

RATE = 8000
CHUNK_S = 0.16
SILENCE_S = 5.0
TTS_PERIOD_S = 12.0
SENTENCE = "Hello, this is Dana Dial. How are you today?"
SAMPLE_TEXT = "Yes, Tuesday at three is good for me. Please send me a text message to confirm."
PROCS = 4


def make_sample(out: Path):
    req = urllib.request.Request(
        "https://api.x.ai/v1/tts",
        data=json.dumps(
            {
                "text": SAMPLE_TEXT,
                "voice_id": "ara",
                "language": "en",
                "output_format": {"codec": "pcm", "sample_rate": RATE},
            }
        ).encode(),
        headers={
            "Authorization": f"Bearer {os.environ['PLATFORM_XAI_API_KEY']}",
            "Content-Type": "application/json",
            "User-Agent": "curl/8.5.0",
        },
    )
    audio = urllib.request.urlopen(req, timeout=60).read()
    (out / "speech_8k.pcm").write_bytes(audio)
    print(f"sample seconds={len(audio) / (RATE * 2):.1f}")


def status_of(exc: Exception) -> str:
    resp = getattr(exc, "response", None)
    if resp is not None:
        body = (getattr(resp, "body", b"") or b"")[:200].decode("utf-8", "ignore")
        return f"http_{resp.status_code} {body}".strip()
    return f"{type(exc).__name__}: {str(exc)[:160]}"


async def deepgram_stream(i, start_at, end_at, speech, res):
    await asyncio.sleep(max(0, start_at - time.time()))
    r = {"i": i, "connected": False, "error": None, "turns_sent": 0, "turns_ok": 0, "lat": []}
    res.append(r)
    url = (
        "wss://api.deepgram.com/v2/listen"
        f"?model=flux-general-multi&sample_rate={RATE}&encoding=linear16"
    )
    try:
        t0 = time.time()
        ws = await websockets.connect(
            url,
            additional_headers={"Authorization": f"Token {os.environ['PLATFORM_DEEPGRAM_API_KEY']}"},
            open_timeout=30,
            max_queue=None,
        )
    except Exception as e:
        r["error"] = "connect: " + status_of(e)
        return
    r["connected"] = True
    r["connect_s"] = round(time.time() - t0, 2)
    speech_end = [None]

    async def recv():
        async for raw in ws:
            m = json.loads(raw)
            if m.get("type") == "Error":
                r["error"] = "server: " + json.dumps(m)[:200]
            elif m.get("type") == "TurnInfo" and m.get("event") == "EndOfTurn":
                if (m.get("transcript") or "").strip() and speech_end[0]:
                    r["turns_ok"] += 1
                    r["lat"].append(round(time.time() - speech_end[0], 2))
                    speech_end[0] = None

    rt = asyncio.create_task(recv())
    chunk = int(RATE * 2 * CHUNK_S)
    silence = bytes(chunk)
    n_speech = [speech[k : k + chunk] for k in range(0, len(speech), chunk)]
    n_sil = int(SILENCE_S / CHUNK_S)
    try:
        nxt = time.time()
        # Random offset so that streams do not speak at the same moment.
        for _ in range(random.randint(0, n_sil)):
            await ws.send(silence)
            nxt += CHUNK_S
            await asyncio.sleep(max(0, nxt - time.time()))
        while time.time() < end_at:
            # Only count a sentence when its answer can come before the end.
            counted = time.time() + len(n_speech) * CHUNK_S + 4 < end_at
            for c in n_speech:
                await ws.send(c)
                nxt += CHUNK_S
                await asyncio.sleep(max(0, nxt - time.time()))
            if counted:
                r["turns_sent"] += 1
                speech_end[0] = time.time()
            for _ in range(n_sil):
                await ws.send(silence)
                nxt += CHUNK_S
                await asyncio.sleep(max(0, nxt - time.time()))
        await ws.send(json.dumps({"type": "CloseStream"}))
        await asyncio.sleep(1)
    except Exception as e:
        if not r["error"]:
            r["error"] = "dropped: " + status_of(e)
    finally:
        rt.cancel()
        try:
            await ws.close()
        except Exception:
            pass


async def xai_stream(i, start_at, end_at, _speech, res):
    await asyncio.sleep(max(0, start_at - time.time()))
    r = {"i": i, "connected": False, "error": None, "turns_sent": 0, "turns_ok": 0, "lat": []}
    res.append(r)
    url = f"wss://api.x.ai/v1/tts?voice=eve&language=en&codec=pcm&sample_rate={RATE}&with_timestamps=true"
    try:
        t0 = time.time()
        ws = await websockets.connect(
            url,
            additional_headers={"Authorization": f"Bearer {os.environ['PLATFORM_XAI_API_KEY']}"},
            open_timeout=30,
            max_queue=None,
        )
    except Exception as e:
        r["error"] = "connect: " + status_of(e)
        return
    r["connected"] = True
    r["connect_s"] = round(time.time() - t0, 2)
    try:
        await asyncio.sleep(random.uniform(0, TTS_PERIOD_S))
        while time.time() + TTS_PERIOD_S < end_at:
            sent = time.time()
            r["turns_sent"] += 1
            await ws.send(json.dumps({"type": "text.delta", "delta": SENTENCE + " "}))
            await ws.send(json.dumps({"type": "text.done"}))
            first = None
            done = False
            while time.time() - sent < TTS_PERIOD_S:
                try:
                    raw = await asyncio.wait_for(ws.recv(), TTS_PERIOD_S - (time.time() - sent))
                except asyncio.TimeoutError:
                    break
                m = json.loads(raw)
                if m.get("type") == "audio.delta" and m.get("delta") and first is None:
                    first = time.time() - sent
                elif m.get("type") == "audio.done":
                    done = True
                    break
                elif m.get("type") == "error":
                    r["error"] = "server: " + json.dumps(m)[:200]
                    break
            if first is not None and done:
                r["turns_ok"] += 1
                r["lat"].append(round(first, 2))
            await asyncio.sleep(max(0, TTS_PERIOD_S - (time.time() - sent)))
    except Exception as e:
        if not r["error"]:
            r["error"] = "dropped: " + status_of(e)
    finally:
        try:
            await ws.close()
        except Exception:
            pass


def worker(kind, ids, starts, end_at, speech, q):
    async def run():
        res = []
        fn = deepgram_stream if kind == "deepgram" else xai_stream
        await asyncio.gather(*(fn(i, s, end_at, speech, res) for i, s in zip(ids, starts)))
        return res

    q.put(asyncio.run(run()))


def pct(v, p):
    return round(sorted(v)[min(len(v) - 1, int(len(v) * p))], 2) if v else None


def run_step(kind, n, hold, speech, rate=25.0):
    ramp = max(4.0, n / rate)
    t0 = time.time() + 2
    end_at = t0 + ramp + hold
    q = mp.Queue()
    procs = []
    for p in range(PROCS):
        ids = list(range(p, n, PROCS))
        starts = [t0 + ramp * i / n for i in ids]
        pr = mp.Process(target=worker, args=(kind, ids, starts, end_at, speech, q))
        pr.start()
        procs.append(pr)
    rows = []
    for _ in procs:
        rows += q.get()
    for pr in procs:
        pr.join()
    lat = [x for r in rows for x in r["lat"]]
    sent = sum(r["turns_sent"] for r in rows)
    ok = sum(r["turns_ok"] for r in rows)
    errors = {}
    for r in rows:
        if r["error"]:
            key = r["error"].split(',"request_id"')[0][:120]
            errors[key] = errors.get(key, 0) + 1
    good = sum(1 for r in rows if r["connected"] and not r["error"] and r["turns_sent"] and r["turns_ok"] >= r["turns_sent"] - 1 and r["turns_ok"] > 0)
    return {
        "provider": kind,
        "streams": n,
        "ramp_seconds": round(ramp, 1),
        "new_streams_per_second": rate,
        "hold_seconds": hold,
        "connected": sum(1 for r in rows if r["connected"]),
        "refused_at_connect": sum(1 for r in rows if not r["connected"]),
        "dropped_or_server_error": sum(1 for r in rows if r["connected"] and r["error"]),
        "good_streams": good,
        "sentences_sent": sent,
        "sentences_answered": ok,
        "answer_seconds_median": round(statistics.median(lat), 2) if lat else None,
        "answer_seconds_p95": pct(lat, 0.95),
        "connect_seconds_p95": pct([r["connect_s"] for r in rows if r.get("connect_s") is not None], 0.95),
        "errors": errors,
        "stream_minutes": round(sum(1 for r in rows if r["connected"]) * (hold + ramp / 2) / 60),
    }, rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=["sample", "deepgram", "xai"])
    ap.add_argument("out")
    ap.add_argument("--steps", default="100,300,1000")
    ap.add_argument("--hold", type=int, default=60)
    ap.add_argument("--rate", type=float, default=25.0, help="new streams for each second")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.kind == "sample":
        make_sample(out)
        return
    speech = (out / "speech_8k.pcm").read_bytes() if a.kind == "deepgram" else b""
    summary = []
    for n in [int(x) for x in a.steps.split(",")]:
        s, rows = run_step(a.kind, n, a.hold, speech, a.rate)
        summary.append(s)
        (out / f"{a.kind}_{n}_streams.json").write_text(json.dumps(rows))
        (out / f"{a.kind}_summary.json").write_text(json.dumps(summary, indent=1))
        print(json.dumps(s), flush=True)
        if s["good_streams"] < 0.8 * n:
            print("STOP: more than 20 % of the streams failed", flush=True)
            break
        time.sleep(15)


if __name__ == "__main__":
    main()
