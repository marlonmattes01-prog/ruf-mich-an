"""Deutsche Sprachausgabe und Spracherkennung, beides lokal auf dem Computer."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import wave

import numpy as np

import elevenlabs_stimme as eleven
from medien import AUS_FRAME, AUS_RATE, RATE, umrechnen

PS = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$v = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq 'de' } | Select-Object -First 1
if (-not $v) { [Console]::Error.WriteLine('KEINE_DEUTSCHE_STIMME'); exit 3 }
$s.SelectVoice($v.VoiceInfo.Name)
$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(48000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
$s.SetOutputToWaveFile($env:ANRUF_WAV, $f)
$s.Speak([IO.File]::ReadAllText($env:ANRUF_TXT, [Text.Encoding]::UTF8))
$s.Dispose()
"""


class SprachFehler(Exception):
    pass


def lies_wav(pfad, rate=RATE):
    with wave.open(pfad) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16)
        x = x[::w.getnchannels()]
        return np.clip(umrechnen(x, w.getframerate(), rate), -32768, 32767).astype(np.int16)


def _verstaerkung(x):
    """Faktor auf die gewünschte Lautstärke; Sprechpausen zählen nicht mit."""
    block = AUS_RATE // 50
    laut = np.sqrt(np.mean(x[:len(x) // block * block].reshape(-1, block).astype(np.float64) ** 2, axis=1))
    laut = laut[laut > laut.max() * 0.1]
    return 3700 / np.sqrt(np.mean(laut ** 2))


def _begrenze(x):
    """Begrenzt laute Spitzen sanft, statt zu übersteuern."""
    knie = 20000.0
    viel = np.abs(x) > knie
    x[viel] = np.sign(x[viel]) * (knie + 11000 * np.tanh((np.abs(x[viel]) - knie) / 11000))
    return x


def veredle(x, rate):
    """Bringt jede Stimme auf 48 kHz, gleiche Lautstärke und saubere Ränder."""
    x = umrechnen(x, rate, AUS_RATE)
    if len(x) < AUS_RATE // 50 or not np.abs(x).max():
        return x.astype(np.int16)
    X = np.fft.rfft(x)
    f = np.arange(len(X)) * AUS_RATE / len(x)
    x = np.fft.irfft(X * np.clip((f - 50) / 40, 0, 1), len(x))      # Brummen und Plopplaute weg
    x = _begrenze(x * _verstaerkung(x))
    rand = AUS_RATE // 200
    x[:rand] *= np.linspace(0, 1, rand)
    x[-rand:] *= np.linspace(1, 0, rand)
    return x.astype(np.int16)


STIMME = "de/de_DE/thorsten/medium/de_DE-thorsten-medium.onnx"
_piper = None


def lade_stimme():
    """Lädt die natürliche deutsche Stimme (beim ersten Mal aus dem Internet)."""
    global _piper
    if _piper is None:
        from huggingface_hub import hf_hub_download
        from piper_tts import PiperVoice

        def datei(name):
            try:
                return hf_hub_download("rhasspy/piper-voices", name, local_files_only=True)
            except Exception:
                return hf_hub_download("rhasspy/piper-voices", name)
        konfig = datei(STIMME + ".json")
        _piper = PiperVoice.load(datei(STIMME), config_path=konfig)
    return _piper


STANDARD = "F3"
STIMMEN = ("F1", "F2", "F3", "F4", "F5", "thorsten")
_wahl = STANDARD
_super = None
_eleven = None            # (Schlüssel, Stimme, Modell), wenn ElevenLabs benutzt wird
meldung = lambda t: None  # bekommt Hinweise, wenn auf eine Ersatzstimme gewechselt wird


def waehle_stimme(name):
    global _wahl, _eleven
    _wahl, _eleven = name if name in STIMMEN else STANDARD, None


def waehle(cfg, dienst):
    """Stellt die Stimme aus den Einstellungen ein."""
    global _eleven
    waehle_stimme(cfg.get("stimme", STANDARD))
    e = cfg.get("elevenlabs") or {}
    if e.get("aktiv"):
        if schluessel := eleven.lade_schluessel(dienst):
            _eleven = schluessel, e.get("stimme") or eleven.STANDARD_STIMME[0], e.get("modell") or eleven.MODELL
        else:
            meldung("Kein ElevenLabs-Schlüssel gespeichert, es spricht die lokale Stimme.")


def benutzt():
    return "elevenlabs" if _eleven else "lokal"


def kann_regie():
    """Verstehen die Stimmen Regieanweisungen wie [laughs]?"""
    return bool(_eleven) and _eleven[2].startswith(("eleven_v3", "eleven_v4"))


def ohne_regie(text):
    return " ".join(re.sub(r"\[[^\]]*\]", " ", text).split())


def lade_supertonic():
    """Lädt die Frauenstimmen (beim ersten Mal aus dem Internet, etwa 400 MB)."""
    global _super
    if _super is None:
        from supertonic import TTS
        _super = TTS(auto_download=True)
    return _super


def sprich_zu_pcm(text):
    """Text -> Ton mit 48 kHz. Fällt eine Stimme aus, springt die nächste ein."""
    global _eleven
    if _eleven:
        try:
            x, rate = eleven.sprich(text if kann_regie() else ohne_regie(text), *_eleven)
            if len(x) > rate:
                _laut[_eleven[1:]] = _verstaerkung(umrechnen(x, rate, AUS_RATE))
            return veredle(x, rate)
        except eleven.ElevenFehler as e:
            meldung(f"{e} Es spricht die lokale Stimme.")
            _eleven = None        # für dieses Gespräch dabei bleiben
    text = ohne_regie(text)
    if _wahl != "thorsten":
        try:
            t = lade_supertonic()
            w, _ = t.synthesize(text, voice_style=t.get_voice_style(voice_name=_wahl), lang="de", speed=1.2)
            return veredle(np.asarray(w).reshape(-1) * 32767, t.sample_rate)
        except Exception as e:
            meldung(f"Die Stimme {_wahl} geht nicht ({e}), es spricht die Ersatzstimme.")
    with tempfile.TemporaryDirectory() as d:
        wav = os.path.join(d, "a.wav")
        try:
            stimme = lade_stimme()
            with wave.open(wav, "wb") as w:
                stimme.synthesize_wav(text, w)
            return veredle(lies_wav(wav, AUS_RATE), AUS_RATE)
        except Exception:
            return systemstimme_zu_pcm(text)   # Ersatz: eingebaute Stimme des Systems


_leitung = eleven.Leitung()
_laut = {}                # Stimme -> Verstärkung, aus der Begrüßung gemessen


def sprich_stuecke(text):
    """Wie sprich_zu_pcm, liefert den Ton aber schon stückweise, während er entsteht."""
    global _eleven
    wahl, begonnen = _eleven, False
    if wahl:
        try:
            rest = np.zeros(0)
            for x in _leitung.sprich(text if kann_regie() else ohne_regie(text), *wahl):
                rest = np.concatenate([rest, x])
                if not begonnen and len(rest) < AUS_RATE // 4:
                    continue      # kleiner Vorrat, damit nichts stockt
                if wahl[1:] not in _laut:
                    if not np.abs(rest).max():
                        continue
                    _laut[wahl[1:]] = min(6.0, _verstaerkung(rest))
                n = len(rest) // AUS_FRAME * AUS_FRAME
                yield _begrenze(rest[:n] * _laut[wahl[1:]]).astype(np.int16)
                rest, begonnen = rest[n:], True
            if len(rest):
                x = np.concatenate([rest, np.zeros(-len(rest) % AUS_FRAME)])
                yield _begrenze(x * _laut.get(wahl[1:], 1.0)).astype(np.int16)
            return
        except eleven.ElevenFehler as e:
            meldung(f"{e} Es spricht die lokale Stimme.")
            _eleven = None
            if begonnen:
                return            # der Anfang wurde schon gesprochen
    yield sprich_zu_pcm(text)


def waerme():
    if _eleven:
        threading.Thread(target=_leitung.waerme, daemon=True).start()


def systemstimme_zu_pcm(text):
    with tempfile.TemporaryDirectory() as d:
        wav, txt = os.path.join(d, "a.wav"), os.path.join(d, "a.txt")
        with open(txt, "w", encoding="utf-8") as f:
            f.write(text)
        if sys.platform == "win32":
            ps1 = os.path.join(d, "a.ps1")
            with open(ps1, "w", encoding="ascii") as f:
                f.write(PS)
            r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps1],
                               env={**os.environ, "ANRUF_WAV": wav, "ANRUF_TXT": txt},
                               capture_output=True, text=True, errors="replace", timeout=60,
                               creationflags=subprocess.CREATE_NO_WINDOW)
        elif sys.platform == "darwin":
            r = subprocess.run(["say", "-v", "Anna", "-f", txt, "-o", wav, "--data-format=LEI16@48000"],
                               capture_output=True, text=True, timeout=60)
        else:
            if not shutil.which("espeak-ng"):
                raise SprachFehler("espeak-ng ist nicht installiert.")
            r = subprocess.run(["espeak-ng", "-v", "de", "-s", "150", "-f", txt, "-w", wav],
                               capture_output=True, text=True, timeout=60)
        if "KEINE_DEUTSCHE_STIMME" in r.stderr:
            raise SprachFehler("In Windows fehlt eine deutsche Stimme. Einstellungen > Zeit und Sprache > "
                               "Sprachausgabe > Stimmen hinzufügen > Deutsch.")
        if r.returncode or not os.path.exists(wav):
            raise SprachFehler("Sprachausgabe fehlgeschlagen: " + r.stderr.strip()[-300:])
        return veredle(lies_wav(wav, AUS_RATE), AUS_RATE)


def _gesprochen(x):
    """Ungefähre Länge des Gesprochenen. Kurze Wörter wie "joa" brauchen den gründlichen Durchgang."""
    b = RATE // 50
    r = np.sqrt(np.mean(x[:len(x) // b * b].reshape(-1, b) ** 2, axis=1)) if len(x) >= b else np.zeros(1)
    laut = np.flatnonzero(r > 0.15 * r.max())
    return (laut[-1] - laut[0]) * b if len(laut) else 0


_fenster = None


def _kurzes_fenster(an):
    """Whisper rechnet sonst immer 30 Sekunden durch, auch bei einem kurzen Satz.

    faster-whisper hat dafür keine Einstellung. Fehlt die Stelle in einer neuen Version, geht es normal weiter.
    """
    global _fenster
    import faster_whisper.transcribe as ft
    _fenster = _fenster or getattr(ft, "pad_or_trim", None)
    if not _fenster:
        return False

    def kurz(feld, length=3000, *, axis=-1):
        return _fenster(feld, min(length, max(1500, feld.shape[axis] + 200)), axis=axis)
    ft.pad_or_trim = kurz if an else _fenster
    return True


SCHNELL = "csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"


class Erkenner:
    """modell: "schnell" (Parakeet, etwa siebenmal so schnell) oder ein Whisper-Modell wie "small"."""

    def __init__(self, modell="schnell"):
        self.sperre, self.schnell = threading.Lock(), None
        self.sicherheit = -9.0
        if modell == "schnell":
            try:
                self.schnell = self._lade_schnell()
                return
            except Exception as e:
                meldung(f"Die schnelle Spracherkennung geht nicht ({e}), es hört die gründliche zu.")
                modell = "small"
        try:
            from faster_whisper import WhisperModel
            try:
                self.m = WhisperModel(modell, device="cpu", compute_type="int8", cpu_threads=min(8, os.cpu_count() or 4), local_files_only=True)
            except Exception:
                self.m = WhisperModel(modell, device="cpu", compute_type="int8", cpu_threads=min(8, os.cpu_count() or 4))
        except Exception as e:
            raise SprachFehler(f"Spracherkennung nicht verfügbar: {e}")

    @staticmethod
    def _lade_schnell():
        import sherpa_onnx
        from huggingface_hub import hf_hub_download

        def datei(name):
            try:
                return hf_hub_download(SCHNELL, name, local_files_only=True)
            except Exception:
                return hf_hub_download(SCHNELL, name)
        return sherpa_onnx.OfflineRecognizer.from_transducer(
            **{t: datei(f"{t}.int8.onnx") for t in ("encoder", "decoder", "joiner")}, tokens=datei("tokens.txt"),
            num_threads=min(4, os.cpu_count() or 4), model_type="nemo_transducer")

    def text(self, pcm, hinweis=""):
        x = pcm.astype(np.float32) / 32768
        spitze = np.abs(x).max() if len(x) else 0
        if spitze > 0.005:
            x *= 0.8 / spitze
        with self.sperre:
            if self.schnell:
                s = self.schnell.create_stream()
                s.accept_waveform(RATE, x)
                self.schnell.decode_stream(s)
                text = s.result.text.strip()
                self.sicherheit = -0.1 if text else -9.0
                return text
            if 1.3 * RATE < _gesprochen(x) and len(x) < 12 * RATE and _kurzes_fenster(True):
                try:
                    text, sicher = self._erkenne(x, hinweis)
                finally:
                    _kurzes_fenster(False)
                if text and sicher > -0.5:
                    self.sicherheit = sicher
                    return text
            text, self.sicherheit = self._erkenne(x, hinweis)
            return text

    def _erkenne(self, x, hinweis):
        teile, _ = self.m.transcribe(x, language="de", beam_size=5, vad_filter=True, temperature=0.0,
                                     without_timestamps=True, max_new_tokens=200,
                                     condition_on_previous_text=False, initial_prompt=hinweis or None)
        teile = [t for t in teile if t.no_speech_prob < 0.8]
        return " ".join(t.text.strip() for t in teile).strip(), min((t.avg_logprob for t in teile), default=-9.0)
