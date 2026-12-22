#!/usr/bin/env python3
"""Choose the deck's tiles by answering a few questions; writes config.json. Run: python3 configure.py"""
import json, sys
from pathlib import Path

from server import ACTIONS, APPS, HERE, check_config

COLUMNS = [("Work", ["Terminal", "Claude", "Antigravity"]), ("Browse", ["Chrome", "Safari"]), ("Email", ["Mail", "Outlook", "Gmail"]),
           ("Chat & Music", ["WhatsApp", "YouTube Music", "Gemini"]), ("System", ["Finder", "Activity Monitor", "System Settings"])]
ICONS = {"doc": "📄", "star": "⭐️", "music": "🎵", "play": "▶️", "bubble": "💬", "people": "👥", "globe": "🌐", "clock": "🕐",
         "cap": "🎓", "book": "📖", "folder": "📁", "home": "🏠", "plane": "✈️", "rocket": "🚀", "terminal": "⌨️", "gem": "💎", "link": "🔗"}
COLORS = {"blue": "#60a5fa", "teal": "#2dcddc", "green": "#3ed67e", "yellow": "#facc5a", "orange": "#f08c68", "red": "#fa7080",
          "purple": "#b290ff", "grey": "#acb8cc"}

RAIL = {"vol-down": "Volume down", "vol-up": "Volume up", "lock": "Lock the Mac", "dnd": "Do Not Disturb", "desktop": "Show the desktop"}


def installed(app):
    return any((Path(d).expanduser() / (app + ".app")).exists() for d in
               ("/Applications", "~/Applications", "/Applications/Utilities", "/System/Applications", "/System/Applications/Utilities",
                "/System/Library/CoreServices"))


def available(t):
    """Is this tile's app on this Mac? Websites need Chrome."""
    spec = APPS[t] if isinstance(t, str) else ["-a", t["app"]] if "app" in t else "https"
    return installed("Google Chrome" if isinstance(spec, str) else spec[1])


def tile_name(t):
    return t if isinstance(t, str) else t["name"]


def pick(ask, title, options):
    """One of `options` by number or name."""
    print("  " + "   ".join("%d %s" % (i, o) for i, o in enumerate(options, 1)))
    while True:
        a = ask("  %s [1]: " % title).strip().lower() or "1"
        hit = [o for i, o in enumerate(options, 1) if a == str(i) or a == o.split()[-1].lower()]
        if hit:
            return hit[0].split()[-1]
        print("  Type a number from 1 to %d." % len(options))


def own_tile(ask, have):
    """Ask for an app or website that isn't built in. None if the person changes their mind."""
    while True:
        what = ask("  App name, website starting with https://, or the word links for a page of links (Enter to skip): ").strip()
        if not what:
            return None
        if what.lower() == "links":
            t = {"name": ask("  Name on the tile [Links]: ").strip() or "Links", "links": {}}
            while True:
                n = ask("  Name of link %d (Enter when done): " % (len(t["links"]) + 1)).strip()
                if not n:
                    break
                t["links"][n] = ask("  Its address, starting with https://: ").strip()
            what = ""
        web = what.startswith("https://")
        guess = what.split("/")[2].replace("www.", "").split(".")[0].capitalize() if web else what
        if what and not web and not installed(what):
            print("  Note: I can't find %s in Applications. Check the spelling, or keep it if you'll install it later." % what)
        if what:
            t = {"name": ask("  Name on the tile [%s]: " % guess).strip() or guess, "url" if web else "app": what}
        t["icon"] = pick(ask, "Icon", ["%s %s" % (e, n) for n, e in ICONS.items()])
        t["color"] = COLORS[pick(ask, "Colour", list(COLORS))]
        try:
            check_config({"groups": [{"name": "x", "tiles": [t]}]})
            if t["name"] in have:
                raise ValueError(t["name"] + " is already on the deck")
            return t
        except ValueError as e:
            print("  %s. Try again." % e)


def yes(ask, question, default):
    a = ask("%s [%s]: " % (question, "Y/n" if default else "y/N")).strip().lower()
    return a.startswith("y") if a else default


def numbers(ask, question, options, default, most, plus=False):
    """Several of `options` (a list) by number, in the order typed. Returns (chosen, whether + was typed)."""
    shown = " ".join(str(options.index(t) + 1) for t in default) or "none"
    while True:
        words = ask("  %s [%s]: " % (question, shown)).replace(",", " ").replace("+", " + ").split() or shown.replace("none", "0").split()
        ok = all(w == "0" or w == "+" and plus or w.isdigit() and 1 <= int(w) <= len(options) for w in words)
        got = [options[int(w) - 1] for w in words if ok and w not in ("+", "0")]
        if ok and len(set(words)) == len(words) and len(got) + ("+" in words) <= most:
            return got, "+" in words
        print("  Use numbers from the list, each once, and at most %d." % most)


