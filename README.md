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
- Antworten geht gesprochen oder per Zifferntaste.
- `/unterwegs` erlaubt Anrufe, `/zuhause` schaltet sie ab (Grundeinstellung).
- Zwischen 21 und 8 Uhr klingelt es nicht.
- Spracherkennung (Whisper) und Stimme (Piper) laufen auf dem eigenen PC.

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
   `programm\einrichten.bat` starten. Am Ende klingelt das Handy zum Test.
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

## Sicherheit und Datenschutz

- Das Linphone-Passwort liegt in der Windows-Anmeldeinformationsverwaltung.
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
| `modell` | Whisper-Modell, zum Beispiel `small` oder `medium` (genauer, langsamer) |
| `gehirn_modell` | Claude-Modell am Telefon, zum Beispiel `sonnet` oder `haiku` |

Stand anzeigen: `anruf.py --modus status`

## Entwicklung

Die Tests rufen eine echte Asterisk-Telefonanlage an und brauchen Linux:

```bash
sudo apt install asterisk espeak-ng ffmpeg
pip install -r programm/requirements.txt pytest
pytest programm/tests
```

| Datei | Aufgabe |
|---|---|
| `sip.py` | Verbindungsaufbau (SIP über TLS) |
| `medien.py` | verschlüsselter Ton, Tasten |
| `sprache.py` | Stimme und Spracherkennung |
| `denker.py` | Claude als Gesprächspartner |
| `anruf.py` | Gesprächsablauf und Aufruf |

## Lizenz

GPL-3.0-or-later, siehe [LICENSE](LICENSE). Stimme und Sprachmodell werden bei
der Einrichtung von Hugging Face geladen und haben eigene Lizenzen.
