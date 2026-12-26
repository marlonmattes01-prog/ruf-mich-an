---
name: zuhause
description: Schaltet Anrufe aus, weil der Nutzer zu Hause am Computer ist. Verwenden bei /zuhause oder wenn er sagt, dass er wieder da oder zu Hause ist.
---

Führe genau den Befehl für dein System aus.

Windows:

```bash
"$USERPROFILE/ClaudeAnruf/.venv/Scripts/python.exe" "$USERPROFILE/ClaudeAnruf/anruf.py" --modus zuhause
```

Mac:

```bash
"$HOME/ClaudeAnruf/.venv/bin/python" "$HOME/ClaudeAnruf/anruf.py" --modus zuhause
```

Bestätige in einem Satz, dass du ab jetzt im Chat fragst und nicht mehr anrufst.

Zeigt die Ausgabe nicht `"modus": "zuhause"` oder schlägt der Befehl fehl, sag das
klar. Fehlt das Programm (zum Beispiel in einer Cloud-Sitzung), erkläre, dass
sich der Modus nur in einer Sitzung auf dem eigenen Computer umschalten lässt. Kennt das
Programm `--modus` nicht, muss die neue Version über die Einrichtung (einrichten.bat, am Mac einrichten.command) installiert werden.

Lief gerade eine Aufgabe, arbeite danach daran weiter.
