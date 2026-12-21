using System.Text;
using IlkTemas.Api.Models;
using IlkTemas.Api.Options;
using Microsoft.Extensions.Options;

namespace IlkTemas.Api.Services;

/// <summary>
/// Exports approved contacts to JTL-Ameise compatible CSV files (UTF-8 BOM, semicolon-delimited)
/// for zero-cost import via JTL-Ameise GUI in JTL Start Edition.
/// </summary>
public class JtlCsvExportService
{
    private const string CsvHeader =
        "IlkTemasCode;FirmenName;FirmenStrasse;FirmenPLZ;FirmenOrt;FirmenUStId;Steuernummer;InhaberVorname;InhaberNachname;InhaberWhatsApp;InhaberEmail;LandISO;Kommentar";

    private static readonly object FileLock = new();
    private readonly JtlCsvExportOptions _options;
    private readonly ILogger<JtlCsvExportService> _logger;

    public JtlCsvExportService(
        IOptions<JtlCsvExportOptions> options,
        ILogger<JtlCsvExportService> logger)
    {
        _options = options.Value;
        _logger = logger;
    }

    public bool IsConfigured =>
        _options.Enabled && !string.IsNullOrWhiteSpace(_options.ExportFolder);

    public Task<JtlSyncResult> ExportCustomerAsync(ContactRecord contact, CancellationToken ct = default)
    {
        if (!IsConfigured)
        {
            return Task.FromResult(new JtlSyncResult
            {
                Success = false,
                Message = "JTL CSV Export appsettings.json içinde etkin değil."
            });
        }

        var hasNameOrCompany =
            !string.IsNullOrWhiteSpace(contact.CompanyName) ||
            !string.IsNullOrWhiteSpace(contact.OwnerFullName) ||
            (!string.IsNullOrWhiteSpace(contact.FirstName) && !string.IsNullOrWhiteSpace(contact.LastName));

        if (!hasNameOrCompany)
        {
            return Task.FromResult(new JtlSyncResult
            {
                Success = false,
                Message = "JTL-Wawi'ye aktarmak için en az Firmen Name veya Inhaber Name Vorname bilgisi gereklidir."
            });
        }

        try
        {
            Directory.CreateDirectory(_options.ExportFolder);
            var row = BuildCsvRow(contact);
            var utf8Bom = new UTF8Encoding(encoderShouldEmitUTF8Identifier: true);

            var batchPath = Path.Combine(_options.ExportFolder, _options.SingleBatchFileName);

            lock (FileLock)
            {
                var needsHeader = !File.Exists(batchPath) || new FileInfo(batchPath).Length == 0;
                if (needsHeader)
                {
                    File.WriteAllText(batchPath, CsvHeader + "\r\n" + row + "\r\n", utf8Bom);
                }
                else
                {
                    // Avoid duplicate row for the same PublicCode in the current batch file
                    var existing = File.ReadAllText(batchPath, Encoding.UTF8);
                    if (!existing.Contains($"{contact.PublicCode};", StringComparison.OrdinalIgnoreCase))
                    {
                        File.AppendAllText(batchPath, row + "\r\n", new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));
                    }
                }

                if (_options.AlsoCreateIndividualFiles)
                {
                    var singleDir = Path.Combine(_options.ExportFolder, "einzeln");
                    Directory.CreateDirectory(singleDir);
                    var singlePath = Path.Combine(singleDir, $"kunde_{contact.PublicCode}.csv");
                    File.WriteAllText(singlePath, CsvHeader + "\r\n" + row + "\r\n", utf8Bom);
                }
            }

            _logger.LogInformation("Müşteri CSV olarak dışa aktarıldı: {Code} -> {Path}", contact.PublicCode, batchPath);

            return Task.FromResult(new JtlSyncResult
            {
                Success = true,
                Message = $"CSV dışa aktarıldı ({batchPath}). JTL-Ameise IMP1 şablonu ile içeri alabilirsiniz."
            });
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "JTL CSV export hatası.");
            return Task.FromResult(new JtlSyncResult
            {
                Success = false,
                Message = $"CSV yazılamadı: {ex.Message}"
            });
        }
    }

    private static string BuildCsvRow(ContactRecord c)
    {
        var (firstName, lastName) = SplitOwnerName(c);
        var (zip, city) = SplitZipCity(c);
        var comment = BuildComment(c);

        return string.Join(';', new[]
        {
            CsvEscape(c.PublicCode),
            CsvEscape(c.CompanyName),
            CsvEscape(c.Street),
            CsvEscape(zip),
            CsvEscape(city),
            CsvEscape(c.VatId),
            CsvEscape(c.OwnerTaxId),
            CsvEscape(firstName),
            CsvEscape(lastName),
            CsvEscape(c.Phone),
            CsvEscape(c.Email),
            CsvEscape(string.IsNullOrWhiteSpace(c.CountryIso) ? "DE" : c.CountryIso),
            CsvEscape(comment)
        });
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

    private static string BuildComment(ContactRecord c)
    {
        var parts = new List<string> { $"IlkTemas: {c.PublicCode}" };
        if (!string.IsNullOrWhiteSpace(c.OwnerTaxId)) parts.Add($"Steuer-ID: {c.OwnerTaxId}");
        if (!string.IsNullOrWhiteSpace(c.OwnerBirthDate)) parts.Add($"Geb.: {c.OwnerBirthDate}");
        var ownerAddr = string.Join(' ', new[] { c.OwnerStreet, c.OwnerZipCode, c.OwnerCity, (c.OwnerZipCode == null && c.OwnerCity == null) ? c.OwnerZipCity : null }
            .Where(s => !string.IsNullOrWhiteSpace(s)));
        if (!string.IsNullOrWhiteSpace(ownerAddr))
            parts.Add($"Inhaber Adr.: {ownerAddr}");
        if (!string.IsNullOrWhiteSpace(c.QuickNote)) parts.Add($"Not: {c.QuickNote}");
        return string.Join(" | ", parts);
    }

    private static string CsvEscape(string? value)
    {
        if (string.IsNullOrEmpty(value)) return "";
        var clean = value.Replace("\r", " ").Replace("\n", " ").Trim();
        if (clean.Contains(';') || clean.Contains('"'))
            return $"\"{clean.Replace("\"", "\"\"")}\"";
        return clean;
    }
}
