import 'package:shared_preferences/shared_preferences.dart';

class AppSettings {
  final String serverUrl;
  final String staffApiKey;
  final String kioskApiKey;
  final String kioskPin;
  final String shopName;

  const AppSettings({
    required this.serverUrl,
    required this.staffApiKey,
    required this.kioskApiKey,
    required this.kioskPin,
    required this.shopName,
  });

  static const defaults = AppSettings(
    serverUrl: 'http://192.168.1.100:5050',
    staffApiKey: 'CHANGE_ME_OFFICE_SECRET_KEY',
    kioskApiKey: 'CHANGE_ME_KIOSK_SECRET_KEY',
    kioskPin: '1234',
    shopName: 'İlkTemas Kasa Servis',
  );
}

class SettingsService {
  static const _kServerUrl = 'server_url';
  static const _kStaffApiKey = 'staff_api_key';
  static const _kKioskApiKey = 'kiosk_api_key';
  static const _kKioskPin = 'kiosk_pin';
  static const _kShopName = 'shop_name';

  Future<AppSettings> load() async {
    final prefs = await SharedPreferences.getInstance();
    return AppSettings(
      serverUrl: prefs.getString(_kServerUrl) ?? AppSettings.defaults.serverUrl,
      staffApiKey: prefs.getString(_kStaffApiKey) ?? AppSettings.defaults.staffApiKey,
      kioskApiKey: prefs.getString(_kKioskApiKey) ?? AppSettings.defaults.kioskApiKey,
      kioskPin: prefs.getString(_kKioskPin) ?? AppSettings.defaults.kioskPin,
      shopName: prefs.getString(_kShopName) ?? AppSettings.defaults.shopName,
    );
  }

  Future<void> save(AppSettings settings) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_kServerUrl, settings.serverUrl.trim().replaceAll(RegExp(r'/+$'), ''));
    await prefs.setString(_kStaffApiKey, settings.staffApiKey.trim());
    await prefs.setString(_kKioskApiKey, settings.kioskApiKey.trim());
    await prefs.setString(_kKioskPin, settings.kioskPin.trim());
    await prefs.setString(_kShopName, settings.shopName.trim());
  }
}
