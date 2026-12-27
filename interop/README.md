# P5X inventory JSON

Read a single UTF-8 `Inventory.json` from a desktop or browser export. No simulator, network access or third-party package is needed. [example.json](./example.json) is entirely synthetic: two characters, two equipped weapons, an equipped +25 Sun card and a spare +0 Space card.

## Try it

Run these examples from the extracted kit or this directory. Replace `example.json` with the file the player chooses.

```sh
python3 read.py example.json
```

```python
from read import read_inventory

data = read_inventory("example.json")
owner = data["characters"][1011]
weapon = data["weapons"].get(owner["code"])
sun = data["cards"][owner["slotKeys"]["Sun"]]
print(owner.get("awareness"), weapon["refinement"] if weapon else None, sun["level"])
# 2 0 25
```

In a browser module, take a File from a local file input:

```js
import { indexInventory } from './read.mjs';

export async function openInventory(file) {
  const {characters, weapons, cards} = indexInventory(JSON.parse(await file.text()));
  for (const card of cards.values()) {
    const code = card.equipped_character_code;
    const who = characters.get(code);
    const gear = weapons.get(code);
    console.log(card.card_key, '+' + card.level, who?.code ?? 'spare', gear?.refinement ?? 'unknown');
  }
}
```

The same module runs in Node.js. Pass `JSON.parse(readFileSync(path, 'utf8'))` to `indexInventory` using `readFileSync` from `node:fs`. Both readers keep the original records. The maps are keyed by character code, weapon wearer code and card key respectively.

## Contract

- Check `format: "p5x-inventory"` and numeric `version: 2`. Reject unknown versions, ignore extra fields, and never depend on list order. `source` names the exporting tool, not the account. There is no account UID. Treat a file as one snapshot; do not merge unrelated files by code.
- Use [inventory.schema.json](./inventory.schema.json) (JSON Schema Draft 2020-12) to validate the portable fields on new exports. The readers check joins, duplicate keys, slots, levels and ranks, not every stat or rule. Validate untrusted files against the schema as well. The readers also accept older v2 exports without a weapon list and use explicit character weapon fields when present.
- The portable profile needs no simulator IDs or catalog. Other producers can omit character weapon mirrors. To use such a file with consumers expecting the older fields, open and re-export it with Companion. Preserve unfamiliar fields when editing, including unclassified equipment.

| List | Identity and relationships | Values |
| --- | --- | --- |
| `characters` | Unique numeric `code`. `slotKeys` maps each equipped slot to exactly one `card_key`; it can be empty. | `owned: true` is direct roster evidence. Do not infer ownership from equipment. Optional `awareness` is 0–6. Missing is unknown; 0 means A0. |
| `weapons` | At most one per `equipped_character_code`, joined to `characters[].code`. `template_code` identifies a type, not an instance. | Only recognized equipped 4★ and 5★ weapons. `refinement` is 0–6 or null if unknown. R0 is real. A 4★ R0 is not a 5★ R0. Stored weapons are not included. |
| `cards` | Unique opaque `card_key` per card. A null `equipped_character_code` means unequipped. Many copies can share a `template_code`. | `level` is the actual integer upgrade level, **0 through 25 inclusive**. `slot` is Space, Sun, Moon, Star or Sky. Group sets by numeric `set_code`. Treat `set_match: "candidate"` as tentative. |

Companion also mirrors equipped weapons as `otherEquipmentTemplate`, `weaponStars` and optional `weaponRefine` on the character for older consumers. Do not count these twice. An equipment template alone, with no verified stars, is not a recognized weapon. Absence of a weapon row does not prove the character has nothing equipped. Missing or unmapped names do not make a record invalid.

## Stat lines

Each `main_stats` or `substats` line carries `stat_code`, `unit`, `value` and `raw_f32`. Space has two main lines; other slots have one. An early card can have three substats instead of four. `upgrade_count_inferred` estimates upgrades **on that substat only**. Never use it to reconstruct the card level.

- For `percent`, `value: 6.25` means 6.25%, while `raw_f32: 0.0625` is the multiplier fraction. Use one representation, not both.
- For `flat`, both values are in the same units. `value` is rounded for display. Prefer `raw_f32` for calculations.
- Current flat codes: 242 HP, 262 ATK, 272 DEF, 341 Speed.
- Current percent codes: 243 HP, 263 ATK, 273 DEF, 281 Crit Rate, 291 Crit Mult., 301 Ailment Accuracy, 361 SP Recovery, 371 Pierce Rate, 411 Damage Mult., 671 Healing Effect.

These are card lines, not complete character stats or active set effects. A snapshot does not certify that the entire roster was available. Honor `coverage` and keep unknown ranks distinct from confirmed zeroes.

## License

[MIT](./LICENSE) for this kit only: guide, schema, synthetic example and readers. It does not cover the capture software, catalogs or any player inventory. Use the synthetic example for public tests.
