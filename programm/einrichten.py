"""Einrichtung und Einstellungen: Zugangsdaten, Stimme, ElevenLabs, Testanruf."""
import datetime
import getpass
import json
import os
import re
import subprocess
import sys
import tempfile
import wave

import anruf
import elevenlabs_stimme as eleven
import gedaechtnis
import sprache

MAC = sys.platform == "darwin"
PROBE = "Hey, hier ist Claude. Kurze Frage: Soll der Knopf lieber blau oder grün werden?"


def frage(text, erlaubt=None, sonst=""):
    while True:
        w = input(text).strip() or sonst
        if erlaubt is None or w.lower() in erlaubt:
            return w if erlaubt is None else w.lower()
        print("  Bitte eine der angezeigten Möglichkeiten eingeben.")


def frage_geheim(text):
    while True:
        w = getpass.getpass(text).strip()
        if all(32 <= ord(c) for c in w):
            return w
        print("  Das kam nicht richtig an. Füg es mit " + ("Cmd+V ein." if MAC else "der rechten Maustaste ein, nicht mit Strg+V."))


def speichere(cfg):
    anruf.ORDNER.mkdir(parents=True, exist_ok=True)
    ziel = anruf.ORDNER / "config.json"
    neu = ziel.with_suffix(".neu")
    neu.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(neu, ziel)


def merke(name, geheim):
    import keyring
    keyring.set_password(anruf.DIENST, name, geheim)


def linphone(cfg):
    print("\n--- Linphone ---")
    print("Du brauchst ein kostenloses Linphone-Konto (https://subscribe.linphone.org/register/email)")
    print("und die App Linphone auf dem Handy, dort mit diesem Konto angemeldet.\n")
    while True:
        name = input("Dein Linphone-Benutzername: ").strip().lower().removeprefix("sip:").removesuffix("@sip.linphone.org")
        if re.fullmatch(r"[a-z0-9._+-]+", name):
            break
        print("  Bitte nur den Benutzernamen eingeben, ohne Leerzeichen.")
    print("(Beim Passwort siehst du beim Tippen nichts, das ist normal.)")
    while not (passwort := frage_geheim("Dein Linphone-Passwort: ")):
        pass
    adresse = f"sip:{name}@sip.linphone.org"
    merke(adresse, passwort)
    cfg |= {"server": "sip.linphone.org", "port": 5061, "benutzer": name, "absender": adresse, "ziel": adresse}
    speichere(cfg)
    print("Gespeichert. Das Passwort liegt im Passwortspeicher deines Computers, nicht in einer Datei.")


