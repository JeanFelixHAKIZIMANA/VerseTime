import json

import pytest

from umurongo.bible import Bible, import_bible
from umurongo.core import Hub
from umurongo.quotes import QuoteIndex
from umurongo.refparser import find_references
from umurongo.textutil import parse_number, tokenize


def labels(text):
    return [r.label() for r in find_references(text)[0]]


@pytest.mark.parametrize("words,value", [
    ("gatandatu", 6), ("cumi na gatandatu", 16), ("makumyabiri n eshatu", 23),
    ("mirongo itatu na kabiri", 32), ("ijana na mirongo itanu", 150),
    ("ijana na cumi n icyenda", 119), ("icumi", 10), ("mbere", 1), ("176", 176),
])
def test_numbers(words, value):
    assert parse_number(tokenize(words), 0)[0] == value


@pytest.mark.parametrize("text,expected", [
    ("Reka dusome Yohana 3:16", ["Yohana 3:16"]),
    ("Yohana igice cya gatatu umurongo wa cumi na gatandatu", ["Yohana 3:16"]),
    ("1 Abakorinto 13:4-7", ["1 Abakorinto 13:4-7"]),
    ("Abakorinto ya mbere igice cya cumi na gatatu umurongo wa kane", ["1 Abakorinto 13:4"]),
    ("Icya kabiri cy'Abami igice cya 5", ["2 Abami 5"]),
    ("Zaburi ya makumyabiri n'eshatu", ["Zaburi 23"]),
    ("Abaroma igice cya munani, ku murongo wa makumyabiri n'umunani kugeza ku wa mirongo itatu",
     ["Abaroma 8:28-30"]),
    ("Yohana wa mbere igice cya mbere umurongo wa cyenda", ["1 Yohana 1:9"]),
    ("Ibyakozwe n'Intumwa 2:38", ["Ibyakozwe n'Intumwa 2:38"]),
    ("Petero iya kabiri 3:9", ["2 Petero 3:9"]),
    ("Yohani 14 6 nuko umurongo wa karindwi", ["Yohana 14:6", "Yohana 14:7"]),
    ("mu gitabo cya Yesaya, igice cya mirongo itanu na gatatu umurongo wa gatanu", ["Yesaya 53:5"]),
    ("Abefezo igice cya kabiri umurongo wa munani na cyenda", ["Abefeso 2:8-9"]),
    ("Intangiriro 1:1", ["Itangiriro 1:1"]),
])
def test_references(text, expected):
    assert labels(text) == expected


@pytest.mark.parametrize("text", [
    "kuva ku wa mbere twagiye mu isoko",
    "Yohana yaje gusura umuryango we ejo",
    "tugiye kubara amafaranga twakusanyije",
    "indirimbo nziza cyane",
])
def test_no_false_positives(text):
    assert labels(text) == []


VERSES = [
    ("JHN", 3, 15, "kugira ngo umwizera wese abone ubugingo buhoraho"),
    ("JHN", 3, 16, "Kuko Imana yakunze abari mu isi cyane bigatuma itanga Umwana wayo w ikinege"),
    ("JHN", 3, 17, "Kuko Imana itatumye Umwana wayo mu isi gucira abari mu isi ho iteka"),
    ("PSA", 23, 1, "Uwiteka ni we mwungeri wanjye sinzagira icyo nkena"),
    ("PSA", 23, 2, "Andyamisha mu cyanya cy ubwatsi bubisi"),
    ("ROM", 8, 28, "Kandi tuzi yuko byose bifatanyiriza hamwe kugira ngo bigirire neza abakunda Imana"),
]


@pytest.fixture()
def bible(tmp_path):
    src = tmp_path / "b.csv"
    src.write_text("book,chapter,verse,text\n" + "\n".join(f"{b},{c},{v},{t}" for b, c, v, t in VERSES))
    return import_bible(src, tmp_path / "b.db", "Test")


