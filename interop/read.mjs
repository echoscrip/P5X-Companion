// SPDX-License-Identifier: MIT
// Native ES module for browsers and Node. No file access, catalog or dependencies.
function check(ok, message) {
  if (!ok) throw new TypeError(message);
}
const rank = n => Number.isInteger(n) && n >= 0 && n <= 6;

export function indexInventory(doc) {
  check(doc.format === 'p5x-inventory' && doc.version === 2, 'Unsupported inventory');
  const characters = new Map(), weapons = new Map(), cards = new Map(), slots = new Map();
  for (const person of doc.characters) {
    const {code} = person;
    check(Number.isInteger(code) && code >= 1000 && code <= 1999 && !characters.has(code), 'Bad character code');
    check(!('awareness' in person) || rank(person.awareness), 'Bad awareness');
    characters.set(code, person);
    slots.set(code, new Map());
  }

  // Earlier v2 files only carried weapon fields on characters.
  const rows = 'weapons' in doc ? doc.weapons : doc.characters
    .filter(p => 'weaponStars' in p)
    .map(p => ({equipped_character_code: p.code, template_code: p.otherEquipmentTemplate,
      stars: p.weaponStars, refinement: p.weaponRefine ?? null}));
  check(Array.isArray(rows), 'Bad weapon list');
  for (const weapon of rows) {
    const code = weapon.equipped_character_code;
    check(characters.has(code) && !weapons.has(code), 'Bad weapon wearer');
    check(Number.isInteger(weapon.template_code) && weapon.template_code > 0, 'Bad template');
    check([4, 5].includes(weapon.stars), 'Bad rarity');
    check(weapon.refinement === null || rank(weapon.refinement), 'Bad refinement');
    weapons.set(code, weapon);
  }

  for (const card of doc.cards) {
    const {card_key: key, level, equipped_character_code: code, slot} = card;
    check(typeof key === 'string' && /^rc_[0-9a-f]{24}$/.test(key) && !cards.has(key), 'Bad card key');
    check(Number.isInteger(level) && level >= 0 && level <= 25, 'Bad card level');
    check(['Space', 'Sun', 'Moon', 'Star', 'Sky'].includes(slot), 'Bad card slot');
    cards.set(key, card);
    if (code !== null) {
      check(characters.has(code) && !slots.get(code).has(slot), 'Bad card wearer or repeated slot');
      slots.get(code).set(slot, key);
    }
  }

  for (const [code, person] of characters) {
    const keys = person.slotKeys, expected = slots.get(code);
    check(keys && !Array.isArray(keys) && typeof keys === 'object' && Object.keys(keys).length === expected.size &&
      Object.entries(keys).every(([slot, key]) => expected.get(slot) === key), 'Inconsistent equipped cards');
    const weapon = weapons.get(code);
    if (!weapon) {
      check(!('weaponStars' in person || 'weaponRefine' in person), 'Missing weapon');
      continue;
    }
    for (const [field, key] of [['otherEquipmentTemplate', 'template_code'], ['weaponStars', 'stars'],
      ['weaponRefine', 'refinement']]) {
      check(!(field in person) || person[field] === weapon[key], 'Inconsistent weapon');
    }
  }
  return {characters, weapons, cards};
}
