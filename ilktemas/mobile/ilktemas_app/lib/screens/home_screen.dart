import 'package:flutter/material.dart';
import '../models/contact_model.dart';
import '../services/api_service.dart';
import '../services/settings_service.dart';
import 'contact_detail_screen.dart';
import 'create_contact_screen.dart';
import 'kiosk_screen.dart';
import 'qr_scanner_screen.dart';
import 'settings_screen.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  final _settingsService = SettingsService();
  final _searchController = TextEditingController();

  AppSettings _settings = AppSettings.defaults;
  List<ContactModel> _contacts = [];
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _initAndLoad();
  }

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  Future<void> _initAndLoad() async {
    final loaded = await _settingsService.load();
    if (!mounted) return;
    setState(() => _settings = loaded);
    await _loadContacts();
  }

  Future<void> _loadContacts() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final api = ApiService(_settings);
      final items = await api.listContacts(query: _searchController.text);
      if (!mounted) return;
      setState(() {
        _contacts = items;
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = e.toString().replaceFirst('Exception: ', '');
        _loading = false;
      });
    }
  }

  Color _statusColor(String status) {
    switch (status) {
      case 'Delivered':
        return Colors.green;
      case 'JtlSynced':
        return Colors.blue;
      case 'InfoComplete':
        return Colors.orange;
      default:
        return Colors.grey;
    }
  }

  @override
  Widget build(BuildContext context) {
    final api = ApiService(_settings);
    return Scaffold(
      appBar: AppBar(
        title: Text(_settings.shopName),
        actions: [
          IconButton(
            tooltip: 'Müşteri Tableti (Kiosk) Modu',
            icon: const Icon(Icons.tablet_android),
            onPressed: () async {
              await Navigator.push(
                context,
                MaterialPageRoute(builder: (_) => KioskScreen(settings: _settings)),
              );
              _loadContacts();
            },
          ),
          IconButton(
            tooltip: 'Ayarlar',
            icon: const Icon(Icons.settings),
            onPressed: () async {
              final updated = await Navigator.push<AppSettings>(
                context,
                MaterialPageRoute(builder: (_) => SettingsScreen(initial: _settings)),
              );
              if (updated != null) {
                setState(() => _settings = updated);
                _loadContacts();
              }
            },
          ),
        ],
      ),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
            child: Row(
              children: [
                Expanded(
                  child: FilledButton.icon(
                    style: FilledButton.styleFrom(
                      padding: const EdgeInsets.symmetric(vertical: 16),
                    ),
                    icon: const Icon(Icons.qr_code_2),
                    label: const Text('Yeni İlk Temas'),
                    onPressed: () async {
                      await Navigator.push(
                        context,
                        MaterialPageRoute(
                          builder: (_) => CreateContactScreen(settings: _settings),
                        ),
                      );
                      _loadContacts();
                    },
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: FilledButton.tonalIcon(
                    style: FilledButton.styleFrom(
                      padding: const EdgeInsets.symmetric(vertical: 16),
                    ),
                    icon: const Icon(Icons.qr_code_scanner),
                    label: const Text('QR Okut'),
                    onPressed: () async {
                      await Navigator.push(
                        context,
                        MaterialPageRoute(
                          builder: (_) => QrScannerScreen(settings: _settings),
                        ),
                      );
                      _loadContacts();
                    },
                  ),
                ),
              ],
            ),
          ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
            child: TextField(
              controller: _searchController,
              decoration: InputDecoration(
                hintText: 'Kod, isim, not veya Kundennummer ara...',
                prefixIcon: const Icon(Icons.search),
                suffixIcon: _searchController.text.isNotEmpty
                    ? IconButton(
                        icon: const Icon(Icons.clear),
                        onPressed: () {
                          _searchController.clear();
                          _loadContacts();
                        },
                      )
                    : null,
                border: const OutlineInputBorder(),
                isDense: true,
              ),
              onSubmitted: (_) => _loadContacts(),
              onChanged: (_) => setState(() {}),
            ),
          ),
          Expanded(
            child: RefreshIndicator(
              onRefresh: _loadContacts,
              child: _loading
                  ? const Center(child: CircularProgressIndicator())
                  : _error != null
                      ? ListView(
                          padding: const EdgeInsets.all(24),
                          children: [
                            const Icon(Icons.cloud_off, size: 48, color: Colors.redAccent),
                            const SizedBox(height: 12),
                            Text(
                              'Ofis sunucusuna bağlanılamadı:\n$_error',
                              textAlign: TextAlign.center,
                            ),
                            const SizedBox(height: 12),
                            Center(
                              child: OutlinedButton.icon(
                                onPressed: _loadContacts,
                                icon: const Icon(Icons.refresh),
                                label: const Text('Tekrar Dene'),
                              ),
                            ),
                          ],
                        )
                      : _contacts.isEmpty
                          ? ListView(
                              padding: const EdgeInsets.all(32),
                              children: const [
                                Icon(Icons.inbox_outlined, size: 52, color: Colors.grey),
                                SizedBox(height: 12),
                                Text(
                                  'Henüz kayıt yok. "Yeni İlk Temas" ile başlayın.',
                                  textAlign: TextAlign.center,
                                ),
                              ],
                            )
                          : ListView.separated(
                              itemCount: _contacts.length,
                              separatorBuilder: (_, __) => const Divider(height: 1),
                              itemBuilder: (context, index) {
                                final c = _contacts[index];
                                return ListTile(
                                  leading: CircleAvatar(
                                    radius: 24,
                                    backgroundColor: Colors.blueGrey.shade100,
                                    backgroundImage: c.hasPhoto
                                        ? NetworkImage(api.buildPhotoUrl(c))
                                        : null,
                                    child: c.hasPhoto
                                        ? null
                                        : const Icon(Icons.person_outline),
                                  ),
                                  title: Text(
                                    c.displayTitle,
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                  ),
                                  subtitle: Text(
                                    [
                                      c.publicCode,
                                      if (c.jtlCustomerNumber != null) 'KD: ${c.jtlCustomerNumber}',
                                      if (c.quickNote != null && c.quickNote != c.displayTitle) c.quickNote!,
                                    ].join(' • '),
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                  ),
                                  trailing: Chip(
                                    label: Text(
                                      c.statusLabel,
                                      style: const TextStyle(fontSize: 11, color: Colors.white),
                                    ),
                                    backgroundColor: _statusColor(c.status),
                                    padding: EdgeInsets.zero,
                                  ),
                                  onTap: () async {
                                    await Navigator.push(
                                      context,
                                      MaterialPageRoute(
                                        builder: (_) => ContactDetailScreen(
                                          settings: _settings,
                                          contact: c,
                                        ),
                                      ),
                                    );
                                    _loadContacts();
                                  },
                                );
                              },
                            ),
            ),
          ),
        ],
      ),
    );
  }
}
