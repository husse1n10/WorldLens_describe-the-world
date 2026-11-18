import 'package:ai_describes_world/api.dart';
import 'package:ai_describes_world/models.dart';
import 'package:ai_describes_world/screens/photo_page.dart';
import 'package:ai_describes_world/screens/sign_page.dart';
import 'package:ai_describes_world/screens/worldlens_home.dart';
import 'package:ai_describes_world/store.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _PhotoApi extends WorldApi {
  _PhotoApi() : super(const AppSettings());
  final calls = <String>[];
  @override
  Future<String> session() async {
    calls.add('new');
    return 'photo-session';
  }

  @override
  Future<Json> signConsent(String id, String version, bool cloud) async {
    calls.add('consent/$id/$version/$cloud');
    return {};
  }

  @override
  Future<Analysis> upload(
    Uint8List image, {
    required String sessionId,
    required String requestId,
    required int sequence,
    required DateTime capturedAt,
    ScanRequest scan = const ScanRequest(),
  }) async {
    calls.add('upload/$sessionId/${scan.mode.name}');
    return Analysis({
      'id': 'new-photo',
      'status': 'completed',
      'expires_at': DateTime.now()
          .add(const Duration(minutes: 5))
          .toUtc()
          .toIso8601String(),
      'result': {'description': 'A blue cup on a table.'},
    });
  }

  @override
  Future<Json> stopSession(String id) async {
    calls.add('stop/$id');
    return {};
  }
}

class _PhotoStore extends AppStore {
  _PhotoStore(this.client) {
    capabilities = {
      'privacy_ready': true,
      'consent_version': 'version',
      'cloud_processing': false,
    };
  }
  final _PhotoApi client;
  @override
  bool get connected => true;
  @override
  WorldApi get api => client;
}

void main() {
  testWidgets(
    'Home exposes a single named action per card at 200 percent text',
    (tester) async {
      final handle = tester.ensureSemantics();
      addTearDown(handle.dispose);
      tester.view.physicalSize = const Size(320, 640);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      tester.platformDispatcher.textScaleFactorTestValue = 2;
      addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
      var signTaps = 0, photoTaps = 0;
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: WorldLensActions(
              readSign: () => signTaps++,
              ask: () {},
              live: () {},
              photo: () => photoTaps++,
            ),
          ),
        ),
      );
      expect(find.bySemanticsLabel('Read a sign'), findsOneWidget);
      await tester.tap(find.bySemanticsLabel('Read a sign'));
      await tester.pump();
      expect(signTaps, 1);
      await tester.scrollUntilVisible(find.text('Analyze a photo'), 200);
      await tester.ensureVisible(find.bySemanticsLabel('Analyze a photo'));
      await tester.tap(find.bySemanticsLabel('Analyze a photo'));
      expect(photoTaps, 1);
      expect(tester.takeException(), isNull);
    },
  );

  for (final stored in [null, false]) {
    testWidgets('Guided capture initial preference $stored', (tester) async {
      SharedPreferences.setMockInitialValues({
        if (stored != null) 'guided_capture': stored,
      });
      final store = AppStore();
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SignPage(store: store, onCamera: (_) {}),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(
        tester.widget<SwitchListTile>(find.byType(SwitchListTile)).value,
        stored ?? true,
      );
      await tester.pumpWidget(const SizedBox());
      store.dispose();
    });
  }

  testWidgets(
    'picking and cancelling never upload; consent submits one image',
    (tester) async {
      final api = _PhotoApi(), store = _PhotoStore(api);
      const channel = MethodChannel('worldlens/photos');
      final messenger = tester.binding.defaultBinaryMessenger;
      messenger.setMockMethodCallHandler(
        channel,
        (call) async => Uint8List.fromList([1, 2]),
      );
      addTearDown(() => messenger.setMockMethodCallHandler(channel, null));
      String? spoken;
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: PhotoPage(
              store: store,
              onAsk: (_) {},
              onSpeak: (s) => spoken = s,
            ),
          ),
        ),
      );
      await tester.tap(find.text('Choose a photo'));
      await tester.pumpAndSettle();
      expect(api.calls, isEmpty);
      final analyze = find.widgetWithText(FilledButton, 'Analyze photo');
      await tester.tap(analyze);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
      expect(api.calls, isEmpty);
      await tester.tap(analyze);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Agree and analyze'));
      await tester.pumpAndSettle();
      expect(api.calls, [
        'new',
        'consent/photo-session/version/false',
        'upload/photo-session/describe',
        'stop/photo-session',
      ]);
      expect(spoken, 'A blue cup on a table.');
      expect(find.text('Ask about this photo'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
      store.dispose();
      api.close();
    },
  );
}
