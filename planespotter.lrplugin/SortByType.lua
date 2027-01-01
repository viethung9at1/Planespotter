-- Sorts photos into collections by aircraft type and registration, and keywords them.
local LrApplication = import "LrApplication"
local LrBinding = import "LrBinding"
local LrDialogs = import "LrDialogs"
local LrFileUtils = import "LrFileUtils"
local LrFunctionContext = import "LrFunctionContext"
local LrPrefs = import "LrPrefs"
local LrProgressScope = import "LrProgressScope"
local LrTasks = import "LrTasks"
local LrView = import "LrView"

local Common = require "Common"
local Identify = require "Identify"
local Similar = require "Similar"

local TITLE = "Sort by aircraft type"
local ROOT = Identify.ROOT
local NO_AIRCRAFT = Identify.NO_AIRCRAFT
local REVIEW_SET = Identify.REVIEW_SET
-- The single review collection of earlier versions; photos still leave it.
local OLD_REVIEW = "Registration needs review"

local function askOptions(context)
    local prefs = LrPrefs.prefsForPlugin()
    local props = LrBinding.makePropertyTable(context)
    props.keywords = prefs.saveKeywords ~= false
    props.online = prefs.searchOnline ~= false
    local similar = Similar.options(prefs.useSimilar, prefs.similarAtLeast,
        prefs.similarBefore, prefs.similarAfter)
    props.similarOn = similar.on
    props.similarity = similar.similarity
    props.before, props.after = similar.before, similar.after

    local f = LrView.osFactory()
    local answer = LrDialogs.presentModalDialog {
        title = TITLE,
        actionVerb = "Sort",
        contents = f:column {
            bind_to_object = props,
            spacing = f:control_spacing(),
            f:checkbox {
                title = "Save registration and type as keywords (needed for export)",
                value = LrView.bind "keywords",
            },
            f:checkbox {
                title = "Search online if not in the local database",
                value = LrView.bind "online",
            },
            f:static_text { title = "The online search sends only the registration to adsbdb.com." },
            Similar.controls(f, "similarOn", "similarity", "before", "after"),
        },
    }
    if answer ~= "ok" then return nil end
    prefs.saveKeywords = props.keywords and true or false
    prefs.searchOnline = props.online and true or false
    similar = Similar.options(props.similarOn and true or false, props.similarity,
        props.before, props.after)
    prefs.useSimilar = similar.on
    prefs.similarAtLeast = similar.similarity
    prefs.similarBefore, prefs.similarAfter = similar.before, similar.after
    return prefs.saveKeywords, prefs.searchOnline, similar
end

-- A registration's collection is inside its type's set.
local function key(aircraft)
    return aircraft.type .. "\n" .. aircraft.registration
end

-- A keyworded photo that was only partly read: its place in review is left alone.
local function leftAlone(result)
    return result.keyword and result.mainUnread
end

local function needsReview(result)
    if result.status == "review" then return true end
    return result.status == "found" and result.reason ~= "" and not leftAlone(result)
end

-- Sets and collections can only be used after the write that created them, so each
-- level is made in a write of its own.

