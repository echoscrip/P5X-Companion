# P5X Companion

A local Revelation Card exporter for [P5X Simulator](https://p5x-simulator.com/).
Turn a supported login snapshot into an individual-card inventory. Plan a
matching four-piece set and a Space card for one or more characters without
opening every card in the game. The app does not equip anything.

## Choose a download

| Download | What it does |
| --- | --- |
| [Offline ZIP](https://github.com/echoscrip/P5X-Companion/releases/latest/download/P5X-Companion.zip) | Extract and open **P5X Companion.html** in your browser. Browse a saved snapshot or inventory JSON and export JSON, set presets or CSV. No installation or capture. |
| [Live ZIP](https://github.com/echoscrip/P5X-Companion/releases/latest/download/P5X-Companion-Live.zip) | Extract the entire folder. Source scripts for one login, an offline converter, CSVs and a local viewer. Requires Python. No capture drivers or prebuilt executable included. |

[Releases and SHA-256 checksums](https://github.com/echoscrip/P5X-Companion/releases/latest).
The archives are unsigned. Match the complete SHA-256 printed by
`Get-FileHash .\P5X-Companion-Live.zip` on Windows,
`shasum -a 256 P5X-Companion-Live.zip` on macOS or
`sha256sum P5X-Companion-Live.zip` on Linux with the release checksum.
This checks file integrity, not publisher identity. Use only the offline
download if you don't want a capture program.

**Account risk:** This is unofficial. [SEGA's enforcement notice](https://persona5x.com/news/details/000305cxkjpail.html)
lists data mining and external tools among unauthorized activities and warns
about suspensions. Passive observation is not proof of permission or safety.
A different game's importer is not approval for this one. Review the
[game terms](https://persona5x.com/rules/en/terms-of-use/) before deciding.

## Pair with Cards

1. In the desktop Companion, select a saved file or one of the login modes.
   Keep **Inventory JSON** selected. Use a private export folder, one per account.
2. Click **Start export**. For a live snapshot, wait for **READY** before
   signing in. If you started already in game, return to title when prompted,
   then sign in once. Wait for a validated export. You can cancel.
3. Click **Open simulator** or open **Revelation Cards** in your existing
   simulator tab (phone: **Party → Revelation Cards**). **Open simulator**
   opens [a fixed URL](https://p5x-simulator.com/?cards=1) without sending
   a file, path or account ID. If your version offers **Link inventory file**,
   pick **Exports → Companion latest → Inventory.json**. Use **Copy file path**
   to paste the path into the file picker, not into a website or chat.
4. In versions with **Live import**, enable it and leave the Cards panel open.
   When it is visible again after a new export, review the changes. Choose
   **Replace inventory** or **Keep current**. The inventory omits account IDs,
   so even a verified update needs your confirmation. Settings, locks and
   reviewed set names reset on replacement. Closing the panel stops watching.
   To update manually use **Cards → Refresh linked file**. Without file linking
   use **Open inventory** or **Replace**. Nothing listens on a network port.
5. Select one character or a party. Open a fixed rotation, choose any sets
   to keep and optionally set a Pierce floor. Check tentative set names.
   Review the proposed cards and projected score before applying in the simulator.

A snapshot is **one login**, not a continuous tracker of every upgrade.
A failed validation never replaces the latest inventory. The folder named
**Companion latest** is managed by the exporter; keep your own files elsewhere.
Do not publish inventories, login captures, protected files or account details.

## Native setup and limits

Use Python 3.11 or newer (Tk for the GUI) as your normal user. No pip
packages are needed. CLI mode works without Tk. The process must run on the
same computer as the game. It needs an identifiable PC client and a supported
inbound IPv4 TCP login stream, not cloud gaming or a remote device.

| Platform | One-login capture | Launch |
| --- | --- | --- |
| Windows x64 | Windows Packet Monitor; supported client path ends in `P5XGOOGLE_EN\Client\PC\P5X.exe`. Use signed Python.org Python 3.14 with the launcher. The isolated helper requests Windows approval only for live capture. | **P5X Companion.cmd** |
| macOS | **Experimental, not live-game verified.** Requires an already authorized Wireshark dumpcap, lsof and a visible P5X process owning the socket. | `sh "P5X Companion.command"` |
| Linux | **Experimental, not live-game verified.** Requires an already authorized Wireshark dumpcap, lsof and a visible P5X process owning the socket. | `sh "P5X Companion.command"` |

[Wireshark capture permissions](https://wiki.wireshark.org/CaptureSetup/CapturePrivileges)
are separate from installing this app. Do not run Companion as root. A generic
Wine, Proton or CrossOver host, a game whose socket belongs to another process,
or an unsupported client may prevent capture. The app does not broaden the
filter when identification fails. In that case, transfer an exported JSON
from the supported PC instead. Windows-protected files can only be opened
by the original Windows account. Offline JSON is portable.

### CLI

Run these from the extracted folder. On Windows substitute `py -3.14` for
`python3`. Preflight checks local prerequisites, not a real game login.

```sh
python3 -I -S -B companion.py --preflight
python3 -I -S -B companion.py --input /path/to/Inventory.json --formats inventory simulator web csv
python3 -I -S -B companion.py --capture title --formats inventory
```

Live modes: `title`, `ingame`, `launch` (wait for the client for up to five
minutes, then enter title mode). Run explicitly for each new login. There
is no startup service. A successful export leaves:

- **Inventory.json**: portable `p5x-inventory` v2. Pseudonymous card keys,
  numeric codes, levels, main/substat rolls and equipment links. Percent
  values are percentage points; raw values use fractions. See [schema](inventory.schema.json).
- **Simulator-sets.json**: optional set-name patch only for complete builds.
  It does not contain your individual cards. The default excludes tentative names.
- **Inventory.html**, CSVs and **Report.json**: local inspection, roll details,
  mapping confidence and exclusions. Treat all exports as private.
- **Inventory.dpapi**: optional Windows-only protected numeric snapshot.

The parser requires one complete, validated group of records from the user's
own game socket. It does not modify the game, send game packets, read
game memory, decrypt traffic or extract credentials. Unsupported data is
not a reason to disable protection. It never saves raw network captures.
Equipment evidence is not a complete roster or a source of final character
stats. A card's numeric code is more reliable than an inferred display name.
[Mapping sources and limitations](offline/README.md#reference-provenance).

## Verify or build from source

```sh
python3 -I -S -B test_companion.py
python3 -I -S -B package.py
```

Tests use synthetic records, simulated link-layer framing and (on Unix)
local loopback socket metadata. They do not sign in or capture game traffic.
The packager writes two fixed allowlists to **dist/**, never the export folder.
Builds are intended to be byte-reproducible. Report bugs with the OS, program
version and nonsensitive error text, not a capture or an account file.
