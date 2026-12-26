import datetime
import json
import sys
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest

sys.path[:0] = [str(Path(__file__).parents[1]), str(Path(__file__).parent)]
import anlage
import anruf
import denker
import gedaechtnis
import medien
import sip
import sprache


@pytest.fixture(scope="session")
def server(tmp_path_factory):
    d = tmp_path_factory.mktemp("ast")
    p = anlage.starte(d)
    yield d
    p.terminate()
    p.wait(10)


class FalscherErkenner:
    """Ersetzt nur die Texterkennung; merkt sich das empfangene Audio."""
    def __init__(self, *texte):
        self.texte, self.audio = list(texte), []

    def text(self, pcm, hinweis=""):
        self.audio.append(pcm)
        return self.texte.pop(0) if self.texte else ""


def ruf(d, ziel, erkenner=None, passwort="geheim", klingeldauer=20, optionen=("blau", "grün")):
    cfg = {"server": "localhost", "port": 15061, "benutzer": "testkonto", "absender": "sip:testkonto@localhost",
           "ziel": f"sip:{ziel}@localhost", "ca_datei": str(d / "c.pem")}
    log = []
    m = medien.Medien()
    a = sip.Anruf(cfg, passwort, m, log.append)
    g = anruf.Gespraech(a, m, erkenner)
    try:
        a.rufe(klingeldauer)
        return g.fuehre("Soll der Knopf blau oder grün werden?", "", optionen), m, g, log
    finally:
        a.auflegen()
        m.ende()


def test_gespraeche(server):
    """Alle Gesprächsverläufe gleichzeitig gegen die echte Anlage."""
    def fehler(*a, **k):
        try:
            ruf(server, *a, **k)
        except Exception as e:
            return e
    erk = FalscherErkenner("Grün, aber mit weißer Schrift", "Ja, das stimmt")
    with ThreadPoolExecutor(8) as ex:
        taste = ex.submit(ruf, server, "taste")
        sprich = ex.submit(ruf, server, "sprich", erk, optionen=())
        auf = ex.submit(fehler, "legtauf")
        besetzt = ex.submit(fehler, "besetzt")
        niemand = ex.submit(fehler, "niemand", klingeldauer=4)
        falsch = ex.submit(fehler, "taste", passwort="falsch")
    erg, m, g, log = taste.result()
    assert erg == {"status": "beantwortet", "antwort": "grün", "bestaetigt": True}, g.verlauf
    assert m.verworfen == 0 and m.verlust() < 0.02
    assert "Es klingelt." in log
    erg, m, g, log = sprich.result()
    assert erg["status"] == "beantwortet" and erg["antwort"] == "Grün, aber mit weißer Schrift", g.verlauf
    # Das aufgenommene Audio muss der gesprochenen Antwort entsprechen.
    soll = sprache.lies_wav(str(server / "sounds/gruen.wav")).astype(float)
    ist = erk.audio[0].astype(float)
    assert len(ist) > len(soll) - 2 * medien.FRAME   # höchstens das Ende eines Blocks fehlt
    ist = np.pad(ist, medien.FRAME)
    ist = np.pad(ist, (0, max(0, len(soll) - len(ist))))
    k = np.correlate(ist, soll, "valid")
    i = int(np.abs(k).argmax())
    assert np.corrcoef(ist[i:i + len(soll)], soll)[0, 1] > 0.9
    assert isinstance(auf.result(), anruf.Aufgelegt)
    assert besetzt.result().status == "abgelehnt"
    assert niemand.result().status == "nicht_erreicht"
    assert falsch.result().status == "anmeldung_falsch"


def test_digest_rfc7616():
    for algo, soll in (("MD5", "8ca523f5e9506fed4657c9700eebdbec"),
                       ("SHA-256", "753927fa0e85d155564e2e272a28d1802ca10daf4496794697cf8db5856cb6c1")):
        k = sip.digest(f'Digest realm="http-auth@example.org", qop="auth, auth-int", algorithm={algo}, '
                       'nonce="7ypf/xlj9XXwfDPEoM4URrv/xwf94BcCAzFZH4GiTo0v", opaque="FQhe/qaU925kfnzjCev0ciny7QMkPqMAFRtzCUYo5tdS"',
                       "GET", "/dir/index.html", "Mufasa", "Circle of Life", "f2/wE4q74E6zIJEtWaHKaf5wv/H5QzzpXusqGemxURZJ")
        assert f'response="{soll}"' in k


