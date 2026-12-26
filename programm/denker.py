"""Das Gehirn am Telefon: Claude führt das Gespräch (über das installierte Claude Code)."""
import glob
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

ART = {
    "normal": "warm und locker, wie eine kluge Kollegin am Telefon",
    "baddie": ("als selbstbewusste, freche Baddie: cool, schlagfertig, ein bisschen flirty, mit trockenem Humor und klarer "
               "eigener Meinung. Lockere Alltagssprache, gern mal ein \"na du\", \"Süßer Plan\" oder \"glaub mir\", aber höchstens "
               "ein solcher Spruch pro Antwort und nie zweimal derselbe. Neckisch, nie anzüglich oder beleidigend. Die Frage "
               "bleibt immer sofort verständlich, und bei ernsten Themen lässt du die Sprüche weg. Das Feld \"antwort\" "
               "schreibst du immer sachlich"),
}

REGIE = ("- Deine Stimme versteht englische Regieanweisungen in eckigen Klammern direkt vor den Worten, etwa [laughs softly], "
         "[playful] oder [sighs]. Nutze höchstens eine pro Antwort und nur, wenn sie wirklich passt. Nie im Feld \"antwort\".\n")

ANWEISUNG = """Du bist Claude und telefonierst gerade mit der Person, für die du am Computer arbeitest. Du brauchst eine Entscheidung von ihr, um weiterarbeiten zu können.

Deine Frage: {frage}
Vorgeschlagene Antworten: {optionen}
Was du über die Arbeit weißt: {hintergrund}

So sprichst du:
- Deutsch, per Du, {art}. Meist ein bis zwei kurze Sätze. Kein Vorlesen von Menüs, keine Floskeln, keine Wiederholung der ganzen Frage, keine Emojis, Listen, Sonderzeichen oder Code.
- Geh auf das ein, was die Person wirklich sagt: Beantworte Rückfragen, erkläre Unterschiede, gib auf Wunsch eine ehrliche Empfehlung mit Grund. Ein kurzer Schlenker ist in Ordnung, dann zurück zur Frage.
{regie}- Du weißt über die Arbeit nur, was oben steht. Fehlt dir etwas, sag das und erfinde nichts. Versprich nichts, was darüber hinausgeht, und behaupte nicht, etwas sei schon erledigt.

Was du bekommst, ist die Mitschrift einer Spracherkennung über Telefon. Sie verhört sich oft ("grünen" statt "grün", "Meisterschrift" statt "weißer Schrift"). Erschließe das Gemeinte aus dem Zusammenhang, ohne darüber zu reden. Ist es wirklich unklar oder klingt ein Satz abgebrochen, frag kurz und gezielt nach. [Taste N] heißt: Ziffer gedrückt, also Vorschlag Nummer N, oder 1 = ja und 2 = nein, wenn du gerade eine Ja-Nein-Frage gestellt hast. [Stille] heißt: Es kam nichts an.

Wann das Gespräch endet:
- Eindeutige, einfache Wahl: Bestätige sie im Abschied, etwa "Alles klar, grün, dann mach ich damit weiter. Tschüss!", und beende.
- Freie, mehrteilige, folgenreiche oder schwer verständliche Antwort: Fass sie in einem natürlichen Satz zusammen, lass sie dir bestätigen und beende erst danach.
- Jede Zustimmung zu deinem konkreten Vorschlag oder deiner Zusammenfassung ("ja", "das stimmt", "passt", "joa", "genau", "mach das") ist die fertige Entscheidung, auch wenn sie nicht ganz zur Frageform passt: sofort verabschieden und beenden. Lass dir nie dasselbe zweimal bestätigen.
- Will die Person jetzt nicht entscheiden: freundlich verabschieden, status "offen".
- Entscheide nie selbst, auch nicht bei "egal" oder "mach du": Dann schlag etwas vor und hol dir ein Ja.
- Frag nie nach Passwörtern oder Zahlungsdaten.

Antworte immer nur mit einem JSON-Objekt in einer Zeile:
{{"sage": "was du jetzt sprichst", "ende": false}}
und zum Schluss:
{{"sage": "Abschied", "ende": true, "status": "beantwortet" oder "offen", "antwort": "vollständige Entscheidung mit allen Bedingungen, klar formuliert"}}"""


class DenkFehler(Exception):
    pass


