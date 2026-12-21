import 'dart:io';
import 'dart:ui' as ui;
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:path_provider/path_provider.dart';
import 'package:qr_flutter/qr_flutter.dart';
import 'package:share_plus/share_plus.dart';
import '../models/contact_model.dart';
import '../services/settings_service.dart';

class QrCardScreen extends StatefulWidget {
  final AppSettings settings;
  final ContactModel contact;

  const QrCardScreen({
    super.key,
    required this.settings,
    required this.contact,
  });

  @override
  State<QrCardScreen> createState() => _QrCardScreenState();
}

class _QrCardScreenState extends State<QrCardScreen> {
  final _cardKey = GlobalKey();
  bool _sharing = false;
  bool _savingImage = false;

  Future<Uint8List> _renderQrPngBytes() async {
    final boundary = _cardKey.currentContext?.findRenderObject() as RenderRepaintBoundary?;
    if (boundary == null) throw Exception('QR kartı oluşturulamadı.');

    final image = await boundary.toImage(pixelRatio: 3.0);
    final byteData = await image.toByteData(format: ui.ImageByteFormat.png);
    if (byteData == null) throw Exception('Görsel dönüştürülemedi.');

    return byteData.buffer.asUint8List();
  }

  Future<void> _shareQrImage() async {
    setState(() => _sharing = true);
    try {
      final bytes = await _renderQrPngBytes();
      final tempDir = await getTemporaryDirectory();
      final file = File('${tempDir.path}/qr_${widget.contact.publicCode}.png');
      await file.writeAsBytes(bytes);

      final message =
          'Merhaba, ${widget.settings.shopName} ile görüşmeniz için müşteri QR kodunuz ektedir.\n'
          'Kasa teslimatında veya sonraki ziyaretinizde bu QR kodu göstermeniz yeterlidir.\n'
          'Referans Kodu: ${widget.contact.publicCode}';

      await Share.shareXFiles([XFile(file.path)], text: message);
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Paylaşım hatası: $e')),
      );
    } finally {
      if (mounted) setState(() => _sharing = false);
    }
  }

  static const _fileSaverChannel = MethodChannel('com.ilktemas/file_saver');

  Future<void> _saveQrImage() async {
    setState(() => _savingImage = true);
    try {
      final bytes = await _renderQrPngBytes();
      final fileName = 'QR_${widget.contact.publicCode}.png';

      final savedUri = await _fileSaverChannel.invokeMethod<String>('savePng', {
        'fileName': fileName,
        'bytes': bytes,
      });

      if (!mounted) return;
      if (savedUri != null && savedUri.isNotEmpty) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('QR görseli kaydedildi: $fileName')),
        );
      }
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Kaydetme hatası: $e')),
      );
    } finally {
      if (mounted) setState(() => _savingImage = false);
    }
  }

  Future<void> _shareOfficeSummary() async {
    final c = widget.contact;
    final lines = <String>[
      '📋 YENİ MÜŞTERİ / İLK TEMAS (${c.publicCode})',
      if (c.quickNote != null) 'Not: ${c.quickNote}',
      if (c.companyName != null) 'Firmen Name: ${c.companyName}',
      if (c.street != null) 'Firmen Straße Hausnummer: ${c.street}',
      if (c.zipCode != null) 'Firmen PLZ: ${c.zipCode}',
      if (c.city != null) 'Firmen Ort: ${c.city}',
      if (c.zipCode == null && c.city == null && c.companyZipCity != null) 'Firmen PLZ, Ort: ${c.companyZipCity}',
      if (c.vatId != null) 'Firmen Umsatz-Steuernummer: ${c.vatId}',
      if (c.salutation != null) 'Anrede: ${c.salutation}',
      if (c.ownerTaxId != null) 'Inhaber Steuer-Identifikationsnummer: ${c.ownerTaxId}',
      if (c.firstName != null) 'Inhaber Vorname: ${c.firstName}',
      if (c.lastName != null) 'Inhaber Nachname: ${c.lastName}',
      if (c.firstName == null && c.lastName == null && c.ownerFullName != null) 'Inhaber Name Vorname: ${c.ownerFullName}',
      if (c.ownerBirthDate != null) 'Inhaber Geburtsdatum: ${c.ownerBirthDate}',
      if (c.ownerStreet != null) 'Inhaber Straße Hausnummer: ${c.ownerStreet}',
      if (c.ownerZipCode != null) 'Inhaber PLZ: ${c.ownerZipCode}',
      if (c.ownerCity != null) 'Inhaber Ort: ${c.ownerCity}',
      if (c.ownerZipCode == null && c.ownerCity == null && c.ownerZipCity != null) 'Inhaber PLZ, Ort: ${c.ownerZipCity}',
      if (c.phone != null) 'Inhaber WhatsApp: ${c.phone}',
      if (c.email != null) 'Inhaber E-Mail: ${c.email}',
      if (c.jtlCustomerNumber != null) 'JTL Kundennummer: ${c.jtlCustomerNumber}',
    ];
    await Share.share(lines.join('\n'));
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.contact;
    return Scaffold(
      appBar: AppBar(title: const Text('Müşteri QR Kartı')),
      body: Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(20),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              RepaintBoundary(
                key: _cardKey,
                child: Container(
                  padding: const EdgeInsets.all(24),
                  decoration: BoxDecoration(
                    color: Colors.white,
                    borderRadius: BorderRadius.circular(16),
                    border: Border.all(color: Colors.grey.shade300, width: 2),
                  ),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      ConstrainedBox(
                        constraints: const BoxConstraints(maxHeight: 80, maxWidth: 240),
                        child: Image.asset(
                          'assets/images/logo.jpg',
                          fit: BoxFit.contain,
                        ),
                      ),
                      const SizedBox(height: 16),
                      QrImageView(
                        data: c.qrPayload,
                        version: QrVersions.auto,
                        size: 220,
                        backgroundColor: Colors.white,
                      ),
                      const SizedBox(height: 12),
                      Text(
                        c.publicCode,
                        style: const TextStyle(
                          fontSize: 22,
                          fontWeight: FontWeight.w800,
                          letterSpacing: 2,
                          color: Colors.black,
                        ),
                      ),
                      const SizedBox(height: 8),
                      const Text(
                        'Bitte bei Abholung vorzeigen.\nLütfen teslim alırken bunu gösteriniz.',
                        textAlign: TextAlign.center,
                        style: TextStyle(fontSize: 13, color: Colors.black87, height: 1.4),
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 24),
              SizedBox(
                width: double.infinity,
                child: FilledButton.icon(
                  style: FilledButton.styleFrom(
                    padding: const EdgeInsets.symmetric(vertical: 16),
                  ),
                  onPressed: _sharing ? null : _shareQrImage,
                  icon: const Icon(Icons.share),
                  label: Text(_sharing ? 'Hazırlanıyor...' : 'WhatsApp ile Müşteriye Gönder'),
                ),
              ),
              const SizedBox(height: 10),
              SizedBox(
                width: double.infinity,
                child: FilledButton.tonalIcon(
                  style: FilledButton.styleFrom(
                    padding: const EdgeInsets.symmetric(vertical: 14),
                  ),
                  onPressed: _savingImage ? null : _saveQrImage,
                  icon: const Icon(Icons.save_alt),
                  label: Text(_savingImage ? 'Kaydediliyor...' : 'QR Görselini Cihaza Kaydet'),
                ),
              ),
              const SizedBox(height: 10),
              SizedBox(
                width: double.infinity,
                child: OutlinedButton.icon(
                  style: OutlinedButton.styleFrom(
                    padding: const EdgeInsets.symmetric(vertical: 14),
                  ),
                  onPressed: _shareOfficeSummary,
                  icon: const Icon(Icons.send_outlined),
                  label: const Text('Ofis WhatsApp\'ına Bilgi Özeti Gönder'),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
