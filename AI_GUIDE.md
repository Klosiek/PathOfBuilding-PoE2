# AI guide: using this Path of Building (PoE2) without the UI

This fork of Path of Building PoE2 (official 0.28.1, game version 1.0.1) adds Impale for PoE2 1.0 and a command line driver,
`ai/pobai.py`, so an AI agent or a script can load a build, mock bosses, items, passives, gems and stat lines,
and read DPS / EHP numbers as JSON without clicking through the app.

Read this file first. Every command below prints JSON on stdout. Add `--table` for a short human summary.

## 1. Setup (once)

Requirements: Python 3.8+, LuaJIT 2.1.

| OS | Install |
|---|---|
| Debian/Ubuntu | `sudo apt install luajit libluajit-5.1-dev build-essential` |
| macOS | `brew install luajit` |
| Windows | `scoop install luajit` (or any LuaJIT 2.1 build); or set `POBAI_LUAJIT=C:\path\luajit.exe` |

Then, from the repository root (or the unpacked portable folder, which also contains `ai/`):

```
python ai/pobai.py setup
```

This copies `src/` to `ai/.cache/src`, rewrites PoB's extended Lua syntax (`+=`, `continue`, `?.`, `const`, `|a| ->`)
to plain Lua so stock LuaJIT can run it, and prepares the `lua-utf8` module (Windows: copied from `runtime/`,
Linux/macOS: compiled once). Later commands re-run this step automatically and only for changed files.

The first command starts a background server that keeps PoB loaded, so later commands skip the 5 second start:
a repeated question about the same build takes under a second, a new build about two.
The server listens on 127.0.0.1 only, restarts itself after a code change and exits after 15 idle minutes.
Rankings use up to 4 processes of 0.5 to 1 GB each; the extra ones exit after a minute.

- `pobai.py stop` ends it now. `POBAI_NO_SERVER=1` runs every command on its own. `POBAI_WORKERS=1` limits memory use.
- `pobai.py install-skill` installs a skill for Claude Code that explains this workflow (`--dir ~/.agents/skills` for other agents).

## 2. Getting a build in

`BUILD` in every command can be:

- a PoB XML file (`build.xml`),
- a text file holding a PoB export code,
- the PoB code itself,
- a URL: `https://pobb.in/<id>`, `https://poe.ninja/poe2/pob/<id>`, `https://pastebin.com/<id>`.

poe.ninja character pages (`.../character/<name>`) have no public raw endpoint, and poe.ninja may answer 403
to scripts. Open the page in a browser, copy the code from its Path of Building button and pass the code.

Decode to XML: `python ai/pobai.py import <BUILD> -o build.xml`

### Knight: the Squire's gear

