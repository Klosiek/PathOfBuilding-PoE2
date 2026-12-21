# ai/

Command line driver for Path of Building PoE2. See [../AI_GUIDE.md](../AI_GUIDE.md).

- `pobai.py`: CLI (setup, import, stats, compare, weights, tree, list, run). Prints JSON.
- `pobai.lua`: headless core run by LuaJIT inside the prepared `src` copy; JSON request in, JSON out.
- `transpile.py`: rewrites PoB's extended Lua syntax to plain Lua for stock LuaJIT.
- `.cache/`: generated runtime and decoded builds (git-ignored).
