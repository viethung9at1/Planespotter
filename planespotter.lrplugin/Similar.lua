-- A photo whose main aircraft has no registration can take that of a similar photo taken
-- at nearly the same time. Used by the Sort command.
local LrTasks = import "LrTasks"
local LrView = import "LrView"

local Common = require "Common"
local Identify = require "Identify"

local SIZE = 1024 -- the aircraft is compared at 224 px, so small copies will do
local GROUP_SIZE = 100 -- photos per engine run, unless more can reach each other

local Similar = {}

Similar.MODEL = "dinov2-small.onnx"
Similar.DEFAULT_SIMILARITY = 90 -- percent; different aircraft reached 89, not yet measured on bursts
Similar.DEFAULT_SECONDS = 20
Similar.MIN_SIMILARITY, Similar.MAX_SIMILARITY = 50, 99
Similar.MIN_SECONDS, Similar.MAX_SECONDS = 0, 300 -- before and after; 0 = that side off
Similar.LIST = "Registration from similar photos" -- to check, inside Identify.ROOT
Similar.SEVERAL = "similar to several registrations"

-- The reasons that a similar photo can make up for.
local WANTING = { ["no registration found"] = true, ["registration unclear"] = true }

local function whole(value, default, low, high)
    value = tonumber(value)
    if not value or value ~= value then value = default end
    return math.max(low, math.min(high, math.floor(value + 0.5)))
end

-- The options from stored or typed values, which may be missing or wrong.
function Similar.options(on, similarity, before, after)
    return {
        on = on ~= false,
        similarity = whole(similarity, Similar.DEFAULT_SIMILARITY,
            Similar.MIN_SIMILARITY, Similar.MAX_SIMILARITY),
        before = whole(before, Similar.DEFAULT_SECONDS,
            Similar.MIN_SECONDS, Similar.MAX_SECONDS),
        after = whole(after, Similar.DEFAULT_SECONDS,
            Similar.MIN_SECONDS, Similar.MAX_SECONDS),
    }
end

-- The controls of the dialog, bound to these property names.
function Similar.controls(f, onKey, similarityKey, beforeKey, afterKey)
    local function row(label, key, min, max, unit)
        return f:row {
            spacing = f:label_spacing(),
            f:static_text { title = label, width = LrView.share "similarLabel" },
            f:slider {
                value = LrView.bind(key), enabled = LrView.bind(onKey),
                min = min, max = max, integral = true, width = 200,
            },
            f:edit_field {
                value = LrView.bind(key), enabled = LrView.bind(onKey),
                min = min, max = max, precision = 0, width_in_digits = 4,
            },
            f:static_text { title = unit },
        }
    end
    return f:column {
        spacing = f:control_spacing(),
        f:checkbox {
            title = "Use the registration of a similar photo",
            value = LrView.bind(onKey),
        },
        row("Similarity at least:", similarityKey,
            Similar.MIN_SIMILARITY, Similar.MAX_SIMILARITY, "%"),
        row("Taken up to:", beforeKey,
            Similar.MIN_SECONDS, Similar.MAX_SECONDS, "seconds before"),
        row("Taken up to:", afterKey,
            Similar.MIN_SECONDS, Similar.MAX_SECONDS, "seconds after"),
        f:static_text { title = "The times count from the photo with the registration." },
    }
end

-- The photos that got their registration from a similar photo before, and the
-- registrations whose collections they are in. Only reads the catalog.
function Similar.lookup(catalog)
    local info = { listed = {}, filed = {} }
    local root
    for _, set in ipairs(catalog:getChildCollectionSets()) do
        if set:getName() == Identify.ROOT then root = set end
    end
    if not root then return info end
    for _, collection in ipairs(root:getChildCollections()) do
        if collection:getName() == Similar.LIST then
            for _, photo in ipairs(collection:getPhotos()) do
                info.listed[photo.localIdentifier] = true
            end
        end
    end
    if not next(info.listed) then return info end
    for _, set in ipairs(root:getChildCollectionSets()) do
        -- the review collections are named by date, not by registration
        if set:getName() ~= Identify.REVIEW_SET then
            for _, collection in ipairs(set:getChildCollections()) do
                for _, photo in ipairs(collection:getPhotos()) do
                    local id = photo.localIdentifier
                    if info.listed[id] then
                        info.filed[id] = info.filed[id] or {}
                        table.insert(info.filed[id], collection:getName())
                    end
                end
            end
        end
    end
    return info
end

-- Whether a listed photo now has registrations of its own: they were read on it, or
-- your keywords differ from the collections that it is in. It then leaves the list.
function Similar.leaves(info, photo, result)
    local id = photo.localIdentifier
    if not info.listed[id] or result.status ~= "found" or result.similar then return false end
    if not result.keyword then return true end
    local filed = info.filed[id]
    return filed ~= nil and Identify.joined(filed) ~= result.keywords
end

-- Whether the photo may pass the registration of its main aircraft on: never one that
-- only has it from another photo, so that a mistake cannot spread.
local function isSource(info, photo, result)
    return result.status == "found" and result.main ~= nil and not result.similar
        and (not info.listed[photo.localIdentifier] or Similar.leaves(info, photo, result))
end

-- Whether the photo can do with the registration of a similar one.
local function isWanting(result)
    if not WANTING[result.reason] then return false end
    return result.status == "review"
        or result.status == "found" and result.mainUnread and not result.keyword
end

