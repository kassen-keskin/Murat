import 'dart:convert';
import 'dart:io';
import 'package:http/http.dart' as http;
import '../models/contact_model.dart';
import 'settings_service.dart';

class ApiService {
  final AppSettings settings;
  final bool useKioskKey;

  ApiService(this.settings, {this.useKioskKey = false});

  String get _baseUrl => settings.serverUrl.replaceAll(RegExp(r'/+$'), '');
  String get _apiKey => useKioskKey ? settings.kioskApiKey : settings.staffApiKey;

  Map<String, String> get _headers => {
        'Content-Type': 'application/json',
        'X-Api-Key': _apiKey,
      };

  String buildPhotoUrl(ContactModel contact) {
    final encodedKey = Uri.encodeQueryComponent(_apiKey);
    return '$_baseUrl/api/contacts/${Uri.encodeComponent(contact.publicCode)}/photo?apiKey=$encodedKey&v=${contact.updatedAtUtc.millisecondsSinceEpoch}';
  }

  Future<Map<String, dynamic>> checkHealth() async {
    final res = await http
        .get(Uri.parse('$_baseUrl/api/health'))
        .timeout(const Duration(seconds: 6));
    if (res.statusCode != 200) {
      throw Exception('Sunucu yanıt vermedi (HTTP ${res.statusCode})');
    }
    return jsonDecode(res.body) as Map<String, dynamic>;
  }

  Future<List<ContactModel>> listContacts({String? query}) async {
    final uri = Uri.parse('$_baseUrl/api/contacts').replace(
      queryParameters: (query != null && query.trim().isNotEmpty)
          ? {'q': query.trim()}
          : null,
    );
    final res = await http.get(uri, headers: _headers).timeout(const Duration(seconds: 10));
    _ensureSuccess(res);
    final list = jsonDecode(res.body) as List<dynamic>;
    return list.map((e) => ContactModel.fromJson(e as Map<String, dynamic>)).toList();
  }

  Future<ContactModel> getByCode(String rawCodeOrQr) async {
    final encoded = Uri.encodeComponent(rawCodeOrQr.trim());
    final res = await http
        .get(Uri.parse('$_baseUrl/api/contacts/$encoded'), headers: _headers)
        .timeout(const Duration(seconds: 10));
    _ensureSuccess(res);
    return ContactModel.fromJson(jsonDecode(res.body) as Map<String, dynamic>);
  }

  Future<ContactModel> createContact(Map<String, dynamic> payload) async {
    final res = await http
        .post(
          Uri.parse('$_baseUrl/api/contacts'),
          headers: _headers,
          body: jsonEncode(payload),
        )
        .timeout(const Duration(seconds: 10));
    _ensureSuccess(res);
    return ContactModel.fromJson(jsonDecode(res.body) as Map<String, dynamic>);
  }

  Future<ContactModel> updateContact(String publicCode, Map<String, dynamic> payload) async {
    final res = await http
        .put(
          Uri.parse('$_baseUrl/api/contacts/${Uri.encodeComponent(publicCode)}'),
          headers: _headers,
          body: jsonEncode(payload),
        )
        .timeout(const Duration(seconds: 10));
    _ensureSuccess(res);
    return ContactModel.fromJson(jsonDecode(res.body) as Map<String, dynamic>);
  }

  Future<ContactModel> uploadPhoto(String publicCode, File photoFile) async {
    final uri = Uri.parse('$_baseUrl/api/contacts/${Uri.encodeComponent(publicCode)}/photo');
    final request = http.MultipartRequest('POST', uri)
      ..headers['X-Api-Key'] = _apiKey
      ..files.add(await http.MultipartFile.fromPath('file', photoFile.path));

    final streamed = await request.send().timeout(const Duration(seconds: 25));
    final res = await http.Response.fromStream(streamed);
    _ensureSuccess(res);
    return ContactModel.fromJson(jsonDecode(res.body) as Map<String, dynamic>);
  }

  Future<ContactModel> markDelivered(String publicCode) async {
    final res = await http
        .post(
          Uri.parse('$_baseUrl/api/contacts/${Uri.encodeComponent(publicCode)}/deliver'),
          headers: _headers,
        )
        .timeout(const Duration(seconds: 10));
    _ensureSuccess(res);
    return ContactModel.fromJson(jsonDecode(res.body) as Map<String, dynamic>);
  }

  Future<Map<String, dynamic>> syncToJtl(String publicCode) async {
    final res = await http
        .post(
          Uri.parse('$_baseUrl/api/contacts/${Uri.encodeComponent(publicCode)}/sync-jtl'),
          headers: _headers,
        )
        .timeout(const Duration(seconds: 20));
    final body = jsonDecode(res.body) as Map<String, dynamic>;
    if (res.statusCode < 200 || res.statusCode >= 300) {
      throw Exception(body['message'] ?? body['error'] ?? 'JTL aktarımı başarısız (HTTP ${res.statusCode})');
    }
    return body;
  }

  void _ensureSuccess(http.Response res) {
    if (res.statusCode >= 200 && res.statusCode < 300) return;
    try {
      final map = jsonDecode(res.body) as Map<String, dynamic>;
      throw Exception(map['error'] ?? map['message'] ?? 'HTTP ${res.statusCode}');
    } catch (_) {
      throw Exception('İstek başarısız (HTTP ${res.statusCode})');
    }
  }
}
