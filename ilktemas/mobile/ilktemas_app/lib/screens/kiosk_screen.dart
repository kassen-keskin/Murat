import 'dart:io';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import 'package:qr_flutter/qr_flutter.dart';
import '../models/contact_model.dart';
import '../services/api_service.dart';
import '../services/settings_service.dart';

/// Tablet Self-Service (Kiosk) Mode:
/// Customers can enter their own details, take a selfie with DSGVO consent,
/// and receive their own QR code on screen — with zero access to other customers.
class KioskScreen extends StatefulWidget {
  final AppSettings settings;
  const KioskScreen({super.key, required this.settings});

  @override
  State<KioskScreen> createState() => _KioskScreenState();
}

class _KioskScreenState extends State<KioskScreen> {
  final _companyCtrl = TextEditingController();
  final _companyStreetCtrl = TextEditingController();
  final _companyZipCtrl = TextEditingController();
  final _companyCityCtrl = TextEditingController();
  final _vatCtrl = TextEditingController();
  String _salutation = '';
  final _ownerTaxIdCtrl = TextEditingController();
  final _ownerFirstNameCtrl = TextEditingController();
  final _ownerLastNameCtrl = TextEditingController();
  final _ownerBirthDateCtrl = TextEditingController();
  final _ownerStreetCtrl = TextEditingController();
  final _ownerZipCtrl = TextEditingController();
  final _ownerCityCtrl = TextEditingController();
  final _phoneCtrl = TextEditingController();
  final _emailCtrl = TextEditingController();
  final _picker = ImagePicker();

  File? _selfieFile;
  bool _consentGiven = false;
  bool _submitting = false;
  ContactModel? _createdContact;

  @override
  void dispose() {
    _companyCtrl.dispose();
    _companyStreetCtrl.dispose();
    _companyZipCtrl.dispose();
    _companyCityCtrl.dispose();
    _vatCtrl.dispose();
    _ownerTaxIdCtrl.dispose();
    _ownerFirstNameCtrl.dispose();
    _ownerLastNameCtrl.dispose();
    _ownerBirthDateCtrl.dispose();
    _ownerStreetCtrl.dispose();
    _ownerZipCtrl.dispose();
    _ownerCityCtrl.dispose();
    _phoneCtrl.dispose();
    _emailCtrl.dispose();
    super.dispose();
  }

  Future<void> _takeSelfie() async {
    final picked = await _picker.pickImage(
      source: ImageSource.camera,
      preferredCameraDevice: CameraDevice.front,
      maxWidth: 1280,
      imageQuality: 80,
    );
    if (picked != null && mounted) {
      setState(() => _selfieFile = File(picked.path));
    }
  }

