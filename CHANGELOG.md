# Changelog (Klosiek fork of Path of Building for PoE2)

## v0.27.2
- Herald of Chayula: non-Herald Attack Hits inflict Decay; explosions (Killing Blows / Dreamer's Wrath) deal damage per Decay Consumed from the "Include in Full DPS" Attacks. New "Herald of Chayula" calcs section, sidebar stats and a config override for Decay Consumed per second.
- Poison: Fire/Cold/Lightning damage contributing to Poison Magnitude, "Poison inflicted with this weapon is Necrotic", Lethal Venom (one regular Poison), "Melee Critical Hits Poison the Enemy", "Poisons deal damage X% slower".
- Ambush: new config option "Is the Attack Ambushing?"; "with Ambushing Skills", "Ambushing Hits inflict Poison" and "Damage of Ambushing Hits is Lucky" now work.
- Impale: "Extract an additional Impale on Hit", "Impale Frozen Enemies N times", "Impaling Hits Impale +N times", "Impales N times with Slam Skills", Cold counted as Physical for Impale Magnitude, Impale Magnitude against Pinned targets, "per Impale on target" mods.
- "Projectile Attacks Chain an additional time" (Belmund's Bane implicit), "Physical Damage from Hits also Contributes to Shock Chance".
- Mod cache regenerated: affinity jewels (e.g. Lancing Affinity) now apply every threshold.
- From upstream PRs: Affliction supports no longer apply their duration penalty twice (#2999); "inflicted with this Weapon" ailment magnitude mods now apply (#2663).

## v0.27.1
- PoE2 1.0 Impale: stacks (max 20), Impale Magnitude, Spectral (chaos) and Electrified (lightning) Impales with their explosions.
- Automatic "Impales Extracted per second" from the main skill and every "Include in Full DPS" Attack that cannot Impale.
- Verisium Manifestation minions.
- Full DPS no longer shows "inf" with Living Bolt.
- AI / command line support: ai/pobai.py (stats, compare, weights, tree, list, run; JSON output), AI_GUIDE.md.
