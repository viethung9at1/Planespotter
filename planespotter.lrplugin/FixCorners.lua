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
local Calibration = require "Calibration"

local BATCH_SIZE = 20
local MAX_PASSES = 3 -- measurements per photo, as in fix_corners.py
local SIZE = 1500
local REVIEW = "Planespotter - Corner review" -- the set that holds one collection per run
local TITLE = "Fix dark corners"
local LENS_KEYS = { "EnableLensCorrections", "LensProfileEnable", "LensProfileSetup",
    "AutoLateralCA", "VignetteAmount", "VignetteMidpoint" }
-- Lightroom may leave out settings that have their default value.
local DEFAULTS = { EnableLensCorrections = true, LensProfileEnable = 0, AutoLateralCA = 0,
    VignetteAmount = 0, VignetteMidpoint = 50 }

local function sliders(settings)
    return settings.VignetteAmount or 0, settings.VignetteMidpoint or 50
end

local function isOn(value)
    return value == 1 or value == true
end

local function profileOn(settings)
    return isOn(settings.LensProfileEnable)
end

-- "Remove Chromatic Aberration", which does nothing while Lens Corrections are switched off.
local function aberrationOn(settings)
    return isOn(settings.AutoLateralCA) and settings.EnableLensCorrections ~= false
end

local function newItem(photo)
    local settings = photo:getDevelopSettings()
    local item = { photo = photo, original = {}, reasons = {} }
    for _, key in ipairs(LENS_KEYS) do
        item.original[key] = settings[key]
    end
    -- A deliberate look is not ours to change.
    if (settings.PostCropVignetteAmount or 0) ~= 0 or (settings.VignetteAmount or 0) < 0 then
        item.finished = true
        item.reasons[1] = "vignette effect already in use"
    end
    return item
end

-- Whether anything is set on the photo. One whose vignette is left alone only gets its
-- chromatic aberration removed, but switching Lens Corrections on could change its look.
local function isPrepared(item)
    return not item.finished or item.original.EnableLensCorrections ~= false
end

local function prepareSettings(item)
    if item.finished then return { AutoLateralCA = 1 } end
    local settings = { EnableLensCorrections = true, AutoLateralCA = 1 }
    if not profileOn(item.original) then
        settings.LensProfileEnable = 1
        settings.LensProfileSetup = "LensDefaults"
    end
    return settings
end

local function originalSettings(item)
    local settings = {}
    for _, key in ipairs(LENS_KEYS) do
        local value = item.original[key]
        if value == nil then value = DEFAULTS[key] end
        settings[key] = value
    end
    return settings
end

-- For a photo whose corners cannot be corrected: the removal of chromatic aberration stays.
local function uncorrectedSettings(item)
    local settings = originalSettings(item)
    settings.AutoLateralCA = 1
    return settings
end

-- One Undo step. `changed` marks the photos that have to be restored if unfinished.
local function apply(catalog, items, settingsFor)
    if #items == 0 then return end
    Common.write(catalog, TITLE, function()
        for _, item in ipairs(items) do
            item.changed = true
            item.photo:applyDevelopSettings(settingsFor(item))
        end
    end)
end

