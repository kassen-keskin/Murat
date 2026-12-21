using IlkTemas.Api.Data;
using IlkTemas.Api.Middleware;
using IlkTemas.Api.Models;
using IlkTemas.Api.Options;
using IlkTemas.Api.Services;
using Microsoft.AspNetCore.Mvc;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Options;

namespace IlkTemas.Api.Controllers;

[ApiController]
[Route("api/[controller]")]
public class ContactsController : ControllerBase
{
    private readonly AppDbContext _db;
    private readonly PhotoStorageService _photoStorage;
    private readonly JtlWawiApiClient _jtlClient;
    private readonly JtlAmeiseService _ameiseService;
    private readonly JtlCsvExportService _csvExportService;
    private readonly JtlSqlDirectService _sqlDirectService;
    private readonly IlkTemasOptions _options;

    public ContactsController(
        AppDbContext db,
        PhotoStorageService photoStorage,
        JtlWawiApiClient jtlClient,
        JtlAmeiseService ameiseService,
        JtlCsvExportService csvExportService,
        JtlSqlDirectService sqlDirectService,
        IOptions<IlkTemasOptions> options)
    {
        _db = db;
        _photoStorage = photoStorage;
        _jtlClient = jtlClient;
        _ameiseService = ameiseService;
        _csvExportService = csvExportService;
        _sqlDirectService = sqlDirectService;
        _options = options.Value;
    }

    /// <summary>
    /// Creates a new first-contact record. No fields are required; a unique PublicCode and QR payload are always generated.
    /// </summary>
    [HttpPost]
    public async Task<ActionResult<ContactResponse>> Create([FromBody] CreateContactRequest? request, CancellationToken ct)
    {
        request ??= new CreateContactRequest();

        var publicCode = await GenerateUniqueCodeAsync(ct);
        var now = DateTime.UtcNow;
        var role = HttpContext.Items[ClientRole.ItemKey]?.ToString() ?? ClientRole.Staff;

        var record = new ContactRecord
        {
            PublicCode = publicCode,
            QuickNote = Clean(request.QuickNote),
            PhotoConsentAtUtc = request.PhotoConsentGiven ? now : null,
            CompanyName = Clean(request.CompanyName),
            Street = Clean(request.Street),
            CompanyZipCity = Clean(request.CompanyZipCity),
            VatId = Clean(request.VatId),
            Salutation = Clean(request.Salutation),
            OwnerTaxId = Clean(request.OwnerTaxId),
            OwnerFullName = Clean(request.OwnerFullName),
            OwnerBirthDate = Clean(request.OwnerBirthDate),
            OwnerStreet = Clean(request.OwnerStreet),
            OwnerZipCity = Clean(request.OwnerZipCity),
            OwnerZipCode = Clean(request.OwnerZipCode),
            OwnerCity = Clean(request.OwnerCity),
            Phone = Clean(request.Phone),
            Email = Clean(request.Email),
            FirstName = Clean(request.FirstName),
            LastName = Clean(request.LastName),
            ZipCode = Clean(request.ZipCode),
            City = Clean(request.City),
            CountryIso = string.IsNullOrWhiteSpace(request.CountryIso) ? "DE" : request.CountryIso.Trim().ToUpperInvariant(),
            JtlCustomerNumber = Clean(request.JtlCustomerNumber),
            Source = role,
            Status = DetermineInitialStatus(request),
            CreatedAtUtc = now,
            UpdatedAtUtc = now
        };

        _db.Contacts.Add(record);
        await _db.SaveChangesAsync(ct);

        return CreatedAtAction(nameof(GetByCode), new { code = record.PublicCode }, MapToResponse(record));
    }

    /// <summary>
    /// Looks up a contact by PublicCode or full QR payload (e.g. "IT-4829AB" or "ILKTEMAS:IT-4829AB").
    /// </summary>
    [HttpGet("{code}")]
    public async Task<ActionResult<ContactResponse>> GetByCode(string code, CancellationToken ct)
    {
        var normalized = NormalizeCode(code);
        var record = await _db.Contacts.AsNoTracking()
            .FirstOrDefaultAsync(c => c.PublicCode == normalized, ct);

        if (record == null)
            return NotFound(new { error = $"'{normalized}' kodlu kayıt bulunamadı." });

        return Ok(MapToResponse(record));
    }

