# Ruf mich an

**Claude Code hat eine Frage, du bist unterwegs: Dein Handy klingelt.** Du
besprichst die Frage am Telefon, und Claude arbeitet mit deiner Antwort weiter.
Ohne Telefonnummer und ohne Gebühren pro Anruf: Der Anruf läuft über das Internet und die
kostenlose App [Linphone](https://www.linphone.org).

> Inoffizielles Hobbyprojekt. Es gehört nicht zu Anthropic oder zu Belledonne
> Communications (Linphone) und wird von ihnen nicht unterstützt.

*English: Lets Claude Code call your phone (via the free Linphone app) when it
needs a decision while you are away. Windows, spoken language is German.*

## Was es kann

- Claude führt ein freies Gespräch: Es beantwortet Rückfragen, gibt
  Empfehlungen und lässt sich unterbrechen.
- HD-Ton (Opus, 48 kHz) statt Telefonqualität.
- Kurze Wartezeiten: Claude versteht und denkt schon in deiner Sprechpause und
  spricht den ersten Satz, während der Rest noch entsteht. Redest du doch weiter,
  wartet es.
- Fünf Frauenstimmen und eine Männerstimme, kostenlos und lokal. Wer will,
  verbindet stattdessen sein [ElevenLabs](#elevenlabs-stimmen-freiwillig)-Konto.
- Kennt auf Wunsch frühere Chats aus dem Projekt oder ausgewählten Ordnern
  ("Welche Datenbank hatten wir genommen?").
- Zwei Arten zu reden: normal oder freche Baddie.
- Antworten geht gesprochen oder per Zifferntaste.
- `/unterwegs` erlaubt Anrufe, `/zuhause` schaltet sie ab (Grundeinstellung).
- Zwischen 21 und 8 Uhr klingelt es nicht.
- Die Spracherkennung (Parakeet, ersatzweise Whisper) läuft auf dem eigenen PC.

## Voraussetzungen

- Windows 10 oder 11
- [Claude Code](https://code.claude.com/docs) auf dem PC, einmal angemeldet
- ein eigenes, kostenloses [Linphone-Konto](https://subscribe.linphone.org/register/email)
  (nur E-Mail-Adresse) und die App Linphone auf dem Handy

## Einrichten

1. **Handy:** In der App Linphone mit dem Konto anmelden. Die normale Anmeldung
   nehmen, nicht „SIP-Konto eines Drittanbieters“. Mikrofon und
   Benachrichtigungen erlauben.
2. **PC:** Dieses Projekt über **Code → Download ZIP** laden, entpacken und
   `programm\einrichten.bat` starten. Es fragt nach Zugangsdaten, Art und
   Stimme und spielt Hörproben ab. Am Ende klingelt das Handy zum Test.
3. **Plugin:** In Claude Code eingeben:

   ```
   /plugin marketplace add marlonmattes01-prog/ruf-mich-an
   /plugin install ruf-mich-an@ruf-mich-an
   ```

   In der Claude-App geht es auch ohne Befehle: die fertige Datei
   [`ruf-mich-an.plugin`](ruf-mich-an.plugin) herunterladen und dort als Plugin
   hinzufügen.

4. Einmal „ruf mich zum Test an“ schreiben, solange du noch am PC sitzt, und
   die Nachfrage von Claude Code dauerhaft erlauben. Sonst wartet sie später auf
   einen Klick.

Der PC muss an und online sein, und die Sitzung muss auf dem PC laufen, nicht
in der Cloud.

**Aktualisieren:** die neue ZIP laden und `einrichten.bat` noch einmal starten.
Zugangsdaten und Einstellungen bleiben erhalten.

## Einstellungen ändern

`einstellungen.bat` im Benutzerordner unter `ClaudeAnruf` öffnet ein Menü für
Testanruf, Stimme, Art zu reden, ElevenLabs, Linphone-Zugangsdaten und das
Lesen von Chats.

## ElevenLabs-Stimmen (freiwillig)

Ohne ElevenLabs funktioniert alles kostenlos. Mit eigenem Konto klingen die
Stimmen noch natürlicher, und Claude kann zum Beispiel lachen oder seufzen.

1. Auf [elevenlabs.io](https://elevenlabs.io) ein Konto anlegen.
2. Unter [API Keys](https://elevenlabs.io/app/developers/api-keys) einen
   Schlüssel mit diesen Rechten erstellen:

   | Recht | Wofür |
   |---|---|
   | Text to Speech: Access | Pflicht, damit Claude sprechen kann |
   | Voices: Read | zeigt die Stimmen des Kontos zur Auswahl |
   | User: Read | zeigt das restliche Guthaben |

   Am besten dort auch ein Guthaben-Limit setzen.
3. `einstellungen.bat` starten, **4 = ElevenLabs-Konto** wählen und den Schlüssel
   mit der rechten Maustaste einfügen.
4. Stimme aus der Liste wählen oder eine Voice-ID aus der
   [Voice Library](https://elevenlabs.io/app/voice-library) einfügen. Stimmen aus
   der Library gehen nur mit bezahltem Tarif. Kostenlos und frech ist zum Beispiel
   Laura: `FGY2WhTYpPnrIDTdsKH5`.

**Kosten:** Jeder gesprochene Satz von Claude verbraucht Credits. Beim Test
kosteten 35 Zeichen 18 Credits (`eleven_v4_turbo`). Manche Stimmen gehen nur mit
einem bezahlten Tarif.

**Wenn etwas ausfällt** (Guthaben leer, kein Internet zu ElevenLabs), spricht
automatisch die kostenlose Stimme weiter.

**Trennen:** im selben Menü. Der Schlüssel wird vom Computer gelöscht. Auf der
ElevenLabs-Seite muss man ihn selbst löschen.

| Modell (`elevenlabs.modell`) | Eigenschaft |
|---|---|
| `eleven_v4_turbo` | ausdrucksstark und schnell (Standard) |
| `eleven_flash_v2_5` | am schnellsten, etwas schlichter |
| `eleven_v4` | beste Qualität, längere Denkpausen, etwa doppelte Kosten |

## Chats lesen (freiwillig)

Wer es erlaubt, kann am Telefon nach früherer Arbeit fragen, zum Beispiel
"Welche Datenbank hatten wir genommen und warum?". Claude kennt dann den letzten
Stand der neuesten Chats und durchsucht den Rest auf Nachfrage.

Die Einrichtung fragt danach. Später ändern: `einstellungen.bat`, **6 = Chats
lesen**.

| Auswahl | Was Claude liest |
|---|---|
| 1 | nichts |
| 2 | nur das Projekt, aus dem es anruft |
| 3 | zusätzlich ausgewählte Ordner, per Nummer aus der Liste oder als Pfad, jeweils mit Unterordnern |

Für einen einzelnen Anruf geht auch `anruf.py --projekt "C:\Pfad\zum\Projekt"`
oder `projekt` in der JSON-Datei. Dafür muss das Lesen erlaubt sein.

- Gelesen werden nur Chats von Claude Code auf diesem PC (`~/.claude/projects`),
  ohne Programmausgaben. Chats aus der Cloud oder von claude.ai sind nicht dabei.
- Je Projekt zählen die 40 neuesten Chats, insgesamt höchstens 100.
- Was wie ein Passwort oder Schlüssel aussieht, wird vorher entfernt. Das
  erkennt aber nicht jede Schreibweise.
- Die Auszüge gehen an Claude, das Gesprochene bei ElevenLabs-Stimmen auch
  dorthin.

## Hilfe bei Problemen

| Problem | Lösung |
|---|---|
| Es klingelt nicht | In der App Linphone prüfen, ob das Konto angemeldet ist. Bei Android die Akku-Optimierung für Linphone ausschalten. |
| `ruhezeit` oder `zuhause` | Es ist nach 21 Uhr, oder `/zuhause` ist aktiv. `/unterwegs` eingeben. |
| Claude klingt starr und einfach (`gehirn: false`) | Claude Code fehlt auf dem PC oder ist nicht angemeldet. |
| Ton klingt dumpf (`tonqualitaet: Telefon`) | In Linphone unter den Audio-Codecs **opus** einschalten. |
| Claude antwortet langsam | `wartezeiten_sekunden` im Ergebnis zeigt die Zeit vom Ende deiner Worte bis zum ersten Ton, üblich sind 1 bis 2. Mehr liegt meist an einem ausgelasteten PC oder am Internet. |
| Ton hakt | `paketverlust_prozent` im Ergebnis ansehen. Über 3 liegt es meist am WLAN oder Mobilfunk. |
| Claude versteht falsch | In `config.json` `"modell": "medium"` eintragen (Whisper statt Parakeet, deutlich langsamer). |
| ElevenLabs: „fehlt das Recht“ | Das Recht beim Schlüssel nachtragen. |

## Sicherheit und Datenschutz

- Linphone-Passwort und ElevenLabs-Schlüssel liegen in der
  Windows-Anmeldeinformationsverwaltung, nicht in einer Datei.
- Mit ElevenLabs geht der Text, den Claude spricht, an ElevenLabs. Deine Stimme
  und deine Antworten gehen nicht dorthin.
- Das Programm nimmt keine Anrufe an und ruft nur das eigene Konto an.
- Am Telefon hat Claude keine Werkzeuge. Es kann nur sprechen.
- **Wer abnimmt, entscheidet.** Die Stimme wird nicht geprüft. Das Plugin weist
  Claude deshalb an, Löschen, Bezahlen und Veröffentlichen zusätzlich im Chat
  bestätigen zu lassen. Das ist eine Anweisung, keine technische Sperre.
- Der Ton ist verschlüsselt (SRTP), der Schlüssel läuft aber über den
  Linphone-Server. Der Betreiber könnte technisch mithören.
- Der erkannte Text geht an Claude und zählt zum Nutzungslimit deines Kontos.
- Beachte die Nutzungsbedingungen von Linphone. Ob sie automatische Anrufe an
  das eigene Konto ausdrücklich erlauben, ist nicht geklärt.

## Einstellungen

Sie stehen in `%USERPROFILE%\.claude-anruf\config.json`:

| Name | Bedeutung |
|---|---|
| `ruhe_von`, `ruhe_bis` | Ruhezeit in vollen Stunden |
| `klingeldauer` | Sekunden, bis aufgegeben wird |
| `modell` | `schnell` (Parakeet) oder ein Whisper-Modell wie `medium` (langsamer) |
| `art` | `normal` oder `baddie` |
| `stimme` | `F1` bis `F5` oder `thorsten` |
| `elevenlabs` | `aktiv`, `stimme` (Voice-ID), `name` und `modell` |
| `chats` | Chats lesen, `true` oder `false` (Standard) |
| `chat_ordner` | Liste weiterer Projektordner, deren Chats gelesen werden |
| `gehirn_modell` | Claude-Modell am Telefon, zum Beispiel `sonnet` oder `haiku` |

Stand anzeigen: `anruf.py --modus status`

## Entwicklung

`tests/test_lokal.py` macht einen ganzen Anruf ohne Zusatzprogramme und läuft
auch unter Windows. Die übrigen Tests rufen eine echte Asterisk-Telefonanlage an und
brauchen Linux:

```bash
sudo apt install asterisk espeak-ng ffmpeg
pip install -r programm/requirements.txt pytest cryptography
pytest programm/tests
```

| Datei | Aufgabe |
|---|---|
| `sip.py` | Verbindungsaufbau (SIP über TLS) |
| `medien.py` | verschlüsselter HD-Ton, Tasten |
| `sprache.py` | Stimmen und Spracherkennung |
| `gedaechtnis.py` | liest die erlaubten Chats |
| `elevenlabs_stimme.py` | Stimmen von ElevenLabs |
| `einrichten.py` | Einrichtung und Einstellungsmenü |
| `denker.py` | Claude als Gesprächspartner |
| `anruf.py` | Gesprächsablauf und Aufruf |

## Lizenz

GPL-3.0-or-later, siehe [LICENSE](LICENSE). Stimme und Sprachmodell werden bei
der Einrichtung von Hugging Face geladen und haben eigene Lizenzen.
