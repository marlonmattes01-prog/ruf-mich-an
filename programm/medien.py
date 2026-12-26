"""Sprachübertragung: verschlüsseltes RTP (SRTP) mit G.711-Audio und Tastentönen."""
import base64
import os
import queue
import socket
import struct
import threading
import time

import numpy as np
import pylibsrtp

RATE = 8000
FRAME = 160  # 20 ms


def _alaw_dekodiertabelle():
    a = np.arange(256, dtype=np.int32) ^ 0x55
    exp, wert = (a & 0x70) >> 4, (a & 0x0F) << 4
    lin = np.where(exp == 0, wert + 8, (wert + 0x108) << np.maximum(exp - 1, 0))
    return np.where(a & 0x80, lin, -lin).astype(np.int16)


def _ulaw_dekodiertabelle():
    u = ~np.arange(256, dtype=np.int32) & 0xFF
    lin = ((((u & 0x0F) << 3) + 0x84) << ((u & 0x70) >> 4)) - 0x84
    return np.where(u & 0x80, -lin, lin).astype(np.int16)


def _kodiertabelle(dek):
    """Für jeden 16-Bit-Wert das Codewort mit dem nächstliegenden Ausgabewert."""
    ordnung = np.argsort(dek.astype(np.int32), kind="stable")
    werte = dek.astype(np.int32)[ordnung]
    x = np.arange(-32768, 32768)
    r = np.clip(np.searchsorted(werte, x), 1, 255)
    links = (x - werte[r - 1]) <= (werte[r] - x)
    return ordnung[np.where(links, r - 1, r)].astype(np.uint8)


DEKODIER = {8: _alaw_dekodiertabelle(), 0: _ulaw_dekodiertabelle()}
KODIER = {pt: _kodiertabelle(t) for pt, t in DEKODIER.items()}


def kodiere(pcm, pt):
    return KODIER[pt][pcm.astype(np.int32) + 32768].tobytes()


def dekodiere(daten, pt):
    return DEKODIER[pt][np.frombuffer(daten, dtype=np.uint8)]


def _srtp(schluessel, richtung):
    return pylibsrtp.Session(pylibsrtp.Policy(
        key=schluessel, ssrc_type=richtung,
        srtp_profile=pylibsrtp.Policy.SRTP_PROFILE_AES128_CM_SHA1_80))


def lokale_ip(ziel):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((ziel, 9))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