    /// <summary>
    /// Lists and searches contacts by code, note, name, company, phone, or JTL Kundennummer.
    /// </summary>
    [HttpGet]
    public async Task<ActionResult<List<ContactResponse>>> List(
        [FromQuery] string? q,
        [FromQuery] ContactStatus? status,
        [FromQuery] int limit = 50,
        CancellationToken ct = default)
    {
        limit = Math.Clamp(limit, 1, 200);

        IQueryable<ContactRecord> query = _db.Contacts.AsNoTracking();

        if (status.HasValue)
        {
            query = query.Where(c => c.Status == status.Value);
        }

        if (!string.IsNullOrWhiteSpace(q))
        {
            var term = q.Trim().ToLower();
            var strippedTerm = NormalizeCode(q).ToLower();
            query = query.Where(c =>
                c.PublicCode.ToLower().Contains(strippedTerm) ||
                (c.QuickNote != null && c.QuickNote.ToLower().Contains(term)) ||
                (c.CompanyName != null && c.CompanyName.ToLower().Contains(term)) ||
                (c.OwnerFullName != null && c.OwnerFullName.ToLower().Contains(term)) ||
                (c.FirstName != null && c.FirstName.ToLower().Contains(term)) ||
                (c.LastName != null && c.LastName.ToLower().Contains(term)) ||
                (c.Phone != null && c.Phone.ToLower().Contains(term)) ||
                (c.JtlCustomerNumber != null && c.JtlCustomerNumber.ToLower().Contains(term)));
        }

        var items = await query
            .OrderByDescending(c => c.CreatedAtUtc)
            .Take(limit)
            .ToListAsync(ct);

        return Ok(items.Select(MapToResponse).ToList());
    }

    /// <summary>
    /// Updates customer details, quick note, status, or manual JTL Kundennummer.
    /// </summary>
    [HttpPut("{code}")]
    public async Task<ActionResult<ContactResponse>> Update(string code, [FromBody] UpdateContactRequest request, CancellationToken ct)
    {
        var normalized = NormalizeCode(code);
        var record = await _db.Contacts.FirstOrDefaultAsync(c => c.PublicCode == normalized, ct);
        if (record == null)
            return NotFound(new { error = $"'{normalized}' kodlu kayıt bulunamadı." });

        if (request.QuickNote != null) record.QuickNote = Clean(request.QuickNote);
        if (request.PhotoConsentGiven == true && record.PhotoConsentAtUtc == null) record.PhotoConsentAtUtc = DateTime.UtcNow;
        if (request.CompanyName != null) record.CompanyName = Clean(request.CompanyName);
        if (request.Street != null) record.Street = Clean(request.Street);
        if (request.CompanyZipCity != null) record.CompanyZipCity = Clean(request.CompanyZipCity);
        if (request.VatId != null) record.VatId = Clean(request.VatId);
        if (request.Salutation != null) record.Salutation = Clean(request.Salutation);
        if (request.OwnerTaxId != null) record.OwnerTaxId = Clean(request.OwnerTaxId);
        if (request.OwnerFullName != null) record.OwnerFullName = Clean(request.OwnerFullName);
        if (request.OwnerBirthDate != null) record.OwnerBirthDate = Clean(request.OwnerBirthDate);
        if (request.OwnerStreet != null) record.OwnerStreet = Clean(request.OwnerStreet);
        if (request.OwnerZipCity != null) record.OwnerZipCity = Clean(request.OwnerZipCity);
        if (request.OwnerZipCode != null) record.OwnerZipCode = Clean(request.OwnerZipCode);
        if (request.OwnerCity != null) record.OwnerCity = Clean(request.OwnerCity);
        if (request.Phone != null) record.Phone = Clean(request.Phone);
        if (request.Email != null) record.Email = Clean(request.Email);
        if (request.FirstName != null) record.FirstName = Clean(request.FirstName);
        if (request.LastName != null) record.LastName = Clean(request.LastName);
        if (request.ZipCode != null) record.ZipCode = Clean(request.ZipCode);
        if (request.City != null) record.City = Clean(request.City);
        if (request.CountryIso != null) record.CountryIso = string.IsNullOrWhiteSpace(request.CountryIso) ? "DE" : request.CountryIso.Trim().ToUpperInvariant();
        if (request.JtlCustomerNumber != null) record.JtlCustomerNumber = Clean(request.JtlCustomerNumber);

        if (request.Status.HasValue)
        {
            record.Status = request.Status.Value;
        }
        else if (record.Status == ContactStatus.New && HasDetailedInfo(record))
        {
            record.Status = ContactStatus.InfoComplete;
        }

        record.UpdatedAtUtc = DateTime.UtcNow;
        await _db.SaveChangesAsync(ct);

        return Ok(MapToResponse(record));
    }

