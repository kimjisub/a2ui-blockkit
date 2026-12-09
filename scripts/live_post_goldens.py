#!/usr/bin/env python3
"""Live acceptance: post every message golden in tests/golden/ to a real Slack channel.

The test suite only checks goldens against ``lint_blocks``; Slack itself validates more at post
time (it downloads image URLs, checks workflow triggers, refuses some elements in messages). This
script sends each golden's ``text`` + ``blocks`` with ``chat.postMessage`` and reports what Slack
said, so a release can be checked against the real API. ``modal_*`` goldens are views, not
messages, and are skipped.

Usage::

    SLACK_BOT_TOKEN=xoxb-... python scripts/live_post_goldens.py --channel C0123456789 \\
        [--thread-ts 1700000000.000100] [--only card_native,carousel] [--out results.json]

Needs ``chat:write`` (and the bot in the channel). Exit status is 1 if any fixture was rejected.
Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = "https://slack.com/api/chat.postMessage"


def post(token: str, payload: dict) -> dict:
    """One chat.postMessage call; waits out a 429 once (a rate-limited call had no effect)."""
    body = json.dumps(payload).encode("utf-8")
    for attempt in range(2):
        req = urllib.request.Request(API, data=body, method="POST", headers={
            "Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and attempt == 0:
                time.sleep(float(exc.headers.get("Retry-After") or 5))
                continue
            return {"ok": False, "error": f"http_{exc.code}"}
    return {"ok": False, "error": "rate_limited"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--channel", required=True, help="channel id to post into")
    ap.add_argument("--thread-ts", default="", help="post as replies in this thread")
    ap.add_argument("--golden-dir", default=str(ROOT / "tests" / "golden"))
    ap.add_argument("--only", default="", help="comma-separated fixture names (default: all message goldens)")
    ap.add_argument("--out", default="results.json", help="where to write the per-fixture results")
    ap.add_argument("--delay", type=float, default=1.2, help="seconds between posts (chat.postMessage ~1/s)")
    args = ap.parse_args(argv)

    token = os.environ.get("SLACK_BOT_TOKEN", "")
    if not token:
        print("SLACK_BOT_TOKEN is not set", file=sys.stderr)
        return 2
    only = {n.strip() for n in args.only.split(",") if n.strip()}
    paths = sorted(p for p in Path(args.golden_dir).glob("*.json") if not p.stem.startswith("modal_"))
    if only:
        paths = [p for p in paths if p.stem in only]
    if not paths:
        print("no message goldens selected", file=sys.stderr)
        return 2

    results = []
    for i, path in enumerate(paths):
        golden = json.loads(path.read_text())
        payload = {"channel": args.channel, "text": golden.get("text") or path.stem,
                   "blocks": golden.get("blocks") or [], "unfurl_links": False, "unfurl_media": False}
        if args.thread_ts:
            payload["thread_ts"] = args.thread_ts
        resp = post(token, payload)
        meta = resp.get("response_metadata") or {}
        row = {"fixture": path.stem, "ok": bool(resp.get("ok")), "error": resp.get("error"), "ts": resp.get("ts"),
               "messages": meta.get("messages") or [], "warnings": meta.get("warnings") or resp.get("warning") or []}
        results.append(row)
        print(f"{'ok   ' if row['ok'] else 'ERROR'} {path.stem}" + (f"  {row['error']}" if row["error"] else ""))
        for m in row["messages"]:
            print(f"      {m}")
        if i < len(paths) - 1:
            time.sleep(args.delay)

    failed = [r["fixture"] for r in results if not r["ok"]]
    Path(args.out).write_text(json.dumps({"channel": args.channel, "thread_ts": args.thread_ts or None,
                                          "posted": len(results), "accepted": len(results) - len(failed),
                                          "rejected": failed, "results": results}, ensure_ascii=False, indent=2) + "\n")
    print(f"\n{len(results) - len(failed)}/{len(results)} accepted" + (f"; rejected: {', '.join(failed)}" if failed else "")
          + f"\nresults: {args.out}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
