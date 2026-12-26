"""Startet eine echte Asterisk-Telefonanlage mit TLS, Digest-Anmeldung und SRTP-Pflicht."""
import shutil
import subprocess
import time
import wave
from pathlib import Path

from huggingface_hub import hf_hub_download
from piper_tts import PiperVoice, SynthesisConfig


def sh(*a):
    subprocess.run(a, check=True, capture_output=True)


def starte(d: Path):
    for u in ("etc", "var", "run", "log", "spool", "sounds", "rec"):
        (d / u).mkdir(parents=True, exist_ok=True)
    sh("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=localhost",
       "-addext", "subjectAltName=DNS:localhost", "-keyout", str(d / "k.pem"), "-out", str(d / "c.pem"))
    # Eine andere Stimme als die von Claude spielt die angerufene Person.
    basis = "de/de_DE/kerstin/low/de_DE-kerstin-low.onnx"
    person = PiperVoice.load(hf_hub_download("rhasspy/piper-voices", basis),
                             config_path=hf_hub_download("rhasspy/piper-voices", basis + ".json"))
    for name, text in {"gruen": "Ich möchte grün, aber mit weißer Schrift.", "ja": "Ja, das stimmt.",
                       "nein": "Nein, das ist falsch.", "zeit": "Ich habe jetzt keine Zeit.", "rat": "Welchen Knopf meinst du, und was würdest du nehmen?",
                       "rein": "Warte mal kurz, eine Frage: Was würdest du denn nehmen? Das weiß ich nicht."}.items():
        with wave.open(str(d / "t.wav"), "wb") as w:
            person.synthesize_wav(text, w, syn_config=SynthesisConfig(noise_scale=0.0, noise_w_scale=0.0))   # immer gleich
        sh("ffmpeg", "-y", "-i", str(d / "t.wav"), "-ar", "8000", "-ac", "1", str(d / "sounds" / f"{name}.wav"))
    e = d / "etc"
    mod = next(p for p in Path("/usr/lib").glob("*/asterisk/modules"))
    (e / "asterisk.conf").write_text(f"""[directories]
astetcdir => {e}
astmoddir => {mod}
astvarlibdir => {d}/var
astdbdir => {d}/var
astkeydir => {d}/var
astdatadir => /usr/share/asterisk
astagidir => {d}/var
astspooldir => {d}/spool
astrundir => {d}/run
astlogdir => {d}/log
""")
    (e / "modules.conf").write_text("[modules]\nautoload=yes\nnoload=chan_sip.so\n")
    (e / "logger.conf").write_text("[logfiles]\nvoll => notice,warning,error,verbose(4)\n")
    (e / "rtp.conf").write_text("[general]\nrtpstart=21000\nrtpend=21100\n")
    (e / "pjsip.conf").write_text(f"""[tls]
type=transport
protocol=tls
bind=127.0.0.1:15061
cert_file={d}/c.pem
priv_key_file={d}/k.pem
method=tlsv1_2
[testkonto]
type=endpoint
context=test
disallow=all
allow=alaw,ulaw
auth=testkonto
aors=testkonto
media_encryption=sdes
direct_media=no
rtp_symmetric=yes
force_rport=yes
rewrite_contact=yes
[testkonto]
type=auth
auth_type=userpass
username=testkonto
password=geheim
[testkonto]
type=aor
max_contacts=1
""")
    def ext(n, *schritte):
        return "\n".join(f"exten => {n},{i},{s}" for i, s in enumerate(schritte, 1)) + "\n"
    rec = f"MixMonitor({d}/rec/${{EXTEN}}.wav,r({d}/rec/${{EXTEN}}-pc.wav))"
    ton = f"{d}/sounds/"
    (e / "extensions.conf").write_text("[test]\n"
        + ext("taste", "Ringing()", "Wait(1)", "Answer()", rec, "Wait(9)", "SendDTMF(2)", "Wait(15)", "Hangup()")
        + ext("sprich", "Ringing()", "Wait(1)", "Answer()", rec, "Wait(14)", f"Playback({ton}gruen)", "Wait(18)", f"Playback({ton}ja)", "Wait(15)", "Hangup()")
        + ext("plauder", "Answer()", rec, "Wait(10)", f"Playback({ton}rat)", "Wait(18)", f"Playback({ton}ja)", "Wait(20)", "Hangup()")
        + ext("rein", "Answer()", rec, "Wait(3)", f"Playback({ton}rein)", "Wait(18)", f"Playback({ton}ja)", "Wait(20)", "Hangup()")
        + ext("legtauf", "Answer()", "Wait(4)", "Hangup()")
        + ext("besetzt", "Hangup(17)")
        + ext("niemand", "Ringing()", "Wait(60)")
        + ext("stumm", "Answer()", "Wait(80)", "Hangup()"))
    p = subprocess.Popen(["asterisk", "-f", "-C", str(e / "asterisk.conf")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        r = subprocess.run(["asterisk", "-C", str(e / "asterisk.conf"), "-rx", "core waitfullybooted"], capture_output=True, text=True)
        if "fully booted" in r.stdout:
            return p
        time.sleep(0.5)
    p.terminate()
    raise RuntimeError("Asterisk startet nicht: " + (d / "log/voll").read_text()[-2000:])
