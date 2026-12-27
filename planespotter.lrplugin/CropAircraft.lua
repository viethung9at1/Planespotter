local LrApplication = import "LrApplication"
local LrBinding = import "LrBinding"
local LrDialogs = import "LrDialogs"
local LrFileUtils = import "LrFileUtils"
local LrFunctionContext = import "LrFunctionContext"
local LrPathUtils = import "LrPathUtils"
local LrPrefs = import "LrPrefs"
local LrProgressScope = import "LrProgressScope"
local LrTasks = import "LrTasks"
local LrUUID = import "LrUUID"
local LrView = import "LrView"

local Common = require "Common"

local BATCH_SIZE = 20
local COLLECTION = "Planespotter - Needs review"
local TITLE = "Crop aircraft to 16:9"
local DEFAULT_MARGIN, MAX_MARGIN = 30, 100 -- percent of the aircraft's length

local LEVEL = 3 -- PerspectiveUpright: 0 off, 1 auto, 2 guided, 3 level, 4 vertical, 5 full

-- Asks for the space on each side (percent) and whether to straighten; nil if canceled.
local function askOptions(context)
    local prefs = LrPrefs.prefsForPlugin()
    local props = LrBinding.makePropertyTable(context)
    props.margin = prefs.margin or DEFAULT_MARGIN
    props.straighten = prefs.straighten ~= false

    local f = LrView.osFactory()
    local answer = LrDialogs.presentModalDialog {
        title = TITLE,
        actionVerb = "Crop",
        contents = f:column {
            bind_to_object = props,
            spacing = f:control_spacing(),
            f:static_text { title = "Space before and after the aircraft:" },
            f:row {
                spacing = f:label_spacing(),
                f:slider {
                    value = LrView.bind "margin",
                    min = 0, max = MAX_MARGIN, integral = true, width = 260,
                },
                f:edit_field {
                    value = LrView.bind "margin",
                    min = 0, max = MAX_MARGIN, precision = 0, width_in_digits = 4,
                },
                f:static_text { title = "% of aircraft length" },
            },
            f:static_text { title = "Smaller = tighter crop. Default: " .. DEFAULT_MARGIN .. "%." },
            f:checkbox {
                title = "Straighten tilted photos (Transform > Level)",
                value = LrView.bind "straighten",
            },
        },
    }
    if answer ~= "ok" then return nil end
    local margin = math.floor((tonumber(props.margin) or DEFAULT_MARGIN) + 0.5)
    margin = math.max(0, math.min(MAX_MARGIN, margin))
    prefs.margin = margin
    prefs.straighten = props.straighten and true or false
    return margin, prefs.straighten
end

