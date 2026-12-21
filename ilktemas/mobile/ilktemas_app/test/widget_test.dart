import 'package:flutter_test/flutter_test.dart';
import 'package:ilktemas_app/main.dart';

void main() {
  testWidgets('IlkTemasApp renders HomeScreen', (WidgetTester tester) async {
    await tester.pumpWidget(const IlkTemasApp());
    expect(find.text('Yeni İlk Temas'), findsOneWidget);
    expect(find.text('QR Okut'), findsOneWidget);
  });
}
