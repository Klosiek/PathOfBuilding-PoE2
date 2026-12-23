---
name: pob-fork
description: "Calculate Path of Exile 2 builds with this Path of Building fork (Impale included). Use for any PoE2 build question that needs numbers: DPS, EHP, upgrades, support gems, anoints, runes, passives, item comparison, trade search links."
---

# PoE2 build numbers from the PoB fork

Repository: `{{REPO}}`. Command: `python "{{REPO}}/ai/pobai.py" <command> <build> [options] --table`.
Full reference: `{{REPO}}/AI_GUIDE.md`. Read it for variants, config keys and item input.

## Rules

1. Never state a DPS, EHP or upgrade number that a command did not print. Say which skill, boss and Full DPS skills it used.
2. Start with `audit`. Its `not in the numbers` lines are mechanics PoB ignores. Tell the user about the ones that touch the question.
3. 0% does not mean useless. It means that the calculated numbers do not change. Entries marked `NOT FULLY MODELLED`, weapon set passives, utility and duration often show 0%. Never recommend dropping them on that alone.
4. A ranking assumes the build's config. Read the text of a top result before recommending it, and check that its condition holds (low life, minions, ailments, a flask in use). Name the condition.
5. Ask for the main skill when the user has not said it and the build does not make it clear.
6. Imported builds miss quest rewards and conditions. Trust the in-game sheet for absolute defences, and PoB for differences.
7. Trade links are Instant Buyout only. Do not change that.

## Order of work

| Step | Command |
|---|---|
| 1. What is this build, what is missing | `audit BUILD` |
| 2. Fix the scenario | `list skills BUILD`, then use `--skill "..." --boss pinnacle --full-dps "A,B" -c key=value` on every later call |
| 3. Best support gem | `supports BUILD [--group NAME] [--replace GEM]` |
| 4. Best anoint, best rune | `anoints BUILD`, `runes BUILD --slot "Body Armour" --by ehp` |
| 5. Weak spots, points to free up | `worth BUILD --kind items`, `worth BUILD --kind passives --least` |
| 6. Passives to take | `tree BUILD` |
| 7. What to buy | `weights BUILD`, `trade BUILD --slot "Ring 2" --max-price 5 --currency divine` |
| 8. Prove the final pick | `compare BUILD --variants ...` with all changes together |

Gains do not add up: always run step 8 before you name a total.

For Impale builds, list every Attack that extracts Impales in `--full-dps`. Without them Impale damage is too low.