class Medien:
    def __init__(self, stun=None):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("0.0.0.0", 0))
        self.port = self.sock.getsockname()[1]
        self.oeffentlich = self._stun(stun) if stun else None
        self.schluessel = os.urandom(30)
        self.schluessel_b64 = base64.b64encode(self.schluessel).decode()
        self.ziel = None
        self.pt = 8
        self.dtmf_pt = 101
        self._ein_key = None
        self._ein = None
        self._aus = _srtp(self.schluessel, pylibsrtp.Policy.SSRC_ANY_OUTBOUND)
        self._frames = queue.Queue()
        self._offen = threading.Event()   # gesetzt = es wird gerade gesprochen
        self._lock = threading.Lock()
        self._puffer = []
        self.tasten = queue.Queue()
        self._taste_ts = None
        self.stopp = threading.Event()
        self.letztes_paket = None
        self.empfangen = 0
        self.verworfen = 0
        self._seq_erste = self._seq_hoch = None
        self._threads = []

    def _stun(self, server):
        """Fragt die öffentliche Adresse dieses Anschlusses ab (RFC 5389)."""
        tid = os.urandom(12)
        anfrage = struct.pack("!HHI", 1, 0, 0x2112A442) + tid
        self.sock.settimeout(0.7)
        try:
            adr = socket.getaddrinfo(server[0], server[1], socket.AF_INET, socket.SOCK_DGRAM)[0][4]
            for _ in range(3):
                self.sock.sendto(anfrage, adr)
                try:
                    d, _ = self.sock.recvfrom(2048)
                except (TimeoutError, ConnectionResetError):
                    continue
                if len(d) < 20 or d[8:20] != tid:
                    continue
                i = 20
                while i + 4 <= len(d):
                    typ, laenge = struct.unpack("!HH", d[i:i + 4])
                    w = d[i + 4:i + 4 + laenge]
                    if typ == 0x0020 and len(w) >= 8 and w[1] == 1:
                        port = struct.unpack("!H", w[2:4])[0] ^ 0x2112
                        ip = struct.unpack("!I", w[4:8])[0] ^ 0x2112A442
                        return socket.inet_ntoa(struct.pack("!I", ip)), port
                    i += 4 + laenge + (-laenge % 4)
        except OSError:
            pass
        finally:
            self.sock.settimeout(None)
        return None

    def setze_gegenstelle(self, ip, port, key_b64, pt, dtmf_pt):
        with self._lock:
            if self.ziel is None and port:
                self.ziel = (socket.gethostbyname(ip), port)
            key = base64.b64decode(key_b64)
            if key != self._ein_key:
                self._ein_key = key
                self._ein = _srtp(key, pylibsrtp.Policy.SSRC_ANY_INBOUND)
            self.pt, self.dtmf_pt = pt, dtmf_pt

    def start(self):
        self.sock.settimeout(0.2)
        self.letztes_paket = time.monotonic()
        for f in (self._sende, self._empfange):
            t = threading.Thread(target=f, daemon=True)
            t.start()
            self._threads.append(t)

    def ende(self):
        self.stopp.set()
        for t in self._threads:
            t.join(1)
        self.sock.close()

    def _sende(self):
        seq = int.from_bytes(os.urandom(2), "big") >> 1
        ts = int.from_bytes(os.urandom(4), "big") >> 1
        ssrc = int.from_bytes(os.urandom(4), "big")
        stille = np.zeros(FRAME, np.int16)
        naechste, erstes = time.perf_counter(), True
        while not self.stopp.is_set():
            try:
                frame = self._frames.get_nowait()
            except queue.Empty:
                frame = stille
                self._offen.clear()
            kopf = struct.pack("!BBHII", 0x80, self.pt | (0x80 if erstes else 0), seq, ts, ssrc)
            erstes = False
            try:
                self.sock.sendto(self._aus.protect(kopf + kodiere(frame, self.pt)), self.ziel)
            except OSError:
                pass
            seq, ts = (seq + 1) & 0xFFFF, (ts + FRAME) & 0xFFFFFFFF
            naechste += FRAME / RATE
            pause = naechste - time.perf_counter()
            if pause > 0:
                time.sleep(pause)
            elif pause < -0.5:
                naechste = time.perf_counter()

    def _empfange(self):
        while not self.stopp.is_set():
            try:
                roh, adr = self.sock.recvfrom(65535)
            except (TimeoutError, ConnectionResetError):
                continue
            except OSError:
                continue
            # 128..191 = RTP/RTCP, RTCP-Typen aussortieren
            if len(roh) < 12 or not 128 <= roh[0] <= 191 or 192 <= roh[1] <= 223:
                continue
            with self._lock:
                try:
                    p = self._ein.unprotect(roh)
                except (pylibsrtp.Error, ValueError):
                    self.verworfen += 1
                    continue
                # Das Paket ist echt (Signatur geprüft): dorthin antworten.
                self.ziel = adr
            try:
                self._verarbeite(p)
            except (struct.error, IndexError):
                self.verworfen += 1

    def _verarbeite(self, p):
        self.letztes_paket = time.monotonic()
        seq, ts = struct.unpack("!HI", p[2:8])
        if self._seq_hoch is None:
            self._seq_erste = self._seq_hoch = seq
        else:
            d = (seq - self._seq_hoch) & 0xFFFF
            if d < 0x8000:
                self._seq_hoch += d
        self.empfangen += 1
        i = 12 + 4 * (p[0] & 0x0F)
        if p[0] & 0x10:
            i += 4 + 4 * struct.unpack("!H", p[i + 2:i + 4])[0]
        nutz = p[i:len(p) - p[-1]] if p[0] & 0x20 else p[i:]
        pt = p[1] & 0x7F
        if pt == self.dtmf_pt and len(nutz) >= 4:
            if ts != self._taste_ts and nutz[0] < 12:
                self._taste_ts = ts
                self.tasten.put("0123456789*#"[nutz[0]])
        elif pt in DEKODIER and nutz:
            with self._lock:
                self._puffer.append(dekodiere(nutz, pt))

    def verlust(self):
        """Anteil verlorener Pakete auf dem Weg vom Handy zum PC (0..1)."""
        if self._seq_hoch is None:
            return None
        erwartet = self._seq_hoch - self._seq_erste + 1
        return max(0.0, 1 - self.empfangen / erwartet)

    def spreche(self, pcm):
        self._offen.set()
        pcm = np.concatenate([pcm, np.zeros(-len(pcm) % FRAME, np.int16)])
        for i in range(0, len(pcm), FRAME):
            self._frames.put(pcm[i:i + FRAME])

    def spricht(self):
        return self._offen.is_set() or not self._frames.empty()

    def schweig(self):
        while True:
            try:
                self._frames.get_nowait()
            except queue.Empty:
                return

    def hole_audio(self):
        with self._lock:
            teile, self._puffer = self._puffer, []
        return np.concatenate(teile) if teile else np.zeros(0, np.int16)
