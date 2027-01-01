-- Export service: files go into folders by aircraft type and registration, as the
-- keywords say. Photos are read by the Sort command, not here.
local LrDialogs = import "LrDialogs"
local LrFileUtils = import "LrFileUtils"
local LrPathUtils = import "LrPathUtils"
local LrTasks = import "LrTasks"
local LrView = import "LrView"

local Common = require "Common"
local Identify = require "Identify"

local TITLE = "Export by aircraft type"
local UNKNOWN = "Unknown registration"
local NO_FOLDER = "Choose an output folder in the Planespotter section."

local RESERVED = { CON = true, PRN = true, AUX = true, NUL = true }
for i = 1, 9 do
    RESERVED["COM" .. i], RESERVED["LPT" .. i] = true, true
end

-- A name that Windows accepts for a folder.
local function folderName(name)
    name = name:gsub('[<>:"/\\|?*%c]', "_")
    name = name:gsub("^ +", ""):gsub("[%. ]+$", "")
    local stem = (name:match("^[^%.]*") or ""):gsub(" +$", "")
    if name == "" or RESERVED[stem:upper()] then name = "_" .. name end
    return name
end

-- A path in `folder` for the file, with "-2", "-3"... if the name is in use.
local function freePath(folder, name)
    local stem, extension = LrPathUtils.removeExtension(name), LrPathUtils.extension(name)
    local suffix = extension ~= "" and "." .. extension or ""
    local path, number = Common.join(folder, name), 1
    while LrFileUtils.exists(path) do
        number = number + 1
        path = Common.join(folder, stem .. "-" .. number .. suffix)
    end
    return path
end

-- Moving fails between drives, so fall back to copying.
local function move(source, target)
    if LrFileUtils.move(source, target) then return true end
    if LrFileUtils.exists(target) or not LrFileUtils.copy(source, target) then return false end
    LrFileUtils.delete(source)
    return true
end