    /// <summary>
    /// Uploads or replaces the customer photo for a contact.
    /// </summary>
    [HttpPost("{code}/photo")]
    [RequestSizeLimit(15 * 1024 * 1024)]
    public async Task<ActionResult<ContactResponse>> UploadPhoto(string code, IFormFile file, CancellationToken ct)
    {
        var normalized = NormalizeCode(code);
        var record = await _db.Contacts.FirstOrDefaultAsync(c => c.PublicCode == normalized, ct);
        if (record == null)
            return NotFound(new { error = $"'{normalized}' kodlu kayıt bulunamadı." });

        try
        {
            var oldFile = record.PhotoFileName;
            var newFile = await _photoStorage.SavePhotoAsync(record.PublicCode, file, ct);
            record.PhotoFileName = newFile;
            record.UpdatedAtUtc = DateTime.UtcNow;

            await _db.SaveChangesAsync(ct);

            if (!string.IsNullOrWhiteSpace(oldFile))
                _photoStorage.DeletePhoto(oldFile);

            return Ok(MapToResponse(record));
        }
        catch (ArgumentException ex)
        {
            return BadRequest(new { error = ex.Message });
        }
    }

    /// <summary>
    /// Streams the customer photo.
    /// </summary>
    [HttpGet("{code}/photo")]
    public async Task<IActionResult> GetPhoto(string code, CancellationToken ct)
    {
        var normalized = NormalizeCode(code);
        var record = await _db.Contacts.AsNoTracking()
            .FirstOrDefaultAsync(c => c.PublicCode == normalized, ct);

        if (record == null || string.IsNullOrWhiteSpace(record.PhotoFileName))
            return NotFound(new { error = "Fotoğraf bulunamadı." });

        var fullPath = _photoStorage.GetFullPath(record.PhotoFileName);
        if (fullPath == null)
            return NotFound(new { error = "Fotoğraf dosyası diskte bulunamadı." });

        var contentType = _photoStorage.GetContentType(record.PhotoFileName);
        return PhysicalFile(fullPath, contentType);
    }

    /// <summary>
    /// Marks the cash register / order as delivered and schedules DSGVO photo expiration.
    /// </summary>
    [HttpPost("{code}/deliver")]
    public async Task<ActionResult<ContactResponse>> MarkDelivered(string code, CancellationToken ct)
    {
        var normalized = NormalizeCode(code);
        var record = await _db.Contacts.FirstOrDefaultAsync(c => c.PublicCode == normalized, ct);
        if (record == null)
            return NotFound(new { error = $"'{normalized}' kodlu kayıt bulunamadı." });

        var now = DateTime.UtcNow;
        record.Status = ContactStatus.Delivered;
        record.DeliveredAtUtc = now;
        record.UpdatedAtUtc = now;

        if (_options.PhotoRetentionDaysAfterDelivery > 0 && !string.IsNullOrWhiteSpace(record.PhotoFileName))
        {
            record.PhotoExpiresAtUtc = now.AddDays(_options.PhotoRetentionDaysAfterDelivery);
        }

        await _db.SaveChangesAsync(ct);
        return Ok(MapToResponse(record));
    }

    /// <summary>
    /// Creates the customer in JTL-Wawi 1.9/1.10+ via official REST API and links the returned Kundennummer.
    /// </summary>
    [HttpPost("{code}/sync-jtl")]
    public async Task<ActionResult<JtlSyncResult>> SyncToJtl(string code, CancellationToken ct)
    {
        var normalized = NormalizeCode(code);
        var record = await _db.Contacts.FirstOrDefaultAsync(c => c.PublicCode == normalized, ct);
        if (record == null)
            return NotFound(new { error = $"'{normalized}' kodlu kayıt bulunamadı." });

        if (!string.IsNullOrWhiteSpace(record.JtlCustomerNumber))
        {
            return Ok(new JtlSyncResult
            {
                Success = true,
                Message = $"Bu kayıt zaten JTL-Wawi müşterisi ({record.JtlCustomerNumber}) ile eşleştirilmiş.",
                JtlCustomerId = record.JtlCustomerId,
                JtlCustomerNumber = record.JtlCustomerNumber
            });
        }

        var result = _sqlDirectService.IsConfigured
            ? await _sqlDirectService.CreateCustomerAsync(record, ct)
            : (_csvExportService.IsConfigured
                ? await _csvExportService.ExportCustomerAsync(record, ct)
                : (_ameiseService.IsConfigured
                    ? await _ameiseService.CreateCustomerAsync(record, ct)
                    : await _jtlClient.CreateCustomerAsync(record, ct)));
        if (!result.Success)
            return BadRequest(result);

        if (result.JtlCustomerId.HasValue)
            record.JtlCustomerId = result.JtlCustomerId;
        if (!string.IsNullOrWhiteSpace(result.JtlCustomerNumber))
            record.JtlCustomerNumber = result.JtlCustomerNumber;
        record.JtlSyncedAtUtc = DateTime.UtcNow;
        if (record.Status != ContactStatus.Delivered)
            record.Status = ContactStatus.JtlSynced;
        record.UpdatedAtUtc = DateTime.UtcNow;

        await _db.SaveChangesAsync(ct);
        return Ok(result);
    }

