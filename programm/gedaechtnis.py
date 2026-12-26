"""Was in den Claude-Code-Chats der erlaubten Projektordner steht. Wird nur gelesen, nie verändert."""
import datetime
import json
import math
import os
import re
from collections import Counter
from pathlib import Path

HOECHSTENS = 40                 # so viele Chats je Projekt, die neuesten zuerst
ZUSAMMEN = 100
LESEN = 6_000_000               # Bytes je Chat, vom Ende her
GEHEIM = re.compile(
    r"\b(?:sk|pk|rk|xi|ghp|gho|github_pat|glpat|xox[a-z]|AKIA|AIza|hf|eyJ)[-_]?[A-Za-z0-9_\-.]{12,}"
    r"|\b(?=[A-Za-z0-9+/_\-]*\d)(?=[A-Za-z0-9+/_\-]*[A-Z])(?=[A-Za-z0-9+/_\-]*[a-z])[A-Za-z0-9+/_\-]{28,}")
KENNWORT = re.compile(r"(?i)\b(passwor[td]|kennwort|password|api[-_ ]?key|secret|token|pin)(\s*(?:ist|is|lautet|[:=])\s*)[\"'`]?[^\s\"'`]+")
UNWICHTIG = set("""aber alle also auch auf aus bei bin bist dann das dass dein dem den der des dich die dir doch ein eine einem einen einer
er es für hab habe haben hast hat ich ihr im in ist ja kann kannst man mein mir mich mit nach nicht noch nur oder schon sein sich sie sind so
und uns von war warum was wann welche wenn wer wie wieder wir wird wo wurde zu zum zur chat chats gesagt gemacht""".split())


def _slug(pfad):
    return re.sub(r"[^a-zA-Z0-9]", "-", str(pfad)).lower()


def _basis():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"


def _arbeitsordner(datei):
    """In welchem Ordner ein Chat geführt wurde; steht in seinen ersten Zeilen."""
    try:
        with open(datei, "rb") as f:
            for _, z in zip(range(60), f):
                if b'"cwd"' in z:
                    try:
                        if c := json.loads(z).get("cwd"):
                            return re.split(r"[\\/]\.claude[\\/]worktrees[\\/]", c)[0]
                    except (ValueError, AttributeError):
                        pass
    except OSError:
        pass
    return None


def projekte():
    """Alle Projektordner mit Chats auf diesem Computer: [(Pfad, letzte Änderung, Anzahl, [Chat-Ordner])], neueste zuerst."""
    aus = {}
    try:
        ordner = [p for p in _basis().iterdir() if p.is_dir()]
    except OSError:
        return []
    for o in ordner:
        try:
            dateien = sorted(((f.stat().st_mtime, f) for f in o.glob("*.jsonl")), reverse=True)
        except OSError:
            continue
        pfad = next((c for _, f in dateien[:5] if (c := _arbeitsordner(f))), None)
        if pfad:
            e = aus.setdefault(os.path.normcase(os.path.normpath(pfad)), [pfad, 0, 0, []])
            e[1], e[2] = max(e[1], dateien[0][0]), e[2] + len(dateien)
            e[3].append(o)
    return sorted(map(tuple, aus.values()), key=lambda e: -e[1])


def liegt_in(pfad, ordner):
    p, o = (os.path.normcase(os.path.normpath(x)) for x in (pfad, ordner))
    return p == o or p.startswith(o.rstrip(os.sep) + os.sep)


def finde_ordner(start=None):
    """Die Chat-Ordner des Projekts, in dem start liegt (auch die seiner Worktrees)."""
    basis = _basis()
    start = Path(start or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).absolute()
    try:
        da = {p.name.lower(): p for p in basis.iterdir() if p.is_dir()}
    except OSError:
        return []
    for p in (start, *start.parents):
        if p != start and (p == Path.home() or p == Path(p.anchor)):
            break                      # nie in fremde Projekte ausweichen
        s = _slug(p).split("--claude-worktrees-")[0]
        treffer = [da[n] for n in da if n == s or n.startswith(s + "--claude-worktrees-")]
        if treffer:
            return treffer
    return []


def _sauber(text):
    text = re.sub(r"<(system-reminder|command-\w+|local-command-\w+|task-notification|ide_\w+)\b[^>]*>.*?</\1[^>]*>", " ", text, flags=re.S)
    text = re.sub(r"```.*?```", " [Code] ", text, flags=re.S)
    text = GEHEIM.sub("[geheim]", KENNWORT.sub(r"\1\2[geheim]", text))
    return " ".join(text.split())


def _lies(datei):
    """[(Zeit, "du" oder "claude", Text)] und der Titel."""
    aus, titel = [], ""
    with open(datei, "rb") as f:
        f.seek(0, 2)
        if (groesse := f.tell()) > LESEN:
            f.seek(groesse - LESEN)
            f.readline()
        else:
            f.seek(0)
        for z in f:
            if b"tool_result" in z or not (b'"text"' in z or b'"user"' in z or b"itle" in z or b'"summary"' in z):
                continue
            try:
                d = json.loads(z)
            except ValueError:
                continue
            art = d.get("type")
            if art in ("custom-title", "ai-title", "summary"):
                titel = d.get("customTitle") or d.get("aiTitle") or d.get("title") or d.get("summary") or titel
            if art not in ("user", "assistant") or d.get("isMeta") or d.get("isSidechain") or d.get("isCompactSummary"):
                continue
            inhalt = (d.get("message") or {}).get("content")
            if isinstance(inhalt, list):
                inhalt = "\n".join(b.get("text") or "" for b in inhalt if isinstance(b, dict) and b.get("type") == "text")
            if isinstance(inhalt, str) and (t := _sauber(inhalt)):
                aus.append((_zeit(d.get("timestamp")), "du" if art == "user" else "claude", t))
    return aus, _sauber(str(titel)) or next((t for _, w, t in aus if w == "du"), "")[:80]


