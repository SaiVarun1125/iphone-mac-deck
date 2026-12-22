#!/usr/bin/env python3
"""Mac Deck server: serves the iPhone deck page and runs a fixed allowlist of Mac actions.

Run:      python3 server.py            (DECK_DRY=1 logs actions instead of running them)
Security: every URL lives under a secret token path; only the apps/actions below can run,
          never arbitrary commands. LAN only: do not port-forward this.
"""
import hashlib, json, os, re, secrets, shlex, socket, struct, subprocess, sys, threading, time, urllib.request, zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

HERE = Path(__file__).resolve().parent
PORT = int(os.environ.get("DECK_PORT", "8765"))
DRY = os.environ.get("DECK_DRY") == "1"
REMIND_S = 600              # repeat the Mac-side reminder every 10 min while low and unplugged
CHROME = "Google Chrome"

# built-in tiles: name -> `open` arguments or a web address (its open Chrome tab is reused)
APPS = {
    "Antigravity": ["-a", "Antigravity IDE"],
    "Terminal": ["-a", "Terminal"],
    "Claude": ["-a", "Claude"],
    "Chrome": ["-a", CHROME],
    "Safari": ["-a", "Safari"],
    "Mail": ["-a", "Mail"],
    "Outlook": ["-a", "Microsoft Outlook"],
    "Gmail": "https://mail.google.com/",
    "WhatsApp": ["-a", "WhatsApp", "whatsapp://"],  # the link makes it show its window even if it was closed
    "YouTube Music": "https://music.youtube.com/",
    "Gemini": "https://gemini.google.com/",
    "Finder": ["-a", "Finder"],
    "Activity Monitor": ["-a", "Activity Monitor"],
    "System Settings": ["-a", "System Settings"],
}


def _vol(delta):  # AppleScript has no min()/max(), so clamp with ifs
    return ["osascript",
            "-e", "set v to (output volume of (get volume settings)) + %d" % delta,
            "-e", "if v < 0 then set v to 0",
            "-e", "if v > 100 then set v to 100",
            "-e", "set volume output volume v"]


HELPER = str(HERE / "macdeck")  # the one program that needs Accessibility; see macdeck.swift


def _volkey(name, delta):  # presses the media key; without permission it falls back to a silent volume change
    return ["sh", "-c", shlex.quote(HELPER) + " " + name + " || " + shlex.join(_vol(delta))]


DND_SHORTCUT = "Mac Deck DND"  # made once by hand in the Shortcuts app; macOS gives other programs no Do Not Disturb switch
ACTIONS = {
    "vol-down": _volkey("down", -6),
    "vol-up": _volkey("up", 6),
    "lock": ["pmset", "displaysleepnow"],   # locks if "require password" is immediate
    "dnd": ["shortcuts", "run", DND_SHORTCUT],
    # Finder first (leaves a full-screen app), then macOS's own Show Desktop
    "desktop": [["osascript", "-e", 'tell application "Finder" to activate', "-e", "delay 0.6"],
                ["open", "-a", "Mission Control", "--args", "1"]],
}

TAB_SCRIPT = """on run argv
	set {theURL, prefix, navigate} to {item 1 of argv, item 2 of argv, item 3 of argv}
	tell application "Google Chrome"
		repeat with w in windows
			set i to 0
			repeat with t in tabs of w
				set i to i + 1
				if URL of t starts with prefix then
					if navigate is "1" and URL of t is not theURL then set URL of t to theURL
					set active tab index of w to i
					set index of w to 1
					activate
					return
				end if
			end repeat
		end repeat
		activate
		if (count of windows) is 0 then
			make new window
			set URL of active tab of window 1 to theURL
		else
			tell window 1 to make new tab with properties {URL:theURL}
		end if
	end tell
end run"""


def ch(url, navigate=True, exact=False):
    """Show url in Chrome, reusing the tab already on that site (or, if exact, on that very page) instead of
    opening another. navigate=False only brings the tab forward, so tapping a tile never restarts a song."""
    u = urlsplit(url)
    return ["osascript", "-e", TAB_SCRIPT, url, url if exact else "%s://%s/" % (u.scheme, u.netloc), "1" if navigate else "0"]


FOLDER_SCRIPT = """on run argv
	set p to (POSIX file (item 1 of argv)) as text -- text, not alias: only Finder touches the folder, so no file permission is needed
	tell application "Finder"
		set f to folder p
		if (count of Finder windows) is 0 then
			open f
		else
			set target of front Finder window to f
		end if
		activate
	end tell
end run"""


def folder(p):
    """Show a folder in the Finder window that is already open, instead of adding a tab each time."""
    return ["osascript", "-e", FOLDER_SCRIPT, str(p)]


_CACHE = {}


