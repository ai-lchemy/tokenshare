"""Small session-scoped client. No GUI credentials or general controller access."""

import json
import os
import sys
import urllib.request
import urllib.error


def main(argv):
    if len(argv) != 2 or " ".join(argv) not in (
        "queue list",
        "queue submit",
        "session status",
        "session complete",
    ):
        raise SystemExit(
            "Usage: queue list | queue submit | session status | session complete. Supply JSON on stdin for writes."
        )
    action = " ".join(argv)
    payload = json.load(sys.stdin) if argv[1] in ("submit", "complete") else {}
    if not os.getenv("TS_PORT") or not os.getenv("TS_SESSION_TOKEN"):
        raise SystemExit("Start a native agent in a connected Tokenshare repository first.")
    port = int(os.environ["TS_PORT"])
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/agent",
        json.dumps(dict(action=action, data=payload)).encode(),
        {
            "Authorization": "Session " + os.environ["TS_SESSION_TOKEN"],
            "Content-Type": "application/json",
        },
    )
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with client.open(req, timeout=2000) as response:
            print(response.read().decode())
    except urllib.error.HTTPError as e:
        raise SystemExit(e.read().decode()) from None


if __name__ == "__main__":
    main(sys.argv[1:])
