"""Ruft dich an, stellt eine Frage und gibt deine Antwort als JSON zurück.

Beispiel:
  python anruf.py --frage "Soll der Knopf blau oder grün werden?" --option blau --option grün
"""
import argparse
import datetime
import difflib
import json
import os
import re
import sys
import time
import traceback
from pathlib import Path

import numpy as np

import denker
import sprache
from medien import FRAME, OPUS, RATE, Medien
from sip import Anruf, AnrufFehler

ORDNER = Path(os.environ.get("CLAUDE_ANRUF_ORDNER", Path.home() / ".claude-anruf"))
DIENST = "ClaudeAnruf"
VERSION = "1.0"


def lade_config():
    try:
        return json.loads((ORDNER / "config.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise AnrufFehler("nicht_eingerichtet", "Noch nicht eingerichtet. Bitte zuerst einrichten.bat starten.")


def lade_passwort(cfg):
    if p := os.environ.get("CLAUDE_ANRUF_PASSWORT"):
        return p
    import keyring
    p = keyring.get_password(DIENST, cfg["absender"])
    if not p:
        raise AnrufFehler("nicht_eingerichtet", "Kein Passwort gespeichert. Bitte einrichten.bat erneut starten.")
    return p


def ist_ruhezeit(cfg, jetzt=None):
    von, bis = cfg.get("ruhe_von", 21), cfg.get("ruhe_bis", 8)
    h = (jetzt or datetime.datetime.now()).hour
    return von <= h < bis if von <= bis else h >= von or h < bis


def lies_modus():
    """'unterwegs' = Anrufe erlaubt. Ohne Angabe gilt 'zuhause'."""
    try:
        m = (ORDNER / "modus.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return "zuhause"
    return "unterwegs" if m == "unterwegs" else "zuhause"


def setze_modus(modus):
    ORDNER.mkdir(parents=True, exist_ok=True)
    (ORDNER / "modus.txt").write_text(modus, encoding="utf-8")


# -- Antworten verstehen ----------------------------------------------------
JA = r"(ja|jo|jawohl|jep|genau|richtig|stimmt|passt|korrekt|okay|ok|klar|gerne)"
NEIN = r"(nein|nee|ne|nö|falsch|stimmt nicht|nicht richtig|das ist falsch|auf keinen fall)"
FUELL = r"(das|ist|so|alles|sehr|bitte|danke|gut|es|auch|richtig|mach|leider|nicht|doch)"
SPAETER = (r"((ich hab(e)?|hab(e)?) )?((jetzt|gerade|grad|leider) )*(keine zeit|nicht jetzt|jetzt nicht|gerade nicht)( (jetzt|gerade|leider))*"
           r"|(bitte )?(ruf|frag|melde)\w*( (mich|dich|bitte|doch|noch ?mal|einfach))* später( (noch ?mal|wieder|an|bitte))*"
           r"|(das )?(weiß|entscheide) ich (jetzt |gerade |noch )*(nicht|später)|(vielleicht )?später( bitte)?"
           r"|ich bin (gerade |jetzt )?(im|beim|am) \w+")


def _glatt(t):
    return " ".join(re.sub(r"[^\wäöüß ]", " ", t.lower()).split())


def ja_nein(t):
    """True/False nur bei reiner Zustimmung/Ablehnung, sonst None."""
    t = _glatt(t)
    if not t or len(t.split()) > 6:
        return None
    if re.fullmatch(rf"(das |ist |es )*{NEIN}( ({NEIN}|{FUELL}))*", t):
        return False
    if re.search(r"\b(nicht|falsch\w*|kein\w*|doch)\b", t):
        return None
    if re.fullmatch(rf"(da |das |ist |es )*{JA}( ({JA}|{FUELL}))*", t):
        return True
    return None


def will_nicht_jetzt(t):
    """Nur wenn die ganze Äußerung ein Vertagen ist."""
    t = re.sub(r"^(nein|ne|nee|oh|äh|sorry|du) ", "", _glatt(t))
    teile = re.split(r" und | aber ", t)
    return bool(t) and all(re.fullmatch(SPAETER, x.strip()) for x in teile)


class Aufgelegt(Exception):
    pass


def sprachgrenzen(rms):
    """Lautstärke je 20-ms-Block -> (wurde gesprochen, Index des letzten lauten Blocks)."""
    r = np.asarray(rms[-3000:])
    if len(r) < 5:
        return False, 0
    boden, spitze = np.percentile(r[-200:], 10), np.percentile(r, 95)
    schwelle = 3 * boden
    if spitze > 4 * boden:
        schwelle = min(schwelle, 0.35 * spitze)
    laut = r > max(180.0, schwelle)
    # Mindestens 5 laute Blöcke (100 ms) in einem Fenster von 8, einzelne Knackser zählen nicht.
    dicht = np.convolve(laut, np.ones(8), "full")[:len(laut)] >= 5
    if not dicht.any():
        return False, 0
    return True, len(rms) - len(r) + int(np.flatnonzero(dicht)[-1])


def redet_dazwischen(pcm):
    """Mindestens eine halbe Sekunde fast durchgehend laute Sprache."""
    x = pcm[-RATE * 6 // 10:]
    if len(x) < RATE * 6 // 10:
        return False
    rms = np.sqrt(np.mean(x[:len(x) // FRAME * FRAME].reshape(-1, FRAME).astype(np.float32) ** 2, axis=1))
    return float(np.mean(rms > 700)) > 0.75


def kurz_gesprochen(pcm):
    """Mindestens 0,16 s deutlich laute Sprache."""
    n = len(pcm) // FRAME
    if not n:
        return False
    rms = np.sqrt(np.mean(pcm[:n * FRAME].reshape(-1, FRAME).astype(np.float32) ** 2, axis=1))
    return int(np.sum(rms > 700)) >= 8


class Gespraech:
    HOECHSTDAUER = 300

    def __init__(self, anruf, medien, erkenner, tts=sprache.sprich_zu_pcm):
        self.a, self.m, self.e, self.tts = anruf, medien, erkenner, tts
        self.verlauf = []
        self.beginn = time.monotonic()
        self.unterbrechbar = self.unterbrochen = False
        self.ergebnis = None      # gilt auch, wenn beim Abschied aufgelegt wird
        self.angefangen = np.zeros(0, np.int16)   # was beim Unterbrechen schon gesagt wurde

    def _pruefe(self):
        if self.a.beendet.is_set():
            raise Aufgelegt("Du hast aufgelegt.")
        if time.monotonic() - self.m.letztes_paket > 30:
            raise AnrufFehler("kein_ton", "Vom Handy kommt kein Ton an.")
        if time.monotonic() - self.beginn > self.HOECHSTDAUER:
            raise AnrufFehler("zu_lang", "Das Gespräch hat zu lange gedauert.")

    def taste(self):
        return None if self.m.tasten.empty() else self.m.tasten.get()

    def leere_tasten(self):
        while self.taste():
            pass

    def sage(self, text, pcm=None, neue_tasten=False):
        """Spricht den Text; eine Taste unterbricht und wird zurückgegeben.

        neue_tasten: Die Tasten bedeuten ab jetzt etwas anderes. Alte und versehentlich
        doppelte Tastendrücke werden deshalb verworfen.
        """
        self.verlauf.append({"wer": "claude", "text": sprache.ohne_regie(text)})
        pcm = self.tts(text) if pcm is None else pcm
        sperre = time.monotonic() + (1.2 if neue_tasten else 0)
        if neue_tasten:
            self.leere_tasten()
        self.m.hole_audio()
        self.m.spreche(pcm)
        self.unterbrochen = False
        gehoert = np.zeros(0, np.int16)
        while self.m.spricht():
            self._pruefe()
            if self.unterbrechbar:
                gehoert = np.concatenate([gehoert, self.m.hole_audio()])[-RATE * 2:]
                if redet_dazwischen(gehoert):
                    self.m.schweig()
                    self.angefangen, self.unterbrochen = gehoert, True
                    return None
            if (t := self.taste()) and time.monotonic() >= sperre:
                self.m.schweig()
                return t
            time.sleep(0.02)
        time.sleep(0.25)          # Echo der eigenen Stimme abklingen lassen
        rest = self.m.hole_audio()
        if self.unterbrechbar:
            # Ein kurzes "Ja" auf den letzten Worten soll nicht verloren gehen.
            ende = np.concatenate([gehoert, rest])[-RATE * 3 // 2:]
            if kurz_gesprochen(ende):
                self.angefangen = ende
        return None

    def verabschiede(self, text):
        """Wer beim Tschüss auflegt, hat trotzdem geantwortet."""
        try:
            self.sage(text)
        except (Aufgelegt, AnrufFehler, sprache.SprachFehler):
            pass

    def hoere(self, warte=12.0, pause=1.2, hoechstens=30.0):
        """Nimmt auf, bis eine Sprechpause entsteht. Gibt (taste, audio) zurück."""
        teile, rms, zeiten = [], [], []
        rest, self.angefangen = self.angefangen, np.zeros(0, np.int16)
        gesprochen, letzter = False, 0
        beginn, block = time.monotonic(), RATE // 50
        while True:
            self._pruefe()
            if t := self.taste():
                return t, None
            time.sleep(0.02)
            rest = np.concatenate([rest, self.m.hole_audio()])
            jetzt = time.monotonic()
            while len(rest) >= block:
                b, rest = rest[:block], rest[block:]
                teile.append(b)
                rms.append(float(np.sqrt(np.mean(b.astype(np.float32) ** 2))))
                zeiten.append(jetzt)
            gesprochen, letzter = sprachgrenzen(rms)
            if gesprochen and jetzt - zeiten[letzter] > pause:
                return None, np.concatenate(teile)
            if not gesprochen and jetzt - beginn > warte:
                return None, None
            if jetzt - beginn > hoechstens:
                return None, np.concatenate(teile) if gesprochen else None

    def verstehe(self, hinweis="", warte=12.0):
        """Gibt (taste, text) zurück."""
        taste, audio = self.hoere(warte)
        text = ""
        if not taste and audio is not None and self.e:
            text = self.e.text(audio, hinweis)
            self.m.hole_audio()
            taste = self.taste()          # während des Rechnens gedrückt: gilt für diese Frage
        if taste:
            self.verlauf.append({"wer": "du", "text": f"[Taste {taste}]"})
            return taste, ""
        if text:
            self.verlauf.append({"wer": "du", "text": text})
        return None, text

    def plaudere(self, kopf, einstieg_text_, einstieg=None):
        """Freies Gespräch: Claude entscheidet nach jeder Antwort, was es sagt."""
        self.beginn = time.monotonic()
        self.unterbrechbar = True
        gesagt, pcm, stille, fertig = einstieg_text_, einstieg, 0, None
        time.sleep(1.2)
        while True:
            taste = self.sage(gesagt, pcm)
            pcm = None
            unterbrochen = self.unterbrochen
            if taste:
                self.verlauf.append({"wer": "du", "text": f"[Taste {taste}]"})
                text = ""
            else:
                # Nach dem Abschied kurz warten, falls noch ein Einwand kommt.
                taste, text = self.verstehe(warte=2.5 if fertig else 10.0)
            if text and self.unterbrechbar and ist_echo(text, sprache.ohne_regie(gesagt)):
                self.unterbrechbar = False   # Lautsprecher-Echo: nicht mehr unterbrechen lassen
                self.verlauf.pop()
                continue
            if fertig and (not (taste or text) or ist_abschied(text)):
                return fertig
            stille = 0 if taste or text else stille + 1
            if stille >= 3:
                self.verabschiede("Ich höre dich leider nicht. Ich frage dich im Chat. Tschüss!")
                return {"status": "nicht_verstanden", "antwort": None, "bestaetigt": False}
            d = kopf.antworte(("[Du wurdest unterbrochen] " if unterbrochen and text else "")
                              + (f"[Taste {taste}]" if taste else text or "[Stille]"))
            gesagt, fertig = d["sage"], None
            if d.get("ende"):
                ja = d["status"] == "beantwortet"
                fertig = {"status": d["status"], "antwort": d.get("antwort"), "bestaetigt": ja}
                self.ergebnis = fertig
            else:
                self.ergebnis = None

    def bestaetige(self, inhalt):
        """True = ja, False = nein, None = unklar, Text = geänderte Antwort."""
        ansage = ("Drück 1 für ja oder 2 für nein, oder sag es mir. "
                  f"Ich habe verstanden: {inhalt.rstrip(' .!')}. Stimmt das?")
        for runde in range(3):
            taste, text = self.sage(ansage, neue_tasten=runde == 0), ""
            if not taste:
                taste, text = self.verstehe(warte=8.0)
            if taste in ("1", "2"):
                return taste == "1"
            if text and getattr(self.e, "sicherheit", 0) > -0.9:
                if (jn := ja_nein(text)) is not None:
                    return jn
                if len(text.split()) >= 3:
                    return text
            ansage = "Das war nicht eindeutig. Bitte drück 1 für ja oder 2 für nein."
        return None

    def fuehre(self, frage, kontext="", optionen=(), einstieg=None):
        menue = menue_text(optionen)
        einleitung = einstieg_text(frage, kontext, menue, bool(self.e))
        self.beginn = time.monotonic()
        time.sleep(1.2)           # Ton braucht nach dem Abheben einen Moment
        taste = self.sage(einleitung, einstieg)
        for versuch in range(4):
            text, neu = "", False
            if not taste:
                taste, text = self.verstehe(", ".join(optionen))
            if taste and taste.isdigit() and 1 <= int(taste) <= len(optionen):
                wahl = optionen[int(taste) - 1]
                self.verabschiede(f"Alles klar: {wahl}. Ich arbeite damit weiter. Tschüss!")
                return {"status": "beantwortet", "antwort": wahl, "bestaetigt": True}
            if text and will_nicht_jetzt(text):
                self.verabschiede("Kein Problem, dann bleibt das offen. Bis später!")
                return {"status": "offen", "antwort": text, "bestaetigt": False}
            nochmal = "Ich habe dich leider nicht verstanden."
            if text:
                for _ in range(3):
                    urteil = self.bestaetige(text)
                    if not isinstance(urteil, str):
                        break
                    if will_nicht_jetzt(urteil):
                        self.verabschiede("Kein Problem, dann bleibt das offen. Bis später!")
                        return {"status": "offen", "antwort": text, "bestaetigt": False}
                    text = f"{text.rstrip(' .!')}. Dann ergänzt: {urteil}"
                if urteil is True:
                    self.verabschiede("Danke, ich arbeite damit weiter. Tschüss!")
                    return {"status": "beantwortet", "antwort": text, "bestaetigt": True}
                nochmal, neu = "Okay, dann noch einmal.", True
            elif taste == "*":
                nochmal = ""
            if versuch < 3:
                taste = self.sage(f"{nochmal} {frage} {menue}".strip(), neue_tasten=neu)
        self.verabschiede("Das hat leider nicht geklappt. Ich frage dich im Chat. Tschüss!")
        return {"status": "nicht_verstanden", "antwort": None, "bestaetigt": False}


def ist_echo(gehoert, gesagt):
    a, b = _glatt(gehoert), _glatt(gesagt)
    if len(a.split()) < 3:
        return False
    gleich = sum(x.size for x in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks() if x.size >= 4)
    return gleich / len(a) > 0.75


def ist_abschied(t):
    return bool(re.fullmatch(r"((okay|ok|ja|gut|super|danke|dir|auch|bis|dann|später|bald|alles|klar|perfekt|tschüss?|tschau|ciao|mach|s) ?)+", _glatt(t)))


def menue_text(optionen):
    return " ".join(f"Drück {i} für {o}." for i, o in enumerate(optionen, 1))


def einstieg_text(frage, kontext, menue, mit_erkennung):
    t = "Hallo, hier ist Claude. Ich habe eine Frage zu deiner Arbeit. "
    if kontext:
        t += kontext.strip() + " "
    t += frage.strip() + " " + menue
    if mit_erkennung:
        t += " Oder sag mir einfach deine Antwort." if menue else ""
    return t.strip()


def rufe_an(frage, kontext="", optionen=(), hintergrund="", trotzdem=False, protokoll=lambda s: None, erkenner=None):
    cfg = lade_config()
    if lies_modus() == "zuhause" and not trotzdem:
        raise AnrufFehler("zuhause", "Du bist zu Hause, deshalb wird im Chat gefragt statt angerufen.")
    if ist_ruhezeit(cfg) and not trotzdem:
        raise AnrufFehler("ruhezeit", "Es ist Ruhezeit, deshalb rufe ich nicht an.")
    passwort = lade_passwort(cfg)
    sprache.meldung = protokoll
    sprache.waehle(cfg, DIENST)
    if len(optionen) > 9:
        raise AnrufFehler("fehler", "Höchstens 9 Optionen.")
    # Alles Langsame vor dem Klingeln vorbereiten.
    if erkenner is None:
        try:
            erkenner = sprache.Erkenner(cfg.get("modell", "small"))
        except sprache.SprachFehler as e:
            if not optionen:
                raise AnrufFehler("fehler", str(e))
            protokoll(f"{e} Es sind nur Tastenantworten möglich.")
    kopf = None
    begruessung = einstieg_text(frage, kontext, menue_text(optionen), bool(erkenner))
    if erkenner and cfg.get("gehirn", True):
        try:
            kopf = denker.Denker(frage, kontext, hintergrund, optionen, cfg.get("gehirn_modell", "sonnet"),
                                 cfg.get("art", "normal"), sprache.kann_regie())
            begruessung = kopf.einstieg()
        except (denker.DenkFehler, OSError) as e:
            protokoll(f"{e} Es geht mit dem einfachen Ablauf weiter.")
            if kopf:
                kopf.ende()
            kopf = None
    m = a = None
    beginn = None
    try:
        einstieg = sprache.sprich_zu_pcm(begruessung)
        m = Medien(tuple(cfg.get("stun", ["stun.l.google.com", 19302])) if cfg.get("stun", True) else None)
        a = Anruf(cfg, passwort, m, protokoll)
        g = Gespraech(a, m, erkenner)
        a.rufe(cfg.get("klingeldauer", 60))
        beginn = time.monotonic()
        if kopf:
            try:
                erg = g.plaudere(kopf, begruessung, einstieg)
            except denker.DenkFehler as e:
                protokoll(f"{e} Es geht mit dem einfachen Ablauf weiter.")
                g.unterbrechbar, g.ergebnis = False, None
                kopf.ende()
                kopf = None
                erg = g.fuehre(frage, kontext, optionen)
        else:
            erg = g.fuehre(frage, kontext, optionen, einstieg)
    except (Aufgelegt, AnrufFehler) as e:
        if beginn is None:
            raise
        erg = g.ergebnis or {"status": getattr(e, "status", "aufgelegt"), "antwort": None, "bestaetigt": False,
                             "hinweis": str(e)}
    finally:
        if a:
            a.auflegen()
        if m:
            m.ende()
        if kopf:
            kopf.ende()
    v = m.verlust()
    erg |= {"gehirn": bool(kopf), "stimme": sprache.benutzt(),
            "tonqualitaet": "HD" if m.codec == "opus" else "Telefon", "verlauf": g.verlauf, "dauer_sekunden": round(time.monotonic() - beginn),
            "paketverlust_prozent": None if v is None else round(v * 100, 1)}
    return erg


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Ruft dich an, stellt eine Frage und gibt die Antwort als JSON aus.")
    p.add_argument("--frage")
    p.add_argument("--kontext", default="")
    p.add_argument("--hintergrund", default="", help="Zusatzwissen für Rückfragen, wird nicht vorgelesen")
    p.add_argument("--option", action="append", default=[])
    p.add_argument("--datei", help="JSON-Datei mit frage, kontext, optionen (statt der Parameter)")
    p.add_argument("--trotzdem", action="store_true", help="auch zu Hause und in der Ruhezeit anrufen")
    p.add_argument("--modus", choices=["unterwegs", "zuhause", "status"], help="Anrufe erlauben, abschalten oder Stand anzeigen")
    p.add_argument("--protokoll", action="store_true", help="technische Meldungen anzeigen")
    x = p.parse_args()
    if x.modus:
        if x.modus != "status":
            setze_modus(x.modus)
        stand = {"modus": lies_modus(), "anrufe_erlaubt": lies_modus() == "unterwegs"}
        if x.modus == "status":
            try:
                lade_passwort(lade_config())
                stand["eingerichtet"] = True
            except Exception as e:
                stand |= {"eingerichtet": False, "hinweis": str(e)}
            stand |= {"version": VERSION, "claude_code_gefunden": bool(denker.finde_claude()), "hd_ton": OPUS,
                      "einstellungen": str(ORDNER / "config.json")}
        print(json.dumps(stand, ensure_ascii=False))
        return 0
    log = (lambda t: print(t, file=sys.stderr, flush=True)) if x.protokoll else (lambda t: None)
    try:
        if x.datei:
            d = json.loads(Path(x.datei).read_text(encoding="utf-8-sig"))
            x.frage, x.kontext, x.option = d["frage"], d.get("kontext", ""), d.get("optionen", [])
            x.hintergrund = d.get("hintergrund", "")
        if not x.frage:
            raise AnrufFehler("fehler", "--frage oder --datei fehlt.")
        erg = rufe_an(x.frage, x.kontext, x.option, x.hintergrund, x.trotzdem, log)
    except Exception as e:
        if not isinstance(e, (AnrufFehler, sprache.SprachFehler)):
            traceback.print_exc()
        text = str(e) if isinstance(e, (AnrufFehler, sprache.SprachFehler)) else f"{type(e).__name__}: {e}"
        erg = {"status": getattr(e, "status", "fehler"), "antwort": None, "bestaetigt": False, "hinweis": text}
    print(json.dumps(erg, ensure_ascii=False, indent=2))
    return 0 if erg["status"] == "beantwortet" else 1


if __name__ == "__main__":
    sys.exit(main())
