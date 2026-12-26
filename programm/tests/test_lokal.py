"""Ein ganzer Anruf ohne Telefonanlage: läuft auch auf Mac und Windows.

Ein kleines "Handy" nimmt über TLS ab, prüft die Anmeldung, spricht verschlüsselt
und antwortet mit einer anderen Stimme als Claude.
"""
import datetime
import ipaddress
import difflib
import json
import re
import socket
import ssl
import sys
import threading
import time
import uuid
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import anruf
import einrichten  # noqa: F401  (muss auf jedem System ladbar sein)
import medien
import sip
import sprache


def zertifikat(d):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    k = ec.generate_private_key(ec.SECP256R1())
    n = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")])
    jetzt = datetime.datetime.now(datetime.timezone.utc)
    c = (x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(k.public_key())
         .serial_number(1).not_valid_before(jetzt - datetime.timedelta(days=1))
         .not_valid_after(jetzt + datetime.timedelta(days=2))
         .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"),
                                                     x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
         .add_extension(x509.BasicConstraints(True, None), True)
         .sign(k, hashes.SHA256()))
    (d / "c.pem").write_bytes(c.public_bytes(serialization.Encoding.PEM))
    (d / "k.pem").write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                              serialization.NoEncryption()))


def person(text):
    """Eine andere Stimme als die von Claude."""
    t = sprache.lade_supertonic()
    w, _ = t.synthesize(text, voice_style=t.get_voice_style(voice_name="M1"), lang="de")
    return sprache.veredle(np.asarray(w).reshape(-1) * 32767, t.sample_rate)


class Handy:
    def __init__(self, d, saetze, codec="opus"):
        self.codec, self.pt = codec, 96 if codec == "opus" else 8
        self.saetze, self.gehoert, self.fehler = saetze, [], None
        self.k = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.k.load_cert_chain(d / "c.pem", d / "k.pem")
        self.l = socket.create_server(("127.0.0.1", 0))
        self.port = self.l.getsockname()[1]
        threading.Thread(target=self._lauf, daemon=True).start()

    def _lauf(self):
        try:
            self.l.settimeout(60)
            s = self.k.wrap_socket(self.l.accept()[0], server_side=True)
            puffer, m = b"", None
            while d := s.recv(65536):
                puffer += d
                while True:
                    n, puffer = sip.lies_nachricht(puffer)
                    if n is None:
                        break
                    if n.methode == "INVITE":
                        auth = n.eins("proxy-authorization")
                        if not auth:
                            self._sende(s, n, "407 Proxy Authentication Required",
                                        ['Proxy-Authenticate: Digest realm="t", nonce="abc", algorithm=SHA-256, qop="auth"'])
                            continue
                        cn = re.search(r'cnonce="(\w+)"', auth).group(1)
                        soll = sip.digest('Digest realm="t", nonce="abc", algorithm=SHA-256, qop="auth"', "INVITE",
                                          n.start.split()[1], "testkonto", "geheim", cn)
                        assert auth == soll, "Anmeldung falsch"
                        b = sip.lies_sdp(n.inhalt)[0]
                        m = medien.Medien()
                        m.setze_gegenstelle("127.0.0.1", b["port"], b["crypto"][0][2], self.codec, self.pt, {101})
                        self._sende(s, n, "180 Ringing")
                        sdp = "\r\n".join(["v=0", "o=h 1 1 IN IP4 127.0.0.1", "s=-", "c=IN IP4 127.0.0.1", "t=0 0",
                                           f"m=audio {m.port} RTP/SAVP {self.pt} 101",
                                           f"a=crypto:1 {sip.SUITE} inline:{m.schluessel_b64}",
                                           f"a=rtpmap:{self.pt} {'opus/48000/2' if self.codec == 'opus' else 'PCMA/8000'}", "a=rtpmap:101 telephone-event/8000", ""])
                        self._sende(s, n, "200 OK", ["Contact: <sip:handy@127.0.0.1;transport=tls>",
                                                     "Content-Type: application/sdp"], sdp)
                        m.start()
                        threading.Thread(target=self._rede, args=(m,), daemon=True).start()
                    elif n.methode == "BYE":
                        self._sende(s, n, "200 OK")
                        m.ende()
                        return
        except Exception as e:
            self.fehler = e

    @staticmethod
    def _sende(s, n, status, extra=(), inhalt=""):
        z = [f"SIP/2.0 {status}"] + [f"Via: {v}" for v in n.alle("via")]
        z += [f"From: {n.eins('from')}", f"To: {n.eins('to')};tag=h", f"Call-ID: {n.eins('call-id')}",
              f"CSeq: {n.eins('cseq')}", *extra, f"Content-Length: {len(inhalt.encode())}"]
        s.sendall(("\r\n".join(z) + "\r\n\r\n" + inhalt).encode())

    def _rede(self, m):
        """Hört zu, bis Claude 1,2 s schweigt, und sagt dann den nächsten Satz."""
        for satz in self.saetze:
            teile, zuletzt = [], None
            while not m.stopp.is_set():
                time.sleep(0.05)
                x = m.hole_audio()
                teile.append(x)
                if len(x) and np.abs(x).max() > 500:
                    zuletzt = time.monotonic()
                if zuletzt and time.monotonic() - zuletzt > 1.2:
                    break
            self.gehoert.append(np.concatenate(teile))
            m.spreche(satz)