-- The session gives its photos as a list or as an iterator. The result is a copy, so
-- that photos can be removed from the session while going through it.
local function photosToExport(session)
    local first, state, control = session:photosToExport()
    local photos = {}
    if type(first) ~= "function" then
        for i, photo in ipairs(first) do photos[i] = photo end
        return photos
    end
    for a, b in first, state, control do
        photos[#photos + 1] = b or a
    end
    return photos
end

local function hasRegistration(photo)
    return #Identify.keywords(photo, Identify.REGISTRATION) > 0
end

-- How many photos Sort has not dealt with: no registration keyword, and not stored as
-- in review or without an aircraft.
local function unsorted(photos)
    local number = 0
    for _, photo in ipairs(photos) do
        if not hasRegistration(photo) then
            local sorted = photo:getPropertyForPlugin(_PLUGIN, "sortResult")
            if sorted ~= "review" and sorted ~= "none" then number = number + 1 end
        end
    end
    return number
end

-- The folders that a photo's file goes into, each once.
local function destinations(root, photo, result)
    local folders, seen = {}, {}
    local function add(folder)
        if not seen[folder:lower()] then
            seen[folder:lower()] = true
            folders[#folders + 1] = folder
        end
    end
    if result then
        for _, aircraft in ipairs(result.aircraft) do
            add(Common.join(root, folderName(aircraft.type), folderName(aircraft.registration)))
        end
    end
    if #folders == 0 then
        local none = not hasRegistration(photo)
            and photo:getPropertyForPlugin(_PLUGIN, "sortResult") == "none"
        add(Common.join(root, none and Identify.NO_AIRCRAFT or UNKNOWN))
    end
    return folders
end

-- Puts the file, and the settings file beside it, into each folder: copies, then a move
-- into the last one. Returns the folder that failed, if one did.
local function put(source, folders)
    for i, folder in ipairs(folders) do
        local transfer = i == #folders and move or LrFileUtils.copy
        LrFileUtils.createAllDirectories(folder)
        local target = freePath(folder, LrPathUtils.leafName(source))
        if not transfer(source, target) then return folder end
        -- "Original" format writes the settings to a file beside the photo.
        local sidecar = LrPathUtils.replaceExtension(source, "xmp")
        local beside = LrPathUtils.replaceExtension(target, "xmp")
        if sidecar ~= source and LrFileUtils.exists(sidecar)
            and not LrFileUtils.exists(beside) then
            transfer(sidecar, beside)
        end
    end
end

-- The results of the keyworded photos, by photo.localIdentifier. Types that the keywords
-- do not settle are looked up in one engine run. Nil if the plugin is not set up for that.
local function lookUp(functionContext, photos, progress, online)
    local results, toFind = {}, {}
    for _, photo in ipairs(photos) do
        if hasRegistration(photo) then
            local result = Identify.direct(photo)
            if result then
                results[photo.localIdentifier] = result
            else
                toFind[#toFind + 1] = photo
            end
        end
    end
    if #toFind == 0 then return results end
    if not Common.checkSetUp(TITLE, "aircraft.sqlite", true) then return nil end

    progress:setCaption("Looking up aircraft types")
    local folder = Common.tempFolder(functionContext)
    if LrFileUtils.exists(Common.logPath) then LrFileUtils.delete(Common.logPath) end
    local ok, found = LrTasks.pcall(Identify.known, toFind, folder, online)
    if not ok then return results, tostring(found) end
    for id, result in pairs(found) do
        results[id] = result
    end
    return results
end

local function processRenderedPhotos(functionContext, exportContext)
    local properties = exportContext.propertyTable
    local root = properties.planespotterFolder or ""
    local progress = exportContext:configureProgress { title = TITLE }

    local photos, results, problem, unresolved = {}, nil, nil, 0
    if root ~= "" then
        photos = photosToExport(exportContext.exportSession)
        local number = unsorted(photos)
        if number > 0 then -- nothing is exported, so that no file lands in a wrong folder
            -- A loop over the renditions starts the rendering, and a rendition cannot be
            -- skipped after that. So the photos are taken out of the export before.
            for _, photo in ipairs(photos) do
                exportContext.exportSession:removePhoto(photo)
            end
            LrDialogs.message(TITLE, "Nothing was exported. Photos that are not sorted: "
                .. number .. ".\n\nRun Sort by aircraft type on them with \"Save registration "
                .. "and type as keywords\" ticked, then export again.", "warning")
            return
        end
        results, problem = lookUp(functionContext, photos, progress,
            properties.planespotterOnline ~= false)
    end

    local failed = 0
    for _, rendition in exportContext:renditions { stopIfCanceled = true } do
        local success, pathOrMessage = rendition:waitForRender()
        if progress:isCanceled() then break end
        if not success then
            failed = failed + 1
        elseif not results then
            failed = failed + 1
            rendition:uploadFailed(root == "" and NO_FOLDER or "Planespotter is not set up.")
        else
            local photo = rendition.photo
            local result = results[photo.localIdentifier]
            if result and (result.status ~= "found" or result.reason ~= "") then
                unresolved = unresolved + 1
            end
            local folder = put(pathOrMessage, destinations(root, photo, result))
            if folder then
                failed = failed + 1
                rendition:uploadFailed("Could not copy the file to " .. folder)
            end
        end
    end

    local messages = {}
    if problem then
        messages[#messages + 1] = "The aircraft types could not be looked up.\n" .. problem
            .. "\nLog: " .. Common.logPath
    end
    if unresolved > 0 then
        messages[#messages + 1] = "Photos with a registration keyword whose type was not found: "
            .. unresolved .. ". One without any other registration is in \"" .. UNKNOWN .. "\"."
    end
    if root == "" then
        messages[#messages + 1] = NO_FOLDER
    elseif failed > 0 then
        messages[#messages + 1] = failed .. " photos were not exported."
    end
    if #messages > 0 then
        LrDialogs.message(TITLE, table.concat(messages, "\n\n"), "warning")
    end
end

local function startDialog(propertyTable)
    local function check()
        local missing = (propertyTable.planespotterFolder or "") == ""
        propertyTable.LR_cantExportBecause = missing and NO_FOLDER or nil
    end
    propertyTable:addObserver("planespotterFolder", check)
    check()
end

local function sectionsForTopOfDialog(f, propertyTable)
    return {
        {
            title = "Planespotter",
            f:row {
                spacing = f:label_spacing(),
                f:static_text { title = "Folder:" },
                f:static_text {
                    title = LrView.bind "planespotterFolder",
                    truncation = "middle",
                    width_in_chars = 45,
                },
                f:push_button {
                    title = "Choose...",
                    action = function()
                        local chosen = LrDialogs.runOpenPanel {
                            title = "Folder for the exported photos",
                            canChooseFiles = false,
                            canChooseDirectories = true,
                            canCreateDirectories = true,
                            allowsMultipleSelection = false,
                        }
                        if chosen then propertyTable.planespotterFolder = chosen[1] end
                    end,
                },
            },
            f:static_text { title = "Files go into type\\registration folders inside it." },
            f:static_text {
                title = "Sort the photos by aircraft type first, with keywords saved.",
            },
            f:checkbox {
                title = "Search online for a type that is not in the local database",
                value = LrView.bind "planespotterOnline",
            },
            f:static_text { title = "The online search sends only the registration to adsbdb.com." },
        },
    }
end

return {
    hideSections = { "exportLocation" },
    canExportVideo = false,
    exportPresetFields = {
        { key = "planespotterFolder", default = "" },
        { key = "planespotterOnline", default = true },
    },
    startDialog = startDialog,
    sectionsForTopOfDialog = sectionsForTopOfDialog,
    processRenderedPhotos = processRenderedPhotos,
}
