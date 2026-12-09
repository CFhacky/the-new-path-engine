"""Skill identifiers of the vendored engines -> engine skill modifier names.

The engine's skill names are skill_check.SKILL_NAMES (D35E's skill labels,
casefolded with spaces and parentheses as "_", plus PRC8's Truespeak and
Martial Lore); a mod op names one as "skill.<name>", or every skill as
"skill.*". A source skill maps only when its own label is one of those
skills; anything else (an NWN-only or 3.0 skill) is refused by name, never
guessed.

- PRC8 / NWN: vendor/prc8/nwn/nwnprc/trunk/2das/skills.2da. A row's Label
  ("MoveSilently", "Sense_Motive") split at capitals and "_" is the skill's
  label, and its SKILL_* constant is the same words in upper case joined by
  "_" (base nwscript, and include/prc_misc_const.nss:226-236 for rows 28-38).
  SKILL_ALL_SKILLS (base nwscript, not vendored) is every skill.
- OpenTemple / TemplePlus: SkillId (vendor/opentemple/Core/Systems/D20/
  SkillId.cs:5-48), whose names are already in the engine's form. An event
  key of skill + 20 names one skill (DispatcherExtensions.cs:232-248;
  TemplePlus spell_utils.py:805-812); EK_NONE every skill.
"""

from functools import lru_cache
from pathlib import Path
import re
import sys

try:
    from .. import skill_check
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import skill_check

ROOT = Path(__file__).resolve().parents[2]
SKILLS_2DA = ROOT / "vendor" / "prc8" / "nwn" / "nwnprc" / "trunk" / "2das" / "skills.2da"
SKILL_ID_CS = ROOT / "vendor" / "opentemple" / "Core" / "Systems" / "D20" / "SkillId.cs"
ALL = "*"


class UnknownSkill(ValueError):
    """A source skill with no engine skill. ``tag`` is the refusal reason."""

    def __init__(self, source):
        super().__init__(f"unknown skill {source}")
        self.tag, self.source = f"unknown skill {source}", source


def stat(name):
    return "skill." + name


def label(text):
    """The engine skill of a skill label (D35E's, which PCGen and tricalc
    use). Raises UnknownSkill."""
    name = skill_check.skill_of(" ".join(str(text).split()))
    if name is None:
        raise UnknownSkill(" ".join(str(text).split()))
    return name


@lru_cache(maxsize=1)
def prc8_labels():
    """skills.2da row -> Label."""
    rows = {}
    for line in SKILLS_2DA.read_text(encoding="latin-1").splitlines()[3:]:
        cells = line.split()
        if len(cells) > 1 and cells[0].isdigit():
            rows[int(cells[0])] = cells[1]
    return rows


def words(label):
    """A 2da Label as words: "MoveSilently" -> "Move Silently"."""
    return " ".join(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", label).replace("_", " ").split())


def prc8(skill):
    """The engine skill (or "*") of a PRC8 skill: a skills.2da row, its
    SKILL_* constant, or SKILL_ALL_SKILLS. Raises UnknownSkill."""
    if skill == "SKILL_ALL_SKILLS":
        return ALL
    labels = prc8_labels()
    if isinstance(skill, int) and not isinstance(skill, bool):
        label = labels.get(skill)
    elif isinstance(skill, str) and skill.startswith("SKILL_"):
        found = [x for x in labels.values() if words(x).upper().replace(" ", "_") == skill[len("SKILL_"):]]
        label = found[0] if len(found) == 1 else None
    else:
        label = None
    if label is None:
        raise UnknownSkill(skill)
    name = skill_check.skill_of(words(label))
    if name is None:
        raise UnknownSkill(label)
    return name


@lru_cache(maxsize=1)
def skill_ids():
    """SkillId value -> name (SkillId.cs)."""
    text = SKILL_ID_CS.read_text(encoding="utf8")
    return {int(n): name for name, n in re.findall(r"^\s*(\w+)\s*=\s*(\d+),", text, re.M)}


def opentemple(skill):
    """The engine skill of an OpenTemple / TemplePlus SkillId (its name, its
    value, or "skill_<name>"). Raises UnknownSkill."""
    name = skill
    if isinstance(skill, int) and not isinstance(skill, bool):
        name = skill_ids().get(skill)
    if isinstance(name, str):
        name = name.removeprefix("SkillId.").removeprefix("skill_")
    if not isinstance(name, str) or name not in skill_check.SKILL_NAMES:
        raise UnknownSkill(skill)
    return name
