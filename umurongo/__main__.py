"""Umurongo command line.

    python -m umurongo run                 start the app (operator + projector pages)
    python -m umurongo import FILE --name "Bibiliya Yera"
    python -m umurongo detect "Yohana igice cya gatatu umurongo wa 16"
    python -m umurongo transcribe sermon.wav
    python -m umurongo devices             list microphones
"""
from __future__ import annotations

import argparse
import copy
import json
import logging
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
BIBLES = DATA / "bibles"
CONFIG = DATA / "config.json"

DEFAULTS = {
    "bible": None,               # path to primary .db (Kinyarwanda); default: first in data/bibles
    "secondary_bible": None,     # optional second translation shown under the first
    "asr": {
        "engine": "auto",        # auto | whisper | onnx | sunbird | google | none
        "whisper_model": "models/whisper-rw",
        "device": "auto",
        "compute_type": "int8",
        "language": None,        # read from the model's language_map.json when present
        "beam_size": 1,
        "onnx_model_type": "nemo-conformer-ctc",
        "onnx_model_dir": "models/rw-conformer-ctc",
        "onnx_quantization": None,
        "sunbird_token": None,   # online engine: token from Sunbird AI (or env SUNBIRD_TOKEN)
        "sunbird_language": "kin",
        "google_project": None,  # online engine: Google Cloud project id
        "google_location": "eu",
        "google_model": "short",
        "input_device": None,
        "silence_s": 0.4,
        "max_segment_s": 6.0,
        "mode": "auto",              # online | offline | auto (online, offline when the internet drops)
        "save_audio": False,         # keep speech pieces in data/recordings/ to compare engines
        "parallel_requests": None,  # default: 4 for online engines, 1 offline
        "vad_threshold": None,
    },
    "auto_show": "explicit",
    "auto_follow": True,
    "max_verses": 4,             # verses kept on screen while reading on
    "online": False,
    "quote_show_score": 75,      # % match needed to show a verse that is read aloud
    "context_timeout_s": 300,
    "display": {"font_scale": 1.0, "align": "left", "background": "#000000", "color": "#ffffff",
                "accent": "#f5c542", "show_secondary": True, "show_version": True,
                "bg_mode": "color",      # color | image | random
                "bg_image": None,        # URL of the chosen picture
                "bg_dim": 0.45,          # dark layer over the picture so text stays readable
                "bg_change_s": 0},       # random mode: also change every N seconds (0 = only on new scripture)
    "host": "127.0.0.1",
    "port": 8765,
    "auto_listen": False,        # start listening as soon as the app opens
    "anthropic_api_key": None,   # for the online helper and the sermon summary (or ANTHROPIC_API_KEY)
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path: Path) -> dict:
    cfg = DEFAULTS
    if path.exists():
        cfg = _merge(DEFAULTS, json.loads(path.read_text(encoding="utf-8")))
    return copy.deepcopy(cfg)


def save_config(cfg: dict, path: Path = CONFIG) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


def _resolve(p: str | None) -> Path | None:
    if not p:
        return None
    q = Path(p)
    return q if q.is_absolute() else ROOT / q


def _pick_engine(asr_cfg: dict) -> dict:
    cfg = dict(asr_cfg)
    for key in ("whisper_model", "onnx_model_dir"):
        r = _resolve(cfg.get(key))
        if r and r.exists():
            cfg[key] = str(r)
    if cfg["engine"] == "auto":
        import os
        if Path(cfg["whisper_model"]).exists():
            cfg["engine"] = "whisper"
        elif Path(cfg["onnx_model_dir"]).exists():
            cfg["engine"] = "onnx"
        elif cfg.get("sunbird_token") or os.environ.get("SUNBIRD_TOKEN"):
            cfg["engine"] = "sunbird"
        elif cfg.get("google_project"):
            cfg["engine"] = "google"
        else:
            cfg["engine"] = "none"
    return cfg


def _build_engines(asr: dict):
    """Online engine (Sunbird/Google) and offline engine (ONNX/Whisper model on this PC)."""
    from .asr import SwitchEngine, make_engine
    import os
    cfg = dict(asr)
    for key in ("whisper_model", "onnx_model_dir"):
        r = _resolve(cfg.get(key))
        if r and r.exists():
            cfg[key] = str(r)
    online = offline = None
    want = asr.get("engine", "auto")
    if want in ("auto", "sunbird") and (cfg.get("sunbird_token") or os.environ.get("SUNBIRD_TOKEN")):
        online = _try_engine({**cfg, "engine": "sunbird"})
    elif want in ("auto", "google") and cfg.get("google_project"):
        online = _try_engine({**cfg, "engine": "google"})
    if want in ("auto", "onnx") and Path(cfg["onnx_model_dir"]).exists():
        offline = _try_engine({**cfg, "engine": "onnx"})
    if offline is None and want in ("auto", "whisper") and Path(cfg["whisper_model"]).exists():
        offline = _try_engine({**cfg, "engine": "whisper"})
    if not online and not offline:
        print("No speech engine available; running in typing mode. See README: 'Speech models'.")
        return cfg, None
    eng = SwitchEngine(online, offline, asr.get("mode") or "auto")
    print(f"Speech: online={online.name if online else '-'}  offline={offline.name if offline else '-'}  mode={eng.mode}")
    return cfg, eng