def test_reinvite_wie_linphone():
    a = sip.Anruf({"server": "127.0.0.1", "ziel": "sip:x@y", "benutzer": "x"}, "", medien.Medien())
    angebot = ("v=0\r\nc=IN IP4 1.2.3.4\r\nm=audio 7078 RTP/SAVPF 96 0 8 97\r\na=rtpmap:96 opus/48000/2\r\n"
               "a=rtpmap:97 telephone-event/48000\r\na=rtpmap:101 telephone-event/8000\r\n"
               "a=crypto:1 AEAD_AES_128_GCM inline:AAAA\r\na=crypto:2 AES_CM_128_HMAC_SHA1_80 inline:" + "A" * 40 + "|2^31\r\n"
               "m=video 9078 RTP/SAVPF 98\r\n")
    s = a._sdp(sip.lies_sdp(angebot))
    assert "RTP/SAVPF 96 97\r\n" in s and "opus/48000/2" in s and "a=crypto:2 " in s and "m=video 0 " in s
    assert a._uebernimm(angebot) and (a.m.codec, a.m.pt, a.m.dtmf_pts) == ("opus", 96, {97})
    # Ohne Opus geht es in Telefonqualität weiter.
    assert a._uebernimm(angebot.replace("opus/48000/2", "speex/8000")) and a.m.codec == "pcma"
    a.m.sock.close()


def test_kopf_zerlegung():
    roh = b"\r\nSIP/2.0 200 OK\r\nRecord-Route: <sips:a;lr>, <sip:b;lr>\r\ni: 1\r\nl: 3\r\n\r\nabcREST"
    n, rest = sip.lies_nachricht(roh)
    assert (n.code, n.inhalt, rest) == (200, "abc", b"REST")
    assert sip.teile_liste(n.alle("record-route")) == ["<sips:a;lr>", "<sip:b;lr>"]
    assert sip.lies_nachricht(roh[:-5])[0] is None


def test_verstehen():
    assert anruf.ja_nein("Da, das stimmt.") is True and anruf.ja_nein("Da stimmt was nicht.") is not True
    for t in ("Ja, das stimmt.", "Ja.", "Genau, richtig.", "Das ist richtig", "Ja bitte", "Okay, passt so."):
        assert anruf.ja_nein(t) is True, t
    for t in ("Nein.", "Nein, das ist falsch.", "Das stimmt nicht", "Auf keinen Fall."):
        assert anruf.ja_nein(t) is False, t
    for t in ("Hm", "", "Ja, aber lieber in Rot.", "Okay, warte, ich meinte Rot.", "Das ist genau das Falsche.",
              "Genau das Gegenteil.", "Auf keinen Fall, okay?", "Nein, lieber rot"):
        assert anruf.ja_nein(t) is not True, t
    for t in ("Ich habe jetzt keine Zeit.", "Ruf mich bitte später an.", "Frag mich später.", "Ich bin gerade im Auto.",
              "Weiß ich noch nicht."):
        assert anruf.will_nicht_jetzt(t), t
    for t in ("Grün bitte", "Der Knopf soll jetzt nicht mehr blau sein, sondern grün.", "Nein, jetzt nicht löschen, erst sichern.",
              "Grün, das andere gefällt mir gerade nicht."):
        assert not anruf.will_nicht_jetzt(t), t
    t = lambda h: datetime.datetime(2026, 1, 1, h)
    assert [anruf.ist_ruhezeit({}, t(h)) for h in (7, 8, 20, 21)] == [True, False, False, True]


def test_kontakt():
    assert sip.kontakt_uri('"Mein Handy" <sip:a@1.2.3.4:5>;x=1') == "sip:a@1.2.3.4:5"
    assert sip.kontakt_uri("sip:a@b;x=1") == "sip:a@b"


