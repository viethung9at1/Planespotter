-- Helpers shared by the menu commands.
local LrDate = import "LrDate"
local LrDialogs = import "LrDialogs"
local LrExportSession = import "LrExportSession"
local LrFileUtils = import "LrFileUtils"
local LrPathUtils = import "LrPathUtils"
local LrTasks = import "LrTasks"
local LrUUID = import "LrUUID"

local Common = {}

function Common.join(path, ...)
    for _, part in ipairs({ ... }) do
        path = LrPathUtils.child(path, part)
    end
    return path
end

local python = Common.join(_PLUGIN.path, ".venv", "Scripts", "python.exe")
local model = Common.join(_PLUGIN.path, "engine", "models", "rfdetr-small.onnx")
Common.logPath = Common.join(LrPathUtils.getStandardFilePath("temp"), "planespotter.log")

-- The job and result files always use "." whatever the system locale is.
function Common.formatNumber(value)
    return (string.format("%.10f", value):gsub(",", "."))
end

function Common.parseNumber(text)
    return tonumber(text) or tonumber((text:gsub("%.", ",")))
end

-- Whether the photo still uses the sliders from before process version 2012 (6.7).
function Common.oldProcess(settings)
    local version = settings.ProcessVersion and Common.parseNumber(tostring(settings.ProcessVersion))
    return version ~= nil and version < 6.7
end

function Common.clearFolder(folder)
    local files = {}
    for path in LrFileUtils.directoryEntries(folder) do
        files[#files + 1] = path
    end
    for _, path in ipairs(files) do
        LrFileUtils.delete(path)
    end
end

-- Shows a message and returns false if setup.ps1 has not been run.
-- `extra` is a further file in engine/models that the command needs, or a list of them.
-- `noDetector` is for a command that does not look at pictures.
function Common.checkSetUp(title, extra, noDetector)
    local needed = { python }
    if not noDetector then needed[2] = model end
    if type(extra) == "string" then extra = { extra } end
    for _, file in ipairs(extra or {}) do
        needed[#needed + 1] = Common.join(_PLUGIN.path, "engine", "models", file)
    end
    for _, path in ipairs(needed) do
        if not LrFileUtils.exists(path) then
            LrDialogs.message(title, "Planespotter is not set up. Run setup.ps1, then try again.\n\n"
                .. "Missing: " .. path, "critical")
            return false
        end
    end
    return true
end

-- The photos that can be exported, and how many videos and missing files were left out.
function Common.filterPhotos(selected)
    local photos, videos, missing = {}, 0, 0
    for _, photo in ipairs(selected) do
        if photo:getRawMetadata("isVideo") then
            videos = videos + 1
        elseif not LrFileUtils.exists(photo:getRawMetadata("path")) then
            missing = missing + 1
        else
            photos[#photos + 1] = photo
        end
    end
    return photos, videos, missing
end

-- Temporary JPEGs of the photos as currently cropped.
function Common.export(photos, folder, progress, maxSize)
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
            LR_size_maxWidth = maxSize,
            LR_size_maxHeight = maxSize,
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

-- One exported photo and its crop, as the engine reads it.
function Common.jobLine(id, item)
    local photo = item.photo
    local settings = photo:getDevelopSettings()
    local size = photo:getRawMetadata("dimensions") or {}
    local formatNumber = Common.formatNumber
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

-- Runs engine/<script> on the job lines and returns the result rows as lists of fields.
-- `name` starts the error message if it fails.
function Common.runEngine(script, lines, folder, name)
    local jobPath = Common.join(folder, "job.tsv")
    local resultPath = Common.join(folder, "result.tsv")
    local job = assert(io.open(jobPath, "wb"))
    job:write(table.concat(lines, "\n"), "\n")
    job:close()

    -- cmd.exe strips one outer pair of quotes, hence the extra pair.
    local command = string.format('""%s" "%s" "%s" "%s" >> "%s" 2>&1"',
        python, Common.join(_PLUGIN.path, "engine", script), jobPath, resultPath, Common.logPath)
    local status = LrTasks.execute(command)
    local file = status == 0 and io.open(resultPath, "rb")
    if not file then
        error(name .. " failed (exit code " .. tostring(status) .. ").", 0)
    end
    local text = file:read("*a")
    file:close()

    local rows = {}
    for line in text:gmatch("[^\r\n]+") do
        local fields = {}
        for field in (line .. "\t"):gmatch("([^\t]*)\t") do
            fields[#fields + 1] = field
        end
        rows[#rows + 1] = fields
    end
    return rows
end

function Common.write(catalog, name, action)
    local status = catalog:withWriteAccessDo(name, action, { timeout = 60 })
    if status ~= "executed" then
        error("The catalog is busy; the changes were not saved.", 0)
    end
end

-- A new review collection for one run, named by date and time, in the collection set
-- `name` inside `parent` (nil = at the top). The set and the collection are made in
-- writes of their own, as a new one can only be used after the write that created it.
function Common.reviewCollection(catalog, name, parent)
    local set, collection
    Common.write(catalog, "Create review collection", function()
        set = catalog:createCollectionSet(name, parent, true)
    end)
    assert(set, "Lightroom did not create the collection set.")
    local time = LrDate.timeToUserFormat(LrDate.currentTime(), "%Y-%m-%d %H.%M.%S")
    Common.write(catalog, "Create review collection", function()
        collection = catalog:createCollection(time, set, true)
    end)
    assert(collection, "Lightroom did not create the collection.")
    return collection
end

-- A new temporary folder, removed when the task ends.
function Common.tempFolder(context)
    local folder = Common.join(LrPathUtils.getStandardFilePath("temp"),
        "planespotter-" .. LrUUID.generateUUID())
    LrFileUtils.createAllDirectories(folder)
    context:addCleanupHandler(function()
        Common.clearFolder(folder)
        LrFileUtils.delete(folder)
    end)
    return folder
end

-- Runs engine/<script> with one argument; its output goes to the log.
function Common.runScript(script, argument)
    return LrTasks.execute(string.format('""%s" "%s" "%s" >> "%s" 2>&1"',
        python, Common.join(_PLUGIN.path, "engine", script), argument, Common.logPath))
end

return Common
