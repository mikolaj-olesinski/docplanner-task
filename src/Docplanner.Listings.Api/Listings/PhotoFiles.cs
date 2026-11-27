using Microsoft.Extensions.FileProviders;

namespace Docplanner.Listings.Api.Listings;

/// <summary>Serves the photo files that the importer stored in the photo volume.</summary>
public static class PhotoFiles
{
    /// <summary>URL prefix of stored photos. A stored photo is at <c>/api/photos/{source}/{externalId}/{position}.jpg</c>.</summary>
    public const string RequestPath = "/api/photos";

    /// <summary>Serves files from <c>Photos:Directory</c> (default <c>/data/photos</c>) when that directory exists.</summary>
    public static void UsePhotoFiles(this WebApplication app)
    {
        var directory = app.Configuration["Photos:Directory"] ?? "/data/photos";
        if (!Directory.Exists(directory))
        {
            app.Logger.LogWarning("Photo directory {Directory} does not exist; stored photos are not served.", directory);
            return;
        }

        app.UseStaticFiles(new StaticFileOptions
        {
            FileProvider = new PhysicalFileProvider(directory),
            RequestPath = RequestPath,
            ServeUnknownFileTypes = false,
            OnPrepareResponse = context => context.Context.Response.Headers.CacheControl = "public, max-age=86400",
        });
    }
}
