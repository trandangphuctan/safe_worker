"""Chụp ảnh giao diện thật qua CDP (Chrome headless) — dùng websockets thuần."""
import asyncio, json, base64, os, sys, urllib.request
import websockets

OUT = "docs/screenshots/v2.3"
os.makedirs(OUT, exist_ok=True)
CDP = "http://127.0.0.1:9333"

def http(path):
    req = urllib.request.Request(CDP + path)
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return json.loads(op.open(req, timeout=10).read())

class Page:
    def __init__(self, ws):
        self.ws = ws
        self.n = 0
    async def cmd(self, method, **params):
        self.n += 1
        mid = self.n
        await self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            raw = await self.ws.recv()
            m = json.loads(raw)
            if m.get("id") == mid:
                if "error" in m:
                    raise RuntimeError(f"{method}: {m['error']}")
                return m.get("result", {})
    async def js(self, expr):
        r = await self.cmd("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True)
        return r.get("result", {}).get("value")
    async def shot(self, name):
        r = await self.cmd("Page.captureScreenshot", format="png", captureBeyondViewport=False)
        p = os.path.join(OUT, name)
        open(p, "wb").write(base64.b64decode(r["data"]))
        print("saved", p, os.path.getsize(p), "bytes")
    async def goto(self, url, wait_ms=2500):
        await self.cmd("Page.navigate", url=url)
        await asyncio.sleep(wait_ms)
    async def wait_for(self, expr, timeout=40):
        for _ in range(timeout * 2):
            try:
                if await self.js(expr):
                    return True
            except Exception:
                pass
            await asyncio.sleep(0.5)
        return False
