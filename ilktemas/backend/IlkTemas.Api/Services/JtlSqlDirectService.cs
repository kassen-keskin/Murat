using IlkTemas.Api.Models;
using IlkTemas.Api.Options;
using Microsoft.Data.SqlClient;
using Microsoft.Extensions.Options;

namespace IlkTemas.Api.Services;

/// <summary>
/// Creates customers in JTL-Wawi via JTL's own official Stored Procedure (Kunde.spKundeInsert),
/// which handles both dbo.tKunde and dbo.tAdresse with JTL's built-in triggers, validation, and savepoints.
/// </summary>
public class JtlSqlDirectService
{
    private readonly JtlSqlDirectOptions _options;
    private readonly ILogger<JtlSqlDirectService> _logger;

    public JtlSqlDirectService(
        IOptions<JtlSqlDirectOptions> options,
        ILogger<JtlSqlDirectService> logger)
    {
        _options = options.Value;
        _logger = logger;
    }

    public bool IsConfigured =>
        _options.Enabled &&
        !string.IsNullOrWhiteSpace(_options.SqlServer) &&
        !string.IsNullOrWhiteSpace(_options.Database) &&
        !string.IsNullOrWhiteSpace(_options.SqlUser) &&
        !string.IsNullOrWhiteSpace(_options.SqlPassword);

