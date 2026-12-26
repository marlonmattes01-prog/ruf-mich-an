"""Sprachübertragung: verschlüsseltes RTP (SRTP) in HD (Opus, 48 kHz) und Tastentöne.

Kann die Gegenseite kein Opus, wird G.711 in Telefonqualität benutzt.
"""
import base64
import os
import queue
import socket
import struct
import threading
import time
from fractions import Fraction

import numpy as np
import pylibsrtp

RATE = 16000        # Aufnahme vom Handy, passend für die Spracherkennung
FRAME = RATE // 50  # 20 ms
AUS_RATE = 48000    # Claudes Stimme
AUS_FRAME = AUS_RATE // 50
BITRATE = 96000

try:
    import av
    OPUS = "libopus" in av.codecs_available
except ImportError:
    OPUS = False


def umrechnen(x, von, nach):
    """Ändert die Abtastrate einer ganzen Aufnahme ohne hörbare Verzerrung."""
    x = np.asarray(x, dtype=float).reshape(-1)
    n = round(len(x) * nach / von)
    if von == nach or not len(x):
        return x
    if n < 2:
        return np.zeros(0)
    rand = min(len(x), von // 10)              # Rand gegen Überschwingen am Anfang und Ende
    voll = np.concatenate([np.zeros(rand), x, np.zeros(rand)])
    m = round(len(voll) * nach / von)
    X = np.fft.rfft(voll)
    Y = np.zeros(m // 2 + 1, complex)
    k = min(len(X), len(Y))
    grenze = min(von, nach) / 2
    f = np.arange(k) * nach / m
    Y[:k] = X[:k] * np.clip((grenze * 0.98 - f) / (grenze * 0.06), 0, 1)
    y = np.fft.irfft(Y, m) * m / len(voll)
    a = round(rand * nach / von)
    return y[a:a + n]


def _tiefpass(grenze, rate, laenge):
    t = np.arange(laenge) - (laenge - 1) / 2
    h = np.sinc(2 * grenze / rate * t) * np.blackman(laenge)
    return h / h.sum()


class Strom:
    """Ändert die Abtastrate laufend, Block für Block (nur ganzzahlige Verhältnisse)."""

    def __init__(self, von, nach):
        self.rauf, self.runter = max(1, nach // von), max(1, von // nach)
        faktor = max(self.rauf, self.runter)
        self.h = _tiefpass(min(von, nach) * 0.45, max(von, nach), 40 * faktor + 1) * self.rauf
        self.rest = np.zeros(len(self.h) - 1)

    def __call__(self, pcm):
        x = np.asarray(pcm, dtype=float)
        if self.rauf > 1:
            y = np.zeros(len(x) * self.rauf)
            y[::self.rauf] = x
            x = y
        voll = np.concatenate([self.rest, x])
        self.rest = voll[-(len(self.h) - 1):]
        return np.clip(np.convolve(voll, self.h, "valid")[::self.runter], -32768, 32767).astype(np.int16)


class OpusKodierer:
    def __init__(self, bitrate=BITRATE):
        c = av.CodecContext.create("libopus", "w")
        c.sample_rate, c.layout, c.format, c.bit_rate = AUS_RATE, "mono", "s16", bitrate
        c.options = {"application": "audio", "fec": "1", "packet_loss": "10", "frame_duration": "20", "vbr": "on"}
        c.open()
        self.c, self.pts = c, 0

    def __call__(self, pcm):
        f = av.AudioFrame.from_ndarray(np.ascontiguousarray(pcm.astype(np.int16))[None], format="s16", layout="mono")
        f.sample_rate, f.pts, f.time_base = AUS_RATE, self.pts, Fraction(1, AUS_RATE)
        self.pts += len(pcm)
        return [bytes(p) for p in self.c.encode(f)]


class OpusDekodierer:
    def __init__(self):
        self.d = av.CodecContext.create("libopus", "r")
        self.d.sample_rate, self.d.layout = AUS_RATE, "mono"
        self.um = Strom(AUS_RATE, RATE)

    def __call__(self, daten):
        try:
            teile = [f.to_ndarray().reshape(-1) for f in self.d.decode(av.Packet(daten))]
        except av.FFmpegError:
            return np.zeros(0, np.int16)
        return self.um(np.concatenate(teile)) if teile else np.zeros(0, np.int16)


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
STATISCH = {"pcma": 8, "pcmu": 0}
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
        self.codec, self.pt = "pcma", 8
        self.dtmf_pts = {101}
        self.bitrate = BITRATE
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
        self.erwartet, self._seq, self._quelle = 0, 0, None
        self._threads = []
        self._opus_ein, self._hoch = None, Strom(8000, RATE)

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

    def setze_gegenstelle(self, ip, port, key_b64, codec, pt, dtmf_pts, bitrate=BITRATE):
        with self._lock:
            if self.ziel is None and port:
                self.ziel = (socket.gethostbyname(ip), port)
            key = base64.b64decode(key_b64)
            if key != self._ein_key:
                self._ein_key = key
                self._ein = _srtp(key, pylibsrtp.Policy.SSRC_ANY_INBOUND)
            self.codec, self.pt, self.dtmf_pts, self.bitrate = codec, pt, set(dtmf_pts), bitrate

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
        stille = np.zeros(AUS_FRAME, np.int16)
        opus, auf_telefon = None, Strom(AUS_RATE, 8000)
        naechste, erstes = time.perf_counter(), True
        while not self.stopp.is_set():
            try:
                frame = self._frames.get_nowait()
            except queue.Empty:
                frame = stille
                self._offen.clear()
            codec, pt = self.codec, self.pt
            if codec == "opus":
                opus = opus or OpusKodierer(self.bitrate)
                pakete, schritt = opus(frame), AUS_FRAME
            else:
                pakete, schritt = [kodiere(auf_telefon(frame), STATISCH[codec])], 160
            for nutz in pakete:
                kopf = struct.pack("!BBHII", 0x80, pt | (0x80 if erstes else 0), seq, ts, ssrc)
                erstes = False
                try:
                    self.sock.sendto(self._aus.protect(kopf + nutz), self.ziel)
                except OSError:
                    pass
                seq = (seq + 1) & 0xFFFF
            ts = (ts + schritt) & 0xFFFFFFFF
            naechste += 0.02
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
        seq, ts, quelle = struct.unpack("!HII", p[2:12])
        d = (seq - self._seq) & 0xFFFF if quelle == self._quelle else None
        if d is None or 1000 < d < 0xFFFF - 1000:   # neuer Tonstrom, zum Beispiel nach einem Netzwechsel
            self.erwartet += 1
        elif 0 < d <= 1000:
            self.erwartet += d
        else:
            return            # doppelt oder zu spät: würde den Ton nur stören
        self._seq, self._quelle = seq, quelle
        self.empfangen += 1
        i = 12 + 4 * (p[0] & 0x0F)
        if p[0] & 0x10:
            i += 4 + 4 * struct.unpack("!H", p[i + 2:i + 4])[0]
        nutz = p[i:len(p) - p[-1]] if p[0] & 0x20 else p[i:]
        pt = p[1] & 0x7F
        if pt in self.dtmf_pts and len(nutz) >= 4:
            if ts != self._taste_ts and nutz[0] < 12:
                self._taste_ts = ts
                self.tasten.put("0123456789*#"[nutz[0]])
        elif nutz and (pt in DEKODIER or self.codec == "opus" and pt == self.pt):
            if pt in DEKODIER:
                x = self._hoch(dekodiere(nutz, pt))
            else:
                self._opus_ein = self._opus_ein or OpusDekodierer()
                x = self._opus_ein(nutz)
            with self._lock:
                self._puffer.append(x)

    def verlust(self):
        """Anteil verlorener Pakete auf dem Weg vom Handy zum Computer (0..1)."""
        return max(0.0, 1 - self.empfangen / self.erwartet) if self.erwartet else None

    def spreche(self, pcm):
        self._offen.set()
        pcm = np.concatenate([pcm, np.zeros(-len(pcm) % AUS_FRAME, np.int16)])
        for i in range(0, len(pcm), AUS_FRAME):
            self._frames.put(pcm[i:i + AUS_FRAME])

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
