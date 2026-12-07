"""Local web server: operator console at /, projector screen at /display."""
from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .books import BOOKS
from .core import Hub, parse_typed_reference

log = logging.getLogger("umurongo.server")
WEB = Path(__file__).parent / "web"


def create_app(hub: Hub, save_settings=None, listener_ctl=None) -> FastAPI:
    app = FastAPI(title="Umurongo")
    clients: set[WebSocket] = set()
    loop_holder: dict = {}

    async def _broadcast(msg: str):
        for ws in list(clients):
            try:
                await ws.send_text(msg)
            except Exception:
                clients.discard(ws)

    def on_event(kind: str, data: dict):
        loop = loop_holder.get("loop")
        if loop:
            msg = json.dumps({"type": kind, "data": data}, ensure_ascii=False)
            asyncio.run_coroutine_threadsafe(_broadcast(msg), loop)

    hub.listeners.append(on_event)

    @app.on_event("startup")
    async def _startup():
        loop_holder["loop"] = asyncio.get_running_loop()

    @app.get("/")
    def operator():
        return FileResponse(WEB / "operator.html")

    @app.get("/display")
    def display():
        return FileResponse(WEB / "display.html")

    app.mount("/static", StaticFiles(directory=WEB), name="static")

    @app.get("/api/state")
    def state():
        st = hub.state()
        st["listening"] = bool(listener_ctl and listener_ctl("status"))
        st["online"] = hub.online.status if hub.online else "off"
        return st

    @app.get("/api/books")
    def books():
        return [{"osis": b.osis, "kin": b.kin, "english": b.english, "num": b.num} for b in BOOKS]

    @app.get("/api/search")
    def search(q: str):
        q = q.strip()
        ref = parse_typed_reference(q)
        results = []
        if ref:
            s = hub.build("manual", ref.osis, ref.chapter, ref.verse, ref.verse_end, 1.0)
            if s:
                results.append(s.__dict__)
        if hub.quotes and len(q) >= 8 and not results:
            for m in hub.quotes.search(q, k=8):
                if m.score < 60:
                    continue
                s = hub.build("search", m.verse.osis, m.verse.chapter, m.verse.verse, None,
                              m.score / 100, note=f"{m.score:.0f}%")
                if s:
                    results.append(s.__dict__)
        return results

    @app.post("/api/text")
    async def add_text(body: dict):
        await asyncio.to_thread(hub.add_text, body.get("text", ""), body.get("source", "typed"))
        return {"ok": True}

    @app.post("/api/show")
    def show(body: dict):
        if "id" in body:
            ok = hub.show_id(int(body["id"]))
        else:
            ok = hub.show_ref(body["osis"], int(body["chapter"]), body.get("verse"), body.get("verse_end"))
        return {"ok": ok}

    @app.post("/api/step")
    def step(body: dict):
        return {"ok": hub.step(int(body.get("dir", 1)))}

    @app.post("/api/clear")
    def clear():
        hub.clear()
        return {"ok": True}

    @app.post("/api/settings")
    def settings(body: dict):
        for k, v in body.items():
            if isinstance(v, dict) and isinstance(hub.settings.get(k), dict):
                hub.settings[k].update(v)
            else:
                hub.settings[k] = v
        if "online" in body and hub.online:
            hub.online.enable(bool(body["online"]))
        if save_settings:
            save_settings(hub.settings)
        hub.emit("display", hub.display_state())
        return {"ok": True, "settings": hub.settings,
                "online": hub.online.status if hub.online else "off"}

    @app.post("/api/listen")
    def listen(body: dict):
        if not listener_ctl:
            return JSONResponse({"ok": False, "error": "No speech engine configured"}, status_code=400)
        return {"ok": True, "listening": listener_ctl("start" if body.get("on") else "stop")}

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        await ws.accept()
        clients.add(ws)
        await ws.send_text(json.dumps({"type": "display", "data": hub.display_state()}, ensure_ascii=False))
        try:
            while True:
                await ws.receive_text()  # keep-alive pings from the page
        except WebSocketDisconnect:
            clients.discard(ws)

    return app
