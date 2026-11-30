import 'package:ai_describes_world/app.dart';
import 'package:ai_describes_world/store.dart';
import 'package:ai_describes_world/models.dart';
import 'package:ai_describes_world/widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'store_test.dart' show FakeApi;

class _CameraReadyApi extends FakeApi {
  @override
  Future<Json> status() async => {
    'mode': 'remote',
    'schema_version': 4,
    'privacy_ready': true,
  };
}

void main() {
  testWidgets('A connected cloud account opens the camera consent on launch', (
    tester,
  ) async {
    final store = AppStore(apiFactory: (_) => _CameraReadyApi())
      ..settings = const AppSettings(
        demo: false,
        baseUrl: worldLensUrl,
        token: 'test-token',
      );
    addTearDown(store.dispose);

    await tester.pumpWidget(WorldApp(store: store));
    await tester.pumpAndSettle();

    expect(find.text('Ask everyone before starting'), findsOneWidget);
    expect(find.text('Describe what’s ahead'), findsNothing);
    expect(store.streaming, isFalse);

    await tester.pumpWidget(const SizedBox());
  });
  testWidgets('dashboard retains sign text omitted from readable_text', (
    tester,
  ) async {
    final analysis = Analysis({
      'id': 'recorded',
      'status': 'completed',
      'mode': 'remote',
      'captured_at': DateTime.now().toUtc().toIso8601String(),
      'model': 'test-model',
      'result': {
        'description': 'A sign.',
        'objects': [],
        'readable_text': [],
        'signs': [
          {
            'text': 'EXIT B',
            'meaning': 'A possible exit',
            'restriction': false,
            'uncertain': true,
          },
        ],
        'alerts': [],
        'limitations': ['Text is partly blurred'],
      },
    });
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(child: ResultCard(analysis: analysis)),
        ),
      ),
    );
    expect(find.textContaining('EXIT B'), findsOneWidget);
    expect(find.textContaining('Uncertain: A possible exit'), findsOneWidget);
    expect(find.textContaining('Text is partly blurred'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
  testWidgets('demo is labelled and camera starts paused', (tester) async {
    final store = AppStore();
    await tester.pumpWidget(WorldApp(store: store, startInLocalMode: true));
    expect(find.text('DEMO · No live AI analysis'), findsOneWidget);
    expect(find.text('Camera is stopped'), findsOneWidget);
    expect(store.latest, isNull);
    await tester.tap(find.text('Ask AI').last);
    await tester.pumpAndSettle();
    expect(find.text('Ask about recent memory'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
    store.dispose();
  });
  testWidgets('example answer stays attributed to its synthetic image', (
    tester,
  ) async {
    final store = AppStore()..loadExample();
    await tester.pumpWidget(WorldApp(store: store, startInLocalMode: true));
    await tester.tap(find.text('Ask AI').last);
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'What does the sign say?');
    await tester.ensureVisible(find.widgetWithText(FilledButton, 'Ask AI'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Ask AI'));
    await tester.pumpAndSettle();
    expect(store.answer!.text, contains('Example only'));
    expect(store.answer!.analysisId, 'demo-example');
    await tester.pumpWidget(const SizedBox());
    store.dispose();
  });
  testWidgets('all main screens support 200 percent text at phone width', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    tester.platformDispatcher.textScaleFactorTestValue = 2;
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    final store = AppStore();
    await tester.pumpWidget(WorldApp(store: store, startInLocalMode: true));
    await tester.pump();
    expect(tester.takeException(), isNull);
    for (final tab in ['Ask AI', 'Saved', 'Settings']) {
      await tester.tap(find.text(tab).last);
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull, reason: tab);
    }
    await tester.pumpWidget(const SizedBox());
    store.dispose();
  });
}
