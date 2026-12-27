# SPDX-License-Identifier: MIT
"""Join one inventory without a simulator or catalog. No external dependencies."""
import json
from pathlib import Path
import re


def require(ok, message):
    if not ok:
        raise ValueError(message)


def index_inventory(doc):
    """Return characters by code, weapons by wearer and cards by key."""
    require(doc.get("format") == "p5x-inventory" and doc.get("version") == 2, "Unsupported inventory")
    people, cards, weapons, slots = {}, {}, {}, {}
    for person in doc["characters"]:
        code = person["code"]
        require(type(code) is int and 1000 <= code <= 1999 and code not in people, "Bad character code")
        if "awareness" in person:
            a = person["awareness"]
            require(type(a) is int and 0 <= a <= 6, "Bad awareness")
        people[code] = person
        slots[code] = {}

    rows = doc.get("weapons")
    if "weapons" not in doc:  # Earlier v2 exports only carried these fields on characters.
        rows = [{"equipped_character_code": p["code"], "template_code": p["otherEquipmentTemplate"],
                 "stars": p["weaponStars"], "refinement": p.get("weaponRefine")}
                for p in people.values() if "weaponStars" in p]
    require(isinstance(rows, list), "Bad weapon list")
    for weapon in rows:
        code, rank = weapon["equipped_character_code"], weapon["refinement"]
        require(type(code) is int and code in people and code not in weapons, "Bad weapon wearer")
        require(type(weapon["template_code"]) is int and weapon["template_code"] > 0, "Bad template")
        require(weapon["stars"] in (4, 5), "Bad rarity")
        require(rank is None or type(rank) is int and 0 <= rank <= 6, "Bad refinement")
        weapons[code] = weapon

    for card in doc["cards"]:
        key, level = card["card_key"], card["level"]
        require(re.fullmatch(r"rc_[0-9a-f]{24}", key) and key not in cards, "Bad card key")
        require(type(level) is int and 0 <= level <= 25, "Bad card level")
        cards[key] = card
        code, slot = card["equipped_character_code"], card["slot"]
        require(slot in ("Space", "Sun", "Moon", "Star", "Sky"), "Bad card slot")
        if code is not None:
            require(type(code) is int and code in people and slot not in slots[code], "Bad card wearer or repeated slot")
            slots[code][slot] = key

    for code, person in people.items():
        require(person["slotKeys"] == slots[code], "Inconsistent equipped cards")
        weapon = weapons.get(code)
        if weapon is None:
            require("weaponStars" not in person and "weaponRefine" not in person, "Missing weapon")
            continue
        for field, key in (("otherEquipmentTemplate", "template_code"), ("weaponStars", "stars"),
                           ("weaponRefine", "refinement")):
            if field in person:
                require(type(person[field]) is int and person[field] == weapon[key], "Inconsistent weapon")
    return {"characters": people, "weapons": weapons, "cards": cards}


def read_inventory(path):
    return index_inventory(json.loads(Path(path).read_text(encoding="utf-8")))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    try:
        data = read_inventory(args.file)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.error(str(error))
    print(", ".join(f"{len(rows)} {kind}" for kind, rows in data.items()))
    print("Cards at +25:", sum(c["level"] == 25 for c in data["cards"].values()))