The Squire (Knight's "Summon Squire") has its own equipment. PoB codes exported by poe.ninja do not contain it,
so a Squire build calculates 0 DPS for the Squire unless its gear is added:

- `BUILD` may be the poe.ninja character JSON (the `api/.../character?account=..&name=..` response, saved from the
  browser's network tab). pobai takes its PoB code and adds `squireItems` as an item set named "Squire" that the
  Summon Squire gem uses.
- Or add the gear to any build: `python ai/pobai.py import BUILD --squire squire.json -o build.xml`, where
  `squire.json` is a list of PoE API items (`inventoryId` "MercenaryCompanionWeapon", "...Helm", "...BodyArmour",
  "...Gloves", "...Boots", "...Offhand"), or a JSON object with `squireItems`.
- In a request (`run`), the key `"squireItems": [...]` does the same.

The Squire uses the active Skill gems socketed in Summon Squire. `stats` then shows a `minion` block (Squire DPS,
Life, Armour, ...). Useful config: `linkedToMinion=true` (Holyflame Link on the Squire), `squireSkillsUsed=N`,
`conditionEnemyOnJaggedGround=true` (Unstable Ground), `conditionHonourbound=true` (maximum Valour), and
`--full-dps "Summon Squire"` to get the Squire in FullDPS.

## 3. Commands

| Goal | Command |
|---|---|
| **Start here**: numbers, skills, PoB warnings, mod lines PoB ignores | `pobai.py audit BUILD` |
| Best support gem | `pobai.py supports BUILD [--group NAME] [--replace GEM]` |
| Best amulet anoint | `pobai.py anoints BUILD` |
| Best rune for a socket | `pobai.py runes BUILD --slot "Body Armour" [--socket N]` |
| What each item, passive or gem is worth | `pobai.py worth BUILD --kind items\|passives\|gems [--least]` |
| Trade search link weighted for the build | `pobai.py trade BUILD --slot "Ring 2" [--max-price 5 --currency divine]` |
| All main numbers | `pobai.py stats BUILD --skill "Blade of Night" --boss pinnacle` |
| What is in the build | `pobai.py list skills BUILD`, `list items BUILD [--raw]` |
| Config option names | `pobai.py list config BUILD [filter]` |
| Find a passive | `pobai.py list node BUILD "throat" [--search-stats]` |
| Stat weights | `pobai.py weights BUILD [--preset offence,defence] [--mod "..."]... [--sort-by TotalEHP]` |
| Best passives per point | `pobai.py tree BUILD [--max-points 6] [--smalls]` |
| Any what-if | `pobai.py compare BUILD --variants variants.json` |
| Quick what-ifs | `compare BUILD --mod-each "..." --tree-each NODE --item "SLOT=FILE" --gem-swap "GROUP:OLD=NEW" --boss-each uber` |
| Full control | `pobai.py run request.json` |

`supports`, `anoints`, `runes` and `worth` take `--by dps|fulldps|ehp` (default `dps`, which is CombinedDPS) and `--limit N`.

- `supports` fills a free socket, or swaps out the support that adds the least once the skill has 5. It leaves out gems of a
  family already in the group and Lineage supports already used in the build.
- `anoints` compares with the anoint the amulet has now, so a negative EHP can be the loss of that anoint.
- `verified: true` marks entries that were calculated again with the full, slower calculation.
- `noChange` counts candidates that change nothing in the numbers. PoB may simply not model them.
- `worth --kind passives` lists notables, keystones, sockets and end points, with everything that depends on them (`points`).
- `trade` uses PoB's own weighted search and Instant Buyout (`securable`) only. `--dps-weight` and `--ehp-weight` set the balance.

Options shared by all commands that take a build:

- `--skill NAME` / `--part N`: main skill (exact name from `list skills`).
- `--boss none|boss|pinnacle|uber`: PoB's boss presets (enemy level, resistances, damage).
- `-c KEY=VALUE` (repeatable): any config option from `list config`, e.g. `-c conditionLowLife=true -c enemyLevel=84`.
- `--full-dps "A,B"`: tick "Include in Full DPS" for the socket groups that contain these skills, untick all others.
  Use `--full-dps ""` to untick all. These skills also count as Impale extractors.
- `-m "TEXT"` (repeatable): extra modifier lines, applied like the Configuration tab's Custom modifiers.
- `--scenario JSON|FILE`: a base scenario object (same keys as a variant, below) applied before everything else.
- `--metric KEY`: report extra PoB output keys (any key of `build.calcsTab.mainOutput`).

## 4. Variants (compare / run)

A variant is a JSON object (the `//` comments below are explanations only, not valid JSON). Every variant is calculated from a fresh load of the build plus the base scenario.

```json
{
  "name": "label for the result",
  "skill": "Whirling Blades",              // or {"name": "...", "part": 2, "group": 9}
  "boss": "uber",                          // or an object of enemy config keys
  "config": {"conditionLowLife": true, "enemyLevel": 84},
  "fullDPS": ["Ravenous Swarm", "Repulsion Wave"],
  "mods": ["10% increased Attack Speed", "+100 to maximum Life"],
  "items": [
    {"slot": "Ring 1", "text": "<item text as copied in game with Ctrl+C or from the trade site>"},
    {"slot": "Amulet", "json": {"...": "PoE API item JSON"}},
    {"slot": "Ring 2", "remove": true}
  ],
  "treeAdd": ["Throatseeker", 56265],      // names or node ids; the shortest path is allocated too
  "treeRemove": ["Chaos Inoculation"],     // removing a node also removes nodes that depend on it
  "gems": [
    {"group": "Blade of Night", "replace": "Rapid Attacks II", "with": "Brutality II", "level": 20, "quality": 0},
    {"group": 9, "add": "Execute III"},
    {"group": "Whirling Blades", "remove": "Chain III"},
    {"group": "Blade of Night", "level": 21}
  ]
}
```

On the command line an item can also be copied from another build: `--item "Ring 1=pob:<BUILD>#Ring 2"`
(BUILD is any build input from section 2). Item slot names are the ones `list items` prints
(`Weapon 1`, `Weapon 2`, `Weapon 1 Swap`, `Helmet`, `Body Armour`, `Gloves`, `Boots`, `Amulet`, `Ring 1`, `Ring 2`, `Belt`, `Flask 1`, `Charm 1`, ...).

Raw request for `run` (all fields optional except `command` and `build`):

```json
{"command": "compare", "build": "build.xml",
 "base": {"skill": "Blade of Night", "boss": "pinnacle"},
 "variants": [ ... ], "sortBy": "CombinedDPS",
 "summaryKeys": ["CombinedDPS", "TotalEHP"], "metrics": ["ImpalesPerSecond"], "full": false}
```

Commands for `run`: `stats`, `audit`, `supports`, `anoints`, `runes`, `worth`, `trade`, `compare`, `list-skills`, `list-items`, `list-config`, `find-node`, `tree-candidates`.

## 5. Reading the output

- `stats.*` and `baseline.*`: main skill numbers plus defences. Important keys:
  - `CombinedDPS`: main skill hit + ailments + Impale. Compare upgrades on this.
  - `FullDPS`: sum over skills ticked for Full DPS.
  - `ImpaleDPS`, `ImpaleDPSUncapped`, `ImpalesPerSecond`, `ImpaleExtractionPool`: see section 6.
  - `TotalEHP`, `SecondMinimalMaximumHitTaken`, `<Type>MaximumHitTaken`: effective HP and the biggest hit you survive.
  - `Life`, `EnergyShield`, `Mana`, `Spirit`, `Armour`, `Evasion`, `EvadeChance`, resistances and over-cap.
- `variants[].delta`: every numeric key that changed, with `base`, `value`, `diff`, `pct`.
- `variants[].summary`: % change of the summary keys. `passivePointsDiff`: points the variant spends.
- `warnings`: unknown config keys, mod lines PoB could not parse, nodes/gems/slots not found. Always check them:
  a mod line in `warnings` was ignored, so its delta is 0.
- `error`: the run failed; the message says why.

## 6. Impale (PoE2 1.0) in this fork

- An impaling hit stores 30% of its pre-mitigation physical damage per Impale, scaled by Impale Magnitude.
  Max 20 Impales per target (Shuriken +2). Belmund's Bane style "Impale N times" is supported.
- Attack hits that cannot inflict Impale extract one Impale (plus Excision and Surpassing chance).
  Spectral Impales add chaos and explode for 60%, Electrified add lightning and explode for 40%; both at once is supported.
- Extraction is computed automatically: main skill plus every skill ticked for Full DPS, including minion attacks.
  Triggered skills with a cooldown but no trigger rate (e.g. Repulsion Wave) count once per cooldown, which is an upper bound.
  Impales are extracted strongest first. Config `impaleExtractionRate` overrides the computed rate.
- Verisium Manifestations minions are modelled (minion data from the 1.0 monster entry); `verisiumManifestationCount` sets how many are active (default 10, the limit).
- Useful config keys: `multiplierImpalesExtractedPast8Sec`, `conditionExtractedImpalePast8Sec`, `conditionInflictedImpalePast8Sec`,
  `impaleSpectralElectrifiedPriority`.
- A skill whose every hit impales (e.g. Whirling Blades with Belmund's in both hands) extracts nothing by itself:
  its Impale DPS is 0 unless other extractors are ticked for Full DPS.

## 7. Recommended workflow for an upgrade question

1. `audit BUILD --table` for the skills and for what the numbers leave out, then decide main skill and Full DPS skills.
2. `stats BUILD --skill ... --boss pinnacle` and sanity-check against the in-game character sheet.
   Imported builds often miss config (charges, low life, quest resistances): set them with `-c`.
3. `supports`, `anoints`, `runes`, `worth`, `tree` and `weights` to find candidates, `trade` for a search link.
   Then `compare` with all chosen changes in one variant, because single gains do not add up.
4. Report numbers with the scenario used (skill, boss, Full DPS set, config). Say which mods appeared in `warnings`.
5. Never present a change as an upgrade without a `compare` result for it.

## 8. Limits

- PoB's own limits apply: anything PoB does not model is not in the numbers. Check `warnings` for ignored mod lines.
- Defences from imported builds can be undercounted (quest rewards, conditions). Prefer the in-game sheet for absolute values; use PoB for deltas.
- `compare` loads the build again for every variant (1 to 2 seconds each).

## 9. Using pob4agents with this engine

[pob4agents](https://github.com/Path-of-Agents/pob4agents) (`pob2`) is a separate tool with crafting costs, waystone and tablet
regexes and a mechanics database. On its own engine it has no Impale damage. To run it on this fork's engine:

```
pob2 status                                              # shows engineDir
python ai/pobai.py bridge <engineDir> -o <new folder>    # prints the environment variables to set
```

Set those variables and run `pob2` as usual. Run `bridge` again after an update of this fork. `POB2_OFFLINE=1` keeps `pob2` from
replacing the engine, and also turns off its live prices. Tested with pob2 0.2.23.
