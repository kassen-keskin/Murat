using System.ComponentModel.DataAnnotations;

namespace IlkTemas.Api.Models;

public enum ContactStatus
{
    New = 0,
    InfoComplete = 1,
    JtlSynced = 2,
    Delivered = 3,
    Archived = 4
}

public class ContactRecord
{
    [Key]
    public Guid Id { get; set; } = Guid.NewGuid();

    /// <summary>
    /// Short human-readable unique code (e.g. IT-4829AB). Embedded in QR as ILKTEMAS:IT-4829AB.
    /// </summary>
    [Required]
    [MaxLength(32)]
    public string PublicCode { get; set; } = string.Empty;

    /// <summary>
    /// Optional single-line quick note from initial contact.
    /// </summary>
    [MaxLength(500)]
    public string? QuickNote { get; set; }

    /// <summary>
    /// Optional stored photo filename in PhotoStoragePath.
    /// </summary>
    [MaxLength(255)]
    public string? PhotoFileName { get; set; }

    /// <summary>
    /// DSGVO / GDPR consent timestamp when customer agreed to photo storage.
    /// </summary>
    public DateTime? PhotoConsentAtUtc { get; set; }

    /// <summary>
    /// DSGVO / GDPR automatic photo expiration timestamp (set after delivery).
    /// </summary>
    public DateTime? PhotoExpiresAtUtc { get; set; }

    // --- Firmen Daten (Optional) ---
    [MaxLength(200)]
    public string? CompanyName { get; set; }

    [MaxLength(200)]
    public string? Street { get; set; }

    [MaxLength(120)]
    public string? CompanyZipCity { get; set; }

    [MaxLength(50)]
    public string? VatId { get; set; }

    // --- Inhaber Daten (Optional) ---
    [MaxLength(20)]
    public string? Salutation { get; set; }

    [MaxLength(64)]
    public string? OwnerTaxId { get; set; }

    [MaxLength(150)]
    public string? OwnerFullName { get; set; }

    [MaxLength(32)]
    public string? OwnerBirthDate { get; set; }

    [MaxLength(200)]
    public string? OwnerStreet { get; set; }

    [MaxLength(120)]
    public string? OwnerZipCity { get; set; }

    [MaxLength(20)]
    public string? OwnerZipCode { get; set; }

    [MaxLength(100)]
    public string? OwnerCity { get; set; }

    [MaxLength(50)]
    public string? Phone { get; set; }

    [MaxLength(150)]
    public string? Email { get; set; }

    // Legacy / helper fields kept for backward compatibility
    [MaxLength(100)]
    public string? FirstName { get; set; }

    [MaxLength(100)]
    public string? LastName { get; set; }

    [MaxLength(20)]
    public string? ZipCode { get; set; }

    [MaxLength(100)]
    public string? City { get; set; }

    [MaxLength(2)]
    public string? CountryIso { get; set; } = "DE";

    // JTL-Wawi linkage
    public int? JtlCustomerId { get; set; }

    [MaxLength(64)]
    public string? JtlCustomerNumber { get; set; }

    public DateTime? JtlSyncedAtUtc { get; set; }

    public ContactStatus Status { get; set; } = ContactStatus.New;

    /// <summary>
    /// Source of creation: "Staff" or "Kiosk".
    /// </summary>
    [MaxLength(32)]
    public string Source { get; set; } = "Staff";

    public DateTime CreatedAtUtc { get; set; } = DateTime.UtcNow;
    public DateTime UpdatedAtUtc { get; set; } = DateTime.UtcNow;
    public DateTime? DeliveredAtUtc { get; set; }
}
