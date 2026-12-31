-- What the plugin stores on a photo. A field without a title is not shown.
return {
    metadataFieldsForPhotos = {
        {
            id = "cropNote",
            title = "Crop note",
            dataType = "string",
            readOnly = true,
            searchable = true,
            browsable = true,
        },
        {
            id = "sortNote",
            title = "Sort note",
            dataType = "string",
            readOnly = true,
            searchable = true,
            browsable = true,
        },
        { id = "sortResult" },       -- "review" or "none"; empty once a registration is found
        { id = "mainRegistration" }, -- the one on the largest aircraft
        { id = "mainUnread" },       -- the registrations, if something was left to check
        {
            id = "cornerNote",
            title = "Corner note",
            dataType = "string",
            readOnly = true,
            searchable = true,
            browsable = true,
        },
        {
            id = "colorNote",
            title = "Color note",
            dataType = "string",
            readOnly = true,
            searchable = true,
            browsable = true,
        },
    },
    schemaVersion = 3, -- raise it when a field is added, so that catalogs pick it up
}
