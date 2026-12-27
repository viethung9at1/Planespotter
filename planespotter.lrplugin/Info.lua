local commands = {
    {
        title = "Crop aircraft to 16:9",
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
}

return {
    LrSdkVersion = 13.0,
    LrSdkMinimumVersion = 13.0,  -- 13.0 has the lowercase "orientation" setting
    LrToolkitIdentifier = "local.planespotter",
    LrPluginName = "Planespotter",

    LrExportMenuItems = commands,   -- File > Plug-in Extras, in every module
    LrLibraryMenuItems = commands,  -- Library > Plug-in Extras

    VERSION = { major = 1, minor = 3, revision = 0 },
}
