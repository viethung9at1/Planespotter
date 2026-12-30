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
local TITLE = "Crop aircraft"
local REVIEW = "Planespotter - Crop review" -- the set that holds one collection per run
local MAX_SPACE = 100 -- percent of the aircraft's size

local LEVEL = 3 -- PerspectiveUpright: 0 off, 1 auto, 2 guided, 3 level, 4 vertical, 5 full

-- The space around the aircraft, in percent of its length (left, right) or height.
local SIDES = {
    { key = "left", pref = "spaceLeft", label = "Left:", default = 30, of = "length" },
    { key = "right", pref = "spaceRight", label = "Right:", default = 30, of = "length" },
    { key = "up", pref = "spaceUp", label = "Up:", default = 10, of = "height" },
    { key = "down", pref = "spaceDown", label = "Down:", default = 10, of = "height" },
}
local RATIOS = { "16:9", "3:2", "4:3", "5:4", "1:1", "2:1", "21:9", "4:5", "2:3", "9:16" }
local CUSTOM = "custom"
local SEVERAL = {
    { value = "flag", title = "Crop the main aircraft and flag for review" },
    { value = "ignore", title = "Crop the main aircraft, don't flag" },
    { value = "skip", title = "Don't crop (flag for review)" },
}

-- A stored or typed percentage, which may be missing or wrong.
local function whole(value, default)
    value = tonumber(value)
    if not value or value ~= value then value = default end
    return math.max(0, math.min(MAX_SPACE, math.floor(value + 0.5)))
end

local function known(value, choices, default)
    for _, choice in ipairs(choices) do
        if value == choice then return value end
    end
    return default
end

-- A typed side of the custom ratio; nil unless it is a positive number.
local function positive(text)
    local value = Common.parseNumber((tostring(text or ""):gsub(",", ".")))
    if value and value > 0 and value < math.huge then return value end
end

-- "W:H" as the engine reads it, with "." as the decimal mark; nil if not from 1:5 to 5:1.
local function customRatio(width, height)
    local w, h = positive(width), positive(height)
    if not w or not h or w / h < 0.2 - 1e-9 or w / h > 5 + 1e-9 then return nil end
    return (string.format("%g:%g", w, h):gsub(",", "."))
end