  Future<void> _submit() async {
    if (_selfieFile != null && !_consentGiven) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Fotoğraf kaydı için lütfen DSGVO onay kutusunu işaretleyin / Bitte Datenschutz-Einwilligung bestätigen.'),
        ),
      );
      return;
    }

    setState(() => _submitting = true);
    try {
      // Strictly uses Kiosk API key (write-only permissions on backend)
      final api = ApiService(widget.settings, useKioskKey: true);
      var contact = await api.createContact({
        'companyName': _companyCtrl.text,
        'street': _companyStreetCtrl.text,
        'zipCode': _companyZipCtrl.text,
        'city': _companyCityCtrl.text,
        'companyZipCity': '${_companyZipCtrl.text.trim()} ${_companyCityCtrl.text.trim()}'.trim(),
        'vatId': _vatCtrl.text,
        'salutation': _salutation,
        'ownerTaxId': _ownerTaxIdCtrl.text,
        'firstName': _ownerFirstNameCtrl.text,
        'lastName': _ownerLastNameCtrl.text,
        'ownerFullName': '${_ownerLastNameCtrl.text.trim()} ${_ownerFirstNameCtrl.text.trim()}'.trim(),
        'ownerBirthDate': _ownerBirthDateCtrl.text,
        'ownerStreet': _ownerStreetCtrl.text,
        'ownerZipCode': _ownerZipCtrl.text,
        'ownerCity': _ownerCityCtrl.text,
        'ownerZipCity': '${_ownerZipCtrl.text.trim()} ${_ownerCityCtrl.text.trim()}'.trim(),
        'phone': _phoneCtrl.text,
        'email': _emailCtrl.text,
        'photoConsentGiven': _selfieFile != null && _consentGiven,
      });

      if (_selfieFile != null) {
        contact = await api.uploadPhoto(contact.publicCode, _selfieFile!);
      }

      if (!mounted) return;
      setState(() => _createdContact = contact);
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Kayıt hatası: ${e.toString().replaceFirst("Exception: ", "")}')),
      );
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  void _resetForNextCustomer() {
    _companyCtrl.clear();
    _companyStreetCtrl.clear();
    _companyZipCtrl.clear();
    _companyCityCtrl.clear();
    _vatCtrl.clear();
    _ownerTaxIdCtrl.clear();
    _ownerFirstNameCtrl.clear();
    _ownerLastNameCtrl.clear();
    _ownerBirthDateCtrl.clear();
    _ownerStreetCtrl.clear();
    _ownerZipCtrl.clear();
    _ownerCityCtrl.clear();
    _phoneCtrl.clear();
    _emailCtrl.clear();
    setState(() {
      _salutation = '';
      _selfieFile = null;
      _consentGiven = false;
      _createdContact = null;
    });
  }

  Future<void> _requestExitWithPin() async {
    final pinCtrl = TextEditingController();
    bool showPin = false;
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialogState) => AlertDialog(
          title: const Text('Personel Çıkış PIN'),
          content: TextField(
            controller: pinCtrl,
            obscureText: !showPin,
            keyboardType: TextInputType.number,
            decoration: InputDecoration(
              labelText: 'PIN Kodu',
              border: const OutlineInputBorder(),
              suffixIcon: IconButton(
                icon: Icon(showPin ? Icons.visibility_off : Icons.visibility),
                tooltip: showPin ? 'Gizle' : 'Göster',
                onPressed: () => setDialogState(() => showPin = !showPin),
              ),
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('İptal')),
            FilledButton(
              onPressed: () => Navigator.pop(ctx, pinCtrl.text.trim() == widget.settings.kioskPin),
              child: const Text('Çıkış'),
            ),
          ],
        ),
      ),
    );
    if (ok == true && mounted) {
      Navigator.pop(context);
    } else if (ok == false && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Hatalı PIN!')),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    return PopScope(
      canPop: false,
      child: Scaffold(
        appBar: AppBar(
          automaticallyImplyLeading: false,
          title: Text('${widget.settings.shopName} — Müşteri Kaydı / Kundenanmeldung'),
          actions: [
            IconButton(
              tooltip: 'Personel Çıkışı (PIN)',
              icon: const Icon(Icons.lock_outline),
              onPressed: _requestExitWithPin,
            ),
          ],
        ),
        body: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 620),
            child: _createdContact != null
                ? _buildSuccessQrView(_createdContact!)
                : _buildRegistrationForm(),
          ),
        ),
      ),
    );
  }

  Widget _buildRegistrationForm() {
    return ListView(
      padding: const EdgeInsets.all(24),
      children: [
        const Text(
          'Hoş Geldiniz / Willkommen!',
          style: TextStyle(fontSize: 24, fontWeight: FontWeight.bold),
        ),
        const SizedBox(height: 6),
        const Text(
          'Hızlı kasa teslimatı için bilgilerinizi girip QR kodunuzu oluşturabilirsiniz.\n'
          'Bitte geben Sie Ihre Daten ein, um Ihren persönlichen Abhol-QR-Code zu erstellen.',
          style: TextStyle(color: Colors.black54),
        ),
        const SizedBox(height: 20),
        _field(_companyCtrl, 'Firmen Name'),
        _field(_companyStreetCtrl, 'Firmen Straße Hausnummer'),
        Row(
          children: [
            SizedBox(
              width: 140,
              child: _field(_companyZipCtrl, 'Firmen PLZ', keyboard: TextInputType.number),
            ),
            const SizedBox(width: 12),
            Expanded(child: _field(_companyCityCtrl, 'Firmen Ort')),
          ],
        ),
        _field(_vatCtrl, 'Firmen Umsatz-Steuernummer'),
        const Divider(height: 24),
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 6),
          child: DropdownButtonFormField<String>(
            initialValue: _salutation,
            decoration: const InputDecoration(
              labelText: 'Anrede (Herr / Frau)',
              border: OutlineInputBorder(),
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
            const SizedBox(width: 12),
            Expanded(child: _field(_ownerLastNameCtrl, 'Inhaber Nachname')),
          ],
        ),
        _field(_ownerBirthDateCtrl, 'Inhaber Geburtsdatum (TT.MM.JJJJ)'),
        _field(_ownerStreetCtrl, 'Inhaber Straße Hausnummer'),
        Row(
          children: [
            SizedBox(
              width: 140,
              child: _field(_ownerZipCtrl, 'Inhaber PLZ', keyboard: TextInputType.number),
            ),
            const SizedBox(width: 12),
            Expanded(child: _field(_ownerCityCtrl, 'Inhaber Ort')),
          ],
        ),
        _field(_phoneCtrl, 'Inhaber WhatsApp', keyboard: TextInputType.phone),
        _field(_emailCtrl, 'Inhaber E-Mail', keyboard: TextInputType.emailAddress),
        const SizedBox(height: 16),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (_selfieFile != null) ...[
                  ClipRRect(
                    borderRadius: BorderRadius.circular(10),
                    child: Image.file(_selfieFile!, height: 220, fit: BoxFit.cover),
                  ),
                  const SizedBox(height: 8),
                ],
                OutlinedButton.icon(
                  onPressed: _takeSelfie,
                  icon: const Icon(Icons.camera_front),
                  label: Text(_selfieFile == null
                      ? 'Fotoğraf Çek (Opsiyonel) / Foto aufnehmen'
                      : 'Yeniden Çek / Neu aufnehmen'),
                ),
                if (_selfieFile != null)
                  CheckboxListTile(
                    value: _consentGiven,
                    onChanged: (v) => setState(() => _consentGiven = v ?? false),
                    controlAffinity: ListTileControlAffinity.leading,
                    contentPadding: EdgeInsets.zero,
                    title: const Text(
                      'Fotoğrafımın yalnızca kasa teslimatı doğrulaması amacıyla geçici olarak saklanmasına onay veriyorum (DSGVO Art. 6 Abs. 1 lit. a). / '
                      'Ich willige in die vorübergehende Speicherung meines Fotos zur Abholverifizierung ein.',
                      style: TextStyle(fontSize: 13),
                    ),
                  ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 24),
        FilledButton.icon(
          style: FilledButton.styleFrom(padding: const EdgeInsets.symmetric(vertical: 18)),
          onPressed: _submitting ? null : _submit,
          icon: const Icon(Icons.qr_code_2),
          label: Text(_submitting ? 'Oluşturuluyor...' : 'QR Kodumu Oluştur / QR-Code erstellen'),
        ),
      ],
    );
  }

  Widget _buildSuccessQrView(ContactModel contact) {
    return Padding(
      padding: const EdgeInsets.all(24),
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          const Icon(Icons.check_circle, color: Colors.green, size: 56),
          const SizedBox(height: 12),
          const Text(
            'QR Kodunuz Hazır! / Ihr QR-Code ist bereit!',
            style: TextStyle(fontSize: 22, fontWeight: FontWeight.bold),
            textAlign: TextAlign.center,
          ),
          const SizedBox(height: 8),
          const Text(
            'Lütfen telefonunuzla bu QR kodun fotoğrafını çekin.\nBitte fotografieren Sie diesen QR-Code mit Ihrem Handy.',
            textAlign: TextAlign.center,
            style: TextStyle(color: Colors.black54),
          ),
          const SizedBox(height: 20),
          Container(
            padding: const EdgeInsets.all(20),
            decoration: BoxDecoration(
              color: Colors.white,
              borderRadius: BorderRadius.circular(16),
              border: Border.all(color: Colors.grey.shade300, width: 2),
            ),
            child: Column(
              children: [
                ConstrainedBox(
                  constraints: const BoxConstraints(maxHeight: 72, maxWidth: 220),
                  child: Image.asset('assets/images/logo.jpg', fit: BoxFit.contain),
                ),
                const SizedBox(height: 12),
                QrImageView(data: contact.qrPayload, size: 220),
                const SizedBox(height: 8),
                Text(
                  contact.publicCode,
                  style: const TextStyle(fontSize: 24, fontWeight: FontWeight.bold, letterSpacing: 2),
                ),
                const SizedBox(height: 6),
                const Text(
                  'Bitte bei Abholung vorzeigen.\nLütfen teslim alırken bunu gösteriniz.',
                  textAlign: TextAlign.center,
                  style: TextStyle(fontSize: 13, color: Colors.black87, height: 1.4),
                ),
              ],
            ),
          ),
          const SizedBox(height: 24),
          FilledButton.icon(
            style: FilledButton.styleFrom(padding: const EdgeInsets.symmetric(horizontal: 28, vertical: 16)),
            onPressed: _resetForNextCustomer,
            icon: const Icon(Icons.refresh),
            label: const Text('Tamam / Yeni Müşteri Kaydı'),
          ),
        ],
      ),
    );
  }

  Widget _field(TextEditingController ctrl, String label, {TextInputType? keyboard}) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: TextField(
        controller: ctrl,
        keyboardType: keyboard,
        decoration: InputDecoration(
          labelText: label,
          border: const OutlineInputBorder(),
        ),
      ),
    );
  }
}