def chrome_rows(kind):
    """[(label, command)] for 'bookmarks' (bar + one folder level) or 'tabs' (every open tab), read from Chrome via
    AppleScript (needs Automation permission for Chrome, not Full Disk Access). Cached 20 s so a button press
    resolves to the same list the phone just showed."""
    if DRY:
        return []
    hit = _CACHE.get(kind)
    if hit and time.time() - hit[0] < 20:
        return hit[1]
    body = {"bookmarks": ('repeat with b in bookmark items of bookmarks bar\nset out to out & (title of b) & (ASCII character 9) & (URL of b) & linefeed\nend repeat\n'
                          'repeat with f in bookmark folders of bookmarks bar\nrepeat with b in bookmark items of f\n'
                          'set out to out & (title of b) & (ASCII character 9) & (URL of b) & linefeed\nend repeat\nend repeat'),
            "tabs": ('set wi to 0\nrepeat with w in windows\nset wi to wi + 1\nset ti to 0\nrepeat with t in tabs of w\nset ti to ti + 1\n'
                     'set out to out & (title of t) & (ASCII character 9) & wi & "," & ti & linefeed\nend repeat\nend repeat')}[kind]
    try:
        p = subprocess.run(["osascript", "-e", 'tell application "Google Chrome"\nset out to ""\n' + body + '\nreturn out\nend tell'],
                           capture_output=True, text=True, timeout=15)
    except subprocess.TimeoutExpired:
        return []
    rows = []
    for line in p.stdout.splitlines():
        label, _, val = line.rpartition("\t")
        if kind == "bookmarks" and val.startswith(("http://", "https://")):
            rows.append((label or val, ch(val, exact=True)))
        elif kind == "tabs" and re.fullmatch(r"\d+,\d+", val):
            w, t = val.split(",")
            rows.append((label or "(untitled)", ["osascript", "-e", 'tell application "Google Chrome"', "-e", "activate",
                                                 "-e", "set active tab index of window %s to %s" % (w, t),
                                                 "-e", "set index of window %s to 1" % w, "-e", "end tell"]))
    if rows:  # don't cache a failure, so approving the permission works immediately
        _CACHE[kind] = (time.time(), rows[:60])
    return rows[:60]


def media_key(name):
    """Play/next/previous as the real media keys: they reach whatever is playing, without any Chrome setting."""
    return [HELPER, name]


# Runs argv 2 as JavaScript in every open tab whose address starts with argv 1, one result per line.
# Needs Chrome > View > Developer > Allow JavaScript from Apple Events (off by default).
TAB_JS = """on run argv
	set out to ""
	tell application "Google Chrome"
		repeat with w in windows
			repeat with t in tabs of w
				if URL of t starts with (item 1 of argv) then set out to out & (execute t javascript (item 2 of argv)) & linefeed
			end repeat
		end repeat
	end tell
	return out
end run"""
# Chrome runs this apart from the page's own scripts: it sees the page, but not the player's functions. So read the
# visible bar, and skip by the difference (the video clock can run on across several songs). id = hash of title + length.
SONG_JS = ("(function(){var q=function(x){return document.querySelector('ytmusic-player-bar '+x)},v=document.querySelector('video'),"
           "b=q('#progress-bar'),t=q('.title');if(!v||!b||!t)return '';t=t.textContent.trim();"
           "var at=+b.getAttribute('aria-valuenow'),len=+b.getAttribute('aria-valuemax'),h=0,s=t+len;"
           "for(var i=0;i<s.length;i++)h=(h*31+s.charCodeAt(i))>>>0;var id=h.toString(36);%s})()")
NOW_JS = SONG_JS % ("var y=q('.byline');return JSON.stringify({id:id,title:t,by:y?y.textContent.split('\u2022')[0].trim():'',"
                    "at:at,len:len,on:!v.paused})")
SEEK_JS = SONG_JS % "if(id==='%s')v.currentTime+=%d-at;return ''"


def tab_js(prefix, js):
    if DRY:
        return True, ""
    try:
        p = subprocess.run(["osascript", "-e", TAB_JS, prefix, js], capture_output=True, text=True, timeout=8)
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)
    return p.returncode == 0, p.stdout if p.returncode == 0 else p.stderr


def ytm_js(js):
    return tab_js("https://music.youtube.com/", js)


# Lists read from a signed-in tab: panel -> (page to open if there is no tab, link prefix, allowed link, id prefix, script).
# Each script returns [[name, link part], ...]. ponytail: tied to today's page layouts; if a list goes empty, fix its script.
_PAIRS = "return JSON.stringify([].slice.call(document.querySelectorAll('%s')).map(function(a){return [a.textContent.trim(),a.getAttribute('href')]}))"
SITES = {
    "Claude Chats": ("https://claude.ai/recents", "https://claude.ai", r"/chat/[0-9a-f-]{36}", "lc",
                     "(function(){" + _PAIRS % 'a[href^="/chat/"]' + "})()"),
    "Gemini Chats": ("https://gemini.google.com/app", "https://gemini.google.com", r"/app/[0-9a-f]{8,40}", "lc",
                     "(function(){" + _PAIRS % 'a[href*="/app/"]' + "})()"),
    # Gmail loads the labels under "More" only once it is opened, so open it the first time and read on the next try.
    "Gmail Labels": ("https://mail.google.com/mail/u/0/#inbox", "https://mail.google.com/mail/u/0/#", r"[^\s\"'<>\\]{1,300}", "lg",
                     "(function(){var n=[].slice.call(document.querySelectorAll('[role=navigation]')),d=document.documentElement;"
                     "var q=function(s){return n.reduce(function(o,e){return o.concat([].slice.call(e.querySelectorAll(s)))},[])};"
                     "var more=q('[role=button]').filter(function(b){return b.textContent.trim()==='More'});"
                     "if(more.length&&!d.dataset.deckMore){d.dataset.deckMore=1;more.forEach(function(b){b.click()});return ''}"
                     "return JSON.stringify(q('a[href*=\"#\"]').map(function(a){var p=a.getAttribute('href').split('#')[1],"
                     "t=(a.getAttribute('aria-label')||a.textContent).trim().replace(/ has menu$/,'').replace(/ [0-9,]+ unread$/,'');"
                     "if(p.indexOf('label/')===0){try{t=decodeURIComponent(p.slice(6).replace(/\\+/g,' '))}catch(e){}}return [t,p]}))})()"),
}
GMAIL_FIXED = {"inbox", "starred", "sent", "drafts"}  # already on the Gmail panel


def parse_links(out, allowed):
    """[(name, link)] from the scripts' output: known link shapes only, first name wins, no repeats."""
    seen = {}
    for line in out.splitlines():
        try:
            for name, link in json.loads(line):
                if name and re.fullmatch(allowed, link) and link not in GMAIL_FIXED:
                    seen.setdefault(link, " ".join(str(name).split())[:60])
        except (ValueError, TypeError):
            pass
    return [(n, l) for l, n in seen.items()][:60]