@pytest.fixture(scope="module")
def erkenner():
    return sprache.Erkenner()


@pytest.mark.parametrize("codec", ["opus", "pcma"])
def test_ganzer_anruf(tmp_path, monkeypatch, erkenner, codec):
    zertifikat(tmp_path)
    h = Handy(tmp_path, [person("Ich möchte bitte den grünen Knopf."), person("Ja, das stimmt.")], codec)
    monkeypatch.setattr(anruf, "ORDNER", tmp_path)
    monkeypatch.setenv("CLAUDE_ANRUF_PASSWORT", "geheim")
    (tmp_path / "config.json").write_text(json.dumps({
        "server": "localhost", "port": h.port, "benutzer": "testkonto", "absender": "sip:testkonto@localhost",
        "ziel": "sip:handy@localhost", "ca_datei": str(tmp_path / "c.pem"), "stun": False, "gehirn": False}))
    log = []
    erg = anruf.rufe_an("Soll der Knopf blau oder grün werden?", "", ["blau", "grün"], trotzdem=True,
                        protokoll=log.append, erkenner=erkenner)
    assert h.fehler is None, log
    assert erg["status"] == "beantwortet" and "grün" in erg["antwort"].lower(), (erg, log)
    gehoert = " ".join(re.findall(r"\w+", erkenner.text(h.gehoert[0]).lower()))
    gesagt = " ".join(re.findall(r"\w+", erg["verlauf"][0]["text"].lower()))
    assert difflib.SequenceMatcher(None, gehoert, gesagt, autojunk=False).ratio() > 0.9, (gehoert, gesagt)
    assert erg["paketverlust_prozent"] < 5
    assert erg["tonqualitaet"] == ("HD" if codec == "opus" else "Telefon")


@pytest.mark.skipif(sys.platform not in ("darwin", "win32"), reason="nur Mac und Windows")
def test_passwortspeicher():
    import keyring
    name = "test-" + uuid.uuid4().hex
    keyring.set_password(anruf.DIENST, name, "gehéim 1")
    try:
        assert anruf.lade_passwort({"absender": name}) == "gehéim 1"
    finally:
        keyring.delete_password(anruf.DIENST, name)


@pytest.mark.skipif(sys.platform != "darwin", reason="nur Mac")
def test_mac_ersatzstimme(erkenner):
    assert "grün" in erkenner.text(sprache.systemstimme_zu_pcm("Der Knopf wird grün.")).lower()


@pytest.mark.skipif(sys.platform != "darwin", reason="nur Mac")
def test_mac_findet_claude_der_app(tmp_path, monkeypatch):
    import denker
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.delenv("CLAUDE_CODE_EXECPATH", raising=False)
    p = tmp_path / "Library/Application Support/Claude/claude-code/2.1.0/claude.app/Contents/MacOS/claude"
    p.parent.mkdir(parents=True)
    p.write_text("")
    assert denker.finde_claude() == str(p)
