# ai/

Command line driver for Path of Building PoE2. See [../AI_GUIDE.md](../AI_GUIDE.md).

- `pobai.py`: CLI and background server. Prints JSON. `python ai/pobai.py --help` lists the commands.
- `pobai.lua`: headless core run by LuaJIT inside the prepared `src` copy; JSON request in, JSON out.
- `pobai_advisor.lua`: audit, rankings (supports, anoints, runes, worth) and trade search, loaded by `pobai.lua`.
- `skill/SKILL.md`: agent skill, installed with `pobai.py install-skill`.
- `transpile.py`: rewrites PoB's extended Lua syntax to plain Lua for stock LuaJIT.
- `.cache/`: generated runtime and decoded builds (git-ignored).
