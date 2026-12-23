-- pobai_advisor.lua: audit and ranking commands for ai/pobai.lua.
-- Returns function(ctx) -> { [command name] = function(req, result) }.
-- Rankings use PoB's in-memory calculator, then the best entries are re-checked on the exact path ("verified").

return function(ctx)
	local commands = { }
	local lower, warn, skillName = ctx.lower, ctx.warn, ctx.skillName

	local function calculator()
		local calc = build.calcsTab:GetMiscCalculator()
		return calc
	end

	local function pct(new, old)
		if type(new) ~= "number" or type(old) ~= "number" or old == 0 or new ~= new or math.abs(new) == math.huge then return 0 end
		return (new / old - 1) * 100
	end

	-- DPS of the player or, when the main skill is a minion skill, of its minion
	local function dpsOf(out, key)
		local v = out[key] or 0
		if key == "CombinedDPS" and v == 0 and out.Minion then v = out.Minion.CombinedDPS or 0 end
		return v
	end

	local function gain(out, base, key)
		return { dpsPct = pct(dpsOf(out, key), dpsOf(base, key)), ehpPct = pct(out.TotalEHP, base.TotalEHP) }
	end

	local function lineSupported(modLine)
		return not modLine.extra and modLine.modList and #modLine.modList > 0
	end

	-- Mod lines of a passive that PoB cannot (fully) read
	local function nodeUnsupported(node)
		local lines = { }
		for i, line in ipairs(node.sd or { }) do
			local mod = node.mods and node.mods[i]
			if line ~= " " and mod and (mod.extra or not mod.list) then lines[#lines + 1] = StripEscapes(line) end
		end
		return lines
	end

	local function itemUnsupported(item)
		local lines = { }
		for _, key in ipairs({ "enchantModLines", "runeModLines", "implicitModLines", "explicitModLines", "buffModLines" }) do
			for _, modLine in ipairs(item[key] or { }) do
				local shown = not item.CheckModLineVariant or item:CheckModLineVariant(modLine)
				if shown and modLine.line and modLine.line ~= "" and not lineSupported(modLine) then
					lines[#lines + 1] = StripEscapes(modLine.line)
				end
			end
		end
		return lines
	end

	local function topOf(list, key, limit, ascending)
		table.sort(list, function(a, b)
			if a[key] ~= b[key] then
				if ascending then return a[key] < b[key] end
				return a[key] > b[key]
			end
			return tostring(a.name) < tostring(b.name)
		end)
		while #list > limit do table.remove(list) end
		return list
	end

	-- The slow rankings can be split over several processes: shard i of n takes every n-th candidate.
	-- `ids` is sorted so that all processes see the same order.
	local function shardOf(req, ids)
		if not req.shard then return ids end
		local mine = { }
		for i, id in ipairs(ids) do
			if (i - 1) % req.shard.count == req.shard.index then mine[#mine + 1] = id end
		end
		return mine
	end

	local function sortKey(req)
		return req.sortBy == "TotalEHP" and "ehpPct" or "dpsPct"
	end

	------------------------------------------------------------------------------
	-- audit: what the build is, and what PoB leaves out of its numbers
	------------------------------------------------------------------------------
	commands["audit"] = function(req, result)
		result.stats = ctx.runScenario(nil)
		local spec = build.spec
		result.character = { class = spec.curClassName, ascendancy = spec.curAscendClassName, level = build.characterLevel }
		local notModelled = { }
		local function add(where, kind, lines)
			for _, line in ipairs(lines) do notModelled[#notModelled + 1] = { source = where, kind = kind, line = line } end
		end
		for _, slot in ipairs(build.itemsTab.orderedSlots) do
			local item = build.itemsTab.items[slot.selItemId]
			local socketNode = slot.nodeId and spec.nodes[slot.nodeId]
			if item and (not slot.nodeId or (socketNode and socketNode.alloc)) then
				add((slot.nodeId and "Jewel" or slot.slotName) .. ": " .. item.name, slot.nodeId and "jewel" or (item.base.flask or item.base.charm) and "flask" or "item", itemUnsupported(item))
			end
		end
		for id, node in pairs(build.calcsTab.mainEnv.allocNodes or spec.allocNodes) do
			if node.type ~= "ClassStart" and node.type ~= "AscendClassStart" then
				add(node.dn .. " (" .. id .. ")", node.ascendancyName and "ascendancy" or "passive", nodeUnsupported(node))
			end
		end
		local order = { ascendancy = 1, item = 2, jewel = 3, passive = 4, flask = 5 }
		table.sort(notModelled, function(a, b)
			if a.kind ~= b.kind then return order[a.kind] < order[b.kind] end
			if a.source ~= b.source then return a.source < b.source end
			return a.line < b.line
		end)
		result.notModelled = notModelled
		result.pobWarnings = { }
		for _, line in ipairs(build.controls.warnings.lines or { }) do result.pobWarnings[#result.pobWarnings + 1] = StripEscapes(line) end
		result.skills = { }
		for i, group in ipairs(build.skillsTab.socketGroupList) do
			local gems = { }
			for k, gem in ipairs(group.gemList or { }) do gems[k] = gem.nameSpec end
			result.skills[#result.skills + 1] = { index = i, isMain = build.mainSocketGroup == i, inFullDPS = group.includeInFullDPS or false, enabled = group.enabled, slot = group.slot, gems = gems }
		end
		local reserved = build.calcsTab.mainOutput.SpiritUnreserved
		if type(reserved) == "number" then result.stats.SpiritUnreserved = reserved end
	end

	------------------------------------------------------------------------------
	-- supports: rank every compatible support gem for one skill group
	------------------------------------------------------------------------------
	local MAX_SUPPORTS = 5

	commands["supports"] = function(req, result)
		ctx.runScenario(nil)
		local key = req.dpsKey or "CombinedDPS"
		local group = req.group and ctx.findGroup(req.group) or build.skillsTab.socketGroupList[build.mainSocketGroup]
		if not group then error("skill group not found: " .. tostring(req.group), 0) end
		local skills = group.displaySkillList or { }
		if not skills[1] then error("the skill group has no active skill", 0) end
		local main = skills[group.mainActiveSkill or 1] or skills[1]
		-- Only the socketed active skill decides what fits, not the extra skills that its supports add
		local target = { }
		for _, s in ipairs(skills) do
			local src = s.activeEffect.srcInstance
			if s == main or (src and src.gemData and not src.gemData.grantedEffect.support) then target[#target + 1] = s end
		end

		local fast = { nodeAlloc = true, requirementsItems = true, requirementsGems = true, skipEHP = req.sortBy ~= "TotalEHP" }
		local useFull = key == "FullDPS"
		local calc = calculator()
		local function run() return calc(nil, useFull, fast) end
		run() -- the first accelerated call builds the reusable environment
		local base = run()

		local usedFamily, current, supportCount = { }, { }, 0
		for k, gem in ipairs(group.gemList) do
			local gd = gem.gemData
			if gd and gd.grantedEffect.support then
				supportCount = supportCount + 1
				local was = gem.enabled
				gem.enabled = false
				local g = gain(run(), base, key)
				gem.enabled = was
				current[#current + 1] = { index = k, name = gem.nameSpec, family = gd.gemFamily, lossPct = -g.dpsPct, ehpLossPct = -g.ehpPct }
			end
		end
		table.sort(current, function(a, b) return a.lossPct < b.lossPct end)
		result.current = current

		-- Slot to fill: a free socket, the gem named in `replace`, or the support that adds the least
		local replaceIndex, replaced
		if req.replace then
			for _, c in ipairs(current) do if lower(c.name) == lower(req.replace) then replaceIndex, replaced = c.index, c.name end end
			if not replaceIndex then error("support not in the group: " .. req.replace, 0) end
		elseif supportCount >= MAX_SUPPORTS then
			replaceIndex, replaced = current[1].index, current[1].name
		end
		result.skill, result.replaces, result.freeSocket = skillName(main), replaced, not replaceIndex
		for _, c in ipairs(current) do
			if c.index ~= replaceIndex and c.family then usedFamily[c.family] = c.name end
		end
		local lineageElsewhere = { }
		for _, g in ipairs(build.skillsTab.socketGroupList) do
			for _, gem in ipairs(g.gemList or { }) do
				if gem.gemData and gem.gemData.grantedEffect.isLineage then lineageElsewhere[gem.gemData.name] = true end
			end
		end

		local old = replaceIndex and group.gemList[replaceIndex]
		local slot = replaceIndex or #group.gemList + 1
		local list, conflicts = { }, { }
		local gemIds = { }
		for gemId in pairs(build.data.gems) do gemIds[#gemIds + 1] = gemId end
		table.sort(gemIds)
		local candidates = { }
		for _, gemId in ipairs(gemIds) do
			local gd = build.data.gems[gemId]
			local effect = gd.grantedEffect
			if effect.support and not effect.legacy and not effect.fromItem and not effect.fromTree and not (old and old.gemId == gemId) then
				local fits = false
				for _, s in ipairs(target) do
					if calcLib.canGrantedEffectSupportActiveSkill(effect, s) then fits = true break end
				end
				if fits then
					local clash = gd.gemFamily and usedFamily[gd.gemFamily] or (effect.isLineage and lineageElsewhere[gd.name] and "already used in the build")
					if clash then
						conflicts[#conflicts + 1] = { name = gd.name, conflictsWith = clash }
					else
						candidates[#candidates + 1] = gemId
					end
				end
			end
		end
		local function withGem(gemId, fn)
			local gem = { count = 1, enableGlobal1 = true, enableGlobal2 = true }
			ctx.setGem(gem, gemId, build.data.gems[gemId])
			group.gemList[slot] = gem
			local out = fn()
			group.gemList[slot] = old
			return out
		end
		for _, gemId in ipairs(shardOf(req, candidates)) do
			local gd = build.data.gems[gemId]
			local entry = gain(withGem(gemId, run), base, key)
			entry.gemId, entry.name, entry.lineage, entry.tier = gemId, gd.name, gd.grantedEffect.isLineage or nil, gd.Tier
			list[#list + 1] = entry
		end
		result.evaluated = #list
		result.noChange = 0
		for _, e in ipairs(list) do
			if math.abs(e.dpsPct) < 0.005 and math.abs(e.ehpPct) < 0.005 then result.noChange = result.noChange + 1 end
		end
		table.sort(conflicts, function(a, b) return a.name < b.name end)
		result.conflicts = conflicts
		topOf(list, sortKey(req), req.limit or 12)
		-- Exact re-check of the entries shown: full calculation, including the other Full DPS skills
		local function runExact() return calc() end
		local exactBase = runExact()
		for _, e in ipairs(list) do
			local g = gain(withGem(e.gemId, runExact), exactBase, key)
			e.dpsPct, e.ehpPct, e.verified, e.gemId = g.dpsPct, g.ehpPct, true, nil
		end
		topOf(list, sortKey(req), #list)
		result.baseline = { [key] = dpsOf(exactBase, key), TotalEHP = exactBase.TotalEHP }
		result.ranking = list
	end

	------------------------------------------------------------------------------
	-- anoints: rank every notable that an amulet can be anointed with
	------------------------------------------------------------------------------
	commands["anoints"] = function(req, result)
		local exactBase = ctx.runScenario(nil)
		local key = req.dpsKey or "CombinedDPS"
		local slot = build.itemsTab.slots["Amulet"]
		local amulet = build.itemsTab.items[slot.selItemId]
		if not amulet then error("the build has no amulet", 0) end
		result.current = build.itemsTab:getAnoint(amulet)
		result.corrupted = amulet.corrupted or nil
		local function anointed(name)
			local item = new("Item"):Item(amulet:BuildRaw())
			for i = #item.enchantModLines, 1, -1 do
				if item.enchantModLines[i].line:find("^Allocates ") then table.remove(item.enchantModLines, i) end
			end
			if name then table.insert(item.enchantModLines, 1, { enchant = true, line = "Allocates " .. name }) end
			item:BuildAndParseRaw()
			return item
		end
		local calc = calculator()
		local useFull = key == "FullDPS"
		local skipEHP = req.sortBy ~= "TotalEHP"
		local bare = anointed(nil)
		local current = calc({ }, useFull, nil, skipEHP)
		local allocated = { }
		for _, node in pairs(build.spec.allocNodes) do allocated[node.dn] = true end
		local list = { }
		local ids = { }
		for id, node in pairs(build.spec.tree.nodes) do
			if node.recipe and #node.recipe > 0 and node.type == "Notable" and not allocated[node.dn] then ids[#ids + 1] = id end
		end
		table.sort(ids)
		for _, id in ipairs(shardOf(req, ids)) do
			local node = build.spec.tree.nodes[id]
			local specNode = build.spec.nodes[node.id] or node
			local out = calc({ repSlotName = "Amulet", repItem = bare, addNodes = { [specNode] = true } }, useFull, nil, skipEHP)
			local entry = gain(out, current, key)
			entry.name, entry.id, entry.emotions, entry.stats = specNode.dn, node.id, node.recipe, specNode.sd
			local missing = nodeUnsupported(specNode)
			if #missing > 0 then entry.notModelled = missing end
			list[#list + 1] = entry
		end
		result.evaluated = #list
		topOf(list, sortKey(req), req.limit or 10)
		for _, e in ipairs(list) do
			local g = gain(calc({ repSlotName = "Amulet", repItem = anointed(e.name) }), exactBase, key)
			e.dpsPct, e.ehpPct, e.verified = g.dpsPct, g.ehpPct, true
		end
		topOf(list, sortKey(req), #list)
		local none = gain(calc({ repSlotName = "Amulet", repItem = bare }), exactBase, key)
		result.withoutAnoint = none
		result.baseline = { [key] = exactBase[key], TotalEHP = exactBase.TotalEHP }
		result.ranking = list
	end

	------------------------------------------------------------------------------
	-- runes: rank every rune / soul core for one socket of an item
	------------------------------------------------------------------------------
	commands["runes"] = function(req, result)
		local base = ctx.runScenario(nil)
		local key = req.dpsKey or "CombinedDPS"
		local slot = ctx.findSlot(req.slot)
		local item = slot and build.itemsTab.items[slot.selItemId]
		if not item then error("no item in slot: " .. tostring(req.slot), 0) end
		if (item.itemSocketCount or 0) == 0 then error(item.name .. " has no sockets", 0) end
		local calc = calculator()
		local function withRune(index, name)
			local copy = new("Item"):Item(item:BuildRaw())
			for i = 1, copy.itemSocketCount do copy.runes[i] = copy.runes[i] or "None" end
			copy.runes[index] = name
			copy:UpdateRunes()
			copy:BuildAndParseRaw()
			return copy
		end
		local function try(index, name)
			return gain(calc({ repSlotName = slot.slotName, repItem = withRune(index, name) }), base, key)
		end
		result.item, result.sockets = item.name, { }
		local weakest
		for i = 1, item.itemSocketCount do
			local g = try(i, "None")
			local s = { index = i, rune = item.runes[i] or "None", lossDpsPct = -g.dpsPct, lossEhpPct = -g.ehpPct }
			result.sockets[i] = s
			local loss = sortKey(req) == "ehpPct" and s.lossEhpPct or s.lossDpsPct
			if not weakest or loss < weakest.loss then weakest = { index = i, loss = loss } end
		end
		local index = req.socket or weakest.index
		if not result.sockets[index] then error("socket " .. tostring(index) .. " does not exist", 0) end
		result.replacesSocket, result.replaces = index, result.sockets[index].rune
		local runeByName, names = { }, { }
		for _, rune in ipairs(build.itemsTab:GetValidRunesForItem(item)) do
			runeByName[rune.name] = rune
			names[#names + 1] = rune.name
		end
		table.sort(names)
		local list = { }
		for _, name in ipairs(shardOf(req, names)) do
			local rune = runeByName[name]
			if rune.name ~= "None" and rune.name ~= result.replaces and not rune.isSocketBound then
				local used = 0
				for i, other in ipairs(item.runes) do if i ~= index and other == rune.name then used = used + 1 end end
				if not rune.limit or used < rune.limit then
					local entry = try(index, rune.name)
					entry.name, entry.stats, entry.levelReq = rune.name, rune.lines, rune.req
					list[#list + 1] = entry
				end
			end
		end
		result.evaluated = #list
		result.baseline = { [key] = base[key], TotalEHP = base.TotalEHP }
		result.ranking = topOf(list, sortKey(req), req.limit or 12)
	end

	------------------------------------------------------------------------------
	-- worth: what the build loses without each item, passive or gem
	------------------------------------------------------------------------------
	commands["worth"] = function(req, result)
		local base = ctx.runScenario(nil)
		local key = req.dpsKey or "CombinedDPS"
		local kind = req.kind or "items"
		local calc = calculator()
		local list = { }
		local function add(entry, out)
			local g = gain(out, base, key)
			entry.dpsLossPct, entry.ehpLossPct = -g.dpsPct, -g.ehpPct
			list[#list + 1] = entry
		end
		if kind == "items" then
			for _, slot in ipairs(build.itemsTab.orderedSlots) do
				local item = build.itemsTab.items[slot.selItemId]
				local node = slot.nodeId and build.spec.nodes[slot.nodeId]
				if item and (not slot.nodeId or (node and node.alloc)) then
					local missing = itemUnsupported(item)
					add({ name = item.name, slot = slot.slotName, inactiveWeaponSet = slot.slotName:find("Swap") and true or nil, notModelled = missing[1] and missing or nil }, calc({ repSlotName = slot.slotName }))
				end
			end
		elseif kind == "passives" then
			for id, node in pairs(build.spec.allocNodes) do
				if node.type ~= "ClassStart" and node.type ~= "AscendClassStart" and not node.ascendancyName and not node.isQuestReward and (node.type ~= "Normal" or #node.depends == 1) then
					local remove, missing, sockets = { }, { }, 0
					for _, dep in ipairs(node.depends) do
						remove[dep], remove[dep.id] = true, true
						for _, line in ipairs(nodeUnsupported(dep)) do missing[#missing + 1] = dep.dn .. ": " .. line end
						if dep.type == "Socket" then sockets = sockets + 1 end
					end
					add({ name = node.dn, id = id, type = node.type, stats = node.sd, points = #node.depends, weaponSet = node.allocMode ~= 0 and node.allocMode or nil,
						jewelSockets = sockets > 0 and sockets or nil, notModelled = missing[1] and missing or nil }, calc({ removeNodes = remove }))
				end
			end
		elseif kind == "gems" then
			for i, group in ipairs(build.skillsTab.socketGroupList) do
				if group.enabled then
					for _, gem in ipairs(group.gemList or { }) do
						if gem.enabled ~= false and gem.gemData then
							gem.enabled = false
							local ok, out = pcall(calc, { })
							gem.enabled = true
							if ok then add({ name = gem.nameSpec, group = i, support = gem.gemData.grantedEffect.support or nil }, out)
							else warn("could not test gem " .. gem.nameSpec) end
						end
					end
				end
			end
		else
			error("unknown kind: " .. tostring(kind) .. " (items|passives|gems)", 0)
		end
		result.kind, result.evaluated = kind, #list
		result.baseline = { [key] = base[key], TotalEHP = base.TotalEHP }
		-- least: cheapest things to give up, by DPS and EHP together
		for _, e in ipairs(list) do e.score = (math.abs(e.dpsLossPct) + math.abs(e.ehpLossPct)) / (e.points or 1) end
		result.ranking = topOf(list, req.least and "score" or (req.sortBy == "TotalEHP" and "ehpLossPct" or "dpsLossPct"), req.limit or 20, req.least)
		for _, e in ipairs(list) do e.score = nil end
	end

	------------------------------------------------------------------------------
	-- trade: PoB's own weighted search for a slot, as a trade site query (Instant Buyout only)
	------------------------------------------------------------------------------
	commands["trade"] = function(req, result)
		ctx.runScenario(nil)
		local slot = ctx.findSlot(req.slot)
		if not slot then error("slot not found: " .. tostring(req.slot), 0) end
		local queryTab = { itemsTab = build.itemsTab }
		local gen = new("TradeQueryGenerator"):TradeQueryGenerator(queryTab)
		gen.tradeTypeIndex = 1 -- "securable" = Instant Buyout
		local weights = { }
		for stat, mult in pairs(req.statWeights or { CombinedDPS = 1, TotalEHP = 0.5 }) do weights[#weights + 1] = { stat = stat, weightMult = mult } end
		local query, queryErr
		gen.requesterContext = { }
		gen.requesterCallback = function(_, q, e) query, queryErr = q, e end
		-- A single stat line hardly changes what the other Full DPS skills do, so they are not recalculated for each one
		local calcsTab = build.calcsTab
		calcsTab.GetMiscCalculator = function(self)
			local calc, base = getmetatable(self).__index.GetMiscCalculator(self)
			return function(override) return calc(override, false) end, base
		end
		gen:StartQuery(slot, { statWeights = weights, jewelType = req.jewelType or "Base", includeCorrupted = req.includeCorrupted or false,
			includeMirrored = false, includeRunes = false, sockets = req.sockets })
		calcsTab.GetMiscCalculator = nil
		if not gen.calcContext.co then error("PoB cannot build a weighted search for " .. slot.slotName, 0) end
		while gen.calcContext.co do
			local ok, e = coroutine.resume(gen.calcContext.co, gen)
			if not ok then main:ClosePopup() error(e, 0) end
			if coroutine.status(gen.calcContext.co) == "dead" then
				gen.calcContext.co = nil
				gen:FinishQuery()
			end
		end
		if queryErr then error(queryErr, 0) end
		if req.maxPrice then
			query.filters.trade_filters = { filters = { price = { option = req.currency or "exalted", max = req.maxPrice } } }
		end
		local text = { }
		for _, group in pairs(gen.modData) do
			for _, entry in pairs(group) do
				if type(entry) == "table" and entry.tradeMod then text[entry.tradeMod.id] = entry.tradeMod.text end
			end
		end
		result.slot, result.weights = slot.slotName, { }
		for i, f in ipairs(query.stats[1].filters) do result.weights[i] = { id = f.id, stat = text[f.id], weight = f.value.weight } end
		for i = #query.stats, 1, -1 do
			if #query.stats[i].filters == 0 then table.remove(query.stats, i) end
		end
		result.query = { query = query, sort = { ["statgroup.0"] = "desc" } }
	end

	return commands
end
