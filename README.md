# p5x-companion

_A local inventory exporter for a turn-based game._

Exports individual Revelation Cards to [Inventory.json](./inventory.schema.json).
Made for [P5X-Simulator](https://p5x-simulator.com/).

## run

- Download the [latest release](https://github.com/echoscrip/P5X-Companion/releases/latest).
  - **Windows x64:** use [the launcher](https://github.com/echoscrip/P5X-Companion/releases/latest/download/p5x-companion-pktmon-x64.exe). It requires **64-bit Python 3.14 with Tk** from [python.org](https://www.python.org/downloads/windows/). Open the launcher normally. Approve the Windows prompt only when you start a live export. No separate capture driver is needed.
  - **macOS / Linux:** extract the [Live ZIP](https://github.com/echoscrip/P5X-Companion/releases/latest/download/P5X-Companion-Live.zip), check the [pcap instructions](#pcap-instructions), then run `sh "P5X Companion.command"` in its folder. Live capture on these systems is experimental.
  - **Already have a JSON file?** Use the [offline ZIP](https://github.com/echoscrip/P5X-Companion/releases/latest/download/P5X-Companion.zip) on any of the three platforms. No Python or capture access needed.
- **Launch the game and stop at the title screen. Do not enter the game yet.**
- Open Companion. Choose **At title screen**, leave **Inventory JSON** selected, and click **Start export**. Wait for **READY**.

  <img src="./docs/waiting.svg" alt="At title screen selected. READY: Log in to the game in this client." width="510">

- Enter the game once. Stay connected until Companion says **Archive ready**. The inventory is already saved.

  <img src="./docs/ready.svg" alt="Archive ready. Use Open simulator, Copy file path or Show linked inventory." width="510">

- Get the cards into [P5X-Simulator](https://p5x-simulator.com/):
  1. **Live import** (when available). Click **Open simulator**, or open **Cards** in your existing tab. On a phone, use **Party → Revelation Cards**. Choose **Link inventory file** and select **Companion latest → Inventory.json**. Turn on **Live import** and leave the panel open. After your next export, return to the panel, review the changes and choose **Replace inventory** or **Keep current**.
  2. **File import**. Click **Open result folder**. Use **Open inventory** in Cards and select **Inventory.json**. To load another snapshot later, choose **Replace**.

Each run reads one login. Live import watches the linked file while the panel is open and visible, **not** individual upgrades during play. You can also use **Cards → Refresh linked file**. Closing the panel stops watching; **Unlink** or reloading forgets the file. Use a separate folder per account. Replacing the inventory resets card settings, locks and reviewed names, not the rotation.

**Troubleshooting**

- **Already in the game?** Choose **Signed in now** and wait for READY before returning to the title screen and signing in again. If the client is closed, choose **Wait for launch** and open it within five minutes.
- **No archive?** Check that only one local PC client is open and that the login finished. A partial or unsupported snapshot does not replace the latest file. No need to open each card.
- **Can't find the file?** Use **Show linked inventory** or **Copy file path**. Paste the path in the file picker, not in a chat. The Windows launcher defaults to `%LOCALAPPDATA%\P5X Companion\Exports`. The Live ZIP defaults to `Exports` next to the scripts.
- **No Link button?** Use file import. The offline ZIP works in a browser even if the game runs on a different computer.
- **Launcher won't start?** Check Python and Tk, or use the Live ZIP and run the preflight below. Do not turn off operating system protections.

**Alternatively, if you have a saved snapshot:**

- Extract the offline ZIP, open **P5X Companion.html**, and choose your saved inventory or card snapshot JSON.
- For a protected `.dpapi` sample, use **Saved sample / JSON** in the desktop app on the original Windows account. Click **Start export**. You do not need to sign in again.
- Use **Inventory.json** for individual cards. Raw network capture files are not accepted.

### cards

Open a rotation, select one character or a party, and optionally preset sets or a minimum Pierce Rate. Compare four matching cards plus a Space card. Choose rotation scoring to compare complete assignments without giving two people the same card. Confirm tentative set names before scoring. Applying changes the simulator, not the game.

**Inventory.json** preserves card keys, rolls, levels and equipment links. Those links do not verify a full roster or final character totals. **Simulator-sets.json** is a set-name patch for eligible equipped builds, not an inventory. The Live ZIP also supports a local HTML viewer and CSVs. [Mapping notes](https://github.com/echoscrip/P5X-Companion/blob/main/offline/README.md#reference-provenance).

### roster and equipped weapons

A live export now reads Awareness (A0–A6) from a separate character list when available. You **do not** need to open each character. The result shows how many Awareness and equipped 5★ ranks were found.

Open **Revelation Cards → Roster** in [P5X-Simulator](https://p5x-simulator.com/?cards=1). **Preview roster** reviews changes to My Roster. **Preview party** reviews just the members in your current rotation. Neither happens automatically. Use **Save roster** to keep a reusable copy.

- **A0 and R0 are real ranks.** A blank means unknown. Only an equipped 5★ supplies an R rank in the simulator. A 4★ stays separate.
- If the character list is missing or ambiguous, you can still use the cards and equipped weapon ranks. Use saved ranks or fill any blanks in the simulator. An equipment link alone does not establish ownership.
- Older files still open. Re-exporting an old inventory cannot recover a list it never saved. Inventory v2 uses the optional `owned`, `awareness`, `weaponStars` and `weaponRefine` fields. No final character stats are inferred.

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

## build from source

No pip packages are required.

```sh
python3 -I -S -B test_companion.py
python3 -I -S -B package.py
```

The two ZIPs and their SHA-256 files appear in `dist/`. On Windows with the Visual Studio .NET desktop build tools and .NET Framework 4.8, also run:

```powershell
py -3.14 -I -S -B build_windows.py
```

The launcher contains the same four application files as the Live ZIP. It opens them in a private session folder, starts your installed Python and removes those session files on exit. It does not install Python, a driver or a background service. Compare each download with its matching `.sha256` file using `Get-FileHash`, `shasum -a 256` or `sha256sum`. A checksum is not a publisher signature.

## pcap instructions

**Windows:** the live edition uses Windows Packet Monitor and a separate helper for one login. Start the app as a normal user. The helper checks for a supported local client and signed Python installation. The preflight does not request elevation or capture traffic.

**macOS / Linux:** the live edition needs an already authorized [Wireshark dumpcap](https://wiki.wireshark.org/CaptureSetup/CapturePrivileges), `lsof`, and a client process owning a supported local IPv4 TCP connection. Do not run Companion as root. These platforms have synthetic transport tests, not verified live game logins. A generic compatibility host, a shared socket or cloud streaming may prevent capture. Use an exported JSON instead if the client cannot be identified.

## related projects

- [P5X-Simulator](https://p5x-simulator.com/) — import, search and compare builds.