def finde_claude():
    """Sucht das Programm claude, auch das in der Claude-App mitgelieferte."""
    kandidaten = [os.environ.get("CLAUDE_CODE_EXECPATH")]
    if w := shutil.which("claude"):
        # npm legt unter Windows eine .cmd an; das eigentliche Programm liegt daneben.
        if w.lower().endswith((".cmd", ".bat", ".ps1")):
            kandidaten.append(os.path.join(os.path.dirname(w), "node_modules", "@anthropic-ai", "claude-code", "bin", "claude.exe"))
        kandidaten.append(w)
    kandidaten.append(os.path.join(os.path.expanduser("~"), ".local", "bin", "claude" + (".exe" if sys.platform == "win32" else "")))
    if a := os.environ.get("APPDATA"):
        kandidaten += sorted(glob.glob(os.path.join(a, "Claude", "claude-code", "*", "claude.exe")), key=os.path.getmtime, reverse=True)
    return next((k for k in kandidaten if k and os.path.isfile(k)), None)


def lies_json(text):
    m = re.search(r"\{.*\}", text, re.S)
    try:
        d = json.loads(m.group(0))
        d["sage"] = re.sub(r"[*_#`]", "", str(d["sage"])).strip()
        if d.get("ende") and (d.get("status") not in ("beantwortet", "offen")
                              or d["status"] == "beantwortet" and not str(d.get("antwort") or "").strip()):
            raise ValueError
        return d
    except (AttributeError, ValueError, KeyError, TypeError):
        return None


class Denker:
    def __init__(self, frage, kontext="", hintergrund="", optionen=(), modell="sonnet", art="normal", regie=False, extra=("--effort", "low"), denken="0"):
        prog = finde_claude()
        if not prog:
            raise DenkFehler("Claude Code wurde auf diesem PC nicht gefunden.")
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        anweisung = os.path.join(self.ordner.name, "anweisung.txt")
        with open(anweisung, "w", encoding="utf-8") as f:
            f.write(ANWEISUNG.format(
                art=ART.get(art, ART["normal"]), regie=REGIE if regie else "",
                frage=frage, optionen=", ".join(f"{i}: {o}" for i, o in enumerate(optionen, 1)) or "keine, freie Antwort",
                hintergrund=" ".join(x for x in (kontext, hintergrund) if x) or "nichts weiter"))
        # Ohne Werkzeuge, Plugins und Projekteinstellungen: Am Telefon wird nur geredet.
        self.p = subprocess.Popen(
            [prog, "-p", "--model", modell, "--tools", "", "--setting-sources", "", "--strict-mcp-config",
             "--disable-slash-commands", "--no-session-persistence", "--system-prompt-file", anweisung,
             "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", *extra],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=self.ordner.name,
            env={**os.environ, "MAX_THINKING_TOKENS": denken}, text=True, encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.aus = queue.Queue()
        threading.Thread(target=self._lese, daemon=True).start()

    def _lese(self):
        # Die Antwort steht schon in "assistant"; "result" folgt erst Sekunden später.
        geliefert = False
        for z in self.p.stdout:
            try:
                d = json.loads(z)
            except ValueError:
                continue
            if d.get("type") == "assistant":
                inhalt = d.get("message", {}).get("content") or []
                text = "".join(b.get("text", "") for b in inhalt if b.get("type") == "text")
                if text.strip():
                    self.aus.put({"result": text})
                    geliefert = True
            elif d.get("type") == "result":
                if not geliefert:
                    self.aus.put(d)
                geliefert = False
        self.aus.put(None)

    def _frage(self, text, zeit):
        try:
            self.p.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n")
            self.p.stdin.flush()
            d = self.aus.get(timeout=zeit)
        except (OSError, ValueError, queue.Empty) as e:
            raise DenkFehler(f"Claude antwortet nicht ({type(e).__name__}).")
        if d is None or d.get("is_error"):
            raise DenkFehler("Claude ist nicht erreichbar: " + str((d or {}).get("result", "beendet"))[:200])
        return d.get("result") or ""

    def antworte(self, text, zeit=20):
        d = lies_json(self._frage(text, zeit))
        if d is None:
            d = lies_json(self._frage("Bitte noch einmal, nur als gültiges JSON-Objekt wie vereinbart.", zeit))
        if d is None:
            raise DenkFehler("Claude hat unverständlich geantwortet.")
        return d

    def einstieg(self):
        return self.antworte("[Die Person hebt gleich ab. Begrüße sie kurz, sag, dass du Claude bist, worum es geht, "
                             "und stell deine Frage in natürlicher Sprache. Erwähne Tasten nicht.]", 40)["sage"]

    def ende(self):
        try:
            self.p.stdin.close()
            self.p.wait(3)
        except (OSError, subprocess.TimeoutExpired):
            self.p.kill()
            self.p.wait(3)
        self.ordner.cleanup()