local function dialogContents(f, props)
    local sides = { spacing = f:control_spacing(),
        f:static_text { title = "Space around the aircraft, as you see the photo:" } }
    for _, side in ipairs(SIDES) do
        sides[#sides + 1] = f:row {
            spacing = f:label_spacing(),
            f:static_text { title = side.label, width = LrView.share "sideLabel" },
            f:slider {
                value = LrView.bind(side.key),
                min = 0, max = MAX_SPACE, integral = true, width = 260,
            },
            f:edit_field {
                value = LrView.bind(side.key),
                min = 0, max = MAX_SPACE, precision = 0, width_in_digits = 4,
            },
            f:static_text { title = "% of aircraft " .. side.of },
        }
    end

    local items = {}
    for _, ratio in ipairs(RATIOS) do
        items[#items + 1] = { title = ratio, value = ratio }
    end
    items[#items + 1] = { title = "Custom", value = CUSTOM }
    local function customField(key)
        return f:edit_field {
            value = LrView.bind(key), width_in_digits = 5,
            enabled = LrView.bind {
                key = "ratio",
                transform = function(value) return value == CUSTOM end,
            },
        }
    end

    local several = { spacing = f:control_spacing(),
        f:static_text { title = "Photos with several aircraft:" } }
    for _, choice in ipairs(SEVERAL) do
        several[#several + 1] = f:radio_button {
            title = choice.title, value = LrView.bind "several", checked_value = choice.value,
        }
    end

    return f:column {
        bind_to_object = props,
        spacing = f:control_spacing(),
        f:column(sides),
        f:static_text { title = "Smaller = tighter crop. The fuselage stays on the centre line, "
            .. "so Up and Down are the least space." },
        f:row {
            spacing = f:label_spacing(),
            f:static_text { title = "Ratio:" },
            f:popup_menu { items = items, value = LrView.bind "ratio" },
            customField("ratioWidth"),
            f:static_text { title = ":" },
            customField("ratioHeight"),
        },
        f:column(several),
        f:checkbox {
            title = "Straighten tilted photos (Transform > Level)",
            value = LrView.bind "straighten",
        },
    }
end

-- Asks for the crop options; nil if canceled.
local function askOptions(context)
    local prefs = LrPrefs.prefsForPlugin()
    local props = LrBinding.makePropertyTable(context)
    for _, side in ipairs(SIDES) do
        local stored = prefs[side.pref]
        -- earlier versions had one value for the left and the right
        if stored == nil and side.of == "length" then stored = prefs.margin end
        props[side.key] = whole(stored, side.default)
    end
    props.ratio = prefs.ratio == CUSTOM and CUSTOM or known(prefs.ratio, RATIOS, RATIOS[1])
    props.ratioWidth = tostring(prefs.ratioWidth or "7")
    props.ratioHeight = tostring(prefs.ratioHeight or "5")
    props.several = prefs.several == "ignore" and "ignore"
        or prefs.several == "skip" and "skip" or "flag"
    props.straighten = prefs.straighten ~= false

    local f = LrView.osFactory()
    local ratio
    repeat -- again after a wrong custom ratio, with what was typed
        local answer = LrDialogs.presentModalDialog {
            title = TITLE,
            actionVerb = "Crop",
            contents = dialogContents(f, props),
        }
        if answer ~= "ok" then return nil end
        if props.ratio == CUSTOM then
            ratio = customRatio(props.ratioWidth, props.ratioHeight)
            if not ratio then
                LrDialogs.message(TITLE, "The custom ratio needs two numbers above 0, "
                    .. "from 1:5 to 5:1, such as 7 and 5.", "warning")
            end
        else
            ratio = props.ratio
        end
    until ratio

    local options = { ratio = ratio, several = props.several,
        straighten = props.straighten and true or false }
    for _, side in ipairs(SIDES) do
        options[side.key] = whole(props[side.key], side.default)
        prefs[side.pref] = options[side.key]
    end
    prefs.ratio = props.ratio
    prefs.ratioWidth, prefs.ratioHeight = props.ratioWidth, props.ratioHeight
    prefs.several = options.several
    prefs.straighten = options.straighten
    return options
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
    local options, formatNumber = state.options, Common.formatNumber
    local lines = {}
    for id, item in ipairs(items) do
        local fields = { Common.jobLine(id, item) }
        for _, side in ipairs(SIDES) do
            fields[#fields + 1] = formatNumber(options[side.key] / 100)
        end
        fields[#fields + 1] = state.originals[item.photo] and "1" or "0"
        fields[#fields + 1] = options.several
        fields[#fields + 1] = options.ratio
        lines[#lines + 1] = table.concat(fields, "\t")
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
    straighten(catalog, photos, state.options.straighten, state.originals)
    local rendered, failed = Common.export(photos, folder, progress, 3000)
    if progress:isCanceled() then return end

    local results = #rendered > 0 and runEngine(rendered, folder, state) or {}
    if progress:isCanceled() then return end

    local review, notes = {}, {} -- notes: photo and its crop note, false to empty it
    for _, photo in ipairs(failed) do
        review[#review + 1] = photo
        notes[#notes + 1] = { photo, "Not cropped: export failed" }
    end
    for id, item in ipairs(rendered) do
        local result = results[id]
        local note = false
        if result.reasons ~= "" then
            review[#review + 1] = item.photo
            note = (result.settings and "Cropped, check: " or "Not cropped: ") .. result.reasons
        end
        notes[#notes + 1] = { item.photo, note }
    end

    if #review > 0 and not state.collection then
        state.collection = Common.reviewCollection(catalog, REVIEW)
        totals.collection = state.collection:getName()
    end

    if #notes > 0 then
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
            for _, entry in ipairs(notes) do
                entry[1]:setPropertyForPlugin(_PLUGIN, "cropNote", entry[2] or nil)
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
    if totals.collection then
        lines[#lines + 1] = "\nTo check: " .. REVIEW .. " > " .. totals.collection
    end
    if canceled then lines[#lines + 1] = "\nCanceled. Remaining photos were not changed." end
    return table.concat(lines, "\n")
end

LrFunctionContext.postAsyncTaskWithContext("Planespotter", function(context)
    LrDialogs.attachErrorDialogToFunctionContext(context)

    if not Common.checkSetUp(TITLE, "rfdetr-seg-small.onnx") then return end

    local catalog = LrApplication.activeCatalog()
    if not catalog:getTargetPhoto() then return end -- else the whole filmstrip is "selected"

    local options = askOptions(context)
    if not options then return end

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

    local state = { options = options, originals = {} }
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
