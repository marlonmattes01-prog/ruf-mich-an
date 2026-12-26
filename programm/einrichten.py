"""Fragt die Zugangsdaten ab, speichert sie auf diesem PC und macht einen Testanruf."""
import getpass
import json
import re
import sys

import anruf
import sprache


def frage_konto(text):
    while True:
        n = input(text).strip().lower().removeprefix("sip:").removesuffix("@sip.linphone.org")
        if re.fullmatch(r"[a-z0-9._+-]+", n):
            return n
        print("  Bitte nur den Benutzernamen eingeben, ohne Leerzeichen.")


def vorhandene_config():
    try:
        cfg = anruf.lade_config()
        anruf.lade_passwort(cfg)
    except Exception:
        return None
    return cfg if input("Deine Zugangsdaten sind schon gespeichert. Behalten? (Enter = ja, n = nein) ").strip().lower() != "n" else None


def neue_config():
    print("Du brauchst ein kostenloses Linphone-Konto (https://subscribe.linphone.org/register/email)")
    print("und die App Linphone auf dem Handy, dort mit diesem Konto angemeldet.\n")
    name = frage_konto("Dein Linphone-Benutzername: ")
    print("(Beim Passwort siehst du beim Tippen nichts, das ist normal.)")
    while True:
        passwort = getpass.getpass("Dein Linphone-Passwort: ")
        if passwort and all(ord(c) >= 32 for c in passwort):
            break
        print("  Das kam nicht richtig an. Tipp es ein oder füg es mit der rechten Maustaste ein, nicht mit Strg+V.")
    cfg = {"server": "sip.linphone.org", "port": 5061, "benutzer": name,
           "absender": f"sip:{name}@sip.linphone.org", "ziel": f"sip:{name}@sip.linphone.org",
           "anzeigename": "Claude", "ruhe_von": 21, "ruhe_bis": 8, "klingeldauer": 60, "modell": "small"}
    import keyring
    keyring.set_password(anruf.DIENST, cfg["absender"], passwort)
    anruf.ORDNER.mkdir(parents=True, exist_ok=True)
    (anruf.ORDNER / "config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    print("\nGespeichert. Das Passwort liegt in der Windows-Anmeldeinformationsverwaltung.")
    return cfg


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    print(f"\n=== Claude-Anruf {anruf.VERSION} einrichten ===\n")
    cfg = vorhandene_config()
    if cfg is None:
        cfg = neue_config()
    from denker import finde_claude
    if finde_claude():
        print("\nClaude Code gefunden: Claude führt die Gespräche selbst.")
    else:
        print("\nClaude Code wurde nicht gefunden. Anrufe gehen trotzdem, aber nur mit dem einfachen Ablauf.")
    print("\nIch lade jetzt die Spracherkennung und die Stimme (einmalig etwa 500 MB) ...")
    erkenner = None
    try:
        erkenner = sprache.Erkenner(cfg["modell"])
        sprache.lade_stimme()
        print("Fertig.")
    except Exception as e:
        print(f"Das hat nicht geklappt: {e}\nDu kannst trotzdem per Taste antworten.")
    input("\nNimm dein Handy und drück hier Enter, dann klingelt es: ")
    try:
        erg = anruf.rufe_an("Das ist ein Testanruf. Soll der Knopf auf der Startseite blau oder grün werden?", "", ["blau", "grün"],
                            "Der Kopfbereich der Seite ist dunkelblau, ein blauer Knopf geht darin etwas unter.",
                            trotzdem=True, protokoll=print, erkenner=erkenner)
    except Exception as e:
        print(f"\nDer Testanruf hat nicht geklappt: {e}")
        print("Schick Claude einfach die Meldungen von oben, dein Passwort steht nicht darin.")
        return 1
    print("\nErgebnis:\n" + json.dumps(erg, ensure_ascii=False, indent=2))
    if erg["status"] == "beantwortet":
        print(f"\nEs funktioniert! Deine Antwort war: {erg['antwort']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
