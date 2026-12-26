"""Deutsche Sprachausgabe und Spracherkennung, beides lokal auf dem PC."""
import os
import shutil
import subprocess
import sys
import tempfile
import wave

import numpy as np

from medien import RATE

PS = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$v = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq 'de' } | Select-Object -First 1
if (-not $v) { [Console]::Error.WriteLine('KEINE_DEUTSCHE_STIMME'); exit 3 }
$s.SelectVoice($v.VoiceInfo.Name)
$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(8000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
$s.SetOutputToWaveFile($env:ANRUF_WAV, $f)
$s.Speak([IO.File]::ReadAllText($env:ANRUF_TXT, [Text.Encoding]::UTF8))
$s.Dispose()
"""


class SprachFehler(Exception):
    pass


def lies_wav(pfad):
    with wave.open(pfad) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16)
        if w.getnchannels() > 1:
            x = x[::w.getnchannels()]
        r = w.getframerate()
    if r != RATE:
        # Einfacher Tiefpass gegen Verzerrungen, dann umrechnen.
        k = max(1, round(r / RATE))
        x = np.convolve(x.astype(float), np.ones(k) / k, "same")
        x = np.interp(np.arange(0, len(x), r / RATE), np.arange(len(x)), x)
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


def sprich_zu_pcm(text):
    try:
        stimme = lade_stimme()
        with tempfile.TemporaryDirectory() as d:
            wav = os.path.join(d, "a.wav")
            with wave.open(wav, "wb") as w:
                stimme.synthesize_wav(text, w)
            return lies_wav(wav)
    except Exception:
        return systemstimme_zu_pcm(text)   # Ersatz: eingebaute Stimme des Systems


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
            r = subprocess.run(["say", "-v", "Anna", "-f", txt, "-o", wav, "--data-format=LEI16@8000"],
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
        return lies_wav(wav)


class Erkenner:
    def __init__(self, modell="small"):
        try:
            from faster_whisper import WhisperModel
            try:
                self.m = WhisperModel(modell, device="cpu", compute_type="int8", cpu_threads=min(8, os.cpu_count() or 4), local_files_only=True)
            except Exception:
                self.m = WhisperModel(modell, device="cpu", compute_type="int8", cpu_threads=min(8, os.cpu_count() or 4))
        except Exception as e:
            raise SprachFehler(f"Spracherkennung nicht verfügbar: {e}")

    def text(self, pcm, hinweis=""):
        x = pcm.astype(np.float32) / 32768
        x = np.interp(np.arange(0, len(x), RATE / 16000), np.arange(len(x)), x).astype(np.float32)
        spitze = np.abs(x).max() if len(x) else 0
        if spitze > 0.005:
            x *= 0.8 / spitze
        self.sicherheit = -9.0
        teile, _ = self.m.transcribe(x, language="de", beam_size=5, vad_filter=True,
                                     condition_on_previous_text=False, initial_prompt=hinweis or None)
        teile = [t for t in teile if t.no_speech_prob < 0.8]
        if teile:
            self.sicherheit = min(t.avg_logprob for t in teile)
        return " ".join(t.text.strip() for t in teile).strip()
