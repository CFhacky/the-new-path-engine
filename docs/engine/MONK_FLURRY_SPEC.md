# Arik’s Monk abilities in the pits

The previous encounter log used the defender’s default label even when the resolver selected Parry. New logs record active_defense and identify actual extra Flurry slots. The pit runner writes a monk count map per seed. Earlier defense labels are unreliable. This change preserves the ordinary defense selection rule.

## What happened

In 1,000 measured bouts Arik began with Narrow Measure and could reveal Talons after disarm or at 116 HP. He used Patient Defense in every bout, spending 7,641 swift actions. He made 4,302 native Dodge rolls and succeeded on 2,098. He parried successfully 2,788 times in 3,100 attempts. These denominators exclude attacks stopped by AC and attacks that bypass ordinary active defense.

The resolver compares remaining Parry with Dodge. Equal scores favor Dodge. The proposed unbalanced interpretation makes committed one-handed Narrow fall back to Dodge. The default card uses Dodge 10, Narrow Parry 13 and Karate/Talon Parry 14. The controller does not independently choose retreat or acrobatic defense.

Greater Flurry is embedded in eligible routines. Its two extra attacks are counted only when actually rolled. The usual unarmed or Talon full routine has four BAB attacks, one speed attack and two Flurry attacks. A sword-only Narrow routine gets no Flurry. Balor has its own exceptional schedule and is excluded from ordinary Flurry counts.

Stunning Fist is committed before an eligible attack, once per round and up to 13 per day. The automatic policy commits early. In the measured sample, 4,109 declarations never produced a save, including terminal hits. Rilvyr saved 281 times. Nine applications succeeded. His Fortitude +23 meets DC 24 even on a 1 numerically, but the natural-one rule still fails and Iron Heart Focus can sometimes reroll. The current stun applies the skip and AC modifiers through the affected turn. The count records applications, not extra turns lost.

## Changing the opening

Each row uses 1,000 bouts, default preparation, seeds 0–999 and the ordinary 232 HP profile. Extra Flurry counts exclude ordinary and speed attacks.

| Opening policy | Arik wins | Extra Flurry rolls | Extra rolls dealing damage | Stuns applied |
|---|---:|---:|---:|---:|
| Unarmed throughout | 4 | 21,837 | 1,013 | 11 |
| Narrow with Monk fallback | 105 | 3,696 | 170 | 2 |
| Reveal at half HP or disarm | 474 | 7,418 | 996 | 9 |
| Talons from the opening | 702 | 14,120 | 1,877 | 18 |

The unarmed profile uses +24 and 1d10+4 before situational effects. The Talon primary starts at +30 with additional damage. Rilvyr begins with high AC, Wall of Blades and Pearl of Black Doubt. The controller does not optimize every combination. These are comparisons of fixed decisions.

## Patient Defense sensitivity

The default maps +4 dodge to d20 AC. The optional --native-patient setting transfers the same four points to native Dodge alone. In the measured trial that gives 9,110 successful Dodges in 10,157 rolls but only 416 victories. More attacks now pass AC and require active defense. In the Narrow-only restraint trial wins rise from 105 to 186. Neither mapping grants both bonuses.

Quivering Palm is absent from the tested card. [Arik’s sheet](https://app.notion.com/p/2fbe821484b081a79c20db298627cd04) gives Monk 11, Rogue 7 and Warlock 2. The [3.5 Monk progression](https://www.d20srd.org/srd/classes/monk.htm) grants Quivering Palm at Monk 15. No separate grant was located on the main or native sheet. Exceptional BAB does not advance that class feature.

## Reproduce

    python examples/characters/pit.py monk-audit --count 1000 --cases unarmed:default:5 talons:default:5 measured:default:5 quiet:default:5 reveal:default:5 layered:default:5 open:default:5 bound:default:5 control:default:5
    python examples/characters/pit.py native-audit --count 1000 --native-patient --cases quiet:default:5 measured:default:5 layered:default:5

All cases remain scoped, unplayed comparisons. See PIT.md for other assumptions.
