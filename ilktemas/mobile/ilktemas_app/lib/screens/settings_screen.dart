import 'package:flutter/material.dart';
import '../services/api_service.dart';
import '../services/settings_service.dart';

class SettingsScreen extends StatefulWidget {
  final AppSettings initial;
  const SettingsScreen({super.key, required this.initial});

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  final _service = SettingsService();
  late final TextEditingController _urlCtrl;
  late final TextEditingController _staffKeyCtrl;
  late final TextEditingController _kioskKeyCtrl;
  late final TextEditingController _pinCtrl;
  late final TextEditingController _shopNameCtrl;

  String? _testResult;
  bool _testing = false;
  bool _showStaffKey = false;
  bool _showKioskKey = false;
  bool _showPin = false;

  @override
  void initState() {
    super.initState();
    _urlCtrl = TextEditingController(text: widget.initial.serverUrl);
    _staffKeyCtrl = TextEditingController(text: widget.initial.staffApiKey);
    _kioskKeyCtrl = TextEditingController(text: widget.initial.kioskApiKey);
    _pinCtrl = TextEditingController(text: widget.initial.kioskPin);
    _shopNameCtrl = TextEditingController(text: widget.initial.shopName);
  }

  @override
  void dispose() {
    _urlCtrl.dispose();
    _staffKeyCtrl.dispose();
    _kioskKeyCtrl.dispose();
    _pinCtrl.dispose();
    _shopNameCtrl.dispose();
    super.dispose();
  }

  AppSettings _current() => AppSettings(
        serverUrl: _urlCtrl.text.trim(),
        staffApiKey: _staffKeyCtrl.text.trim(),
        kioskApiKey: _kioskKeyCtrl.text.trim(),
        kioskPin: _pinCtrl.text.trim(),
        shopName: _shopNameCtrl.text.trim().isEmpty
            ? AppSettings.defaults.shopName
            : _shopNameCtrl.text.trim(),
      );

  Future<void> _testConnection() async {
    setState(() {
      _testing = true;
      _testResult = null;
    });
    try {
      final api = ApiService(_current());
      final health = await api.checkHealth();
      final jtlState = health['jtlConfigured'] == true ? 'Aktif' : 'Henüz yapılandırılmadı';
      if (!mounted) return;
      setState(() => _testResult = 'Bağlantı başarılı! (JTL-Wawi API: $jtlState)');
    } catch (e) {
      if (!mounted) return;
      setState(() => _testResult = 'Bağlantı hatası: ${e.toString().replaceFirst("Exception: ", "")}');
    } finally {
      if (mounted) setState(() => _testing = false);
    }
  }

  Future<void> _save() async {
    final s = _current();
    await _service.save(s);
    if (!mounted) return;
    Navigator.pop(context, s);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Ofis Sunucu Ayarları')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          _field(_shopNameCtrl, 'Firma Adı (QR Kartında Görünür)'),
          _field(_urlCtrl, 'Ofis Sunucu Adresi', hint: 'http://192.168.1.100:5050'),
          _field(
            _staffKeyCtrl,
            'Personel API Anahtarı (X-Api-Key)',
            obscure: true,
            isVisible: _showStaffKey,
            onToggleVisibility: () => setState(() => _showStaffKey = !_showStaffKey),
          ),
          _field(
            _kioskKeyCtrl,
            'Kiosk Tablet API Anahtarı',
            obscure: true,
            isVisible: _showKioskKey,
            onToggleVisibility: () => setState(() => _showKioskKey = !_showKioskKey),
          ),
          _field(
            _pinCtrl,
            'Kiosk Modundan Çıkış PIN Kodu',
            obscure: true,
            isVisible: _showPin,
            onToggleVisibility: () => setState(() => _showPin = !_showPin),
          ),
          const SizedBox(height: 12),
          OutlinedButton.icon(
            onPressed: _testing ? null : _testConnection,
            icon: const Icon(Icons.wifi_find),
            label: Text(_testing ? 'Test ediliyor...' : 'Sunucu Bağlantısını Test Et'),
          ),
          if (_testResult != null)
            Padding(
              padding: const EdgeInsets.only(top: 10),
              child: Text(
                _testResult!,
                style: TextStyle(
                  color: _testResult!.startsWith('Bağlantı başarılı') ? Colors.green.shade700 : Colors.red,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ),
          const SizedBox(height: 20),
          FilledButton.icon(
            style: FilledButton.styleFrom(padding: const EdgeInsets.symmetric(vertical: 16)),
            onPressed: _save,
            icon: const Icon(Icons.save),
            label: const Text('Ayarları Kaydet'),
          ),
        ],
      ),
    );
  }

  Widget _field(
    TextEditingController c,
    String label, {
    String? hint,
    bool obscure = false,
    bool isVisible = false,
    VoidCallback? onToggleVisibility,
  }) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: TextField(
        controller: c,
        obscureText: obscure && !isVisible,
        decoration: InputDecoration(
          labelText: label,
          hintText: hint,
          border: const OutlineInputBorder(),
          suffixIcon: obscure
              ? IconButton(
                  icon: Icon(isVisible ? Icons.visibility_off : Icons.visibility),
                  tooltip: isVisible ? 'Gizle' : 'Göster',
                  onPressed: onToggleVisibility,
                )
              : null,
        ),
      ),
    );
  }
}
