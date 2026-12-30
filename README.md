# p5x-companion

Import **Revelation Cards, characters and equipped weapons** into [P5X-Simulator](https://p5x-simulator.com/?cards=1) from one login. Companion saves one local **Inventory.json** file. No screenshots or individual card scans. Other tools can read the same file with the [open JSON format and developer kit](#for-developers).

| What Companion reads | What you can do in the simulator |
| --- | --- |
| **Revelation Cards** — sets, slots, levels (+0 to +25), main stats, substats and who wears each card | Compare builds for one character or assign cards across a party. |
| **Characters** — roster entries and Awareness (A0–A6), including characters without cards | Review supported characters in **Roster** and update **My Roster** or your current party. |
| **Equipped weapons** — rarity (4★ or 5★) and refinement (R0–R6) when available | Autofill refinement from equipped 5★ weapons. A 4★ weapon is shown separately, never as a 5★ R0. |

**A2R0** means Awareness 2 with an equipped 5★ weapon at refinement 0. A blank rank means unknown, not zero.

## run

- Download the [latest release](https://github.com/echoscrip/P5X-Companion/releases/latest).
  - **Windows x64:** use [the launcher](https://github.com/echoscrip/P5X-Companion/releases/latest/download/p5x-companion-pktmon-x64.exe). It requires **64-bit Python 3.14 with Tk** from [python.org](https://www.python.org/downloads/windows/). Open the launcher normally. Windows asks for permission each time you start a capture. No separate capture driver is needed.
  - **macOS / Linux:** extract the [Live ZIP](https://github.com/echoscrip/P5X-Companion/releases/latest/download/P5X-Companion-Live.zip), check the [pcap instructions](#pcap-instructions), then run `sh "P5X Companion.command"` in its folder. Live capture on these systems is experimental.
  - **Already have a JSON file?** Use the [offline ZIP](https://github.com/echoscrip/P5X-Companion/releases/latest/download/P5X-Companion.zip) on any of the three platforms. No Python or capture access needed.
- **Launch the game and get to the title screen. Do not go into the game yet.**
- Open Companion, leave **At title screen** selected and click **Start capture**. Wait until it says **Log in to the game**.

  <img src="./docs/waiting.svg" alt="Capture done, Log in active: Log in to the game" width="480">

- Log in to the game. Once your account has loaded, Companion says **Archive ready** and shows counts for cards, characters with Awareness and equipped 5★ weapon ranks.

  <img src="./docs/ready.svg" alt="Archive ready, with example counts" width="480">

### import into P5X-Simulator

1. Click **Open simulator** or open [Revelation Cards](https://p5x-simulator.com/?cards=1). On a phone, choose **Party → Revelation Cards**.
2. In Companion, click **Show in folder**. In the simulator, choose **Open Inventory.json…** (or **Replace…**) and select **Inventory.json**. The same file imports all three.
3. Open **Roster** to check Awareness and equipped weapons. Loading the file does not change your party or rotation.

To reuse the same file for future logins, choose **Link Inventory.json…** instead of **Open Inventory.json…** if your browser supports it. Select **Companion latest → Inventory.json**, turn on **Live Import** and leave the panel open. After another export, return to the panel and choose **Replace Inventory** or **Keep Current**.

Live Import watches the linked file while the panel is visible, not individual upgrades during play. **Refresh Linked File** checks manually. Closing the panel stops watching; **Unlink** or reloading forgets the file. Use a separate folder per account. Replacing an inventory resets card settings, locks and reviewed names, not the rotation.

### roster and equipped weapons

- **Preview Roster → Merge into My Roster** saves reviewed ranks for future setups. A new entry needs both Awareness and a 5★ refinement.
- **Preview Party → Apply Party Ranks** updates known ranks for characters already in the rotation. If only one rank is known, the other stays unchanged.
- **Save Roster** creates a reusable `Roster.json`. **Load Roster…** fills blanks without replacing your cards.

Companion reads the character list separately from equipment. A weapon link alone does not prove ownership. If the list is missing or ambiguous, you can still use the cards and any equipped weapon ranks. The export covers equipped weapons, not every weapon in storage.

### cards

Open a rotation, select one character or a party, and optionally preset sets or a minimum Pierce Rate. Compare four matching cards plus a Space card. Choose rotation scoring to compare complete assignments without giving two people the same card. Confirm tentative set names before scoring. Applying changes the simulator, not the game.

### files

- **Inventory.json** contains `characters`, `weapons` and `cards`. A card’s `level` is its actual upgrade level, not the inferred number of upgrades on each substat. The file does not infer final character stats.
- **Simulator-sets.json** changes only set names for eligible equipped builds. It does not import individual cards, characters or weapon ranks.
- **Characters.csv** includes Awareness, equipped weapon rarity and refinement when you choose CSV export in the live edition. The live edition also offers an offline HTML viewer. [Mapping notes](https://github.com/echoscrip/P5X-Companion/blob/main/offline/README.md#reference-provenance).

### troubleshooting

- **Already in the game?** You must log out and log back in. Choose **Signed in now**, click **Start capture**, then log out to the title screen and back in when it tells you to. If the client is closed, choose **Wait for launch** and open it within five minutes.
- **No archive?** Make sure you fully enter the game; if you are still on the title screen, you need to log in. Check that only one local PC client is open.
- **No network traffic or an interrupted capture?** You might have to disable your VPN, or turn Wi-Fi off and on. Then start the capture again.
- **No complete login found?** Start capturing before logging in. If it keeps happening after a game update, wait for a Companion update. An incomplete card list does not replace the latest file.
- **Can't find the file?** Under **Live Import**, use **Copy** or the folder button. Paste the path in the file picker, not in a chat. The Windows launcher defaults to `%LOCALAPPDATA%\P5X Companion\Exports`. The Live ZIP defaults to `Exports` next to the scripts.
- **No Link button?** Use **Open Inventory.json…**. The offline ZIP works in a browser even if the game runs on a different computer.
- **Launcher won't start?** Check Python and Tk, or use the Live ZIP and run the preflight below. Do not turn off operating system protections.

### saved snapshots

- Extract the offline ZIP, open **P5X Companion.html**, and choose your saved inventory or card snapshot JSON.
- For a protected `.dpapi` sample, use **Open saved file** in the desktop app on the original Windows account. You do not need to log in again.
- Existing files keep the ranks they contain. Re-exporting an older file cannot recover missing ranks. Use saved ranks or a new login instead. Raw capture files are not accepted.

### updates

When the desktop window opens, Companion asks GitHub for the latest release number. If yours is older, a card at the top offers **Download** and **Later**. The download opens in your browser; close Companion and open the new version. Companion never replaces itself. The request contains no inventory or account data; GitHub sees it like any visit to its site. If the check fails, for example when you are offline, the app works as usual.

The command line and the offline ZIP do not check for updates.

### cli usage

From the extracted Live ZIP or source checkout, run these with Python 3.11 or newer. On Windows use `py -3.14` instead of `python3`. Only the GUI requires Tk.

```text
Usage: python3 -I -S -B companion.py [OPTIONS]

  --input FILE                  Export an existing local snapshot or inventory
  --capture {launch,title,ingame}
                                Wait for the client, a login or a re-login
  --out DIRECTORY               Choose the export folder
  --formats FORMAT [FORMAT ...] inventory, simulator, web, csv; protected on Windows
  --candidates                  Include tentative sets in a review-only patch
  --preflight                   Check local prerequisites without starting capture
  -h, --help                    Print help
```

```sh
python3 -I -S -B companion.py --preflight
python3 -I -S -B companion.py --capture title --formats inventory
python3 -I -S -B companion.py --input ./Inventory.json --out ./Exports --formats inventory csv
```

Choose either `--input` or `--capture`. With neither, the desktop app opens. The Windows launcher supports the GUI and `--preflight`; use the Live ZIP for the full CLI.

## for developers

Use the [JSON Schema](https://github.com/echoscrip/P5X-Companion/blob/main/interop/inventory.schema.json), [synthetic inventory](https://github.com/echoscrip/P5X-Companion/blob/main/interop/example.json) and [Python and JavaScript examples](https://github.com/echoscrip/P5X-Companion/tree/main/interop) without installing Companion or P5X-Simulator. [Download the developer kit](https://github.com/echoscrip/P5X-Companion/releases/latest/download/P5X-Inventory-Kit.zip).

Both editions write UTF-8 `p5x-inventory` v2 JSON. Join `equipped_character_code` on a weapon or card to `characters[].code`. Use `card_key` for individual cards and `set_code` for sets, not display names. Existing v2 files still open. Re-export a saved file to add the top-level weapon list without another login. The [backward-compatible schema](https://github.com/echoscrip/P5X-Companion/blob/main/inventory.schema.json) also covers older files.

Only the contents of [interop/](https://github.com/echoscrip/P5X-Companion/tree/main/interop) and the identical developer ZIP are [MIT-licensed](https://github.com/echoscrip/P5X-Companion/blob/main/interop/LICENSE). This does not license the rest of Companion or anyone’s inventory.

## build from source

No pip packages are required.

```sh
python3 -I -S -B test_companion.py
python3 -I -S -B package.py
```

The Live, offline and developer kit ZIPs and their SHA-256 files appear in `dist/`. With Node.js 18 or newer installed, run `python3 -I -S -B test_interop.py` after packaging to test both readers and the bundled offline converter. On Windows with the Visual Studio .NET desktop build tools and .NET Framework 4.8, also run:

```powershell
py -3.14 -I -S -B build_windows.py
```

For a release, set the same version in `VERSION` (`companion.py`) and `AssemblyVersion` (`Launcher.cs`), then tag it `vX.Y.Z`. The update check compares that tag with `VERSION`.

The launcher contains the same four application files as the Live ZIP. It opens them in a private session folder, starts your installed Python and removes those session files on exit. It does not install Python, a driver or a background service. Compare each download with its matching `.sha256` file using `Get-FileHash`, `shasum -a 256` or `sha256sum`. A checksum is not a publisher signature.

## pcap instructions

**Windows:** the live edition uses Windows Packet Monitor and a separate helper for one login. Start the app as a normal user. The helper checks for a supported local client and signed Python installation. The preflight does not request elevation or capture traffic.

**macOS / Linux:** the live edition needs an already authorized [Wireshark dumpcap](https://wiki.wireshark.org/CaptureSetup/CapturePrivileges), `lsof`, and a client process owning a supported local IPv4 TCP connection. Do not run Companion as root. These platforms have synthetic transport tests, not verified live game logins. A generic compatibility host, a shared socket or cloud streaming may prevent capture. Use an exported JSON instead if the client cannot be identified.

## related projects

- [reliquary-archiver](https://github.com/IceDynamix/reliquary-archiver) (MIT, © 2024 IceDynamix) — the window's design and wording follow it.
- [P5X-Simulator](https://p5x-simulator.com/) — import, search and compare builds.
