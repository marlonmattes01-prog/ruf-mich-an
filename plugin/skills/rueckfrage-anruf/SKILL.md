---
name: rueckfrage-anruf
description: Ruft den Nutzer auf dem Handy an, um eine Rückfrage zu klären, und arbeitet mit der Antwort weiter. Verwenden, wenn du bei einer Aufgabe eine Entscheidung des Nutzers brauchst und er unterwegs ist oder du nicht weißt, ob er zu Hause ist, oder wenn er sagt "ruf mich an". Zu Hause wird normal im Chat gefragt.
---

# Rückfrage per Anruf

Der Nutzer möchte bei echten Rückfragen angerufen werden, aber nur, wenn er
außer Haus ist. Das schaltet er mit `/unterwegs` und `/zuhause` um; der Stand
gilt für alle Sitzungen auf dem Computer und kann sich jederzeit ändern. Das
Anrufprogramm prüft ihn selbst bei jedem Anruf. Kläre selbst, was du
aus Auftrag, Code oder sinnvollen Standards ableiten kannst, und stelle pro
Anruf eine klare Frage.

Das Anrufprogramm liegt auf dem Computer des Nutzers in `ClaudeAnruf` im
Benutzerordner. Fehlt es (zum Beispiel in einer Cloud-Sitzung), frage im Chat.

## Ablauf

1. Schreibe die Frage in eine JSON-Datei (UTF-8) in einem temporären Ordner:

   ```json
   {"frage": "Soll der Knopf blau oder grün werden?",
    "kontext": "Es geht um die Startseite.",
    "hintergrund": "Kopfbereich ist dunkelblau, ein blauer Knopf geht darin unter. Empfehlung: grün. Der Knopf führt zur Anmeldung.",
    "optionen": ["blau", "grün"]}
   ```

   - `frage` und `kontext` werden vorgelesen: kurz, gesprochenes Deutsch, keine
     Dateipfade, kein Code, keine Geheimnisse.
   - `hintergrund` ist das ganze Wissen, das Claude am Telefon für Rückfragen
     hat. Fülle es immer gut: worum es geht, Unterschiede und Folgen der
     Möglichkeiten, deine Empfehlung mit Grund. Fünf bis zehn Sätze, keine Geheimnisse.
   - `optionen` (höchstens 9) möglichst immer angeben: Dann geht die Antwort
     auch per Taste, und das ist am zuverlässigsten.

2. Starte den Anruf im Hintergrund oder mit 10 Minuten Zeitlimit.

   Windows:

   ```bash
   "$USERPROFILE/ClaudeAnruf/.venv/Scripts/python.exe" "$USERPROFILE/ClaudeAnruf/anruf.py" --datei "<Pfad zur JSON-Datei>"
   ```

   Mac:

   ```bash
   "$HOME/ClaudeAnruf/.venv/bin/python" "$HOME/ClaudeAnruf/anruf.py" --datei "<Pfad zur JSON-Datei>"
   ```

3. Lies das JSON der Ausgabe.
   - `status: beantwortet` und `bestaetigt: true`: `antwort` kurz im Chat
     notieren und damit weiterarbeiten. Freie Antworten stammen aus einer
     Spracherkennung; vergleiche sie mit `verlauf` und lies sie sinngemäß. Bleibt der Sinn unklar, im Chat fragen.
   - `status: zuhause`: Der Nutzer ist da. Ganz normal im Chat fragen, ohne das
     Nicht-Anrufen zu erwähnen.
   - Alles andere (`offen`, `nicht_erreicht`, `abgelehnt`, `aufgelegt`,
     `ruhezeit`, `nicht_verstanden`, `kein_ton`, Fehler): im Chat fragen und den
     Grund nennen. Höchstens ein zweiter Anruf, frühestens nach 10 Minuten.

## Grenzen

- Ein Anruf ersetzt keine Berechtigungsabfrage der App.
- Löschen, Bezahlen, Veröffentlichen und Ähnliches zusätzlich im Chat bestätigen lassen.
- `--trotzdem` (Anruf auch zu Hause und in der Ruhezeit) nur, wenn der Nutzer
  ausdrücklich um diesen Anruf bittet. Ändere den Modus nie von dir aus.
- Keine Anrufe für Kleinigkeiten oder Statusmeldungen.