def site_rows(kind):
    """Buttons for a list read from Chrome. Opens the page first if no tab has it, and waits up to 8 s for it to load."""
    if DRY:
        return []
    page, prefix, allowed, tag, js = SITES[kind]
    hit = _CACHE.get(kind)
    if hit and time.time() - hit[0] < 20:
        return hit[1]
    opened, end = False, time.time() + 8
    while time.time() < end:
        ok, out = tab_js("/".join(prefix.split("/")[:3]) + "/", js)
        if not ok:
            return [("none", permission_hint(out)[:120] or "Couldn't read Chrome", ["true"])]
        found = parse_links(out, allowed)
        if found:
            rows = [(tag + hashlib.md5(l.encode()).hexdigest()[:8], n, ch(prefix + l)) for n, l in found]
            _CACHE[kind] = (time.time(), rows)
            return rows
        if not out.strip() and not opened:  # no tab, or Gmail's More was just opened
            opened = True
            run(ch(page, navigate=False))
        time.sleep(0.5)
    return []


def pick_song(out):
    """The playing tab's song, else the first tab with one loaded, else {}."""
    found = []
    for line in out.splitlines():
        try:
            d = json.loads(line)
            if re.fullmatch(r"[0-9a-z]{1,7}", d["id"]) and d["len"] > 0:
                found.append({"id": d["id"], "title": str(d["title"])[:120], "by": str(d["by"])[:80],
                              "at": int(d["at"]), "len": int(d["len"]), "on": d["on"] is True})
        except (ValueError, KeyError, TypeError):
            pass
    return next((d for d in found if d["on"]), found[0] if found else {})