def _try_engine(cfg: dict):
    from .asr import make_engine
    try:
        return make_engine(cfg)
    except Exception as e:  # missing package or model: keep running
        print(f"  Could not load {cfg['engine']} speech engine: {e}")
        return None


def cmd_run(args) -> None:
    import uvicorn

    from .asr import Listener, make_engine
    from .bible import Bible
    from .core import Hub
    from .online import OnlineAssistant
    from .quotes import QuoteIndex
    from .server import create_app
    from .songs import SongBook
    from .launcher import open_projector

    from .splash import Splash

    cfg_path = Path(args.config) if args.config else CONFIG
    cfg = load_config(cfg_path)
    host, port = args.host or cfg["host"], args.port or cfg["port"]
    url = f"http://{'127.0.0.1' if host == '0.0.0.0' else host}:{port}"
    # Loading screen at once; it turns into the real app when loading is done.
    splash = Splash(host, port)
    if splash.running:
        if not args.no_browser:
            webbrowser.open(url)
        if args.projector:
            threading.Thread(target=open_projector, args=(f"http://127.0.0.1:{port}/display",), daemon=True).start()
    bible_path = _resolve(cfg["bible"])
    if not bible_path:
        dbs = sorted(BIBLES.glob("*.db"))
        if not dbs:
            sys.exit("No Bible found. Import one first:  python -m umurongo import <file> --name \"Bibiliya Yera\"")
        bible_path = dbs[0]
    bible = Bible(bible_path)
    secondary = Bible(_resolve(cfg["secondary_bible"])) if cfg.get("secondary_bible") else None
    print(f"Bible: {bible.name} ({bible.count()} verses)")
    t = time.time()
    qi = QuoteIndex(bible, cache_dir=DATA / "cache")
    print(f"Verse index ready in {time.time() - t:.1f}s")

    hub = Hub(bible, secondary, cfg, qi)
    online = OnlineAssistant(hub.add_online_refs, api_key=cfg.get("anthropic_api_key"))
    hub.online = online
    if cfg.get("online"):
        print("Online helper:", online.enable(True))

    if args.offline:
        cfg["asr"]["mode"] = "offline"
    asr_cfg, engine = _build_engines(cfg["asr"])
    hub.settings["asr"]["mode"] = engine.mode if engine else cfg["asr"].get("mode", "auto")
    if engine:
        engine.on_fallback = lambda msg: hub.emit("asr_status", {"status": msg})

    state = {"listener": None}

    def prompt_fn() -> str:
        # A short hint helps Whisper spell book names and 'igice/umurongo' correctly.
        return "Yohana igice cya gatatu umurongo wa cumi na gatandatu. " + hub.recent_text(25)

    def listener_ctl(action: str):
        if engine is None:
            return False
        lst = state["listener"]
        if action == "status":
            return bool(lst and lst.running)
        if action == "start" and not (lst and lst.running):
            asr_cfg["save_audio"] = hub.settings["asr"].get("save_audio", False)
            asr_cfg["input_device"] = hub.settings["asr"].get("input_device")
            asr_cfg["_recording_dir"] = str(DATA / "recordings" / time.strftime("%Y-%m-%d_%H%M%S"))
            lst = Listener(engine, lambda txt: hub.add_text(txt, "asr"), asr_cfg, prompt_fn)
            lst.on_error = lambda msg: hub.emit("asr_error", {"error": msg})
            lst.on_status = lambda msg: hub.emit("asr_status", {"status": msg})
            lst.start(args.wav)
            state["listener"] = lst
        elif action == "stop" and lst:
            lst.stop()
        elif action == "inputs":
            try:
                from .asr import input_device_names
                return input_device_names()
            except Exception as e:
                print("Cannot list sound inputs:", e)
                return []
        elif action == "info":
            return {"online": bool(engine.online), "offline": bool(engine.offline), "mode": engine.mode,
                    "online_name": engine.online.name if engine.online else None,
                    "offline_name": engine.offline.name if engine.offline else None}
        elif action == "apply":
            # speech settings changed: switch engine, restart listening if it was on
            engine.mode = hub.settings["asr"].get("mode", "auto")
            hub.settings["asr"]["mode"] = engine.mode
            if lst and lst.running:
                lst.stop()
                time.sleep(0.6)
                state["listener"] = None
                return listener_ctl("start")
        return bool(state["listener"] and state["listener"].running)

    def level_loop():
        while True:
            lst = state["listener"]
            if lst and lst.running:
                hub.emit("level", {"level": lst.level})
            time.sleep(0.25)

    threading.Thread(target=level_loop, daemon=True).start()
    if engine is not None and (args.listen or args.wav or cfg.get("auto_listen")):
        listener_ctl("start")

    # the whole service transcript is kept in data/sermons/ (for the summary and for review)
    sermons = DATA / "sermons"
    sermons.mkdir(parents=True, exist_ok=True)
    tfile = sermons / (time.strftime("%Y-%m-%d_%H%M") + "_transcript.txt")

    def keep_transcript(entry: dict) -> None:
        with open(tfile, "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ", time.localtime(entry["t"])) + entry["text"] + "\n")

    hub.on_transcript = keep_transcript

    app = create_app(hub, lambda s: save_config(s, cfg_path), listener_ctl if engine else None,
                     bg_dir=DATA / "backgrounds", songs=SongBook(DATA / "songs"), data_dir=DATA,
                     api_key_fn=lambda: hub.settings.get("anthropic_api_key"))
    if not splash.running:
        if args.projector:
            threading.Timer(2.0, lambda: open_projector(f"http://127.0.0.1:{port}/display")).start()
        if not args.no_browser:
            threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    print(f"\nOperator:  {url}/\nProjector: {url}/display   (drag to the projector, press F for full screen)\n")
    splash.stop()
    uvicorn.run(app, host=host, port=port, log_level="warning")


