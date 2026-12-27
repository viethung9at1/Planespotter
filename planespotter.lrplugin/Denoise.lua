-- AI Denoise: how strong for each photo, and turning it on.
local LrApplication = import "LrApplication"
local LrDevelopController = import "LrDevelopController"
local LrTasks = import "LrTasks"

local TIMEOUT, STEP = 60, 0.5 -- seconds

local Denoise = {}

-- By effective ISO, lowest first. The amounts are starting values, not Adobe's.
Denoise.BANDS = {
    { from = 0, amount = 0, label = "Under 800" },
    { from = 800, amount = 0, label = "800 to 1,599" },
    { from = 1600, amount = 35, label = "1,600 to 3,199" },
    { from = 3200, amount = 45, label = "3,200 to 6,399" },
    { from = 6400, amount = 55, label = "6,400 to 12,799" },
    { from = 12800, amount = 65, label = "12,800 and up" },
}

-- setEnhance came with Lightroom Classic 15.3.
function Denoise.available()
    local version = LrApplication.versionTable()
    return version.major > 15 or (version.major == 15 and version.minor >= 3)
end

function Denoise.clampAmount(value, default)
    local number = tonumber(value)
    if not number then return default end
    return math.max(0, math.min(100, math.floor(number + 0.5)))
end

-- The amount for the photo, and the effective ISO it was chosen by. Brightening and
-- tight crops both make noise easier to see.
function Denoise.amountFor(iso, settings, amounts)
    local width = (settings.CropRight or 1) - (settings.CropLeft or 0)
    local height = (settings.CropBottom or 1) - (settings.CropTop or 0)
    -- A quarter of the area at least, so the factor stays at 4 or less.
    local cropFactor = math.max(1, 1 / math.max(0.25, width * height))
    local stops = (settings.Exposure2012 or 0) + math.max(0, settings.Shadows2012 or 0) / 100
    local effective = iso * 2 ^ stops * cropFactor

    local band = 1
    for i, candidate in ipairs(Denoise.BANDS) do
        if effective >= candidate.from then band = i end
    end
    return amounts[band], effective
end

-- Whether Denoise or another Enhance step is already on.
function Denoise.hasEnhance(settings)
    local filters = settings.FilterList and settings.FilterList.Filters
    for _, filter in pairs(filters or {}) do
        if type(filter) == "table" and filter.Name == "Enhance" then return true end
    end
    return false
end

-- The photo must be the one open in Develop.
function Denoise.apply(photo, amount)
    LrDevelopController.setEnhance("denoise", true, amount)
    local waited = 0
    while not Denoise.hasEnhance(photo:getDevelopSettings()) do
        if waited >= TIMEOUT then
            error("Denoise did not finish on " .. photo:getFormattedMetadata("fileName") .. ".", 0)
        end
        LrTasks.sleep(STEP)
        waited = waited + STEP
    end
end

return Denoise