    public async Task<JtlSyncResult> CreateCustomerAsync(ContactRecord contact, CancellationToken ct = default)
    {
        if (!IsConfigured)
        {
            return new JtlSyncResult
            {
                Success = false,
                Message = "JtlSqlDirect appsettings.json içinde etkin veya yapılandırılmış değil."
            };
        }

        var hasNameOrCompany =
            !string.IsNullOrWhiteSpace(contact.CompanyName) ||
            !string.IsNullOrWhiteSpace(contact.OwnerFullName) ||
            !string.IsNullOrWhiteSpace(contact.FirstName) ||
            !string.IsNullOrWhiteSpace(contact.LastName);

        if (!hasNameOrCompany)
        {
            return new JtlSyncResult
            {
                Success = false,
                Message = "JTL-Wawi'de müşteri açmak için en az Firmen Name veya Inhaber adı gereklidir."
            };
        }

        var csb = new SqlConnectionStringBuilder
        {
            DataSource = _options.SqlServer,
            InitialCatalog = _options.Database,
            UserID = _options.SqlUser,
            Password = _options.SqlPassword,
            TrustServerCertificate = true,
            ConnectTimeout = 10
        };

        var (firstName, lastName) = SplitOwnerName(contact);
        var (zip, city) = SplitZipCity(contact);
        var countryIso = string.IsNullOrWhiteSpace(contact.CountryIso) ? "DE" : contact.CountryIso.Trim().ToUpperInvariant();
        var countryName = countryIso == "DE" ? "Deutschland" : countryIso;

        await using var conn = new SqlConnection(csb.ConnectionString);
        await conn.OpenAsync(ct);

        await using var tx = (SqlTransaction)await conn.BeginTransactionAsync(ct);
        try
        {
            // 1. Atomically reserve the next Kundennummer from dbo.tLaufendeNummern
            string kundenNr;
            using (var numCmd = conn.CreateCommand())
            {
                numCmd.Transaction = tx;
                numCmd.CommandText = @"
DECLARE @num INT, @prefix NVARCHAR(50), @suffix NVARCHAR(50), @nr NVARCHAR(64);
SELECT @num = nNummer, @prefix = ISNULL(cPrefix, ''), @suffix = ISNULL(cSuffix, '')
FROM dbo.tLaufendeNummern WITH (UPDLOCK, HOLDLOCK)
WHERE kLaufendeNummer = 6;

IF @num IS NULL
    THROW 50001, 'tLaufendeNummern icinde Kunde (kLaufendeNummer=6) sayaci bulunamadi.', 1;

SET @nr = @prefix + CAST(@num AS NVARCHAR(32)) + @suffix;
WHILE EXISTS (SELECT 1 FROM dbo.tKunde WHERE cKundenNr = @nr)
BEGIN
    SET @num = @num + 1;
    SET @nr = @prefix + CAST(@num AS NVARCHAR(32)) + @suffix;
END

UPDATE dbo.tLaufendeNummern SET nNummer = @num + 1 WHERE kLaufendeNummer = 6;
SELECT @nr;";

                var nrObj = await numCmd.ExecuteScalarAsync(ct);
                kundenNr = nrObj?.ToString() ?? throw new InvalidOperationException("Kundennummer üretilemedi.");
            }

            // 2. Call JTL's official Stored Procedure Kunde.spKundeInsert (inserts both tKunde and tAdresse safely)
            using (var spCmd = conn.CreateCommand())
            {
                spCmd.Transaction = tx;
                spCmd.CommandText = @"
DECLARE @Daten dbo.TYPE_spkundeInsert;
INSERT INTO @Daten (
    kInetKunde, kKundenKategorie, cKundenNr,
    cFirma, cAnrede, cTitel, cVorname, cName,
    cStrasse, cPLZ, cOrt, cLand, cTel, cFax, cEMail,
    dErstellt, cMobil, fRabatt, cUSTID, cNewsletter,
    cZusatz, cEbayName, kBuyer, cAdressZusatz, cGeburtstag,
    cWWW, cSperre, cPostID, kKundenGruppe, nZahlungsziel,
    kSprache, cISO, cBundesland, cHerkunft, cKassenKunde,
    cHRNr, kZahlungsart, nDebitorennr, cSteuerNr, nKreditlimit,
    kKundenDrucktext, nMahnstopp, nMahnrhythmus, kFirma, fProvision,
    nVertreter, fSkonto, nSkontoInTagen, dGeaendert
)
VALUES (
    0, @kKundenKategorie, @cKundenNr,
    @cFirma, @cAnrede, '', @cVorname, @cName,
    @cStrasse, @cPLZ, @cOrt, @cLand, @cTel, '', @cEMail,
    GETDATE(), @cMobil, 0.0, @cUSTID, 'N',
    '', '', 0, @cAdressZusatz, @cGeburtstag,
    '', 'N', '', @kKundenGruppe, 0,
    @kSprache, @cISO, '', @cHerkunft, 'N',
    '', @kZahlungsart, 0, @cSteuerNr, 0,
    0, 0, 0, 0, 0.0,
    0, 0.0, 0, GETDATE()
);

EXEC Kunde.spKundeInsert @Daten = @Daten;";

                spCmd.Parameters.AddWithValue("@kKundenKategorie", _options.DefaultCustomerCategoryId);
                spCmd.Parameters.AddWithValue("@cKundenNr", kundenNr);
                spCmd.Parameters.AddWithValue("@cFirma", (contact.CompanyName ?? string.Empty).Trim());
                spCmd.Parameters.AddWithValue("@cAnrede", (contact.Salutation ?? string.Empty).Trim());
                spCmd.Parameters.AddWithValue("@cVorname", firstName);
                spCmd.Parameters.AddWithValue("@cName", lastName);
                spCmd.Parameters.AddWithValue("@cStrasse", (contact.Street ?? string.Empty).Trim());
                spCmd.Parameters.AddWithValue("@cPLZ", zip);
                spCmd.Parameters.AddWithValue("@cOrt", city);
                spCmd.Parameters.AddWithValue("@cLand", countryName);
                spCmd.Parameters.AddWithValue("@cTel", (contact.Phone ?? string.Empty).Trim());
                spCmd.Parameters.AddWithValue("@cEMail", (contact.Email ?? string.Empty).Trim());
                spCmd.Parameters.AddWithValue("@cMobil", (contact.Phone ?? string.Empty).Trim());
                spCmd.Parameters.AddWithValue("@cUSTID", (contact.VatId ?? string.Empty).Trim());
                spCmd.Parameters.AddWithValue("@cAdressZusatz", string.Empty);
                spCmd.Parameters.AddWithValue("@cGeburtstag", (contact.OwnerBirthDate ?? string.Empty).Trim());
                spCmd.Parameters.AddWithValue("@kKundenGruppe", _options.DefaultCustomerGroupId);
                spCmd.Parameters.AddWithValue("@kSprache", _options.DefaultLanguageId);
                spCmd.Parameters.AddWithValue("@cISO", countryIso);
                spCmd.Parameters.AddWithValue("@cHerkunft", $"IlkTemas:{contact.PublicCode}");
                spCmd.Parameters.AddWithValue("@kZahlungsart", _options.DefaultPaymentMethodId);
                spCmd.Parameters.AddWithValue("@cSteuerNr", (contact.OwnerTaxId ?? string.Empty).Trim());

                await spCmd.ExecuteNonQueryAsync(ct);
            }

            // 3. Read back the newly created kKunde ID
            int? kKunde = null;
            using (var idCmd = conn.CreateCommand())
            {
                idCmd.Transaction = tx;
                idCmd.CommandText = "SELECT TOP 1 kKunde FROM dbo.tKunde WHERE cKundenNr = @cKundenNr ORDER BY kKunde DESC;";
                idCmd.Parameters.AddWithValue("@cKundenNr", kundenNr);
                var idObj = await idCmd.ExecuteScalarAsync(ct);
                if (idObj != null && idObj != DBNull.Value)
                    kKunde = Convert.ToInt32(idObj);
            }

            // 4. If Inhaber address is provided, insert it via JTL's official dbo.spAdresseInsert with nTyp = 2
            var (ownerZip, ownerCity) = SplitZipCityRaw(contact.OwnerZipCode, contact.OwnerCity, contact.OwnerZipCity);
            var ownerStreet = (contact.OwnerStreet ?? string.Empty).Trim();
            if (kKunde.HasValue && (!string.IsNullOrWhiteSpace(ownerStreet) || !string.IsNullOrWhiteSpace(ownerZip) || !string.IsNullOrWhiteSpace(ownerCity)))
            {
                using var addrCmd = conn.CreateCommand();
                addrCmd.Transaction = tx;
                addrCmd.CommandText = @"
DECLARE @Adr dbo.TYPE_spAdresseInsert;
INSERT INTO @Adr (
    kInetAdresse, kKunde, cFirma, cAnrede, cTitel,
    cVorname, cName, cStrasse, cPLZ, cOrt,
    cLand, cTel, cZusatz, cAdressZusatz, cPostID,
    cMobil, cMail, cFax, cBundesland, cISO,
    nStandard, nTyp, cUstId
)
VALUES (
    0, @kKunde, '', @cAnrede, '',
    @cVorname, @cName, @cStrasse, @cPLZ, @cOrt,
    @cLand, @cTel, '', '', '',
    @cMobil, @cMail, '', '', @cISO,
    0, 2, ''
);
EXEC dbo.spAdresseInsert @Adresse = @Adr, @callerKundeInsert = 0;";

                addrCmd.Parameters.AddWithValue("@kKunde", kKunde.Value);
                addrCmd.Parameters.AddWithValue("@cAnrede", (contact.Salutation ?? string.Empty).Trim());
                addrCmd.Parameters.AddWithValue("@cVorname", firstName);
                addrCmd.Parameters.AddWithValue("@cName", lastName);
                addrCmd.Parameters.AddWithValue("@cStrasse", ownerStreet);
                addrCmd.Parameters.AddWithValue("@cPLZ", ownerZip);
                addrCmd.Parameters.AddWithValue("@cOrt", ownerCity);
                addrCmd.Parameters.AddWithValue("@cLand", countryName);
                addrCmd.Parameters.AddWithValue("@cTel", (contact.Phone ?? string.Empty).Trim());
                addrCmd.Parameters.AddWithValue("@cMobil", (contact.Phone ?? string.Empty).Trim());
                addrCmd.Parameters.AddWithValue("@cMail", (contact.Email ?? string.Empty).Trim());
                addrCmd.Parameters.AddWithValue("@cISO", countryIso);

                await addrCmd.ExecuteNonQueryAsync(ct);
            }

            await tx.CommitAsync(ct);

            _logger.LogInformation(
                "JTL Kunde.spKundeInsert başarılı ({Db}): kKunde={KKunde}, cKundenNr={KundenNr}, IlkTemas={Code}",
                _options.Database, kKunde, kundenNr, contact.PublicCode);

            return new JtlSyncResult
            {
                Success = true,
                Message = $"Müşteri JTL-Wawi'de ({_options.Database}) oluşturuldu! Kundennummer: {kundenNr}",
                JtlCustomerId = kKunde,
                JtlCustomerNumber = kundenNr
            };
        }
        catch (Exception ex)
        {
            try { await tx.RollbackAsync(ct); } catch { }
            _logger.LogError(ex, "JTL Kunde.spKundeInsert hatası (rollback yapıldı).");
            return new JtlSyncResult
            {
                Success = false,
                Message = $"JTL SQL hatası (işlem geri alındı): {ex.Message}"
            };
        }
    }