def _zeit(t):
    try:
        return datetime.datetime.fromisoformat(str(t).replace("Z", "+00:00")).astimezone()
    except ValueError:
        return None


def _kurz(text, n):
    return text if len(text) <= n else text[:n * 2 // 3].rstrip() + " … " + text[-(n // 3):].lstrip()


def _stamm(text):
    """Wörter auf den Anfang gekürzt, damit "Datenbanken" auch "Datenbank" findet."""
    return [w[:7] for w in re.findall(r"\w+", text.lower()) if len(w) > 2 and w not in UNWICHTIG]


class Gedaechtnis:
    """start: Ordner, aus dem angerufen wird. weitere: Projektordner, die immer dazugehören, samt Unterordnern."""

    def __init__(self, start=None, weitere=()):
        eigene = finde_ordner(start)
        quellen = {o: "" for o in eigene}
        if weitere:
            for pfad, _, _, ordner in projekte():
                if any(liegt_in(pfad, w) for w in weitere):
                    for o in ordner:
                        quellen.setdefault(o, re.split(r"[\\/]", pfad.rstrip("\\/"))[-1])
        dateien, je_projekt = [], Counter()
        for o, projekt in quellen.items():
            for f in o.glob("*.jsonl"):
                try:
                    dateien.append((o in eigene, f.stat().st_mtime, f, projekt))
                except OSError:
                    pass
        self.chats = []           # erst das eigene Projekt, darin vorn der Chat, aus dem gerade angerufen wird
        self.aktuell = bool(eigene)
        for _, _, f, projekt in sorted(dateien, key=lambda d: (not d[0], -d[1])):
            je_projekt[projekt] += 1
            if je_projekt[projekt] > HOECHSTENS or len(self.chats) >= ZUSAMMEN:
                continue
            try:
                verlauf, titel = _lies(f)
            except OSError:
                continue
            if verlauf:
                self.chats.append((titel, verlauf, projekt))
        self._index = None

    def _kopf(self, i):
        titel, verlauf, projekt = self.chats[i]
        z = next((z for z, _, _ in reversed(verlauf) if z), None)
        return (f'Projekt "{projekt}", ' if projekt else "") + f'Chat "{titel[:80]}"' + (f", zuletzt am {z:%d.%m.%Y um %H:%M}" if z else "") + (" (aus diesem rufst du gerade an)" if i == 0 and self.aktuell else "")

    def uebersicht(self, hoechstens=7000):
        """Kurzfassung für den Anfang des Gesprächs."""
        aus, rest = [], hoechstens
        # Von jedem weiteren Projekt mindestens der neueste Chat, dann der Rest.
        erste = {p: i for i, (_, _, p) in reversed(list(enumerate(self.chats)))}
        reihe = sorted(range(len(self.chats)), key=lambda i: (i not in erste.values(), i))[:12]
        for i in sorted(reihe):
            verlauf = self.chats[i][1]
            # Aus dem laufenden Chat mehr, aus den anderen nur worum es zuletzt ging.
            stand = [f"{'Person' if w == 'du' else 'Du'}: {_kurz(t, 450 if i == 0 else 260)}" for _, w, t in verlauf[-6 if i == 0 else -2:]]
            block = "\n".join([self._kopf(i), *stand])
            if len(block) > rest:
                continue
            aus.append(block)
            rest -= len(block)
        return "\n\n".join(aus)

    def suche(self, anfrage, hoechstens=6000):
        """Die passendsten Stellen aus allen Chats, jeweils mit der Nachricht danach."""
        if self._index is None:
            self._index = [(i, j, Counter(_stamm(t))) for i, (_, v, _) in enumerate(self.chats) for j, (_, _, t) in enumerate(v)]
        worte = set(_stamm(anfrage))
        n = len(self._index) or 1
        gewicht = {w: math.log(1 + n / k) for w in worte if (k := sum(w in c for _, _, c in self._index))}
        punkte = []
        for i, j, c in self._index:
            if p := sum(g * min(2, c[w]) / 2 + g / 2 for w, g in gewicht.items() if w in c):
                punkte.append((p / (1 + sum(c.values()) / 400), -i, j))
        aus, schon, rest = [], set(), hoechstens
        for _, i, j in sorted(punkte, reverse=True)[:12]:
            i, verlauf = -i, self.chats[-i][1]
            zeilen = []
            for k in (j, j + 1):
                if k < len(verlauf) and (i, k) not in schon:
                    schon.add((i, k))
                    z, w, t = verlauf[k]
                    zeilen.append(f"{f'{z:%d.%m. %H:%M} ' if z else ''}{'Person' if w == 'du' else 'Du'}: {_ausschnitt(t, worte, 700)}")
            block = "\n".join([self._kopf(i), *zeilen])
            if zeilen and len(block) <= rest:
                aus.append(block)
                rest -= len(block)
        return "\n\n".join(aus)


def _ausschnitt(text, worte, n):
    """Der Teil des Textes, in dem die meisten Suchwörter stehen."""
    if len(text) <= n:
        return text
    stellen = [m.start() for m in re.finditer(r"\w+", text) if m.group().lower()[:7] in worte] or [0]
    a = max(0, max(stellen, key=lambda s: sum(s <= x < s + n for x in stellen)) - n // 5)
    return ("… " if a else "") + text[a:a + n] + (" …" if a + n < len(text) else "")
