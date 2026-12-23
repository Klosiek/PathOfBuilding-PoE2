#!/usr/bin/env python3
"""pobai - command line access to Path of Building (PoE2) for AI agents and scripts. Start with `audit BUILD`.

Every command prints JSON on stdout (use --table for a short human summary).
Run `python ai/pobai.py --help` or read ai/AI_GUIDE.md.
"""
import argparse
import base64
import json
import os
import platform
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import zlib

AI_DIR = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(AI_DIR)
if os.path.isdir(os.path.join(REPO, "src")):  # git checkout
    SRC = os.path.join(REPO, "src")
    RUNTIME = os.path.join(REPO, "runtime")
else:  # portable release: src and runtime files live together in the app folder
    SRC = REPO
    RUNTIME = REPO
CACHE = os.environ.get("POBAI_CACHE", os.path.join(AI_DIR, ".cache"))
RUN_DIR = os.path.join(CACHE, "src")
IS_WIN = platform.system() == "Windows"
MARKER = "@@POBAI_JSON@@"
END_MARKER = "@@POBAI_END@@"
READY_MARKER = "@@POBAI_READY@@"
SERVER_FILE = os.path.join(CACHE, "server.json")
SERVER_IDLE_SECONDS = 15 * 60
EXTRA_WORKER_IDLE_SECONDS = 60  # each process takes 0.5 to 1 GB of memory, so only the first one is kept
SHARDED_COMMANDS = {"supports", "anoints", "runes"}  # split over several LuaJIT processes, see Pool.run_split()
DEFAULT_LEAGUE = "Conquerors of Wraeclast"

# Stat lines used by `weights` when no --mod is given. Each is tried alone on top of the build.
WEIGHT_PRESETS = {
    "offence": [
        "10% increased Attack Speed",
        "Gain 10% of Damage as Extra Physical Damage",
        "20% increased Physical Damage",
        "Adds 10 to 20 Physical Damage to Attacks",
        "20% increased Impale Magnitude",
        "+1 to Level of all Projectile Skills",
        "+1 to Level of all Melee Skills",
        "20% increased Critical Hit Chance",
        "+20% to Critical Damage Bonus",
        "20% increased Chaos Damage",
        "20% increased Lightning Damage",
        "+50 to Dexterity",
        "10% increased Skill Speed",
    ],
    "defence": [
        "+100 to maximum Life",
        "10% increased maximum Life",
        "+100 to maximum Energy Shield",
        "20% increased maximum Energy Shield",
        "+500 to Armour",
        "+500 to Evasion Rating",
        "+10% to all Elemental Resistances",
        "+10% to Chaos Resistance",
        "+5% to maximum Fire Resistance",
        "+5% to maximum Chaos Resistance",
        "10% increased Movement Speed",
    ],
}


# ----------------------------------------------------------------------------
# Setup: luajit + transpiled copy of src
# ----------------------------------------------------------------------------
def find_luajit():
    env = os.environ.get("POBAI_LUAJIT")
    if env:
        return env
    for name in ("luajit", "luajit.exe", "luajit-2.1"):
        p = shutil.which(name)
        if p:
            return p
    return None


def transpile_tree(force=False):
    """Copy src -> .cache/src and rewrite PoB's extended Lua syntax so stock LuaJIT can run it."""
    sys.path.insert(0, AI_DIR)
    import transpile  # noqa: E402
    os.makedirs(RUN_DIR, exist_ok=True)
    changed = 0
    for root, dirs, files in os.walk(SRC):
        rel = os.path.relpath(root, SRC)
        if rel.split(os.sep)[0] in ("Export", "ai", ".git"):
            dirs[:] = []
            continue
        out_root = os.path.join(RUN_DIR, rel)
        os.makedirs(out_root, exist_ok=True)
        for f in files:
            sp = os.path.join(root, f)
            dp = os.path.join(out_root, f)
            if not force and os.path.exists(dp) and os.path.getmtime(dp) >= os.path.getmtime(sp):
                continue
            if f.endswith(".lua"):
                with open(sp, encoding="utf-8", errors="surrogateescape") as fh:
                    s = fh.read()
                s = transpile.transpile_source(s, sp)
                with open(dp, "w", encoding="utf-8", errors="surrogateescape") as fh:
                    fh.write(s)
            else:
                shutil.copy2(sp, dp)
            changed += 1
    stamp = os.path.join(CACHE, "stamp")
    if changed or not os.path.exists(stamp):
        with open(stamp, "w", encoding="utf-8") as fh:
            fh.write(str(changed))
    return changed


def ensure_utf8_module():
    """lua-utf8 native module. Windows: PoB ships lua-utf8.dll. Linux/macOS: build it once."""
    if IS_WIN:
        dll = os.path.join(RUNTIME, "lua-utf8.dll")
        dst = os.path.join(RUN_DIR, "lua-utf8.dll")
        if os.path.exists(dll) and not os.path.exists(dst):
            shutil.copy2(dll, dst)
        return os.path.exists(dst)
    so = os.path.join(RUN_DIR, "lua-utf8.so")
    if os.path.exists(so):
        return True
    cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    inc = None
    for d in ("/usr/include/luajit-2.1", "/usr/local/include/luajit-2.1", "/opt/homebrew/include/luajit-2.1"):
        if os.path.exists(os.path.join(d, "lua.h")):
            inc = d
    if not cc or not inc:
        sys.stderr.write("pobai: need a C compiler and LuaJIT headers (apt install luajit libluajit-5.1-dev build-essential)\n")
        return False
    tmp = tempfile.mkdtemp(prefix="luautf8-")
    url = "https://raw.githubusercontent.com/starwing/luautf8/master/"
    for f in ("lutf8lib.c", "unidata.h"):
        urllib.request.urlretrieve(url + f, os.path.join(tmp, f))
    flags = ["-O2", "-shared", "-fPIC"] + (["-undefined", "dynamic_lookup"] if platform.system() == "Darwin" else [])
    subprocess.check_call([cc] + flags + ["-I" + inc, os.path.join(tmp, "lutf8lib.c"), "-o", so])
    return True


