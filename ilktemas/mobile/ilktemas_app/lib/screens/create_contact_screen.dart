import 'dart:io';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import '../services/api_service.dart';
import '../services/settings_service.dart';
import 'qr_card_screen.dart';

class CreateContactScreen extends StatefulWidget {
  final AppSettings settings;
  const CreateContactScreen({super.key, required this.settings});

  @override
  State<CreateContactScreen> createState() => _CreateContactScreenState();
}

class _CreateContactScreenState extends State<CreateContactScreen> {
  final _quickNoteCtrl = TextEditingController();

  // Firmen Daten
  final _companyNameCtrl = TextEditingController();
  final _companyStreetCtrl = TextEditingController();
  final _companyZipCtrl = TextEditingController();
  final _companyCityCtrl = TextEditingController();
  final _vatIdCtrl = TextEditingController();

  // Inhaber Daten
  String _salutation = '';
  final _ownerTaxIdCtrl = TextEditingController();
  final _ownerFirstNameCtrl = TextEditingController();
  final _ownerLastNameCtrl = TextEditingController();
  final _ownerBirthDateCtrl = TextEditingController();
  final _ownerStreetCtrl = TextEditingController();
  final _ownerZipCtrl = TextEditingController();
  final _ownerCityCtrl = TextEditingController();
  final _ownerWhatsAppCtrl = TextEditingController();
  final _ownerEmailCtrl = TextEditingController();

  final _jtlNrCtrl = TextEditingController();

  final _picker = ImagePicker();
  File? _photoFile;
  bool _photoConsent = true;
  bool _saving = false;

  @override
  void dispose() {
    _quickNoteCtrl.dispose();
    _companyNameCtrl.dispose();
    _companyStreetCtrl.dispose();
    _companyZipCtrl.dispose();
    _companyCityCtrl.dispose();
    _vatIdCtrl.dispose();
    _ownerTaxIdCtrl.dispose();
    _ownerFirstNameCtrl.dispose();
    _ownerLastNameCtrl.dispose();
    _ownerBirthDateCtrl.dispose();
    _ownerStreetCtrl.dispose();
    _ownerZipCtrl.dispose();
    _ownerCityCtrl.dispose();
    _ownerWhatsAppCtrl.dispose();
    _ownerEmailCtrl.dispose();
    _jtlNrCtrl.dispose();
    super.dispose();
  }

  Future<void> _pickPhoto(ImageSource source) async {
    final picked = await _picker.pickImage(
      source: source,
      maxWidth: 1280,
      imageQuality: 80,
    );
    if (picked != null && mounted) {
      setState(() => _photoFile = File(picked.path));
    }
  }

