"""40K tabletop unit names and the FFG roleplay stat block of the same unit.

A Warhammer 40,000 codex profile (WS 4 BS 4 S 4 T 4 ...) is not a conversion
source (system-translator source-protocols.md: "Mechanical data source: FFG
sourcebooks only"). Each unit name of the Codex ``wh40k_wargame`` rows
(reference/wh40k_wargame_index.json, 106 names over 136 rows) is listed here
exactly once:

* ``UNITS``: the name fights as the FFG stat block of the same unit
  (``<block name>-40k``, built by codex_wh40krp from the block's own
  characteristics, Wounds, armour and weapons).
* ``NOT_FOUND``: no FFG book states the unit as a stat block. The tabletop
  profile is never used instead; fight.py stops with the reason. The names
  in ``VEHICLE_PROFILES`` are printed by FFG as vehicle profiles (Structural
  Integrity, facing armour, crew or pilot characteristics): unfinished work
  (the engine has no 40K vehicle rules), not a missing source.

A block is "the same unit" only when the FFG book names that unit. A Watch
Captain is not a Company Captain, a Chaos Terminator is not a Terminator, and
a named Battle-Brother is not the unit he belongs to.

``BOOK_BLOCKS`` are the FFG blocks the Codex has no row for. They are read
from the owner's PDF of the book (codex_wh40krp.read_book_blocks): the text of
the profile box is PRIVATE (private/source-repairs/codex_wh40krp_books.json)
and only its parsed numbers are committed (data/codex_wh40krp/
book_blocks.json), with the sha256 and page of the text they were read from.
"""

import re

K = "wh40krp_adversary|"


def fold(text):
    return " ".join(re.sub(r"[^0-9a-z]+", " ", str(text or "").casefold()).split())


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", str(name).casefold()).strip("-")


def key(book, name):
    return f"{K}{fold(book)}|{fold(name)}"


# FFG blocks the Codex has no row for: the profile box's page (1-based, in
# the owner's PDF) and rectangle (PDF points), read from the rendered page.
# ``hand`` holds a line the page prints as artwork, not in its text layer,
# read by hand from the rendered page.
BOOK_BLOCKS = {
    key("Deathwatch: Core Rulebook", "Termagant"): dict(
        name="Termagant", book="Deathwatch: Core Rulebook", page=372, pdf_page=373,
        clip=(85, 180, 325, 415), hand=["Movement: 4/8/12/24"]),
    key("Only War: Core Rulebook", "Servitor"): dict(
        name="Servitor", book="Only War: Core Rulebook", page=372, pdf_page=373,
        clip=(338, 415, 576, 590), hand=[]),
    key("Rogue Trader: The Navis Primer", "Eldar Farseer"): dict(
        name="Eldar Farseer", book="Rogue Trader: The Navis Primer", page=126, pdf_page=126,
        clip=(290, 178, 530, 615), hand=[]),
}

_BC = "Black Crusade: Core Rulebook"
_EXCESS = "Black Crusade: Tome of Excess"
_BESTIARY = "Rogue Trader: The Koronus Bestiary"
_ANATHEMA = "Dark Heresy: Creatures Anathema"
_ENEMIES = "Only War: Enemies of the Imperium"

# Tabletop unit name (as the Codex row spells it, OCR damage included) ->
# (FFG book, block name, why this block is that unit when the names differ).
UNITS = {
    "Space Marine": (_BC, "Space Marine", ""),
    "Servitor": ("Only War: Core Rulebook", "Servitor", ""),
    "Ork": (_ANATHEMA, "Ork Boy", "the rank-and-file Ork is the FFG Ork Boy"),
    "N0b": (_ENEMIES, "Nob", "the row's name is the OCR of Nob"),
    "Warboss": (_ENEMIES, "Warboss", ""),
    "Runtherd": (_BESTIARY, "Runtherd", ""),
    "Dire Avenger": (_ANATHEMA, "Dire Avenger", ""),
    "SwoopingHwk": (_BESTIARY, "Swooping Hawk", "the row's name is the OCR of Swooping Hawk"),
    "Dark Reaper": (_BESTIARY, "Dark Reaper", ""),
    "Farseers": ("Rogue Trader: The Navis Primer", "Eldar Farseer", ""),
    "Termagant": ("Deathwatch: Core Rulebook", "Termagant", ""),
    "Harlequ~n": (_BC, "Harlequin", "the row's name is the OCR of Harlequin"),
    "Harlequin": (_BC, "Harlequin", ""),
    "Shadowseer": (_BC, "Shadowseer", ""),
    "Death Jester": (_EXCESS, "Death Jester", ""),
    "Great Harlequin": (_EXCESS, "Troupe Master",
                        "Tome of Excess calls the troupe's commander, who plays the Laughing "
                        "God, the Troupe Master: the tabletop Great Harlequin"),
    "Gt Harlequin": (_EXCESS, "Troupe Master", "Great Harlequin, abbreviated in the summary table"),
}

