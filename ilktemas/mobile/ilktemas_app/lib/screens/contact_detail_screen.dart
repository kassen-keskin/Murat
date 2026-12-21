import 'dart:io';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import '../models/contact_model.dart';
import '../services/api_service.dart';
import '../services/settings_service.dart';
import 'edit_contact_screen.dart';
import 'qr_card_screen.dart';

class ContactDetailScreen extends StatefulWidget {
  final AppSettings settings;
  final ContactModel contact;

  const ContactDetailScreen({
    super.key,
    required this.settings,
    required this.contact,
  });

  @override
  State<ContactDetailScreen> createState() => _ContactDetailScreenState();
}

class _ContactDetailScreenState extends State<ContactDetailScreen> {
  late ContactModel _contact;
  bool _busy = false;
  final _picker = ImagePicker();

  @override
  void initState() {
    super.initState();
    _contact = widget.contact;
  }

  Future<void> _updatePhoto() async {
    final picked = await _picker.pickImage(
      source: ImageSource.camera,
      maxWidth: 1280,
      imageQuality: 80,
    );
    if (picked == null) return;
    setState(() => _busy = true);
    try {
      final api = ApiService(widget.settings);
      final updated = await api.uploadPhoto(_contact.publicCode, File(picked.path));
      if (!mounted) return;
      setState(() => _contact = updated);
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Fotoğraf güncellendi.')),
      );
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Fotoğraf yüklenemedi: $e')),
      );
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _syncJtl() async {
    setState(() => _busy = true);
    try {
      final api = ApiService(widget.settings);
      final res = await api.syncToJtl(_contact.publicCode);
      final refreshed = await api.getByCode(_contact.publicCode);
      if (!mounted) return;
      setState(() => _contact = refreshed);
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(res['message']?.toString() ?? 'JTL-Wawi senkronizasyonu tamamlandı.')),
      );
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(e.toString().replaceFirst('Exception: ', ''))),
      );
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _markDelivered() async {
    final confirm = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Kasa Teslim Onayı'),
        content: Text(
          '${_contact.displayTitle} (${_contact.publicCode}) için kasa teslim edildi olarak işaretlensin mi?',
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('İptal')),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Teslim Et')),
        ],
      ),
    );
    if (confirm != true) return;

    setState(() => _busy = true);
    try {
      final api = ApiService(widget.settings);
      final updated = await api.markDelivered(_contact.publicCode);
      if (!mounted) return;
      setState(() => _contact = updated);
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Kasa teslim edildi olarak işaretlendi.')),
      );
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(e.toString().replaceFirst('Exception: ', ''))),
      );
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _openEditScreen() async {
    final updated = await Navigator.push<ContactModel>(
      context,
      MaterialPageRoute(
        builder: (_) => EditContactScreen(
          settings: widget.settings,
          contact: _contact,
        ),
      ),
    );
    if (updated != null && mounted) {
      setState(() => _contact = updated);
    }
  }

  @override
  Widget build(BuildContext context) {
    final api = ApiService(widget.settings);
    return Scaffold(
      appBar: AppBar(
        title: Text(_contact.publicCode),
        actions: [
          IconButton(
            tooltip: 'Bilgileri Düzenle',
            icon: const Icon(Icons.edit),
            onPressed: _busy ? null : _openEditScreen,
          ),
          IconButton(
            tooltip: 'QR Kartını Göster / Paylaş',
            icon: const Icon(Icons.qr_code_2),
            onPressed: () => Navigator.push(
              context,
              MaterialPageRoute(
                builder: (_) => QrCardScreen(settings: widget.settings, contact: _contact),
              ),
            ),
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          // Large customer photo for instant visual recognition at handover
          GestureDetector(
            onTap: _busy ? null : _updatePhoto,
            child: Container(
              height: 260,
              decoration: BoxDecoration(
                color: Colors.grey.shade200,
                borderRadius: BorderRadius.circular(14),
                border: Border.all(color: Colors.grey.shade300),
              ),
              clipBehavior: Clip.antiAlias,
              child: _contact.hasPhoto
                  ? Stack(
                      fit: StackFit.expand,
                      children: [
                        Image.network(api.buildPhotoUrl(_contact), fit: BoxFit.cover),
                        Positioned(
                          right: 8,
                          bottom: 8,
                          child: Chip(
                            avatar: const Icon(Icons.camera_alt, size: 16),
                            label: const Text('Değiştir'),
                          ),
                        ),
                      ],
                    )
                  : const Column(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        Icon(Icons.add_a_photo_outlined, size: 48, color: Colors.grey),
                        SizedBox(height: 8),
                        Text('Fotoğraf yok — eklemek için dokunun'),
                      ],
                    ),
            ),
          ),
          const SizedBox(height: 16),
          Row(
            children: [
              Expanded(
                child: Text(
                  _contact.displayTitle,
                  style: Theme.of(context).textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.bold),
                ),
              ),
              Chip(label: Text(_contact.statusLabel)),
            ],
          ),
          if (_contact.jtlCustomerNumber != null)
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Text(
                'JTL Kundennummer: ${_contact.jtlCustomerNumber}',
                style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600, color: Colors.blue),
              ),
            ),
          if (_contact.quickNote != null && _contact.quickNote!.isNotEmpty) ...[
            const SizedBox(height: 12),
            Card(
              color: Colors.amber.shade50,
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Icon(Icons.sticky_note_2_outlined, color: Colors.amber),
                    const SizedBox(width: 8),
                    Expanded(child: Text(_contact.quickNote!)),
                  ],
                ),
              ),
            ),
          ],
          const SizedBox(height: 12),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                children: [
                  _infoRow('Referans Kodu', _contact.publicCode),
                  if (_contact.companyName != null) _infoRow('Firmen Name', _contact.companyName!),
                  if (_contact.street != null) _infoRow('Firmen Straße', _contact.street!),
                  if (_contact.zipCode != null) _infoRow('Firmen PLZ', _contact.zipCode!),
                  if (_contact.city != null) _infoRow('Firmen Ort', _contact.city!),
                  if (_contact.zipCode == null && _contact.city == null && _contact.companyZipCity != null)
                    _infoRow('Firmen PLZ, Ort', _contact.companyZipCity!),
                  if (_contact.vatId != null) _infoRow('Firmen USt-Nr.', _contact.vatId!),
                  if (_contact.salutation != null) _infoRow('Anrede', _contact.salutation!),
                  if (_contact.ownerTaxId != null) _infoRow('Inhaber Steuer-ID', _contact.ownerTaxId!),
                  if (_contact.firstName != null) _infoRow('Inhaber Vorname', _contact.firstName!),
                  if (_contact.lastName != null) _infoRow('Inhaber Nachname', _contact.lastName!),
                  if (_contact.firstName == null && _contact.lastName == null && _contact.ownerFullName != null)
                    _infoRow('Inhaber Name', _contact.ownerFullName!),
                  if (_contact.ownerBirthDate != null) _infoRow('Geburtsdatum', _contact.ownerBirthDate!),
                  if (_contact.ownerStreet != null) _infoRow('Inhaber Straße', _contact.ownerStreet!),
                  if (_contact.ownerZipCode != null) _infoRow('Inhaber PLZ', _contact.ownerZipCode!),
                  if (_contact.ownerCity != null) _infoRow('Inhaber Ort', _contact.ownerCity!),
                  if (_contact.ownerZipCode == null && _contact.ownerCity == null && _contact.ownerZipCity != null)
                    _infoRow('Inhaber PLZ, Ort', _contact.ownerZipCity!),
                  if (_contact.phone != null) _infoRow('Inhaber WhatsApp', _contact.phone!),
                  if (_contact.email != null) _infoRow('Inhaber E-Mail', _contact.email!),
                  _infoRow('Kaynak', _contact.source == 'Kiosk' ? 'Müşteri Tableti' : 'Personel'),
                ],
              ),
            ),
          ),
          const SizedBox(height: 16),
          if (_contact.jtlCustomerNumber == null)
            FilledButton.tonalIcon(
              style: FilledButton.styleFrom(padding: const EdgeInsets.symmetric(vertical: 14)),
              onPressed: _busy ? null : _syncJtl,
              icon: const Icon(Icons.sync),
              label: const Text('JTL-Wawi\'de Müşteri Aç (REST API)'),
            ),
          const SizedBox(height: 10),
          if (_contact.status != 'Delivered')
            FilledButton.icon(
              style: FilledButton.styleFrom(
                backgroundColor: Colors.green.shade700,
                padding: const EdgeInsets.symmetric(vertical: 16),
              ),
              onPressed: _busy ? null : _markDelivered,
              icon: const Icon(Icons.check_circle_outline),
              label: const Text('Kasayı Teslim Et'),
            ),
        ],
      ),
    );
  }

  Widget _infoRow(String label, String value) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: 115,
            child: Text(label, style: const TextStyle(color: Colors.black54)),
          ),
          Expanded(
            child: Text(value, style: const TextStyle(fontWeight: FontWeight.w500)),
          ),
        ],
      ),
    );
  }
}
