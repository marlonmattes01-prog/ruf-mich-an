"""Stimmen von ElevenLabs (freiwillig, mit eigenem Konto und API-Schlüssel)."""
import base64
import http.client
import json
import os
import re
import ssl
import threading
import urllib.error
import urllib.parse
import urllib.request

import certifi
import numpy as np

URL = "https://api.elevenlabs.io"
SCHLUESSEL_SEITE = "https://elevenlabs.io/app/developers/api-keys"
STANDARD_STIMME = ("EXAVITQu4vr4xnSDxMaL", "Sarah")
MODELL = "eleven_v4_turbo"
MODELLE = {
    "eleven_v4_turbo": "ausdrucksstark und schnell (empfohlen)",
    "eleven_flash_v2_5": "am schnellsten, etwas schlichter",
    "eleven_v4": "beste Qualität, längere Denkpausen, etwa doppelte Kosten",
}
FORMATE = (("pcm_48000", 48000), ("pcm_24000", 24000))   # das zweite, falls der Tarif das erste nicht erlaubt


class ElevenFehler(Exception):
    def __init__(self, art, text):
        super().__init__(text)
        self.art = art      # schluessel, recht, guthaben, stimme, netz, fehler


def lade_schluessel(dienst):
    if s := os.environ.get("ELEVENLABS_API_KEY"):
        return s
    import keyring
    return keyring.get_password(dienst, "elevenlabs")


def _fehler(code, roh):
    try:
        d = json.loads(roh)["detail"]
        d = d if isinstance(d, dict) else {"message": str(d)}
    except (ValueError, KeyError, TypeError):
        d = {}
    marke, text = f"{d.get('status', '')} {d.get('code', '')}", str(d.get("message", ""))[:200]
    if "missing_permissions" in marke:
        r = re.search(r"permission (\w+)", text)
        name = {"voices_read": "Voices (Read)", "user_read": "User (Read)",
                "text_to_speech": "Text to Speech"}.get(r and r.group(1), r and r.group(1) or "?")
        return ElevenFehler("recht", f"Dem Schlüssel fehlt das Recht „{name}“.")
    if "quota" in marke or "credit" in marke or code == 402 and "voice" not in text.lower():
        return ElevenFehler("guthaben", "Das ElevenLabs-Guthaben oder das Limit des Schlüssels reicht nicht.")
    if "invalid_api_key" in marke:
        return ElevenFehler("schluessel", "ElevenLabs kennt diesen Schlüssel nicht.")
    if "voice" in marke or "voice" in text.lower():
        return ElevenFehler("stimme", f"Diese Stimme geht mit deinem Konto nicht: {text or code}")
    return ElevenFehler("fehler", f"ElevenLabs meldet {code}: {text or 'unbekannter Fehler'}")


def _hole(schluessel, pfad, daten=None, frist=8):
    a = urllib.request.Request(URL + pfad, data=None if daten is None else json.dumps(daten).encode(),
                               headers={"xi-api-key": schluessel, "Content-Type": "application/json"})
    ktx = ssl.create_default_context()
    ktx.load_verify_locations(certifi.where())
    try:
        with urllib.request.urlopen(a, timeout=frist, context=ktx) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise _fehler(e.code, e.read()) from None
    except (OSError, ValueError) as e:
        raise ElevenFehler("netz", f"ElevenLabs ist nicht erreichbar: {e}") from None


def stimmen(schluessel):
    """Alle Stimmen des Kontos: [{id, name, info, vorschau}], deutsche und weibliche zuerst."""
    aus, seite = [], ""
    for _ in range(5):
        d = json.loads(_hole(schluessel, "/v2/voices?page_size=100" + (seite and "&next_page_token=" + urllib.parse.quote(seite))))
        for v in d["voices"]:
            l = v.get("labels") or {}
            sprachen = {l.get("language")} | {x.get("language") for x in v.get("verified_languages") or []}
            aus.append({"id": v["voice_id"], "name": v.get("name") or v["voice_id"],
                        "deutsch": "de" in sprachen, "weiblich": l.get("gender") == "female",
                        "info": ", ".join(x for x in ({"female": "weiblich", "male": "männlich"}.get(l.get("gender"), ""),
                                                      "Deutsch" if "de" in sprachen else "", l.get("descriptive") or "") if x)})
        seite = d.get("next_page_token") if d.get("has_more") else None
        if not seite:
            break
    return sorted({v["id"]: v for v in aus}.values(), key=lambda v: (not v["deutsch"], not v["weiblich"], v["name"].lower()))