def cmd_import(args) -> None:
    from .bible import import_bible
    BIBLES.mkdir(parents=True, exist_ok=True)
    out = Path(args.out) if args.out else BIBLES / (args.name.lower().replace(" ", "-") + ".db")
    b = import_bible(args.source, out, args.name, args.format, args.license or "")
    print(f"Imported {b.count()} verses into {out}")
    if b.count() < 31000:
        print("Note: fewer than 31,000 verses; check the file is a complete Bible.")
    cfg = load_config(CONFIG)
    if args.secondary:
        cfg["secondary_bible"] = str(out)
    elif args.primary or not cfg.get("bible"):
        cfg["bible"] = str(out)
    save_config(cfg)
    print("Saved in data/config.json")


def cmd_detect(args) -> None:
    from .refparser import find_references
    refs, ctx = find_references(" ".join(args.text))
    for r in refs:
        print(f"{r.label():30s} confidence={r.confidence:.2f} ({r.source})")
    if not refs:
        print("No reference found.")


def cmd_transcribe(args) -> None:
    import wave

    import numpy as np

    from .asr import SAMPLE_RATE, make_engine
    cfg = _pick_engine(load_config(CONFIG)["asr"])
    if cfg["engine"] == "none":
        sys.exit("No speech model configured/found.")
    eng = make_engine(cfg)
    with wave.open(args.wav) as w:
        sr, ch, raw = w.getframerate(), w.getnchannels(), w.readframes(w.getnframes())
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    if sr != SAMPLE_RATE:
        idx = np.linspace(0, len(a) - 1, int(len(a) * SAMPLE_RATE / sr))
        a = np.interp(idx, np.arange(len(a)), a).astype(np.float32)
    t = time.time()
    text = eng.transcribe(a)
    print(text)
    print(f"\n[{len(a) / SAMPLE_RATE:.1f}s of audio in {time.time() - t:.1f}s]")


def cmd_devices(_args) -> None:
    from .asr import list_input_devices
    print("\n".join(list_input_devices()))


def main(argv=None) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s", datefmt="%H:%M:%S",
                        handlers=[logging.StreamHandler(),
                                  logging.FileHandler(DATA / "umurongo.log", encoding="utf-8")])
    # errors in background threads go to the log too
    threading.excepthook = lambda a: logging.getLogger("umurongo").error(
        "thread %s crashed", a.thread.name if a.thread else "?", exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    p = argparse.ArgumentParser(prog="umurongo", description="Offline Kinyarwanda sermon verse finder")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="start the app")
    r.add_argument("--config")
    r.add_argument("--host")
    r.add_argument("--port", type=int)
    r.add_argument("--listen", action="store_true", help="start listening to the microphone right away")
    r.add_argument("--wav", help="use a WAV recording instead of the microphone (rehearsal/testing)")
    r.add_argument("--no-browser", action="store_true")
    r.add_argument("--projector", action="store_true",
                   help="open the projector screen full screen on the second display")
    r.add_argument("--offline", action="store_true", help="use the offline speech model only")
    r.set_defaults(fn=cmd_run)

    i = sub.add_parser("import", help="import a Bible file into the local database")
    i.add_argument("source", help="USFM folder/file, OSIS or Zefania XML, OpenLP/MyBible SQLite, CSV or JSON")
    i.add_argument("--name", required=True)
    i.add_argument("--format", choices=["usfm", "osis", "zefania", "openlp", "mybible", "csv", "json"])
    i.add_argument("--out")
    i.add_argument("--license", help="copyright/permission note stored with the Bible")
    g = i.add_mutually_exclusive_group()
    g.add_argument("--primary", action="store_true", help="make this the main Bible")
    g.add_argument("--secondary", action="store_true", help="show this as the second translation")
    i.set_defaults(fn=cmd_import)

    d = sub.add_parser("detect", help="test reference detection on some text")
    d.add_argument("text", nargs="+")
    d.set_defaults(fn=cmd_detect)

    t = sub.add_parser("transcribe", help="test the speech model on a WAV file")
    t.add_argument("wav")
    t.set_defaults(fn=cmd_transcribe)

    dv = sub.add_parser("devices", help="list microphones")
    dv.set_defaults(fn=cmd_devices)

    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
