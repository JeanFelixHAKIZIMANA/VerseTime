"""Local web server: operator console at /, projector screen at /display."""
from __future__ import annotations

import asyncio
import json
import logging
import random
import re
from pathlib import Path

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .books import BOOKS
from .core import Hub, parse_typed_reference

log = logging.getLogger("umurongo.server")
WEB = Path(__file__).parent / "web"
BUILTIN_BG = WEB / "backgrounds"
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg", ".bmp", ".avif"}
MAX_UPLOAD = 25 * 1024 * 1024
NO_CACHE = {"Cache-Control": "no-store"}  # always load the newest page after an update


def _safe_name(name: str) -> str:
    name = Path(name or "").name
    stem, ext = Path(name).stem, Path(name).suffix.lower()
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-.")[:60] or "image"
    return stem + ext


def _extract_text(name: str, data: bytes) -> str:
    """Text from an uploaded sermon plan: .txt or Word .docx."""
    if name.lower().endswith(".docx"):
        import io
        import zipfile
        from xml.etree import ElementTree as ET
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml")
        paras = []
        for para in ET.fromstring(xml).iter(ns + "p"):
            paras.append("".join(t.text or "" for t in para.iter(ns + "t")))
        return "\n".join(paras)
    for enc in ("utf-8-sig", "utf-16", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return ""


def create_app(hub: Hub, save_settings=None, listener_ctl=None, bg_dir: Path | None = None,
               songs=None, data_dir: Path | None = None, api_key_fn=None) -> FastAPI:
    app = FastAPI(title="Umurongo")
    if bg_dir:
        Path(bg_dir).mkdir(parents=True, exist_ok=True)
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
        return FileResponse(WEB / "operator.html", headers=NO_CACHE)

    @app.get("/display")
    def display():
        return FileResponse(WEB / "display.html", headers=NO_CACHE)

    app.mount("/static", StaticFiles(directory=WEB), name="static")

    def _backgrounds() -> list[dict]:
        out = []
        if bg_dir and Path(bg_dir).is_dir():
            for f in sorted(Path(bg_dir).iterdir()):
                if f.suffix.lower() in IMAGE_EXT and f.is_file():
                    out.append({"name": f.name, "url": f"/backgrounds/{f.name}", "builtin": False})
        for f in sorted(BUILTIN_BG.glob("*")):
            if f.suffix.lower() in IMAGE_EXT:
                out.append({"name": f.stem.replace("-", " ").title(), "url": f"/static/backgrounds/{f.name}",
                            "builtin": True})
        return out

    @app.get("/api/backgrounds")
    def list_backgrounds():
        return _backgrounds()

    @app.get("/api/backgrounds/random")
    def random_background(exclude: str = ""):
        items = [b for b in _backgrounds() if b["url"] != exclude] or _backgrounds()
        return random.choice(items) if items else {}

    @app.post("/api/backgrounds")
    async def upload_background(request: Request, name: str):
        if not bg_dir:
            return JSONResponse({"ok": False, "error": "No background folder"}, status_code=400)
        fname = _safe_name(name)
        if Path(fname).suffix not in IMAGE_EXT:
            return JSONResponse({"ok": False, "error": "Use a JPG, PNG, WEBP or GIF image"}, status_code=400)
        data = await request.body()
        if not data or len(data) > MAX_UPLOAD:
            return JSONResponse({"ok": False, "error": "Image is empty or larger than 25 MB"}, status_code=400)
        dest = Path(bg_dir) / fname
        i = 2
        while dest.exists():
            dest = Path(bg_dir) / f"{Path(fname).stem}-{i}{Path(fname).suffix}"
            i += 1
        dest.write_bytes(data)
        return {"ok": True, "name": dest.name, "url": f"/backgrounds/{dest.name}"}

    @app.delete("/api/backgrounds/{name}")
    def delete_background(name: str):
        if not bg_dir:
            return {"ok": False}
        f = Path(bg_dir) / Path(name).name
        if f.is_file() and f.suffix.lower() in IMAGE_EXT:
            f.unlink()
            return {"ok": True}
        return JSONResponse({"ok": False, "error": "Not found"}, status_code=404)

    @app.get("/backgrounds/{name}")
    def get_background(name: str):
        f = Path(bg_dir or ".") / Path(name).name
        if bg_dir and f.is_file() and f.suffix.lower() in IMAGE_EXT:
            return FileResponse(f)
        return JSONResponse({"error": "Not found"}, status_code=404)

    # --- sermon plan --------------------------------------------------------
    plan_file = Path(data_dir) / "sermon_plan.txt" if data_dir else None

    def _set_plan(text: str) -> dict:
        hub.set_plan(text)
        if plan_file:
            plan_file.write_text(text, encoding="utf-8")
        st = hub.plan_state()
        hub.emit("plan", st)
        return st

    if plan_file and plan_file.exists():
        hub.set_plan(plan_file.read_text(encoding="utf-8"))

    @app.get("/api/plan")
    def get_plan():
        return hub.plan_state()

    @app.post("/api/plan")
    def post_plan(body: dict):
        return _set_plan(body.get("text", ""))

    @app.post("/api/plan/upload")
    async def upload_plan(request: Request, name: str):
        try:
            text = _extract_text(name, await request.body())
        except Exception as e:
            return JSONResponse({"error": f"Could not read {name}: {e}"}, status_code=400)
        return _set_plan(text)

    # --- songs ----------------------------------------------------------------
    @app.get("/api/songs")
    def list_songs(q: str = ""):
        if not songs:
            return []
        return [{"name": x["name"], "title": x["title"], "parts": x["parts"]} for x in songs.search(q)]

    @app.post("/api/songs")
    def save_song(body: dict):
        if not songs:
            return JSONResponse({"error": "No song folder"}, status_code=400)
        if not (body.get("lyrics") or "").strip():
            return JSONResponse({"error": "The song has no words"}, status_code=400)
        return songs.save(body.get("title", ""), body.get("lyrics", ""), body.get("name") or None)

    @app.delete("/api/songs/{name}")
    def delete_song(name: str):
        return {"ok": bool(songs and songs.delete(name))}

    @app.post("/api/song/show")
    def show_song(body: dict):
        song = songs.get(body.get("name", "")) if songs else None
        if not song:
            return JSONResponse({"ok": False, "error": "Song not found"}, status_code=404)
        return {"ok": hub.show_song(song, int(body.get("part", 0)))}

    # --- after the service -------------------------------------------------------
    @app.post("/api/summary")
    async def summary():
        import time as _t
        from .summary import format_summary, make_summary
        verses = hub.history_labels()
        text = " ".join(e["text"] for e in hub.transcript if e.get("source") == "asr")
        date = _t.strftime("%d/%m/%Y")
        result, error = None, None
        if len(text.split()) < 40:
            error = "Not enough sermon speech yet to summarise."
        else:
            try:
                result = await asyncio.to_thread(make_summary, text, verses,
                                                 api_key_fn() if api_key_fn else None)
            except Exception as e:  # no internet or no API key: still give the verse list
                log.warning("summary failed: %s", e)
                error = f"Summary needs internet and a Claude API key ({e.__class__.__name__})."
        out = format_summary(date, result, verses)
        if data_dir:
            d = Path(data_dir) / "sermons"
            d.mkdir(parents=True, exist_ok=True)
            (d / (_t.strftime("%Y-%m-%d_%H%M") + "_summary.txt")).write_text(out, encoding="utf-8")
        return {"text": out, "ok": result is not None, "error": error}

    @app.get("/api/state")
    def state():
        st = hub.state()
        st["listening"] = bool(listener_ctl and listener_ctl("status"))
        st["online"] = hub.online.status if hub.online else "off"
        st["speech"] = listener_ctl("info") if listener_ctl else None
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
        if "anthropic_api_key" in body and hub.online:
            hub.online.api_key = body["anthropic_api_key"]
            if hub.online.enabled:
                hub.online.enable(True)
        if "online" in body and hub.online:
            hub.online.enable(bool(body["online"]))
        if isinstance(body.get("asr"), dict) and listener_ctl:
            listener_ctl("apply")
        if save_settings:
            save_settings(hub.settings)
        hub.emit("display", hub.display_state())
        return {"ok": True, "settings": hub.settings,
                "online": hub.online.status if hub.online else "off"}

    @app.get("/api/inputs")
    def inputs():
        return {"inputs": (listener_ctl("inputs") or []) if listener_ctl else [],
                "selected": (hub.settings.get("asr") or {}).get("input_device")}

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
