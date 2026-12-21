using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;
using IlkTemas.Api.Models;
using IlkTemas.Api.Options;
using Microsoft.Extensions.Options;

namespace IlkTemas.Api.Services;

/// <summary>
/// Client for JTL-Wawi 1.9 / 1.10+ official REST API (Customer creation).
/// Avoids direct SQL INSERT into tKunde/tAdresse to stay upgrade-safe and preserve JTL numbering/business rules.
/// </summary>
public class JtlWawiApiClient
{
    private readonly HttpClient _httpClient;
    private readonly JtlWawiOptions _options;
    private readonly ILogger<JtlWawiApiClient> _logger;

    public JtlWawiApiClient(
        HttpClient httpClient,
        IOptions<JtlWawiOptions> options,
        ILogger<JtlWawiApiClient> logger)
    {
        _httpClient = httpClient;
        _options = options.Value;
        _logger = logger;
    }

    public bool IsConfigured =>
        _options.Enabled &&
        !string.IsNullOrWhiteSpace(_options.BaseUrl) &&
        !string.IsNullOrWhiteSpace(_options.ApiKey);

    public async Task<JtlSyncResult> CreateCustomerAsync(ContactRecord contact, CancellationToken ct = default)
    {
        if (!IsConfigured)
        {
            return new JtlSyncResult
            {
                Success = false,
                Message = "JTL-Wawi REST API henüz etkinleştirilmemiş veya appsettings.json içinde yapılandırılmamış."
            };
        }

        var hasNameOrCompany =
            !string.IsNullOrWhiteSpace(contact.CompanyName) ||
            !string.IsNullOrWhiteSpace(contact.OwnerFullName) ||
            (!string.IsNullOrWhiteSpace(contact.FirstName) && !string.IsNullOrWhiteSpace(contact.LastName));

        if (!hasNameOrCompany)
        {
            return new JtlSyncResult
            {
                Success = false,
                Message = "JTL-Wawi'de müşteri açmak için en az Firmen Name veya Inhaber Name Vorname bilgisi gereklidir."
            };
        }

        try
        {
            var baseUri = _options.BaseUrl.TrimEnd('/');
            var endpoint = _options.CustomerEndpoint.StartsWith('/')
                ? _options.CustomerEndpoint
                : "/" + _options.CustomerEndpoint;

            var (firstName, lastName) = SplitOwnerName(contact);
            var (postalCode, city) = SplitZipCity(contact);

            var payload = new
            {
                CustomerGroupId = _options.DefaultCustomerGroupId,
                LanguageIso = _options.DefaultLanguageIso,
                BillingAddress = new
                {
                    Company = contact.CompanyName ?? string.Empty,
                    FirstName = firstName,
                    LastName = lastName,
                    Street = contact.Street ?? string.Empty,
                    PostalCode = postalCode,
                    City = city,
                    CountryIso = string.IsNullOrWhiteSpace(contact.CountryIso) ? "DE" : contact.CountryIso.ToUpperInvariant(),
                    PhoneNumber = contact.Phone ?? string.Empty,
                    EmailAddress = contact.Email ?? string.Empty
                },
                ValueAddedTaxId = contact.VatId ?? string.Empty,
                Comment = BuildJtlComment(contact)
            };

            using var request = new HttpRequestMessage(HttpMethod.Post, baseUri + endpoint);
            request.Headers.Authorization = new AuthenticationHeaderValue("Wawi", _options.ApiKey);
            request.Headers.TryAddWithoutValidation("X-AppID", _options.AppId);
            request.Headers.TryAddWithoutValidation("X-AppVersion", _options.AppVersion);
            request.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue("application/json"));

            var json = JsonSerializer.Serialize(payload);
            request.Content = new StringContent(json, Encoding.UTF8, "application/json");

            using var response = await _httpClient.SendAsync(request, ct);
            var responseBody = await response.Content.ReadAsStringAsync(ct);

            if (!response.IsSuccessStatusCode)
            {
                _logger.LogWarning(
                    "JTL-Wawi API müşteri oluşturma hatası ({StatusCode}): {Body}",
                    (int)response.StatusCode,
                    responseBody);

                return new JtlSyncResult
                {
                    Success = false,
                    Message = $"JTL-Wawi API hatası (HTTP {(int)response.StatusCode}): {Truncate(responseBody, 300)}"
                };
            }

            // Parse JTL-Wawi response flexibly for Id / CustomerNumber
            int? customerId = null;
            string? customerNumber = null;

            if (!string.IsNullOrWhiteSpace(responseBody))
            {
                using var doc = JsonDocument.Parse(responseBody);
                var root = doc.RootElement;
                customerId = TryGetInt(root, "Id") ?? TryGetInt(root, "id") ?? TryGetInt(root, "CustomerId");
                customerNumber = TryGetString(root, "Number")
                    ?? TryGetString(root, "number")
                    ?? TryGetString(root, "CustomerNumber")
                    ?? TryGetString(root, "customerNumber");
            }

            return new JtlSyncResult
            {
                Success = true,
                Message = "Müşteri JTL-Wawi'de başarıyla oluşturuldu.",
                JtlCustomerId = customerId,
                JtlCustomerNumber = customerNumber
            };
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "JTL-Wawi REST API isteği sırasında hata oluştu.");
            return new JtlSyncResult
            {
                Success = false,
                Message = $"JTL-Wawi sunucusuna bağlanılamadı: {ex.Message}"
            };
        }
    }

    private static (string FirstName, string LastName) SplitOwnerName(ContactRecord contact)
    {
        if (!string.IsNullOrWhiteSpace(contact.FirstName) || !string.IsNullOrWhiteSpace(contact.LastName))
            return (contact.FirstName ?? string.Empty, contact.LastName ?? string.Empty);

        if (string.IsNullOrWhiteSpace(contact.OwnerFullName))
            return (string.Empty, string.Empty);

        var parts = contact.OwnerFullName.Trim().Split(' ', StringSplitOptions.RemoveEmptyEntries);
        if (parts.Length == 1)
            return (string.Empty, parts[0]);

        return (parts[^1], string.Join(' ', parts[..^1]));
    }

    private static (string Zip, string City) SplitZipCity(ContactRecord contact)
    {
        if (!string.IsNullOrWhiteSpace(contact.ZipCode) || !string.IsNullOrWhiteSpace(contact.City))
            return (contact.ZipCode ?? string.Empty, contact.City ?? string.Empty);

        if (string.IsNullOrWhiteSpace(contact.CompanyZipCity))
            return (string.Empty, string.Empty);

        var trimmed = contact.CompanyZipCity.Trim().Replace(",", " ");
        var parts = trimmed.Split(' ', 2, StringSplitOptions.RemoveEmptyEntries);
        if (parts.Length == 2 && parts[0].All(char.IsDigit))
            return (parts[0], parts[1].Trim());

        return (string.Empty, contact.CompanyZipCity.Trim());
    }

    private static string BuildJtlComment(ContactRecord contact)
    {
        var parts = new List<string> { $"IlkTemas: {contact.PublicCode}" };
        if (!string.IsNullOrWhiteSpace(contact.OwnerTaxId))
            parts.Add($"Steuer-ID: {contact.OwnerTaxId}");
        if (!string.IsNullOrWhiteSpace(contact.OwnerBirthDate))
            parts.Add($"Geb.: {contact.OwnerBirthDate}");
        if (!string.IsNullOrWhiteSpace(contact.OwnerStreet) || !string.IsNullOrWhiteSpace(contact.OwnerZipCity))
            parts.Add($"Inhaber Adr.: {contact.OwnerStreet} {contact.OwnerZipCity}".Trim());
        if (!string.IsNullOrWhiteSpace(contact.QuickNote))
            parts.Add($"Not: {contact.QuickNote}");
        return string.Join(" | ", parts);
    }

    private static int? TryGetInt(JsonElement element, string prop)
    {
        if (element.ValueKind == JsonValueKind.Object && element.TryGetProperty(prop, out var val))
        {
            if (val.ValueKind == JsonValueKind.Number && val.TryGetInt32(out var i))
                return i;
        }
        return null;
    }

    private static string? TryGetString(JsonElement element, string prop)
    {
        if (element.ValueKind == JsonValueKind.Object && element.TryGetProperty(prop, out var val))
        {
            if (val.ValueKind == JsonValueKind.String)
                return val.GetString();
        }
        return null;
    }

    private static string Truncate(string value, int maxLen) =>
        value.Length <= maxLen ? value : value[..maxLen] + "...";
}
