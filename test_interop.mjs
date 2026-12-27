// Exercise the actual bundled converter with synthetic inputs; no browser or game access.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import {indexInventory} from './interop/read.mjs';

const {html, valid, invalid} = JSON.parse(readFileSync(0, 'utf8'));
const script = html.split('<script>')[1].split('</script>')[0];
const convert = runInNewContext(script + '\nconvert;', {document: {getElementById: () => ({})}});
const exportFile = doc => JSON.parse(JSON.stringify(convert(doc).inventory));

for (const doc of valid) {
  const hasGear = doc.weapons?.length !== 0;
  const before = indexInventory(doc);
  const output = exportFile(doc);
  const after = indexInventory(output);
  assert.equal(output.source, 'P5X-Companion');
  assert.deepEqual(output.weapons, hasGear ? valid[0].weapons : []);
  assert.deepEqual(before.weapons, after.weapons);
  assert.deepEqual([...after.cards.values()].map(c => c.level), [25, 0]);
  assert.deepEqual(exportFile(output), output);
  if (hasGear) {
    assert.equal(after.characters.get(1021).awareness, 0);
    assert.equal(after.characters.get(1011).weaponRefine, 0);
    assert.equal(after.characters.get(1021).weaponRefine, undefined);
  } else {
    assert.equal(after.characters.get(1011).awareness, undefined);
    assert.equal(after.characters.get(1011).owned, undefined);
  }
}
// Four-place ties: round toward the even neighbor in either direction.
const ties = structuredClone(valid[0]);
ties.cards[0].substats[0].raw_f32 = 0.0453125;
ties.cards[0].substats[1].raw_f32 = 0.0459375;
ties.cards[0].uninterpreted_flags = {outer_5: 1, detail_6: 0};
const rounded = exportFile(ties).cards[0];
assert.deepEqual(rounded.substats.slice(0, 2).map(line => line.value), [4.5312, 4.5938]);
assert.deepEqual(rounded.uninterpreted_flags, ties.cards[0].uninterpreted_flags);
ties.cards[0].uninterpreted_flags.unexpected = 1;
assert.throws(() => exportFile(ties));
for (const doc of invalid) {
  assert.throws(() => indexInventory(doc));
  assert.throws(() => exportFile(doc));
}