_SEARCHED = ("searched the Codex wh40krp_adversary rows and the text of every Dark Heresy, "
             "Rogue Trader, Deathwatch, Black Crusade and Only War book under "
             "I:/Sourcebooks/_text/Warhammer/40K Roleplay")
_NAMED = ("a named Chapter character: no FFG book prints a stat block for him (" + _SEARCHED + ")")
_RANK = ("no FFG stat block of this Space Marine rank or squad: the FFG lines print one Space "
         "Marine adversary (Black Crusade core, 'Space Marine') and build the rest as Deathwatch "
         "player characters (" + _SEARCHED + ")")
_VEHICLE = ("FFG prints this as a vehicle profile only ({where}): Structural Integrity and "
            "facing armour, no characteristics or Wounds, and the weapons fire on the crew's "
            "Ballistic Skill, which the profile does not print. Needs the 40K vehicle rules "
            "and an owner ruling on the crew")
_DREAD = ("FFG prints the Dreadnought as a walker chassis ({where}): Strength, Toughness, "
          "Structural Integrity and facing armour, with Weapon Skill, Ballistic Skill and the "
          "rest marked 'Uses Pilot Stats'. Needs the 40K vehicle rules and an owner ruling on "
          "the interred pilot")
_RITES = "Deathwatch: Rites of Battle, chapter IV"

