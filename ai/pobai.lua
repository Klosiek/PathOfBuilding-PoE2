-- pobai.lua: headless, JSON-in/JSON-out driver for Path of Building (PoE2).
-- Run from the (transpiled) src directory:  luajit /path/to/ai/pobai.lua request.json
-- Normally started by ai/pobai.py, which prepares the runtime and the request.
-- Prints one JSON object after the line "@@POBAI_JSON@@".
-- With --server it reads one request file path per line on stdin and prints the marker line, one line of JSON
-- and "@@POBAI_END@@" for each, so PoB's data is loaded only once.

__EMPTY = __EMPTY or {}
local serverMode = arg and arg[1] == "--server"
local reqPath = not serverMode and (arg and arg[1] or os.getenv("POBAI_REQ"))
local aiDir = arg and arg[0] and arg[0]:match("^(.*[/\\])") or ""
local dkjson = require("dkjson")

local function readFile(path)
	local f, err = io.open(path, "rb")
	if not f then error("cannot open " .. tostring(path) .. ": " .. tostring(err)) end
	local s = f:read("*a"); f:close()
	return s
end

local req = { }
if reqPath then
	req = dkjson.decode(readFile(reqPath))
	if type(req) ~= "table" then error("request is not a JSON object") end
end

-- Silence PoB console noise unless asked for
local realPrint = print
if not req.verbose then
	print = function() end
	ConPrintf = function() end
end

dofile("HeadlessWrapper.lua")
if not ConPrintf then ConPrintf = function() end end

local function recalc()
	build.buildFlag = true
	runCallback("OnFrame")
end

