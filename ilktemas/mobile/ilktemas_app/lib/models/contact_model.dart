class ContactModel {
  final String id;
  final String publicCode;
  final String qrPayload;
  final String? quickNote;
  final bool hasPhoto;
  final String? photoUrl;
  final DateTime? photoConsentAtUtc;
  final DateTime? photoExpiresAtUtc;

  // Firmen Daten
  final String? companyName;
  final String? street;
  final String? companyZipCity;
  final String? vatId;

  // Inhaber Daten
  final String? salutation;
  final String? ownerTaxId;
  final String? ownerFullName;
  final String? ownerBirthDate;
  final String? ownerStreet;
  final String? ownerZipCity;
  final String? ownerZipCode;
  final String? ownerCity;
  final String? phone;
  final String? email;

  // Legacy / JTL fields
  final String? firstName;
  final String? lastName;
  final String? zipCode;
  final String? city;
  final String? countryIso;

  final int? jtlCustomerId;
  final String? jtlCustomerNumber;
  final DateTime? jtlSyncedAtUtc;

  final String status;
  final String source;
  final DateTime createdAtUtc;
  final DateTime updatedAtUtc;
  final DateTime? deliveredAtUtc;
  final bool isReadyForJtlSync;

  ContactModel({
    required this.id,
    required this.publicCode,
    required this.qrPayload,
    this.quickNote,
    required this.hasPhoto,
    this.photoUrl,
    this.photoConsentAtUtc,
    this.photoExpiresAtUtc,
    this.companyName,
    this.street,
    this.companyZipCity,
    this.vatId,
    this.salutation,
    this.ownerTaxId,
    this.ownerFullName,
    this.ownerBirthDate,
    this.ownerStreet,
    this.ownerZipCity,
    this.ownerZipCode,
    this.ownerCity,
    this.phone,
    this.email,
    this.firstName,
    this.lastName,
    this.zipCode,
    this.city,
    this.countryIso,
    this.jtlCustomerId,
    this.jtlCustomerNumber,
    this.jtlSyncedAtUtc,
    required this.status,
    required this.source,
    required this.createdAtUtc,
    required this.updatedAtUtc,
    this.deliveredAtUtc,
    required this.isReadyForJtlSync,
  });

  String get displayTitle {
    if (companyName != null && companyName!.isNotEmpty) return companyName!;
    if (ownerFullName != null && ownerFullName!.isNotEmpty) return ownerFullName!;
    final fullName = [firstName, lastName]
        .where((s) => s != null && s.trim().isNotEmpty)
        .join(' ');
    if (fullName.isNotEmpty) return fullName;
    if (quickNote != null && quickNote!.isNotEmpty) return quickNote!;
    return publicCode;
  }

  String get statusLabel {
    switch (status) {
      case 'New':
        return 'İlk Temas';
      case 'InfoComplete':
        return 'Bilgi Tamam';
      case 'JtlSynced':
        return 'JTL Aktarıldı';
      case 'Delivered':
        return 'Teslim Edildi';
      case 'Archived':
        return 'Arşiv';
      default:
        return status;
    }
  }

  factory ContactModel.fromJson(Map<String, dynamic> json) {
    return ContactModel(
      id: json['id'] as String,
      publicCode: json['publicCode'] as String,
      qrPayload: json['qrPayload'] as String,
      quickNote: json['quickNote'] as String?,
      hasPhoto: json['hasPhoto'] as bool? ?? false,
      photoUrl: json['photoUrl'] as String?,
      photoConsentAtUtc: _parseDate(json['photoConsentAtUtc']),
      photoExpiresAtUtc: _parseDate(json['photoExpiresAtUtc']),
      companyName: json['companyName'] as String?,
      street: json['street'] as String?,
      companyZipCity: json['companyZipCity'] as String?,
      vatId: json['vatId'] as String?,
      salutation: json['salutation'] as String?,
      ownerTaxId: json['ownerTaxId'] as String?,
      ownerFullName: json['ownerFullName'] as String?,
      ownerBirthDate: json['ownerBirthDate'] as String?,
      ownerStreet: json['ownerStreet'] as String?,
      ownerZipCity: json['ownerZipCity'] as String?,
      ownerZipCode: json['ownerZipCode'] as String?,
      ownerCity: json['ownerCity'] as String?,
      phone: json['phone'] as String?,
      email: json['email'] as String?,
      firstName: json['firstName'] as String?,
      lastName: json['lastName'] as String?,
      zipCode: json['zipCode'] as String?,
      city: json['city'] as String?,
      countryIso: json['countryIso'] as String?,
      jtlCustomerId: json['jtlCustomerId'] as int?,
      jtlCustomerNumber: json['jtlCustomerNumber'] as String?,
      jtlSyncedAtUtc: _parseDate(json['jtlSyncedAtUtc']),
      status: json['status'] as String? ?? 'New',
      source: json['source'] as String? ?? 'Staff',
      createdAtUtc: _parseDate(json['createdAtUtc']) ?? DateTime.now().toUtc(),
      updatedAtUtc: _parseDate(json['updatedAtUtc']) ?? DateTime.now().toUtc(),
      deliveredAtUtc: _parseDate(json['deliveredAtUtc']),
      isReadyForJtlSync: json['isReadyForJtlSync'] as bool? ?? false,
    );
  }

  static DateTime? _parseDate(dynamic val) {
    if (val is String && val.isNotEmpty) {
      return DateTime.tryParse(val);
    }
    return null;
  }
}
