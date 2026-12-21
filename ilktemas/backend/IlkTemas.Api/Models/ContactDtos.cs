namespace IlkTemas.Api.Models;

public class CreateContactRequest
{
    public string? QuickNote { get; set; }
    public bool PhotoConsentGiven { get; set; }

    // Firmen Daten
    public string? CompanyName { get; set; }
    public string? Street { get; set; }
    public string? CompanyZipCity { get; set; }
    public string? VatId { get; set; }

    // Inhaber Daten
    public string? Salutation { get; set; }
    public string? OwnerTaxId { get; set; }
    public string? OwnerFullName { get; set; }
    public string? OwnerBirthDate { get; set; }
    public string? OwnerStreet { get; set; }
    public string? OwnerZipCity { get; set; }
    public string? OwnerZipCode { get; set; }
    public string? OwnerCity { get; set; }
    public string? Phone { get; set; }
    public string? Email { get; set; }

    // Optional legacy / JTL fields
    public string? FirstName { get; set; }
    public string? LastName { get; set; }
    public string? ZipCode { get; set; }
    public string? City { get; set; }
    public string? CountryIso { get; set; }
    public string? JtlCustomerNumber { get; set; }
}

public class UpdateContactRequest
{
    public string? QuickNote { get; set; }
    public bool? PhotoConsentGiven { get; set; }

    // Firmen Daten
    public string? CompanyName { get; set; }
    public string? Street { get; set; }
    public string? CompanyZipCity { get; set; }
    public string? VatId { get; set; }

    // Inhaber Daten
    public string? Salutation { get; set; }
    public string? OwnerTaxId { get; set; }
    public string? OwnerFullName { get; set; }
    public string? OwnerBirthDate { get; set; }
    public string? OwnerStreet { get; set; }
    public string? OwnerZipCity { get; set; }
    public string? OwnerZipCode { get; set; }
    public string? OwnerCity { get; set; }
    public string? Phone { get; set; }
    public string? Email { get; set; }

    // Optional legacy / JTL fields
    public string? FirstName { get; set; }
    public string? LastName { get; set; }
    public string? ZipCode { get; set; }
    public string? City { get; set; }
    public string? CountryIso { get; set; }
    public string? JtlCustomerNumber { get; set; }
    public ContactStatus? Status { get; set; }
}

public class ContactResponse
{
    public Guid Id { get; set; }
    public string PublicCode { get; set; } = string.Empty;
    public string QrPayload { get; set; } = string.Empty;
    public string? QuickNote { get; set; }
    public bool HasPhoto { get; set; }
    public string? PhotoUrl { get; set; }
    public DateTime? PhotoConsentAtUtc { get; set; }
    public DateTime? PhotoExpiresAtUtc { get; set; }

    // Firmen Daten
    public string? CompanyName { get; set; }
    public string? Street { get; set; }
    public string? CompanyZipCity { get; set; }
    public string? VatId { get; set; }

    // Inhaber Daten
    public string? Salutation { get; set; }
    public string? OwnerTaxId { get; set; }
    public string? OwnerFullName { get; set; }
    public string? OwnerBirthDate { get; set; }
    public string? OwnerStreet { get; set; }
    public string? OwnerZipCity { get; set; }
    public string? OwnerZipCode { get; set; }
    public string? OwnerCity { get; set; }
    public string? Phone { get; set; }
    public string? Email { get; set; }

    // Legacy / JTL fields
    public string? FirstName { get; set; }
    public string? LastName { get; set; }
    public string? ZipCode { get; set; }
    public string? City { get; set; }
    public string? CountryIso { get; set; }

    public int? JtlCustomerId { get; set; }
    public string? JtlCustomerNumber { get; set; }
    public DateTime? JtlSyncedAtUtc { get; set; }

    public string Status { get; set; } = string.Empty;
    public string Source { get; set; } = string.Empty;
    public DateTime CreatedAtUtc { get; set; }
    public DateTime UpdatedAtUtc { get; set; }
    public DateTime? DeliveredAtUtc { get; set; }

    public bool IsReadyForJtlSync =>
        !string.IsNullOrWhiteSpace(CompanyName) ||
        !string.IsNullOrWhiteSpace(OwnerFullName) ||
        (!string.IsNullOrWhiteSpace(FirstName) && !string.IsNullOrWhiteSpace(LastName));
}

public class JtlSyncResult
{
    public bool Success { get; set; }
    public string Message { get; set; } = string.Empty;
    public int? JtlCustomerId { get; set; }
    public string? JtlCustomerNumber { get; set; }
}
