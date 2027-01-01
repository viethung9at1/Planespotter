local LrApplication = import "LrApplication"
local LrApplicationView = import "LrApplicationView"
local LrBinding = import "LrBinding"
local LrDate = import "LrDate"
local LrDevelopController = import "LrDevelopController"
local LrDialogs = import "LrDialogs"
local LrFileUtils = import "LrFileUtils"
local LrFunctionContext = import "LrFunctionContext"
local LrPrefs = import "LrPrefs"
local LrProgressScope = import "LrProgressScope"
local LrTasks = import "LrTasks"
local LrView = import "LrView"

local Common = require "Common"
local Denoise = require "Denoise"
local Presence = require "Presence"

local TITLE = "Apply Auto color"
local REVIEW = "Planespotter - Color review" -- the set that holds one collection per run
local STALE_AFTER = 600 -- seconds; an older "running" mark is left over from a crash
local STEP = 0.25 -- seconds between checks
local OPEN_TIMEOUT, OPEN_MINIMUM, OPEN_STABLE = 30, 2, 1 -- seconds
local AUTO_TIMEOUT = 10
local BATCH_SIZE = 20 -- photos per export and Undo step of Texture, Clarity and Dehaze

-- What Lightroom's Auto button for tone changes. `pref` remembers the tick.
local TONE_SLIDERS = {
    { key = "Exposure2012", label = "Exposure", pref = "autoToneExposure" },
    { key = "Contrast2012", label = "Contrast", pref = "autoToneContrast" },
    { key = "Highlights2012", label = "Highlights", pref = "autoToneHighlights" },
    { key = "Shadows2012", label = "Shadows", pref = "autoToneShadows" },
    { key = "Whites2012", label = "Whites", pref = "autoToneWhites" },
    { key = "Blacks2012", label = "Blacks", pref = "autoToneBlacks" },
    { key = "Vibrance", label = "Vibrance", pref = "autoToneVibrance" },
    { key = "Saturation", label = "Saturation", pref = "autoToneSaturation" },
}
local TONE_COLUMNS = 4 -- tick boxes per row in the dialog

