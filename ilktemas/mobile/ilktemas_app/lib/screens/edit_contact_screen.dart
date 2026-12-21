import 'package:flutter/material.dart';
import '../models/contact_model.dart';
import '../services/api_service.dart';
import '../services/settings_service.dart';

class EditContactScreen extends StatefulWidget {
  final AppSettings settings;
  final ContactModel contact;

  const EditContactScreen({
    super.key,
    required this.settings,
    required this.contact,
  });

  @override
  State<EditContactScreen> createState() => _EditContactScreenState();
}

class _EditContactScreenState extends State<EditContactScreen> {
  late final TextEditingController _noteCtrl;

  // Firmen Daten
  late final TextEditingController _companyNameCtrl;
  late final TextEditingController _companyStreetCtrl;
  late final TextEditingController _companyZipCtrl;
  late final TextEditingController _companyCityCtrl;
  late final TextEditingController _vatCtrl;

  // Inhaber Daten
  String _salutation = '';
  late final TextEditingController _ownerTaxIdCtrl;
  late final TextEditingController _ownerFirstNameCtrl;
  late final TextEditingController _ownerLastNameCtrl;
  late final TextEditingController _ownerBirthDateCtrl;
  late final TextEditingController _ownerStreetCtrl;
  late final TextEditingController _ownerZipCtrl;
  late final TextEditingController _ownerCityCtrl;
  late final TextEditingController _phoneCtrl;
  late final TextEditingController _emailCtrl;

  late final TextEditingController _jtlNrCtrl;
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    final c = widget.contact;
    _noteCtrl = TextEditingController(text: c.quickNote ?? '');

    final (compZip, compCity) = _splitFallbackZipCity(c.zipCode, c.city, c.companyZipCity);
    _companyNameCtrl = TextEditingController(text: c.companyName ?? '');
    _companyStreetCtrl = TextEditingController(text: c.street ?? '');
    _companyZipCtrl = TextEditingController(text: compZip);
    _companyCityCtrl = TextEditingController(text: compCity);
    _vatCtrl = TextEditingController(text: c.vatId ?? '');

    final (firstName, lastName) = _splitFallbackName(c.firstName, c.lastName, c.ownerFullName);
    final (ownerZip, ownerCity) = _splitFallbackZipCity(c.ownerZipCode, c.ownerCity, c.ownerZipCity);
    _salutation = (c.salutation == 'Herr' || c.salutation == 'Frau') ? c.salutation! : '';
    _ownerTaxIdCtrl = TextEditingController(text: c.ownerTaxId ?? '');
    _ownerFirstNameCtrl = TextEditingController(text: firstName);
    _ownerLastNameCtrl = TextEditingController(text: lastName);
    _ownerBirthDateCtrl = TextEditingController(text: c.ownerBirthDate ?? '');
    _ownerStreetCtrl = TextEditingController(text: c.ownerStreet ?? '');
    _ownerZipCtrl = TextEditingController(text: ownerZip);
    _ownerCityCtrl = TextEditingController(text: ownerCity);
    _phoneCtrl = TextEditingController(text: c.phone ?? '');
    _emailCtrl = TextEditingController(text: c.email ?? '');