def guthaben(schluessel):
    d = json.loads(_hole(schluessel, "/v1/user/subscription"))
    return d["character_limit"] - d["character_count"], d["character_limit"]


def stimmen_id(eingabe):
    """Nimmt eine Voice-ID oder einen Link mit voiceId=... an."""
    m = re.search(r"voiceId=([A-Za-z0-9]{20})", eingabe) or re.fullmatch(r"([A-Za-z0-9]{20})", eingabe.strip())
    return m and m.group(1)


def _auftrag(text, modell):
    daten = {"text": text, "model_id": modell}
    if "multilingual_v2" not in modell:
        daten["language_code"] = "de"
    return daten


class Leitung:
    """Eine offene Verbindung für das ganze Gespräch. Der Ton kommt schon, während er noch erzeugt wird."""

    def __init__(self):
        self.c, self.sperre = None, threading.Lock()

    def _verbinde(self):
        ktx = ssl.create_default_context()
        ktx.load_verify_locations(certifi.where())
        host = urllib.parse.urlparse(URL).hostname
        umweg = urllib.request.getproxies().get("https")
        if not umweg or urllib.request.proxy_bypass(host):
            c = http.client.HTTPSConnection(host, timeout=8, context=ktx)
        else:
            u = urllib.parse.urlparse(umweg)
            c = http.client.HTTPSConnection(u.hostname, u.port or 8080, timeout=8, context=ktx)
            wer = f"{urllib.parse.unquote(u.username)}:{urllib.parse.unquote(u.password or '')}" if u.username else ""
            c.set_tunnel(host, 443, {"Proxy-Authorization": "Basic " + base64.b64encode(wer.encode()).decode()} if wer else {})
        c.connect()
        return c

    def _zu(self):
        if self.c:
            self.c.close()
        self.c = None

    def waerme(self):
        """Baut die Verbindung schon auf, bevor sie gebraucht wird."""
        with self.sperre:
            try:
                self.c = self.c or self._verbinde()
            except (OSError, http.client.HTTPException):
                self._zu()

    def sprich(self, text, schluessel, stimme, modell=MODELL):
        """Liefert den Ton (48 kHz) stückweise."""
        pfad = f"/v1/text-to-speech/{urllib.parse.quote(stimme)}/stream?output_format=pcm_48000"
        with self.sperre:
            fertig = False
            try:
                for versuch in range(2):
                    alt = self.c is not None
                    try:
                        self.c = self.c or self._verbinde()
                        self.c.request("POST", pfad, json.dumps(_auftrag(text, modell)),
                                       {"xi-api-key": schluessel, "Content-Type": "application/json"})
                        r = self.c.getresponse()
                        break
                    except (OSError, http.client.HTTPException):
                        self._zu()
                        if versuch or not alt:     # nur eine eingeschlafene Verbindung neu aufbauen
                            raise
                if r.status != 200:
                    raise _fehler(r.status, r.read())
                rest = b""
                while roh := r.read1(16384):
                    roh = rest + roh
                    n = len(roh) // 2 * 2
                    rest = roh[n:]
                    if n:
                        yield np.frombuffer(roh[:n], "<i2")
                fertig = not r.will_close
            except (OSError, ValueError, http.client.HTTPException) as e:
                raise ElevenFehler("netz", f"ElevenLabs ist nicht erreichbar: {e}") from None
            finally:
                if not fertig:
                    self._zu()


def sprich(text, schluessel, stimme, modell=MODELL):
    """Gibt (Ton, Abtastrate) zurück."""
    daten = _auftrag(text, modell)
    for i, (fmt, rate) in enumerate(FORMATE):
        try:
            roh = _hole(schluessel, f"/v1/text-to-speech/{urllib.parse.quote(stimme)}?output_format={fmt}", daten)
            return np.frombuffer(roh[:len(roh) // 2 * 2], "<i2"), rate
        except ElevenFehler as e:
            if i or e.art != "fehler":
                raise
