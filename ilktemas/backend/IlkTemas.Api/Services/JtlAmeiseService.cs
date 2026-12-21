using System.Diagnostics;
using System.Text;
using System.Text.RegularExpressions;
using IlkTemas.Api.Models;
using IlkTemas.Api.Options;
using Microsoft.Extensions.Options;

namespace IlkTemas.Api.Services;

/// <summary>
/// Creates customers in JTL-Wawi via official JTL-wawi-ameise.exe CLI (works on all JTL editions without REST API license).
/// </summary>
public class JtlAmeiseService
{
    private readonly JtlAmeiseOptions _options;
    private readonly IWebHostEnvironment _env;
    private readonly ILogger<JtlAmeiseService> _logger;

    public JtlAmeiseService(
        IOptions<JtlAmeiseOptions> options,
        IWebHostEnvironment env,
        ILogger<JtlAmeiseService> logger)
    {
        _options = options.Value;
        _env = env;
        _logger = logger;
    }

    public bool IsConfigured =>
        _options.Enabled &&
        !string.IsNullOrWhiteSpace(_options.AmeiseExePath) &&
        File.Exists(_options.AmeiseExePath) &&
        !string.IsNullOrWhiteSpace(_options.SqlServer) &&
        !string.IsNullOrWhiteSpace(_options.Database) &&
        !string.IsNullOrWhiteSpace(_options.SqlUser) &&
        !string.IsNullOrWhiteSpace(_options.TemplateId);

