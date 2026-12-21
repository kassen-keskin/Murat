using IlkTemas.Api.Options;
using Microsoft.Extensions.Options;

namespace IlkTemas.Api.Middleware;

public static class ClientRole
{
    public const string ItemKey = "IlkTemas.ClientRole";
    public const string Staff = "Staff";
    public const string Kiosk = "Kiosk";
}

/// <summary>
/// Simple header-based API key authentication separating Staff devices from Kiosk tablets.
/// Kiosk tablets can only create new contacts and upload a photo; they cannot read or list other customers.
/// </summary>
public class ApiKeyAuthMiddleware
{
    private const string HeaderName = "X-Api-Key";
    private readonly RequestDelegate _next;
    private readonly IlkTemasOptions _options;

    public ApiKeyAuthMiddleware(RequestDelegate next, IOptions<IlkTemasOptions> options)
    {
        _next = next;
        _options = options.Value;
    }

    public async Task InvokeAsync(HttpContext context)
    {
        var path = context.Request.Path.Value ?? string.Empty;

        // Allow health check and Swagger without API key
        if (path.Equals("/api/health", StringComparison.OrdinalIgnoreCase) ||
            path.StartsWith("/swagger", StringComparison.OrdinalIgnoreCase))
        {
            await _next(context);
            return;
        }

        // Allow photo GET with ?apiKey=... query param for easy Image.network loading in Flutter
        string? providedKey = context.Request.Headers[HeaderName].FirstOrDefault();
        if (string.IsNullOrWhiteSpace(providedKey) &&
            HttpMethods.IsGet(context.Request.Method) &&
            path.EndsWith("/photo", StringComparison.OrdinalIgnoreCase))
        {
            providedKey = context.Request.Query["apiKey"].FirstOrDefault();
        }

        if (string.IsNullOrWhiteSpace(providedKey))
        {
            context.Response.StatusCode = StatusCodes.Status401Unauthorized;
            await context.Response.WriteAsJsonAsync(new { error = "API anahtarı (X-Api-Key) eksik." });
            return;
        }

        if (string.Equals(providedKey, _options.ApiKey, StringComparison.Ordinal))
        {
            context.Items[ClientRole.ItemKey] = ClientRole.Staff;
            await _next(context);
            return;
        }

        if (!string.IsNullOrWhiteSpace(_options.KioskApiKey) &&
            string.Equals(providedKey, _options.KioskApiKey, StringComparison.Ordinal))
        {
            // Restrict Kiosk role strictly to creating a new contact or uploading its photo
            var isAllowedKioskRoute =
                HttpMethods.IsPost(context.Request.Method) &&
                (path.Equals("/api/contacts", StringComparison.OrdinalIgnoreCase) ||
                 (path.StartsWith("/api/contacts/", StringComparison.OrdinalIgnoreCase) &&
                  path.EndsWith("/photo", StringComparison.OrdinalIgnoreCase)));

            if (!isAllowedKioskRoute)
            {
                context.Response.StatusCode = StatusCodes.Status403Forbidden;
                await context.Response.WriteAsJsonAsync(new { error = "Kiosk modu bu işlem için yetkili değil." });
                return;
            }

            context.Items[ClientRole.ItemKey] = ClientRole.Kiosk;
            await _next(context);
            return;
        }

        context.Response.StatusCode = StatusCodes.Status401Unauthorized;
        await context.Response.WriteAsJsonAsync(new { error = "Geçersiz API anahtarı." });
    }
}