local function formatted(photo, key)
    local ok, value = LrTasks.pcall(function() return photo:getFormattedMetadata(key) end)
    return ok and value and (tostring(value):gsub("[\t\r\n]+", " ")) or ""
end

-- The photo with its capture time and camera; nil if one of them is unknown.
-- `wants` tells the photos that want a registration from the sources.
local function shot(photo, result, wants)
    local ok, time = LrTasks.pcall(function() return photo:getRawMetadata("dateTimeOriginal") end)
    if not ok or type(time) ~= "number" then return nil end
    local model = formatted(photo, "cameraModel")
    local serial = formatted(photo, "cameraSerialNumber")
    if model == "" and serial == "" then return nil end
    return { photo = photo, result = result, wants = wants, time = time,
        camera = model .. " " .. serial }
end

-- The shots to compare, in groups. Photos of one camera with no gap longer than the
-- larger of the two limits between them are never split.
local function groups(sources, wanted, before, after)
    local longest = math.max(before, after)
    local shots, used = {}, {}
    for _, want in ipairs(wanted) do
        for _, source in ipairs(sources) do
            local offset = want.time - source.time
            if source.camera == want.camera and offset >= -before and offset <= after then
                if not used[want] then
                    used[want] = true
                    shots[#shots + 1] = want
                end
                if not used[source] then
                    used[source] = true
                    shots[#shots + 1] = source
                end
            end
        end
    end
    table.sort(shots, function(a, b)
        if a.camera ~= b.camera then return a.camera < b.camera end
        return a.time < b.time
    end)

    local result, group, run = {}, {}, {}
    local function close()
        if #group > 0 and #group + #run > GROUP_SIZE then
            result[#result + 1] = group
            group = {}
        end
        for _, item in ipairs(run) do
            group[#group + 1] = item
        end
        run = {}
    end
    for _, item in ipairs(shots) do
        local last = run[#run]
        if last and (last.camera ~= item.camera or item.time - last.time > longest) then close() end
        run[#run + 1] = item
    end
    close()
    if #group > 0 then result[#result + 1] = group end
    return result
end

-- The aircraft of the source's main registration.
local function mainAircraft(result)
    for _, aircraft in ipairs(result.aircraft) do
        if aircraft.registration == result.main then return aircraft end
    end
end

-- What was read on the photo, plus the source's main aircraft, which is now its own.
local function merged(result, source)
    local add = mainAircraft(source)
    local aircraft, main = {}, nil
    for i, own in ipairs(result.aircraft) do
        aircraft[i] = own
        if Identify.normalise(own.registration) == Identify.normalise(add.registration) then
            main = own.registration
        end
    end
    if not main then
        aircraft[#aircraft + 1] = add
        main = add.registration
    end
    return { status = "found", aircraft = aircraft, main = main, reason = "", similar = true }
end

local function compare(group, folder, progress, options, found)
    local photos, byPhoto = {}, {}
    for _, item in ipairs(group) do
        photos[#photos + 1] = item.photo
        byPhoto[item.photo.localIdentifier] = item
    end
    local rendered = Common.export(photos, folder, progress, SIZE)
    if progress:isCanceled() then return end

    local lines, rows, wanting = {}, {}, {}
    for id, image in ipairs(rendered) do
        local item = byPhoto[image.photo.localIdentifier]
        rows[id] = item
        local registration = ""
        if item.wants then
            wanting[#wanting + 1] = id
        else
            registration = item.result.main:gsub("[\t\r\n]+", " ")
        end
        lines[#lines + 1] = table.concat({ tostring(id), image.path,
            Common.formatNumber(item.time), item.camera, registration,
            tostring(options.similarity), tostring(options.before),
            tostring(options.after) }, "\t")
    end
    if #wanting == 0 then return end

    local answers = {}
    for _, fields in ipairs(Common.runEngine("similar.py", lines, folder, "The comparison")) do
        answers[tonumber(fields[1]) or 0] = fields
    end
    for _, id in ipairs(wanting) do
        local fields = assert(answers[id], "incomplete comparison result")
        local result = rows[id].result
        local localId = rows[id].photo.localIdentifier
        if fields[2] == "found" then
            local source = assert(rows[tonumber(fields[3])], "unreadable comparison result")
            assert(not source.wants, "unreadable comparison result")
            found[localId] = merged(result, source.result)
        else
            assert(fields[2] == "review", "unreadable comparison result")
            if fields[5] == Similar.SEVERAL then
                -- what was read on the photo itself stays
                found[localId] = { status = result.status, aircraft = result.aircraft,
                    mainUnread = result.mainUnread, reason = Similar.SEVERAL }
            end
        end
    end
end

-- New results, by photo.localIdentifier, for the photos without their main registration
-- that are similar to a photo with one; the others are not in the table. `results` are all
-- photos' results, `info` comes from Similar.lookup. Returns nil on Cancel. `folder` must
-- be empty.
function Similar.find(photos, results, info, folder, progress, options)
    local sources, wanted = {}, {}
    for _, photo in ipairs(photos) do
        local result = results[photo.localIdentifier]
        if result then
            if isWanting(result) then
                wanted[#wanted + 1] = shot(photo, result, true)
            elseif isSource(info, photo, result) then
                sources[#sources + 1] = shot(photo, result, false)
            end
        end
    end

    local found = {}
    for _, group in ipairs(groups(sources, wanted, options.before, options.after)) do
        if progress:isCanceled() then return nil end
        compare(group, folder, progress, options, found)
        Common.clearFolder(folder)
    end
    if progress:isCanceled() then return nil end
    return found
end

return Similar