    public async Task<JtlSyncResult> CreateCustomerAsync(ContactRecord contact, CancellationToken ct = default)
    {
        if (!_options.Enabled)
        {
            return new JtlSyncResult
            {
                Success = false,
                Message = "JTL-Ameise entegrasyonu appsettings.json içinde etkin değil."
            };
        }

        if (!File.Exists(_options.AmeiseExePath))
        {
            return new JtlSyncResult
            {
                Success = false,
                Message = $"JTL-wawi-ameise.exe bulunamadı: {_options.AmeiseExePath}"
            };
        }

        if (string.IsNullOrWhiteSpace(_options.SqlPassword) || string.IsNullOrWhiteSpace(_options.TemplateId))
        {
            return new JtlSyncResult
            {
                Success = false,
                Message = "JTL-Ameise için appsettings.json içinde SqlPassword ve TemplateId (örn. IMP1) doldurulmalıdır."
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

        var tempDir = Path.Combine(_env.ContentRootPath, "storage", "ameise_tmp");
        Directory.CreateDirectory(tempDir);
        var csvPath = Path.Combine(tempDir, $"kunde_{contact.PublicCode}_{DateTime.UtcNow:yyyyMMddHHmmss}.csv");

        try
        {
            var csvContent = BuildCsv(contact);
            // UTF-8 with BOM so German umlauts (ä, ö, ü, ß) import cleanly in JTL-Ameise
            await File.WriteAllTextAsync(csvPath, csvContent, new UTF8Encoding(encoderShouldEmitUTF8Identifier: true), ct);

            var psi = new ProcessStartInfo
            {
                FileName = _options.AmeiseExePath,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                UseShellExecute = false,
                CreateNoWindow = true,
                WorkingDirectory = Path.GetDirectoryName(_options.AmeiseExePath) ?? _env.ContentRootPath
            };

            psi.ArgumentList.Add("-s");
            psi.ArgumentList.Add(_options.SqlServer);
            psi.ArgumentList.Add("-d");
            psi.ArgumentList.Add(_options.Database);
            psi.ArgumentList.Add("-u");
            psi.ArgumentList.Add(_options.SqlUser);
            psi.ArgumentList.Add("-p");
            psi.ArgumentList.Add(_options.SqlPassword);
            psi.ArgumentList.Add("-t");
            psi.ArgumentList.Add(_options.TemplateId);
            psi.ArgumentList.Add("-i");
            psi.ArgumentList.Add(csvPath);
            psi.ArgumentList.Add("--loglevel=1");

            using var process = Process.Start(psi);
            if (process == null)
            {
                return new JtlSyncResult { Success = false, Message = "JTL-wawi-ameise.exe başlatılamadı." };
            }

            var stdOutTask = process.StandardOutput.ReadToEndAsync();
            var stdErrTask = process.StandardError.ReadToEndAsync();

            using var timeoutCts = CancellationTokenSource.CreateLinkedTokenSource(ct);
            timeoutCts.CancelAfter(TimeSpan.FromSeconds(Math.Clamp(_options.TimeoutSeconds, 15, 180)));

            try
            {
                await process.WaitForExitAsync(timeoutCts.Token);
            }
            catch (OperationCanceledException)
            {
                try { process.Kill(entireProcessTree: true); } catch { }
                return new JtlSyncResult { Success = false, Message = "JTL-Ameise zaman aşımına uğradı." };
            }

            var stdOut = await stdOutTask;
            var stdErr = await stdErrTask;
            var combined = (stdOut + "\n" + stdErr).Trim();

            _logger.LogInformation("JTL-Ameise exit={ExitCode} output={Output}", process.ExitCode, combined);

            if (process.ExitCode != 0 ||
                combined.Contains("Fehler beim", StringComparison.OrdinalIgnoreCase) ||
                combined.Contains("nicht gefunden", StringComparison.OrdinalIgnoreCase) ||
                combined.Contains("andere Edition", StringComparison.OrdinalIgnoreCase) ||
                combined.Contains("JTL-Kundenkonto", StringComparison.OrdinalIgnoreCase) ||
                combined.Contains("fehlgeschlagen", StringComparison.OrdinalIgnoreCase))
            {
                return new JtlSyncResult
                {
                    Success = false,
                    Message = $"JTL-Ameise hatası (Kod {process.ExitCode}): {Truncate(combined, 350)}"
                };
            }

            // Try to extract created Kundennummer if logged by Ameise, otherwise mark with Ameise reference
            var kdMatch = Regex.Match(combined, @"Kundennummer[:\s]+([A-Za-z0-9\-_]+)", RegexOptions.IgnoreCase);
            var kundenNr = kdMatch.Success ? kdMatch.Groups[1].Value : $"AMEISE-{contact.PublicCode}";

            return new JtlSyncResult
            {
                Success = true,
                Message = "Müşteri JTL-Ameise üzerinden JTL-Wawi'ye aktarıldı!",
                JtlCustomerNumber = kundenNr
            };
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "JTL-Ameise çalıştırılırken hata oluştu.");
            return new JtlSyncResult
            {
                Success = false,
                Message = $"JTL-Ameise çalıştırma hatası: {ex.Message}"
            };
        }
        finally
        {
            try { if (File.Exists(csvPath)) File.Delete(csvPath); } catch { }
        }
    }

    private static string BuildCsv(ContactRecord c)
    {
        var (firstName, lastName) = SplitOwnerName(c);
        var (zip, city) = SplitZipCity(c);
        var comment = BuildComment(c);

        var header = "IlkTemasCode;FirmenName;FirmenStrasse;FirmenPLZ;FirmenOrt;FirmenUStId;Steuernummer;InhaberVorname;InhaberNachname;InhaberWhatsApp;InhaberEmail;LandISO;Kommentar";
        var row = string.Join(';', new[]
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

        return header + "\r\n" + row + "\r\n";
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
        if (!string.IsNullOrWhiteSpace(c.OwnerStreet) || !string.IsNullOrWhiteSpace(c.OwnerZipCity))
            parts.Add($"Inhaber Adr.: {c.OwnerStreet} {c.OwnerZipCity}".Trim());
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

    private static string Truncate(string value, int maxLen) =>
        value.Length <= maxLen ? value : value[..maxLen] + "...";
}
