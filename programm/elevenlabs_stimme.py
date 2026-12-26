"""Stimmen von ElevenLabs (freiwillig, mit eigenem Konto und API-Schlüssel)."""
import json
import os
import re
import ssl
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


def sprich(text, schluessel, stimme, modell=MODELL):
    """Gibt (Ton, Abtastrate) zurück."""
    daten = {"text": text, "model_id": modell}
    if "multilingual_v2" not in modell:
        daten["language_code"] = "de"
    for i, (fmt, rate) in enumerate(FORMATE):
        try:
            roh = _hole(schluessel, f"/v1/text-to-speech/{urllib.parse.quote(stimme)}?output_format={fmt}", daten)
            return np.frombuffer(roh[:len(roh) // 2 * 2], "<i2"), rate
        except ElevenFehler as e:
            if i or e.art != "fehler":
                raise
