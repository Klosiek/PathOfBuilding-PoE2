# Path of Building 2 Community
## Welcome to Path of Building 2, an offline build planner for Path of Exile 2!

<p float="middle">
  <img alt="Tree tab" src="https://github.com/user-attachments/assets/225bf25f-1ac4-4639-b280-565a24d2a2fc" width="48%" />
  <img alt="Items tab" src="https://github.com/user-attachments/assets/de8e6dc0-1e1a-46c5-b8a4-18877e67d48d" width="48%" />
</p>

> **This is an extended fork** of [PathOfBuildingCommunity/PathOfBuilding-PoE2](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2) for PoE2 1.0.
> The app updates only from this fork (branch `main`).

## What this fork adds
* **Impale (PoE2 1.0)**: Spectral and Electrified Impales with their explosions, and Impales Extracted per second worked out from your skills
* **Minions**: Verisium Manifestations, and the Knight's Squire with its own gear
* **Knight**: Valour, Glory and Banner uptime, Enduring Legacy, Bannerlord Standards
* **Herald of Chayula**: Decay and explosions
* **Poison (PoE2 1.0)**: elemental damage contributing to Poison, Necrotic Poison from weapons, Lethal Venom limit, Ambush
* **AI support**: a command line that lets an AI assistant calculate, rank and shop for your build ([see below](#ai-support))

The [changelog](CHANGELOG.md) has the details.

## Download
Head over to the [Releases](https://github.com/Klosiek/PathOfBuilding-PoE2/releases) page and download `PoB2-portable.zip`.
Unzip it anywhere and run `Path of Building-PoE2.exe`.

## AI support
AI assistants (Claude, ChatGPT, Codex and others) and scripts can use this fork without opening the app. The answers come from
Path of Building's own calculations, not from the AI's memory.

A build can be a PoB code, an XML file, or a pobb.in, poe.ninja PoB or pastebin link. Commands print JSON; add `--table` for a short summary.

| Question | Command |
|---|---|
| What is this build, and what does PoB leave out of its numbers? | `python ai/pobai.py audit BUILD` |
| Which support gem adds the most? | `python ai/pobai.py supports BUILD --skill "Blade of Night"` |
| Which amulet anoint is best? | `python ai/pobai.py anoints BUILD` |
| Which rune is best for a socket? | `python ai/pobai.py runes BUILD --slot "Body Armour" --by ehp` |
| What is each item, passive or gem worth? | `python ai/pobai.py worth BUILD --kind items` |
| Which passives are best per point? | `python ai/pobai.py tree BUILD` |
| Which stats matter most? | `python ai/pobai.py weights BUILD` |
| What should I buy? | `python ai/pobai.py trade BUILD --slot "Ring 2"` (Instant Buyout link, weighted for the build) |
| What if I change several things? | `python ai/pobai.py compare BUILD --variants variants.json` |

A 0% result can mean that PoB does not model something, not that it is useless. `audit` lists those lines.

### Setup
1. Install Python 3.8+ and LuaJIT 2.1 (Windows: `scoop install luajit`). Linux and macOS steps are in [AI_GUIDE.md](AI_GUIDE.md#1-setup-once).
2. In the folder of this repository or of the unzipped release, run `python ai/pobai.py setup`.
3. For Claude Code, run `python ai/pobai.py install-skill`. It teaches Claude when and how to use these commands.
   For other agents, add `--dir ~/.agents/skills` or point the agent at [AI_GUIDE.md](AI_GUIDE.md).

The first command starts a background process that keeps PoB loaded, so follow-up questions about the same build are answered faster.
It is reachable only from your computer and exits after 15 idle minutes. `python ai/pobai.py stop` ends it at once.

### Together with pob4agents
[pob4agents](https://github.com/Path-of-Agents/pob4agents) adds crafting costs and waystone regexes. `python ai/pobai.py bridge` lets it
calculate with this fork's engine, Impale included. See [AI_GUIDE.md](AI_GUIDE.md#9-using-pob4agents-with-this-engine).

## Features
* Comprehensive offence + defence calculations:
  * Calculate your skill DPS, damage over time, life/mana/ES totals and much more!
  * Can factor in auras, buffs, charges, curses, monster resistances and more, to estimate your effective DPS
  * Also calculates life/mana reservations
  * Shows a summary of character stats in the side bar, as well as a detailed calculations breakdown tab which can show you how the stats were derived
  * Supports all skills and support gems, and most passives and item modifiers
    * Throughout the program, supported modifiers will show in blue and unsupported ones in red
  * Full support for minions
  * Support for party play and support builds
* Passive skill tree planner:
  * Support for jewels including most radius/conversion and timeless jewels
  * Features alternate path tracing (mouse over a sequence of nodes while holding shift, then click to allocate them all)
  * Fully integrated with the offence/defence calculations; see exactly how each node will affect your character!
  * Can import PathOfExile.com and PoEPlanner.com passive tree links; links shortened with PoEURL.com also work
* Skill planner:
  * Add any number of main or supporting skills to your build
  * Supporting skills (auras, curses, buffs) can be toggled on and off
  * Automatically applies Socketed Gem modifiers from the item a skill is socketed into
  * Automatically applies support gems granted by items
* Item planner:
  * Add items from in game by copying and pasting them straight into the program!
  * Automatically adds quality to non-corrupted items
  * Search the trade site for the most impactful items
  * Fully integrated with the offence/defence calculations; see exactly how much of an upgrade a given item is!
  * Contains a searchable database of all uniques that are currently in game (and some that aren't yet!)
    * You can choose the modifier rolls when you add a unique to your build
    * Includes all league-specific items and legacy variants
  * Features an item crafting system:
    * You can select from any of the game's base item types
    * You can select prefix/suffix modifiers from lists
    * Custom modifiers can be added, with Master and Essence modifiers available
  * Also contains a database of rare item templates:
    * Allows you to create rare items for your build to approximate the gear you will be using
    * Choose which modifiers appear on each item, and the rolls for each modifier, to suit your needs
    * Has templates that should cover the majority of builds
* Other features:
  * You can import passive tree, items, and skills from existing characters
  * Share builds with other users by generating a share code
  * Automatic updating; most updates will only take a couple of seconds to apply

## Changelog
You can find the full version history [here](CHANGELOG.md).

## Contribute
You can find instructions on how to contribute code and bug reports [here](CONTRIBUTING.md).

## Licence
[MIT](https://opensource.org/licenses/MIT)

For 3rd-party licences, see [LICENSE](LICENSE.md).
The licencing information is considered to be part of the documentation.