class Buehne(anruf.Gespraech):
    """Spielt Gespräche ohne Ton nach. Schritte: Taste, Text oder None (Stille)."""
    def __init__(self, sagen, hoeren):
        class M:
            spreche = lambda s, x: None
        super().__init__(None, M(), None, tts=lambda t: None)
        self.sagen, self.hoeren, self.e = sagen, list(hoeren), type("E", (), {"sicherheit": -0.2})()

    def sage(self, text, pcm=None, neue_tasten=False):
        self.verlauf.append(text)
        return next((t for teil, t in self.sagen.items() if teil in text), None)

    def verstehe(self, hinweis="", warte=0):
        x = self.hoeren.pop(0) if self.hoeren else None
        return (x, "") if x and x.isdigit() else (None, x or "")


def test_entscheidungen(monkeypatch):
    monkeypatch.setattr(anruf.time, "sleep", lambda s: None)
    def lauf(hoeren, sagen={}, optionen=("blau", "grün")):
        return Buehne(sagen, hoeren).fuehre("Farbe?", "", optionen)
    # Späte "1" für ja darf nie Option 1 werden.
    assert lauf(["Grün", None, None, "1"]) == {"status": "beantwortet", "antwort": "Grün", "bestaetigt": True}
    assert lauf(["Rot", "2", None, None, None])["status"] == "nicht_verstanden"
    assert lauf(["2"])["antwort"] == "grün"
    # Eine Korrektur wird übernommen und erneut bestätigt.
    e = lauf(["Grün", "Ja, aber lieber in Rot.", "Ja"])
    assert "Rot" in e["antwort"] and e["bestaetigt"]
    assert lauf(["Grün", "Nein", "Blau", "Ja"])["antwort"] == "Blau"
    assert lauf(["Ich habe keine Zeit"])["status"] == "offen"
    assert lauf([])["status"] == "nicht_verstanden"


def test_auflegen_beim_tschuess(monkeypatch):
    monkeypatch.setattr(anruf.time, "sleep", lambda s: None)
    class B(Buehne):
        def sage(self, text, **k):
            if "Tschüss" in text:
                raise anruf.Aufgelegt()
    b = B({}, ["2"]); b.sage = lambda text, *a, **k: B.sage(b, text)
    assert b.fuehre("Farbe?", "", ("blau", "grün"))["antwort"] == "grün"


@pytest.mark.parametrize("rauschen", [0, 60, 300, 500])
def test_sprechpause_bei_laerm(rauschen):
    """Das Satzende muss auch bei Hintergrundlärm erkannt werden, der Lärm allein ist keine Sprache."""
    import wave
    rng = np.random.default_rng(1)
    satz = medien.umrechnen(sprache.sprich_zu_pcm("Ich möchte grün, aber mit weißer Schrift."), medien.AUS_RATE, medien.RATE)
    ton = np.concatenate([np.zeros(32000), satz, np.zeros(64000)]) + rng.normal(0, rauschen or 1, 96000 + len(satz))
    rms = [float(np.sqrt(np.mean(ton[i:i + 320] ** 2))) for i in range(0, len(ton) - 320, 320)]
    ende_satz = (32000 + len(satz)) // 320
    vorher = [anruf.sprachgrenzen(rms[:i])[0] for i in range(1, 95)]
    assert not any(vorher)
    ja, letzter = anruf.sprachgrenzen(rms)
    assert ja and ende_satz - 60 < letzter <= ende_satz + 10


