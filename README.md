# Ruf mich an 📞

[![Tests](https://github.com/marlonmattes01-prog/ruf-mich-an/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/marlonmattes01-prog/ruf-mich-an/actions/workflows/test.yml)
![Windows und Mac](https://img.shields.io/badge/System-Windows%20%7C%20Mac-blue)
![Sprache: Deutsch](https://img.shields.io/badge/Sprache-Deutsch-yellow)
[![Lizenz: GPL-3.0-or-later](https://img.shields.io/badge/Lizenz-GPL--3.0--or--later-green)](LICENSE)

**Claude Code hat eine Frage, du bist unterwegs: Dein Handy klingelt.** Du
besprichst die Frage am Telefon, und Claude arbeitet mit deiner Antwort weiter.

Du brauchst dafür keine Telefonnummer und zahlst keine Gebühren pro Anruf. Der
Anruf läuft über das Internet und die kostenlose App
[Linphone](https://www.linphone.org).

> **Claude:** Na du, hier ist Claude. Soll der Knopf auf der Startseite blau oder grün werden?  
> **Du:** Was würdest du nehmen?  
> **Claude:** Ich würd Grün nehmen. Blau geht im dunkelblauen Kopfbereich unter. Also grün?  
> **Du:** Ja, passt.  
> **Claude:** Alles klar, grün, dann mach ich damit weiter. Tschüss!  

*English: Lets Claude Code call your phone (via the free Linphone app) when it
needs a decision while you are away. Runs on Windows and Mac. The spoken
language is German.*

**Inhalt:** [Funktionen](#funktionen) ·
[Einrichten](#einrichten) ·
[Benutzen](#benutzen) ·
[Einstellungen](#einstellungen) ·
[ElevenLabs](#elevenlabs-stimmen-freiwillig) ·
[Chats lesen](#chats-lesen-freiwillig) ·
[Hilfe](#hilfe-bei-problemen) ·
[Datenschutz](#sicherheit-und-datenschutz) ·
[Entwicklung](#entwicklung)

## Funktionen

- **Echtes Gespräch:** Claude beantwortet Rückfragen, gibt Empfehlungen und
  lässt sich unterbrechen. Antworten geht auch per Zifferntaste.
- **Schnell:** Claude denkt schon in deiner Sprechpause mit. Im Test kam die
  Antwort nach 1 bis 2 Sekunden. Redest du doch weiter, wartet es.
- **HD-Ton** (Opus, 48 kHz) statt Telefonqualität.
- **Stimmen:** fünf Frauenstimmen und eine Männerstimme, kostenlos und lokal.
  Auf Wunsch die Stimmen deines ElevenLabs-Kontos.
- **Zwei Arten zu reden:** normal oder freche Baddie.
- **Gedächtnis:** Auf Wunsch kennt Claude deine früheren Chats ("Welche
  Datenbank hatten wir genommen?").
- **Ruhe, wenn du sie willst:** Es klingelt nur, wenn du es mit `/unterwegs`
  erlaubst, und nie zwischen 21 und 8 Uhr.

## Einrichten

**Das brauchst du**

- Windows 10 oder 11, oder einen Mac mit macOS 14 oder neuer (Apple-Chip oder Intel).
  Die Mac-Version ist neu und noch nicht auf echten Macs erprobt, Rückmeldungen
  gern als [Issue](https://github.com/marlonmattes01-prog/ruf-mich-an/issues).
- [Claude Code](https://code.claude.com/docs) auf dem Computer, einmal angemeldet
- ein kostenloses [Linphone-Konto](https://subscribe.linphone.org/register/email)
  (nur E-Mail-Adresse) und die App Linphone auf dem Handy
- etwa 3 GB freien Speicherplatz

### 1. Handy

In der App Linphone mit dem Konto anmelden. Die normale Anmeldung nehmen, nicht
„SIP-Konto eines Drittanbieters“. Mikrofon und Benachrichtigungen erlauben.

### 2. Computer

Die Einrichtung fragt nach Zugangsdaten, Art und Stimme und spielt Hörproben ab.
Am Ende klingelt das Handy zum Test.

**Windows:** Oben auf **Code → Download ZIP** klicken, die Datei entpacken und
`programm\einrichten.bat` starten.

**Mac:** Die App „Terminal“ öffnen, diese Zeile einfügen und Enter drücken:

```bash
cd "$(mktemp -d)" && curl -fsSL https://github.com/marlonmattes01-prog/ruf-mich-an/archive/refs/heads/main.tar.gz | tar xz && bash ruf-mich-an-main/programm/einrichten.command
```

### 3. Plugin

In Claude Code nacheinander eingeben:

```
/plugin marketplace add marlonmattes01-prog/ruf-mich-an
```

```
/plugin install ruf-mich-an@ruf-mich-an
```

In der Claude-App geht es auch ohne Befehle: die Datei
[`ruf-mich-an.plugin`](ruf-mich-an.plugin) herunterladen und dort als Plugin
hinzufügen.

### 4. Probe

Einmal „ruf mich zum Test an“ schreiben, solange du noch am Computer sitzt, und
die Nachfrage von Claude Code dauerhaft erlauben. Sonst wartet sie später auf
einen Klick.

### Aktualisieren

Schritt 2 noch einmal ausführen, bei Windows mit der neuen ZIP. Zugangsdaten und
Einstellungen bleiben erhalten. Das Plugin aktualisiert man in Claude Code unter
`/plugin`.

### Entfernen

Die Ordner `ClaudeAnruf` und `.claude-anruf` im Benutzerordner löschen und das
Plugin unter `/plugin` entfernen.

## Benutzen

| Eingabe in Claude Code | Wirkung |
|---|---|
| `/unterwegs` | Claude darf anrufen |
| `/zuhause` | Claude fragt im Chat (Grundeinstellung) |
| „ruf mich an“ | Claude ruft sofort an |

Der Computer muss an, wach und online sein, und die Sitzung muss auf ihm laufen,
nicht in der Cloud. Am Mac hält der Befehl `caffeinate -is` im Terminal ihn
wach, solange das Fenster offen ist. Ein MacBook braucht dafür Strom und muss
aufgeklappt bleiben.

## Einstellungen

Im Benutzerordner unter `ClaudeAnruf` öffnet `einstellungen.bat` (Windows) oder
`einstellungen.command` (Mac) ein Menü:

| Nummer | Einstellung |
|---|---|
| 1 | Testanruf |
| 2 | Stimme, mit Hörprobe |
| 3 | Art zu reden |
| 4 | ElevenLabs-Konto verbinden oder trennen |
| 5 | Linphone-Zugangsdaten |
| 6 | Chats lesen |

<details>
<summary>Alle Einstellungen in der Datei <code>config.json</code></summary>

Sie liegt im Benutzerordner unter `.claude-anruf`.

| Name | Bedeutung |
|---|---|
| `ruhe_von`, `ruhe_bis` | Ruhezeit in vollen Stunden |
| `klingeldauer` | Sekunden, bis aufgegeben wird |
| `modell` | Spracherkennung: `schnell` (Parakeet) oder ein Whisper-Modell wie `medium` (langsamer) |
| `art` | `normal` oder `baddie` |
| `stimme` | `F1` bis `F5` oder `thorsten` |
| `elevenlabs` | `aktiv`, `stimme` (Voice-ID), `name` und `modell` |
| `chats` | Chats lesen, `true` oder `false` (Standard) |
| `chat_ordner` | Liste weiterer Projektordner, deren Chats gelesen werden |
| `gehirn_modell` | Claude-Modell am Telefon, zum Beispiel `sonnet` oder `haiku` |

Stand anzeigen: `anruf.py --modus status`

</details>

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
3. Das Einstellungsmenü öffnen, **4 = ElevenLabs-Konto** wählen und den Schlüssel
   einfügen: in Windows mit der rechten Maustaste, am Mac mit Cmd+V.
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

Die Einrichtung fragt danach. Später ändern: im Einstellungsmenü unter
**6 = Chats lesen**.

| Auswahl | Was Claude liest |
|---|---|
| 1 | nichts |
| 2 | nur das Projekt, aus dem es anruft |
| 3 | zusätzlich ausgewählte Ordner, per Nummer aus der Liste oder als Pfad, jeweils mit Unterordnern |

Für einen einzelnen Anruf geht auch `anruf.py --projekt "Pfad zum Projekt"`
oder `projekt` in der JSON-Datei. Dafür muss das Lesen erlaubt sein.

- Gelesen werden nur Chats von Claude Code auf diesem Computer (`~/.claude/projects`),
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
| Claude klingt starr und einfach (`gehirn: false`) | Claude Code fehlt auf dem Computer oder ist nicht angemeldet. |
| Am Mac kommt „kann nicht geöffnet werden“ | Die Einrichtung über die Terminal-Zeile oben starten, nicht per Doppelklick. |
| Der Mac fragt nach dem Schlüsselbund | Mit dem Mac-Passwort bestätigen und „Immer erlauben“ wählen. |
| Ton klingt dumpf (`tonqualitaet: Telefon`) | In Linphone unter den Audio-Codecs **opus** einschalten. |
| Claude antwortet langsam | `wartezeiten_sekunden` im Ergebnis zeigt die Zeit vom Ende deiner Worte bis zum ersten Ton, üblich sind 1 bis 2. Mehr liegt meist an einem ausgelasteten Computer oder am Internet. |
| Ton hakt | `paketverlust_prozent` im Ergebnis ansehen. Über 3 liegt es meist am WLAN oder Mobilfunk. |
| Claude versteht falsch | In `config.json` `"modell": "medium"` eintragen (Whisper statt Parakeet, deutlich langsamer). |
| ElevenLabs: „fehlt das Recht“ | Das Recht beim Schlüssel nachtragen. |

## Sicherheit und Datenschutz

- Linphone-Passwort und ElevenLabs-Schlüssel liegen im Passwortspeicher
  des Computers (Windows-Anmeldeinformationsverwaltung oder Mac-Schlüsselbund),
  nicht in einer Datei.
- Mit ElevenLabs geht der Text, den Claude spricht, an ElevenLabs. Deine Stimme
  und deine Antworten gehen nicht dorthin.
- Die Spracherkennung läuft auf dem eigenen Computer.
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

## Entwicklung

`tests/test_lokal.py` macht einen ganzen Anruf ohne Zusatzprogramme und läuft bei
jeder Änderung auf Mac und Windows. Die übrigen Tests rufen eine echte
Asterisk-Telefonanlage an und brauchen Linux:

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

GPL-3.0-or-later, siehe [LICENSE](LICENSE). Die Sprachmodelle werden
bei der Einrichtung von Hugging Face geladen und haben eigene Lizenzen. Die
Spracherkennung ist
[Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) von
NVIDIA (CC BY 4.0).

Dies ist ein inoffizielles Hobbyprojekt. Es gehört nicht zu Anthropic, Belledonne
Communications (Linphone) oder ElevenLabs und wird von ihnen nicht unterstützt.