  Future<void> _submit() async {
    setState(() => _saving = true);
    try {
      final fullName = [_ownerLastNameCtrl.text.trim(), _ownerFirstNameCtrl.text.trim()]
          .where((s) => s.isNotEmpty)
          .join(' ');
      final compZipCity = [_companyZipCtrl.text.trim(), _companyCityCtrl.text.trim()]
          .where((s) => s.isNotEmpty)
          .join(' ');
      final ownerZipCity = [_ownerZipCtrl.text.trim(), _ownerCityCtrl.text.trim()]
          .where((s) => s.isNotEmpty)
          .join(' ');

      final api = ApiService(widget.settings);
      final payload = <String, dynamic>{
        'quickNote': _quickNoteCtrl.text,
        'photoConsentGiven': _photoFile != null && _photoConsent,
        'companyName': _companyNameCtrl.text,
        'street': _companyStreetCtrl.text,
        'zipCode': _companyZipCtrl.text,
        'city': _companyCityCtrl.text,
        'companyZipCity': compZipCity,
        'vatId': _vatIdCtrl.text,
        'salutation': _salutation,
        'ownerTaxId': _ownerTaxIdCtrl.text,
        'firstName': _ownerFirstNameCtrl.text,
        'lastName': _ownerLastNameCtrl.text,
        'ownerFullName': fullName,
        'ownerBirthDate': _ownerBirthDateCtrl.text,
        'ownerStreet': _ownerStreetCtrl.text,
        'ownerZipCode': _ownerZipCtrl.text,
        'ownerCity': _ownerCityCtrl.text,
        'ownerZipCity': ownerZipCity,
        'phone': _ownerWhatsAppCtrl.text,
        'email': _ownerEmailCtrl.text,
        'countryIso': 'DE',
        'jtlCustomerNumber': _jtlNrCtrl.text,
      };

      var contact = await api.createContact(payload);
      if (_photoFile != null) {
        contact = await api.uploadPhoto(contact.publicCode, _photoFile!);
      }

      if (!mounted) return;
      Navigator.pushReplacement(
        context,
        MaterialPageRoute(
          builder: (_) => QrCardScreen(settings: widget.settings, contact: contact),
        ),
      );
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Kayıt hatası: ${e.toString().replaceFirst("Exception: ", "")}')),
      );
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Yeni İlk Temas')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          const Text(
            'Hiçbir alan zorunlu değildir. Boş bırakıp doğrudan benzersiz QR kod üretebilirsiniz.',
            style: TextStyle(color: Colors.black54),
          ),
          const SizedBox(height: 16),
          TextField(
            controller: _quickNoteCtrl,
            decoration: const InputDecoration(
              labelText: 'Kısa Not / İsim (Opsiyonel)',
              hintText: 'Örn: Dönerci Ahmet - 2 kasa soruldu',
              border: OutlineInputBorder(),
              prefixIcon: Icon(Icons.note_alt_outlined),
            ),
          ),
          const SizedBox(height: 16),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const Text(
                    'Müşteri Fotoğrafı (Opsiyonel)',
                    style: TextStyle(fontWeight: FontWeight.w600),
                  ),
                  const SizedBox(height: 8),
                  if (_photoFile != null) ...[
                    ClipRRect(
                      borderRadius: BorderRadius.circular(8),
                      child: Image.file(_photoFile!, height: 220, fit: BoxFit.cover),
                    ),
                    CheckboxListTile(
                      value: _photoConsent,
                      onChanged: (v) => setState(() => _photoConsent = v ?? true),
                      title: const Text('Müşteri fotoğraf çekimine sözlü/yazılı onay verdi (DSGVO)'),
                      contentPadding: EdgeInsets.zero,
                    ),
                  ],
                  Row(
                    children: [
                      Expanded(
                        child: OutlinedButton.icon(
                          onPressed: () => _pickPhoto(ImageSource.camera),
                          icon: const Icon(Icons.camera_alt),
                          label: Text(_photoFile == null ? 'Fotoğraf Çek' : 'Yeniden Çek'),
                        ),
                      ),
                      const SizedBox(width: 8),
                      OutlinedButton.icon(
                        onPressed: () => _pickPhoto(ImageSource.gallery),
                        icon: const Icon(Icons.photo_library),
                        label: const Text('Galeri'),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),
          ExpansionTile(
            title: const Text('Detaylı Müşteri Bilgileri (Opsiyonel)'),
            subtitle: const Text('Firma & Inhaber bilgileri (JTL-Wawi / WhatsApp için)'),
            childrenPadding: const EdgeInsets.only(bottom: 12),
            children: [
              _sectionHeader('Firma Bilgileri (Firmen Daten)'),
              _field(_companyNameCtrl, 'Firmen Name'),
              _field(_companyStreetCtrl, 'Firmen Straße Hausnummer'),
              Row(
                children: [
                  SizedBox(
                    width: 130,
                    child: _field(_companyZipCtrl, 'Firmen PLZ', keyboard: TextInputType.number),
                  ),
                  const SizedBox(width: 10),
                  Expanded(child: _field(_companyCityCtrl, 'Firmen Ort')),
                ],
              ),
              _field(_vatIdCtrl, 'Firmen Umsatz-Steuernummer'),
              const SizedBox(height: 10),
              _sectionHeader('İşletme Sahibi (Inhaber Daten)'),
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 6),
                child: DropdownButtonFormField<String>(
                  initialValue: _salutation,
                  decoration: const InputDecoration(
                    labelText: 'Anrede (Herr / Frau)',
                    border: OutlineInputBorder(),
                    isDense: true,
                  ),
                  items: const [
                    DropdownMenuItem(value: '', child: Text('Seçiniz / Bitte wählen')),
                    DropdownMenuItem(value: 'Herr', child: Text('Herr')),
                    DropdownMenuItem(value: 'Frau', child: Text('Frau')),
                  ],
                  onChanged: (v) => setState(() => _salutation = v ?? ''),
                ),
              ),
              _field(_ownerTaxIdCtrl, 'Inhaber Steuer-Identifikationsnummer'),
              Row(
                children: [
                  Expanded(child: _field(_ownerFirstNameCtrl, 'Inhaber Vorname')),
                  const SizedBox(width: 10),
                  Expanded(child: _field(_ownerLastNameCtrl, 'Inhaber Nachname')),
                ],
              ),
              _field(_ownerBirthDateCtrl, 'Inhaber Geburtsdatum', hint: 'TT.MM.JJJJ'),
              _field(_ownerStreetCtrl, 'Inhaber Straße Hausnummer'),
              Row(
                children: [
                  SizedBox(
                    width: 130,
                    child: _field(_ownerZipCtrl, 'Inhaber PLZ', keyboard: TextInputType.number),
                  ),
                  const SizedBox(width: 10),
                  Expanded(child: _field(_ownerCityCtrl, 'Inhaber Ort')),
                ],
              ),
              _field(_ownerWhatsAppCtrl, 'Inhaber WhatsApp', keyboard: TextInputType.phone),
              _field(_ownerEmailCtrl, 'Inhaber E-Mail', keyboard: TextInputType.emailAddress),
              const SizedBox(height: 10),
              _field(_jtlNrCtrl, 'Mevcut JTL Kundennummer (Opsiyonel)'),
            ],
          ),
          const SizedBox(height: 20),
          FilledButton.icon(
            style: FilledButton.styleFrom(
              padding: const EdgeInsets.symmetric(vertical: 16),
            ),
            onPressed: _saving ? null : _submit,
            icon: _saving
                ? const SizedBox(
                    width: 20,
                    height: 20,
                    child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                  )
                : const Icon(Icons.qr_code_2),
            label: Text(_saving ? 'Oluşturuluyor...' : 'Kaydet ve QR Kod Oluştur'),
          ),
        ],
      ),
    );
  }

  Widget _sectionHeader(String title) {
    return Align(
      alignment: Alignment.centerLeft,
      child: Padding(
        padding: const EdgeInsets.only(top: 6, bottom: 4),
        child: Text(
          title,
          style: const TextStyle(fontWeight: FontWeight.bold, color: Colors.blueGrey),
        ),
      ),
    );
  }

  Widget _field(TextEditingController ctrl, String label, {String? hint, TextInputType? keyboard}) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: TextField(
        controller: ctrl,
        keyboardType: keyboard,
        decoration: InputDecoration(
          labelText: label,
          hintText: hint,
          border: const OutlineInputBorder(),
          isDense: true,
        ),
      ),
    );
  }
}