def songs(q):
    """[(video id, title)] for a search, from YouTube's results page. [] if offline or the page layout changed."""
    if DRY:
        return []
    req = urllib.request.Request("https://www.youtube.com/results?" + urlencode({"search_query": q}),
                                 headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return parse_songs(r.read().decode("utf-8", "replace"))
    except (OSError, ValueError):
        return []


def parse_songs(page):
    m = re.search(r"var ytInitialData = (\{.*?\});</script>", page, re.S)
    out = []

    def walk(o):
        if isinstance(o, dict) and "videoRenderer" in o:
            v = o["videoRenderer"]
            try:
                if re.fullmatch(r"[\w-]{11}", v["videoId"]):
                    out.append((v["videoId"], v["title"]["runs"][0]["text"]))
            except (KeyError, IndexError, TypeError):
                pass
        elif isinstance(o, (dict, list)):
            for x in o.values() if isinstance(o, dict) else o:
                walk(x)
    walk(json.loads(m.group(1)) if m else {})
    return out[:11]


def contacts():
    """Pinned WhatsApp chats from contacts.json: {"Name": "+15551234567"}."""
    try:
        d = json.loads((HERE / "contacts.json").read_text())
    except (OSError, ValueError):
        return []
    out = []
    for name, num in d.items():
        digits = re.sub(r"\D", "", str(num))
        if digits and not name.startswith("_"):
            out.append((str(name)[:24], digits))
    return out


WA_OPEN = ["open", "-a", "WhatsApp", "whatsapp://"]


def wa_chats():
    """Names of the chats visible in WhatsApp's own list, newest first (needs Accessibility). Cached 20 s."""
    if DRY:
        return []
    hit = _CACHE.get("wa")
    if hit and time.time() - hit[0] < 20:
        return hit[1]
    try:
        p = subprocess.run([HELPER, "list"], capture_output=True, text=True, timeout=8)
    except (OSError, subprocess.SubprocessError):
        return hit[1] if hit else []
    names = list(dict.fromkeys(n for n in p.stdout.splitlines() if n))[:20]
    if not names:  # e.g. the New chat picker covers the list: keep showing the last one
        return hit[1] if hit else []
    _CACHE["wa"] = (time.time(), names)
    return names


def wa_items(names):
    """Chat names -> buttons. The id comes from the name, not the position: the order changes with every new
    message, and a tap must never open somebody else's chat."""
    return [("w" + hashlib.md5(n.encode()).hexdigest()[:8], n[:24], [WA_OPEN, [HELPER, "open", n]]) for n in names]


def term_run(shell_cmd):
    """Open a new Terminal window and run shell_cmd in it (needs Automation permission for Terminal).
    Only fixed strings and quoted folder paths from panel() ever reach here."""
    esc = shell_cmd.replace("\\", "\\\\").replace('"', '\\"')
    return ["osascript", "-e", 'tell application "Terminal" to do script "%s"' % esc,
            "-e", 'tell application "Terminal" to activate']


def wa_chat():
    if DRY:
        return "Test chat"
    try:
        return subprocess.run([HELPER, "chat"], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def wa_send(to, text):
    """Send text to the open chat. It goes in through stdin, so it never shows up in the process list or the log."""
    if DRY:
        return True, ""
    try:
        p = subprocess.run([HELPER, "send", to], input=text, capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return False, "Not sure it was sent: check WhatsApp on the Mac"
    return p.returncode == 0, p.stderr.strip()


def app_keys(app, mods, key):
    """Bring `app` forward, then press one shortcut (needs Accessibility). `app` is a fixed name from this file."""
    return [["open", "-a", app], [HELPER, "key", mods, key]]


def mail_box(prop):
    """Select a mailbox in Apple Mail (needs Automation permission for Mail)."""
    return [["open", "-a", "Mail"],
            ["osascript", "-e", "delay 0.5", "-e", 'tell application "Mail"',
             "-e", "if (count of message viewers) = 0 then make new message viewer",
             "-e", "set selected mailboxes of message viewer 1 to {%s}" % prop, "-e", "end tell"]]


def outlook_box(prop):
    """Select a folder in Microsoft Outlook (needs Automation permission for Outlook)."""
    return [["open", "-a", "Microsoft Outlook"],
            ["osascript", "-e", "delay 0.8", "-e", 'tell application "Microsoft Outlook"',
             "-e", "set selected folder to %s" % prop, "-e", "end tell"]]


def my_folders():
    """"folders" from config.json as existing paths; a last part of * means every folder inside."""
    out = []
    for f in cfg()["folders"]:
        p = Path(f).expanduser()
        try:
            found = sorted(p.parent.iterdir()) if p.name == "*" else [p]
        except OSError:
            found = []
        out += [d for d in found if d.is_dir() and not d.name.startswith(".") and str(d).isprintable() and d not in out]
    return out[:40]


def _panel(app):
    """Built-in buttons for a tile: [(id, label, command)], or None. Commands live here, never in the page."""
    h = Path.home()
    if app == "Chrome":
        items = [("tab", "New tab", ["open", "-a", CHROME, "chrome://newtab"]),
                 ("win", "New window", ["open", "-na", CHROME, "--args", "--new-window"]),
                 ("priv", "Private window", ["open", "-na", CHROME, "--args", "--incognito"])]
        return items + [("bms", "Bookmarks ›", ("nav", "Chrome Bookmarks")), ("tabs", "Open tabs ›", ("nav", "Chrome Tabs"))]
    if app in ("Chrome Bookmarks", "Chrome Tabs"):  # second level; ids are stable per list position within 20 s
        rows = chrome_rows("bookmarks" if app.endswith("marks") else "tabs")
        return [("r%d" % i, l[:24], c) for i, (l, c) in enumerate(rows)] or [("none", "Nothing found (allow Chrome in Automation)", ["true"])]
    if app in SITES:
        return site_rows(app) or [("none", "Nothing found. Sign in to this site in Chrome on the Mac", ["true"])]
    if app == "Finder":
        return [("home", "Home", folder(h)), ("desk", "Desktop", folder(h / "Desktop")),
                ("docs", "Documents", folder(h / "Documents")), ("dl", "Downloads", folder(h / "Downloads")),
                ("apps", "Applications", folder("/Applications"))]
    if app == "Claude":
        items = [("new", "New chat", ch("https://claude.ai/new")),
                 ("proj", "Projects", ch("https://claude.ai/projects")),
                 ("recent", "Recent chats ›", ("nav", "Claude Chats"))]
        return items + [("fd%d" % i, d.name[:24], folder(d)) for i, d in enumerate(my_folders())]
    if app == "Safari":  # menu shortcuts, so they need Accessibility permission
        def sk(key, mods):
            return app_keys("Safari", mods, key)
        return [("tab", "New tab", sk("t", "cmd")),
                ("win", "New window", sk("n", "cmd")),
                ("priv", "Private window", sk("n", "cmd+shift")),
                ("bm", "Bookmarks", sk("1", "cmd+opt")),
                ("read", "Reading List", sk("2", "cmd+opt")),
                ("hist", "History", sk("y", "cmd")),
                ("dl", "Downloads", sk("l", "cmd+opt"))]
    if app == "Activity Monitor":  # tabs are Command+1..5; needs Accessibility permission
        def am(n):
            return app_keys("Activity Monitor", "cmd", str(n))
        return [("cpu", "CPU", am(1)), ("mem", "Memory", am(2)), ("energy", "Energy", am(3)),
                ("disk", "Disk", am(4)), ("net", "Network", am(5)),
                ("find", "Search", app_keys("Activity Monitor", "cmd", "f"))]
    if app == "Antigravity":  # open a folder straight into the IDE; no permissions needed
        ide = ["open", "-a", "Antigravity IDE"]
        return [("fd%d" % i, d.name[:24], ide + [str(d)]) for i, d in enumerate(my_folders())] or [("app", "Open", ide)]
    if app == "System Settings":  # deep links into System Settings panes
        def pane(pid):
            return ["open", "x-apple.systempreferences:" + pid]
        return [("gen", "General", pane("com.apple.systempreferences.GeneralSettings")),
                ("vpn", "VPN", pane("com.apple.NetworkExtensionSettingsUI.NESettingsUIExtension")),
                ("focus", "Focus", pane("com.apple.Focus-Settings.extension")),
                ("wifi", "Wi-Fi", pane("com.apple.wifi-settings-extension")),
                ("bt", "Bluetooth", pane("com.apple.BluetoothSettings")),
                ("sound", "Sound", pane("com.apple.Sound-Settings.extension")),
                ("disp", "Displays", pane("com.apple.Displays-Settings.extension")),
                ("login", "Login Items", pane("com.apple.LoginItems-Settings.extension")),
                ("acc", "Device Control access", pane("com.apple.settings.PrivacySecurity.extension?Privacy_Accessibility")),
                ("auto", "Automation access", pane("com.apple.settings.PrivacySecurity.extension?Privacy_Automation")),
                ("fda", "Full Disk Access", pane("com.apple.settings.PrivacySecurity.extension?Privacy_AllFiles"))]
    if app == "Terminal":
        dirs = my_folders()
        start = "cd %s && " % shlex.quote(str(dirs[0])) if dirs else ""  # Claude Code starts in your first folder
        return [("new", "New window", term_run("")),
                ("claude", "Claude Code", term_run(start + "claude")),
                ("stop", "Stop (Ctrl+C)", app_keys("Terminal", "ctrl", "c")),
                ("clear", "Clear", app_keys("Terminal", "cmd", "k"))] + [
                ("fd%d" % i, d.name[:24], term_run("cd " + shlex.quote(str(d)))) for i, d in enumerate(dirs)]
    if app == "Mail":
        return [("inbox", "Inbox", mail_box("inbox")), ("draft", "Drafts", mail_box("drafts mailbox")),
                ("sent", "Sent", mail_box("sent mailbox")), ("junk", "Junk", mail_box("junk mailbox")),
                ("trash", "Trash", mail_box("trash mailbox")),
                ("new", "New email", ["open", "-a", "Mail", "mailto:"])]
    if app == "Outlook":
        return [("inbox", "Inbox", outlook_box("inbox")), ("draft", "Drafts", outlook_box("drafts")),
                ("sent", "Sent", outlook_box("sent items")), ("junk", "Junk", outlook_box("junk mail")),
                ("trash", "Deleted", outlook_box("deleted items")),
                ("new", "New email", ["open", "-a", "Microsoft Outlook", "mailto:"])]
    if app == "WhatsApp":
        items = [("new", "New chat", [WA_OPEN, [HELPER, "new"]]),
                 ("find", "Search", app_keys("WhatsApp", "cmd", "f"))]
        recent = wa_chats()
        return items + wa_items(recent) + [("c%d" % i, n, ["open", "-a", "WhatsApp", "whatsapp://send?phone=" + p])
                                           for i, (n, p) in enumerate(contacts()) if n not in recent]
    if app == "WhatsApp Chat":  # shown after a chat is opened: the page puts these emoji into its own message box
        return [("e%d" % i, e, ["true"]) for i, e in enumerate(cfg()["emoji"])]
    if app == "Gemini":
        return [("new", "New chat", ch("https://gemini.google.com/app")),
                ("recent", "Recent chats ›", ("nav", "Gemini Chats")),
                ("gems", "Gems", ch("https://gemini.google.com/gems/view"))]
    if app == "Gmail":
        base = "https://mail.google.com/mail/u/0/"
        return [("inbox", "Inbox", ch(base + "#inbox")), ("draft", "Drafts", ch(base + "#drafts")),
                ("sent", "Sent", ch(base + "#sent")), ("star", "Starred", ch(base + "#starred")),
                ("new", "Compose", ch(base + "?view=cm&fs=1")), ("labels", "Labels ›", ("nav", "Gmail Labels"))]
    if app == "YouTube Music Results":  # filled by api/search; tapping a song plays it in the YT Music tab
        q, found = _CACHE.get("songs", ("", []))
        return ([("v" + v, t[:44], ch("https://music.youtube.com/watch?v=" + v)) for v, t in found]
                + [("all", "Search page on the Mac", ch("https://music.youtube.com/search?" + urlencode({"q": q})))])
    if app == "YouTube Music":
        return [("prev", "Previous", media_key("prev")),
                ("play", "Play / Pause", media_key("play")),
                ("next", "Next", media_key("next")),
                ("home", "Home", ch("https://music.youtube.com/")),
                ("explore", "Explore", ch("https://music.youtube.com/explore")),
                ("lib", "Library", ch("https://music.youtube.com/library")),
                ("pod", "Podcasts", ch("https://music.youtube.com/search?q=podcasts"))]
    return None


def pinned(app):
    """Your own links for a tile from links.json: {"Claude": {"My project": "https://claude.ai/project/..."}}.
    https only, so a typo can't turn a button into something else."""
    try:
        d = json.loads((HERE / "links.json").read_text()).get(app, {})
    except (OSError, ValueError, AttributeError):
        return []
    if not isinstance(d, dict):
        return []
    return [(str(n)[:24], u) for n, u in d.items()
            if not str(n).startswith("_") and str(u).startswith("https://")][:40]


# After a button works in the key's panel, the deck moves to the value's panel; "back" goes one level up.
PANEL_NEXT = {"WhatsApp": "WhatsApp Chat", "YouTube Music Results": "YouTube Music"}
PANEL_BACK = {"WhatsApp Chat": "WhatsApp", "Chrome Bookmarks": "Chrome", "Chrome Tabs": "Chrome", "Claude Chats": "Claude", "Gemini Chats": "Gemini", "Gmail Labels": "Gmail", "YouTube Music Results": "YouTube Music"}


def panel(app):
    """A tile's buttons plus anything pinned in links.json. Only for tiles that are on the deck."""
    if not on_deck(app):
        return None
    links = cfg()["links"].get(app)
    items = _panel(app) if links is None else [("lk%d" % i, n, ch(u)) for i, (n, u, _) in enumerate(links)]
    pins = pinned(app)
    if items is None and not pins:
        return None
    return (items or []) + [("pl%d" % i, n, ch(u)) for i, (n, u) in enumerate(pins)]


def check_config(d):
    """Settings from config.json -> what the server and the page need. Raises ValueError saying what to fix."""
    def need(ok, why):
        if not ok:
            raise ValueError(why)

    def text(v, most):
        return isinstance(v, str) and 0 < len(v.strip()) <= most

    def keys(o, known, where):
        need(isinstance(o, dict), where + " must be { ... }")
        odd = [k for k in o if k not in known and not k.startswith("_")]
        need(not odd, "%s has an unknown setting: %s" % (where, ", ".join(odd)[:60]))

    def https(u):
        return isinstance(u, str) and re.fullmatch(r"https://[^\s/]+\S*", u) is not None

    def link(v):  # "https://..." or {"url": "https://...", "icon": "cap"}
        return (v.get("url"), v.get("icon")) if isinstance(v, dict) else (v, None)

    keys(d, ("groups", "rail", "low_battery", "emoji", "folders", "whatsapp_send"), "The file")
    groups, opens, links = [], {}, {}
    need(isinstance(d.get("groups"), list) and 1 <= len(d["groups"]) <= 6, "groups: list 1 to 6 groups")
    for g in d["groups"]:
        keys(g, ("name", "tiles"), "A group")
        need(text(g.get("name"), 16), "Each group needs a name of up to 16 letters")
        need(isinstance(g.get("tiles"), list) and 1 <= len(g["tiles"]) <= 4, g["name"] + ": list 1 to 4 tiles")
        tiles = []
        for t in g["tiles"]:
            t = {"name": t} if isinstance(t, str) else t
            keys(t, ("name", "label", "icon", "color", "app", "url", "links"), "A tile in " + g["name"])
            name = t.get("name")
            need(text(name, 24), "Each tile in %s needs a name of up to 24 letters" % g["name"])
            need(name not in opens, name + " is on the deck twice")
            need(name not in PANEL_BACK, name + " is a reserved name")
            kind = [k for k in ("app", "url", "links") if k in t]
            if name in APPS:
                need(not kind, name + " is built in, so it can't have its own " + "/".join(kind))
                opens[name] = APPS[name]
            else:
                need(len(kind) == 1, name + " is not built in: give it one of app, url or links")
                v = t[kind[0]]
                if kind == ["app"]:
                    need(text(v, 100), name + ": app must be an app's name")
                    opens[name] = ["-a", v]
                elif kind == ["url"]:
                    need(https(v), name + ": url must start with https://")
                    opens[name] = v
                else:
                    need(isinstance(v, dict) and 1 <= len(v) <= 40 and all(text(n, 24) and https(link(u)[0]) and (link(u)[1] is None or text(link(u)[1], 20)) for n, u in v.items()),
                         name + ': links must look like {"Name": "https://..."}, names up to 24 letters')
                    opens[name], links[name] = None, [(n,) + link(u) for n, u in v.items()]
            need("label" not in t or text(t["label"], 12), name + ": label can be up to 12 letters")
            need("icon" not in t or text(t["icon"], 20), name + ": icon must be an icon's name")
            color = t.get("color")
            need(color is None or isinstance(color, str) and re.fullmatch("#[0-9a-fA-F]{6}", color), name + ": color must look like #fa7080")
            tiles.append({"app": name, "label": t.get("label"), "icon": t.get("icon"),
                          "color": color and ",".join(str(int(color[i:i + 2], 16)) for i in (1, 3, 5))})
        groups.append({"name": g["name"], "tiles": tiles})
    rail = d.get("rail", ["desktop", "vol-up", "vol-down", "dnd", "lock"])
    need(isinstance(rail, list) and rail and all(isinstance(a, str) and a in ACTIONS for a in rail) and len(set(rail)) == len(rail),
         "rail: choose from " + ", ".join(ACTIONS) + ", each once")
    low = d.get("low_battery", 30)
    need(type(low) is int and 1 <= low <= 99, "low_battery must be a number from 1 to 99")
    emoji = d.get("emoji", ["👍", "😂", "🙏", "❤️"])
    need(isinstance(emoji, list) and 1 <= len(emoji) <= 60 and all(text(e, 40) for e in emoji),
         "emoji: list 1 to 60 emoji or short phrases")
    folders = d.get("folders", [])
    need(isinstance(folders, list) and len(folders) <= 20 and all(text(f, 300) and f[:1] in "~/" for f in folders),
         "folders: list paths that start with ~/ or /")
    send = d.get("whatsapp_send", False)
    need(type(send) is bool, "whatsapp_send must be true or false")
    return {"groups": groups, "send": send, "folders": folders, "opens": opens, "links": links, "rail": rail, "low": low, "emoji": emoji, "problem": ""}


CONFIG = Path(os.environ.get("DECK_CONFIG") or HERE / "config.json")
_cfg = (None, None)  # (file bytes, checked settings)


def cfg():
    """Current settings. Edits apply without a restart; a mistake keeps the last good ones and is shown on the phone."""
    global _cfg
    example = HERE / "config.example.json"
    try:
        raw = CONFIG.read_bytes()
    except OSError:
        raw = example.read_bytes()
    old_raw, good = _cfg
    if raw != old_raw:
        try:
            good = check_config(json.loads(raw))
        except ValueError as e:  # includes broken JSON and bad text encoding
            why = "line %d: %s" % (e.lineno, e.msg) if isinstance(e, json.JSONDecodeError) else str(e)[:160]
            print("[config]", why, flush=True)
            good = dict(good or check_config(json.loads(example.read_bytes())), problem="config.json: " + why)
        _cfg = (raw, good)
    return good


def on_deck(app):
    if app == "WhatsApp Chat" and not cfg()["send"]:
        return False
    return PANEL_BACK.get(app, app) in cfg()["opens"]


def page():
    """deck.html with the settings filled in, and the version that tells open decks to reload."""
    c = cfg()
    js = json.dumps({k: c[k] for k in ("groups", "rail", "low", "problem")}).replace("<", "\\u003c")  # can't close the script tag
    html = (HERE / "deck.html").read_bytes().replace(b"/*CONFIG*/null", js.encode(), 1)
    return html, hashlib.md5(html + BOOT).hexdigest()[:8]


# these belong to one tile: no tile, no access
OWNER = {"api/chat": "WhatsApp Chat", "api/send": "WhatsApp Chat", "api/now": "YouTube Music", "api/seek": "YouTube Music",
         "api/search": "YouTube Music"}


token_file = HERE / ".token"
if not token_file.exists():
    token_file.write_text(secrets.token_urlsafe(16))
    token_file.chmod(0o600)
TOKEN = token_file.read_text().strip()

batt = {"level": None, "charging": False, "ts": None, "notified": 0.0}
lock = threading.Lock()
SEEN = {}  # client ip -> last time it polled


def run(cmd):
    """Return (ok, message). cmd is one argv list, or a list of argv lists run in order. Dry mode only logs."""
    if cmd and isinstance(cmd[0], list):
        for c in cmd:
            ok, msg = run(c)
            if not ok:
                return ok, msg
        return True, ""
    if DRY:
        print("[dry]", cmd, flush=True)
        return True, ""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    except Exception as e:  # timeout / missing binary
        return False, str(e)
    if r.returncode != 0:
        print("[fail]", cmd[:2], (r.stderr or "").strip(), flush=True)
    return r.returncode == 0, (r.stderr or "").strip()


def permission_hint(msg):
    """Turn a macOS permission error into something readable on the iPhone."""
    if "assistive" in msg or "1002" in msg:
        return "Mac: allow macdeck in Privacy & Security > Device Control and Data Access (Accessibility before macOS 27)"
    if "timed out" in msg:  # a permission question on the Mac holds the command until it is answered
        return "Look at the Mac: if it asks for permission, allow it, then tap again"
    if "-1743" in msg or "not authorized" in msg:
        return "Mac: allow Automation in Privacy & Security"
    if "JavaScript" in msg:
        return "To see the song and skip through it, in Chrome on the Mac: View > Developer > Allow JavaScript from Apple Events"
    if "chat not on screen" in msg or "no chat list" in msg:
        return "Open WhatsApp's chat list on the Mac and scroll it to the top"
    return ""


def notify_low(level):
    run(["osascript", "-e",
         'display notification "iPhone deck is at %d%%. Plug it in." with title "Mac Deck" sound name "Sosumi"' % level])


def reminder_loop():
    while True:
        time.sleep(30)
        with lock:
            due = (batt["level"] is not None and batt["level"] < cfg()["low"] and not batt["charging"]
                   and time.time() - batt["notified"] >= REMIND_S)
            level = batt["level"]
            if due:
                batt["notified"] = time.time()
        if due:
            notify_low(level)


def set_battery(level, charging):
    with lock:
        batt.update(level=level, charging=charging, ts=time.time())
        if charging:
            batt["notified"] = 0.0
        fire = level < cfg()["low"] and not charging and time.time() - batt["notified"] >= REMIND_S
        if fire:
            batt["notified"] = time.time()
    if fire:
        notify_low(level)


def parse_batt(out):
    """'84 1' from ./iphonebatt -> (84, True); anything else -> None."""
    m = re.fullmatch(r"(\d{1,3}) ([01])", out.strip())
    return (int(m.group(1)), m.group(2) == "1") if m and int(m.group(1)) <= 100 else None


def device_battery_loop():
    """Read the iPhone's battery straight from the phone every minute (USB, or Wi-Fi if Finder's Wi-Fi sync is on).
    When no iPhone answers, the last value stays, so reports from the Shortcut keep working."""
    seen = None
    while True:
        try:
            got = parse_batt(subprocess.run([str(HERE / "iphonebatt")], capture_output=True, text=True, timeout=20).stdout)
        except (OSError, subprocess.SubprocessError):
            got = None
        if (got is not None) != seen:  # log only changes
            seen = got is not None
            print("[battery]", "reading from iPhone" if seen else "no iPhone on USB or Wi-Fi sync", flush=True)
        if got:
            set_battery(*got)
        time.sleep(60)


def icon_png(size=180):
    """Home-screen icon: dark tile with four coloured squares (stdlib-only PNG)."""
    cols = [(77, 163, 255), (52, 211, 153), (251, 191, 36), (167, 139, 250)]
    pad, gap = size // 6, size // 14
    cell = (size - 2 * pad - gap) // 2
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            px = (11, 13, 17)
            for i, c in enumerate(cols):
                x0 = pad + (i % 2) * (cell + gap)
                y0 = pad + (i // 2) * (cell + gap)
                if x0 <= x < x0 + cell and y0 <= y < y0 + cell:
                    px = c
            rows += bytes(px)

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))


ICON = icon_png()
BOOT = str(time.time()).encode()  # part of the page version, so a server restart also refreshes open decks


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # One line per request, token hidden, state polls skipped so the log stays readable.
        line = (fmt % args).replace(TOKEN, "<token>")
        if "/api/now" in line or "/api/chat" in line:
            return
        if "/api/state" in line:  # the deck polls every 4 s: log only when a device (re)appears
            ip, now = self.client_address[0], time.time()
            if now - SEEN.get(ip, 0) > 60:
                print("[connected]", ip, flush=True)
            SEEN[ip] = now
            return
        ua = self.headers.get("User-Agent", "")
        print("[req]", self.client_address[0], line, "| iOS" if "iPhone" in ua else "", flush=True)

    def _send(self, code, body=b"", ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _route(self):
        """Return (subpath, query) if the URL carries our token, else None."""
        u = urlsplit(self.path)
        parts = u.path.split("/", 2)  # ['', token, rest]
        if len(parts) < 2 or not secrets.compare_digest(parts[1], TOKEN):
            return None
        return (parts[2] if len(parts) > 2 else None), parse_qs(u.query)

    def do_GET(self):
        r = self._route()
        if r is None:
            return self._send(404, b"not found", "text/plain")
        sub, q = r
        if sub in OWNER and not on_deck(OWNER[sub]):
            return self._send(404, {"error": "tile not on the deck"})
        if sub is None:  # /TOKEN -> /TOKEN/ so relative URLs resolve
            self.send_response(301)
            self.send_header("Location", "/%s/" % TOKEN)
            self.end_headers()
            return
        if sub == "":
            return self._send(200, page()[0], "text/html; charset=utf-8")
        if sub == "icon.png":
            return self._send(200, ICON, "image/png")
        if sub == "api/state":
            ver = page()[1]
            with lock:
                age = None if batt["ts"] is None else int(time.time() - batt["ts"])
                return self._send(200, {"mac": True, "battery": batt["level"],
                                        "charging": batt["charging"], "age": age, "ver": ver})
        if sub == "api/panel":
            items = panel(q.get("app", [""])[0])
            if items is None:
                return self._send(404, {"error": "no panel"})
            a = q.get("app", [""])[0]
            icons = {"lk%d" % i: x[2] for i, x in enumerate(cfg()["links"].get(a) or [])}
            return self._send(200, {"items": [{"id": i, "label": l, "icon": icons.get(i)} for i, l, _ in items],
                                    "next": PANEL_NEXT.get(a) if on_deck(PANEL_NEXT.get(a)) else None, "back": PANEL_BACK.get(a),
                                    "search": a.startswith("YouTube Music"), "compose": a == "WhatsApp Chat"})
        if sub == "api/chat":  # name of the chat open in WhatsApp, asked for only while the chat panel is open
            return self._send(200, {"name": wa_chat()})
        if sub == "api/now":  # song and position, asked for only while the YT Music panel is open
            ok, out = ytm_js(NOW_JS)
            return self._send(200, pick_song(out) if ok else {"hint": permission_hint(out) or "Can't read the song from Chrome"})
        if sub == "api/battery":  # GET form is easiest from iOS Shortcuts
            return self._battery(q.get("level", [""])[0], q.get("charging", [None])[0])
        self._send(404, b"not found", "text/plain")

    def do_POST(self):
        r = self._route()
        if r is None:
            return self._send(404, b"not found", "text/plain")
        sub, q = r
        if sub in OWNER and not on_deck(OWNER[sub]):
            return self._send(404, {"error": "tile not on the deck"})
        try:
            n = min(int(self.headers.get("Content-Length") or 0), 4096)
            data = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._send(400, {"error": "bad json"})
        if sub == "api/open":
            name = str(data.get("app"))
            opens = cfg()["opens"]
            if name not in opens:
                return self._send(400, {"error": "unknown app"})
            cmd = opens[name]
            if cmd is None:
                return self._send(200, {"ok": True, "error": ""})
            ok, msg = run(ch(cmd, navigate=False) if isinstance(cmd, str) else ["open"] + cmd)
            return self._send(200 if ok else 502, {"ok": ok, "error": "" if ok else permission_hint(msg) or name + " is not installed on the Mac"})
        if sub == "api/do":  # a button from an app's panel
            cmd = next((c for i, _, c in (panel(str(data.get("app"))) or []) if i == data.get("id")), None)
            if not cmd:
                return self._send(400, {"error": "unknown button"})
            if cmd[0] == "nav":  # ("nav", panel): just move the deck to another panel
                return self._send(200, {"ok": True, "next": cmd[1]})
            ok, msg = run(cmd)
            hint = "" if ok else permission_hint(msg)
            return self._send(200 if ok else 502, {"ok": ok, "hint": hint})
        if sub == "api/search":  # song search: the text only ever becomes a URL-encoded query
            text = str(data.get("q", "")).strip()[:100]
            if not text:
                return self._send(400, {"error": "empty search"})
            _CACHE["songs"] = (text, songs(text))
            return self._send(200, {"ok": True, "next": "YouTube Music Results"})
        if sub == "api/send":  # a WhatsApp message, to the chat whose name the phone was showing
            to, text = data.get("to"), data.get("text")
            if not isinstance(to, str) or not isinstance(text, str) or not to or len(to) > 200 or len(text) > 500:
                return self._send(400, {"error": "bad message"})
            text = " ".join(text.split())  # one line: a line break could act as Return
            if not text or any(ord(c) < 32 for c in to + text):
                return self._send(400, {"error": "bad message"})
            ok, msg = wa_send(to, text)
            return self._send(200 if ok else 502, {"ok": ok, "hint": "" if ok else permission_hint(msg) or msg[:120]})
        if sub == "api/seek":
            vid, to = str(data.get("id")), data.get("to")
            if not re.fullmatch(r"[0-9a-z]{1,7}", vid) or type(to) not in (int, float) or not 0 <= to < 86400:
                return self._send(400, {"error": "bad seek"})
            return self._send(200, {"ok": ytm_js(SEEK_JS % (vid, to))[0]})
        if sub == "api/action":
            name = str(data.get("name"))
            cmd = ACTIONS[name] if name in cfg()["rail"] else None
            if not cmd:
                return self._send(400, {"error": "unknown action"})
            ok, msg = run(cmd)
            hint = "" if ok or cmd != ACTIONS["dnd"] else 'Make the "%s" shortcut on the Mac first (see README)' % DND_SHORTCUT
            return self._send(200 if ok else 502, {"ok": ok, "hint": hint})
        if sub == "api/battery":
            return self._battery(data.get("level", ""), data.get("charging"))
        self._send(404, b"not found", "text/plain")

    def _battery(self, level, charging):
        m = re.search(r"\d+(\.\d+)?", str(level))
        if not m:
            return self._send(400, {"error": "level required"})
        lv = max(0, min(100, int(float(m.group()))))
        # charging omitted -> keep the last known value (lets a plain "report level" shortcut work)
        ch = batt["charging"] if charging is None else str(charging).strip().lower() in ("1", "true", "yes")
        set_battery(lv, ch)
        self._send(200, {"ok": True, "level": lv, "charging": ch})


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # no packet is sent
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


if __name__ == "__main__":
    bind = os.environ.get("DECK_BIND", "0.0.0.0")
    srv = ThreadingHTTPServer((bind, PORT), Handler)
    threading.Thread(target=reminder_loop, daemon=True).start()
    if not DRY:
        threading.Thread(target=device_battery_loop, daemon=True).start()
    ip = lan_ip()
    print("Mac Deck %s" % ("(DRY RUN) " if DRY else "running"))
    print("  iPhone URL : http://%s:%d/%s/" % (ip, PORT, TOKEN))
    print("  Shortcut   : http://%s:%d/%s/api/battery?level=<Battery Level>&charging=0|1" % (ip, PORT, TOKEN))
    sys.stdout.flush()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