    _jtlNrCtrl = TextEditingController(text: c.jtlCustomerNumber ?? '');
  }

  (String, String) _splitFallbackZipCity(String? zip, String? city, String? legacy) {
    if ((zip != null && zip.isNotEmpty) || (city != null && city.isNotEmpty)) {
      return (zip ?? '', city ?? '');
    }
    if (legacy == null || legacy.trim().isEmpty) return ('', '');
    final parts = legacy.trim().replaceAll(',', ' ').split(RegExp(r'\s+'));
    if (parts.length >= 2 && RegExp(r'^\d+$').hasMatch(parts.first)) {
      return (parts.first, parts.sublist(1).join(' '));
    }
    return ('', legacy.trim());
  }

  (String, String) _splitFallbackName(String? first, String? last, String? legacyFull) {
    if ((first != null && first.isNotEmpty) || (last != null && last.isNotEmpty)) {
      return (first ?? '', last ?? '');
    }
    if (legacyFull == null || legacyFull.trim().isEmpty) return ('', '');
    final parts = legacyFull.trim().split(RegExp(r'\s+'));
    if (parts.length == 1) return ('', parts.first);
    return (parts.last, parts.sublist(0, parts.length - 1).join(' '));
  }

  @override
  void dispose() {
    _noteCtrl.dispose();
    _companyNameCtrl.dispose();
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
    _jtlNrCtrl.dispose();
    super.dispose();
  }

  Future<void> _save() async {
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
      final updated = await api.updateContact(widget.contact.publicCode, {
        'quickNote': _noteCtrl.text,
        'companyName': _companyNameCtrl.text,
        'street': _companyStreetCtrl.text,
        'zipCode': _companyZipCtrl.text,
        'city': _companyCityCtrl.text,
        'companyZipCity': compZipCity,
        'vatId': _vatCtrl.text,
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
        'phone': _phoneCtrl.text,
        'email': _emailCtrl.text,
        'jtlCustomerNumber': _jtlNrCtrl.text,
      });

      if (!mounted) return;
      Navigator.pop(context, updated);
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Güncelleme hatası: ${e.toString().replaceFirst("Exception: ", "")}')),
      );
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final isWide = MediaQuery.of(context).size.width >= 700;

    final firmaCard = Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const Text(
              'Firma Bilgileri (Firmen Daten)',
              style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold, color: Colors.blueGrey),
            ),
            const SizedBox(height: 10),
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
            _field(_vatCtrl, 'Firmen Umsatz-Steuernummer'),
          ],
        ),
      ),
    );

    final inhaberCard = Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const Text(
              'İşletme Sahibi (Inhaber Daten)',
              style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold, color: Colors.blueGrey),
            ),
            const SizedBox(height: 10),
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
            _field(_phoneCtrl, 'Inhaber WhatsApp', keyboard: TextInputType.phone),
            _field(_emailCtrl, 'Inhaber E-Mail', keyboard: TextInputType.emailAddress),
          ],
        ),
      ),
    );

    return Scaffold(
      appBar: AppBar(
        title: Text('Bilgileri Güncelle — ${widget.contact.publicCode}'),
        actions: [
          Padding(
            padding: const EdgeInsets.only(right: 8),
            child: FilledButton.icon(
              onPressed: _saving ? null : _save,
              icon: const Icon(Icons.save),
              label: Text(_saving ? 'Kaydediliyor...' : 'Kaydet'),
            ),
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: isWide
                  ? Row(
                      children: [
                        Expanded(flex: 2, child: _field(_noteCtrl, 'Kısa Not')),
                        const SizedBox(width: 12),
                        Expanded(child: _field(_jtlNrCtrl, 'JTL Kundennummer')),
                      ],
                    )
                  : Column(
                      children: [
                        _field(_noteCtrl, 'Kısa Not'),
                        _field(_jtlNrCtrl, 'JTL Kundennummer'),
                      ],
                    ),
            ),
          ),
          const SizedBox(height: 12),
          if (isWide)
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(child: firmaCard),
                const SizedBox(width: 12),
                Expanded(child: inhaberCard),
              ],
            )
          else ...[
            firmaCard,
            const SizedBox(height: 12),
            inhaberCard,
          ],
          const SizedBox(height: 20),
          FilledButton.icon(
            style: FilledButton.styleFrom(padding: const EdgeInsets.symmetric(vertical: 16)),
            onPressed: _saving ? null : _save,
            icon: const Icon(Icons.save),
            label: Text(_saving ? 'Kaydediliyor...' : 'Değişiklikleri Kaydet'),
          ),
        ],
      ),
    );
  }

  Widget _field(TextEditingController c, String label, {String? hint, TextInputType? keyboard}) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: TextField(
        controller: c,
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