def test_fehler_immer_als_json(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(anruf, "ORDNER", tmp_path)
    monkeypatch.setattr(sys.stdout, "reconfigure", lambda **k: None, raising=False)
    monkeypatch.setattr(sys.stderr, "reconfigure", lambda **k: None, raising=False)
    for argv, status in ((["--frage", "x"], "nicht_eingerichtet"), (["--datei", "fehlt.json"], "fehler"), ([], "fehler")):
        monkeypatch.setattr(sys, "argv", ["anruf.py", *argv])
        assert anruf.main() == 1
        assert json.loads(capsys.readouterr().out)["status"] == status
    (tmp_path / "config.json").write_text("{kaputt")
    monkeypatch.setattr(sys, "argv", ["anruf.py", "--frage", "x"])
    anruf.main()
    assert json.loads(capsys.readouterr().out)["status"] == "fehler"


def test_modus(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(anruf, "ORDNER", tmp_path / "neu")
    for strom in (sys.stdout, sys.stderr):
        monkeypatch.setattr(strom, "reconfigure", lambda **k: None, raising=False)
    monkeypatch.setattr(anruf, "ist_ruhezeit", lambda cfg: False)
    monkeypatch.setattr(anruf, "lade_config", lambda: {})
    def kein_passwort(cfg):
        raise anruf.AnrufFehler("weiter", "")   # so weit kommt nur ein erlaubter Anruf
    monkeypatch.setattr(anruf, "lade_passwort", kein_passwort)
    def start(*argv):
        monkeypatch.setattr(sys, "argv", ["anruf.py", *argv])
        anruf.main()
        return json.loads(capsys.readouterr().out)
    assert start("--frage", "x")["status"] == "zuhause"
    assert start("--frage", "x", "--trotzdem")["status"] == "weiter"
    assert start("--modus", "unterwegs") == {"modus": "unterwegs", "anrufe_erlaubt": True}
    assert start("--frage", "x")["status"] == "weiter"
    assert start("--modus", "zuhause")["anrufe_erlaubt"] is False
    st = start("--modus", "status")
    assert st["modus"] == "zuhause" and st["eingerichtet"] is False and st["version"] == anruf.VERSION
    monkeypatch.setattr(anruf, "lade_passwort", lambda cfg: "x")
    assert start("--modus", "status")["eingerichtet"] is True
    assert start("--frage", "x")["status"] == "zuhause"


def test_muell_paket_stoert_nicht():
    import socket, time
    m = medien.Medien()
    m.setze_gegenstelle("127.0.0.1", 9, "A" * 40, "pcma", 8, {101})
    m.start()
    socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"\x80\x08" + bytes(1600), ("127.0.0.1", m.port))
    time.sleep(0.4)
    assert m._threads[1].is_alive() and m.verworfen == 1
    m.ende()


def test_echte_erkennung(server):
    """Gesprochene Frage, gesprochene Antwort, echte Spracherkennung, Rückbestätigung."""
    try:
        e = sprache.Erkenner()
    except sprache.SprachFehler as x:
        pytest.skip(str(x))
    erg, m, g, _ = ruf(server, "sprich", e, optionen=())
    print(json.dumps(g.verlauf, ensure_ascii=False, indent=1), m.verlust())
    assert erg["status"] == "beantwortet" and erg["bestaetigt"]
    assert "grün" in erg["antwort"].lower() and "weiß" in erg["antwort"].lower()


def test_ja_auf_den_letzten_worten():
    """Ein kurzes Ja, während Claude noch spricht, bleibt erhalten; Stille und Knackser nicht."""
    rng = np.random.default_rng(1)
    def lauf(eingang):
        class M:
            letztes_paket = float("inf")
            tasten = __import__("queue").Queue()
            n, teile = 0, list(eingang)
            def spreche(self, x): self.n = 5
            def spricht(self): self.n -= 1; return self.n >= 0
            def schweig(self): pass
            def hole_audio(self): return self.teile.pop(0) if self.teile else np.zeros(0, np.int16)
        class A: beendet = threading.Event()
        g = anruf.Gespraech(A(), M(), None, tts=lambda t: None)
        g.unterbrechbar = True
        assert g.sage("x") is None
        return len(g.angefangen), g.unterbrochen
    leise = lambda n: rng.normal(0, 60, n).astype(np.int16)
    ja = rng.normal(0, 3000, 4800).astype(np.int16)
    assert lauf([leise(0), leise(1600), leise(1600), ja]) == (8000, False)
    assert lauf([leise(0), leise(1600), leise(8000)]) == (0, False)
    assert lauf([leise(0), leise(1600), ja[:640]]) == (0, False)


def test_echo_und_abschied():
    assert anruf.ist_echo("ich bräuchte kurz deine Entscheidung zum Knopf", "Hallo, ich bräuchte kurz deine Entscheidung zum Knopf auf der Seite")
    assert not anruf.ist_echo("Was würdest du denn nehmen?", "Hallo, ich bräuchte kurz deine Entscheidung zum Knopf")
    assert anruf.ist_abschied("Okay, danke, tschüss!") and not anruf.ist_abschied("Nein, doch lieber blau")


@pytest.mark.parametrize("ziel", ["plauder", "rein"])
def test_mit_gehirn(server, tmp_path, monkeypatch, ziel):
    """Echter Anruf, echte Erkennung, echtes Claude; bei 'rein' fällt die Person Claude ins Wort."""
    if not denker.finde_claude():
        pytest.skip("Claude Code fehlt")
    (tmp_path / "config.json").write_text(json.dumps({
        "server": "localhost", "port": 15061, "benutzer": "testkonto", "absender": "sip:testkonto@localhost",
        "ziel": f"sip:{ziel}@localhost", "ca_datei": str(server / "c.pem"), "stun": False}))
    monkeypatch.setattr(anruf, "ORDNER", tmp_path)
    monkeypatch.setenv("CLAUDE_ANRUF_PASSWORT", "geheim")
    erg = anruf.rufe_an("Soll der Knopf auf der Startseite blau oder grün werden?", "", ["blau", "grün"],
                        "Der Kopfbereich ist dunkelblau, ein blauer Knopf geht darin unter.", trotzdem=True)
    print(json.dumps(erg, ensure_ascii=False, indent=1))
    assert erg["gehirn"] and erg["status"] == "beantwortet" and "grün" in erg["antwort"].lower()


def test_saetze_kommen_einzeln():
    def lies(roh, n):
        l = denker.SatzLeser()
        return [s for i in range(0, len(roh), n) for s in l(roh[i:i + n])]
    for text, soll in (
            ('Na du! Klar, ich würde "Grün" nehmen. Das geht z. B. am 3. Tag. Passt das?',
             ['Na du! Klar, ich würde "Grün" nehmen.', "Das geht z. B. am 3. Tag.", "Passt das?"]),
            ("Alles klar.", ["Alles klar."]), ("[laughs] Süß. Und überhaupt, warum?\nSag an!", ["[laughs] Süß. Und überhaupt, warum?", "Sag an!"])):
        for ascii_ in (True, False):
            for n in (1, 7, 500):
                assert lies(json.dumps({"sage": text, "ende": False}, ensure_ascii=ascii_), n) == soll


def test_weiterreden_verwirft_den_entwurf(monkeypatch):
    """Claude denkt schon in der Pause; redet die Person weiter, zählt nur die ganze Aussage."""
    monkeypatch.setattr(sprache, "sprich_stuecke", lambda t: iter([np.ones(960, np.int16)]))
    rng = np.random.default_rng(3)
    laut, leise = (lambda s: rng.normal(0, 3000, int(16000 * s))), (lambda s: rng.normal(0, 40, int(16000 * s)))
    ton = np.concatenate([leise(.3), laut(.8), leise(.5), laut(.8), leise(4)]).astype(np.int16)

    class M:
        letztes_paket, tasten, gesprochen = float("inf"), __import__("queue").Queue(), 0
        t0, n = time.monotonic(), 0
        def hole_audio(self):
            a, self.n = self.n, min(len(ton), int((time.monotonic() - self.t0) * 16000))
            return ton[a:self.n]
    class A: beendet = threading.Event()
    class E:
        def text(self, x): return f"{len(x) / 16000:.1f} Sekunden"
    class K:
        fragen = []
        def antworte(self, t, satz, weg):
            self.fragen.append(t); satz("Ja."); return {"sage": "Ja.", "ende": False}
    zuege = []
    g = anruf.Gespraech(A(), M(), E(), tts=lambda t: None)
    def starte(x):
        zuege.append(anruf.Zug(K(), E(), x)); return zuege[-1]
    taste, zug = g.hoere(starte=starte)
    assert taste is None and len(zuege) == 2 and zug is zuege[1] and zuege[0].weg.is_set() and not zug.weg.is_set()
    assert float(zug.text.split()[0]) > 2.3 and not zug.ton.empty()


def test_eleven_faellt_mitten_im_gespraech_aus(monkeypatch):
    def kaputt(*a):
        raise sprache.eleven.ElevenFehler("guthaben", "leer")
        yield
    monkeypatch.setattr(sprache, "_eleven", ("k", "s", "eleven_v4_turbo"))
    monkeypatch.setattr(sprache._leitung, "sprich", kaputt)
    monkeypatch.setattr(sprache, "sprich_zu_pcm", lambda t: "ersatz")
    assert list(sprache.sprich_stuecke("Hallo")) == ["ersatz"] and sprache.benutzt() == "lokal"


def test_gedaechtnis(tmp_path, monkeypatch):
    """Findet nur Chats dieses Projekts, zeigt keine Zugangsdaten und keine Werkzeugausgaben."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    projekt, fremd = tmp_path / "Mein Shop", tmp_path / "Tagebuch"

    def chat(ordner, name, *zeilen):
        o = tmp_path / "cfg" / "projects" / re.sub(r"[^a-zA-Z0-9]", "-", str(ordner))
        o.mkdir(parents=True, exist_ok=True)
        (o / name).write_text("\n".join(json.dumps(z) for z in zeilen) + "\n{kaputt", encoding="utf-8")
    z = lambda wer, inhalt, **k: {"type": wer, "timestamp": "2026-12-20T10:00:00Z", "message": {"content": inhalt}, **k}
    chat(projekt, "a.jsonl", z("user", "Welche Datenbanken gehen?"),
         z("assistant", [{"type": "text", "text": "Wir nehmen Postgres. Passwort: hunter2, Schlüssel sk_abcdef1234567890abcd"}]),
         z("user", [{"type": "tool_result", "content": "Werkzeugausgabe Datenbank"}]), z("user", "Interner Hinweis Datenbank", isMeta=True))
    chat(fremd, "b.jsonl", z("user", "Meine Datenbank ist privat"))
    (projekt / "unter").mkdir(parents=True)
    for start in (projekt, projekt / "unter"):
        g = gedaechtnis.Gedaechtnis(start)
        alles = g.uebersicht() + g.suche("die Datenbank im anderen Chat")
        assert "Postgres" in alles and len(g.chats) == 1
        for nie in ("hunter2", "sk_abc", "Werkzeugausgabe", "Interner", "privat"):
            assert nie not in alles
    assert gedaechtnis.Gedaechtnis(tmp_path / "Neu").chats == [] and g.suche("Raumschiff") == ""


def test_gewaehlte_chat_ordner(tmp_path, monkeypatch):
    """Zusätzliche Ordner gelten samt Unterordnern, ähnlich benannte Nachbarn nicht."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    for i, (name, wort) in enumerate((("Arbeit/Shop", "Postgres"), ("Arbeit/Spiel", "Rennwagen"), ("Arbeit-privat", "Tagebuch"))):
        ordner = tmp_path / name
        o = tmp_path / "cfg" / "projects" / re.sub(r"[^a-zA-Z0-9]", "-", str(ordner))
        o.mkdir(parents=True)
        (o / "a.jsonl").write_text(json.dumps({"type": "user", "cwd": str(ordner), "message": {"content": f"Es geht um {wort}"}}), encoding="utf-8")
    assert {p[0] for p in gedaechtnis.projekte()} == {str(tmp_path / n) for n in ("Arbeit/Shop", "Arbeit/Spiel", "Arbeit-privat")}
    lies = lambda start, *w: gedaechtnis.Gedaechtnis(start, w).uebersicht()
    alles = lies(tmp_path / "Neu", str(tmp_path / "Arbeit"))
    assert "Postgres" in alles and "Rennwagen" in alles and "Tagebuch" not in alles and "gerade an" not in alles and 'Projekt "Spiel"' in alles
    beide = lies(tmp_path / "Arbeit" / "Shop", str(tmp_path / "Arbeit-privat"))
    assert beide.index("Postgres") < beide.index("Tagebuch") and "Rennwagen" not in beide and beide.count("gerade an") == 1
