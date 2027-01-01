-- Which aircraft are on each photo: from your registration keywords, else read by the engine.
local LrPathUtils = import "LrPathUtils"

local Common = require "Common"

local SIZE = 6000 -- registrations are small, so read them at a large size
local KEYWORD_UNKNOWN = "type of the keyword's registration not found" -- as in registry.py
local NOT_LISTED = "registration not in the database" -- as in registry.py

local Identify = {}

Identify.BATCH_SIZE = 20
Identify.REGISTRATION = "Aircraft registration" -- parent keywords, at the top level
Identify.TYPE = "Aircraft type"
Identify.ROOT = "Planespotter - Aircraft types" -- the collection set of Sort
Identify.NO_AIRCRAFT = "No aircraft" -- a collection in ROOT, and an export folder
Identify.REVIEW_SET = "Registration review" -- in ROOT, with one collection per run
Identify.FILES = { "rfdetr-seg-small.onnx", "ocr-det.onnx", "ocr-rec.onnx", "ocr-rec.yml",
    "aircraft.sqlite" }

-- The photo's keywords directly under the top-level keyword `parentName`.
function Identify.keywords(photo, parentName)
    local found = {}
    for _, keyword in ipairs(photo:getRawMetadata("keywords") or {}) do
        local parent = keyword:getParent()
        if parent and parent:getName() == parentName and not parent:getParent() then
            found[#found + 1] = keyword
        end
    end
    return found
end

-- Capitals and digits only: how registrations are compared.
function Identify.normalise(registration)
    return (registration:upper():gsub("[^%w]", ""))
end

-- One text for a set of registrations, whatever their order and spelling.
function Identify.joined(registrations)
    local list, seen = {}, {}
    for _, registration in ipairs(registrations) do
        local norm = Identify.normalise(registration)
        if not seen[norm] then
            seen[norm] = true
            list[#list + 1] = norm
        end
    end
    table.sort(list)
    return table.concat(list, ",")
end

-- The registrations of a result's aircraft.
function Identify.registrations(result)
    local list = {}
    for i, aircraft in ipairs(result.aircraft) do
        list[i] = aircraft.registration
    end
    return list
end

-- "A359 - Airbus A350-900", for the type's collection set and keyword.
function Identify.typeLabel(aircraft)
    if aircraft.name == "" then return aircraft.type end
    local name = aircraft.name:gsub("[,;|<>*]", " ") -- not allowed in keywords
    return aircraft.type .. " - " .. name
end

-- The code and name in a type keyword, "A388" or "A388 - Airbus A380-800"; nil if neither.
local function typeFrom(keyword)
    local label = keyword:getName()
    local code, name = label:match("^(%w+) %- (.+)$")
    code = (code or label:match("^%w+$") or ""):upper()
    if #code < 2 or #code > 4 then return nil end
    return code, name or ""
end

-- The photo's registration keywords, each registration once, and all of them joined.
local function keywordRegistrations(photo)
    local names, all, seen = {}, {}, {}
    for _, keyword in ipairs(Identify.keywords(photo, Identify.REGISTRATION)) do
        local name = keyword:getName():gsub("%s+", " ")
        local norm = Identify.normalise(name)
        all[#all + 1] = name
        if not seen[norm] then
            seen[norm] = true
            names[#names + 1] = name
        end
    end
    return names, Identify.joined(all)
end

local function review(reason)
    return { status = "review", aircraft = {}, reason = reason }
end

-- The result for a photo whose one registration keyword and one type keyword say it all;
-- nil if the type has to be looked up.
function Identify.direct(photo)
    local names = keywordRegistrations(photo)
    local types = Identify.keywords(photo, Identify.TYPE)
    if #names ~= 1 or #types ~= 1 then return nil end
    local code, name = typeFrom(types[1])
    if not code then return nil end
    return { status = "found", reason = "", keyword = true, main = names[1],
        aircraft = { { registration = names[1], type = code, name = name } } }
end

-- The registration of the main aircraft among those of a keyworded photo, if known.
local function keywordMain(photo, result, keywords)
    if photo:getPropertyForPlugin(_PLUGIN, "mainUnread") == keywords then
        result.mainUnread = true
        return
    end
    if #result.aircraft == 1 then
        result.main = result.aircraft[1].registration
        return
    end
    local stored = photo:getPropertyForPlugin(_PLUGIN, "mainRegistration")
    for _, aircraft in ipairs(result.aircraft) do
        if stored and Identify.normalise(aircraft.registration) == Identify.normalise(stored) then
            result.main = aircraft.registration
        end
    end
end

-- The result for one keyworded photo from the engine's answers for its registrations.
local function fromKeywords(photo, names, keywords, answers)
    local result = { status = "found", aircraft = {}, reason = "", keyword = true,
        keywords = keywords }
    local seen, used, unresolved = {}, {}, {}
    local function add(registration, code, name)
        local norm = Identify.normalise(registration)
        if seen[norm] then return end
        seen[norm] = true
        used[code] = true
        result.aircraft[#result.aircraft + 1] =
            { registration = registration, type = code, name = name }
    end
    for _, name in ipairs(names) do
        local answer = answers[name]
        if answer.status == "found" then
            add(answer.registration, answer.type, answer.name)
        else
            unresolved[#unresolved + 1] = { name = name, reason = answer.reason }
        end
    end

    -- For a registration whose type is not found, such as a retired aircraft's: your
    -- type keyword, if it is clear which one is meant.
    if #unresolved == 1 then
        local left = {}
        for _, keyword in ipairs(Identify.keywords(photo, Identify.TYPE)) do
            local code, name = typeFrom(keyword)
            if not (code and used[code]) then
                left[#left + 1] = { code = code, name = name }
            end
        end
        if #left == 1 and left[1].code then
            add(unresolved[1].name, left[1].code, left[1].name)
            unresolved = {}
        end
    end

    if #result.aircraft == 0 then
        result.status, result.reason = "review", unresolved[1].reason
    else
        if #unresolved > 0 then result.reason = KEYWORD_UNKNOWN end
        keywordMain(photo, result, keywords)
    end
    return result
end

-- The results, by photo.localIdentifier, of the photos that have a registration keyword.
-- One engine run for all of them; it only looks up types, so no models are loaded.
function Identify.known(photos, folder, online)
    local results, lines, names, keyworded = {}, {}, {}, {}
    local rows = {} -- id in the job: the registration
    for _, photo in ipairs(photos) do
        local own, keywords = keywordRegistrations(photo)
        if #own > 0 then
            keyworded[#keyworded + 1] = { photo = photo, names = own, keywords = keywords }
            for _, name in ipairs(own) do
                if not names[name] then
                    names[name] = true
                    rows[#rows + 1] = name
                    lines[#lines + 1] = table.concat(
                        { tostring(#rows), "", name, online and "1" or "0" }, "\t")
                end
            end
        end
    end
    if #lines == 0 then return results end

    local answers = {}
    for _, fields in ipairs(Common.runEngine("identify.py", lines, folder, "Identification")) do
        local name = rows[tonumber(fields[1]) or 0]
        if name then
            local answer = { status = fields[2], registration = fields[3] or "",
                type = fields[4] or "", name = fields[5] or "", reason = fields[6] or "" }
            assert(answer.status == "review" or answer.status == "found"
                and answer.registration ~= "" and answer.type ~= "",
                "unreadable identification result")
            answers[name] = answer
        end
    end
    for _, name in ipairs(rows) do
        assert(answers[name], "incomplete identification result")
    end
    for _, item in ipairs(keyworded) do
        results[item.photo.localIdentifier] =
            fromKeywords(item.photo, item.names, item.keywords, answers)
    end
    return results
end

-- The result for one photo from the rows of the engine that read it.
local function fromRows(rows)
    local first = rows[1]
    local status = first[2]
    assert(status == "found" or (status == "review" or status == "none") and #rows == 1,
        "unreadable identification result")
    local result = { status = status, aircraft = {}, reason = first[6] or "" }
    if status ~= "found" then
        local registration = first[3] or ""
        if status == "review" and result.reason == NOT_LISTED and registration ~= "" then
            result.unlisted = registration
        end
        return result
    end

    local mains = {}
    for _, fields in ipairs(rows) do
        local aircraft = { registration = fields[3] or "", type = fields[4] or "",
            name = fields[5] or "" }
        assert(fields[2] == "found" and aircraft.registration ~= "" and aircraft.type ~= ""
            and (fields[7] == "0" or fields[7] == "1"), "unreadable identification result")
        result.aircraft[#result.aircraft + 1] = aircraft
        if fields[7] == "1" then mains[#mains + 1] = aircraft.registration end
    end
    result.mainUnread = #mains == 0
    -- Not certain if the main outline showed several, or one of them got no type.
    if #mains == 1 and result.reason == "" then result.main = mains[1] end
    return result
end

-- Returns a result for each photo, by photo.localIdentifier:
-- { status = "found" | "review" | "none", aircraft = { {registration, type, name}, ... },
--   main, reason, keyword, mainUnread, unlisted }
-- `main` is the registration of the largest aircraft, nil if not known. With status
-- "found", a reason means that something is still to be checked. `keyword` marks
-- registrations taken from your keywords. With status "review", `unlisted` is a registration
-- that was read surely but is not in the database.
-- Returns nil on Cancel. `folder` must be empty.
function Identify.identify(photos, folder, progress, online)
    local keyworded, toRead = {}, {}
    for _, photo in ipairs(photos) do
        local list = #Identify.keywords(photo, Identify.REGISTRATION) > 0 and keyworded or toRead
        list[#list + 1] = photo
    end

    local results = Identify.known(keyworded, folder, online)
    if progress:isCanceled() then return nil end

    if #toRead > 0 then
        local rendered, failed = Common.export(toRead, folder, progress, SIZE)
        if progress:isCanceled() then return nil end
        for _, photo in ipairs(failed) do
            results[photo.localIdentifier] = review("export failed")
        end

        local lines = {}
        for id, item in ipairs(rendered) do
            lines[id] = table.concat({ tostring(id), item.path, "", online and "1" or "0" }, "\t")
        end
        if #lines > 0 then
            local rows = {}
            for _, fields in ipairs(Common.runEngine("identify.py", lines, folder,
                "Identification")) do
                local id = tonumber(fields[1]) or 0
                rows[id] = rows[id] or {}
                table.insert(rows[id], fields)
            end
            for id, item in ipairs(rendered) do
                local own = assert(rows[id], "incomplete identification result")
                results[item.photo.localIdentifier] = fromRows(own)
            end
        end
    end
    if progress:isCanceled() then return nil end
    return results
end

return Identify
