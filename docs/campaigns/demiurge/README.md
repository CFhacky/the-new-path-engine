# The Demiurge’s Great Work

Sixth referee’s edition · The Sun in the Wolf’s Belly · New Path

Start at the Orra bathhouse. The king has grown a daughter to carry the sun. The player can take the part of the maker, the agents or the daughter herself. The six books and two case studies form the eight episodes. For a campaign lasting generations, start with the research rules in Book VI.

## Read in order

1. [The Sun in the Wolf’s Belly](books/00-start.md)
2. [I · The skin of a god](books/01-skin.md)
3. [II · The gate of hungry wives](books/02-gate.md)
4. [III · The bride of the furnace](books/03-bride.md)
5. [IV · When the wolf stands upright](books/04-wolf.md)
6. [V · The price of obedience](books/05-obedience.md)
7. [VI · The sun in the wolf’s belly](books/06-sun.md)
8. [Case I · The son outside the wall and the Emperor](books/07-emperor.md)
9. [Case II · The thirst of a god and Avar](books/08-serrat.md)
10. [Commissioning expeditions and receiving returns](books/09-agents.md)
11. [Eight tactical contacts and maps](books/10-contacts.md)
12. [Ranged attacks, spells and incarnation duels](books/11-crossfire.md)
13. [The Forge · bodies and inborn abilities](books/12-forge.md)
14. [Quick reference and sources](books/13-reference.md)

## Work with the text

Edit the individual chapters above. The master is assembled in filename order. Git stores LF line endings. The assembly step restores the original blank lines, Windows line endings and local links. Private campaign links have been removed. The public copy retains the source titles.

1. [What changed and where to branch](STATUS.md)
2. [Questions for Claude and the referee](BACKLOG.md)
3. [Combat ledger and individual rolls](playtests/Road_Ledger.md)
4. [All four playtests, records and replay commands](playtests/README.md)
5. [Claude review: the guest order, the scar, Neme's two gifts and a rescue trial](CLAUDE_REVIEW.md)

Run this from the project folder to assemble a local copy outside the source tree. The chapter files and playtest records in Git are sufficient for review without access to the Library.

```python
from pathlib import Path
import re, hashlib
parts = sorted(Path('books').glob('*.md'))
text = b''.join(p.read_bytes().rstrip(b'\r\n') + b'\n' * n for p,n in zip(parts,[3]*9+[2,3,2,2,1]))
text = text.replace(b'\n', b'\r\n')
text = re.sub(rb'\]\((?:09-agents|10-contacts|11-crossfire)\.md#', b'](#', text)
Path('Demiurge_Crossfire_Edition.md').write_bytes(text)
print(hashlib.sha256(text).hexdigest())
```

Public edition SHA-256 is `245830350b60b876aeabf4f18da7f7e88a0e732b5b9a7e76d362bb1d30932527`. Expect it to change after editing.
