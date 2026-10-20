"""Chaos driver for the Python SDK (ASGI middleware), see ../README.md.

    uv run --project packages/sdk-python python python_driver.py <api url>
"""

import asyncio
import json
import sys
import time

from fencepost.asgi import FencepostMiddleware


async def main(api_url: str) -> None:
    reached = {"app": False}

    async def app(scope, receive, send):
        reached["app"] = True
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    mw = FencepostMiddleware(app, key="fp_test_chaos", api_url=api_url, mode="enforce", on_error="allow")
    out = sys.stdout
    out.write(json.dumps({"ready": True}) + "\n")
    out.flush()
    loop = asyncio.get_running_loop()
    while True:
        line = await loop.run_in_executor(None, sys.stdin.readline)
        if not line:
            break
        req = json.loads(line)
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/blog/post",
            "raw_path": b"/blog/post",
            "query_string": b"",
            "scheme": "https",
            "client": (req["ip"], 40000),
            "headers": [
                (b"user-agent", req["ua"].encode()),
                (b"accept", b"text/html"),
                (b"host", b"shop.example"),
            ],
        }
        status = {}

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            if message["type"] == "http.response.start":
                status["code"] = message["status"]

        reached["app"] = False
        t = time.perf_counter()
        res = {}
        try:
            await mw(scope, receive, send)
            res = {"passed": reached["app"], "status": status.get("code")}
        except Exception as exc:  # noqa: BLE001 - a raise is exactly what the test looks for
            res = {"passed": False, "err": repr(exc)}
        res["ms"] = (time.perf_counter() - t) * 1000
        res["id"] = req["id"]
        out.write(json.dumps(res) + "\n")
        out.flush()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
