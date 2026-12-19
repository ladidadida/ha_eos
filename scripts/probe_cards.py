"""Count how often the EOS Bridge cards redraw on a live Home Assistant dashboard.

Opens the dashboard in headless Chrome, lets Home Assistant push its state updates for a while
and fails if a card redraws more often than new bridge data explains.

    HA_TOKEN=... uv run python scripts/probe_cards.py http://homeassistant:8123 /eos-bridge/0
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

import aiohttp

PORT = 9339
SETUP = """(() => {
  const find = (root, out = []) => {
    for (const el of root.querySelectorAll("*")) {
      if (el.tagName.toLowerCase().startsWith("eos-bridge-")) out.push(el);
      if (el.shadowRoot) find(el.shadowRoot, out);
    }
    return out;
  };
  window.__probe = {};
  for (const el of find(document)) {
    const tag = el.tagName.toLowerCase();
    const entry = (window.__probe[tag] ??= { renders: 0, updates: 0, outdated: false });
    const render = el._render.bind(el);
    el._render = () => { entry.renders++; render(); };
    const proto = Object.getPrototypeOf(Object.getPrototypeOf(el));
    const setter = Object.getOwnPropertyDescriptor(proto, "hass").set;
    Object.defineProperty(el, "hass", {
      set(hass) { entry.updates++; setter.call(el, hass); },
      get() { return el._hass; },
    });
    entry.outdated = !!el.shadowRoot.querySelector(".outdated");
  }
  return Object.keys(window.__probe);
})()"""


async def probe(url: str, path: str, token: str, seconds: float, width: int) -> dict[str, Any]:
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    if chrome is None:
        raise SystemExit("Chrome or Chromium is required")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        process = subprocess.Popen(
            [chrome, "--headless=new", f"--remote-debugging-port={PORT}",
             f"--user-data-dir={profile}", f"--window-size={width},1400", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )  # fmt: skip
        try:
            return await _run(url, path, token, seconds)
        finally:
            process.terminate()
            process.wait(10)


async def _run(url: str, path: str, token: str, seconds: float) -> dict[str, Any]:
    async with aiohttp.ClientSession() as session:
        for _ in range(50):
            try:
                tabs = await (await session.get(f"http://127.0.0.1:{PORT}/json")).json()
                break
            except aiohttp.ClientError:
                await asyncio.sleep(0.2)
        else:
            raise SystemExit("Chrome did not start")
        page = next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"]
        async with session.ws_connect(page, max_msg_size=0) as ws:
            counter = 0

            async def send(method: str, **params: Any) -> dict[str, Any]:
                nonlocal counter
                counter += 1
                await ws.send_json({"id": counter, "method": method, "params": params})
                while True:
                    reply = await ws.receive_json()
                    if reply.get("id") == counter:
                        return reply

            async def evaluate(expression: str) -> Any:
                reply = await send("Runtime.evaluate", expression=expression, returnByValue=True)
                return reply["result"]["result"].get("value")

            tokens = {
                "access_token": token, "token_type": "Bearer", "expires_in": 1e9,
                "hassUrl": url, "clientId": f"{url}/", "refresh_token": "",
                "expires": int(time.time() * 1000) + 10**12,
            }  # fmt: skip
            await send("Page.navigate", url=f"{url}/auth/authorize?response_type=code")
            await asyncio.sleep(2)
            await evaluate(f"localStorage.setItem('hassTokens', {json.dumps(json.dumps(tokens))})")
            await send("Page.navigate", url=url + path)
            await asyncio.sleep(12)
            if not await evaluate(SETUP):
                raise SystemExit(f"No EOS Bridge cards on {path}")
            await asyncio.sleep(seconds)
            return await evaluate("window.__probe")


def main() -> None:
    parser = argparse.ArgumentParser(description="Count redraws of the EOS Bridge cards.")
    parser.add_argument("url", help="Home Assistant URL")
    parser.add_argument("path", help="dashboard path, e.g. /eos-bridge/0")
    parser.add_argument("--seconds", type=float, default=60)
    parser.add_argument("--width", type=int, default=1000)
    args = parser.parse_args()
    token = os.environ.get("HA_TOKEN")
    if not token:
        raise SystemExit("Set HA_TOKEN to a long-lived access token")
    result = asyncio.run(probe(args.url.rstrip("/"), args.path, token, args.seconds, args.width))
    failed = False
    for tag, entry in sorted(result.items()):
        allowed = args.seconds // 60 + 1
        ok = entry["renders"] <= allowed and not entry["outdated"]
        failed |= not ok
        print(
            f"{'ok  ' if ok else 'FAIL'} {tag}: {entry['renders']} redraws (at most {allowed:.0f}),"
            f" {entry['updates']} state updates{', outdated code' if entry['outdated'] else ''}"
        )
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