def test_import_and_neighbour(bible):
    assert bible.count() == len(VERSES)
    assert bible.get("John", 3, 16).text.startswith("Kuko Imana")
    assert bible.neighbour("John", 3, 16, 1).verse == 17


def test_quote_match(bible, tmp_path):
    qi = QuoteIndex(bible, cache_dir=tmp_path)
    m = qi.best_quote("bavandimwe nimwumve uwiteka ni we mwungeri wanjye sinzagira icyo nkena")
    assert m and (m.verse.osis, m.verse.chapter, m.verse.verse) == ("Ps", 23, 1)
    assert qi.best_quote("uyu munsi turaganira ku bijyanye n isoko ry i Kigali n ibiciro") is None


def test_hub_flow(bible, tmp_path):
    events = []
    hub = Hub(bible, None, {"auto_show": "explicit", "auto_follow": True}, QuoteIndex(bible, tmp_path))
    hub.listeners.append(lambda k, d: events.append((k, d)))
    hub.add_text("reka dusome mu gitabo cya Yohana,")
    hub.add_text("igice cya gatatu umurongo wa cumi na gatandatu")
    assert hub.current and hub.current.label == "Yohana 3:16"
    # preacher reads the next verse aloud: it is added below, 3:16 stays
    hub.add_text("Kuko Imana itatumye Umwana wayo mu isi gucira abari mu isi ho iteka")
    assert hub.current.label == "Yohana 3:16-17"
    assert hub.step(-1) and hub.current.label == "Yohana 3:15-16"
    hub.clear()
    assert hub.display_state()["blank"]


def test_reference_split_across_segments(bible, tmp_path):
    hub = Hub(bible, None, {"auto_show": "explicit"}, None)
    hub.add_text("dusome Abaroma igice cya munani")
    hub.add_text("umurongo wa makumyabiri n umunani")
    assert hub.current.label == "Abaroma 8:28"


def test_osis_and_zefania(tmp_path):
    osis = tmp_path / "o.xml"
    osis.write_text('<osis xmlns="http://www.bibletechnologies.net/2003/OSIS/namespace"><osisText><div type="book" osisID="John">'
                    '<chapter osisID="John.3"><verse sID="John.3.16" osisID="John.3.16"/>Kuko Imana <note>x</note>yakunze<verse eID="John.3.16"/>'
                    '<verse osisID="John.3.17">Kuko Imana itatumye</verse></chapter></div></osisText></osis>')
    b = import_bible(osis, tmp_path / "o.db", "O", "osis")
    assert b.get("John", 3, 16).text == "Kuko Imana yakunze"
    assert b.get("John", 3, 17).text == "Kuko Imana itatumye"
    z = tmp_path / "z.xml"
    z.write_text('<XMLBIBLE><BIBLEBOOK bnumber="43"><CHAPTER cnumber="3"><VERS vnumber="16">Kuko Imana</VERS></CHAPTER></BIBLEBOOK></XMLBIBLE>')
    assert import_bible(z, tmp_path / "z.db", "Z").get("John", 3, 16).text == "Kuko Imana"


def test_usfm(tmp_path):
    u = tmp_path / "44JHN.usfm"
    u.write_text("\\id JHN\n\\c 3\n\\p\n\\v 16 Kuko \\w Imana|strong=\"G2316\"\\w* yakunze\\f + \\ft note\\f* abari mu isi.\n\\v 17 Kuko Imana\n")
    b = import_bible(u, tmp_path / "u.db", "U")
    assert b.get("John", 3, 16).text == "Kuko Imana yakunze abari mu isi."


def test_json(tmp_path):
    j = tmp_path / "b.json"
    j.write_text(json.dumps([{"book": "Yohana", "chapter": 3, "verse": 16, "text": "Kuko"}]))
    assert import_bible(j, tmp_path / "j.db", "J").get("John", 3, 16).text == "Kuko"