-- Turns on Level where wanted. Photos with a Transform are also shown whole, because
-- it can leave empty corners outside the current crop that the engine has to see.
-- Returns the settings to put back, by photo. A photo with its own angle is left alone.
local function straighten(catalog, photos, wanted, originals)
    local changes = {}
    for _, photo in ipairs(photos) do
        local s = photo:getDevelopSettings()
        local upright = s.PerspectiveUpright or 0
        if s.EnableTransform == false then upright = 0 end
        local level = wanted and upright == 0
        if (s.CropAngle or 0) == 0 and (level or upright ~= 0) then
            local change = { CropLeft = 0, CropTop = 0, CropRight = 1, CropBottom = 1 }
            local original = {
                CropLeft = s.CropLeft or 0, CropTop = s.CropTop or 0,
                CropRight = s.CropRight or 1, CropBottom = s.CropBottom or 1,
            }
            if level then
                change.EnableTransform, change.PerspectiveUpright = true, LEVEL
                original.EnableTransform = s.EnableTransform ~= false
                original.PerspectiveUpright = s.PerspectiveUpright or 0
            end
            changes[#changes + 1] = { photo = photo, change = change, original = original }
        end
    end
    if #changes == 0 then return end
    Common.write(catalog, "Straighten photos", function()
        for _, item in ipairs(changes) do
            item.photo:applyDevelopSettings(item.change)
        end
    end)
    for _, item in ipairs(changes) do
        originals[item.photo] = item.original
    end
end

local function putBack(catalog, originals)
    if next(originals) == nil then return end
    Common.write(catalog, "Undo straightening", function()
        for photo, settings in pairs(originals) do
            photo:applyDevelopSettings(settings)
        end
    end)
end

local function runEngine(items, folder, state)
    local lines = {}
    for id, item in ipairs(items) do
        lines[#lines + 1] = Common.jobLine(id, item) .. "\t" .. Common.formatNumber(state.margin / 100)
            .. "\t" .. (state.originals[item.photo] and "1" or "0")
    end
    local rows = Common.runEngine("main.py", lines, folder, "The detector")

    local parseNumber = Common.parseNumber
    local results = {}
    for _, fields in ipairs(rows) do
        local result = { reasons = fields[8] or "" }
        if fields[2] == "crop" then
            result.settings = {
                CropLeft = parseNumber(fields[3]),
                CropTop = parseNumber(fields[4]),
                CropRight = parseNumber(fields[5]),
                CropBottom = parseNumber(fields[6]),
                CropAngle = parseNumber(fields[7]),
                CropConstrainAspectRatio = false,
            }
            local s = result.settings
            assert(s.CropLeft and s.CropTop and s.CropRight and s.CropBottom and s.CropAngle,
                "unreadable detector result")
        end
        results[tonumber(fields[1])] = result
    end
    for id = 1, #items do
        assert(results[id], "incomplete detector result")
    end
    return results
end

local function processBatch(catalog, photos, folder, progress, totals, state)
    straighten(catalog, photos, state.straighten, state.originals)
    local rendered, failed = Common.export(photos, folder, progress, 3000)
    if progress:isCanceled() then return end

    local results = #rendered > 0 and runEngine(rendered, folder, state) or {}
    if progress:isCanceled() then return end

    local review = {}
    for _, photo in ipairs(failed) do
        review[#review + 1] = photo
    end
    for id, item in ipairs(rendered) do
        if results[id].reasons ~= "" then
            review[#review + 1] = item.photo
        end
    end

    -- A new collection can only be used after the write that created it.
    if #review > 0 and not state.collection then
        Common.write(catalog, "Create review collection", function()
            state.collection = catalog:createCollection(COLLECTION, nil, true)
        end)
    end

    if #rendered > 0 or #review > 0 then
        Common.write(catalog, TITLE, function() -- one Undo step per batch
            for id, item in ipairs(rendered) do
                local settings = results[id].settings or state.originals[item.photo]
                if settings then
                    item.photo:applyDevelopSettings(settings)
                end
            end
            for _, photo in ipairs(failed) do
                if state.originals[photo] then
                    photo:applyDevelopSettings(state.originals[photo])
                end
            end
            if #review > 0 then
                state.collection:addPhotos(review)
            end
        end)
    end

    state.originals = {} -- all finished
    totals.failed = totals.failed + #failed
    for id = 1, #rendered do
        local result = results[id]
        if not result.settings then
            totals.unchanged = totals.unchanged + 1
        elseif result.reasons ~= "" then
            totals.flagged = totals.flagged + 1
        else
            totals.cropped = totals.cropped + 1
        end
        for reason in result.reasons:gmatch("[^;]+") do
            reason = reason:match("^%s*(.-)%s*$")
            totals.reasons[reason] = (totals.reasons[reason] or 0) + 1
        end
    end
end

local function summary(totals, canceled)
    local lines = {
        "Cropped: " .. totals.cropped,
        "Cropped, needs review: " .. totals.flagged,
        "Not changed, needs review: " .. totals.unchanged,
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
    if canceled then lines[#lines + 1] = "\nCanceled. Remaining photos were not changed." end
    return table.concat(lines, "\n")
end

LrFunctionContext.postAsyncTaskWithContext("Planespotter", function(context)
    LrDialogs.attachErrorDialogToFunctionContext(context)

    if not Common.checkSetUp(TITLE, "rfdetr-seg-small.onnx") then return end

    local catalog = LrApplication.activeCatalog()
    if not catalog:getTargetPhoto() then return end -- else the whole filmstrip is "selected"

    local margin, wantStraight = askOptions(context)
    if not margin then return end

    local folder = Common.join(LrPathUtils.getStandardFilePath("temp"),
        "planespotter-" .. LrUUID.generateUUID())
    LrFileUtils.createAllDirectories(folder)
    context:addCleanupHandler(function()
        Common.clearFolder(folder)
        LrFileUtils.delete(folder)
    end)
    local logPath = Common.logPath
    if LrFileUtils.exists(logPath) then LrFileUtils.delete(logPath) end

    local progress = LrProgressScope { title = TITLE, functionContext = context }
    local totals = { cropped = 0, flagged = 0, unchanged = 0, failed = 0,
        videos = 0, missing = 0, reasons = {} }

    local photos, videos, missing = Common.filterPhotos(catalog:getTargetPhotos())
    totals.videos, totals.missing = videos, missing

    local state = { margin = margin, straighten = wantStraight, originals = {} }
    for first = 1, #photos, BATCH_SIZE do
        if progress:isCanceled() then break end
        progress:setPortionComplete(first - 1, #photos)
        local batch = {}
        for i = first, math.min(first + BATCH_SIZE - 1, #photos) do
            batch[#batch + 1] = photos[i]
        end
        progress:setCaption(string.format("Photos %d-%d of %d", first, first + #batch - 1, #photos))

        local ok, message = LrTasks.pcall(processBatch,
            catalog, batch, folder, progress, totals, state)
        -- After an error or Cancel, photos that were not cropped get their settings back.
        local restored, problem = LrTasks.pcall(putBack, catalog, state.originals)
        state.originals = {}
        if not restored then
            ok, message = false, (ok and "" or tostring(message) .. "\n")
                .. "Straightening could not be undone (" .. tostring(problem)
                .. "). Use Edit > Undo."
        end
        if not ok then
            progress:done()
            LrDialogs.message(TITLE, tostring(message)
                .. "\n\nThis batch and the remaining photos were not cropped."
                .. "\nRun setup.ps1 again if this repeats. Log: " .. logPath
                .. "\n\nBefore the error:\n" .. summary(totals, false), "critical")
            return
        end
        Common.clearFolder(folder)
    end

    local canceled = progress:isCanceled()
    progress:done()
    LrDialogs.message(TITLE, summary(totals, canceled), "info")
end)
