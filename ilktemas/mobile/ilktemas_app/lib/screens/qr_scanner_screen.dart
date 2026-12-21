import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import 'package:mobile_scanner/mobile_scanner.dart';
import '../services/api_service.dart';
import '../services/settings_service.dart';
import 'contact_detail_screen.dart';

class QrScannerScreen extends StatefulWidget {
  final AppSettings settings;
  const QrScannerScreen({super.key, required this.settings});

  @override
  State<QrScannerScreen> createState() => _QrScannerScreenState();
}

class _QrScannerScreenState extends State<QrScannerScreen> {
  final _manualCtrl = TextEditingController();
  final _picker = ImagePicker();
  final MobileScannerController _scannerController = MobileScannerController(
    detectionSpeed: DetectionSpeed.noDuplicates,
    formats: const [BarcodeFormat.qrCode],
  );

  bool _processing = false;

  @override
  void dispose() {
    _scannerController.dispose();
    _manualCtrl.dispose();
    super.dispose();
  }

  Future<void> _lookup(String rawValue) async {
    if (_processing || rawValue.trim().isEmpty) return;
    setState(() => _processing = true);

    try {
      final api = ApiService(widget.settings);
      final contact = await api.getByCode(rawValue);
      if (!mounted) return;
      await _scannerController.stop();
      if (!mounted) return;
      Navigator.pushReplacement(
        context,
        MaterialPageRoute(
          builder: (_) => ContactDetailScreen(settings: widget.settings, contact: contact),
        ),
      );
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(e.toString().replaceFirst('Exception: ', ''))),
      );
      await Future.delayed(const Duration(seconds: 2));
      if (mounted) setState(() => _processing = false);
    }
  }

  Future<void> _scanFromGallery() async {
    try {
      final picked = await _picker.pickImage(source: ImageSource.gallery);
      if (picked == null) return;

      final capture = await _scannerController.analyzeImage(picked.path);
      final code = capture?.barcodes.firstOrNull?.rawValue;
      if (code != null && code.isNotEmpty) {
        await _lookup(code);
      } else if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Seçilen resimde geçerli bir QR kod bulunamadı.')),
        );
      }
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Resimden QR okunamadı: $e')),
      );
    }
  }

  String _errorMessage(MobileScannerException error) {
    switch (error.errorCode) {
      case MobileScannerErrorCode.permissionDenied:
        return 'Kamera izni verilmedi.\nLütfen Android Ayarlar > Uygulamalar > İlkTemas > İzinler bölümünden Kamera iznini açın.';
      case MobileScannerErrorCode.unsupported:
        return 'Bu cihazda canlı kamera QR taraması desteklenmiyor.';
      default:
        return 'Kamera başlatılamadı (${error.errorCode.name}).\n${error.errorDetails?.message ?? ''}';
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Müşteri QR Kodunu Okut'),
        actions: [
          IconButton(
            tooltip: 'Galeriden QR Oku',
            icon: const Icon(Icons.photo_library_outlined),
            onPressed: _processing ? null : _scanFromGallery,
          ),
          IconButton(
            tooltip: 'Flaş Aç / Kapat',
            icon: const Icon(Icons.flash_on),
            onPressed: () => _scannerController.toggleTorch(),
          ),
          IconButton(
            tooltip: 'Kamera Değiştir (Ön / Arka)',
            icon: const Icon(Icons.cameraswitch),
            onPressed: () => _scannerController.switchCamera(),
          ),
        ],
      ),
      body: Column(
        children: [
          Expanded(
            flex: 3,
            child: Stack(
              fit: StackFit.expand,
              children: [
                MobileScanner(
                  controller: _scannerController,
                  onDetect: (capture) {
                    for (final barcode in capture.barcodes) {
                      final val = barcode.rawValue;
                      if (val != null && val.isNotEmpty) {
                        _lookup(val);
                        break;
                      }
                    }
                  },
                  errorBuilder: (context, error) {
                    return Container(
                      color: Colors.black87,
                      padding: const EdgeInsets.all(24),
                      child: Column(
                        mainAxisAlignment: MainAxisAlignment.center,
                        children: [
                          const Icon(Icons.videocam_off, color: Colors.orangeAccent, size: 56),
                          const SizedBox(height: 16),
                          Text(
                            _errorMessage(error),
                            textAlign: TextAlign.center,
                            style: const TextStyle(color: Colors.white, fontSize: 15),
                          ),
                          const SizedBox(height: 16),
                          Wrap(
                            spacing: 12,
                            runSpacing: 8,
                            alignment: WrapAlignment.center,
                            children: [
                              FilledButton.icon(
                                onPressed: () => _scannerController.start(),
                                icon: const Icon(Icons.refresh),
                                label: const Text('Tekrar Dene'),
                              ),
                              OutlinedButton.icon(
                                style: OutlinedButton.styleFrom(foregroundColor: Colors.white),
                                onPressed: () => _scannerController.switchCamera(),
                                icon: const Icon(Icons.cameraswitch),
                                label: const Text('Kamera Değiştir'),
                              ),
                              OutlinedButton.icon(
                                style: OutlinedButton.styleFrom(foregroundColor: Colors.white),
                                onPressed: _scanFromGallery,
                                icon: const Icon(Icons.photo_library_outlined),
                                label: const Text('Galeriden Oku'),
                              ),
                            ],
                          ),
                        ],
                      ),
                    );
                  },
                ),
                IgnorePointer(
                  child: Center(
                    child: Container(
                      width: 240,
                      height: 240,
                      decoration: BoxDecoration(
                        border: Border.all(color: Colors.white, width: 3),
                        borderRadius: BorderRadius.circular(16),
                      ),
                    ),
                  ),
                ),
                if (_processing)
                  Container(
                    color: Colors.black54,
                    child: const Center(
                      child: CircularProgressIndicator(color: Colors.white),
                    ),
                  ),
              ],
            ),
          ),
          Padding(
            padding: const EdgeInsets.all(16),
            child: Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: _manualCtrl,
                    decoration: const InputDecoration(
                      labelText: 'Veya kodu elle girin (örn. IT-4829A)',
                      border: OutlineInputBorder(),
                      isDense: true,
                    ),
                    onSubmitted: _lookup,
                  ),
                ),
                const SizedBox(width: 8),
                FilledButton(
                  onPressed: _processing ? null : () => _lookup(_manualCtrl.text),
                  child: const Text('Bul'),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