def test_verses_accumulate(tmp_path):
    rows = "\n".join(f"EPH,6,{v},verse {v} text" for v in range(1, 10))
    src = tmp_path / "e.csv"
    src.write_text("book,chapter,verse,text\n" + rows)
    hub = Hub(import_bible(src, tmp_path / "e.db", "E"), None, {"auto_show": "explicit", "max_verses": 4}, None)
    hub.add_text("Abefeso igice cya gatandatu umurongo wa mbere")
    hub.add_text("umurongo wa kabiri")
    hub.add_text("n umurongo wa gatatu")
    assert hub.current.label == "Abefeso 6:1-3"
    hub.add_text("umurongo wa kane")
    hub.add_text("umurongo wa gatanu")
    assert hub.current.label == "Abefeso 6:2-5"   # oldest scrolls off at 4
    hub.step(1)
    assert hub.current.label == "Abefeso 6:3-6"


def test_backgrounds_api(bible, tmp_path):
    from fastapi.testclient import TestClient
    from umurongo.server import create_app
    hub = Hub(bible, None, {"display": {}})
    c = TestClient(create_app(hub, bg_dir=tmp_path / "bg"))
    builtin = c.get("/api/backgrounds").json()
    assert builtin and all(b["builtin"] for b in builtin)
    r = c.post("/api/backgrounds?name=../My Photo.JPG", content=b"\xff\xd8fakejpeg").json()
    assert r["ok"] and r["name"] == "My-Photo.jpg"
    assert (tmp_path / "bg" / "My-Photo.jpg").exists()
    assert c.get(r["url"]).content == b"\xff\xd8fakejpeg"
    assert c.post("/api/backgrounds?name=evil.exe", content=b"x").status_code == 400
    assert c.get("/api/backgrounds/random").json()["url"]
    assert c.delete("/api/backgrounds/My-Photo.jpg").json()["ok"]
    assert not (tmp_path / "bg" / "My-Photo.jpg").exists()


@pytest.mark.parametrize("text,osis", [("Ibyo ku ngoma bya mbere igice cya 16 umurongo wa 34", "1Chr"),
                                       ("Ibyo ku ngoma bya kabiri 7:14", "2Chr")])
def test_chronicles_kinyarwanda(text, osis):
    refs, _ = find_references(text)
    assert refs and refs[0].osis == osis


def test_follow_reading_next_verse(bible, tmp_path):
    hub = Hub(bible, None, {"auto_show": "explicit", "display": {}}, QuoteIndex(bible, tmp_path))
    hub.add_text("Zaburi 23:1", "typed")
    assert hub.current.label.endswith("23:1")
    hub.add_text("andyamisha mu cyanya cy ubwatsi bubisi")
    assert hub.current.verse == 1 and hub.current.verse_end == 2


def test_quote_auto_shown_and_not_shrunk(bible, tmp_path):
    hub = Hub(bible, None, {"auto_show": "explicit", "display": {}}, QuoteIndex(bible, tmp_path))
    hub.add_text("kandi tuzi yuko byose bifatanyiriza hamwe kugira ngo bigirire neza abakunda Imana")
    assert hub.current and hub.current.osis == "Rom" and hub.current.verse == 28


@pytest.mark.parametrize("text,expected", [
    ("Abaheburayo karindwi makumyabiri nagatatu ugeza makumyabiri nagatanu", ("Heb", 7, 23, 25)),
    ("Matayo karindwi, umunwa wa makumyabiri n'umwe", ("Matt", 7, 21, None)),
    ("abefeso ii, umurongo wa munani n'uwacenda", ("Eph", 2, 8, 9)),
    ("Tito, njyo cya gatatu murongo wa gatano", ("Titus", 3, 5, None)),
    ("Yohana cumi na kane munwa gatandatu", ("John", 14, 6, None)),
])
def test_asr_style_references(text, expected):
    refs, _ = find_references(text)
    assert refs and (refs[0].osis, refs[0].chapter, refs[0].verse, refs[0].verse_end) == expected