    private static (string FirstName, string LastName) SplitOwnerName(ContactRecord contact)
    {
        if (!string.IsNullOrWhiteSpace(contact.FirstName) || !string.IsNullOrWhiteSpace(contact.LastName))
            return ((contact.FirstName ?? string.Empty).Trim(), (contact.LastName ?? string.Empty).Trim());

        if (string.IsNullOrWhiteSpace(contact.OwnerFullName))
            return (string.Empty, string.Empty);

        var parts = contact.OwnerFullName.Trim().Split(' ', StringSplitOptions.RemoveEmptyEntries);
        if (parts.Length == 1)
            return (string.Empty, parts[0]);

        return (parts[^1], string.Join(' ', parts[..^1]));
    }

    private static (string Zip, string City) SplitZipCity(ContactRecord contact) =>
        SplitZipCityRaw(contact.ZipCode, contact.City, contact.CompanyZipCity);

    private static (string Zip, string City) SplitZipCityRaw(string? zip, string? city, string? legacyZipCity)
    {
        if (!string.IsNullOrWhiteSpace(zip) || !string.IsNullOrWhiteSpace(city))
            return ((zip ?? string.Empty).Trim(), (city ?? string.Empty).Trim());

        if (string.IsNullOrWhiteSpace(legacyZipCity))
            return (string.Empty, string.Empty);

        var trimmed = legacyZipCity.Trim().Replace(",", " ");
        var parts = trimmed.Split(' ', 2, StringSplitOptions.RemoveEmptyEntries);
        if (parts.Length == 2 && parts[0].All(char.IsDigit))
            return (parts[0], parts[1].Trim());

        return (string.Empty, legacyZipCity.Trim());
    }
}