-- Asks what to do; nil if canceled.
local function askOptions(context)
    local prefs = LrPrefs.prefsForPlugin()
    local canDenoise = Denoise.available()
    local props = LrBinding.makePropertyTable(context)
    props.autoTone = prefs.autoTone ~= false
    for _, slider in ipairs(TONE_SLIDERS) do
        props[slider.pref] = prefs[slider.pref] ~= false
    end
    props.autoWhiteBalance = prefs.autoWhiteBalance ~= false
    props.autoDenoise = prefs.autoDenoise ~= false
    for i, band in ipairs(Denoise.BANDS) do
        props["denoiseAmount" .. i] = Denoise.clampAmount(prefs["denoiseAmount" .. i], band.amount)
    end
    for i, slider in ipairs(Presence.SLIDERS) do
        props[slider.pref] = prefs[slider.pref] ~= false
        props["presenceLimit" .. i] = Denoise.clampAmount(prefs["presenceLimit" .. i], slider.limit)
    end
    props.presenceMode = prefs.presenceMode == "all" and "all" or "object"

    local f = LrView.osFactory()
    local rows = {
        bind_to_object = props,
        spacing = f:control_spacing(),
        f:checkbox { title = "Auto tone, for these sliders:", value = LrView.bind "autoTone" },
    }
    for first = 1, #TONE_SLIDERS, TONE_COLUMNS do
        local row = { spacing = f:label_spacing() }
        for i = first, math.min(first + TONE_COLUMNS - 1, #TONE_SLIDERS) do
            row[#row + 1] = f:checkbox {
                title = TONE_SLIDERS[i].label,
                value = LrView.bind(TONE_SLIDERS[i].pref),
                enabled = LrView.bind "autoTone",
                width = LrView.share "tone",
            }
        end
        rows[#rows + 1] = f:row(row)
    end
    rows[#rows + 1] = f:checkbox {
        title = "Auto white balance",
        value = LrView.bind "autoWhiteBalance",
    }
    if canDenoise then
        rows[#rows + 1] = f:checkbox {
            title = "AI Denoise on raw photos, strength from ISO and edits",
            value = LrView.bind "autoDenoise",
        }
        rows[#rows + 1] = f:static_text { title = "Amount by effective ISO (0 = off):" }
        for i, band in ipairs(Denoise.BANDS) do
            rows[#rows + 1] = f:row {
                spacing = f:label_spacing(),
                f:static_text { title = band.label, width = LrView.share "band" },
                f:edit_field {
                    value = LrView.bind("denoiseAmount" .. i),
                    enabled = LrView.bind "autoDenoise",
                    min = 0, max = 100, precision = 0, width_in_digits = 4,
                },
            }
        end
    end
    rows[#rows + 1] = f:static_text {
        title = "Texture, Clarity and Dehaze, chosen from how the photo looks:",
    }
    rows[#rows + 1] = f:radio_button {
        title = "Concentrate on object (aircraft)",
        value = LrView.bind "presenceMode", checked_value = "object",
    }
    rows[#rows + 1] = f:radio_button {
        title = "Everything else (landscape and so on)",
        value = LrView.bind "presenceMode", checked_value = "all",
    }
    for i, slider in ipairs(Presence.SLIDERS) do
        rows[#rows + 1] = f:row {
            spacing = f:label_spacing(),
            f:checkbox {
                title = "Auto " .. slider.label .. ", at most:",
                value = LrView.bind(slider.pref),
                width = LrView.share "band",
            },
            f:edit_field {
                value = LrView.bind("presenceLimit" .. i),
                enabled = LrView.bind(slider.pref),
                min = 0, max = 100, precision = 0, width_in_digits = 4,
            },
        }
    end
    rows[#rows + 1] = f:push_button {
        title = "Reset to defaults",
        action = function()
            props.autoTone, props.autoWhiteBalance, props.autoDenoise = true, true, true
            for _, slider in ipairs(TONE_SLIDERS) do
                props[slider.pref] = true
            end
            for i, band in ipairs(Denoise.BANDS) do
                props["denoiseAmount" .. i] = band.amount
            end
            for i, slider in ipairs(Presence.SLIDERS) do
                props[slider.pref] = true
                props["presenceLimit" .. i] = slider.limit
            end
            props.presenceMode = "object"
        end,
    }
    rows[#rows + 1] = f:static_text {
        title = "For Auto and Denoise, Lightroom switches to Develop and goes through the photos\n"
            .. "one at a time. Leave it alone until the summary appears.",
    }

    local answer = LrDialogs.presentModalDialog {
        title = TITLE,
        actionVerb = "Apply",
        contents = f:column(rows),
    }
    if answer ~= "ok" then return nil end

    local options = {
        tone = false,
        toneTicked = {}, -- by setting name
        whiteBalance = props.autoWhiteBalance and true or false,
        denoise = false,
        amounts = {},
        presence = false,
        limits = {}, -- 0 = leave that slider alone
        presenceMode = props.presenceMode, -- "object" or "all"
    }
    prefs.autoTone = props.autoTone and true or false
    prefs.autoWhiteBalance = options.whiteBalance
    prefs.presenceMode = options.presenceMode
    for _, slider in ipairs(TONE_SLIDERS) do
        local ticked = props[slider.pref] and true or false
        prefs[slider.pref] = ticked
        options.toneTicked[slider.key] = ticked
        options.tone = options.tone or (prefs.autoTone and ticked)
    end
    for i, slider in ipairs(Presence.SLIDERS) do
        local ticked = props[slider.pref] and true or false
        local limit = Denoise.clampAmount(props["presenceLimit" .. i], slider.limit)
        prefs[slider.pref], prefs["presenceLimit" .. i] = ticked, limit
        options.limits[i] = ticked and limit or 0
        options.presence = options.presence or options.limits[i] > 0
    end
    -- On an older Lightroom the remembered Denoise choices are left as they are.
    if canDenoise then
        options.denoise = props.autoDenoise and true or false
        prefs.autoDenoise = options.denoise
        for i, band in ipairs(Denoise.BANDS) do
            options.amounts[i] = Denoise.clampAmount(props["denoiseAmount" .. i], band.amount)
            prefs["denoiseAmount" .. i] = options.amounts[i]
        end
    end
    return options
end

-- Whether a ticked tone slider already has a value.
local function toneAdjusted(settings, ticked)
    for _, slider in ipairs(TONE_SLIDERS) do
        if ticked[slider.key] and (settings[slider.key] or 0) ~= 0 then return true end
    end
    return false
end

-- The tone sliders that differ from `before`, with their old values. With `ticked`, only
-- those that are not ticked.
local function toneChanges(before, settings, ticked)
    local changes = {}
    for _, slider in ipairs(TONE_SLIDERS) do
        local old = before[slider.key] or 0
        if (settings[slider.key] or 0) ~= old and not (ticked and ticked[slider.key]) then
            changes[slider.key] = old
        end
    end
    return changes
end

local function asShot(settings)
    return (settings.WhiteBalance or "As Shot") == "As Shot"
end

-- What to do with a photo, decided without opening it. Counts what is left out, and
-- flags what is a problem.
local function plan(photo, options, totals, flag)
    local settings = photo:getDevelopSettings()
    local todo = { tone = options.tone, whiteBalance = options.whiteBalance }

    if options.tone or options.whiteBalance then
        if options.tone and toneAdjusted(settings, options.toneTicked) then
            todo.tone, todo.whiteBalance = false, false
            totals.adjusted = totals.adjusted + 1
        elseif Common.oldProcess(settings) then
            todo.tone, todo.whiteBalance = false, false
            totals.oldProcess = totals.oldProcess + 1
            flag(photo, "old process version")
        elseif options.whiteBalance and not asShot(settings) then
            todo.whiteBalance = false
            totals.manualWhiteBalance = totals.manualWhiteBalance + 1
        end
    end

    if options.denoise then
        local format = photo:getRawMetadata("fileFormat")
        local iso = photo:getRawMetadata("isoSpeedRating")
        local raw = format == "RAW" or format == "DNG"
        local enhanced = Denoise.hasEnhance(settings)
        if not raw or not iso or iso <= 0 or enhanced then
            totals.notPossible = totals.notPossible + 1
            if not enhanced then
                if not iso or iso <= 0 then
                    if raw then flag(photo, "Denoise not possible, no ISO") end
                elseif Denoise.amountFor(iso, settings, options.amounts) > 0 then
                    flag(photo, "Denoise not possible, not raw")
                end
            end
        -- Auto tone changes the amount, so then it is worked out afterwards.
        elseif not todo.tone and Denoise.amountFor(iso, settings, options.amounts) == 0 then
            totals.notNeeded = totals.notNeeded + 1
        else
            todo.iso = iso
        end
    end
    return todo
end

local function isCurrent(catalog, photo)
    return LrApplicationView.getCurrentModuleName() == "develop"
        and catalog:getTargetPhoto() == photo
end

local function panelState()
    if not Denoise.available() then return {} end -- older versions may not have the function
    return LrDevelopController.getEnhancePanelState() or {}
end

-- False while Develop still shows the values of the previous photo.
local function showsPhoto(photo, state)
    local settings = photo:getDevelopSettings()
    if state.denoiseState and not Denoise.hasEnhance(settings) then return false end
    local shown = LrDevelopController.getValue("Exposure")
    return not shown or not settings.Exposure2012
        or math.abs(shown - settings.Exposure2012) < 0.01
end

-- Selects the photo in Develop and waits until it has really loaded: Develop still shows
-- the previous photo for a moment, so it has to match this one and stop changing first.
local function open(catalog, photo)
    if LrApplicationView.getCurrentModuleName() ~= "develop" then
        LrApplicationView.switchToModule("develop")
    end
    catalog:setSelectedPhotos(photo, {})

    local waited, stable, last = 0, 0, nil
    while waited < OPEN_TIMEOUT do
        LrTasks.sleep(STEP)
        waited = waited + STEP
        if isCurrent(catalog, photo) then
            local state = panelState()
            local key = tostring(state.denoiseEnabled) .. "/" .. tostring(state.denoiseState)
                .. "/" .. tostring(state.denoiseAmount)
            if key == last and showsPhoto(photo, state) then
                stable = stable + STEP
            else
                stable, last = 0, key
            end
            if stable >= OPEN_STABLE and waited >= OPEN_MINIMUM then return end
        else
            stable, last = 0, nil
        end
    end
    error("Develop did not finish loading " .. photo:getFormattedMetadata("fileName") .. ".", 0)
end

-- The controller acts on whatever is open, so check right before each call.
local function ensureOpen(catalog, photo, todo)
    if isCurrent(catalog, photo) then return end
    if not todo.reopened then
        todo.reopened = true
        open(catalog, photo)
        if isCurrent(catalog, photo) then return end
    end
    error("Another photo was selected while working on "
        .. photo:getFormattedMetadata("fileName") .. ".", 0)
end

-- Waits until the photo's settings pass the test; false if they never do.
local function waitFor(photo, test)
    local waited = 0
    while not test(photo:getDevelopSettings()) do
        if waited >= AUTO_TIMEOUT then return false end
        LrTasks.sleep(STEP)
        waited = waited + STEP
    end
    return true
end

-- Lightroom's Auto always sets all tone sliders, so the unticked ones are put back.
local function restoreUnticked(catalog, photo, before, ticked)
    local changes = toneChanges(before, photo:getDevelopSettings(), ticked)
    if not next(changes) then return end
    Common.write(catalog, "Keep unticked sliders", function()
        photo:applyDevelopSettings(changes)
    end)
    if not waitFor(photo, function(settings)
        return not next(toneChanges(before, settings, ticked))
    end) then
        error("Lightroom did not put back the sliders that are not ticked.", 0)
    end
end

local function processPhoto(catalog, photo, options, totals, session, progress, caption, flag)
    local todo = plan(photo, options, totals, flag)
    if not (todo.tone or todo.whiteBalance or todo.iso) then return end

    session.opened = true
    open(catalog, photo)

    local applied, noEffect = false, false
    local function auto(action, test)
        ensureOpen(catalog, photo, todo)
        action()
        if waitFor(photo, test) then
            applied = true
        else
            noEffect = true
        end
    end
    -- Tone first, then white balance: the order that was tried in Lightroom.
    if todo.tone then
        local before = photo:getDevelopSettings()
        auto(LrDevelopController.setAutoTone, function(settings)
            return next(toneChanges(before, settings)) ~= nil
        end)
        restoreUnticked(catalog, photo, before, options.toneTicked)
    end
    if todo.whiteBalance then
        auto(LrDevelopController.setAutoWhiteBalance, function(settings)
            return not asShot(settings)
        end)
    end
    if applied then totals.applied = totals.applied + 1 end
    if noEffect then
        totals.noEffect = totals.noEffect + 1
        flag(photo, "Auto had no effect")
    end

    if not todo.iso then return end
    local amount = Denoise.amountFor(todo.iso, photo:getDevelopSettings(), options.amounts)
    if amount == 0 then
        totals.notNeeded = totals.notNeeded + 1
        return
    end
    ensureOpen(catalog, photo, todo)
    if panelState().denoiseEnabled == false then
        totals.notPossible = totals.notPossible + 1
        flag(photo, "Denoise not possible, unavailable for this photo")
        return
    end
    progress:setCaption(caption .. ": Denoise")
    Denoise.apply(photo, amount)
    totals.denoised = totals.denoised + 1
end

-- The last step, on the photos as Auto and Denoise left them. `done` of `total` is the
-- progress made before it. Marks in `finished` the photos it gets through. Returns the
-- error message if it failed.
local function addPresence(context, catalog, photos, limits, mode, totals, progress, done, total,
    flag, finished)
    local prefs = LrPrefs.prefsForPlugin()
    local folder = Common.tempFolder(context)
    for first = 1, #photos, BATCH_SIZE do
        if progress:isCanceled() then return end
        prefs.autoColorRunning = LrDate.currentTime()
        progress:setPortionComplete(done + first - 1, total)
        local batch = {}
        for i = first, math.min(first + BATCH_SIZE - 1, #photos) do
            batch[#batch + 1] = photos[i]
        end
        progress:setCaption(string.format("Photos %d-%d of %d: %s",
            first, first + #batch - 1, #photos, Presence.names(limits)))

        -- Plain pcall cannot yield.
        local ok, result = LrTasks.pcall(Presence.processBatch,
            catalog, batch, limits, mode, folder, progress, totals, flag)
        if not ok then
            for i = first, #photos do
                flag(photos[i], Presence.names(limits) .. " not finished")
            end
            return tostring(result)
        end
        if result then
            for _, photo in ipairs(batch) do
                finished[photo.localIdentifier] = true
            end
        end
        Common.clearFolder(folder)
    end
end

-- Writes the Color note of each photo with something to check, empties the note of the
-- other `finished` ones, and puts the former in this run's review collection, which it
-- returns. One Undo step. `checks` holds the reasons by photo.localIdentifier.
local function record(catalog, photos, checks, finished)
    local review, notes = {}, {}
    for _, photo in ipairs(photos) do
        local reasons = checks[photo.localIdentifier]
        if reasons then
            review[#review + 1] = photo
            notes[#notes + 1] = { photo, "Check: " .. table.concat(reasons, "; ") }
        elseif finished[photo.localIdentifier] then
            notes[#notes + 1] = { photo, false }
        end
    end
    if #notes == 0 then return end

    local collection
    if #review > 0 then collection = Common.reviewCollection(catalog, REVIEW) end
    Common.write(catalog, TITLE, function()
        for _, entry in ipairs(notes) do
            entry[1]:setPropertyForPlugin(_PLUGIN, "colorNote", entry[2] or nil)
        end
        if collection then collection:addPhotos(review) end
    end)
    return collection
end

-- The summary's part about review. `saved` and `result` are what `record` came back with.
local function reviewLines(checks, saved, result)
    local number, counts = 0, {}
    for _, reasons in pairs(checks) do
        number = number + 1
        for _, reason in ipairs(reasons) do
            counts[reason] = (counts[reason] or 0) + 1
        end
    end
    local lines = { "Needs review: " .. number }
    local reasons = {}
    for reason, count in pairs(counts) do
        reasons[#reasons + 1] = "  " .. reason .. ": " .. count
    end
    if #reasons > 0 then
        table.sort(reasons)
        lines[#lines + 1] = "\nReview reasons:\n" .. table.concat(reasons, "\n")
    end
    if not saved then
        lines[#lines + 1] = "\nCOULD NOT SAVE the Color notes and review collection: "
            .. tostring(result)
    elseif result then
        lines[#lines + 1] = "\nTo check: " .. REVIEW .. " > " .. result:getName()
    end
    return table.concat(lines, "\n")
end

local function summary(totals, options, canceled, review)
    local lines = {}
    local presence = Presence.names(options.limits)
    local function add(label, count, always)
        if always or count > 0 then lines[#lines + 1] = label .. ": " .. count end
    end
    add("Auto applied", totals.applied, options.tone or options.whiteBalance)
    add("Auto skipped, already adjusted", totals.adjusted)
    add("Auto skipped, old process version", totals.oldProcess)
    add("Manual white balance kept", totals.manualWhiteBalance)
    add("Auto had no effect", totals.noEffect)
    add("Denoised", totals.denoised, options.denoise)
    add("Denoise not needed", totals.notNeeded)
    add("Denoise not possible or already on", totals.notPossible)
    add(presence .. " set", totals.presenceSet, options.presence)
    add(presence .. " already set by you", totals.presenceKept)
    add(presence .. " skipped, old process version", totals.presenceOld)
    add(presence .. ", no change needed", totals.presenceNotNeeded)
    add("No sure aircraft found, " .. presence .. " unchanged", totals.noAircraft)
    add("Could not be analysed or exported", totals.notAnalysed)
    add("Videos skipped", totals.videos)
    add("Missing originals skipped", totals.missing)
    lines[#lines + 1] = review
    if canceled then
        -- With the last step, photos can be done by Auto and Denoise but not by it.
        lines[#lines + 1] = options.presence
            and "\nCanceled. Photos already done keep their settings.\n"
                .. "Run the command again to do the rest."
            or "\nCanceled. Remaining photos were not changed."
    end
    return table.concat(lines, "\n")
end

LrFunctionContext.postAsyncTaskWithContext("PlanespotterAutoColor", function(context)
    LrDialogs.attachErrorDialogToFunctionContext(context)

    local catalog = LrApplication.activeCatalog()
    if not catalog:getTargetPhoto() then return end -- else the whole filmstrip is "selected"

    -- Two runs at once would change each other's selection.
    local prefs = LrPrefs.prefsForPlugin()
    local started = prefs.autoColorRunning
    if started and LrDate.currentTime() - started < STALE_AFTER then
        LrDialogs.message(TITLE, "This command is already running. Wait for it to finish.", "info")
        return
    end
    prefs.autoColorRunning = LrDate.currentTime()
    context:addCleanupHandler(function()
        prefs.autoColorRunning = nil
    end)

    local options = askOptions(context)
    if not options then return end
    local develops = options.tone or options.whiteBalance or options.denoise
    if not (develops or options.presence) then
        LrDialogs.message(TITLE, "Nothing is ticked, or every highest amount is 0, so nothing was changed.", "info")
        return
    end
    if options.presence then
        -- Before anything is changed; the other steps work without Python.
        if not Common.checkSetUp(TITLE, nil, options.presenceMode == "all") then return end
        if LrFileUtils.exists(Common.logPath) then LrFileUtils.delete(Common.logPath) end
    end

    local originalModule = LrApplicationView.getCurrentModuleName()
    local originalActive = catalog:getTargetPhoto()
    local originalSelection = catalog:getTargetPhotos()

    local progress = LrProgressScope { title = TITLE, functionContext = context }
    local totals = { applied = 0, adjusted = 0, oldProcess = 0, manualWhiteBalance = 0,
        noEffect = 0, denoised = 0, notNeeded = 0, notPossible = 0, presenceSet = 0,
        presenceKept = 0, presenceOld = 0, presenceNotNeeded = 0, noAircraft = 0, notAnalysed = 0 }
    local photos, videos, missing = Common.filterPhotos(originalSelection)
    totals.videos, totals.missing = videos, missing

    -- Each of the two parts that runs gets an equal share of the progress bar.
    local developCount = develops and #photos or 0
    local total = developCount + (options.presence and #photos or 0)

    -- Reasons to review, and the photos that every step is through with; both by
    -- photo.localIdentifier.
    local checks, finished = {}, {}
    local function flag(photo, reason)
        local list = checks[photo.localIdentifier] or {}
        checks[photo.localIdentifier] = list
        for _, known in ipairs(list) do
            if known == reason then return end
        end
        list[#list + 1] = reason
    end

    local session = { opened = false }
    local failure
    for i, photo in ipairs(develops and photos or {}) do
        if progress:isCanceled() then break end
        prefs.autoColorRunning = LrDate.currentTime()
        progress:setPortionComplete(i - 1, total)
        local caption = string.format("Photo %d of %d", i, #photos)
        progress:setCaption(caption)

        -- Plain pcall cannot yield.
        local ok, message = LrTasks.pcall(processPhoto,
            catalog, photo, options, totals, session, progress, caption, flag)
        if ok then
            if not options.presence then finished[photo.localIdentifier] = true end
        else
            flag(photo, "the run stopped here, may be partly done")
            failure = "Stopped at " .. photo:getFormattedMetadata("fileName") .. ".\n"
                .. tostring(message)
            break
        end
    end

    -- Not in a cleanup handler, because these calls may yield.
    if session.opened then
        LrTasks.pcall(function()
            catalog:setSelectedPhotos(originalActive, originalSelection)
        end)
        LrTasks.pcall(function()
            LrApplicationView.switchToModule(originalModule)
        end)
    end

    local presenceFailure
    if options.presence and not failure and not progress:isCanceled() then
        presenceFailure = addPresence(context, catalog, photos, options.limits,
            options.presenceMode, totals, progress, developCount, total, flag, finished)
    end

    local canceled = progress:isCanceled()
    progress:done()

    -- Also after an error, so that what was found is not lost.
    local review = reviewLines(checks,
        LrTasks.pcall(record, catalog, photos, checks, finished))

    if failure then
        LrDialogs.message(TITLE, failure
            .. "\n\nThe remaining photos were not changed. That photo may be partly done."
            .. (options.presence and "\nThe step for " .. Presence.names(options.limits)
                .. " has not started." or "")
            .. "\n\nBefore the error:\n" .. summary(totals, options, false, review), "critical")
        return
    end
    if presenceFailure then
        LrDialogs.message(TITLE, presenceFailure
            .. (develops and "\n\nAuto and Denoise are finished and kept." or "\n")
            .. "\nNot finished on this batch and the remaining photos: "
            .. Presence.names(options.limits) .. "."
            .. "\nRun setup.ps1 again if this repeats. Log: " .. Common.logPath
            .. "\n\nBefore the error:\n" .. summary(totals, options, false, review), "critical")
        return
    end
    LrDialogs.message(TITLE, summary(totals, options, canceled, review), "info")
end)