def test_no_context_ref_after_unknown_chapter():
    from umurongo.refparser import Context
    refs, _ = find_references("Tito mijo cya gatatu murongo wa gatatu", Context("Acts", 2, 38))
    assert refs == []
    refs, _ = find_references("matayo karindwi umunwa makumyabiri n umwe", Context("Acts", 2, 38))
    assert all(r.osis != "Acts" for r in refs)


def test_switch_engine_falls_back_offline():
    import numpy as np
    from umurongo.asr import Engine, SwitchEngine

    class Online(Engine):
        name = "sunbird"
        def transcribe(self, audio, prompt=""):
            raise ConnectionError("no internet")

    class Offline(Engine):
        name = "onnx"
        def transcribe(self, audio, prompt=""):
            return "yohana 3:16"

    e = SwitchEngine(Online(), Offline(), "auto")
    notes = []
    e.on_fallback = notes.append
    assert e.transcribe(np.zeros(160)) == "yohana 3:16" and notes
    e.mode = "online"
    with pytest.raises(ConnectionError):
        e.transcribe(np.zeros(160))
    assert SwitchEngine(Online(), None, "offline").mode == "online"
    assert SwitchEngine(None, Offline(), "auto").mode == "offline"


def test_listener_saves_audio(tmp_path):
    import numpy as np
    from umurongo.asr import Engine, Listener

    class E(Engine):
        name = "onnx"
        def transcribe(self, audio, prompt=""):
            return "amen"

    lst = Listener(E(), lambda t: None, {"save_audio": True, "_recording_dir": str(tmp_path / "rec")})
    assert lst._safe_transcribe(np.zeros(16000, dtype=np.float32)) == "amen"
    assert (tmp_path / "rec" / "0001.wav").exists()
    assert "amen" in (tmp_path / "rec" / "transcripts.tsv").read_text()


@pytest.mark.parametrize("text,expected", [
    ("yohana igice cya gatatu umurongowa cumi nagatandatu", ("John", 3, 16, None)),
    ("abaheburayo karindwi makumyabiri nagatatuze makumyabiri nagatanu", ("Heb", 7, 23, 25)),
    ("abaroma icumi umurongo wa cyenda kkageza kuwa cumi", ("Rom", 10, 9, 10)),
])
def test_offline_asr_style_references(text, expected):
    refs, _ = find_references(text)
    assert refs and (refs[0].osis, refs[0].chapter, refs[0].verse, refs[0].verse_end) == expected


def test_no_context_ref_after_unknown_chapter_number():
    from umurongo.refparser import Context
    refs, _ = find_references("ibyakozwe n intumwa birikiya cumi na gatandatu umurongo wa mirongo itatu",
                              Context("John", 3, 18))
    assert all(r.osis != "John" for r in refs)


@pytest.mark.parametrize("text,expected", [
    ("Yohana igice cya gatatu umurongo wa cumi kugeza kuwa cumi na kabiri", (10, 12)),
    ("Yohana igice cya gatatu umungo wa cumi kugera kuwa cumi na kabiri", (10, 12)),
    ("Yohana igice cya gatatu umurongo wa cumi n'uwa cumi na rimwe", (10, 11)),
    ("Yohana igice cya gatatu imirongo kuva ku wa cumi kugeza ku wa cumi na kabiri", (10, 12)),
])
def test_verse_ranges_spoken(text, expected):
    refs, _ = find_references(text)
    assert refs and (refs[0].verse, refs[0].verse_end) == expected


def test_sermon_plan_checked_first(bible, tmp_path):
    hub = Hub(bible, None, {"auto_show": "explicit", "display": {}}, QuoteIndex(bible, tmp_path))
    items = hub.set_plan("Inyigisho: kwizera\nAbaroma 8:28; Zaburi 23\nnotes without refs")
    assert [i.label for i in items][0] == "Abaroma 8:28"
    assert any(i.osis == "Ps" and i.chapter == 23 for i in items)
    hub.add_text("tuzi yuko byose bifatanyiriza hamwe kugira ngo bigirire neza abakunda")
    assert hub.current and (hub.current.osis, hub.current.verse) == ("Rom", 28)
    assert hub.current.kind == "plan"
    assert "Abaroma 8:28" in hub.history_labels()