    private async Task<string> GenerateUniqueCodeAsync(CancellationToken ct)
    {
        for (int attempt = 0; attempt < 10; attempt++)
        {
            var candidate = PublicCodeGenerator.Generate(_options.CodePrefix, 6);
            var exists = await _db.Contacts.AnyAsync(c => c.PublicCode == candidate, ct);
            if (!exists)
                return candidate;
        }

        return $"{_options.CodePrefix}-{Guid.NewGuid().ToString("N")[..8].ToUpperInvariant()}";
    }

    private string NormalizeCode(string raw)
    {
        var trimmed = raw.Trim();
        if (trimmed.StartsWith(_options.QrPrefix, StringComparison.OrdinalIgnoreCase))
            trimmed = trimmed[_options.QrPrefix.Length..];
        return trimmed.Trim().ToUpperInvariant();
    }

    private static string? Clean(string? value) =>
        string.IsNullOrWhiteSpace(value) ? null : value.Trim();

    private static ContactStatus DetermineInitialStatus(CreateContactRequest req)
    {
        if (!string.IsNullOrWhiteSpace(req.JtlCustomerNumber))
            return ContactStatus.JtlSynced;
        if (!string.IsNullOrWhiteSpace(req.CompanyName) ||
            !string.IsNullOrWhiteSpace(req.OwnerFullName) ||
            (!string.IsNullOrWhiteSpace(req.FirstName) && !string.IsNullOrWhiteSpace(req.LastName)))
            return ContactStatus.InfoComplete;
        return ContactStatus.New;
    }

    private static bool HasDetailedInfo(ContactRecord c) =>
        !string.IsNullOrWhiteSpace(c.CompanyName) ||
        !string.IsNullOrWhiteSpace(c.OwnerFullName) ||
        (!string.IsNullOrWhiteSpace(c.FirstName) && !string.IsNullOrWhiteSpace(c.LastName));

    private ContactResponse MapToResponse(ContactRecord c)
    {
        var hasPhoto = !string.IsNullOrWhiteSpace(c.PhotoFileName);
        return new ContactResponse
        {
            Id = c.Id,
            PublicCode = c.PublicCode,
            QrPayload = $"{_options.QrPrefix}{c.PublicCode}",
            QuickNote = c.QuickNote,
            HasPhoto = hasPhoto,
            PhotoUrl = hasPhoto ? $"/api/contacts/{c.PublicCode}/photo" : null,
            PhotoConsentAtUtc = c.PhotoConsentAtUtc,
            PhotoExpiresAtUtc = c.PhotoExpiresAtUtc,
            CompanyName = c.CompanyName,
            Street = c.Street,
            CompanyZipCity = c.CompanyZipCity,
            VatId = c.VatId,
            Salutation = c.Salutation,
            OwnerTaxId = c.OwnerTaxId,
            OwnerFullName = c.OwnerFullName,
            OwnerBirthDate = c.OwnerBirthDate,
            OwnerStreet = c.OwnerStreet,
            OwnerZipCity = c.OwnerZipCity,
            OwnerZipCode = c.OwnerZipCode,
            OwnerCity = c.OwnerCity,
            Phone = c.Phone,
            Email = c.Email,
            FirstName = c.FirstName,
            LastName = c.LastName,
            ZipCode = c.ZipCode,
            City = c.City,
            CountryIso = c.CountryIso,
            JtlCustomerId = c.JtlCustomerId,
            JtlCustomerNumber = c.JtlCustomerNumber,
            JtlSyncedAtUtc = c.JtlSyncedAtUtc,
            Status = c.Status.ToString(),
            Source = c.Source,
            CreatedAtUtc = c.CreatedAtUtc,
            UpdatedAtUtc = c.UpdatedAtUtc,
            DeliveredAtUtc = c.DeliveredAtUtc
        };
    }
}
