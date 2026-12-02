import asyncio, json, sys
sys.path.insert(0, "D:/DA1/demo_safe_worker")
from _tmp_cdp import Page, http
import websockets

async def main():
    tabs = http("/json")
    tab = [t for t in tabs if t["type"] == "page"][0]
    async with websockets.connect(tab["webSocketDebuggerUrl"], max_size=50 * 1024 * 1024) as ws:
        p = Page(ws)
        await p.cmd("Page.enable")
        await p.cmd("Runtime.enable")
        await p.cmd("Emulation.setDeviceMetricsOverride", width=1600, height=1200, deviceScaleFactor=2, mobile=False)
        await p.goto("http://127.0.0.1:8510/", 4000)
        print("title:", await p.js("document.title"))
        txt = await p.js("document.body.innerText.slice(0,600)")
        print("BODY:", txt)
        await p.shot("00_login.png")

asyncio.run(main())
