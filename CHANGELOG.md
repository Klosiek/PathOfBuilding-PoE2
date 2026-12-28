# Changelog (Klosiek fork of Path of Building for PoE2)

## v0.28.2
- Updated to the official Path of Building 0.28.1: game data, skills and passive tree from patch 1.0.1, and about 50 official fixes and additions. Full list: [official v0.28.0 and v0.28.1 changelog](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/v0.28.1/CHANGELOG.md).
- Changes that can move your numbers: generic Exposure is 30% (was 20%), Barrage repeats, damage conversion order, Full DPS with Hollow Palm Technique, Spirit and Charm Slots from equipment in Full DPS, Time-Lost Jewels, default values of Curses applied by items.
- All fork features stay: Impale, Herald of Chayula, poison mods, Summon Squire, Glory and Banners, Emergent Possibility, poe.ninja character import and the AI command line.

## v0.27.7
- With "Show Minion Stats" ticked, the Calcs tab shows "Gem Level" (and Gem Quality) of the skill the minion uses, for example the Squire's Whirling Assault, with a breakdown: level from gem, items and corruption. Before, Gem Level was missing there, and without the tick it shows Summon Squire's own level.

## v0.27.6
- Squire: "+X to Level of all ... Skills" and "+X% to Quality of all Skills" on the Squire's own gear (item set "Squire") now raise the Skill gems socketed in Summon Squire. Before, only the player's gear raised them. Example: Squire gloves with "+2 to Level of all Melee Skills" take Whirling Assault from level 21 to 23.

## v0.27.5
- Emergent Possibility (rune) is calculated. Gloves: 1% of Damage as Extra Damage of a random Element per Rune socketed in equipped items (Soul Cores and Idols do not count, only the active weapon set does). Body Armour: 15% of Chaos Damage from Hits taken as a random Element. Boots: Runic Ward Regeneration Rate while Sprinting (config "Are you Sprinting?").
- "X% of Chaos Damage from Hits taken as Damage of a random Element" also works on other items.
- Augment stats that wrap over two lines are joined when a rune is socketed, so PoB can read them.
- Import: a poe.ninja character page link (poe.ninja/poe2/builds/<league>/character/<account>/<name>) can be pasted in "Import from website". PoB reads the character data from poe.ninja and also imports the Knight's Squire gear (item set "Squire", linked to Summon Squire). A poe.ninja PoB link (poe.ninja/poe2/pob/...) has no Squire gear, because poe.ninja leaves it out of the PoB code.
- If poe.ninja refuses PoB (Response code 403), PoB opens the character page in your web browser. Copy the character data there with the "Copy for PoB" bookmarklet (docs/poeNinjaCharacterImport.md) and paste it into the same import box: the build is imported with the Squire gear.

## v0.27.4
- AI CLI: `audit` lists every mod line PoB leaves out of its numbers, next to the stats, skills and PoB warnings.
- AI CLI: rankings with one command: `supports`, `anoints`, `runes`, and `worth` (what each item, passive or gem adds).
- AI CLI: `trade` makes a trade search link weighted for the build (Instant Buyout only).
- AI CLI: a background server keeps PoB loaded; repeated commands take under a second instead of about 5.
- README and AI_GUIDE.md describe the new AI commands.
- AI CLI: `install-skill` installs an agent skill; `bridge` lets pob4agents (`pob2`) calculate with this fork's engine.

## v0.27.3
- Knight / Squire (from upstream PR #3009, by vaisest): the Squire is calculated as a minion with its own gear (item set "Squire", chosen in the Summon Squire gem) and uses the Skill gems socketed in Summon Squire, including "more Damage per different Skill used". Also Keeper of the Flame, Demon Magus and Spirit Vessel. Character import adds the Squire's gear.
- Holyflame Link (upstream PR #3009): Linked minions gain Fire damage from your maximum Life and take less damage (config "Linked to Minion?").
- Enduring Legacy (The Fallen Formation): socketed Banners apply their Auras all the time with the gem's "less Aura Magnitudes" and "less Area of Effect".
- The Fallen Formation: "Allies in your Presence gain X% of the total Armour / Evasion on your equipped Armour Items" now uses your item Armour / Evasion (was a flat value).
- Valour (1.0): 1% more Armour and Evasion per Valour, 40 maximum. New config "Are you Honourbound?" (counts as maximum Valour) and "Valour".
- Honourbound Blade: Wave of Justice is triggered by your Strikes while Honourbound (5 Valour per wave, refilled at "Valour gained per second", default 2 from a Rare or Unique in your Presence).
- Unstable Ground: enemies on Jagged Ground take 20% increased damage (new config "Is the enemy on Jagged Ground?").
- Glory: Banners compute Glory per second (Power of the enemy hit, max 2 hits per second per monster, 50% less from Uniques, "Skills which require Glory generate X Glory", "Banners gain X Glory per second", increased Glory generation), time to reach the Glory requirement and Banner uptime (sidebar). New config "Average Banner effect over Glory uptime?" scales placed Banner Auras by the uptime. Valour per second (Honourbound) now includes "4 Valour per 10 Glory consumed" and feeds Wave of Justice.
- Enduring Legacy reserves 60 Spirit per socketed Banner; those Banners no longer reserve their own Spirit.
- Bannerlord Standards (config, applied to you and your minions): Karui (+4 total Armour per 10 item Armour), Maraketh (+4 total Evasion per 10 item Evasion), Kalguuran (10% of Damage as extra Lightning + Guard), Vaal (30% of damage taken Recouped as Life).
- Righteous Bastion: Guard equal to 25% of the blocked hit (configured enemy hit) when you have Blocked Recently.
- Oathsworn: choose the Shrine buff gained when you become Honourbound (Acceleration, Massive, Replenishing, Resistance, Diamond).
- Fixed: importing an item without an id could overwrite another item.
- AI CLI: poe.ninja character JSON as build input (adds the Squire's gear), `import --squire`, `export` request command, Squire numbers in a `minion` block.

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
