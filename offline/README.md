# P5X Companion / Offline edition

Windows, macOS and Linux. Extract the ZIP. Open P5X Companion.html in a
current web browser. No installation, server, account or admin access needed.
This is an unsigned, two-file bundle. The separate SHA-256 file checks that
your ZIP matches the published bytes; it is not a publisher signature.

Choose one previously exported Inventory.json (p5x-inventory v2) or a local
p5x-local-card-snapshot/1 JSON. It stays in memory. Close the page to clear it.
This edition does not read packets, game memory or Windows-protected files.
Use the original Windows tool for a new live capture. Never share a capture,
a protected file or an inventory you intend to keep private.

- Inventory.json: import this into Simulator > Cards > Open inventory.
  Portable keys, numeric codes and raw stat values are retained. Display
  names come from the bundled table. Review uncertain sets in the simulator.
- Cards.csv: a spreadsheet with one row per card. Percentages are in points.
- Simulator-sets.json: only characters with four matching regular cards plus
  Space and catalog names. This is a set-name patch, NOT a card inventory.

Equipment references do not establish a complete roster or character totals.
Search and filters affect the display only; downloads use the complete input.

## Reference provenance

These names are a versioned community crosswalk, not a SEGA-provided schema. Public metadata supplied [character identities](https://github.com/P5X-Stuff/p5x-voice-captions/tree/1ff6c1b028ab02f838606267f4407f52423887f9/src/Captions), [early character IDs](https://github.com/TheLostTree/P5XData/blob/b495e7244c374ae2a4f76893dcfbfe6b05db9ced/excel/ConfThief.json), [card templates](https://github.com/TheLostTree/P5XData/blob/b495e7244c374ae2a4f76893dcfbfe6b05db9ced/excel/ConfCardList.json), [set IDs](https://github.com/TheLostTree/P5XData/blob/b495e7244c374ae2a4f76893dcfbfe6b05db9ced/excel/ConfCardSuit.json), [additional set identifiers](https://github.com/OTTYSS/P5X-Russian-translate/blob/1229d9fbd1523fb732271e2d8399e8fea51ca3a6/Dump/ConfDataDevelop/CardSuit.json), and [stat IDs](https://github.com/TheLostTree/P5XData/blob/b495e7244c374ae2a4f76893dcfbfe6b05db9ced/excel/ConfAttr.json). Names and variants use the target simulator's terminology when available.

Where a direct mapping was unavailable, candidate labels were compared with available set pairings and SEGA's update lists for [4.0](https://persona5x.com/news/details/000976goyuymfh.html), [4.3](https://persona5x.com/news/details/001112nfpqmhgy.html), [4.9](https://persona5x.com/news/details/001329twxkijlx.html) and [5.0](https://persona5x.com/news/details/001567P6EjYQmM.html). Release cohorts support an inference, not a numeric ID guarantee. The application never contacts these sources.