def test_songs_parse_show_step(bible, tmp_path):
    from umurongo.songs import SongBook, parse_song
    s = parse_song("Ndashima\n# note\nUmurongo 1\nline 2\n\n\nChorus\n\nVerse 2\n", "x.txt")
    assert s["title"] == "Ndashima" and s["parts"] == ["Umurongo 1\nline 2", "Chorus", "Verse 2"]
    book = SongBook(tmp_path / "songs")
    saved = book.save("Ndashima Yesu", "a\nb\n\nc", None)
    assert book.get(saved["name"])["parts"] == ["a\nb", "c"]
    assert book.search("ndashima")
    hub = Hub(bible, None, {"auto_show": "explicit", "display": {}}, QuoteIndex(bible, tmp_path))
    assert hub.show_song(book.get(saved["name"]), 0)
    assert hub.current.kind == "song" and hub.current.label.endswith("(1/2)")
    assert hub.step(1) and hub.current.verse == 1 and not hub.step(1)
    # a song on screen is not replaced by speech matching
    hub.add_text("andyamisha mu cyanya cy ubwatsi bubisi")
    assert hub.current.kind == "song"
    assert book.delete(saved["name"]) and not book.get(saved["name"])


def test_plan_songs_summary_api(bible, tmp_path):
    import io
    import zipfile
    from fastapi.testclient import TestClient
    from umurongo.server import create_app
    from umurongo.songs import SongBook
    from umurongo.summary import format_summary
    hub = Hub(bible, None, {"display": {}})
    c = TestClient(create_app(hub, songs=SongBook(tmp_path / "songs"), data_dir=tmp_path))
    assert c.post("/api/plan", json={"text": "Yohana 3:16"}).json()["items"][0]["label"] == "Yohana 3:16"
    assert (tmp_path / "sermon_plan.txt").read_text() == "Yohana 3:16"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Zaburi 23:1</w:t></w:r></w:p>'
                                        '<w:p><w:r><w:t>Abaroma 8:28</w:t></w:r></w:p></w:body></w:document>')
    r = c.post("/api/plan/upload?name=plan.docx", content=buf.getvalue()).json()
    assert [i["label"] for i in r["items"]] == ["Zaburi 23:1", "Abaroma 8:28"]
    name = c.post("/api/songs", json={"title": "Song A", "lyrics": "one\n\ntwo"}).json()["name"]
    assert c.get("/api/songs?q=song").json()[0]["parts"] == ["one", "two"]
    assert c.post("/api/song/show", json={"name": name, "part": 1}).json()["ok"]
    assert c.get("/api/state").json()["display"]["suggestion"]["kind"] == "song"
    r = c.post("/api/summary").json()  # no speech yet: still returns the verse list
    assert not r["ok"] and r["error"] and "*" in r["text"]
    txt = format_summary("07/12/2026", {"topic": "Kwizera", "remember": ["a", "b"], "practice": "Gusenga"},
                         ["Yohana 3:16"])
    assert "Kwizera" in txt and "Gusenga" in txt and "Yohana 3:16" in txt


def test_splash_server():
    import socket
    import urllib.error
    import urllib.request
    from umurongo.splash import Splash
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    sp = Splash("127.0.0.1", port)
    try:
        html = urllib.request.urlopen(f"http://127.0.0.1:{port}/display").read().decode()
        assert "Ishyaka Tech" in html and "Umurongo" in html
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state")
        assert urllib.request.urlopen(f"http://127.0.0.1:{port}/static/icon/umurongo.svg").read().startswith(b"<svg")
    finally:
        sp.stop()
    assert not sp.running


