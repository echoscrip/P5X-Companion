# Companion / offline edition

Open a saved inventory of Revelation Cards, characters and equipped weapons
for [P5X-Simulator](https://p5x-simulator.com/?cards=1).

Windows, macOS and Linux. Extract the ZIP. Open P5X Companion.html in a
current web browser. No installation, server, account or admin access needed.
This is an unsigned, two-file bundle. The separate SHA-256 file checks that
your ZIP matches the published bytes; it is not a publisher signature.

Choose one previously exported Inventory.json (p5x-inventory v2) or a local
p5x-local-card-snapshot/1 JSON. It stays in memory. Close the page to clear it.
This edition does not read packets, game memory or Windows-protected files.
Use the live edition for a new login snapshot. Never share a capture,
a protected file or an inventory you intend to keep private.

- Inventory.json: open it in Simulator > Revelation Cards > Open Inventory
  or read the characters, weapons and cards lists in another tool. Card
  level is an integer from 0 to 25. For a schema, synthetic example and
  readers see https://github.com/echoscrip/P5X-Companion/tree/main/interop.
  Portable keys, numeric codes and raw stat values are retained. Display
  names come from the bundled table. Review uncertain sets in the simulator.
- Cards.csv: a spreadsheet with one row per card. Percentages are in points.
- Simulator-sets.json: only characters with four matching regular cards plus
  Space and catalog names. This is a set-name patch, NOT a card inventory.

In Simulator > Revelation Cards > Roster, review Awareness (A0–A6) and
equipped weapon refinement (R0–R6). The offline edition preserves the ranks
already in your file. It cannot recover missing ranks or read a new login.
Only a 5★ weapon fills the simulator's refinement rank. A 4★ weapon stays
separate. A blank is unknown, not zero. Use Preview Roster or Preview Party
to review changes before applying them.
Search and filters affect the display only; downloads use the complete input.

## Reference provenance

These names come from a versioned community reference table, not an official schema. Public metadata supplied [character identities](https://github.com/P5X-Stuff/p5x-voice-captions/tree/1ff6c1b028ab02f838606267f4407f52423887f9/src/Captions), [early character IDs](https://github.com/TheLostTree/P5XData/blob/b495e7244c374ae2a4f76893dcfbfe6b05db9ced/excel/ConfThief.json), [card templates](https://github.com/TheLostTree/P5XData/blob/b495e7244c374ae2a4f76893dcfbfe6b05db9ced/excel/ConfCardList.json), [set IDs](https://github.com/TheLostTree/P5XData/blob/b495e7244c374ae2a4f76893dcfbfe6b05db9ced/excel/ConfCardSuit.json), [additional set identifiers](https://github.com/OTTYSS/P5X-Russian-translate/blob/1229d9fbd1523fb732271e2d8399e8fea51ca3a6/Dump/ConfDataDevelop/CardSuit.json), [weapon families](https://github.com/TheLostTree/P5XData/blob/b495e7244c374ae2a4f76893dcfbfe6b05db9ced/excel/ConfWeapon.json), [later families](https://github.com/OTTYSS/P5X-Russian-translate/blob/1229d9fbd1523fb732271e2d8399e8fea51ca3a6/Dump/ConfDataDevelop/Weapon.json), and [stat IDs](https://github.com/TheLostTree/P5XData/blob/b495e7244c374ae2a4f76893dcfbfe6b05db9ced/excel/ConfAttr.json). Names and variants use the target simulator's terminology when available.

Where a direct mapping was unavailable, the release period and compatible set pairings helped identify possible names. They do not prove a numeric ID. Confirm suggestions before using them in a search. The application never contacts these sources.
