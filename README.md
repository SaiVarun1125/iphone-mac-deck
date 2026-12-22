# Mac Deck: turn an old iPhone into an always-on control panel for your Mac

The iPhone sits on a stand, sideways or upright, and shows your app tiles. Tap one and the app opens on the Mac,
then the deck switches to that app's own buttons (a Touch Bar-style second layer). It also shows a
full-screen red **PLUG IN** alert when the iPhone battery runs low. You choose the tiles in `config.json`.

![The deck on an iPhone: five columns of app tiles and quick buttons on the right](docs/deck.jpg)

> **Use it only on Wi-Fi you trust.** The deck controls your Mac over plain HTTP, protected by a secret in its address. See [Security](#9-security).

Built and tested on an iPhone 7 (iOS 15) with a MacBook Air on macOS 27. The layout fits itself to any screen, from a small iPhone to an iPad,
sideways or upright, and keeps clear of the notch. Other sizes were checked in a simulated window, not on real devices.

<img src="docs/upright.jpg" width="260" alt="The deck upright: groups of tiles as rows, quick buttons along the bottom">

```
iPhone (Safari web app)  --Wi-Fi-->  server.py on the Mac  -->  open apps, press keys, run fixed scripts
```

**Built-in tiles:** Antigravity, Terminal, Claude, Chrome, Safari, Mail, Outlook, Gmail, WhatsApp, YouTube Music, Gemini, Finder, Activity Monitor, System Settings.
Any other app or website can be a tile too (section 6).

Quick buttons, on the right (or along the bottom when upright): Desktop, Vol +, Vol -, DND, Lock (Lock needs a second tap within 3 s).

## Files
| File | Purpose |
|---|---|
| `server.py` | Mac side: serves the page, opens apps, runs every panel button. Standard library only. |
| `deck.html` | The page the phone shows. It scales to any screen. Add `?demo=1` to its address to try it with fake data. |
| `macdeck` | The only program that needs Accessibility: media keys, a fixed list of shortcuts, typing and sending in WhatsApp, WhatsApp chat names (source: `macdeck.swift`). |
| `config.json` | Your settings: tiles, right-hand buttons, battery alert level, emoji, folders. Without it, `config.example.json` is used. |
| `contacts.json` | Your pinned WhatsApp chats (see Customise). |
| `links.json` | Your own pinned links per tile (see Customise). |
| `test_server.py` | Self-check. Dry run: launches nothing. `python3 test_server.py` |
| `configure.py` | Asks which tiles you want and writes `config.json`. Run it again any time: `python3 configure.py` |
| `setup.sh` | Builds, installs and starts everything. Safe to run again. |
| `com.macdeck.server.plist` | Start-at-login file; `setup.sh` fills in your paths. |
| `.token` | The secret in your deck's address. Created on first run. |

## What you need
- A Mac on macOS 13 or later, with Apple's command line tools (setup opens their installer if they are missing).
- An iPhone on the same Wi-Fi. It needs no app: the deck is a web page you add to the Home Screen. An iPad can show the deck too, but automatic battery readings are iPhone only.
- Google Chrome on the Mac for the web tiles (Gmail, Gemini, YouTube Music and your own links).
- Best on a stand, plugged into a charger.

## 1. Set up the Mac
Open **Terminal** and run:
```bash
cd ~
git clone https://github.com/SaiVarun1125/iphone-mac-deck.git
cd iphone-mac-deck
./setup.sh
```
Keep the folder in your home folder: macOS blocks background programs from Desktop, Documents and Downloads, so setup stops there.

Setup asks what you want on the deck. Press **Enter** to accept a suggestion. For example (the icon and colour lists are left out here):
```
Email
  1  Mail
  2  Outlook  (not on this Mac)
  3  Gmail
  Which ones? Numbers in the order you want, + to add your own, 0 for none [1 3]: 3 1 +
  App name, website starting with https://, or the word links for a page of links (Enter to skip): https://calendar.google.com/
  Name on the tile [Calendar]:
  Icon [1]: clock
  Colour [1]: yellow
```

| You can choose | When it asks |
|---|---|
| Apps for each column, and their order | Always |
| Your own apps, websites or pages of links, with a name, icon and colour | Type `+` |
| Sending WhatsApp messages from the phone (off unless you say yes) | If you picked WhatsApp |
| The battery level that triggers the alert | Always |
| Right-hand buttons, folders, column names, tile names, icons and colours, WhatsApp emoji (if sending is on) | Say yes to "the extras" |

You see a summary before anything is saved. Setup then starts the deck, now and at every login, and prints its address.
If macOS asks "accept incoming network connections?", click **Allow**.

Change your mind later with `python3 configure.py`; the phone updates by itself.

## 2. Connect the iPhone
1. **Get the address onto the phone.** Setup copied it on the Mac. Paste it into Notes, or a message to yourself, and open that on the
   iPhone. If both devices use the same Apple Account, you can often paste straight into Safari on the phone.
   The address looks like `http://192.168.1.20:8765/<your secret>/`. It is the deck's password, so don't share it.
2. **Open it in Safari** (not another browser). The deck appears, still with Safari's bars.
3. Tap **Share** -> **Add to Home Screen** -> **Add**. If the option isn't there, scroll down the list. On newer iOS, **Share** may be inside Safari's **...** button.
4. **Open Mac Deck from the new icon.** Now it fills the screen.
5. Turn the phone the way you like it. For sideways, turn **Portrait Orientation Lock** off in Control Center first.
6. Settings -> Display & Brightness -> **Auto-Lock** -> **Never**, so the deck stays on.
7. Optional: Settings -> Accessibility -> **Guided Access**, so a stray swipe can't leave the deck.

**Check that it works**
- The pill at the top says **Mac** with a green dot.
- Tap **Finder**: a Finder window opens on the Mac and the deck shows its buttons.
- The first taps make macOS ask for permission, in a window **on the Mac**. Allow it, then tap the tile again. Section 4 lists what to allow.

**If the address stops working**, your router gave the Mac a new one. Use the second address setup printed
(`http://<your Mac's name>.local:8765/...`), or reserve the Mac's address in your router, then add the icon again.
Run `./setup.sh` again to see both addresses.

**If the page doesn't open at all:** check that both devices are on the same Wi-Fi (guest networks often block this), that the Mac is awake,
and that you allowed incoming connections in System Settings -> Network -> Firewall.

The deck shows **Offline** when the Mac is asleep or the server is stopped, and reconnects by itself within about 4 seconds.

## 3. Low-battery alert
![Full-screen red alert saying 25 percent, plug in](docs/alert.jpg)

**Automatic.** The server asks the iPhone for its battery level every minute through `iphonebatt`.
Plug the iPhone into the Mac once, unlock it and tap **Trust** if asked. To keep it working without the cable, select the
iPhone in Finder -> **General** -> tick **Show this iPhone when on Wi-Fi** -> **Apply**. The log (section 7) shows
`[battery] reading from iPhone` when it works. Rebuild the helper with `clang -O2 -framework CoreFoundation iphonebatt.c -o iphonebatt`.

**Backup: iPhone Shortcuts.** Only needed if the automatic way doesn't work for you.
Safari cannot read the iPhone's battery, so the iPhone reports it to the Mac. Until the first report the pill shows `--%`.

**A. One-time test shortcut.** Shortcuts -> **+** -> name it `Report Battery`:
1. Action **Get Battery Level**.
2. Action **Get Contents of URL**. URL = the **Shortcut** address from the log (section 7), then the **Battery Level** variable
   right after `level=`.
3. Tap play. Within about 4 seconds the pill shows the real percentage.

**B. Three automations** (Shortcuts -> Automation -> **+** -> Create Personal Automation). Each uses the same two
actions (Get Battery Level, then Get Contents of URL, method GET). Choose **Run Immediately** (on older iOS: turn **Ask Before Running** off).

| Trigger | URL ending |
|---|---|
| **Battery Level** -> Falls Below **30%** | `level=[Battery Level]&charging=0` |
| **Charger** -> Is Connected | `level=[Battery Level]&charging=1` |
| **Charger** -> Is Disconnected | `level=[Battery Level]&charging=0` |

If `&charging=` is left out, the Mac keeps the last known plugged-in state.
If Shortcuts asks for Local Network access, allow it.

**What you get below your alert level and unplugged:**
- The deck turns full-screen red with a huge percentage and **PLUG IN**. Tap it to snooze 10 minutes.
- The Mac shows a notification with a sound and repeats it every 10 minutes until the phone is charging.
- Plugging in clears the alert within about 4 seconds.

**What the battery pill shows:** `⚡ 42%` while charging (or `⚡ Charging` if the last report is over 30 minutes old);
`62% ?` if the last report is over 12 hours old. Tapping the pill tells you when the last report arrived.
With the Shortcuts backup the phone only reports on those three events, so then the number is a snapshot, not a live reading.

## 4. Mac permissions (approve once)
macOS asks the first time a button needs one. Until you approve, the deck shows a short hint such as
"Mac: allow macdeck in Privacy & Security > Device Control and Data Access". Tap **Settings** on the deck: it has buttons that jump straight to these pages.

On macOS 27 the Accessibility page is called **Device Control and Data Access**.
**Accessibility** goes to **macdeck** only, not to Python or osascript. **Automation** goes to **Python**, which runs the server. (If you start the server by hand in a terminal, macOS asks for that terminal app instead.)

| Permission | Needed for |
|---|---|
| **Accessibility** | Any button that presses keys: everything in WhatsApp; Terminal Stop and Clear; every Safari button; every Activity Monitor button; YT Music Previous, Play/Pause and Next; the volume bar |
| **Automation** | Terminal windows (New window, Claude Code, project folders); Mail and Outlook folder buttons; Finder folders and the **Desktop** button; everything that opens in Chrome (next row) |
| **Automation → Chrome** | Gmail, Gemini, YouTube Music, your own websites and links, Claude's New chat and Projects, the Bookmarks and Open tabs lists. No Full Disk Access needed |
| **Firewall prompt** | "Accept incoming connections" the first time the server starts: Allow |

**Chrome setting for the song name, seek bar, Claude and Gemini chats and Gmail labels:** Chrome -> View -> Developer -> **Allow JavaScript from Apple Events**.
It lets any app you've allowed to control Chrome run code in your open pages, so turn it on only if you want the bar.
Previous, Play/Pause and Next don't need it: they press the Mac's media keys (Accessibility) and act on whatever is playing.

**Volume** buttons press the real volume keys, so macOS shows its volume bar. That needs Accessibility; until it is granted they still change the volume, just without the bar. macOS ties the permission to the exact `macdeck` file: after a rebuild (`swiftc -O macdeck.swift -o macdeck`) or moving the folder, remove it from the Accessibility list and allow it again.

**Lock** also needs System Settings -> Lock Screen -> "Require password after screen saver begins or display is turned off" = **Immediately**.

## 5. What each panel does
| Music | WhatsApp, with sending turned on |
|---|---|
| ![Song bar, search and playback buttons](docs/music.jpg) | ![Message box, Send button and emoji](docs/whatsapp.jpg) |

Tap a tile: the app opens and the deck shows these buttons (4 per row, or 3 when upright; scrolls if there are more). **Back** returns
to the launcher, and it returns by itself after 30 seconds without a tap (not while a song is playing or a message is half typed).

| Tile | Buttons | Needs |
|---|---|---|
| Antigravity | Your folders (section 6), opened in Antigravity IDE | nothing |
| Terminal | New window, Claude Code (needs the `claude` command installed), Stop (Ctrl+C), Clear, your folders | Automation (windows), Accessibility (Stop, Clear) |
| Claude | New chat, Projects, **Recent chats ›**, your folders (open in Finder) + your pinned links | Automation (Chrome, Finder); Recent chats: Chrome setting above |
| Chrome | New tab, New window, Private window, **Bookmarks ›** (bookmarks bar + one folder level), **Open tabs ›** (tap one to jump to it) + your pinned links | Automation (Chrome) |
| Safari | New tab, New window, Private window, Bookmarks, Reading List, History, Downloads | Accessibility |
| Your own `links` tile | The links you list in `config.json`, in Chrome | Automation (Chrome) |
| Mail | Inbox, Drafts, Sent, Junk, Trash, New email | Automation (Mail) |
| Outlook | Inbox, Drafts, Sent, Junk, Deleted, New email | Automation (Outlook) |
| Gmail | Inbox, Drafts, Sent, Starred, Compose, **Labels ›** + pinned links | Automation (Chrome); Labels: Chrome setting above |
| WhatsApp | **Level 1:** New chat, Search, your recent chats, then your pinned contacts. Tapping any of them opens the chat. With `whatsapp_send` on, the deck moves to **Level 2:** a message box and emoji (‹ Back returns to the contacts) | Accessibility |
| YT Music | **Song search** (type, or tap the mic and then the keyboard's own mic key), **seek bar** with -10s / +10s, Previous, Play/Pause, Next, Home, Explore, Library, Podcasts + pinned links | Accessibility, Automation (Chrome); seek bar: Chrome setting above |
| Gemini | New chat, **Recent chats ›**, Gems + pinned links | Automation (Chrome); Recent chats: Chrome setting above |
| Finder | Home, Desktop, Documents, Downloads, Applications, all in the same Finder window | Automation (Finder) |
| Activity | CPU, Memory, Energy, Disk, Network, Search | Accessibility |
| Settings | General, VPN, Focus, Wi-Fi, Bluetooth, Sound, Displays, Login Items, Device Control (Accessibility) / Automation / Full Disk Access pages | nothing |

The right rail has **Desktop** (shows the Mac's desktop), volume, DND and Lock. There is no Sleep button on purpose: it would take the deck offline, and the phone can't wake the Mac.

**WhatsApp messages** (off until you set `"whatsapp_send": true`)**:** the chat panel has a message box, so the iPhone keyboard gives you its own word suggestions and dictation; emoji buttons add to that box.
Send types the text into WhatsApp on the Mac, checks it, then presses WhatsApp's Send. It refuses if a different chat is open or the chat already has a draft. Line breaks become spaces; 500 characters at most.
Anyone who has the deck's address can send as you, and the text crosses your Wi-Fi unencrypted, so use it only on a network you trust.

**DND button (one-time setup):** on the Mac open Shortcuts -> **+** -> add the **Set Focus** action -> set it to **Toggle** Do Not Disturb -> name it exactly `Mac Deck DND`.

**Claude chats, Gemini chats, Gmail labels** are read from a signed-in Chrome tab (it is opened if missing) and need the Chrome setting in section 4. If one of those sites changes its layout, its list can go empty until the script in `SITES` (`server.py`) is updated.

Limits you should know:
- Web tiles reuse the Chrome tab already on that site. Home, Explore, Library and Podcasts reload that tab, so they stop the current song.
- Song search sends your words to YouTube and shows its top results on the phone.
- Recent chats are the ones visible in WhatsApp's list on the Mac (a taller window shows more; scroll it to the top for the newest). Only names are read, never messages. Opening a chat marks it as read, as usual.
- Claude project names are not listed; pin the ones you use in `links.json`.
- The Outlook folder names and Activity Monitor tab shortcuts were checked only as valid scripts, not run. If one is wrong, fix it in `server.py` (`panel()` function).

## 6. Customise (no restart needed)
The easy way: `python3 configure.py` asks the setup questions again, starting from what you have now. Your previous settings are kept in `config.backup.json`.
The files below give you the same choices by hand, and `contacts.json` and `links.json` can only be edited by hand.

**`config.json`** decides what is on the deck. Save it and the phone updates within seconds. If there is a mistake,
the deck keeps your last good settings and the phone says what to fix. A tile that isn't listed is switched off
completely, not just hidden: without the WhatsApp tile, for example, nobody can open your chats through the deck.

| Setting | What it does |
|---|---|
| `groups` | 1 to 6 columns, each with a `name` and 1 to 4 `tiles` |
| `rail` | Right-hand buttons, in order: `desktop`, `vol-up`, `vol-down`, `dnd`, `lock` |
| `low_battery` | Alert below this percentage (1 to 99) |
| `whatsapp_send` | `true` adds the message box that types and sends in WhatsApp. Off by default |
| `folders` | Folders shown in Terminal, Claude and Antigravity. `~/Projects/*` means every folder inside. Claude Code starts in the first one |
| `emoji` | Up to 60 emoji or short phrases for the WhatsApp panel |

A tile is either a built-in name (`"Finder"`) or your own:
```json
{ "name": "Notes", "app": "Notes", "icon": "doc", "color": "#facc5a" }
{ "name": "Calendar", "url": "https://calendar.google.com/", "icon": "clock" }
{ "name": "School", "icon": "cap", "links": { "Canvas": "https://canvas.example.edu/", "Library": "https://library.example.edu/" } }
```
- Give your own tile exactly one of `app` (the app's name), `url` or `links` (a panel of buttons). Addresses must start with `https://`.
- `label`, `icon` and `color` are optional and also work on built-in tiles: `{ "name": "Claude", "label": "AI", "color": "#4da3ff" }`.
- A link can have its own icon: `"Library": { "url": "https://library.example.edu/", "icon": "books" }`.
- Icons: `plus`, `private`, `star`, `tabs`, `search`, `inbox`, `draft`, `sent`, `junk`, `trash`, `home`, `desktop`, `doc`, `download`, `apps`, `folder`, `clock`, `prev`, `next`, `play`, `compass`, `books`, `mic`, `gem`, `stop`, `broom`, `robot`, `people`, `wifi`, `bluetooth`, `sound`, `door`, `lock`, `disk`, `cap`, `plane`, `school`, `gear`, `brain`, `battery`, `globe`, `book`, `window`, `link`, `rocket`, `terminal`, `sparkle`, `twin`, `bubble`, `music`, `finder`, `pulse`, `mailW`, `mailB`, `mailR`.

**`contacts.json`**: one-tap WhatsApp chats on the WhatsApp panel:
```json
{ "Mom": "+15551234567", "Study group": "+15557654321" }
```
**`links.json`**: extra `https://` buttons on any tile's panel. Keys are tile names:
```json
{ "Claude": { "My project": "https://claude.ai/project/..." } }
```
Copy links from the browser address bar. Names starting with `_` are ignored; non-`https` links are ignored.

**A new built-in panel** needs code: add the app to `APPS` in `server.py`, an `if app == "Name":` branch in `_panel()`
returning `(id, label, command)` tuples, and its icon and colour to `APP` in `deck.html`. Then restart the server.
The iPhone only sends a tile name and a button id. All commands live in `server.py`.

## 7. The background service
`setup.sh` installs it. Run it again if you move the folder.
- Log and the printed address: `~/Library/Logs/macdeck.log` (readable only by you: the address in it is the deck's password).
- Restart it after changing `server.py`: `launchctl kickstart -k gui/$(id -u)/com.macdeck.server`.
- Build a helper by hand: `swiftc -O macdeck.swift -o macdeck` or `clang -O2 -framework CoreFoundation iphonebatt.c -o iphonebatt`.
- Turn it off: `launchctl bootout gui/$(id -u)/com.macdeck.server`, then delete the file from `~/Library/LaunchAgents`.
- Do not also run `python3 server.py` by hand while it is loaded (same port).
- After the first start, approve **macdeck** under Accessibility and **Python** under Automation (section 4).

**Update** to a newer version, inside the project folder:
```bash
git pull && ./setup.sh
```
Your settings stay. If `macdeck.swift` changed, delete `macdeck` before running setup, then allow the new one again (section 4).

**Uninstall:** run the "Turn it off" command above, delete `~/Library/LaunchAgents/com.macdeck.server.plist`, `~/Library/Logs/macdeck.log` and the
project folder, remove **macdeck** from the Accessibility list, and delete the icon from the iPhone.

## 8. Troubleshooting
| You see | Do this |
|---|---|
| Safari bars on top | Open it from the Home Screen icon, not from Safari |
| Tapping a tile opens the app but no panel appears | The phone is running an old copy of the page. Swipe the Mac Deck card away in the app switcher and reopen it once. After that, the deck reloads itself within seconds whenever `deck.html` changes |
| Tiles cut off or wrong size | Close the app from the app switcher and reopen it; turn Portrait Orientation Lock off |
| **Offline** pill | Server stopped or Mac asleep. Start the server; check Wi-Fi and the address |
| Battery shows `--%` | No reading yet: plug the iPhone into the Mac and unlock it (section 3) |
| Tap opens nothing, toast says "not installed" | That app is missing on this Mac, or its name in `config.json` is wrong |
| Toast "Look at the Mac..." | macOS is waiting for your answer in a window on the Mac. Allow it, then tap again |
| Toast "Mac: allow macdeck..." or "Mac: allow Automation..." | Approve it (section 4); if macdeck is already on, remove it from the list and allow it again |
| WhatsApp shows no chats | Tap the WhatsApp tile again; its window has to be open on the Mac |
| Toast starting "config.json:" | A mistake in your settings; the message says what to fix (section 6) |
| YT Music Previous/Next do nothing | Start a song first: media keys go to whatever played last |
| "Mac is offline" screen | Wake the Mac or start the server; the deck reconnects by itself. The battery alert is paused meanwhile, because the Mac does the reading |
| Address stopped working | The Mac's IP changed (reserve it in your router) or `.token` was deleted |
| Server won't start: port in use | Something else uses port 8765, usually a second copy started by hand. Stop that one and run `./setup.sh` again |

## 9. Security
- Every URL lives under the secret `.token`. Treat the address like a password. To rotate it: delete `.token`, restart the server, then re-add the Home Screen icon and update the Shortcuts URLs.
- Only the tiles in `config.json` and the fixed buttons in `server.py` can run. Text you type on the iPhone is only ever a song search or a WhatsApp message, never a command. Pinned links must be `https`.
- LAN only. Do not port-forward it. It is plain HTTP, so use it on a Wi-Fi you trust.

## 10. iPhone battery care
Plugged in all day is fine for a deck. Keep **Optimized Battery Charging** on (Settings -> Battery -> Battery Health),
brightness low, and give it airflow (no thick case on a charger). A worn battery is the real risk: replace it if it
bulges or drains fast. The low-battery alert only matters when the phone is unplugged.

## 11. Check it still works
```bash
python3 test_server.py
```
Starts the server in dry-run mode on port 8799 and checks: token required, app and action allowlists, every panel,
battery reporting. It launches nothing on your Mac.

## 12. Licence and credits
[MIT](LICENSE): use it, change it and share it. It comes without any warranty.

Mac Deck is an independent project. It is not made or endorsed by Apple, Google, Microsoft, Meta, Anthropic or any other company
whose apps it opens; their names belong to them. It works WhatsApp's own Mac app through macOS Accessibility, and reads the iPhone's
battery through a private Apple framework, so an update to either can break those parts. Check WhatsApp's terms before you
turn sending on, and don't use it for bulk or automatic messages.
