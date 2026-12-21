import 'package:flutter/material.dart';
import 'screens/home_screen.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const IlkTemasApp());
}

class IlkTemasApp extends StatelessWidget {
  const IlkTemasApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'İlkTemas',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xFF1565C0)),
        useMaterial3: true,
      ),
      home: const HomeScreen(),
    );
  }
}
