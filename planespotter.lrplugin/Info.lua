return {
    LrSdkVersion = 13.0,
    LrSdkMinimumVersion = 13.0,  -- 13.0 has the lowercase "orientation" setting
    LrToolkitIdentifier = "local.planespotter",
    LrPluginName = "Planespotter",

    LrLibraryMenuItems = {
        {
            title = "Crop aircraft to 16:9",
            file = "CropAircraft.lua",
            enabledWhen = "photosSelected",
        },
    },

    VERSION = { major = 1, minor = 0, revision = 0 },
}
