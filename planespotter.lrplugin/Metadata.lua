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
        { id = "sortResult" },       -- "review" or "none"; empty once a registration is found
        { id = "mainRegistration" }, -- the one on the largest aircraft
        { id = "mainUnread" },       -- the registrations, if something was left to check
    },
    schemaVersion = 1,
}