def spiele(text=PROBE):
    """Spielt eine Hörprobe am Computer ab, falls möglich."""
    hinweise = []
    sprache.meldung = hinweise.append
    try:
        ton = sprache.sprich_zu_pcm(text)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            pfad = os.path.join(d, "probe.wav")
            with wave.open(pfad, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(sprache.AUS_RATE)
                w.writeframes(ton.tobytes())
            for h in hinweise:
                print("  " + h)
            if sys.platform == "win32":
                import winsound
                winsound.PlaySound(pfad, winsound.SND_FILENAME)
            elif sys.platform == "darwin":
                subprocess.run(["afplay", pfad], check=False)
    except Exception as e:
        print(f"  Die Hörprobe ging nicht: {e}")
        return False
    return not hinweise


def stimme(cfg):
    print("\n--- Stimme ---")
    while True:
        e = cfg.get("elevenlabs") or {}
        alt = "7" if e.get("aktiv") else str(sprache.STIMMEN.index(cfg.get("stimme") if cfg.get("stimme") in sprache.STIMMEN else sprache.STANDARD) + 1)
        print("Kostenlos, laufen auf deinem Computer:\n  1 bis 5 = Frauenstimmen\n  6       = Männerstimme")
        print("Mit eigenem ElevenLabs-Konto:\n  7       = " + (f"ElevenLabs ({e.get('name')})" if e.get("stimme") else "ElevenLabs verbinden"))
        w = frage(f"Welche Stimme? (Enter = {alt}) ", set("1234567"), alt)
        if w == "7":
            if not e.get("stimme"):
                if elevenlabs(cfg):
                    return
                continue
            e["aktiv"] = True
        else:
            cfg["stimme"] = sprache.STIMMEN[int(w) - 1]
            if e:
                e["aktiv"] = False
        print("Hörprobe kommt (beim ersten Mal wird die Stimme erst geladen) ...")
        sprache.waehle(cfg, anruf.DIENST)
        spiele()
        if frage("Diese Stimme nehmen? (Enter = ja, n = andere) ", {"ja", "j", "n", "nein"}, "ja")[0] == "j":
            speichere(cfg)
            return


def art(cfg):
    print("\n--- Art zu reden ---")
    alt = "2" if cfg.get("art") == "baddie" else "1"
    w = frage(f"1 = normal und freundlich, 2 = freche Baddie (Enter = {alt}) ", {"1", "2"}, alt)
    cfg["art"] = "baddie" if w == "2" else "normal"
    speichere(cfg)


def chats(cfg):
    print("\n--- Chats lesen ---")
    print("Wenn du es erlaubst, beantwortet Claude am Telefon Fragen zu früherer Arbeit, zum Beispiel")
    print('"Welche Datenbank hatten wir genommen?". Dafür liest es deine Claude-Code-Chats auf diesem Computer.')
    print("Auszüge gehen an Claude, mit ElevenLabs-Stimme das Gesprochene auch dorthin. Verändert wird nichts.")
    print("  1 = nein\n  2 = nur das Projekt, aus dem Claude anruft\n  3 = zusätzlich Ordner, die du auswählst")
    alt = "2" if "chats" not in cfg else "1" if not cfg["chats"] else "3" if cfg.get("chat_ordner") else "2"
    w = frage(f"Was darf Claude lesen? (Enter = {alt}) ", {"1", "2", "3"}, alt)
    ordner = waehle_ordner(cfg.get("chat_ordner") or []) if w == "3" else []
    cfg["chats"], cfg["chat_ordner"] = w != "1", ordner
    speichere(cfg)
    print("Gespeichert: " + chats_stand(cfg) + ".")


def chats_stand(cfg):
    if not cfg.get("chats"):
        return "aus"
    n = len(cfg.get("chat_ordner") or [])
    return "aktuelles Projekt" + (f" und {n} Ordner" if n else "")


def waehle_ordner(bisher):
    da = gedaechtnis.projekte()[:20]
    print("\nIn diesen Ordnern hast du Chats:" if da else "\nIch habe auf diesem Computer noch keine Chats gefunden.")
    for i, (pfad, zeit, n, _) in enumerate(da, 1):
        print(f"  {i:2} = {pfad}  ({n} {'Chat' if n == 1 else 'Chats'}, zuletzt {datetime.date.fromtimestamp(zeit):%d.%m.%Y})")
    if bisher:
        print("Bisher ausgewählt: " + "; ".join(bisher))
    print("Tipp Nummern mit Komma dazwischen, zum Beispiel 1,3. Oder füg einen Ordnerpfad ein, Unterordner gehören dann dazu.")
    while True:
        e = input("Welche Ordner? (Enter = " + ("so lassen" if bisher else "keine") + ") ").strip().strip('"')
        if not e:
            return bisher
        if MAC:                    # Hineingezogene Ordner kommen mit "\\ " statt Leerzeichen an.
            e = re.sub(r"\\(.)", r"\1", e.strip("'"))
        if re.fullmatch(r"[\d\s,;]+", e):
            nummern = [int(x) for x in re.findall(r"\d+", e)]
            if all(1 <= x <= len(da) for x in nummern):
                return list(dict.fromkeys(da[x - 1][0] for x in nummern))
            print("  Diese Nummer gibt es nicht.")
        elif os.path.isdir(os.path.expanduser(e)):
            pfad = os.path.abspath(os.path.expanduser(e))
            n = sum(x[2] for x in gedaechtnis.projekte() if gedaechtnis.liegt_in(x[0], pfad))
            print(f"  Dort {'gibt es bisher keine Chats. Neue werden automatisch gelesen' if not n else f'gefunden: {n} Chats'}.")
            return list(dict.fromkeys([*bisher, pfad]))
        else:
            print("  Diesen Ordner gibt es nicht. " + ("Zieh den Ordner am besten aus dem Finder in dieses Fenster." if MAC else "Kopier den Pfad am besten oben aus dem Explorer-Fenster."))


def elevenlabs(cfg):
    """Verknüpft ein ElevenLabs-Konto. Gibt True zurück, wenn danach eine Stimme gewählt ist."""
    print("\n--- ElevenLabs verbinden ---")
    e = dict(cfg.get("elevenlabs") or {})
    schluessel = eleven.lade_schluessel(anruf.DIENST)
    if schluessel:
        w = frage("Es ist schon ein Konto verbunden. 1 = andere Stimme, 2 = anderer Schlüssel, 3 = trennen (Enter = 1) ", set("123"), "1")
        if w == "3":
            import keyring
            try:
                keyring.delete_password(anruf.DIENST, "elevenlabs")
            except keyring.errors.PasswordDeleteError:
                pass
            cfg.pop("elevenlabs", None)
            speichere(cfg)
            print("Getrennt. Es spricht wieder die kostenlose Stimme.\n"
                  f"Den Schlüssel selbst kannst du hier löschen: {eleven.SCHLUESSEL_SEITE}")
            return False
        if w == "2":
            schluessel = None
    neu = False
    while True:
        if not schluessel:
            print(f"1. Öffne {eleven.SCHLUESSEL_SEITE} und melde dich an.\n"
                  "2. Erstelle einen Schlüssel mit diesen Rechten:\n"
                  "   Text to Speech: Access, Voices: Read, User: Read (für die Guthaben-Anzeige)\n"
                  "3. Setz am besten ein Guthaben-Limit und kopiere den Schlüssel.")
            schluessel = frage_geheim("Schlüssel hier einfügen, du siehst dabei nichts (nur Enter = abbrechen): ")
            if not schluessel:
                return False
            neu = True
        liste = []
        try:
            liste = eleven.stimmen(schluessel)
        except eleven.ElevenFehler as x:
            print(f"  {x}")
            if x.art != "recht":
                schluessel = None
                if x.art == "netz":
                    return False
                continue
            print("  Du kannst das Recht auf der Seite nachtragen oder unten eine Voice-ID einfügen.")
        break
    zeige = liste[:30]
    for i, v in enumerate(zeige, 1):
        print(f"  {i:2} = {v['name'][:45]}" + (f"  ({v['info']})" if v["info"] else ""))
    if len(liste) > len(zeige):
        print(f"  ... und {len(liste) - len(zeige)} weitere, dafür die Voice-ID einfügen.")
    print("Du findest mehr Stimmen auf https://elevenlabs.io/app/voice-library. Füg sie dort zu „My Voices“ hinzu\n"
          "oder kopiere ihre Voice-ID. Manche Stimmen gehen nur mit einem bezahlten Tarif.")
    while True:
        w = input(f"Nummer oder Voice-ID (Enter = {eleven.STANDARD_STIMME[1]}): ").strip()
        if not w:
            sid, name = eleven.STANDARD_STIMME
        elif w.isdigit() and 1 <= int(w) <= len(zeige):
            sid, name = zeige[int(w) - 1]["id"], zeige[int(w) - 1]["name"]
        elif sid := eleven.stimmen_id(w):
            name = next((v["name"] for v in liste if v["id"] == sid), sid)
        else:
            print("  Das ist weder eine Nummer aus der Liste noch eine Voice-ID.")
            continue
        modell = e.get("modell") or eleven.MODELL
        print("Hörprobe kommt (kostet ein paar Credits) ...")
        try:
            eleven.sprich("Hey.", schluessel, sid, modell)
        except eleven.ElevenFehler as x:
            print(f"  {x}")
            if x.art == "stimme":
                continue
            return False
        sprache._eleven = (schluessel, sid, modell)
        spiele()
        if frage("Diese Stimme nehmen? (Enter = ja, n = andere) ", {"ja", "j", "n", "nein"}, "ja")[0] == "j":
            break
    if neu and not os.environ.get("ELEVENLABS_API_KEY"):
        merke("elevenlabs", schluessel)
    cfg["elevenlabs"] = {"aktiv": True, "stimme": sid, "name": name, "modell": modell}
    speichere(cfg)
    print("Verbunden. Der Schlüssel liegt im Passwortspeicher deines Computers.")
    zeige_guthaben(schluessel)
    return True


def zeige_guthaben(schluessel):
    try:
        rest, limit = eleven.guthaben(schluessel)
        print(f"Guthaben: noch {rest:,} von {limit:,} Credits.".replace(",", "."))
    except (eleven.ElevenFehler, KeyError, ValueError):
        pass


def lade_modelle(cfg):
    print("\nIch lade die Spracherkennung und die Stimme (einmalig bis zu 1,3 GB) ...")
    try:
        erkenner = sprache.Erkenner(cfg.get("modell", "schnell"))
        if cfg.get("stimme") == "thorsten":
            sprache.lade_stimme()
        else:
            sprache.lade_supertonic()      # auch mit ElevenLabs: springt ein, wenn das Guthaben leer ist
        print("Fertig.")
        return erkenner
    except Exception as e:
        print(f"Das hat nicht geklappt: {e}\nDu kannst trotzdem per Taste antworten.")


def testanruf(cfg):
    erkenner = lade_modelle(cfg)
    input("\nNimm dein Handy und drück hier Enter, dann klingelt es: ")
    try:
        erg = anruf.rufe_an("Das ist ein Testanruf. Soll der Knopf auf der Startseite blau oder grün werden?", "", ["blau", "grün"],
                            "Der Kopfbereich der Seite ist dunkelblau, ein blauer Knopf geht darin etwas unter.",
                            trotzdem=True, protokoll=print, erkenner=erkenner)
    except Exception as e:
        print(f"\nDer Testanruf hat nicht geklappt: {e}")
        print("Schick Claude einfach die Meldungen von oben, deine Passwörter stehen nicht darin.")
        return False
    print("\nErgebnis:\n" + json.dumps(erg, ensure_ascii=False, indent=2))
    if erg["status"] == "beantwortet":
        print(f"\nEs funktioniert! Deine Antwort war: {erg['antwort']}")
    print(f"Tonqualität: {erg.get('tonqualitaet')}, Stimme: {erg.get('stimme')}")
    return True


def menue(cfg):
    while True:
        e = cfg.get("elevenlabs") or {}
        print("\n=== Einstellungen ===")
        print(f"  1 = Testanruf\n  2 = Stimme            (jetzt: {'ElevenLabs, ' + str(e.get('name')) if e.get('aktiv') else 'Nummer ' + str(sprache.STIMMEN.index(cfg['stimme']) + 1)})")
        print(f"  3 = Art zu reden      (jetzt: {'freche Baddie' if cfg.get('art') == 'baddie' else 'normal'})")
        print(f"  4 = ElevenLabs-Konto  (jetzt: {'verbunden' if e else 'nicht verbunden'})\n  5 = Linphone-Zugangsdaten ändern")
        print(f"  6 = Chats lesen       (jetzt: {chats_stand(cfg)})\n  Enter = fertig")
        w = frage("Was möchtest du tun? ", {"1", "2", "3", "4", "5", "6", "0"}, "0")
        if w == "0":
            return
        {"1": testanruf, "2": stimme, "3": art, "4": elevenlabs, "5": linphone, "6": chats}[w](cfg)


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    print(f"\n=== Ruf mich an {anruf.VERSION} ===")
    try:
        cfg = anruf.lade_config()
        anruf.lade_passwort(cfg)
        print("Deine Linphone-Zugangsdaten sind gespeichert.")
        neu = False
    except anruf.AnrufFehler:
        cfg = {"anzeigename": "Claude", "ruhe_von": 21, "ruhe_bis": 8, "klingeldauer": 60, "modell": "schnell"}
        linphone(cfg)
        neu = True
    if cfg.get("modell") == "small":       # die Voreinstellung bis Version 1.1
        cfg["modell"] = "schnell"
        speichere(cfg)
        print("\nIch lade die neue, schnellere Spracherkennung (einmalig etwa 670 MB) ...")
        try:
            sprache.Erkenner("schnell")
            print("Fertig.")
        except sprache.SprachFehler as e:
            print(f"Das hat nicht geklappt: {e}")
    if "art" not in cfg:
        # Version 0.8 kannte die Stimmen schon, aber noch keine Auswahl der Art: dort war sie frech.
        if cfg.get("stimme") in sprache.STIMMEN[:5]:
            cfg["art"] = "baddie"
        art(cfg)
    if cfg.get("stimme") not in sprache.STIMMEN:
        stimme(cfg)
        cfg.setdefault("stimme", sprache.STANDARD)
        speichere(cfg)
    if "chats" not in cfg:
        chats(cfg)
    from denker import finde_claude
    if finde_claude():
        print("\nClaude Code gefunden: Claude führt die Gespräche selbst.")
    else:
        print("\nClaude Code wurde nicht gefunden. Anrufe gehen trotzdem, aber nur mit dem einfachen Ablauf.")
    if neu:
        testanruf(cfg)
    menue(cfg)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        print("\nAbgebrochen. Schon Gespeichertes bleibt erhalten.")