def setup(force=False, quiet=False):
    luajit = find_luajit()
    if not luajit:
        raise SystemExit("pobai: luajit not found. Linux: apt install luajit libluajit-5.1-dev; "
                         "Windows: install LuaJIT 2.1 (e.g. `scoop install luajit`) or set POBAI_LUAJIT")
    n = transpile_tree(force)
    ok = ensure_utf8_module()
    if not quiet:
        sys.stderr.write("pobai: runtime ready (%d files updated, lua-utf8 %s)\n" % (n, "ok" if ok else "MISSING"))
    return luajit


# ----------------------------------------------------------------------------
# Running the Lua core
# ----------------------------------------------------------------------------
def lua_env():
    env = dict(os.environ)
    lua_dir = os.path.join(RUNTIME, "lua")
    env["LUA_PATH"] = ";".join([os.path.join(lua_dir, "?.lua"), os.path.join(lua_dir, "?", "init.lua"), "./?.lua", ";"])
    env["LUA_CPATH"] = ";".join(["./?.dll" if IS_WIN else "./?.so", ";"])
    return env


def write_request(req):
    fd, path = tempfile.mkstemp(suffix=".json", prefix="pobai-req-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(req, fh)
    return path


def run_request(req, verbose=False):
    """Run one request in the background server (starts it when needed), or in a one-off process without it."""
    luajit = setup(quiet=True)
    if not verbose and not os.environ.get("POBAI_NO_SERVER"):
        res = server_request(req)
        if res is not None:
            return res
    path = write_request(req)
    try:
        p = subprocess.run([luajit, os.path.join(AI_DIR, "pobai.lua"), path], cwd=RUN_DIR, env=lua_env(),
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace")
    finally:
        os.unlink(path)
    out = p.stdout
    if MARKER not in out:
        sys.stderr.write(out[-4000:] + "\n" + p.stderr[-4000:])
        raise SystemExit("pobai: Lua core failed (exit %s)" % p.returncode)
    if verbose:
        sys.stderr.write(out.split(MARKER)[0])
    return json.loads(out.split(MARKER, 1)[1])


# ----------------------------------------------------------------------------
# Background server: keeps PoB loaded in a few LuaJIT processes, so a command skips the start-up time.
# Listens on 127.0.0.1 only, asks for the token in .cache/server.json, and exits after 15 idle minutes.
# ----------------------------------------------------------------------------
def fingerprint():
    """Changes when the prepared runtime or the pobai scripts change; an older server is then replaced."""
    parts = []
    for path in (os.path.join(CACHE, "stamp"), os.path.join(AI_DIR, "pobai.lua"), os.path.join(AI_DIR, "pobai_advisor.lua"), os.path.join(AI_DIR, "pobai.py")):
        parts.append(str(os.stat(path).st_mtime_ns) if os.path.exists(path) else "-")
    return ":".join(parts)


class Worker:
    """One LuaJIT process with PoB loaded. Used by one request at a time."""

    def __init__(self):
        self.lock = threading.Lock()
        self.proc = None
        self.last = 0

    def stop_if_idle(self, seconds):
        if self.proc is not None and time.time() - self.last > seconds and self.lock.acquire(blocking=False):
            try:
                self.proc.stdin.close()  # end of input: the process exits
                self.proc.wait(timeout=10)
                self.proc.stdout.close()
                self.proc = None
            finally:
                self.lock.release()

    def start(self):
        flags = subprocess.CREATE_NO_WINDOW if IS_WIN else 0
        self.proc = subprocess.Popen([find_luajit(), os.path.join(AI_DIR, "pobai.lua"), "--server"], cwd=RUN_DIR, env=lua_env(),
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     text=True, encoding="utf-8", errors="replace", creationflags=flags)
        self.read_until(READY_MARKER)

    def read_until(self, marker):
        lines = []
        for line in self.proc.stdout:
            if line.strip() == marker:
                return lines
            lines.append(line)
        self.proc = None
        raise RuntimeError("Lua core stopped: " + "".join(lines)[-2000:])

    def run(self, req):
        """Call with the lock held."""
        if self.proc is None or self.proc.poll() is not None:
            self.start()
        path = write_request(req)
        try:
            self.proc.stdin.write(path + "\n")
            self.proc.stdin.flush()
            text = "".join(self.read_until(END_MARKER))
        finally:
            os.unlink(path)
            self.last = time.time()
        return json.loads(text.split(MARKER, 1)[1])


class Pool:
    def __init__(self, size):
        self.workers = [Worker() for _ in range(size)]

    def run(self, req):
        if req.get("command") in SHARDED_COMMANDS and len(self.workers) > 1:
            return self.run_split(req)
        for w in self.workers:
            if w.lock.acquire(blocking=False):
                try:
                    return w.run(req)
                finally:
                    w.lock.release()
        with self.workers[0].lock:
            return self.workers[0].run(req)

    def run_split(self, req):
        n = len(self.workers)
        results = [None] * n

        def one(i):
            try:
                with self.workers[i].lock:
                    results[i] = self.workers[i].run(dict(req, shard={"index": i, "count": n}))
            except Exception as e:  # noqa: BLE001
                results[i] = {"error": str(e), "warnings": []}
        threads = [threading.Thread(target=one, args=(i,)) for i in range(n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return merge_shards(results, req)


def merge_shards(results, req):
    for r in results:
        if r.get("error"):
            return r
    merged = results[0]
    key = "ehpPct" if req.get("sortBy") == "TotalEHP" else "dpsPct"
    ranking = [e for r in results for e in r.get("ranking") or []]
    ranking.sort(key=lambda e: (-e[key], e["name"]))
    merged["ranking"] = ranking[:req.get("limit") or 12]
    for k in ("evaluated", "noChange"):
        if k in merged:
            merged[k] = sum(r[k] for r in results)
    return merged


def read_server_file():
    try:
        with open(SERVER_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def cmd_serve(a):
    """Runs in the background, started by server_request()."""
    size = int(os.environ.get("POBAI_WORKERS") or min(4, os.cpu_count() or 1))
    pool = Pool(max(1, size))
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(16)
    sock.settimeout(30)
    me = {"port": sock.getsockname()[1], "pid": os.getpid(), "token": secrets.token_hex(16), "fingerprint": fingerprint(), "workers": size}
    tmp = "%s.%d" % (SERVER_FILE, os.getpid())
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as fh:
        json.dump(me, fh)
    os.replace(tmp, SERVER_FILE)
    state = {"busy": 0, "last": time.time()}
    guard = threading.Lock()

    def serve(conn):
        with guard:
            state["busy"] += 1
        try:
            conn.settimeout(30)
            with conn, conn.makefile("rwb") as fh:
                msg = json.loads(fh.readline())
                if not secrets.compare_digest(str(msg.get("token")), me["token"]):
                    return
                conn.settimeout(None)
                try:
                    res = pool.run(msg["request"])
                except Exception as e:  # noqa: BLE001
                    res = {"error": str(e), "warnings": []}
                fh.write(json.dumps(res).encode("utf-8") + b"\n")
        except (OSError, ValueError):
            pass
        finally:
            with guard:
                state["busy"] -= 1
                state["last"] = time.time()

    while True:
        try:
            conn, _ = sock.accept()
            threading.Thread(target=serve, args=(conn,), daemon=True).start()
        except socket.timeout:
            for w in pool.workers[1:]:
                w.stop_if_idle(EXTRA_WORKER_IDLE_SECONDS)
            current = read_server_file() or {}
            replaced = current.get("token") != me["token"]
            if not state["busy"] and (replaced or time.time() - state["last"] > SERVER_IDLE_SECONDS):
                if not replaced:
                    os.unlink(SERVER_FILE)
                return  # the workers see the end of their stdin and exit


def stop_server():
    """Stop the server named in server.json. A closed port means that the file is stale and the pid may belong to something else."""
    info = read_server_file()
    if not info:
        return False
    try:
        socket.create_connection(("127.0.0.1", info["port"]), timeout=2).close()
        os.kill(info["pid"], signal.SIGTERM)
        stopped = True
    except OSError:
        stopped = False
    try:
        os.unlink(SERVER_FILE)
    except OSError:
        pass
    return stopped


def server_request(req):
    """Result from the background server, or None when it cannot be used."""
    info = read_server_file()
    if info and info.get("fingerprint") != fingerprint():
        stop_server()
        info = None
    for attempt in range(2):
        if not info:
            info = start_server()
            if not info:
                return None
        try:
            sock = socket.create_connection(("127.0.0.1", info["port"]), timeout=5)
        except OSError:
            info = None  # stale file, for example after a reboot
            try:
                os.unlink(SERVER_FILE)
            except OSError:
                pass
            continue
        sock.settimeout(None)
        try:
            with sock, sock.makefile("rwb") as fh:
                fh.write(json.dumps({"token": info["token"], "request": req}).encode("utf-8") + b"\n")
                fh.flush()
                line = fh.readline()
        except OSError:
            line = b""
        return json.loads(line) if line else None
    return None


def start_server():
    kwargs = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW} if IS_WIN else {"start_new_session": True}
    try:
        proc = subprocess.Popen([sys.executable, os.path.join(AI_DIR, "pobai.py"), "serve"], stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kwargs)
    except OSError:
        return None
    for _ in range(100):
        info = read_server_file()
        if info:
            return info
        if proc.poll() is not None:
            return None
        time.sleep(0.05)
    return None


# ----------------------------------------------------------------------------
# Importing builds
# ----------------------------------------------------------------------------
def decode_pob_code(code):
    code = code.strip().replace("-", "+").replace("_", "/")
    code += "=" * (-len(code) % 4)
    return zlib.decompress(base64.b64decode(code)).decode("utf-8")


def fetch(url):
    reqobj = urllib.request.Request(url, headers={"User-Agent": "pobai/1.0"})
    try:
        with urllib.request.urlopen(reqobj, timeout=60) as r:
            return r.read().decode("utf-8")
    except Exception as e:  # noqa: BLE001
        raise SystemExit("pobai: could not download %s (%s). Open the link in a browser, copy the PoB code "
                         "and pass the code itself (or a file containing it) instead." % (url, e))


def resolve_build_input(src):
    """Return PoB XML text from: PoB XML file, file with a PoB code, a PoB code, or a URL (pobb.in, poe.ninja/pob, pastebin)."""
    if os.path.exists(src):
        with open(src, encoding="utf-8") as fh:
            text = fh.read()
        if text.lstrip().startswith("<"):
            return text
        if text.lstrip().startswith(("{", "[")):
            return ninja_character_xml(json.loads(text))
        return decode_pob_code(text)
    if src.startswith("http"):
        m = re.match(r"https?://pobb\.in/(?:u/[^/]+/)?([\w-]+)", src)
        if m:
            return decode_pob_code(fetch("https://pobb.in/%s/raw" % m.group(1)))
        m = re.match(r"https?://poe\.ninja/(poe2/)?pob/(?:raw/)?([\w-]+)", src)
        if m:
            return decode_pob_code(fetch("https://poe.ninja/%spob/raw/%s" % (m.group(1) or "", m.group(2))))
        m = re.match(r"https?://pastebin\.com/(?:raw/)?(\w+)", src)
        if m:
            return decode_pob_code(fetch("https://pastebin.com/raw/" + m.group(1)))
        if "poe.ninja" in src and "/character/" in src:
            raise SystemExit("pobai: poe.ninja character pages have no public raw endpoint. Open the page, copy the "
                             "PoB code from its 'Import code'/'Path of Building' button and pass that code (or save it to a file).")
        return decode_pob_code(fetch(src))
    return decode_pob_code(src)


def with_squire_items(xml, squire_items):
    """Add Squire gear (PoE API item JSON list) as the "Squire" item set linked to Summon Squire."""
    if not squire_items:
        return xml
    res = run_request({"command": "export", "buildXml": xml, "squireItems": squire_items})
    for w in res.get("warnings") or []:
        sys.stderr.write("pobai: %s\n" % w)
    if not res.get("xml"):
        raise SystemExit("pobai: could not add the Squire items: %s" % res.get("error"))
    return res["xml"]


def ninja_character_xml(data):
    """poe.ninja character JSON (api/.../character?account=..&name=..): its PoB code plus the Squire gear,
    which poe.ninja keeps outside the PoB code (key "squireItems")."""
    code = data.get("pathOfBuildingExport") if isinstance(data, dict) else None
    if not code:
        raise SystemExit("pobai: JSON input must be a poe.ninja character JSON with 'pathOfBuildingExport'")
    squire = [i.get("itemData", i) for i in data.get("squireItems") or []]
    return with_squire_items(decode_pob_code(code), squire)


def materialize_build(src):
    """Turn any build input into a path to a PoB XML file (cached by content)."""
    if src.endswith(".xml") and os.path.exists(src):
        return os.path.abspath(src)
    xml = resolve_build_input(src)
    os.makedirs(os.path.join(CACHE, "builds"), exist_ok=True)
    name = "%08x.xml" % (zlib.crc32(xml.encode("utf-8")) & 0xffffffff)
    path = os.path.join(CACHE, "builds", name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(xml)
    return path


# ----------------------------------------------------------------------------
# CLI helpers
# ----------------------------------------------------------------------------
def parse_kv(pairs):
    cfg = {}
    for p in pairs or []:
        k, _, v = p.partition("=")
        if v.lower() in ("true", "yes", "on"):
            val = True
        elif v.lower() in ("false", "no", "off", ""):
            val = False
        else:
            try:
                val = int(v)
            except ValueError:
                try:
                    val = float(v)
                except ValueError:
                    val = v
        cfg[k] = val
    return cfg


def load_json_arg(value):
    if value is None:
        return None
    if os.path.exists(value):
        with open(value, encoding="utf-8") as fh:
            return json.load(fh)
    return json.loads(value)


def base_from_args(a):
    base = load_json_arg(getattr(a, "scenario", None)) or {}
    if getattr(a, "skill", None):
        base["skill"] = {"name": a.skill, "part": a.part} if getattr(a, "part", None) else a.skill
    if getattr(a, "boss", None):
        base["boss"] = a.boss
    cfg = parse_kv(getattr(a, "config", None))
    if cfg:
        base.setdefault("config", {}).update(cfg)
    if getattr(a, "full_dps", None) is not None:
        base["fullDPS"] = [s.strip() for s in a.full_dps.split(",") if s.strip()]
    if getattr(a, "mod", None) and a.command not in ("weights",):
        base.setdefault("mods", []).extend(a.mod)
    if getattr(a, "item", None) and a.command not in ("compare",):
        base.setdefault("items", []).extend(item_entries(a.item))
    return base


def items_from_build(src, slot_filter=None):
    """Item texts equipped in another build (PoB XML/code/URL): {slot: raw text}."""
    res = run_request({"command": "list-items", "build": materialize_build(src), "raw": True})
    return {it["slot"]: it["raw"] for it in res.get("items", []) if not slot_filter or it["slot"].lower() == slot_filter.lower()}


def item_entries(specs):
    out = []
    for spec in specs or []:
        slot, _, val = spec.partition("=")
        if val.startswith("pob:"):
            # SLOT=pob:<build source>[#<slot in that build>]  -> copy an item from another build
            src, _, other_slot = val[4:].partition("#")
            found = items_from_build(src, other_slot or slot)
            if not found:
                raise SystemExit("pobai: no item in slot '%s' of %s" % (other_slot or slot, src))
            out.append({"slot": slot, "text": next(iter(found.values()))})
            continue
        if val == "":
            out.append({"slot": slot, "remove": True})
        elif os.path.exists(val):
            with open(val, encoding="utf-8") as fh:
                txt = fh.read()
            if txt.lstrip().startswith("{"):
                out.append({"slot": slot, "json": json.loads(txt)})
            else:
                out.append({"slot": slot, "text": txt})
        else:
            out.append({"slot": slot, "text": val.replace("\\n", "\n")})
    return out


def print_result(res, a):
    if getattr(a, "table", False):
        print_table(res)
    else:
        json.dump(res, sys.stdout, indent=2, ensure_ascii=False)
        sys.stdout.write("\n")
    if res.get("error"):
        sys.exit(2)


def fmt(v):
    if isinstance(v, float):
        return "%.1f" % v
    return str(v)


def print_table(res):
    if res.get("error"):
        print("ERROR:", res["error"])
    for w in res.get("warnings", []):
        print("warning:", w)
    if "stats" in res:
        for k in sorted(res["stats"]):
            if k == "minion":
                continue
            print("%-32s %s" % (k, fmt(res["stats"][k])))
        mn = res["stats"].get("minion")
        if mn:
            print("minion: %s (skill %s)" % (mn.get("name"), mn.get("mainSkill")))
            for k in sorted(mn):
                if k not in ("name", "mainSkill"):
                    print("  %-30s %s" % (k, fmt(mn[k])))
    if "variants" in res:
        b = res["baseline"]
        print("baseline: %s  CombinedDPS %s  FullDPS %s  EHP %s  Life %s  ES %s" % (
            b.get("mainSkill"), fmt(b.get("CombinedDPS")), fmt(b.get("FullDPS")), fmt(b.get("TotalEHP")), fmt(b.get("Life")), fmt(b.get("EnergyShield"))))
        for v in res["variants"]:
            s = "  ".join("%s %s" % (k, fmt(x)) for k, x in (v["summary"] or {}).items()) or "(no change)"
            pts = (" [%+d pts]" % v["passivePointsDiff"]) if v.get("passivePointsDiff") else ""
            print("%-40s %s%s" % (v["name"][:40], s, pts))
    if "candidates" in res:
        for c in res["candidates"]:
            print("%-30s %2d pts  DPS %+6.2f%%  EHP %+6.2f%%  life %+5d  es %+5d" % (c["name"][:30], c["points"], c["dpsPct"], c["ehpPct"], c["lifeDiff"], c["esDiff"]))
    if "ranking" in res:
        base = res.get("baseline") or {}
        print("baseline: " + "  ".join("%s %s" % (k, fmt(v)) for k, v in base.items()) + "  (tested %s)" % res.get("evaluated"))
        if res.get("current"):
            print("current: " + ", ".join(c if isinstance(c, str) else "%s (worth %.1f%%)" % (c["name"], c["lossPct"]) for c in res["current"]))
        if res.get("sockets"):
            print("sockets: " + ", ".join("%d %s (DPS %.1f%%, EHP %.1f%%)" % (s["index"], s["rune"], s["lossDpsPct"], s["lossEhpPct"]) for s in res["sockets"]))
        if res.get("replaces"):
            print("replaces: " + res["replaces"])
        for e in res["ranking"]:
            loss = "dpsLossPct" in e
            nums = "DPS %+7.2f%%  EHP %+7.2f%%" % ((-e["dpsLossPct"], -e["ehpLossPct"]) if loss else (e["dpsPct"], e["ehpPct"]))
            notes = [str(e[k]) for k in ("slot",) if e.get(k)]
            notes += ["%s %s" % (k, e[k]) for k in ("group", "points", "weaponSet") if e.get(k)]
            notes += ["+".join(e["emotions"])] if e.get("emotions") else []
            notes += ["Lineage"] if e.get("lineage") else []
            notes += ["NOT FULLY MODELLED"] if e.get("notModelled") else []
            print("%-44s %s  %s" % (("without " if loss else "") + e["name"][:36], nums, ", ".join(notes)))
    if "notModelled" in res:
        c, st = res["character"], res["stats"]
        print("%s / %s, level %s" % (c["class"], c["ascendancy"], c["level"]))
        for line in res["pobWarnings"]:
            print("PoB warning:", line)
        print("not in the numbers (%d lines):" % len(res["notModelled"]))
        for m in res["notModelled"]:
            print("  [%s] %s: %s" % (m["kind"], m["source"], m["line"]))
    if "url" in res:
        for w in res["weights"]:
            print("%8.3f  %s (%s)" % (w["weight"], w.get("stat") or w["id"], w["id"].split(".")[0]))
        print("%s (%s)" % (res["url"], res["status"]))
    if "groups" in res:
        for g in res["groups"]:
            print("#%-2d %s%s%s  skills: %s  gems: %s" % (g["index"], "*" if g["isMain"] else " ", "F" if g["includeInFullDPS"] else " ",
                  " [%s]" % g["slot"] if g.get("slot") else "", " | ".join(s["name"] for s in g["skills"]), ", ".join(x["name"] for x in g["gems"])))
    if "items" in res:
        for it in res["items"]:
            print("%-20s %s" % (it["slot"], it["name"]))
    if "options" in res:
        for o in res["options"]:
            print("%-40s %-6s %s%s" % (o["var"], o["type"], o.get("label") or "", (" values=" + ",".join(map(str, o["values"]))) if o.get("values") else ""))
    if "nodes" in res:
        for n in res["nodes"]:
            print("%-6s %-30s %-9s alloc=%-5s cost=%s  %s" % (n["id"], n["name"][:30], n["type"], n["allocated"], n.get("pathCost"), " / ".join(n.get("stats") or [])[:100]))


# ----------------------------------------------------------------------------
# Commands
# ----------------------------------------------------------------------------
def cmd_setup(a):
    luajit = setup(force=a.force)
    print(json.dumps({"luajit": luajit, "runDir": RUN_DIR}))


def cmd_import(a):
    xml = resolve_build_input(a.source)
    if a.squire:
        with open(a.squire, encoding="utf-8") as fh:
            squire = json.load(fh)
        if isinstance(squire, dict):
            squire = squire.get("squireItems") or squire.get("squire") or []
        xml = with_squire_items(xml, [i.get("itemData", i) for i in squire])
    if a.output:
        with open(a.output, "w", encoding="utf-8") as fh:
            fh.write(xml)
        print(json.dumps({"written": os.path.abspath(a.output), "bytes": len(xml)}))
    else:
        sys.stdout.write(xml)


def common_req(a, command):
    return {"command": command, "build": materialize_build(a.build), "base": base_from_args(a),
            "metrics": a.metric or [], "fullDpsBreakdown": getattr(a, "full_breakdown", False)}


def cmd_stats(a):
    print_result(run_request(common_req(a, "stats"), a.verbose), a)


def cmd_compare(a):
    req = common_req(a, "compare")
    variants = load_json_arg(a.variants) or []
    for m in a.mod_each or []:
        variants.append({"name": m, "mods": [m]})
    for n in a.tree_each or []:
        variants.append({"name": "tree: " + n, "treeAdd": [n]})
    for spec in a.item or []:
        variants.append({"name": "item: " + spec.split("=", 1)[0] + (" <- " + os.path.basename(spec.split("=", 1)[1]) if "=" in spec else ""), "items": item_entries([spec])})
    for g in a.gem_swap or []:
        grp, _, rest = g.partition(":")
        old, _, new = rest.partition("=")
        variants.append({"name": "gem %s: %s -> %s" % (grp, old, new), "gems": [{"group": grp, "replace": old, "with": new}]})
    for b in a.boss_each or []:
        variants.append({"name": "boss: " + b, "boss": b})
    if not variants:
        raise SystemExit("compare: give --variants file/JSON or --mod-each/--tree-each/--item/--gem-swap/--boss-each")
    req["variants"] = variants
    req["sortBy"] = a.sort_by
    req["full"] = a.full
    if a.summary:
        req["summaryKeys"] = a.summary.split(",")
    print_result(run_request(req, a.verbose), a)


def cmd_weights(a):
    req = common_req(a, "compare")
    mods = a.mod or []
    if not mods:
        for p in (a.preset or "offence,defence").split(","):
            mods += WEIGHT_PRESETS[p.strip()]
    req["variants"] = [{"name": m, "mods": [m]} for m in mods]
    req["sortBy"] = a.sort_by
    if a.summary:
        req["summaryKeys"] = a.summary.split(",")
    print_result(run_request(req, a.verbose), a)


def cmd_tree(a):
    req = common_req(a, "tree-candidates")
    req.update({"maxPoints": a.max_points, "smalls": a.smalls, "limit": a.limit, "dpsKey": a.dps_key})
    print_result(run_request(req, a.verbose), a)


def cmd_list(a):
    command = {"skills": "list-skills", "items": "list-items", "config": "list-config", "node": "find-node"}[a.what]
    req = {"command": command, "build": materialize_build(a.build), "base": base_from_args(a), "raw": a.raw,
           "filter": a.query, "query": a.query or "", "searchStats": a.search_stats, "limit": a.limit}
    print_result(run_request(req, a.verbose), a)


def cmd_audit(a):
    print_result(run_request(common_req(a, "audit"), a.verbose), a)


def cmd_rank(a):
    """supports | anoints | runes | worth"""
    req = common_req(a, a.command)
    req.update({"sortBy": "TotalEHP" if a.by == "ehp" else None, "dpsKey": "FullDPS" if a.by == "fulldps" else "CombinedDPS", "limit": a.limit})
    for key in ("group", "replace", "slot", "socket", "kind", "least"):
        if getattr(a, key, None) is not None:
            req[key] = getattr(a, key)
    if isinstance(req.get("group"), str) and req["group"].isdigit():
        req["group"] = int(req["group"])
    print_result(run_request(req, a.verbose), a)


def trade_url(query, league):
    return "https://www.pathofexile.com/trade2/search/poe2/%s?q=%s" % (
        urllib.parse.quote(league), urllib.parse.quote(json.dumps(query, separators=(",", ":"))))


def cmd_trade(a):
    req = common_req(a, "trade")
    req.update({"slot": a.slot, "maxPrice": a.max_price, "currency": a.currency, "sockets": a.sockets, "includeCorrupted": a.corrupted,
                "jewelType": a.jewel_type, "statWeights": {"CombinedDPS": a.dps_weight, "TotalEHP": a.ehp_weight}})
    res = run_request(req, a.verbose)
    query = res.pop("query", None)
    if query:
        # Guests and complex searches are limited, so keep the heaviest stats only
        weighted = query["query"]["stats"][0]["filters"]
        del weighted[a.max_stats:]
        res["weights"] = res["weights"][:a.max_stats]
        res["status"] = query["query"]["status"]["option"]
        res["url"] = trade_url(query, a.league)
        if a.raw_query:
            res["query"] = query
    print_result(res, a)


def cmd_stop(a):
    print(json.dumps({"stopped": stop_server()}))


def cmd_install_skill(a):
    """Copy ai/skill to the agent's skill folder, with the path of this copy of PoB filled in."""
    with open(os.path.join(AI_DIR, "skill", "SKILL.md"), encoding="utf-8") as fh:
        text = fh.read().replace("{{REPO}}", REPO)
    target = os.path.join(os.path.expanduser(a.dir), "pob-fork")
    os.makedirs(target, exist_ok=True)
    path = os.path.join(target, "SKILL.md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(json.dumps({"written": path}))


def cmd_bridge(a):
    """Engine folder for pob4agents (`pob2`): its own support files with this fork's calculation code on top."""
    setup(quiet=True)
    source = os.path.expanduser(a.pob2_engine)
    if not os.path.isfile(os.path.join(source, "PoE2", "HeadlessWrapper.lua")):
        raise SystemExit("bridge: %s is not a pob2 engine folder (it must contain PoE2/HeadlessWrapper.lua). "
                         "`pob2 status` shows its engineDir." % source)
    out = os.path.abspath(os.path.expanduser(a.output))
    if os.path.exists(out) and os.listdir(out) and not os.path.exists(os.path.join(out, ".pobai-bridge")):
        raise SystemExit("bridge: %s is not empty; choose a new folder" % out)
    shutil.copytree(source, out, dirs_exist_ok=True)
    engine = os.path.join(out, "PoE2")
    shutil.copytree(RUN_DIR, engine, dirs_exist_ok=True)
    for root, _, files in os.walk(engine):
        for f in files:
            if f.endswith(".lua"):
                path = os.path.join(root, f)
                with open(path, encoding="utf-8", errors="surrogateescape") as fh:
                    text = fh.read()
                if " or __EMPTY)" in text:  # pob2 does not define this global of ai/pobai.lua
                    with open(path, "w", encoding="utf-8", errors="surrogateescape") as fh:
                        fh.write(text.replace(" or __EMPTY)", " or {})"))
    with open(os.path.join(out, ".pobai-bridge"), "w", encoding="utf-8") as fh:
        fh.write("generated by pobai.py bridge\n")
    print(json.dumps({"engineDir": out, "env": {"POB2_ENGINE_DIR": out, "POB2_RUNTIME_DIR": out + "-runtime", "POB2_OFFLINE": "1"}}, indent=2))


def cmd_run(a):
    req = load_json_arg(a.request)
    if "build" in req:
        req["build"] = materialize_build(req["build"])
    print_result(run_request(req, a.verbose), a)


def add_common(p, with_build=True):
    if with_build:
        p.add_argument("build", help="PoB XML file, file with a PoB code, a PoB code, or a pobb.in / poe.ninja pob / pastebin URL")
    p.add_argument("--skill", help="main skill name (as in list skills)")
    p.add_argument("--part", type=int, help="skill part index")
    p.add_argument("--boss", help="none | boss | pinnacle | uber")
    p.add_argument("--config", "-c", action="append", metavar="KEY=VALUE", help="PoB config option (see `list config`); repeatable")
    p.add_argument("--full-dps", metavar="SKILL,SKILL", help="skills counted in Full DPS (and as Impale extractors); '' clears all")
    p.add_argument("--mod", "-m", action="append", metavar="TEXT", help="extra modifier line applied to the build (Custom modifiers)")
    p.add_argument("--scenario", metavar="JSON|FILE", help="base scenario object (same keys as a variant)")
    p.add_argument("--metric", action="append", help="extra PoB output key to report")
    p.add_argument("--table", action="store_true", help="human readable output instead of JSON")
    p.add_argument("--verbose", action="store_true")


def main():
    ap = argparse.ArgumentParser(prog="pobai", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("setup", help="prepare the LuaJIT runtime (run once; automatic otherwise)")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_setup)

    p = sub.add_parser("import", help="decode a PoB code / URL into PoB XML")
    p.add_argument("source")
    p.add_argument("-o", "--output")
    p.add_argument("--squire", help="JSON file with the Squire's gear (PoE API items, or poe.ninja character JSON with squireItems)")
    p.set_defaults(func=cmd_import)

    p = sub.add_parser("stats", help="offence + defence numbers for a build")
    add_common(p)
    p.add_argument("--item", action="append", metavar="SLOT=FILE|TEXT", help="equip item (game text or PoE API JSON); SLOT= removes")
    p.add_argument("--full-breakdown", action="store_true", help="list every Full DPS skill")
    p.set_defaults(func=cmd_stats)

    p = sub.add_parser("compare", help="baseline vs variants, with deltas")
    add_common(p)
    p.add_argument("--variants", metavar="JSON|FILE", help="list of variant objects (see AI_GUIDE.md)")
    p.add_argument("--mod-each", action="append", metavar="TEXT", help="one variant per modifier line")
    p.add_argument("--tree-each", action="append", metavar="NODE", help="one variant per passive (name or id), path included")
    p.add_argument("--item", action="append", metavar="SLOT=FILE|TEXT", help="one variant per item swap")
    p.add_argument("--gem-swap", action="append", metavar="GROUP:OLD=NEW", help="one variant per gem swap")
    p.add_argument("--boss-each", action="append", metavar="PRESET", help="one variant per boss preset")
    p.add_argument("--sort-by", default=None, help="sort variants by % change of this key (e.g. CombinedDPS, TotalEHP)")
    p.add_argument("--summary", help="comma list of keys for the summary column")
    p.add_argument("--full", action="store_true", help="include full stats for each variant")
    p.set_defaults(func=cmd_compare)

    p = sub.add_parser("weights", help="value of single stat lines (stat weights)")
    add_common(p)
    p.add_argument("--preset", help="offence,defence (default both) when no --mod is given")
    p.add_argument("--sort-by", default="CombinedDPS")
    p.add_argument("--summary", help="comma list of keys for the summary column")
    p.set_defaults(func=cmd_weights)

    p = sub.add_parser("tree", help="rank reachable passives by gain per point")
    add_common(p)
    p.add_argument("--max-points", type=int, default=6)
    p.add_argument("--smalls", action="store_true", help="also small passives")
    p.add_argument("--limit", type=int, default=25)
    p.add_argument("--dps-key", default="CombinedDPS")
    p.set_defaults(func=cmd_tree)

    p = sub.add_parser("audit", help="start here: numbers, skills, PoB warnings and every mod line PoB does not calculate")
    add_common(p)
    p.set_defaults(func=cmd_audit)

    def add_rank(name, text, limit=12):
        q = sub.add_parser(name, help=text)
        add_common(q)
        q.add_argument("--by", choices=["dps", "fulldps", "ehp"], default="dps", help="sort by CombinedDPS (default), FullDPS or TotalEHP")
        q.add_argument("--limit", type=int, default=limit)
        q.set_defaults(func=cmd_rank)
        return q

    p = add_rank("supports", "rank every compatible support gem for a skill")
    p.add_argument("--group", help="skill group (name or index); default: the main skill's group")
    p.add_argument("--replace", metavar="GEM", help="support to swap out; default: a free socket, else the weakest support")
    add_rank("anoints", "rank every amulet anoint against the current one", 10)
    p = add_rank("runes", "rank every rune for one socket of an item")
    p.add_argument("--slot", required=True)
    p.add_argument("--socket", type=int, help="socket number; default: the one whose rune is worth the least")
    p = add_rank("worth", "what the build loses without each item, passive or gem", 20)
    p.add_argument("--kind", choices=["items", "passives", "gems"], default="items")
    p.add_argument("--least", action="store_true", help="show the least valuable first (points and slots to free up)")

    p = sub.add_parser("trade", help="weighted trade search link for a slot (Instant Buyout)")
    add_common(p)
    p.add_argument("--slot", required=True)
    p.add_argument("--max-price", type=float)
    p.add_argument("--currency", default="exalted", choices=["exalted", "divine", "chaos"])
    p.add_argument("--league", default=DEFAULT_LEAGUE)
    p.add_argument("--dps-weight", type=float, default=1.0)
    p.add_argument("--ehp-weight", type=float, default=0.5)
    p.add_argument("--max-stats", type=int, default=20, help="keep only the heaviest N stats")
    p.add_argument("--sockets", type=int, help="minimum rune sockets")
    p.add_argument("--corrupted", action="store_true", help="also weigh corruption implicits")
    p.add_argument("--jewel-type", choices=["Base", "Radius"], default="Base")
    p.add_argument("--raw-query", action="store_true", help="also print the query JSON")
    p.set_defaults(func=cmd_trade)

    p = sub.add_parser("serve", help="background server (started automatically)")
    p.set_defaults(func=cmd_serve)
    p = sub.add_parser("stop", help="stop the background server")
    p.set_defaults(func=cmd_stop)

    p = sub.add_parser("install-skill", help="install the agent skill that explains this CLI")
    p.add_argument("--dir", default="~/.claude/skills", help="skill folder (default ~/.claude/skills; other agents: ~/.agents/skills)")
    p.set_defaults(func=cmd_install_skill)

    p = sub.add_parser("bridge", help="make pob4agents (pob2) calculate with this fork's engine")
    p.add_argument("pob2_engine", help="engine folder of an installed pob2 (engineDir in `pob2 status`)")
    p.add_argument("-o", "--output", required=True, help="new engine folder to create")
    p.set_defaults(func=cmd_bridge)

    p = sub.add_parser("list", help="list skills | items | config | node <query>")
    p.add_argument("what", choices=["skills", "items", "config", "node"])
    add_common(p)
    p.add_argument("query", nargs="?", help="filter text (config) or node name (node)")
    p.add_argument("--raw", action="store_true", help="items: include full item text")
    p.add_argument("--search-stats", action="store_true", help="node: also search node stat text")
    p.add_argument("--limit", type=int, default=30)
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("run", help="run a raw request JSON (full control)")
    p.add_argument("request", help="request JSON or file")
    p.add_argument("--table", action="store_true")
    p.add_argument("--verbose", action="store_true")
    p.set_defaults(func=cmd_run)

    a = ap.parse_args()
    a.func(a)


if __name__ == "__main__":
    main()