local warnings = { }
local function warn(msg) warnings[#warnings + 1] = msg end

local function lower(s) return tostring(s or ""):lower() end

------------------------------------------------------------------------------
-- Build loading
------------------------------------------------------------------------------
local baseXML

local loadedKey, loadedWarnings -- see runScenario

local function loadBase()
	loadedKey = nil
	if req.characterJson then
		-- Official PoE API character JSON (items + passives); no config or main skill
		loadBuildFromJSON(readFile(req.characterJson))
	else
		if not baseXML then error("request needs 'build' (path to PoB XML) or 'buildXml'") end
		loadBuildFromXML(baseXML, "pobai")
	end
	if req.squireItems then
		-- Squire (Knight) gear: PoE API item JSON, e.g. poe.ninja "squireItems" or the API "squire" list
		local itemsTab = build.itemsTab
		local squireSet
		for _, id in ipairs(itemsTab.itemSetOrderList) do
			local set = itemsTab.itemSets[id]
			if set ~= itemsTab.activeItemSet and set.title == "Squire" then squireSet = set end
		end
		squireSet = squireSet or itemsTab:NewItemSet(nil, "Squire")
		squireSet.weaponSet = 1
		for _, itemData in ipairs(req.squireItems) do
			build.importTab:ImportItem(itemData, nil, squireSet)
		end
		local linked = false
		for _, group in ipairs(build.skillsTab.socketGroupList) do
			local gem = group.gemList[1]
			if gem and gem.skillId == "SquireCompanionPlayer" then
				gem.skillMinionItemSet = squireSet.id
				gem.skillMinionItemSetCalcs = squireSet.id
				linked = true
			end
		end
		if not linked then warn("squireItems given but the build has no Summon Squire gem") end
	end
	recalc()
end

------------------------------------------------------------------------------
-- Skills
------------------------------------------------------------------------------
local function skillName(s)
	return s.activeEffect.grantedEffect.name
end

local function groupLabel(group)
	if group.label and group.label ~= "" then return group.label end
	local names = { }
	for _, gem in ipairs(group.gemList or { }) do names[#names + 1] = gem.nameSpec end
	return table.concat(names, ", ")
end

-- spec: "Name", {name=..., group=n, part=n}
local function selectMainSkill(spec)
	if not spec then return true end
	if type(spec) == "string" then spec = { name = spec } end
	for i, group in ipairs(build.skillsTab.socketGroupList) do
		if not spec.group or spec.group == i then
			for j, s in ipairs(group.displaySkillList or { }) do
				if not spec.name or lower(skillName(s)) == lower(spec.name) then
					build.mainSocketGroup = i
					group.mainActiveSkill = j
					if spec.part then
						s.activeEffect.srcInstance.skillPart = spec.part
						s.activeEffect.srcInstance.skillPartCalcs = spec.part
					end
					return true
				end
			end
		end
	end
	warn("main skill not found: " .. dkjson.encode(spec))
	return false
end

-- names: list of skill names (exact, case-insensitive) whose groups count for Full DPS; "*" keeps the build's own ticks
local function setFullDPS(names)
	if names == nil or names == "*" then return end
	local want = { }
	for _, n in ipairs(names) do want[lower(n)] = true end
	local found = { }
	for _, group in ipairs(build.skillsTab.socketGroupList) do
		group.includeInFullDPS = false
		for _, s in ipairs(group.displaySkillList or { }) do
			if want[lower(skillName(s))] then
				group.includeInFullDPS = true
				found[lower(skillName(s))] = true
			end
		end
	end
	for n in pairs(want) do
		if not found[n] then warn("fullDPS skill not found: " .. n) end
	end
end

------------------------------------------------------------------------------
-- Config / boss presets / custom mods
------------------------------------------------------------------------------
local bossPresets = {
	none = { enemyIsBoss = "None" },
	boss = { enemyIsBoss = "Boss" },
	pinnacle = { enemyIsBoss = "Pinnacle" },
	uber = { enemyIsBoss = "Uber" },
}

local function configVar(var)
	for _, v in ipairs(require("Modules.ConfigOptions")) do
		if v.var == var then return v end
	end
end

local function applyConfig(cfg)
	if not cfg then return end
	local input = build.configTab.input
	for k, v in pairs(cfg) do
		if not configVar(k) then warn("unknown config key: " .. k .. " (see list-config)") end
		if v == false or v == "" then
			input[k] = nil
		else
			input[k] = v
		end
	end
end

local function applyBoss(boss)
	if not boss then return end
	if type(boss) == "string" then
		local preset = bossPresets[lower(boss)]
		if not preset then warn("unknown boss preset: " .. boss .. " (none|boss|pinnacle|uber)") return end
		applyConfig(preset)
	else
		applyConfig(boss)
	end
end

local function addCustomMods(lines, title)
	if not lines or #lines == 0 then return end
	local text = table.concat(lines, "\n")
	local set = build.configTab.configSets and build.configTab.configSets[build.configTab.activeConfigSetId]
	if set and set.customModsList then
		table.insert(set.customModsList, { title = title or "pobai", enabled = true, text = text })
	else
		local cur = build.configTab.input.customMods
		build.configTab.input.customMods = (cur and cur ~= "" and (cur .. "\n") or "") .. text
	end
	for _, line in ipairs(lines) do
		local mods, extra = modLib.parseMod(line)
		if not mods or extra then warn("mod not understood by PoB: '" .. line .. "'" .. (extra and (" (unparsed: " .. tostring(extra) .. ")") or "")) end
	end
end

------------------------------------------------------------------------------
-- Items
------------------------------------------------------------------------------
local function findSlot(name)
	local slots = build.itemsTab.slots
	if slots[name] then return slots[name] end
	for sName, slot in pairs(slots) do
		if lower(sName) == lower(name) then return slot end
	end
end

-- entry: {slot=..., text=raw item text} | {slot=..., json=PoE API item} | {slot=..., remove=true}
local function applyItem(entry)
	local slot = entry.slot and findSlot(entry.slot)
	if entry.remove then
		if slot then slot:SetSelItemId(0) else warn("slot not found: " .. tostring(entry.slot)) end
		return
	end
	if entry.json then
		build.importTab:ImportItem(entry.json, entry.slot)
		return
	end
	local text = entry.text or (entry.file and readFile(entry.file))
	if not text then warn("item entry needs text, file, json or remove") return end
	text = text:gsub("\r\n", "\n"):gsub("^%s+", "")
	local item = new("Item"):Item(text)
	if not item.base then warn("item base not recognised for slot " .. tostring(entry.slot)) return end
	item:NormaliseQuality()
	build.itemsTab:AddItem(item, true)
	if not slot then
		-- auto equip into first fitting slot
		for _, s in ipairs(build.itemsTab.orderedSlots) do
			if not s.nodeId and build.itemsTab:IsItemValidForSlot(item, s.slotName) then slot = s break end
		end
	end
	if not slot then warn("no slot for item " .. tostring(item.name)) return end
	if not build.itemsTab:IsItemValidForSlot(item, slot.slotName) then warn("item " .. tostring(item.name) .. " may not be valid for slot " .. slot.slotName) end
	slot:SetSelItemId(item.id)
	build.itemsTab:PopulateSlots()
end

------------------------------------------------------------------------------
-- Passive tree
------------------------------------------------------------------------------
local function findNode(ref)
	local spec = build.spec
	if type(ref) == "number" or tostring(ref):match("^%d+$") then
		return spec.nodes[tonumber(ref)]
	end
	local best
	for _, node in pairs(spec.nodes) do
		if lower(node.dn) == lower(ref) then
			-- prefer the closest unallocated copy (many small nodes share names)
			if not best or (node.alloc and not best.alloc) or ((node.pathDist or 999) < (best.pathDist or 999) and not best.alloc) then best = node end
		end
	end
	return best
end

local function countAllocated()
	local n = 0
	for _, node in pairs(build.spec.allocNodes) do
		if node.type ~= "ClassStart" and node.type ~= "AscendClassStart" and not node.ascendancyName then n = n + 1 end
	end
	return n
end

local function applyTree(add, remove)
	local spec = build.spec
	for _, ref in ipairs(remove or { }) do
		local node = findNode(ref)
		if not node then warn("node not found: " .. tostring(ref))
		elseif node.alloc then spec:DeallocNode(node) end
	end
	for _, ref in ipairs(add or { }) do
		spec:BuildAllDependsAndPaths()
		local node = findNode(ref)
		if not node then warn("node not found: " .. tostring(ref))
		elseif not node.alloc then
			if not node.path then warn("node not reachable: " .. tostring(ref)) else spec:AllocNode(node) end
		end
	end
	spec:BuildAllDependsAndPaths()
	build.buildFlag = true
end

------------------------------------------------------------------------------
-- Gems
------------------------------------------------------------------------------
local function findGemData(name)
	for id, gd in pairs(build.data.gems) do
		if lower(gd.name) == lower(name) then return id, gd end
	end
end

local function findGroup(ref)
	local list = build.skillsTab.socketGroupList
	if type(ref) == "number" then return list[ref] end
	for _, group in ipairs(list) do
		if lower(group.label) == lower(ref) then return group end
		for _, s in ipairs(group.displaySkillList or { }) do
			if lower(skillName(s)) == lower(ref) then return group end
		end
		for _, gem in ipairs(group.gemList or { }) do
			if lower(gem.nameSpec) == lower(ref) then return group end
		end
	end
end

local function setGem(gem, gemId, gd, level, quality)
	gem.gemId = gemId
	gem.skillId = gd.grantedEffectId
	gem.gemData = gd
	gem.nameSpec = gd.name
	gem.level = level or gd.naturalMaxLevel or 20
	gem.quality = quality or 0
	gem.enabled = true
end

-- entry: {group=name|index, replace="Old", with="New", level=, quality=} | {group=, add="New"} | {group=, remove="Old"}
local function applyGem(entry)
	local group = findGroup(entry.group)
	if not group then warn("skill group not found: " .. tostring(entry.group)) return end
	if entry.replace or entry.remove then
		local target = entry.replace or entry.remove
		local idx
		for k, gem in ipairs(group.gemList) do
			if lower(gem.nameSpec) == lower(target) then idx = k end
		end
		if not idx then warn("gem not in group: " .. target) return end
		if entry.remove then
			table.remove(group.gemList, idx)
		else
			local gemId, gd = findGemData(entry.with)
			if not gd then warn("unknown gem: " .. tostring(entry.with)) return end
			setGem(group.gemList[idx], gemId, gd, entry.level, entry.quality)
		end
	elseif entry.add then
		local gemId, gd = findGemData(entry.add)
		if not gd then warn("unknown gem: " .. tostring(entry.add)) return end
		local gem = { }
		setGem(gem, gemId, gd, entry.level, entry.quality)
		table.insert(group.gemList, gem)
	elseif entry.level or entry.quality then
		for _, gem in ipairs(group.gemList) do
			if not entry.gem or lower(gem.nameSpec) == lower(entry.gem) then
				gem.level = entry.level or gem.level
				gem.quality = entry.quality or gem.quality
			end
		end
	end
	build.skillsTab:ProcessSocketGroup(group)
	build.buildFlag = true
end

------------------------------------------------------------------------------
-- Metrics
------------------------------------------------------------------------------
local defaultMetrics = {
	-- offence (main skill)
	"TotalDPS", "CombinedDPS", "FullDPS", "AverageHit", "Speed", "HitChance", "CritChance", "CritMultiplier",
	"ImpaleDPS", "ImpaleDPSUncapped", "ImpalesPerSecond", "ImpaleExtractionPool", "PoisonDPS", "BleedDPS", "IgniteDPS", "TotalDot",
	-- pools
	"Life", "LifeUnreserved", "EnergyShield", "Mana", "ManaUnreserved", "Spirit", "Ward",
	-- defence
	"TotalEHP", "PhysicalMaximumHitTaken", "FireMaximumHitTaken", "ColdMaximumHitTaken", "LightningMaximumHitTaken", "ChaosMaximumHitTaken",
	"SecondMinimalMaximumHitTaken", "Armour", "Evasion", "EvadeChance", "BlockChance", "SpellBlockChance", "PhysicalDamageReduction",
	"FireResist", "ColdResist", "LightningResist", "ChaosResist", "FireResistOverCap", "ColdResistOverCap", "LightningResistOverCap", "ChaosResistOverCap",
	"NetLifeRegen", "LifeRegenRecovery", "LifeLeechGainRate", "EffectiveMovementSpeedMod",
	"Str", "Dex", "Int",
}

local function collect(extra)
	local out = build.calcsTab.mainOutput or { }
	local m = { }
	local keys = { }
	for _, k in ipairs(defaultMetrics) do keys[#keys + 1] = k end
	for _, k in ipairs(extra or { }) do keys[#keys + 1] = k end
	for _, k in ipairs(keys) do
		local v = out[k]
		if type(v) == "number" then
			if v ~= v then v = nil elseif v == math.huge then v = "inf" elseif v == -math.huge then v = "-inf" end
		elseif type(v) ~= "string" and type(v) ~= "boolean" then
			v = nil
		end
		m[k] = v
	end
	local ms = build.calcsTab.mainEnv and build.calcsTab.mainEnv.player.mainSkill
	m.mainSkill = ms and skillName(ms) or nil
	-- Minion of the main skill (e.g. the Knight's Squire): its own numbers, not the player's
	local minion = build.calcsTab.mainEnv and build.calcsTab.mainEnv.minion
	if minion and minion.output then
		local mo = { }
		for _, k in ipairs({ "TotalDPS", "AverageHit", "Speed", "HitChance", "CritChance", "Life", "EnergyShield", "Armour", "Evasion", "TotalEHP", "Str", "Dex", "Int" }) do
			local v = minion.output[k]
			if type(v) == "number" and v == v and v ~= math.huge and v ~= -math.huge then mo[k] = v end
		end
		mo.name = minion.minionData and minion.minionData.name or nil
		mo.mainSkill = minion.mainSkill and minion.mainSkill.activeEffect.grantedEffect.name or nil
		m.minion = mo
	end
	m.passivePoints = countAllocated()
	if req.fullDpsBreakdown and out.SkillDPS then
		m.fullDpsSkills = { }
		for _, sk in ipairs(out.SkillDPS) do
			local dps = sk.dps
			if dps ~= dps or dps == math.huge then dps = tostring(dps) end
			m.fullDpsSkills[#m.fullDpsSkills + 1] = { name = sk.name, dps = dps, count = sk.count, part = sk.skillPart }
		end
	end
	return m
end

local function delta(base, cur)
	local d = setmetatable({ }, { __jsontype = "object" })
	for k, v in pairs(cur) do
		local b = base[k]
		if type(v) == "number" and type(b) == "number" and v ~= b then
			d[k] = { base = b, value = v, diff = v - b, pct = b ~= 0 and (v / b - 1) * 100 or nil }
		end
	end
	return d
end

------------------------------------------------------------------------------
-- Scenario application
------------------------------------------------------------------------------
local function applyScenario(sc)
	if not sc or next(sc) == nil then return end
	applyBoss(sc.boss)
	applyConfig(sc.config)
	if sc.items then for _, e in ipairs(sc.items) do applyItem(e) end end
	if sc.treeAdd or sc.treeRemove then applyTree(sc.treeAdd, sc.treeRemove) end
	if sc.gems then for _, e in ipairs(sc.gems) do applyGem(e) end end
	if sc.fullDPS then setFullDPS(sc.fullDPS) end
	if sc.skill then selectMainSkill(sc.skill) end
	addCustomMods(sc.mods, sc.name)
	build.configTab:BuildModList()
	recalc()
end

-- The server keeps the last build with its base scenario loaded, so repeated questions about it need no reload
local function runScenario(variant)
	local key = not variant and serverMode and not req.characterJson and dkjson.encode({ baseXML, req.base or false, req.squireItems or false })
	if key and key == loadedKey then
		for _, w in ipairs(loadedWarnings) do warn(w) end
		return collect(req.metrics)
	end
	loadBase()
	applyScenario(req.base)
	if variant then applyScenario(variant) end
	-- re-select the main skill last: item/gem changes rebuild the skill list
	local skill = (variant and variant.skill) or (req.base and req.base.skill)
	if skill then selectMainSkill(skill) recalc() end
	if key then loadedKey, loadedWarnings = key, { unpack(warnings) } end
	return collect(req.metrics)
end

------------------------------------------------------------------------------
-- Commands
------------------------------------------------------------------------------
local advisor = dofile(aiDir .. "pobai_advisor.lua")({
	lower = lower, warn = warn, skillName = skillName, runScenario = runScenario,
	findGroup = findGroup, findSlot = findSlot, setGem = setGem,
})

local function execute(cmd, result)
	if cmd == "stats" then
		result.stats = runScenario(nil)

	elseif cmd == "export" then
		-- the build after the base scenario, as PoB XML (e.g. a poe.ninja build with its Squire gear added)
		runScenario(nil)
		result.xml = build:SaveDB("pobai")

	elseif cmd == "compare" then
		local base = runScenario(nil)
		result.baseline = base
		result.variants = { }
		for i, v in ipairs(req.variants or { }) do
			local cur = runScenario(v)
			local d = delta(base, cur)
			local summary = setmetatable({ }, { __jsontype = "object" })
			for _, k in ipairs(req.summaryKeys or { "CombinedDPS", "FullDPS", "TotalEHP", "Life", "EnergyShield", "SecondMinimalMaximumHitTaken" }) do
				if d[k] then summary[k] = d[k].pct and string.format("%+.2f%%", d[k].pct) or d[k].diff end
			end
			result.variants[i] = { name = v.name or ("variant " .. i), stats = req.full and cur or nil, delta = d, summary = summary, passivePointsDiff = cur.passivePoints - base.passivePoints }
		end
		if req.sortBy then
			table.sort(result.variants, function(a, b)
				local da = a.delta[req.sortBy] and a.delta[req.sortBy].pct or 0
				local db = b.delta[req.sortBy] and b.delta[req.sortBy].pct or 0
				return da > db
			end)
		end

	elseif cmd == "list-skills" then
		loadBase()
		applyScenario(req.base)
		result.groups = { }
		for i, group in ipairs(build.skillsTab.socketGroupList) do
			local skills, gems = { }, { }
			for j, s in ipairs(group.displaySkillList or { }) do
				local parts
				if s.activeEffect.grantedEffect.parts then
					parts = { }
					for p, part in ipairs(s.activeEffect.grantedEffect.parts) do parts[p] = part.name end
				end
				skills[j] = { name = skillName(s), parts = parts }
			end
			for k, gem in ipairs(group.gemList or { }) do
				gems[k] = { name = gem.nameSpec, level = gem.level, quality = gem.quality, enabled = gem.enabled ~= false }
			end
			result.groups[i] = { index = i, label = groupLabel(group), slot = group.slot, enabled = group.enabled, includeInFullDPS = group.includeInFullDPS or false, isMain = (build.mainSocketGroup == i), skills = skills, gems = gems }
		end

	elseif cmd == "list-items" then
		loadBase()
		applyScenario(req.base)
		result.items = { }
		for name, slot in pairs(build.itemsTab.slots) do
			local item = slot.selItemId ~= 0 and build.itemsTab.items[slot.selItemId]
			if item then
				result.items[#result.items + 1] = { slot = name, name = item.name, rarity = item.rarity, base = item.baseName, raw = req.raw and item:BuildRaw() or nil }
			end
		end
		table.sort(result.items, function(a, b) return a.slot < b.slot end)

	elseif cmd == "list-config" then
		loadBase()
		result.options = { }
		local input = build.configTab.input
		for _, v in ipairs(require("Modules.ConfigOptions")) do
			if v.var then
				local opt = { var = v.var, type = v.type, label = v.label and StripEscapes(v.label) or nil, value = input[v.var] }
				if v.list then
					opt.values = { }
					for _, e in ipairs(v.list) do opt.values[#opt.values + 1] = e.val end
				end
				if not req.filter or lower(opt.var):find(lower(req.filter), 1, true) or lower(opt.label):find(lower(req.filter), 1, true) then
					result.options[#result.options + 1] = opt
				end
			end
		end
		result.bossPresets = { "none", "boss", "pinnacle", "uber" }

	elseif cmd == "find-node" then
		loadBase()
		result.nodes = { }
		local q = lower(req.query)
		for id, node in pairs(build.spec.nodes) do
			local text = table.concat(node.sd or { }, " / ")
			if lower(node.dn):find(q, 1, true) or (req.searchStats and lower(text):find(q, 1, true)) then
				result.nodes[#result.nodes + 1] = { id = id, name = node.dn, type = node.type, allocated = node.alloc or false, pathCost = node.alloc and 0 or (node.pathDist ~= 1000 and node.pathDist or nil), ascendancy = node.ascendancyName, stats = node.sd }
			end
		end
		table.sort(result.nodes, function(a, b) return (a.pathCost or 999) < (b.pathCost or 999) end)
		while #result.nodes > (req.limit or 30) do table.remove(result.nodes) end

	elseif cmd == "tree-candidates" then
		-- rank every reachable notable/keystone (or small node with smalls=true) by gain per point
		local base = runScenario(nil)
		result.baseline = { CombinedDPS = base.CombinedDPS, FullDPS = base.FullDPS, TotalEHP = base.TotalEHP, Life = base.Life, EnergyShield = base.EnergyShield }
		local calc = build.calcsTab:GetMiscCalculator()
		local b = calc({ })
		local cands = { }
		for id, node in pairs(build.spec.nodes) do
			if not node.alloc and node.path and node.pathDist and node.pathDist <= (req.maxPoints or 6) and not node.ascendancyName
				and (node.type == "Notable" or node.type == "Keystone" or req.smalls) then
				local add = { }
				for _, n in ipairs(node.path) do add[n] = true end
				local o = calc({ addNodes = add })
				local function pct(k) return (b[k] and b[k] ~= 0 and o[k]) and (o[k] / b[k] - 1) * 100 or 0 end
				cands[#cands + 1] = { id = id, name = node.dn, points = #node.path, dpsPct = pct(req.dpsKey or "CombinedDPS"), ehpPct = pct("TotalEHP"), lifeDiff = (o.Life or 0) - (b.Life or 0), esDiff = (o.EnergyShield or 0) - (b.EnergyShield or 0), stats = node.sd }
			end
		end
		table.sort(cands, function(x, y) return x.dpsPct / x.points > y.dpsPct / y.points end)
		while #cands > (req.limit or 25) do table.remove(cands) end
		result.candidates = cands

	elseif advisor[cmd] then
		advisor[cmd](req, result)

	else
		error("unknown command " .. tostring(cmd))
	end
end

local function handle(request)
	req = request
	for i = #warnings, 1, -1 do warnings[i] = nil end
	local result = { command = req.command or "stats" }
	local ok, err = pcall(function()
		baseXML = req.buildXml or (req.build and readFile(req.build)) or nil
		execute(result.command, result)
	end)
	if not ok then
		result.error = tostring(err)
		loadedKey = nil
	end
	result.warnings = warnings
	return result
end

if serverMode then
	io.stdout:write("@@POBAI_READY@@\n")
	io.stdout:flush()
	for path in io.stdin:lines() do
		local ok, request = pcall(function() return dkjson.decode(readFile(path)) end)
		local result = ok and type(request) == "table" and handle(request) or { error = "request is not a JSON object", warnings = { } }
		io.stdout:write("@@POBAI_JSON@@\n", dkjson.encode(result), "\n@@POBAI_END@@\n")
		io.stdout:flush()
		collectgarbage() -- after the answer, so it costs the caller nothing
	end
	return
end

local result = handle(req)
print = realPrint
io.stdout:write("@@POBAI_JSON@@\n")
io.stdout:write(dkjson.encode(result, { indent = req.pretty ~= false }))
io.stdout:write("\n")
