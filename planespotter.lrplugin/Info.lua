local commands = {
    {
        title = "Crop aircraft",
        file = "CropAircraft.lua",
        enabledWhen = "photosSelected",
    },
    {
        title = "Fix dark corners",
        file = "FixCorners.lua",
        enabledWhen = "photosSelected",
    },
    {
        title = "Apply Auto color",
        file = "AutoColor.lua",
        enabledWhen = "photosSelected",
    },
    {
        title = "Sort by aircraft type",
        file = "SortByType.lua",
        enabledWhen = "photosSelected",
    },
}

return {
    LrSdkVersion = 13.0,
    LrSdkMinimumVersion = 13.0,  -- 13.0 has the lowercase "orientation" setting
    LrToolkitIdentifier = "local.planespotter",
    LrPluginName = "Planespotter",

    LrExportMenuItems = commands,   -- File > Plug-in Extras, in every module
    LrLibraryMenuItems = commands,  -- Library > Plug-in Extras

    LrExportServiceProvider = {     -- a choice in the Export dialog
        title = "Planespotter - by aircraft type",
        file = "ExportByType.lua",
    },

    LrMetadataProvider = "Metadata.lua", -- the crop note, and what Sort remembers

    VERSION = { major = 1, minor = 5, revision = 0 },
}
