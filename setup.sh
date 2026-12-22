#!/bin/bash
# Sets up Mac Deck: builds the two helpers, creates your settings, and starts the deck now and at every login.
# Safe to run again: it never rebuilds a helper that exists, because macOS ties your permission to that exact file.
set -eu
cd "$(dirname "$0")"
DECK=$(pwd -P)
LABEL=com.macdeck.server
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
stop() { echo "$1" >&2; exit 1; }

[ "$(uname)" = Darwin ] || stop "Mac Deck only runs on a Mac."
case "$DECK/" in  # macOS keeps background programs out of these folders, so the deck could not start
  "$HOME"/Desktop/*|"$HOME"/Documents/*|"$HOME"/Downloads/*) stop "Move this folder to your home folder first (not Desktop, Documents or Downloads), then run ./setup.sh again." ;;
esac
if ! xcode-select -p >/dev/null 2>&1; then
  xcode-select --install || true
  stop "Install Apple's command line tools in the window that just opened, then run ./setup.sh again."
fi

[ -x macdeck ] || { echo "Building macdeck..."; swiftc -O macdeck.swift -o macdeck; }
[ -x iphonebatt ] || { echo "Building iphonebatt..."; clang -O2 -framework CoreFoundation iphonebatt.c -o iphonebatt; }
if [ ! -f config.json ] && [ -t 0 ]; then
  /usr/bin/python3 -B configure.py || echo "Using the standard tiles. Change them any time with: python3 configure.py"
fi
[ -f config.json ] || cp config.example.json config.json
echo "Checking..."
/usr/bin/python3 -B -I test_server.py >/dev/null || stop "The self-check failed. Run: python3 test_server.py"

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
for _ in 1 2 3 4 5 6 7 8 9 10; do lsof -nP -iTCP:8765 -sTCP:LISTEN >/dev/null 2>&1 || break; sleep 1; done
! lsof -nP -iTCP:8765 -sTCP:LISTEN >/dev/null 2>&1 || stop "Port 8765 is in use. Is python3 server.py still running? Stop it, then run ./setup.sh again."

mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
/usr/bin/python3 - "$DECK" "$HOME" "$PLIST" <<'PY'
import sys
from xml.sax.saxutils import escape
deck, home, out = sys.argv[1:]
text = open("com.macdeck.server.plist").read().replace("__DECK__", escape(deck)).replace("__HOME__", escape(home))
open(out, "w").write(text)
PY
launchctl bootstrap "gui/$(id -u)" "$PLIST"

ADDRESS=$(/usr/bin/python3 -B -c 'import server; print("http://%s:%d/%s/" % (server.lan_ip(), server.PORT, server.TOKEN))')
for _ in 1 2 3 4 5 6 7 8 9 10; do curl -s -o /dev/null -m 2 "$ADDRESS" && UP=1 && break; sleep 1; done
[ "${UP:-}" ] || stop "The deck did not start. Look in ~/Library/Logs/macdeck.log"

printf %s "$ADDRESS" | pbcopy
NAME=$(scutil --get LocalHostName 2>/dev/null || true)

cat <<MSG

Mac Deck is running, and will start by itself at every login.

On the iPhone (same Wi-Fi), open this address in Safari, then Share > Add to Home Screen:

  $ADDRESS

It is copied: paste it into a note or message to yourself to get it onto the phone.
If your Mac's network address changes a lot, use this one instead:

  http://$NAME.local:8765/${ADDRESS#http://*/}

Treat it like a password: anyone on your Wi-Fi who has it can use the deck.
Change your tiles any time with: python3 configure.py
Next: "Mac permissions" in README.md.
MSG
