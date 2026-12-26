"""Kleiner SIP-Client: baut über TLS genau einen ausgehenden Anruf auf."""
import hashlib
import os
import queue
import re
import socket
import ssl
import threading
import time

from medien import BITRATE, OPUS, lokale_ip

KURZ = {"v": "via", "f": "from", "t": "to", "i": "call-id", "m": "contact",
        "l": "content-length", "c": "content-type"}


class AnrufFehler(Exception):
    def __init__(self, status, text):
        super().__init__(text)
        self.status = status


class Nachricht:
    def __init__(self, start, kopf, inhalt):
        self.start, self.kopf, self.inhalt = start, kopf, inhalt
        self.code = int(start.split()[1]) if start.startswith("SIP/") else None
        self.methode = None if self.code else start.split()[0]

    def alle(self, name):
        return [w for n, w in self.kopf if n == name]

    def eins(self, name, sonst=""):
        return next(iter(self.alle(name)), sonst)

    @property
    def cseq(self):
        n, m = self.eins("cseq", "0 -").split()[:2]
        return int(n), m


def lies_nachricht(puffer):
    """Gibt (Nachricht oder None, Rest) zurück."""
    puffer = puffer.lstrip(b"\r\n")
    ende = puffer.find(b"\r\n\r\n")
    if ende < 0:
        return None, puffer
    zeilen = re.sub(r"\r\n[ \t]+", " ", puffer[:ende].decode("utf-8", "replace")).split("\r\n")
    kopf = []
    for z in zeilen[1:]:
        n, _, w = z.partition(":")
        n = n.strip().lower()
        kopf.append((KURZ.get(n, n), w.strip()))
    laenge = int(next((w for n, w in kopf if n == "content-length"), "0"))
    if len(puffer) < ende + 4 + laenge:
        return None, puffer
    inhalt = puffer[ende + 4:ende + 4 + laenge].decode("utf-8", "replace")
    return Nachricht(zeilen[0], kopf, inhalt), puffer[ende + 4 + laenge:]


def teile_liste(werte):
    """Trennt kommagetrennte Header (Record-Route) außerhalb von <...>."""
    return [t.strip() for w in werte for t in re.split(r",(?=\s*(?:\"[^\"]*\"\s*)?<)", w) if t.strip()]


def kontakt_uri(wert):
    k = re.search(r"<([^>]+)>", wert) or re.match(r"\s*([^;\s]+)", wert)
    return k and k.group(1)


def digest(wert, methode, uri, benutzer, passwort, cnonce=None):
    p = {k.lower(): (a or b) for k, a, b in
         re.findall(r'(\w+)\s*=\s*(?:"([^"]*)"|([^\s,]+))', wert.partition(" ")[2])}
    algo = p.get("algorithm", "MD5")
    h = {"MD5": hashlib.md5, "SHA-256": hashlib.sha256}.get(algo.upper())
    if h is None or not wert.lower().startswith("digest"):
        return None
    H = lambda s: h(s.encode()).hexdigest()
    ha1 = H(f"{benutzer}:{p.get('realm', '')}:{passwort}")
    ha2 = H(f"{methode}:{uri}")
    aus = (f'Digest username="{benutzer}", realm="{p.get("realm", "")}", nonce="{p["nonce"]}", '
           f'uri="{uri}", algorithm={algo}')
    if "auth" in [q.strip() for q in p.get("qop", "").split(",")]:
        cnonce = cnonce or os.urandom(8).hex()
        aus += (f', qop=auth, nc=00000001, cnonce="{cnonce}", '
                f'response="{H(":".join([ha1, p["nonce"], "00000001", cnonce, "auth", ha2]))}"')
    else:
        aus += f', response="{H(":".join([ha1, p["nonce"], ha2]))}"'
    if "opaque" in p:
        aus += f', opaque="{p["opaque"]}"'
    return aus


def lies_sdp(text):
    """Zerlegt SDP; liefert Liste der Medienblöcke."""
    sitzung_ip, bloecke = None, []
    for z in text.replace("\r", "").split("\n"):
        t, _, w = z.partition("=")
        if t == "m":
            art, port, profil, *pts = w.split()
            bloecke.append({"zeile": w, "art": art, "port": int(port.split("/")[0]), "profil": profil,
                            "pts": [int(x) for x in pts if x.isdigit()], "ip": sitzung_ip,
                            "crypto": [], "map": {}, "fmtp": {}})
        elif t == "c":
            ip = w.split()[-1].split("/")[0]
            if bloecke:
                bloecke[-1]["ip"] = ip
            else:
                sitzung_ip = ip
        elif t == "a" and bloecke:
            if w.startswith("crypto:"):
                tag, suite, key = w[7:].split()[:3]
                bloecke[-1]["crypto"].append((tag, suite, key.removeprefix("inline:").split("|")[0]))
            elif w.startswith("rtpmap:"):
                pt, name = w[7:].split(None, 1)
                bloecke[-1]["map"][int(pt)] = name.lower()
            elif w.startswith("fmtp:"):
                pt, _, werte = w[5:].partition(" ")
                bloecke[-1]["fmtp"][int(pt)] = werte
    return bloecke


