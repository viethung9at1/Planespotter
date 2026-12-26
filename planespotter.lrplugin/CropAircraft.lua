local LrApplication = import "LrApplication"
local LrDialogs = import "LrDialogs"
local LrExportSession = import "LrExportSession"
local LrFileUtils = import "LrFileUtils"
local LrFunctionContext = import "LrFunctionContext"
local LrPathUtils = import "LrPathUtils"
local LrProgressScope = import "LrProgressScope"
local LrTasks = import "LrTasks"
local LrUUID = import "LrUUID"

local BATCH_SIZE = 20
local COLLECTION = "Planespotter - Needs review"
local TITLE = "Crop aircraft to 16:9"

local function join(path, ...)
    for _, part in ipairs({ ... }) do
        path = LrPathUtils.child(path, part)
    end
    return path
end

local python = join(_PLUGIN.path, ".venv", "Scripts", "python.exe")
local engine = join(_PLUGIN.path, "engine", "main.py")
local model = join(_PLUGIN.path, "engine", "models", "rfdetr-small.onnx")
local logPath = join(LrPathUtils.getStandardFilePath("temp"), "planespotter.log")

-- The job and result files always use "." whatever the system locale is.
local function formatNumber(value)
    return (string.format("%.10f", value):gsub(",", "."))
end

local function parseNumber(text)
    return tonumber(text) or tonumber((text:gsub("%.", ",")))
end

local function clearFolder(folder)
    local files = {}
    for path in LrFileUtils.directoryEntries(folder) do
        files[#files + 1] = path
    end
    for _, path in ipairs(files) do
        LrFileUtils.delete(path)
    end
end

-- Temporary JPEGs of the photos as currently cropped.
local function export(photos, folder, progress)
    local session = LrExportSession {
        photosToExport = photos,
        exportSettings = {
            LR_export_destinationType = "specificFolder",
            LR_export_destinationPathPrefix = folder,
            LR_export_useSubfolder = false,
            LR_collisionHandling = "rename",
            LR_renamingTokensOn = false,
            LR_format = "JPEG",
            LR_jpeg_quality = 0.85,
            LR_jpeg_useLimitSize = false,
            LR_export_colorSpace = "sRGB",
            LR_size_doConstrain = true,
            LR_size_doNotEnlarge = true,
            LR_size_resizeType = "wh",
            LR_size_maxWidth = 3000,
            LR_size_maxHeight = 3000,
            LR_size_units = "pixels",
            LR_useWatermark = false,
            LR_outputSharpeningOn = false,
            LR_minimizeEmbeddedMetadata = true,
            LR_removeLocationMetadata = true,
            LR_reimportExportedPhoto = false,
            LR_export_postProcessing = "doNothing",
        },
    }
    local rendered, failed = {}, {}
    for _, rendition in session:renditions() do
        if progress:isCanceled() then
            rendition:skipRender()
        else
            local success, pathOrMessage = rendition:waitForRender()
            if success then
                rendered[#rendered + 1] = { photo = rendition.photo, path = pathOrMessage }
            else
                failed[#failed + 1] = rendition.photo
            end
        end
    end
    return rendered, failed
end

local function jobLine(id, item)
    local photo = item.photo
    local settings = photo:getDevelopSettings()
    local size = photo:getRawMetadata("dimensions") or {}
    return table.concat({
        tostring(id),
        item.path,
        settings.orientation or "",
        formatNumber(size.width or 0),
        formatNumber(size.height or 0),
        formatNumber(settings.CropLeft or 0),
        formatNumber(settings.CropTop or 0),
        formatNumber(settings.CropRight or 1),
        formatNumber(settings.CropBottom or 1),
        formatNumber(settings.CropAngle or 0),
    }, "\t")
end

local function runEngine(items, folder)
    local jobPath = join(folder, "job.tsv")
    local resultPath = join(folder, "result.tsv")
    local lines = {}
    for id, item in ipairs(items) do
        lines[#lines + 1] = jobLine(id, item)
    end
    local job = assert(io.open(jobPath, "wb"))
    job:write(table.concat(lines, "\n"), "\n")
    job:close()

    -- cmd.exe strips one outer pair of quotes, hence the extra pair.
    local command = string.format('""%s" "%s" "%s" "%s" >> "%s" 2>&1"',
        python, engine, jobPath, resultPath, logPath)
    local status = LrTasks.execute(command)
    local file = status == 0 and io.open(resultPath, "rb")
    if not file then
        error("The detector failed (exit code " .. tostring(status) .. ").", 0)
    end
    local text = file:read("*a")
    file:close()

    local results = {}
    for line in text:gmatch("[^\r\n]+") do
        local fields = {}
        for field in (line .. "\t"):gmatch("([^\t]*)\t") do
            fields[#fields + 1] = field
        end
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

local function write(catalog, name, action)
    local status = catalog:withWriteAccessDo(name, action, { timeout = 60 })
    if status ~= "executed" then
        error("The catalog is busy; the changes were not saved.", 0)
    end
end

local function processBatch(catalog, photos, folder, progress, totals, state)
    local rendered, failed = export(photos, folder, progress)
    if progress:isCanceled() then return end

    local results = #rendered > 0 and runEngine(rendered, folder) or {}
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
        write(catalog, "Create review collection", function()
            state.collection = catalog:createCollection(COLLECTION, nil, true)
        end)
    end

    if #rendered > 0 or #review > 0 then
        write(catalog, TITLE, function() -- one Undo step per batch
            for id, item in ipairs(rendered) do
                if results[id].settings then
                    item.photo:applyDevelopSettings(results[id].settings)
                end
            end
            if #review > 0 then
                state.collection:addPhotos(review)
            end
        end)
    end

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

    if not (LrFileUtils.exists(python) and LrFileUtils.exists(model)) then
        LrDialogs.message(TITLE, "Planespotter is not set up. Run setup.ps1, then try again.\n\n"
            .. "Missing: " .. (LrFileUtils.exists(python) and model or python), "critical")
        return
    end

    local catalog = LrApplication.activeCatalog()
    if not catalog:getTargetPhoto() then return end -- else the whole filmstrip is "selected"

    local folder = join(LrPathUtils.getStandardFilePath("temp"),
        "planespotter-" .. LrUUID.generateUUID())
    LrFileUtils.createAllDirectories(folder)
    context:addCleanupHandler(function()
        clearFolder(folder)
        LrFileUtils.delete(folder)
    end)
    if LrFileUtils.exists(logPath) then LrFileUtils.delete(logPath) end

    local progress = LrProgressScope { title = TITLE, functionContext = context }
    local totals = { cropped = 0, flagged = 0, unchanged = 0, failed = 0,
        videos = 0, missing = 0, reasons = {} }

    local photos = {}
    for _, photo in ipairs(catalog:getTargetPhotos()) do
        if photo:getRawMetadata("isVideo") then
            totals.videos = totals.videos + 1
        elseif not LrFileUtils.exists(photo:getRawMetadata("path")) then
            totals.missing = totals.missing + 1
        else
            photos[#photos + 1] = photo
        end
    end

    local state = {}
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
        if not ok then
            progress:done()
            LrDialogs.message(TITLE, tostring(message)
                .. "\n\nThis batch and the remaining photos were not changed."
                .. "\nRun setup.ps1 again if this repeats. Log: " .. logPath
                .. "\n\nBefore the error:\n" .. summary(totals, false), "critical")
            return
        end
        clearFolder(folder)
    end

    local canceled = progress:isCanceled()
    progress:done()
    LrDialogs.message(TITLE, summary(totals, canceled), "info")
end)
