import 'dart:convert';
import 'dart:typed_data';

import 'package:ai_describes_world/api.dart';
import 'package:ai_describes_world/app.dart';
import 'package:ai_describes_world/commands.dart';
import 'package:ai_describes_world/feedback_policy.dart';
import 'package:ai_describes_world/models.dart';
import 'package:ai_describes_world/observation_panel.dart';
import 'package:ai_describes_world/store.dart';
import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'store_test.dart' show FakeApi, capture, connected;

Analysis observation(
  DateTime time, {
  bool demo = false,
  String key = 'aaaaaaaaaaaaaaaaaaaa',
}) => Analysis({
  'id': 'capture',
  'status': 'completed',
  'mode': demo ? 'demo' : 'remote',
  'captured_at': time.toUtc().toIso8601String(),
  'result': <String, dynamic>{
    'description': 'Recorded stairs.',
    'alerts': [
      {
        'fingerprint': key,
        'priority': 'caution',
        'message': 'Possible stairs.',
      },
    ],
  },
});

class StatusApi extends FakeApi {
  int schema = 4;
  bool fail = false;
  @override
  Future<Json> status() async {
    if (fail) throw ApiException('Unavailable');
    return {'mode': 'remote', 'schema_version': schema};
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() {
    SharedPreferences.setMockInitialValues({});
    FlutterSecureStorage.setMockInitialValues({});
  });
  for (final sample in [
    ('Describe the scene!', CommandKind.scan),
    ('اقرأ النص', CommandKind.read),
    ('DÉCRIS LA SCÈNE', CommandKind.scan),
    ('Répète ça', CommandKind.repeat),
    ('وقف الحكي', CommandKind.stop),
  ]) {
    test('command: ${sample.$1}', () {
      expect(VoiceCommand.parse(sample.$1).kind, sample.$2);
    });
  }
  test('object commands support English, French and Arabic', () {
    for (final text in ['Find my bag', 'Où est mon sac ?', 'ابحث عن حقيبتي']) {
      final command = VoiceCommand.parse(text);
      expect(command.kind, CommandKind.find);
      expect(command.target, isNotEmpty);
      expect(command.scan.mode, ScanMode.find);
    }
  });
  test('questions and invalid targets never become incidental commands', () {
    for (final text in [
      'Why does it say stop?',
      'Do not read this',
      'find',
      'find ${'x' * 81}',
    ]) {
      expect(VoiceCommand.parse(text).kind, CommandKind.unknown);
    }
  });
  test(
    'cooldown suppresses duplicate feedback, expires, and retains dashboard',
    () {
      final policy = FeedbackPolicy(), now = DateTime(2026, 10, 4);
      const settings = AppSettings(vibrate: true, alertCooldownSeconds: 120);
      expect(policy.evaluate(observation(now), settings, now).vibrate, isTrue);
      final later = now.add(const Duration(seconds: 60));
      final item = observation(later);
      final repeated = policy.evaluate(item, settings, later);
      expect(repeated.vibrate, isFalse);
      expect(repeated.excluded, ['aaaaaaaaaaaaaaaaaaaa']);
      expect(item.items('alerts'), hasLength(1));
      final expiry = now.add(const Duration(seconds: 120));
      expect(
        policy.evaluate(observation(expiry), settings, expiry).vibrate,
        isTrue,
      );
      policy.reset();
      expect(
        policy.evaluate(observation(expiry), settings, expiry).vibrate,
        isTrue,
      );
    },
  );
  test(
    'stale and demo observations never vibrate; default haptics are off',
    () {
      final now = DateTime(2026, 10, 4), policy = FeedbackPolicy();
      expect(
        policy.evaluate(observation(now), const AppSettings(), now).vibrate,
        isFalse,
      );
      for (final item in [
        observation(now.subtract(const Duration(seconds: 60))),
        observation(now, demo: true),
      ]) {
        final decision = policy.evaluate(
          item,
          const AppSettings(vibrate: true),
          now,
        );
        expect(decision.vibrate, isFalse);
        expect(decision.excluded, ['aaaaaaaaaaaaaaaaaaaa']);
      }
      expect(
        Analysis.example().isStaleAt(now.add(const Duration(days: 500))),
        isFalse,
      );
    },
  );
  test(
    'upload carries selected task, language, target, and traffic opt-in',
    () async {
      final api = WorldApi(
        const AppSettings(
          baseUrl: 'https://example.invalid',
          language: 'fr',
          trafficSignals: true,
        ),
        client: MockClient((request) async {
          final multipart = utf8.decode(request.bodyBytes);
          for (final part in [
            'name="language"\r\n\r\nfr',
            'name="scan_mode"\r\n\r\nfind',
            '\r\n\r\nحقيبة\r\n',
            'name="traffic_signals"\r\n\r\ntrue',
          ]) {
            expect(multipart, contains(part));
          }
          return http.Response('{"id":"capture"}', 202);
        }),
      );
      await api.upload(
        Uint8List.fromList([1]),
        sessionId: 'session',
        requestId: 'request',
        sequence: 1,
        capturedAt: DateTime.now(),
        scan: const ScanRequest(mode: ScanMode.find, target: ' حقيبة '),
      );
      api.close();
    },
  );
  test(
    'speech sends repeat exclusions, requested style, and source language',
    () async {
      final api = WorldApi(
        const AppSettings(baseUrl: 'https://example.invalid', language: 'en'),
        client: MockClient((request) async {
          final body = jsonDecode(request.body) as Json;
          expect(body['language'], 'fr');
          expect(body['style'], 'brief');
          expect(body['exclude_fingerprints'], ['aaaaaaaaaaaaaaaaaaaa']);
          return http.Response.bytes([1, 2, 3], 200);
        }),
      );
      await api.speech(
        analysisId: 'capture',
        language: 'fr',
        style: 'brief',
        excludeFingerprints: ['aaaaaaaaaaaaaaaaaaaa'],
      );
      api.close();
    },
  );
  test(
    'v0.2 backend is rejected with an explicit upgrade instruction',
    () async {
      final store = await connected(StatusApi()..schema = 2);
      expect(store.connected, isFalse);
      expect(store.error, contains('init_db.py'));
      store.dispose();
    },
  );
  test(
    'connection loss and recovery retain the last successful image',
    () async {
      final api = StatusApi();
      final active = await connected(api);
      active.latest = capture('previous');
      api.fail = true;
      await active.checkConnection();
      expect(active.connectionIssue, isTrue);
      expect(active.latest!.id, 'previous');
      api.fail = false;
      await active.checkConnection();
      expect(active.connectionIssue, isFalse);
      expect(active.lastContactAt, isNotNull);
      active.dispose();
    },
  );
  test(
    'new settings persist across app reload without exposing token to preferences',
    () async {
      final store = AppStore();
      await store.configure(
        const AppSettings(
          language: 'fr',
          briefSpeech: false,
          vibrate: true,
          alertCooldownSeconds: 60,
          trafficSignals: true,
          token: 'private-token',
        ),
      );
      final reopened = AppStore();
      await reopened.load();
      expect(reopened.settings.language, 'fr');
      expect(reopened.settings.briefSpeech, isFalse);
      expect(reopened.settings.vibrate, isTrue);
      expect(reopened.settings.trafficSignals, isTrue);
      expect(reopened.settings.alertCooldownSeconds, 60);
      expect(
        (await SharedPreferences.getInstance()).getKeys(),
        isNot(contains('app_token')),
      );
      store.dispose();
      reopened.dispose();
    },
  );
  testWidgets('Arabic finding evidence renders in RTL with uncertainty', (
    tester,
  ) async {
    final item = observation(DateTime.now());
    item.result.addAll({
      'language': 'ar',
      'findings': [
        {
          'label': 'درج',
          'message': 'درج محتمل على اليمين.',
          'evidence': 'حواف متتابعة.',
          'detail': '',
          'priority': 'caution',
          'uncertain': true,
        },
      ],
    });
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(child: ObservationPanel(analysis: item)),
        ),
      ),
    );
    expect(
      Directionality.of(tester.element(find.text('درج'))),
      TextDirection.rtl,
    );
    expect(find.textContaining('حواف متتابعة.'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
  testWidgets(
    'long announcements remain accessible without overflowing at 200 percent',
    (tester) async {
      tester.view.physicalSize = const Size(844, 390);
      tester.view.devicePixelRatio = 1;
      tester.platformDispatcher.textScaleFactorTestValue = 2;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
      final store = AppStore();
      final message = List.filled(
        30,
        'Recorded scene with a possible object.',
      ).join(' ');
      store.announceText(message);
      await tester.pumpWidget(WorldApp(store: store, startInLocalMode: true));
      await tester.pumpAndSettle();
      final announcement = find.byWidgetPredicate(
        (widget) =>
            widget is Semantics &&
            widget.properties.liveRegion == true &&
            widget.properties.label == message,
      );
      expect(announcement, findsOneWidget);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
      store.dispose();
    },
  );
}
