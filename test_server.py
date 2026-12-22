#!/usr/bin/env python3
"""Self-check: starts server.py in dry-run mode and asserts the security + battery logic. Run: python3 test_server.py"""
import json, os, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
PORT = 8799
import tempfile
CONF = tempfile.NamedTemporaryFile("w", suffix=".json")  # the example, with message sending switched on
CONF.write(json.dumps(dict(json.loads((HERE / "config.example.json").read_text()), whatsapp_send=True)))
CONF.flush()
env = dict(os.environ, DECK_DRY="1", DECK_BIND="127.0.0.1", DECK_PORT=str(PORT), DECK_CONFIG=CONF.name)
proc = subprocess.Popen([sys.executable, str(HERE / "server.py")], env=env, stdout=subprocess.PIPE, text=True)


def req(path, body=None):
    r = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, path),
                               data=None if body is None else json.dumps(body).encode(),
                               headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=5) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


try:
    proc.stdout.readline()  # wait for the banner
    time.sleep(0.3)
    tok = (HERE / ".token").read_text().strip()
    t = "/" + tok

    assert req("/")[0] == 404 and req("/wrongtoken/")[0] == 404, "token required"
    s, page = req(t + "/")
    assert s == 200 and b"Mac Deck" in page, "deck page served"
    for bad in ("/.token", "/icons/../.token", "/server.py"):
        assert req(t + bad)[0] == 404, "project files are never served: " + bad
    assert req(t + "/icon.png")[1][:4] == b"\x89PNG", "icon is a PNG"
    st0 = json.loads(req(t + "/api/state")[1])
    assert st0["battery"] is None, "no battery before first report"
    assert len(st0["ver"]) == 8, "page version reported so open decks can reload themselves"

    assert req(t + "/api/open", {"app": "Claude"})[0] == 200
    assert req(t + "/api/open", {"app": "rm -rf /"})[0] == 400, "allowlist enforced"
    assert req(t + "/api/action", {"name": "vol-up"})[0] == 200
    assert req(t + "/api/action", {"name": "sudo"})[0] == 400, "action allowlist enforced"

    for app in ("Chrome", "Finder", "Claude", "Gemini", "Gmail", "YouTube Music", "WhatsApp", "Mail", "Outlook", "Terminal", "System Settings",
                "Safari", "Activity Monitor", "Links", "WhatsApp Chat", "Claude Chats", "Gemini Chats", "Gmail Labels", "YouTube Music Results", "Chrome Bookmarks", "Chrome Tabs"):
        s, b = req(t + "/api/panel?app=" + app.replace(" ", "%20"))
        items = json.loads(b)["items"]
        assert s == 200 and items, "panel for " + app
        assert req(t + "/api/do", {"app": app, "id": items[0]["id"]})[0] == 200, "panel button runs: " + app
    assert req(t + "/api/panel?app=Nope")[0] == 404, "no panel for unknown apps"
    wa = json.loads(req(t + "/api/panel?app=WhatsApp")[1])
    assert wa["next"] == "WhatsApp Chat" and not any(i["label"] in ("😀", "👍") for i in wa["items"]), "contacts first"
    assert json.loads(req(t + "/api/panel?app=WhatsApp%20Chat")[1])["back"] == "WhatsApp", "chat panel goes back to contacts"
    s, b = req(t + "/api/do", {"app": "Chrome", "id": "bms"})
    assert s == 200 and json.loads(b)["next"] == "Chrome Bookmarks", "Chrome > Bookmarks navigates"
    assert req(t + "/api/do", {"app": "Chrome", "id": "../../x"})[0] == 400, "unknown panel button rejected"
    assert req(t + "/api/open", {"app": "Links"})[0] == 200
    assert req(t + "/api/open", {"app": "YouTube Music"})[0] == 200 and req(t + "/api/action", {"name": "desktop"})[0] == 200
    s, b = req(t + "/api/search", {"q": 'a" & song'})
    assert s == 200 and json.loads(b)["next"] == "YouTube Music Results", "song search leads to its results"
    assert req(t + "/api/send", {"to": "Test chat", "text": "hi\nthere"})[0] == 200
    for bad in ({"text": "hi"}, {"to": "", "text": "hi"}, {"to": "A", "text": " \n "}, {"to": "A", "text": "x" * 501}, {"to": ["A"], "text": "hi"}):
        assert req(t + "/api/send", bad)[0] == 400, "message needs a chat name and 1-500 characters"
    assert req(t + "/api/now")[1] == b"{}" and req(t + "/api/seek", {"id": "1abc9z", "to": 30})[0] == 200
    for bad in ({"id": "x');evil('", "to": 1}, {"id": "1abc9z", "to": "1"}, {"id": "1abc9z", "to": -1}, {"id": "1abc9z", "to": True}):
        assert req(t + "/api/seek", bad)[0] == 400, "seek takes only a song id and seconds"
    assert req(t + "/api/search", {"q": "  "})[0] == 400, "empty search rejected"

    assert req(t + "/api/battery?level=25&charging=1")[0] == 200
    assert req(t + "/api/battery?level=24")[0] == 200  # charging omitted -> keeps previous value
    assert json.loads(req(t + "/api/state")[1])["charging"] is True, "charging kept when omitted"
    assert req(t + "/api/battery?level=25&charging=0")[0] == 200
    st = json.loads(req(t + "/api/state")[1])
    assert st["battery"] == 25 and st["charging"] is False and st["age"] < 5
    assert req(t + "/api/battery", {"level": "19%", "charging": 1})[0] == 200  # POST + "19%" text
    st = json.loads(req(t + "/api/state")[1])
    assert st["battery"] == 19 and st["charging"] is True
    assert req(t + "/api/battery?level=abc")[0] == 400, "bad level rejected"
    sys.path.insert(0, str(HERE))
    assert req(t + "/api/panel?app=Antigravity")[0] == 404 and req(t + "/api/open", {"app": "Antigravity"})[0] == 400, "only tiles on the deck work"
    assert b"/*CONFIG*/" not in page and b'"YouTube Music"' in page, "settings reach the page"
    from server import check_config
    import server
    def bad(want, **ch_):
        try:
            check_config(dict({"groups": [{"name": "A", "tiles": ["Claude"]}]}, **ch_))
        except ValueError as e:
            assert want in str(e), str(e)
        else:
            raise AssertionError("accepted: " + want)
    def one(tile):
        return [{"name": "A", "tiles": [tile]}]
    bad("groups", groups=[]); bad("unknown", low=3); bad("1 to 99", low_battery=True); bad("rail", rail=["sudo"]); bad("rail", rail=[["lock"]])
    bad("not built in", groups=one("Nope")); bad("built in", groups=one({"name": "Claude", "app": "Evil"})); bad("reserved", groups=one({"name": "WhatsApp Chat", "app": "X"}))
    bad("https", groups=one({"name": "X", "url": "javascript:alert(1)"})); bad("links", groups=one({"name": "X", "links": {"a": "file:///etc"}}))
    bad("color", groups=one({"name": "X", "app": "Y", "color": "red;}"})); bad("twice", groups=[{"name": "A", "tiles": ["Claude", "Claude"]}])
    ok = check_config({"groups": one({"name": "</script>", "app": "Notes", "color": "#0a0b0c"})})
    assert ok["opens"] == {"</script>": ["-a", "Notes"]} and ok["groups"][0]["tiles"][0]["color"] == "10,11,12"
    with tempfile.TemporaryDirectory() as tmp:
        server.CONFIG = Path(tmp) / "c.json"
        assert "WhatsApp" in server.cfg()["opens"], "no config.json: the example is used"
        server.CONFIG.write_text(json.dumps({"groups": one({"name": "</script>", "app": "Notes"})}))
        assert not server.on_deck("WhatsApp Chat") and b'"</script>"' not in server.page()[0], "settings can't break out of the page"
        v = server.page()[1]
        server.CONFIG.write_text('{"groups": [}')
        assert list(server.cfg()["opens"]) == ["</script>"] and "line 1" in server.cfg()["problem"], "a typo keeps the last good settings"
        assert server.page()[1] != v, "open decks notice the change"
    bad("folders", folders=["-rf"])
    bad("links", groups=one({"name": "X", "links": {"a": {"url": "http://a.b"}}}))
    ok = check_config({"groups": one({"name": "X", "links": {"a": {"url": "https://a.b/", "icon": "cap"}, "c": "https://c.d/"}})})
    assert ok["links"]["X"] == [("a", "https://a.b/", "cap"), ("c", "https://c.d/", None)]
    import configure
    from server import ACTIONS
    assert all("        %s: " % i in page.decode() for i in configure.ICONS), "every icon offered exists on the page"
    configure.available = lambda t: t not in ("Outlook", "Antigravity")
    configure.installed = lambda a: True
    ex = json.loads((HERE / "config.example.json").read_text())
    def answers(*a, first=True, base=ex):
        it = iter(a)
        return configure.choose(base, first, ask=lambda q: next(it))
    import contextlib, io
    with contextlib.redirect_stdout(io.StringIO()):
        got = answers("", "2 1", "", "0", "9", "1 +", "Notes", "", "", "", "https://maps.example.com/x", "Maps", "globe", "3", "n", "250", "40", "n")
        kept = answers(*[""] * 7, first=False, base=got)
        cleared = answers("1", "0", "0", "0", "0", "", "", first=False)
    names = {g["name"]: [configure.tile_name(t) for t in g["tiles"]] for g in got["groups"]}
    assert names == {"Work": ["Terminal", "Claude", "Notes"], "Browse": ["Safari", "Chrome"], "Email": ["Mail", "Gmail"], "System": ["Finder", "Maps"]}, names
    assert got["groups"][-1]["tiles"][1] == {"name": "Maps", "url": "https://maps.example.com/x", "icon": "globe", "color": "#3ed67e"}
    assert got["low_battery"] == 40 and got["whatsapp_send"] is False and check_config(got) and kept["groups"] == got["groups"], "Enter keeps what you had"
    with contextlib.redirect_stdout(io.StringIO()):
        full = answers("+ 1", "links", "", "Wiki", "https://www.wikipedia.org/", "", "star", "red", "", "0", "0", "1", "0", "y", "",
                       "y", "5 3", "~/Code/*, ~/Notes", "👍, On my way", "Main", "", "nope", "terminal", "Shell", "rocket", "2", "")
        again = answers(*[""] * 9, first=False, base=full)
    assert [len(g["tiles"]) for g in cleared["groups"]] == [1]
    assert set(configure.RAIL) == set(ACTIONS) and check_config(full)
    assert full["rail"] == [list(ACTIONS)[4], list(ACTIONS)[2]] and full["folders"] == ["~/Code/*", "~/Notes"] and full["emoji"] == ["👍", "On my way"]
    assert full["groups"][0] == {"name": "Main", "tiles": [{"name": "Terminal", "label": "Shell", "icon": "rocket", "color": "#2dcddc"},
                                 {"name": "Links", "links": {"Wiki": "https://www.wikipedia.org/"}, "icon": "star", "color": "#fa7080"}]}, full["groups"]
    assert again["groups"] == full["groups"] and again["rail"] == full["rail"], "a renamed column survives running it again"
    bad("whatsapp_send", whatsapp_send="yes")
    server._cfg = (b"", check_config(json.loads((HERE / "config.example.json").read_text())))
    server.CONFIG = Path(CONF.name)
    assert server.on_deck("WhatsApp Chat")
    server.CONFIG = HERE / "config.example.json"
    assert server.on_deck("WhatsApp") and not server.on_deck("WhatsApp Chat"), "sending is off unless switched on"
    with tempfile.TemporaryDirectory() as tmp:
        for n in ("b's $(x)", "a", ".hidden"):
            (Path(tmp) / n).mkdir()
        server._cfg = (None, None)
        server.CONFIG = Path(tmp) / "c.json"
        server.CONFIG.write_text(json.dumps({"groups": one("Terminal"), "folders": [tmp + "/*", tmp + "/gone/*"]}))
        assert [d.name for d in server.my_folders()] == ["a", "b's $(x)"], "folders listed, hidden and missing ones skipped"
        script = server.panel("Terminal")[-1][2][2].split('do script "')[1][:-1].replace('\\"', '"').replace("\\\\", "\\")
        import shlex
        assert shlex.split(script) == ["cd", str(Path(tmp) / "b's $(x)")], "folder names are quoted for the shell: " + script
    from server import SITES, ch, parse_batt, parse_links, parse_songs, pick_song, wa_items
    assert parse_batt("84 1\n") == (84, True) and parse_batt("7 0") == (7, False), "iPhone reading parsed"
    assert parse_batt("") is None and parse_batt("101 0") is None and parse_batt("84") is None, "bad readings ignored"
    a, b = wa_items(["Mom", "Dad"]), wa_items(["Dad", "Mom"])
    assert a[0][0] == b[1][0] != a[1][0] and a[0][2][1][-1] == "Mom", "a chat keeps its button id when the order changes"
    vid = '{"videoRenderer":{"videoId":"%s","title":{"runs":[{"text":"Song"}]}}}'
    good = "var ytInitialData = {\"a\":[%s,%s]};</script>" % (vid % "4NRXx6U8ABQ", vid % "bad id")
    assert parse_songs(good) == [("4NRXx6U8ABQ", "Song")] and parse_songs("changed layout") == [], "only real song ids"
    assert ch("https://a.b/c?d")[-2:] == ["https://a.b/", "1"] and ch("https://a.b/c", exact=True)[-2] == "https://a.b/c", "tab reuse"
    tab = '{"id":"%s","title":"T","by":"B","at":3.7,"len":60,"on":%s}'
    two = tab % ("aaaaaa", "false") + "\n\n" + tab % ("bbbbbb", "true")
    assert pick_song(two)["id"] == "bbbbbb" and pick_song("\nmissing value\n") == {}, "the playing tab wins"
    from server import ACTIONS, APPS, HELPER, PANEL_NEXT, _panel
    sw = (HERE / "macdeck.swift").read_text()
    keys = [c for a in list(APPS) + list(PANEL_NEXT.values()) for _, _, cmd in (_panel(a) or []) if isinstance(cmd, list)
            for c in (cmd if isinstance(cmd[0], list) else [cmd]) if c[:2] == [HELPER, "key"]]
    assert len(keys) > 12 and all('"%s": ' % c[3] in sw and all('"%s": .mask' % m in sw for m in c[2].split("+")) for c in keys), "helper knows every shortcut"
    u = "/chat/" + "a" * 8 + "-1111-2222-3333-" + "b" * 12
    rows = json.dumps([["My  chat", u], ["My chat", u], ["Art", u + "?artifact=1"], ["Bad", "javascript:alert(1)"], ["", u]])
    assert parse_links(rows + "\n\nmissing value", SITES["Claude Chats"][2]) == [("My chat", u)], "only real chat links, once each"
    assert parse_links('[["Inbox","inbox"],["Work","label/Work"]]', SITES["Gmail Labels"][2]) == [("Work", "label/Work")]
    hint = server.permission_hint
    assert "Automation" in hint("Not authorized to send Apple events (-1743)") and "asks for permission" in hint("timed out after 10 seconds")
    assert hint("Unable to find application named 'X'") == "", "only a missing app is reported as not installed"
    print("all checks passed")
finally:
    proc.terminate()
