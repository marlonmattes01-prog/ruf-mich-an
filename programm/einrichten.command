#!/bin/bash
# Einrichtung für den Mac. Alles landet in ~/ClaudeAnruf, ohne Administratorrechte.
QUELLE="$(cd "$(dirname "$0")" && pwd)"
ZIEL="$HOME/ClaudeAnruf"

fehler() {
  echo
  echo "Die Einrichtung hat nicht geklappt. Bitte schick Claude die Meldungen von oben."
  exit 1
}

mkdir -p "$ZIEL" || fehler
if [ "$QUELLE" != "$ZIEL" ]; then
  for f in anruf.py sip.py medien.py sprache.py denker.py gedaechtnis.py elevenlabs_stimme.py einrichten.py requirements.txt einrichten.command einstellungen.command; do
    cp "$QUELLE/$f" "$ZIEL/" || fehler
  done
fi
cd "$ZIEL" || fehler
chmod +x einrichten.command einstellungen.command
xattr -d com.apple.quarantine ./*.command 2>/dev/null

# uv holt ein eigenes Python nur für diesen Ordner.
export UV_PYTHON_INSTALL_DIR="$ZIEL/.python"
if [ ! -x .uv/uv ]; then
  echo "Python wird vorbereitet ..."
  curl -LsSf https://astral.sh/uv/install.sh -o .uv-install.sh || fehler
  UV_INSTALL_DIR="$ZIEL/.uv" UV_NO_MODIFY_PATH=1 sh .uv-install.sh -q || fehler
  rm -f .uv-install.sh
fi
if [ ! -x .venv/bin/python ]; then
  .uv/uv venv -q --managed-python --python 3.12 .venv || fehler
fi
echo "Benötigte Teile werden geladen, das dauert ein paar Minuten ..."
.uv/uv pip install -q --python .venv/bin/python -r requirements.txt || fehler
.venv/bin/python -c "import faster_whisper, piper_tts, pylibsrtp, av, sherpa_onnx, supertonic" || fehler
[ "$1" = "--nur-installieren" ] && exit 0
.venv/bin/python einrichten.py
