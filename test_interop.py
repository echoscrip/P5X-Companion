"""Offline contract tests on the synthetic developer kit and packaged browser converter."""
from copy import deepcopy
import json
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
import zipfile


ROOT = Path(__file__).resolve().parent
APP = runpy.run_path(str(ROOT / 'companion.py'))
KIT = ROOT / 'interop'
INDEX = runpy.run_path(str(KIT / 'read.py'))['index_inventory']
EXAMPLE = json.loads((KIT / 'example.json').read_bytes())


def cases():
    legacy = deepcopy(EXAMPLE)
    del legacy['source'], legacy['weapons']
    portable = deepcopy(EXAMPLE)
    portable['weapons'].reverse()
    for row in portable['characters']:
        for key in ('characterId', 'name', 'otherEquipmentTemplate', 'weaponStars', 'weaponRefine'):
            row.pop(key, None)
    unknown = deepcopy(EXAMPLE)
    unknown['characters'].append(dict(code=1031, slotKeys={}, otherEquipmentTemplate=210305))
    empty = deepcopy(EXAMPLE)
    empty['weapons'] = []
    empty['characters'] = deepcopy(portable['characters'])
    for row in empty['characters']:
        row.pop('owned')
        row.pop('awareness')
    return [EXAMPLE, legacy, portable, unknown, empty]


def invalid_cases():
    for keys, value in [
        (('version',), 3), (('cards', 0, 'level'), 26), (('cards', 1, 'level'), -1),
        (('cards', 1, 'card_key'), EXAMPLE['cards'][0]['card_key']),
        (('characters', 0, 'slotKeys'), {}), (('characters', 0, 'awareness'), True),
        (('characters', 1, 'code'), 1011), (('weapons',), []), (('weapons',), None),
        (('weapons', 0, 'equipped_character_code'), 1031), (('weapons', 1, 'equipped_character_code'), 1011),
        (('weapons', 0, 'template_code'), 210103), (('weapons', 0, 'stars'), 4),
        (('weapons', 0, 'refinement'), 1), (('weapons', 0, 'refinement'), False),
        (('weapons', 0, 'refinement'), 7), (('weapons', 0, 'refinement'), None),
    ]:
        bad = deepcopy(EXAMPLE)
        row = bad
        for key in keys[:-1]:
            row = row[key]
        row[keys[-1]] = value
        yield bad


class InteropTests(unittest.TestCase):
    def test_kit_contains_only_public_material(self):
        with zipfile.ZipFile(ROOT / 'dist/P5X-Inventory-Kit.zip') as archive:
            names = ['LICENSE', 'README.md', 'inventory.schema.json', 'example.json', 'read.py', 'read.mjs']
            self.assertCountEqual(archive.namelist(), ['P5X Inventory Kit/'+n for n in names])
            for name in names:
                self.assertEqual(archive.read('P5X Inventory Kit/'+name), (KIT / name).read_bytes())

    def test_python_and_desktop(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'Inventory.json'

            def convert(doc):
                path.write_bytes(json.dumps(doc).encode())
                return APP['build'](APP['read_input'](path))[0]

            for i, doc in enumerate(cases()):
                with self.subTest(case=i):
                    before = INDEX(doc)
                    export = convert(doc)
                    after = INDEX(export)
                    self.assertEqual(export['source'], 'P5X-Companion')
                    has_gear = doc.get('weapons') != []
                    self.assertEqual(export['weapons'], EXAMPLE['weapons'] if has_gear else [])
                    self.assertEqual(before['weapons'], after['weapons'])
                    self.assertEqual([r['level'] for r in after['cards'].values()], [25, 0])
                    self.assertEqual(convert(export), export)
                    if has_gear:
                        self.assertEqual(after['characters'][1021]['awareness'], 0)
                        self.assertEqual(after['characters'][1011]['weaponRefine'], 0)
                        self.assertNotIn('weaponRefine', after['characters'][1021])
                    else:
                        self.assertNotIn('awareness', after['characters'][1011])
                        self.assertNotIn('owned', after['characters'][1011])
            for i, doc in enumerate(invalid_cases()):
                with self.subTest(invalid=i):
                    with self.assertRaises(ValueError):
                        INDEX(doc)
                    with self.assertRaises(ValueError):
                        convert(doc)

    def test_js_and_offline_download(self):
        with zipfile.ZipFile(ROOT / 'dist/P5X-Companion.zip') as archive:
            html = archive.read('P5X Companion.html').decode('utf-8')
        payload = dict(html=html, valid=cases(), invalid=list(invalid_cases()))
        subprocess.run(['node', str(ROOT / 'test_interop.mjs')], check=True, timeout=30,
                       input=json.dumps(payload).encode('utf-8'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