local function findTypeSet(root, code)
    for _, set in ipairs(root:getChildCollectionSets()) do
        local name = set:getName()
        if name ~= REVIEW_SET
            and (name == code or name:sub(1, #code + 3) == code .. " - ") then
            return set
        end
    end
end

local function createCollections(catalog, photos, results, state)
    if not state.root then
        Common.write(catalog, "Create aircraft type collections", function()
            state.root = catalog:createCollectionSet(ROOT, nil, true)
        end)
        assert(state.root, "Lightroom did not create the collection set.")
    end

    local newSets, newCollections, special, toReview = {}, {}, {}, false
    for _, photo in ipairs(photos) do
        local result = results[photo.localIdentifier]
        if result.status == "found" then
            for _, aircraft in ipairs(result.aircraft) do
                if not state.sets[aircraft.type] then
                    state.sets[aircraft.type] = findTypeSet(state.root, aircraft.type)
                    if not state.sets[aircraft.type] then
                        newSets[aircraft.type] = Identify.typeLabel(aircraft)
                    end
                end
            end
        elseif result.status == "none" and not state.special[NO_AIRCRAFT] then
            special[NO_AIRCRAFT] = true
        end
        if needsReview(result) then toReview = true end
        if result.similar and not state.special[Similar.LIST] then special[Similar.LIST] = true end
    end
    if next(newSets) or next(special) then
        Common.write(catalog, "Create aircraft type collections", function()
            for code, label in pairs(newSets) do
                state.sets[code] = catalog:createCollectionSet(label, state.root, true)
            end
            for name in pairs(special) do
                state.special[name] = catalog:createCollection(name, state.root, true)
            end
        end)
    end
    if toReview and not state.review then
        state.review = Common.reviewCollection(catalog, REVIEW_SET, state.root)
    end

    for _, photo in ipairs(photos) do
        local result = results[photo.localIdentifier]
        if result.status == "found" then
            for _, aircraft in ipairs(result.aircraft) do
                if not state.collections[key(aircraft)] then
                    newCollections[key(aircraft)] = aircraft
                end
            end
        end
    end
    if next(newCollections) then
        Common.write(catalog, "Create registration collections", function()
            for id, aircraft in pairs(newCollections) do
                local set = assert(state.sets[aircraft.type],
                    "Lightroom did not create the type's set.")
                state.collections[id] = catalog:createCollection(aircraft.registration, set, true)
            end
        end)
    end
end

local function createKeywords(catalog, photos, results, state)
    if not state.parents then
        local parents = {}
        Common.write(catalog, "Create aircraft keywords", function()
            parents.registration = catalog:createKeyword(Identify.REGISTRATION, {}, true, nil, true)
            parents.type = catalog:createKeyword(Identify.TYPE, {}, true, nil, true)
        end)
        assert(parents.registration and parents.type, "Lightroom did not create the keywords.")
        state.parents = parents
    end

    local registrations, types = {}, {}
    local function need(aircraft)
        if not state.registrations[aircraft.registration] then
            registrations[aircraft.registration] = true
        end
        local code = aircraft.type
        if state.types[code] then return end
        for _, keyword in ipairs(state.parents.type:getChildren() or {}) do
            local name = keyword:getName()
            if name == code or name:sub(1, #code + 3) == code .. " - " then
                state.types[code] = keyword
            end
        end
        if not state.types[code] then types[code] = Identify.typeLabel(aircraft) end
    end
    for _, photo in ipairs(photos) do
        local result = results[photo.localIdentifier]
        if result.status == "found" then
            for _, aircraft in ipairs(result.aircraft) do
                need(aircraft)
            end
        elseif result.unlisted and not state.registrations[result.unlisted] then
            registrations[result.unlisted] = true -- its type is not known
        end
    end
    if next(registrations) or next(types) then
        Common.write(catalog, "Create aircraft keywords", function()
            for name in pairs(registrations) do
                state.registrations[name] =
                    catalog:createKeyword(name, {}, true, state.parents.registration, true)
                assert(state.registrations[name], "Lightroom did not create the keyword " .. name)
            end
            for code, label in pairs(types) do
                state.types[code] = catalog:createKeyword(label, {}, true, state.parents.type, true)
                assert(state.types[code], "Lightroom did not create the keyword " .. label)
            end
        end)
    end
end

-- All collections that this command files photos in, and whether each is a review list.
local function ourCollections(root)
    local list = {}
    local function walk(set, review)
        for _, collection in ipairs(set:getChildCollections()) do
            list[#list + 1] = { collection = collection,
                review = review or collection:getName() == OLD_REVIEW }
        end
        for _, child in ipairs(set:getChildCollectionSets()) do
            walk(child, review or child:getName() == REVIEW_SET)
        end
    end
    walk(root, false)
    return list
end

-- What to take out of which collection. A photo with registrations leaves our other
-- registration collections and "No aircraft", and, once nothing is left to check, the
-- review lists. A photo without one leaves only "No aircraft" or the review lists.
-- The list of photos filed from a similar photo has its own rule, in Similar.leaves.
local function removals(photos, results, state)
    local own = {} -- photo: the registration collections it belongs in
    for _, photo in ipairs(photos) do
        local result = results[photo.localIdentifier]
        local ids = {}
        if result.status == "found" then
            for _, aircraft in ipairs(result.aircraft) do
                ids[state.collections[key(aircraft)].localIdentifier] = true
            end
        end
        own[photo] = ids
    end

    local list = {}
    for _, ours in ipairs(ourCollections(state.root)) do
        local collection, members = ours.collection, nil
        local name = collection:getName()
        local leave = {}
        for _, photo in ipairs(photos) do
            local result = results[photo.localIdentifier]
            local goes
            if ours.review then
                goes = result.status == "none"
                    or result.status == "found" and result.reason == "" and not leftAlone(result)
            elseif name == Similar.LIST then
                goes = Similar.leaves(state.listed, photo, result)
            elseif name == NO_AIRCRAFT then
                goes = result.status ~= "none"
            else
                goes = result.status == "found" and not own[photo][collection.localIdentifier]
            end
            if goes then
                if not members then
                    members = {}
                    for _, member in ipairs(collection:getPhotos()) do
                        members[member.localIdentifier] = true
                    end
                end
                if members[photo.localIdentifier] then leave[#leave + 1] = photo end
            end
        end
        if #leave > 0 then list[#list + 1] = { collection = collection, photos = leave } end
    end
    return list
end

-- A keyword of ours for each registration and type. Others of ours are removed only when
-- nothing is left to check, or the photo had no registration keyword: a registration
-- that you typed is never removed while something is unresolved.
local function setKeywords(photo, result, state)
    local tidy = result.reason == ""
        or #Identify.keywords(photo, Identify.REGISTRATION) == 0
    local wanted = { [Identify.REGISTRATION] = {}, [Identify.TYPE] = {} }
    for _, aircraft in ipairs(result.aircraft) do
        table.insert(wanted[Identify.REGISTRATION], state.registrations[aircraft.registration])
        table.insert(wanted[Identify.TYPE], state.types[aircraft.type])
    end
    for parent, keywords in pairs(wanted) do
        local keep = {}
        for _, keyword in ipairs(keywords) do
            keep[keyword.localIdentifier] = true
        end
        if tidy then
            for _, old in ipairs(Identify.keywords(photo, parent)) do
                if not keep[old.localIdentifier] then photo:removeKeyword(old) end
            end
        end
        for _, keyword in ipairs(keywords) do
            photo:addKeyword(keyword)
        end
    end
end

-- The Sort note: what is left to check on the photo; nil if nothing.
local function sortNote(result)
    if result.status == "none" then return "Not sorted: no aircraft found" end
    if result.status == "review" then
        local unlisted = result.unlisted and " (" .. result.unlisted .. ")" or ""
        return "Not sorted: " .. result.reason .. unlisted
    end
    if result.mainUnread then
        return "Sorted, check: largest aircraft not read (" .. result.reason .. ")"
    end
    if result.reason ~= "" then return "Sorted, check: " .. result.reason end
end

-- The note, and what a later run and the export need to know, kept on the photo.
local function remember(photo, result)
    local function set(name, value)
        photo:setPropertyForPlugin(_PLUGIN, name, value)
    end
    set("sortResult", result.status ~= "found" and result.status or nil)
    if leftAlone(result) then -- its place in review is kept, and so is its note
        local note = photo:getPropertyForPlugin(_PLUGIN, "sortNote")
        -- unless it has none yet (sorted before 1.5.1), or the note is of a lookup of
        -- your keywords that failed in between
        if not note or note:find("^Not sorted") then
            set("sortNote", "Sorted, check: largest aircraft not read")
        end
        return
    end
    set("sortNote", sortNote(result))
    -- a failed lookup of your keywords says nothing new about which aircraft is which
    if result.keyword and result.status == "review" then return end
    local unread
    if result.status == "found" and not result.keyword
        and (result.mainUnread or result.reason ~= "") then
        unread = Identify.joined(Identify.registrations(result))
    end
    set("mainRegistration", result.main)
    set("mainUnread", unread)
end

-- Files the photos by their results: collections, keywords and what is kept on them.
local function file(catalog, photos, results, state)
    createCollections(catalog, photos, results, state)
    if state.keywords then createKeywords(catalog, photos, results, state) end

    local leaving = removals(photos, results, state)
    local adding = {} -- collection: photos
    local function add(collection, photo)
        assert(collection, "Lightroom did not create the collection.")
        adding[collection] = adding[collection] or {}
        table.insert(adding[collection], photo)
    end
    for _, photo in ipairs(photos) do
        local result = results[photo.localIdentifier]
        if result.status == "found" then
            for _, aircraft in ipairs(result.aircraft) do
                add(state.collections[key(aircraft)], photo)
            end
        elseif result.status == "none" then
            add(state.special[NO_AIRCRAFT], photo)
        end
        if needsReview(result) then add(state.review, photo) end
        if result.similar then add(state.special[Similar.LIST], photo) end
    end

    Common.write(catalog, TITLE, function() -- one Undo step per batch, one for similar photos
        for _, item in ipairs(leaving) do
            item.collection:removePhotos(item.photos)
        end
        for collection, list in pairs(adding) do
            collection:addPhotos(list)
        end
        for _, photo in ipairs(photos) do
            local result = results[photo.localIdentifier]
            if state.keywords and result.status == "found" then
                setKeywords(photo, result, state)
            elseif state.keywords and result.unlisted then -- nothing is removed
                photo:addKeyword(state.registrations[result.unlisted])
            end
            remember(photo, result)
        end
    end)
end

local function processBatch(catalog, photos, folder, progress, state)
    local results = Identify.identify(photos, folder, progress, state.online)
    if not results then return end
    file(catalog, photos, results, state)

    for _, photo in ipairs(photos) do
        state.results[photo.localIdentifier] = results[photo.localIdentifier]
    end
end

-- Once all photos are read: those without their main registration take that of a
-- similar photo.
local function useSimilar(catalog, photos, context, progress, state)
    progress:setCaption("Looking for similar photos")
    local found = Similar.find(photos, state.results, state.listed, Common.tempFolder(context),
        progress, state.similar)
    if not found then return end

    local filed = {}
    for _, photo in ipairs(photos) do
        local result = found[photo.localIdentifier]
        if result and result.similar then filed[#filed + 1] = photo end
    end
    if #filed > 0 then file(catalog, filed, found, state) end

    for id, result in pairs(found) do
        state.results[id] = result
    end

    -- Those similar to several registrations are not filed again, but their notes say why.
    local noted = {}
    for _, photo in ipairs(photos) do
        local result = found[photo.localIdentifier]
        if result and not result.similar then noted[#noted + 1] = photo end
    end
    if #noted > 0 then
        Common.write(catalog, TITLE, function()
            for _, photo in ipairs(noted) do
                photo:setPropertyForPlugin(_PLUGIN, "sortNote",
                    sortNote(found[photo.localIdentifier]))
            end
        end)
    end
end

local function summary(state, totals, canceled)
    local sorted, review, none, similar, several, unread = 0, 0, 0, 0, 0, 0
    local counts = {}
    for _, result in pairs(state.results) do
        if result.status == "found" then
            sorted = sorted + 1
            if result.similar then similar = similar + 1 end
            if #result.aircraft > 1 then several = several + 1 end
        elseif result.status == "none" then
            none = none + 1
        else
            review = review + 1
        end
        if result.status == "found" and result.mainUnread then
            unread = unread + 1
        elseif result.status ~= "none" and result.reason ~= "" then
            counts[result.reason] = (counts[result.reason] or 0) + 1
        end
    end

    local lines = { "Sorted: " .. sorted }
    local function count(label, number)
        if number > 0 then lines[#lines + 1] = label .. ": " .. number end
    end
    count("From similar photos", similar)
    lines[#lines + 1] = "Needs review: " .. review
    lines[#lines + 1] = "No aircraft: " .. none
    count("With several registrations", several)
    count("Sorted, but largest aircraft not read", unread)
    count("Videos skipped", totals.videos)
    count("Missing originals skipped", totals.missing)
    local reasons = {}
    for reason, number in pairs(counts) do
        reasons[#reasons + 1] = "  " .. reason .. ": " .. number
    end
    if #reasons > 0 then
        table.sort(reasons)
        lines[#lines + 1] = "\nReview reasons:\n" .. table.concat(reasons, "\n")
    end
    if state.review then
        lines[#lines + 1] = "\nTo check: " .. ROOT .. " > " .. REVIEW_SET .. " > "
            .. state.review:getName()
    end
    if canceled then lines[#lines + 1] = "\nCanceled. Remaining photos were not sorted." end
    return table.concat(lines, "\n")
end

LrFunctionContext.postAsyncTaskWithContext("Planespotter", function(context)
    LrDialogs.attachErrorDialogToFunctionContext(context)

    if not Common.checkSetUp(TITLE, Identify.FILES) then return end

    local catalog = LrApplication.activeCatalog()
    if not catalog:getTargetPhoto() then return end -- else the whole filmstrip is "selected"

    local keywords, online, similar = askOptions(context)
    if keywords == nil then return end
    if similar.on and not Common.checkSetUp(TITLE, Similar.MODEL) then return end

    local folder = Common.tempFolder(context)
    local logPath = Common.logPath
    if LrFileUtils.exists(logPath) then LrFileUtils.delete(logPath) end

    local progress = LrProgressScope { title = TITLE, functionContext = context }
    local photos, videos, missing = Common.filterPhotos(catalog:getTargetPhotos())
    local totals = { videos = videos, missing = missing }

    local state = { keywords = keywords, online = online, similar = similar,
        listed = Similar.lookup(catalog), results = {}, -- as it was before this run
        sets = {}, collections = {}, special = {}, registrations = {}, types = {} }
    for first = 1, #photos, Identify.BATCH_SIZE do
        if progress:isCanceled() then break end
        progress:setPortionComplete(first - 1, #photos)
        local batch = {}
        for i = first, math.min(first + Identify.BATCH_SIZE - 1, #photos) do
            batch[#batch + 1] = photos[i]
        end
        progress:setCaption(string.format("Photos %d-%d of %d", first, first + #batch - 1, #photos))

        local ok, message = LrTasks.pcall(processBatch,
            catalog, batch, folder, progress, state)
        if not ok then
            progress:done()
            LrDialogs.message(TITLE, tostring(message)
                .. "\n\nThis batch and the remaining photos were not sorted."
                .. "\nRun setup.ps1 again if this repeats. Log: " .. logPath
                .. "\n\nBefore the error:\n" .. summary(state, totals, false), "critical")
            return
        end
        Common.clearFolder(folder)
    end

    if similar.on and not progress:isCanceled() then
        local ok, message = LrTasks.pcall(useSimilar,
            catalog, photos, context, progress, state)
        if not ok then
            progress:done()
            LrDialogs.message(TITLE, tostring(message)
                .. "\n\nSimilar photos were not used. What is sorted stays sorted; the other photos "
                .. "stay in review.\nRun setup.ps1 again if this repeats. Log: " .. logPath
                .. "\n\n" .. summary(state, totals, false), "warning")
            return
        end
    end

    local canceled = progress:isCanceled()
    progress:done()
    LrDialogs.message(TITLE, summary(state, totals, canceled), "info")
end)
