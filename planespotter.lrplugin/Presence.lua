-- Texture, Clarity and Dehaze: which sliders to set, and setting them for a batch.
local Common = require "Common"

local SIZE = 3000

local Presence = {}

-- In the order of the engine's columns. `limit` is the highest amount at first,
-- `pref` remembers the tick.
Presence.SLIDERS = {
    { key = "Texture", label = "Texture", pref = "autoTexture", limit = 30 },
    { key = "Clarity2012", label = "Clarity", pref = "autoClarity", limit = 25 },
    { key = "Dehaze", label = "Dehaze", pref = "autoDehaze", limit = 35 },
}

-- The sliders in use, as text: "Texture, Clarity and Dehaze".
function Presence.names(limits)
    local names = {}
    for i, slider in ipairs(Presence.SLIDERS) do
        if (limits[i] or 0) > 0 then names[#names + 1] = slider.label end
    end
    local last = table.remove(names)
    return #names > 0 and table.concat(names, ", ") .. " and " .. last or last or ""
end

-- The sliders (indexes into SLIDERS) to set on the photo. A value of yours stays.
function Presence.toSet(photo, limits)
    local settings = photo:getDevelopSettings()
    local list = {}
    for i, slider in ipairs(Presence.SLIDERS) do
        if limits[i] > 0 and (settings[slider.key] or 0) == 0 then
            list[#list + 1] = i
        end
    end
    return list
end

local function analyse(rendered, limits, mode, folder)
    local lines = {}
    for id, item in ipairs(rendered) do
        -- Not inside the table: unpack there would be cut short by what follows it.
        lines[#lines + 1] = table.concat({ tostring(id), item.path, unpack(limits) }, "\t")
            .. "\t" .. mode
    end
    local rows = Common.runEngine("presence.py", lines, folder, "The photo analysis")

    local results = {}
    for _, fields in ipairs(rows) do
        local result = { action = fields[2], amounts = {}, reason = fields[6] or "" }
        for i = 1, #Presence.SLIDERS do
            result.amounts[i] = tonumber(fields[i + 2])
        end
        results[tonumber(fields[1]) or 0] = result
    end
    for id = 1, #rendered do
        local result = assert(results[id], "incomplete analysis result")
        assert(result.action == "set" or result.action == "keep", "unreadable analysis result")
        for i = 1, #Presence.SLIDERS do
            local amount = result.amounts[i]
            assert(amount and amount >= 0 and amount <= limits[i], "unreadable analysis result")
        end
    end
    return results
end

-- Exports, measures and sets one batch, as one Undo step. Adds to `totals` only once
-- the batch is through, and then returns true. Returns without changes on Cancel.
-- `flag(photo, reason)` is called for each photo to review. `mode` is "object" or "all",
-- as presence.py reads it.
function Presence.processBatch(catalog, photos, limits, mode, folder, progress, totals, flag)
    local wanted, sliders = {}, {}
    for _, photo in ipairs(photos) do
        local list = Presence.toSet(photo, limits)
        if #list > 0 and Common.oldProcess(photo:getDevelopSettings()) then
            totals.presenceOld = totals.presenceOld + 1 -- it does not have all three sliders
            flag(photo, "old process version")
        elseif #list > 0 then
            wanted[#wanted + 1] = photo
            sliders[photo.localIdentifier] = list
        else
            totals.presenceKept = totals.presenceKept + 1
        end
    end
    if #wanted == 0 then return true end

    local rendered, failed = Common.export(wanted, folder, progress, SIZE)
    if progress:isCanceled() then return end
    local results = #rendered > 0 and analyse(rendered, limits, mode, folder) or {}
    if progress:isCanceled() then return end

    local changes, unneeded, noAircraft, unreadable = {}, 0, 0, #failed
    local problems = {} -- photo and why it needs review
    for _, photo in ipairs(failed) do
        problems[#problems + 1] = { photo, "export failed" }
    end
    for id, item in ipairs(rendered) do
        local result = results[id]
        if result.action == "keep" then
            if result.reason == "no sure aircraft found" then
                noAircraft = noAircraft + 1
                problems[#problems + 1] = { item.photo, result.reason }
            else
                unreadable = unreadable + 1
                problems[#problems + 1] = { item.photo, "could not be analysed" }
            end
        else
            local settings = {}
            for _, i in ipairs(sliders[item.photo.localIdentifier]) do
                if result.amounts[i] > 0 then
                    settings[Presence.SLIDERS[i].key] = result.amounts[i]
                end
            end
            if next(settings) then
                changes[#changes + 1] = { photo = item.photo, settings = settings }
            else
                unneeded = unneeded + 1
            end
        end
    end

    if #changes > 0 then
        Common.write(catalog, "Auto " .. Presence.names(limits), function()
            for _, change in ipairs(changes) do
                change.photo:applyDevelopSettings(change.settings)
            end
        end)
        for _, change in ipairs(changes) do
            local settings = change.photo:getDevelopSettings()
            for key, value in pairs(change.settings) do
                if settings[key] ~= value then
                    error("Lightroom did not take the settings for " .. Presence.names(limits) .. ".", 0)
                end
            end
        end
    end

    totals.presenceSet = totals.presenceSet + #changes
    totals.presenceNotNeeded = totals.presenceNotNeeded + unneeded
    totals.noAircraft = totals.noAircraft + noAircraft
    totals.notAnalysed = totals.notAnalysed + unreadable
    for _, problem in ipairs(problems) do
        flag(problem[1], problem[2])
    end
    return true
end

return Presence
