---
name: unterwegs
description: Schaltet Anrufe ein, wenn der Nutzer außer Haus ist. Verwenden bei /unterwegs oder wenn er sagt, dass er weg, außer Haus oder unterwegs ist und angerufen werden darf.
---

Führe genau den Befehl für dein System aus.

Windows:

```bash
"$USERPROFILE/ClaudeAnruf/.venv/Scripts/python.exe" "$USERPROFILE/ClaudeAnruf/anruf.py" --modus unterwegs
```

Mac:

```bash
"$HOME/ClaudeAnruf/.venv/bin/python" "$HOME/ClaudeAnruf/anruf.py" --modus unterwegs
```

Bestätige in einem Satz, dass du ihn ab jetzt bei Rückfragen anrufst (nicht zwischen 21 und 8 Uhr).

Zeigt die Ausgabe nicht `"modus": "unterwegs"` oder schlägt der Befehl fehl, sag das
klar. Fehlt das Programm (zum Beispiel in einer Cloud-Sitzung), erkläre, dass
sich der Modus nur in einer Sitzung auf dem eigenen Computer umschalten lässt. Kennt das
Programm `--modus` nicht, muss die neue Version über die Einrichtung (einrichten.bat, am Mac einrichten.command) installiert werden.

Lief gerade eine Aufgabe, arbeite danach daran weiter.
