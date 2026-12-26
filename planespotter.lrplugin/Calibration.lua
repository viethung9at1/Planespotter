-- One-time measurement of the Lens Vignetting sliders on a flat grey image.
local LrFileUtils = import "LrFileUtils"
local LrProgressScope = import "LrProgressScope"
local LrTasks = import "LrTasks"

local Common = require "Common"

local TITLE = "Setting up the corner fix"
local FILE_NAME = "planespotter-gray.tif"
local SIZE = 1500
local AMOUNTS = { 10, 25, 50, 75, 100 }
local MIDPOINTS = { 0, 25, 50, 75, 100 }
local FULL = { CropLeft = 0, CropTop = 0, CropRight = 1, CropBottom = 1, CropAngle = 0 }
-- Shows whether the sliders follow the uncropped frame or the crop.
local OFF_CENTRE = { CropLeft = 0.35, CropTop = 0.30, CropRight = 1, CropBottom = 1, CropAngle = 0 }
local CROP_KEYS = { "CropLeft", "CropTop", "CropRight", "CropBottom", "CropAngle" }
local SETTINGS = { "VignetteAmount", "VignetteMidpoint", unpack(CROP_KEYS) }
-- Lightroom may leave out settings that have their default value.
local DEFAULTS = { VignetteAmount = 0, VignetteMidpoint = 50, CropLeft = 0, CropTop = 0,
    CropRight = 1, CropBottom = 1, CropAngle = 0 }
local LOGGED = { "lens", "vignette", "crop", "enable", "orientation", "processversion" }

local Calibration = {
    tablePath = Common.join(_PLUGIN.path, "engine", "vignette_response.json"),
}

local function renderList()
    local renders = { { amount = 0, midpoint = 50, crop = FULL } }
    for _, amount in ipairs(AMOUNTS) do
        for _, midpoint in ipairs(MIDPOINTS) do
            renders[#renders + 1] = { amount = amount, midpoint = midpoint, crop = FULL }
        end
    end
    renders[#renders + 1] = { amount = 0, midpoint = 50, crop = OFF_CENTRE }
    renders[#renders + 1] = { amount = 100, midpoint = 50, crop = OFF_CENTRE }
    return renders
end

local function logSettings(settings)
    local keys = {}
    for key in pairs(settings) do
        for _, part in ipairs(LOGGED) do
            if key:lower():find(part, 1, true) then
                keys[#keys + 1] = key
                break
            end
        end
    end
    table.sort(keys)
    local log = assert(io.open(Common.logPath, "ab"))
    log:write("Develop settings of " .. FILE_NAME .. ":\n")
    for _, key in ipairs(keys) do
        log:write("  " .. key .. " = " .. tostring(settings[key]) .. "\n")
    end
    log:close()
end

-- The grey image in the catalog, created and added if need be.
local function grayPhoto(catalog)
    local folder = Common.join(_PLUGIN.path, "engine", "calibration")
    local path = Common.join(folder, FILE_NAME)
    if not LrFileUtils.exists(path) then
        LrFileUtils.createAllDirectories(folder)
        local status = Common.runScript("make_gray.py", path)
        if status ~= 0 or not LrFileUtils.exists(path) then
            error("Could not create the grey test image (exit code " .. tostring(status) .. ").", 0)
        end
    end
    local photo = catalog:findPhotoByPath(path)
    if not photo then
        Common.write(catalog, "Add calibration image", function()
            photo = catalog:addPhoto(path)
        end)
    end
    return photo
end

local function apply(catalog, photo, wanted)
    Common.write(catalog, TITLE, function() photo:applyDevelopSettings(wanted) end)
end

-- The setting names are not documented, so check that each one was taken.
local function applyAndCheck(catalog, photo, render)
    local wanted = { VignetteAmount = render.amount, VignetteMidpoint = render.midpoint,
        CropConstrainAspectRatio = false, EnableLensCorrections = true }
    for _, key in ipairs(CROP_KEYS) do
        wanted[key] = render.crop[key]
    end
    apply(catalog, photo, wanted)
    local settings = photo:getDevelopSettings()
    for _, key in ipairs(SETTINGS) do
        local value = settings[key] or DEFAULTS[key]
        if math.abs(value - wanted[key]) > 0.001 then
            error("Lightroom did not take the setting " .. key .. ": set " .. wanted[key]
                .. ", read back " .. tostring(settings[key]) .. ".", 0)
        end
    end
end

local function restore(catalog, photo, original)
    local wanted = { CropConstrainAspectRatio = original.CropConstrainAspectRatio,
        EnableLensCorrections = original.EnableLensCorrections }
    for _, key in ipairs(SETTINGS) do
        wanted[key] = original[key] or DEFAULTS[key]
    end
    apply(catalog, photo, wanted)
end

-- Returns the engine's result row, or nil if canceled.
local function measure(catalog, photo, folder, progress)
    local renders = renderList()
    local lines = {}
    for i, render in ipairs(renders) do
        if progress:isCanceled() then return end
        progress:setPortionComplete(i - 1, #renders)
        progress:setCaption(string.format("Render %d of %d", i, #renders))

        applyAndCheck(catalog, photo, render)
        local rendered = Common.export({ photo }, folder, progress, SIZE)
        if progress:isCanceled() then return end
        if not rendered[1] then
            error("Lightroom could not export " .. FILE_NAME .. ".", 0)
        end

        local crop = render.crop
        lines[#lines + 1] = table.concat({
            rendered[1].path,
            tostring(render.amount),
            tostring(render.midpoint),
            Common.formatNumber(crop.CropLeft),
            Common.formatNumber(crop.CropTop),
            Common.formatNumber(crop.CropRight),
            Common.formatNumber(crop.CropBottom),
        }, "\t")
    end
    progress:setCaption("Measuring")
    local rows = Common.runEngine("calibrate.py", lines, folder, "The calibration")
    return assert(rows[1], "empty calibration result")
end

local function setUp(context, catalog, progress)
    local folder = Common.tempFolder(context)
    local photo = grayPhoto(catalog)
    local original = photo:getDevelopSettings()
    if (original.orientation or "AB") ~= "AB" then
        error(FILE_NAME .. " is rotated or flipped in the catalog. Undo that, then try again.", 0)
    end
    logSettings(original)

    local ok, row = LrTasks.pcall(measure, catalog, photo, folder, progress)
    -- Not in a cleanup handler: a catalog write may yield.
    local restored, why = LrTasks.pcall(restore, catalog, photo, original)
    if not restored then
        LrFileUtils.delete(Calibration.tablePath) -- so that this is tried again
        error("Could not put back the settings of " .. FILE_NAME .. " (" .. tostring(why) .. ")."
            .. (ok and "" or "\n\n" .. tostring(row)), 0)
    end
    if not ok then error(row, 0) end
    return row
end

-- Measures the sliders and saves the table. Returns true and, if there is
-- something the user should know, a note; or false and why it did not work.
function Calibration.run(context, catalog)
    local progress = LrProgressScope { title = TITLE, functionContext = context }
    local ok, row = LrTasks.pcall(setUp, context, catalog, progress)
    progress:done()
    if not ok then return false, tostring(row) end
    if not row then return false, "Canceled." end
    if row[1] == "error" then return false, row[2] end
    if row[3] ~= "pass" then
        return true, "The sliders did not behave as expected on a cropped image (off by up to "
            .. row[4] .. " EV), so only uncropped photos are corrected."
    end
    return true
end

return Calibration