SUITE = "AES_CM_128_HMAC_SHA1_80"


class Anruf:
    def __init__(self, cfg, passwort, medien, protokoll=lambda s: None):
        self.cfg, self.passwort, self.m, self.log = cfg, passwort, medien, protokoll
        self.beendet = threading.Event()
        self.eingang = queue.Queue()
        self.call_id = os.urandom(12).hex()
        self.von_tag = os.urandom(6).hex()
        self.cseq = 1
        self.an_kopf = f"<{cfg['ziel']}>"
        self.route, self.ziel_uri = [], cfg["ziel"]
        self.dialog = False
        self._sdp_v = 1
        self._sendelock = threading.Lock()
        self._ack = None
        self._zu = threading.Event()

    # -- Verbindung -------------------------------------------------------
    def verbinde(self):
        host, port = self.cfg["server"], self.cfg.get("port", 5061)
        try:
            roh = socket.create_connection((host, port), timeout=10)
            ktx = ssl.create_default_context(cafile=self.cfg.get("ca_datei"))
            if not self.cfg.get("ca_datei"):
                import certifi
                ktx.load_verify_locations(certifi.where())
            self.s = ktx.wrap_socket(roh, server_hostname=host)
        except OSError as e:
            raise AnrufFehler("keine_verbindung", f"Keine Verbindung zu {host}:{port}: {e}")
        self.s.settimeout(None)
        self.lokal = self.s.getsockname()
        threading.Thread(target=self._lese, daemon=True).start()
        threading.Thread(target=self._wachhalten, daemon=True).start()

    def _schreibe(self, text):
        with self._sendelock:
            self.s.sendall(text.encode())

    def _wachhalten(self):
        while not self._zu.wait(25):
            try:
                self._schreibe("\r\n\r\n")
            except OSError:
                return

    def _lese(self):
        puffer = b""
        try:
            while d := self.s.recv(65536):
                puffer += d
                while True:
                    n, puffer = lies_nachricht(puffer)
                    if n is None:
                        break
                    self.log("<< " + n.start)
                    if n.eins("call-id") != self.call_id:
                        if n.methode and n.methode != "ACK":
                            self._antworte(n, 200 if n.methode == "OPTIONS" else 481, "OK" if n.methode == "OPTIONS" else "Unknown")
                    elif n.methode:
                        self._anfrage(n)
                    elif self._ack and n.code >= 200 and n.cseq == self._ack[0]:
                        self._schreibe(self._ack[1])  # wiederholte 200: ACK wiederholen
                    else:
                        self.eingang.put(n)
        except (OSError, ValueError) as e:
            self.log(f"Verbindung beendet: {e}")
        self.beendet.set()
        self.eingang.put(None)

    # -- Nachrichten bauen --------------------------------------------------
    def _baue(self, methode, uri, cseq, branch, extra=(), inhalt="", route=(), an=None):
        ip, port = self.lokal[:2]
        z = [f"{methode} {uri} SIP/2.0",
             f"Via: SIP/2.0/TLS {ip}:{port};branch={branch};rport",
             "Max-Forwards: 70",
             f'From: "{self.cfg.get("anzeigename", "Claude")}" <{self.cfg["absender"]}>;tag={self.von_tag}',
             f"To: {an or self.an_kopf}",
             f"Call-ID: {self.call_id}",
             f"CSeq: {cseq} {methode}",
             f"Contact: <sip:{self.cfg['benutzer']}@{ip}:{port};transport=tls>",
             "Allow: INVITE, ACK, CANCEL, BYE, OPTIONS, UPDATE, INFO",
             "User-Agent: ClaudeAnruf/1.0"]
        z += [f"Route: {r}" for r in route] + list(extra)
        if inhalt:
            z.append("Content-Type: application/sdp")
        z.append(f"Content-Length: {len(inhalt.encode())}")
        self.log(">> " + z[0])
        return "\r\n".join(z) + "\r\n\r\n" + inhalt

    @staticmethod
    def _branch():
        return "z9hG4bK" + os.urandom(8).hex()

    def _antworte(self, n, code, text, inhalt=""):
        an = n.eins("to")
        if ";tag=" not in an:
            an += f";tag={self.von_tag}"
        z = [f"SIP/2.0 {code} {text}"] + [f"Via: {v}" for v in n.alle("via")]
        z += [f"Record-Route: {r}" for r in n.alle("record-route")]
        z += [f"From: {n.eins('from')}", f"To: {an}", f"Call-ID: {n.eins('call-id')}", f"CSeq: {n.eins('cseq')}",
              f"Contact: <sip:{self.cfg['benutzer']}@{self.lokal[0]}:{self.lokal[1]};transport=tls>"]
        if inhalt:
            z.append("Content-Type: application/sdp")
        z.append(f"Content-Length: {len(inhalt.encode())}")
        self.log(">> " + z[0])
        self._schreibe("\r\n".join(z) + "\r\n\r\n" + inhalt)

    # -- SDP ------------------------------------------------------------------
    def _sdp(self, angebot=None):
        ip, port = self.m.oeffentlich or (lokale_ip(self.cfg["server"]), self.m.port)
        kopf = ["v=0", f"o=claude 1 {self._sdp_v} IN IP4 {ip}", "s=Claude", f"c=IN IP4 {ip}", "t=0 0"]
        self._sdp_v += 1

        def audio(profil, tag, codecs, dtmf):
            namen = {"opus": "opus/48000/2", "pcma": "PCMA/8000", "pcmu": "PCMU/8000"}
            z = [f"m=audio {port} {profil} {' '.join(str(p) for p in [*codecs.values(), *dtmf])}",
                 f"a=crypto:{tag} {SUITE} inline:{self.m.schluessel_b64}"]
            for c, p in codecs.items():
                z.append(f"a=rtpmap:{p} {namen[c]}")
                if c == "opus":
                    z.append(f"a=fmtp:{p} minptime=10;useinbandfec=1;maxaveragebitrate={BITRATE}")
            for p, takt in dtmf.items():
                z += [f"a=rtpmap:{p} telephone-event/{takt}", f"a=fmtp:{p} 0-15"]
            return z + ["a=ptime:20", "a=sendrecv"]

        if angebot is None:
            codecs = ({"opus": 96} if OPUS else {}) | {"pcma": 8, "pcmu": 0}
            return "\r\n".join(kopf + audio("RTP/SAVP", 1, codecs, ({102: 48000} if OPUS else {}) | {101: 8000})) + "\r\n"
        zeilen, fertig = kopf, False
        for b in angebot:
            if b["art"] == "audio" and not fertig and (w := self._waehle(b)):
                zeilen += audio(b["profil"], w["tag"], {w["codec"]: w["pt"]}, w["dtmf"])
                fertig = True
            else:
                teile = b["zeile"].split()
                teile[1] = "0"
                zeilen.append("m=" + " ".join(teile))
        return "\r\n".join(zeilen) + "\r\n" if fertig else None

    @staticmethod
    def _waehle(b):
        crypto = next((c for c in b["crypto"] if c[1] == SUITE), None)
        name = lambda p: b["map"].get(p, {8: "pcma/8000", 0: "pcmu/8000"}.get(p, ""))
        codec = pt = None
        for c, anfang in (("opus", "opus/48000"), ("pcma", "pcma/8000"), ("pcmu", "pcmu/8000")):
            pt = next((p for p in b["pts"] if name(p).startswith(anfang)), None)
            if pt is not None and (c != "opus" or OPUS):
                codec = c
                break
        if not crypto or codec is None or not b["port"]:
            return None
        dtmf = {p: int(name(p).split("/")[1]) for p in b["pts"] if name(p).startswith("telephone-event/")}
        grenze = re.search(r"maxaveragebitrate=(\d+)", b["fmtp"].get(pt, ""))
        return {"tag": crypto[0], "key": crypto[2], "codec": codec, "pt": pt, "dtmf": dtmf, "ip": b["ip"], "port": b["port"],
                "bitrate": max(16000, min(BITRATE, int(grenze.group(1)))) if grenze else BITRATE}

    def _uebernimm(self, sdp):
        for b in lies_sdp(sdp):
            if b["art"] == "audio" and (w := self._waehle(b)):
                self.m.setze_gegenstelle(w["ip"], w["port"], w["key"], w["codec"], w["pt"], w["dtmf"], w["bitrate"])
                self.log(f"Tonqualität: {'HD (Opus)' if w['codec'] == 'opus' else 'Telefon (G.711)'}")
                return True
        return False

    # -- Anfragen der Gegenseite im laufenden Gespräch -----------------------
    def _anfrage(self, n):
        if n.methode == "ACK":
            if n.inhalt:
                self._uebernimm(n.inhalt)
        elif n.methode == "BYE":
            self._antworte(n, 200, "OK")
            self.beendet.set()
        elif n.methode in ("INVITE", "UPDATE") and self.dialog:
            if not n.inhalt:
                self._antworte(n, 200, "OK", self._sdp() if n.methode == "INVITE" else "")
                return
            antwort = self._sdp(lies_sdp(n.inhalt))
            if antwort is None:
                self._antworte(n, 488, "Not Acceptable Here")
                return
            self._uebernimm(n.inhalt)
            self._antworte(n, 200, "OK", antwort)
        elif n.methode in ("OPTIONS", "INFO", "NOTIFY", "MESSAGE"):
            self._antworte(n, 200, "OK")
        else:
            self._antworte(n, 501, "Not Implemented")

    # -- Anruf --------------------------------------------------------------
    def rufe(self, klingeldauer=60):
        try:
            self._rufe(klingeldauer)
        except OSError as e:
            raise AnrufFehler("keine_verbindung", f"Verbindung abgebrochen: {e}")

    def _rufe(self, klingeldauer):
        self.verbinde()
        extra, versuche, klingelt = [], 0, False
        inhalt = self._sdp()
        while True:
            branch = self._branch()
            self._schreibe(self._baue("INVITE", self.cfg["ziel"], self.cseq, branch, extra, inhalt))
            ende = time.monotonic() + (klingeldauer if klingelt or versuche else 32)
            abbruch = False
            while True:
                try:
                    n = self.eingang.get(timeout=max(0.1, ende - time.monotonic()))
                except queue.Empty:
                    if abbruch:
                        raise AnrufFehler("nicht_erreicht", "Keine Antwort auf den Abbruch.")
                    self._schreibe(self._baue("CANCEL", self.cfg["ziel"], self.cseq, branch))
                    abbruch, ende = True, time.monotonic() + 5
                    continue
                if n is None:
                    raise AnrufFehler("keine_verbindung", "Der Server hat die Verbindung getrennt.")
                if n.cseq != (self.cseq, "INVITE"):
                    continue
                if n.code < 200:
                    if n.code in (180, 183) and not klingelt:
                        klingelt = True
                        self.log("Es klingelt.")
                        if not abbruch:
                            ende = time.monotonic() + klingeldauer
                    continue
                break
            if n.code < 300:
                self._verbunden(n)
                if abbruch:
                    self.auflegen()
                    raise AnrufFehler("nicht_erreicht", "Zu spät abgenommen.")
                return
            self._schreibe(self._baue("ACK", self.cfg["ziel"], self.cseq, branch, an=n.eins("to")))
            if n.code in (401, 407) and versuche == 0:
                versuche, name = 1, "www-authenticate" if n.code == 401 else "proxy-authenticate"
                werte = sorted(n.alle(name), key=lambda w: "sha-256" not in w.lower())
                kopf = next(filter(None, (digest(w, "INVITE", self.cfg["ziel"], self.cfg["benutzer"],
                                                 self.passwort) for w in werte)), None)
                if kopf:
                    extra = [("Authorization: " if n.code == 401 else "Proxy-Authorization: ") + kopf]
                    self.cseq += 1
                    continue
            if abbruch and n.code == 487:
                raise AnrufFehler("nicht_erreicht", "Niemand hat abgenommen.")
            grund = n.start.split(None, 1)[1]
            status = {401: "anmeldung_falsch", 403: "anmeldung_falsch", 407: "anmeldung_falsch",
                      404: "app_nicht_angemeldet", 480: "nicht_erreicht", 408: "nicht_erreicht", 487: "nicht_erreicht",
                      486: "abgelehnt", 600: "abgelehnt", 603: "abgelehnt"}.get(n.code, "fehler")
            raise AnrufFehler(status, f"Anruf nicht zustande gekommen: {grund}")

    def _verbunden(self, n):
        self.an_kopf = n.eins("to")
        self.route = teile_liste(n.alle("record-route"))[::-1]
        self.ziel_uri = kontakt_uri(n.eins("contact")) or self.ziel_uri
        ack = self._baue("ACK", self.ziel_uri, self.cseq, self._branch(), route=self.route)
        self._schreibe(ack)
        self._ack, self.dialog = (n.cseq, ack), True
        if not self._uebernimm(n.inhalt):
            self.auflegen()
            raise AnrufFehler("fehler", "Die App hat kein passendes verschlüsseltes Audio angeboten.")
        self.m.start()

    def auflegen(self):
        if self.dialog and not self.beendet.is_set():
            self.cseq += 1
            try:
                self._schreibe(self._baue("BYE", self.ziel_uri, self.cseq, self._branch(), route=self.route))
                time.sleep(0.5)
            except OSError:
                pass
        self.dialog = False
        self.schliesse()

    def schliesse(self):
        self._zu.set()
        self.beendet.set()
        try:
            self.s.shutdown(socket.SHUT_RDWR)
        except (OSError, AttributeError):
            pass