def looks(ask, groups):
    """Rename columns; change a tile's name, icon or colour."""
    for g in groups:
        g["name"] = ask("  Name of the column %s [%s]: " % (g["name"], g["name"])).strip() or g["name"]
    while True:
        want = ask("  Change how a tile looks? Type its name (Enter to go on): ").strip().lower()
        if not want:
            return
        spot = [(g["tiles"], i) for g in groups for i, t in enumerate(g["tiles"]) if tile_name(t).lower() == want]
        if not spot:
            print("  That tile isn't on the deck: " + ", ".join(tile_name(t) for g in groups for t in g["tiles"]))
            continue
        tiles, i = spot[0]
        t = dict(tiles[i]) if isinstance(tiles[i], dict) else {"name": tiles[i]}
        label = ask("  Text under the icon, up to 12 letters (Enter keeps it): ").strip()
        if label:
            t["label"] = label
        t["icon"] = pick(ask, "Icon", ["%s %s" % (e, n) for n, e in ICONS.items()])
        t["color"] = COLORS[pick(ask, "Colour", list(COLORS))]
        try:
            check_config({"groups": [{"name": "x", "tiles": [t]}]})
            tiles[i] = t
        except ValueError as e:
            print("  %s. Not changed." % e)


def choose(base, first, ask=input):
    """Questions -> settings. `base` is the current config; `first` means no config yet, so installed apps are suggested."""
    now = {g["name"]: g["tiles"] for g in base["groups"]}
    names = list(now) + [n for n, _ in COLUMNS if n not in now]
    placed, groups = set(), []
    on_now = {tile_name(t) for ts in now.values() for t in ts}
    print("\nEach question is one column on the deck, with up to 4 tiles.")
    for col in names:
        mine = now.get(col, [])  # built-in tiles stay in the column they are in now
        opts = mine + [t for t in dict(COLUMNS).get(col, []) if t not in mine and t not in on_now]
        opts = [t for t in opts if tile_name(t) not in placed]
        if not opts or len(groups) == 6:
            continue
        want = [t for t in opts if (available(t) and not (isinstance(t, dict) and "links" in t) if first else t in mine)][:4]
        print("\n%s" % col)
        for i, t in enumerate(opts, 1):
            print("  %d  %s%s" % (i, tile_name(t), "" if available(t) else "  (not on this Mac)"))
        tiles, more = numbers(ask, "Which ones? Numbers in the order you want, + to add your own, 0 for none", opts, want, 4, plus=True)
        placed |= {tile_name(t) for t in tiles}
        while more and len(tiles) < 4:
            t = own_tile(ask, placed | set(APPS))
            if t:
                tiles.append(t)
                placed.add(t["name"])
            more = t is not None and len(tiles) < 4 and yes(ask, "  Add another one here?", False)
        if tiles:
            groups.append({"name": col, "tiles": tiles})
    out = dict(base, groups=groups)
    print()
    out["whatsapp_send"] = "WhatsApp" in placed and yes(
        ask, "Let the phone type and send WhatsApp messages? Anyone with the deck's address could send as you", base.get("whatsapp_send", False))
    while True:
        low = ask("Warn when the iPhone battery is below what percent? [%d]: " % base.get("low_battery", 30)).strip().rstrip("%")
        if not low:
            break
        if low.isdigit() and 1 <= int(low) <= 99:
            out["low_battery"] = int(low)
            break
        print("Type a number from 1 to 99.")
    if not yes(ask, "Set the extras too: right-hand buttons, folders, column names, looks, emoji?", False):
        return out
    print("\nRight-hand buttons")
    keys = list(ACTIONS)
    for i, k in enumerate(keys, 1):
        print("  %d  %s" % (i, RAIL[k]))
    out["rail"] = numbers(ask, "Which ones, from top to bottom?", keys, base.get("rail", keys), 5)[0] or base.get("rail", keys)
    if placed & {"Terminal", "Claude", "Antigravity"}:
        old = base.get("folders", [])
        print("\nFolders shown as buttons in Terminal, Claude and Antigravity. ~/Projects/* means every folder inside.")
        a = ask("  Folders, separated by commas, 0 for none [%s]: " % (", ".join(old) or "none")).strip()
        out["folders"] = [] if a == "0" else [f.strip() for f in a.split(",") if f.strip()] or old
    if out["whatsapp_send"]:
        a = ask("\n  Emoji or short phrases for WhatsApp, separated by commas (Enter keeps the current ones): ").strip()
        if a:
            out["emoji"] = [e.strip() for e in a.split(",") if e.strip()]
    print("\nLooks")
    looks(ask, groups)
    return out


def main():
    target = HERE / "config.json"
    first = not target.exists()
    try:
        base = json.loads((HERE / "config.example.json" if first else target).read_text())
        check_config(base)
    except ValueError as e:
        sys.exit("config.json has a mistake: %s. Fix it, or delete it to start over." % e)
    try:
        while True:
            new = choose(base, first)
            try:
                check_config(new)
            except ValueError as e:
                print("\nThat can't work: %s. Let's go again." % e)
                continue
            print("\nYour deck:")
            for g in new["groups"]:
                print("  %-13s %s" % (g["name"], ", ".join(tile_name(t) for t in g["tiles"])))
            if yes(input, "\nSave this?", True):
                break
    except (EOFError, KeyboardInterrupt):
        sys.exit("\nNothing was changed.")
    if not first:
        (HERE / "config.backup.json").write_text(target.read_text())
    target.write_text(json.dumps(new, indent=2, ensure_ascii=False) + "\n")
    print("Saved to config.json%s. The phone updates within seconds." % ("" if first else " (the old one is config.backup.json)"))


if __name__ == "__main__":
    main()