# Reason -> the tabletop names it covers.
_NOT_FOUND_GROUPS = [
    (_NAMED, [
        "Lord Dante", "Dante", "Brother-Captain Tycho", "Cpt. Tycho", "Tycho", "Mephiston",
        "Brother Corbulo", "Corbulo", "Chaplain Lemartes", "Lemartes", "Marneus Calgar",
        "Marneus Calqar", "Cato Sicarius", "Varro Tigurius", "Ortan Cassius", "Sergeant Telion",
        "Antaro Chronus", "Chronus", "Pedro Kantor", "Darnath Lysander", "Kayvaan Shrike",
        "Vulkan He'stan", "Kor'sarro Khan"]),
    (_RANK, [
        "Death Company", "Company", "Honor Guard", "Honour Guard", "Veteran", "Veteran Sgt",
        "Chaplain", "Librarian", "Captain", "Company Captain", "Terminator",
        "Terminator Sergeant", "Techmarine", "Scout", "Scout Sergeant", "Chapter Master",
        "Chapter Champion", "Company Champion", "Apothecary", "Space Marine Sergeant",
        "Space Marine Sgt", "Master of the Forge"]),
    ("the Legion of the Damned Battle-Brother of Deathwatch: Honour the Chapter (PDF p. 121) is a "
     "template added to a fallen player character's own profile (+2d10 WS, Wounds +10), not a "
     "stat block: it has no characteristics of its own", ["Damned Legionnaire", "Damned Sergeant"]),
    (_DREAD.format(where=_RITES + ", PDF pp. 181-182"),
     ["Dreadnought", "Venerable Dreadnought", "Ironclad Dreadnought", "Ironclad"]),
    (_DREAD.format(where="Deathwatch: First Founding, PDF p. 42, on the Rites of Battle rules"),
     ["Furioso Dreadnought", "Furioso"]),
    (_VEHICLE.format(where=_RITES), [
        "Drop Pod", "Land Raider", "Land Raider Crusader", "Land Raider Redeemer", "Land Speeder",
        "Land Speeder Storm", "Predator/Baal Predator", "Razorback", "Rhino", "Vindicator",
        "Whirlwind"]),
    ("the tabletop Predator is the battle tank. " + _VEHICLE.format(where=_RITES) + ". The "
     "fighter predator-40k is another thing: the Koronus Bestiary's generic predatory beast",
     ["Predator"]),
    ("a Space Marine on a bike: FFG prints the Space Marine Bike and its Attack Bike upgrade as "
     "a vehicle profile (" + _RITES + ", PDF p. 176) ridden by a player character, and no stat "
     "block of the rider", ["Biker", "Biker Sergeant", "Space Marine Biker", "Scout Biker",
                   "Scout Biker Sergeant", "Attack Bike"]),
    ("no FFG Harlequin jetbike: the only Eldar jetbike profile is the Dark Eldar Reaver "
     "Jetbike, a vehicle (Rogue Trader: The Soul Reaver, PDF p. 140)",
     ["Harlequin Jetbike", "Harl. Jetbike", "Harl. Jetbike Ld"]),
    (_VEHICLE.format(where="the Dark Eldar Venom, Rogue Trader: The Soul Reaver, PDF p. 140"),
     ["Venom"]),
    ("no FFG stat block: the Harlequin blocks are the Harlequin, Shadowseer (Black Crusade "
     "core), Death Jester and Troupe Master (Tome of Excess); the Troupe Master is the Great "
     "Harlequin, and no book prints the squad leader or the Solitaire (" + _SEARCHED + ")",
     ["Troupe leader", "Troupe Ld", "Solitaire"]),
    ("no FFG stat block: the Ork blocks (Boy, Nob, Meganob, Warboss, Runtherd, Mekboy, Weirdboy "
     "and others) include no second-edition Bigboss, and Madboyz are an Insanity rule for Ork "
     "player characters (Rogue Trader: Into the Storm, The Navis Primer), not a block ("
     + _SEARCHED + ")", ["Bigboss", "Madboy"]),
    ("no FFG stat block: Dark Heresy: The Lathe Worlds gives the Electro-Priest as a player "
     "background and career ranks only (PDF p. 12) (" + _SEARCHED + ")", ["Electro Priests"]),
    ("a second-edition generic character tier (Champion, Hero, Mighty Hero) of the Codex "
     "Imperialis army lists, not a unit: no FFG block corresponds",
     ["Champion", "Hero", "MightyHero", "MlghtyHero"]),
    ("the Squat Ancestor Lord: no FFG book prints a Squat stat block (" + _SEARCHED + ")", ["Lord"]),
    ("no FFG stat block of the Chaos Beastman or the Hound of Chaos (the Flesh Hound of Khorne "
     "is a daemon, another creature) (" + _SEARCHED + ")", ["Beastman", "Hound"]),
    ("no FFG stat block of the Genestealer Hybrid: the books state the Genestealer, Purestrain "
     "Genestealer and Broodlord only (" + _SEARCHED + ")", ["Hybrid"]),
]
NOT_FOUND = {name: why for why, names in _NOT_FOUND_GROUPS for name in names}
# The NOT_FOUND names an FFG book prints as a vehicle or walker profile: the
# source exists and is not converted yet.
VEHICLE_PROFILES = frozenset(name for name, why in NOT_FOUND.items()
                             if "vehicle profile" in why or "walker chassis" in why)


def forms(name):
    """The spellings fight.py takes for a tabletop unit name: the name itself
    (fight.py lower-cases what it is given), its slug, and the slug with the
    ``-wh40k`` suffix the tabletop rows carry."""
    return [name.casefold(), slug(name), slug(name) + "-wh40k"]


CELL = re.compile(r"\d{2,3}|[\u2013\u2014\u2212-]{1,2}")


def characteristic_row(text):
    """{characteristic: cell} from a profile box's own text: the nine cells
    printed after the WS ... Fel header and before Movement or Wounds. The
    40K lines print every characteristic as two digits ("05") or a dash; the
    Unnatural-characteristic bubbles above the row ("(10)", a lone "7") are
    not cells. None unless exactly nine cells are there."""
    from .statblock import CHARACTERISTICS
    head = re.search(r"\bFel\b", text, re.I)
    if not head:
        return None
    rest = text[head.end():]
    stop = re.search(r"\b(?:Movement|Move|Wounds)\b", rest)
    cells = [t for t in (rest[: stop.start()] if stop else rest).split() if CELL.fullmatch(t)]
    if len(cells) != len(CHARACTERISTICS):
        return None
    return dict(zip(CHARACTERISTICS, cells))