def test_inputs_api(bible):
    from fastapi.testclient import TestClient
    from umurongo.server import create_app
    hub = Hub(bible, None, {"display": {}, "asr": {"mode": "offline"}})
    calls = []
    def ctl(a):
        calls.append(a)
        return ["Microphone (Realtek)", "Line In (USB Audio CODEC)"] if a == "inputs" else False
    c = TestClient(create_app(hub, listener_ctl=ctl))
    assert c.get("/api/inputs").json()["inputs"][1].startswith("Line In")
    c.post("/api/settings", json={"asr": {"input_device": "Line In (USB Audio CODEC)"}})
    assert c.get("/api/inputs").json()["selected"] == "Line In (USB Audio CODEC)" and "apply" in calls


def test_resolve_input_device_default():
    from umurongo.asr import resolve_input_device
    assert resolve_input_device(None) is None and resolve_input_device("") is None and resolve_input_device("3") == 3


# --- spoken references without "igice"/"umurongo" and training data -------
@pytest.mark.parametrize("text,expected", [
    ("Yohana gatatu kabiri", ["Yohana 3:2"]),
    ("Yohana icumi kane", ["Yohana 10:4"]),              # 10:4, not 14
    ("Yohana cumi na kane umurongo wa mbere", ["Yohana 14:1"]),
    ("Yohana mu gice cya gatatu", ["Yohana 3"]),
    ("Zaburi makumyabiri n eshatu", ["Zaburi 23"]),
    ("Zaburi ijana na mirongo itatu rimwe", ["Zaburi 130:1"]),
    ("Abaroma umunani na makumyabiri n umunani", ["Abaroma 8:28"]),
    ("Samweli wa mbere cumi na karindwi", ["1 Samweli 17"]),
    ("Abakorinto ya kabiri icumi kane", ["2 Abakorinto 10:4"]),
    ("Yesu yavuze gatatu kabiri", []),
])
def test_spoken_bare_numbers(text, expected):
    assert labels(text) == expected


def test_number_words_round_trip():
    from umurongo.textutil import number_words
    for n in range(1, 200):
        for style in ("na", "n"):
            toks = tokenize(number_words(n, style))
            assert parse_number(toks, 0) == (n, len(toks)), (n, style)


def test_training_prompts_parse(tmp_path):
    from umurongo.training import make_prompts, read_prompts, write_prompts
    db = tmp_path / "b.db"
    import_bible(_csv_bible(tmp_path), db, "T")
    rows, rejected = make_prompts(db, n=200)
    assert len([r for r in rows if r[1]]) >= 50 and not rejected
    got = read_prompts(write_prompts(rows, tmp_path / "p.tsv"))
    assert all(set(p["transcript"]) <= set("abcdefghijklmnopqrstuvwxyz' ") for p in got)


def test_record_api(tmp_path):
    import io
    import wave
    from fastapi.testclient import TestClient
    from umurongo.server import create_app
    hub = Hub(import_bible(_csv_bible(tmp_path), tmp_path / "b.db", "T"), None, {}, None)
    c = TestClient(create_app(hub, data_dir=tmp_path))
    assert c.get("/api/training/next", params={"speaker": ""}).status_code == 400
    r = c.get("/api/training/next", params={"speaker": "Jean Paul"}).json()
    pid = r["prompt"]["id"]
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\0\0" * 16000)
    assert c.post(f"/api/training/clip?speaker=Jean Paul&id={pid}", content=buf.getvalue()).json()["ok"]
    assert (tmp_path / "training/clips/Jean-Paul" / f"{pid}.wav").exists()
    r2 = c.get("/api/training/next", params={"speaker": "Jean Paul"}).json()
    assert r2["done"] == 1 and r2["prompt"]["id"] != pid
    assert c.post(f"/api/training/clip?speaker=x&id={pid}", content=b"junk").status_code == 400


def _csv_bible(tmp_path):
    from umurongo.books import BOOKS
    f = tmp_path / "bible.csv"
    with open(f, "w", encoding="utf-8") as out:
        out.write("book,chapter,verse,text\n")
        for b in BOOKS:
            for ch in (1, 2, 3, 13, 23):
                for v in range(1, 21):
                    out.write(f"{b.num},{ch},{v},ijambo {v}\n")
    return f