local function unfinished(items)
    local list = {}
    for _, item in ipairs(items) do
        if item.changed and not item.finished then list[#list + 1] = item end
    end
    return list
end

-- Measures and adjusts until every photo is finished, or returns early on cancel.
-- `mode` is "object" or "all", as fix_corners.py reads it.
local function processBatch(catalog, items, folder, progress, caption, mode)
    local pending, prepared = {}, {}
    for id, item in ipairs(items) do
        item.id = id -- stays the same across passes
        if not item.finished then pending[#pending + 1] = item end
        if isPrepared(item) then prepared[#prepared + 1] = item end
    end
    apply(catalog, prepared, prepareSettings)
    for _, item in ipairs(prepared) do
        local settings = item.photo:getDevelopSettings()
        if not item.finished and not profileOn(item.original) and not profileOn(settings) then
            item.reasons[#item.reasons + 1] = "lens profile could not be turned on"
        end
        if not aberrationOn(settings) then
            item.reasons[#item.reasons + 1] = "chromatic aberration removal could not be turned on"
        end
    end

    for pass = 1, MAX_PASSES do
        if #pending == 0 or progress:isCanceled() then return end
        progress:setCaption(caption .. ", measurement " .. pass)

        local photos, byPhoto = {}, {}
        for i, item in ipairs(pending) do
            photos[i] = item.photo
            byPhoto[item.photo.localIdentifier] = item
        end
        local rendered, failed = Common.export(photos, folder, SIZE)
        if progress:isCanceled() then return end

        local dropped = {}
        for _, photo in ipairs(failed) do
            dropped[#dropped + 1] = byPhoto[photo.localIdentifier]
        end
        apply(catalog, dropped, uncorrectedSettings)
        for _, item in ipairs(dropped) do
            item.finished, item.exportFailed = true, true
        end

        local measured, lines = {}, {}
        for _, export in ipairs(rendered) do
            local item = byPhoto[export.photo.localIdentifier]
            item.path = export.path
            local amount, midpoint = sliders(item.photo:getDevelopSettings())
            measured[#measured + 1] = item
            lines[#lines + 1] = Common.jobLine(item.id, item) .. "\t" .. amount .. "\t" .. midpoint
                .. "\t" .. mode
        end
        if #measured == 0 then return end

        local rows = Common.runEngine("fix_corners.py", lines, folder, "The corner analysis")
        if progress:isCanceled() then return end
        local results = {}
        for _, fields in ipairs(rows) do
            results[tonumber(fields[1])] = { action = fields[2], amount = tonumber(fields[3]),
                midpoint = tonumber(fields[4]), reasons = fields[5] or "" }
        end
        for _, item in ipairs(measured) do
            local result = assert(results[item.id], "incomplete analysis result")
            assert(result.action == "restore" or ((result.action == "apply"
                or result.action == "done") and result.amount and result.midpoint),
                "unreadable analysis result")
        end

        apply(catalog, measured, function(item)
            local result = results[item.id]
            if result.action == "restore" then return uncorrectedSettings(item) end
            return { VignetteAmount = result.amount, VignetteMidpoint = result.midpoint }
        end)

        pending = {}
        local refused = false
        for _, item in ipairs(measured) do
            local result = results[item.id]
            local amount, midpoint = sliders(item.photo:getDevelopSettings())
            if result.action ~= "restore"
                and (amount ~= result.amount or midpoint ~= result.midpoint) then
                refused = true
            elseif result.action == "apply" then
                pending[#pending + 1] = item
            else
                item.finished = true
                for reason in result.reasons:gmatch("[^;]+") do
                    item.reasons[#item.reasons + 1] = reason:match("^%s*(.-)%s*$")
                end
            end
            LrFileUtils.delete(item.path)
        end
        if refused then
            error("Lightroom did not take the Lens Vignetting settings.", 0)
        end
    end
    if #pending > 0 then error("The corner analysis did not finish.", 0) end
end

-- Counts the finished photos. `notes` gets each one with its Corner note, false to empty
-- it, and `review` those to check.
local function tally(items, totals, review, notes)
    for _, item in ipairs(items) do
        if item.finished then
            if not aberrationOn(item.original)
                and aberrationOn(item.photo:getDevelopSettings()) then
                totals.aberration = totals.aberration + 1
            end
            local note = false
            if item.exportFailed then
                totals.failed = totals.failed + 1
                review[#review + 1] = item.photo
                note = "Not corrected: export failed"
            else
                local amount, midpoint = sliders(item.photo:getDevelopSettings())
                local oldAmount, oldMidpoint = sliders(item.original)
                local corrected = amount ~= oldAmount or (amount ~= 0 and midpoint ~= oldMidpoint)
                local flagged = #item.reasons > 0
                local key = corrected and (flagged and "flagged" or "corrected")
                    or (flagged and "unchanged" or "even")
                totals[key] = totals[key] + 1
                if flagged then
                    review[#review + 1] = item.photo
                    note = (corrected and "Corrected, check: " or "Not corrected: ")
                        .. table.concat(item.reasons, "; ")
                end
                for _, reason in ipairs(item.reasons) do
                    totals.reasons[reason] = (totals.reasons[reason] or 0) + 1
                end
            end
            notes[#notes + 1] = { item.photo, note }
        end
    end
end

-- Writes the notes and adds the photos to check to this run's review collection.
local function record(catalog, notes, review, state)
    if #notes == 0 then return end
    if #review > 0 and not state.collection then
        state.collection = Common.reviewCollection(catalog, REVIEW)
    end
    Common.write(catalog, TITLE, function()
        for _, entry in ipairs(notes) do
            entry[1]:setPropertyForPlugin(_PLUGIN, "cornerNote", entry[2] or nil)
        end
        if #review > 0 then
            state.collection:addPhotos(review)
        end
    end)
end

local function summary(totals, canceled, note, collection)
    local lines = {
        "Corrected: " .. totals.corrected,
        "Already even: " .. totals.even,
        "Corrected, needs review: " .. totals.flagged,
        "Not corrected, needs review: " .. totals.unchanged,
        "Chromatic aberration removal turned on: " .. totals.aberration,
    }
    if totals.failed > 0 then lines[#lines + 1] = "Export failed (in review): " .. totals.failed end
    if totals.videos > 0 then lines[#lines + 1] = "Videos skipped: " .. totals.videos end
    if totals.missing > 0 then lines[#lines + 1] = "Missing originals skipped: " .. totals.missing end
    local reasons = {}
    for reason, count in pairs(totals.reasons) do
        reasons[#reasons + 1] = "  " .. reason .. ": " .. count
    end
    if #reasons > 0 then
        table.sort(reasons)
        lines[#lines + 1] = "\nReview reasons:\n" .. table.concat(reasons, "\n")
    end
    if collection then
        lines[#lines + 1] = "\nTo check: " .. REVIEW .. " > " .. collection:getName()
    end
    if canceled then
        lines[#lines + 1] = "\nCanceled. Unfinished photos were put back to their original "
            .. "settings; the remaining photos were not changed."
    end
    if note then lines[#lines + 1] = "\n" .. note end
    return table.concat(lines, "\n")
end

-- Asks what kind of photos these are: "object" or "all"; nil if canceled.
local function askMode(context)
    local prefs = LrPrefs.prefsForPlugin()
    local props = LrBinding.makePropertyTable(context)
    props.mode = prefs.cornersMode == "all" and "all" or "object"

    local f = LrView.osFactory()
    local answer = LrDialogs.presentModalDialog {
        title = TITLE,
        actionVerb = "Fix",
        contents = f:column {
            bind_to_object = props,
            spacing = f:control_spacing(),
            f:radio_button {
                title = "Concentrate on object (aircraft)",
                value = LrView.bind "mode", checked_value = "object",
            },
            f:radio_button {
                title = "Everything else (landscape and so on)",
                value = LrView.bind "mode", checked_value = "all",
            },
            f:static_text { title = "With the second, photos without clear sky are estimated "
                .. "and go to review." },
            f:static_text { title = "Remove Chromatic Aberration is turned on as well." },
        },
    }
    if answer ~= "ok" then return nil end
    prefs.cornersMode = props.mode
    return props.mode
end

LrFunctionContext.postAsyncTaskWithContext("PlanespotterCorners", function(context)
    LrDialogs.attachErrorDialogToFunctionContext(context)

    local catalog = LrApplication.activeCatalog()
    if not catalog:getTargetPhoto() then return end -- else the whole filmstrip is "selected"
    -- Read the selection first: setting up adds a photo to the catalog.
    local photos, videos, missing = Common.filterPhotos(catalog:getTargetPhotos())

    local mode = askMode(context)
    if not mode then return end
    -- Only "object" looks for aircraft, so only it needs the model.
    if not Common.checkSetUp(TITLE, nil, mode == "all") then return end

    local totals = { corrected = 0, even = 0, flagged = 0, unchanged = 0, failed = 0,
        aberration = 0, videos = videos, missing = missing, reasons = {} }

    local note
    local calibrate = #photos > 0 and not LrFileUtils.exists(Calibration.tablePath)
    if calibrate and LrDialogs.confirm("Set up the corner fix first?",
        "This is needed once. It adds a grey test image to your catalog and takes 28 small "
        .. "exports of it to measure what the vignetting sliders do. You can remove the image "
        .. "from the catalog afterwards. Your own photos are fixed next.",
        "Set up", "Cancel") ~= "ok" then
        return
    end
    local logPath = Common.logPath
    if LrFileUtils.exists(logPath) then LrFileUtils.delete(logPath) end
    if calibrate then
        local done, message = Calibration.run(context, catalog)
        if not done then
            LrDialogs.message(TITLE, "Setting up did not finish, so no photos were changed.\n\n"
                .. message .. "\n\nLog: " .. logPath, "critical")
            return
        end
        note = message
    end

    local folder = Common.tempFolder(context)
    local progress = LrProgressScope { title = TITLE, functionContext = context }
    local state = {}
    for first = 1, #photos, BATCH_SIZE do
        if progress:isCanceled() then break end
        progress:setPortionComplete(first - 1, #photos)
        local items = {}
        for i = first, math.min(first + BATCH_SIZE - 1, #photos) do
            items[#items + 1] = newItem(photos[i])
        end
        local caption = string.format("Photos %d-%d of %d", first, first + #items - 1, #photos)

        local ok, message = LrTasks.pcall(processBatch,
            catalog, items, folder, progress, caption, mode)
        -- Not in a cleanup handler: a catalog write may yield.
        local left = unfinished(items)
        local restored, why = LrTasks.pcall(apply, catalog, left, originalSettings)
        local warning, review, notes = "", {}, {}
        if not restored then
            local names = {}
            for i, item in ipairs(left) do
                names[i] = item.photo:getFormattedMetadata("fileName")
                review[#review + 1] = item.photo
                notes[#notes + 1] = { item.photo, "Check: lens settings could not be put back" }
            end
            warning = "COULD NOT PUT BACK the lens settings of: " .. table.concat(names, ", ")
                .. " (" .. tostring(why) .. "). Use Undo.\n\n"
        end

        tally(items, totals, review, notes)
        local recorded, recordError = LrTasks.pcall(record, catalog, notes, review, state)
        if ok and not recorded then ok, message = false, recordError end

        if not ok or not restored then
            progress:done()
            LrDialogs.message(TITLE, warning
                .. (ok and "The run was stopped." or tostring(message))
                .. (restored and "\n\nUnfinished photos were put back to their original settings."
                    or "")
                .. "\nRun setup.ps1 again if this repeats. Log: " .. logPath
                .. "\n\nBefore the error:\n" .. summary(totals, false, note, state.collection),
                "critical")
            return
        end
        Common.clearFolder(folder)
    end

    local canceled = progress:isCanceled()
    progress:done()
    LrDialogs.message(TITLE, summary(totals, canceled, note, state.collection), "info")
end)
