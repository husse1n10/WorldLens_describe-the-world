import 'dart:convert';
import 'dart:typed_data';

import 'package:ai_describes_world/api.dart';
import 'package:ai_describes_world/commands.dart';
import 'package:ai_describes_world/live_page.dart';
import 'package:ai_describes_world/models.dart';
import 'package:ai_describes_world/reading_text.dart';
import 'package:ai_describes_world/store.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  test('Camera consent enables available voice services and respects prior choices', () async {
    SharedPreferences.setMockInitialValues({'azure_speech_enabled': false});
    await runCloudVoiceConsentTest();
  });
  test('Each detected language is sent with its camera question', () async {
    const fixtures = [
      ('What do you see?', 'en'),
      ('Qu’est-ce que tu vois ?', 'fr'),
      ('شو في قدامي؟', 'ar'),
    ];
    var index = 0;
    final client = MockClient((request) async {
      final (text, language) = fixtures[index];
      final Map<String, Object?> response;
      if (request.url.path == '/transcriptions') {
        expect(request.body, contains('name="detect_language"'));
        expect(request.body, contains('true'));
        response = {'text': text, 'language': language};
      } else {
        final question = jsonDecode(request.body) as Map<String, dynamic>;
        expect(question['question'], text);
        expect(question['language'], language);
        expect(question['current_scene'], true);
        response = {'answer': text, 'language': language};
        index++;
      }
      return http.Response.bytes(utf8.encode(jsonEncode(response)), 200);
    });
    final api = WorldApi(
      const AppSettings(baseUrl: 'https://worldlens.example'),
      client: client,
    );
    addTearDown(api.close);
    for (final (text, language) in fixtures) {
      final transcript = await api.transcribe(
        Uint8List(12),
        sessionId: 'test',
        fallbackLanguage: 'en',
        detectLanguage: true,
      );
      expect(transcript, (text: text, language: language));
      final answer = await api.askCurrentScene(
        'test',
        transcript.text,
        language: transcript.language,
      );
      expect(answer.language, language);
    }
  });

  test('An older server response keeps the selected language', () async {
    final client = MockClient(
      (_) async => http.Response('{"text":"Bonjour"}', 200),
    );
    final api = WorldApi(
      const AppSettings(baseUrl: 'https://worldlens.example'),
      client: client,
    );
    addTearDown(api.close);
    final transcript = await api.transcribe(
      Uint8List(12),
      sessionId: 'test',
      fallbackLanguage: 'fr',
    );
    expect(transcript, (text: 'Bonjour', language: 'fr'));
  });

  test('Manual Arabic overrides automatic detection where supported', () async {
    SharedPreferences.setMockInitialValues({});
    final store = AppStore();
    addTearDown(store.dispose);
    expect(store.detectVoiceQuestionLanguage, isFalse);
    store.capabilities = {
      'voice_language_detection': true,
      'voice_question_languages': ['en', 'fr', 'ar'],
    };
    expect(store.detectVoiceQuestionLanguage, isTrue);
    store.rememberVoiceQuestionLanguage('fr');
    expect(store.voiceQuestionFallback, 'fr');
    await store.setVoiceQuestionLanguage('ar');
    expect(store.voiceQuestionFallback, 'ar');
    expect(store.detectVoiceQuestionLanguage, isFalse);
    store.rememberVoiceQuestionLanguage('en');
    await store.setVoiceQuestionLanguage('auto');
    expect(store.detectVoiceQuestionLanguage, isTrue);
    expect(store.voiceQuestionFallback, 'fr');
  });

  test('Object names use the configured language instead of the last detection', () async {
    SharedPreferences.setMockInitialValues({});
    final store = AppStore();
    addTearDown(store.dispose);
    store.capabilities = {
      'voice_language_detection': true,
      'voice_question_languages': ['en', 'fr', 'ar'],
    };
    store.settings = const AppSettings(language: 'en');
    store.rememberVoiceQuestionLanguage('ar');

    expect(store.voiceQuestionFallback, 'ar');
    expect(store.objectSearchVoiceLanguage, 'en');

    await store.setVoiceQuestionLanguage('ar');
    expect(store.objectSearchVoiceLanguage, 'ar');
    expect(VoiceCommand.parse('Find for a mouse.').target, 'a mouse');
  });

  test('Reading answers keep the text and explain recognition uncertainty', () {
    final answer = Answer({'answer': 'Detected text (may contain OCR errors): “EXIT”'});
    expect(answer.text, 'Here’s what I could read. Some words may be wrong. “EXIT”');
    expect(plainReadingNotice('Turn left at the sign.'), 'Turn left at the sign.');
  });

  test('a natural scene question and explicit Memory overview are recognized', () {
    expect(VoiceCommand.asksForSceneOverview('What’s in front of me?'), isTrue);
    expect(VoiceCommand.asksForSceneOverview('Take a photo and describe it.'), isFalse);
    expect(VoiceCommand.readsLatestMemory('Read my memory.'), isTrue);
    expect(VoiceCommand.asksForMemoryOverview('What did I see earlier?'), isTrue);
    expect(VoiceCommand.asksForMemoryOverview('Where was my laptop earlier?'), isFalse);
  });

  test('capture replies speak the saved caption, objects, text, and uncertainty', () {
    final frame = Analysis({
      'id': 'frame',
      'status': 'completed',
      'captured_at': '2026-11-30T15:00:00Z',
      'expires_at': '2026-11-30T15:10:00Z',
      'result': {
        'description': 'A white object is near the chair.',
        'objects': [{'label': 'laptop', 'position': 'right', 'detail': 'Silver case'}],
        'readable_text': ['EXIT'],
        'signs': [{'text': 'EXIT', 'meaning': 'An exit may be marked', 'uncertain': true}],
        'findings': [{'message': 'A closed door is in view.'}],
        'limitations': ['The lower part of the image is obscured'],
      },
    });
    final answer = Answer.fromCapture(frame, 'What’s in front of me?');
    expect(answer.isCaptureRead, isTrue);
    expect(answer.analysisId, 'frame');
    expect(answer.json['expires_at'], frame.json['expires_at']);
    expect(answer.text, contains('A white object is near the chair.'));
    expect(answer.text, contains('laptop on the right.\nSilver case.'));
    expect(answer.text, contains('A closed door is in view.'));
    expect(answer.text, contains('Some words may be wrong.'));
    expect('EXIT'.allMatches(answer.text), hasLength(1));
    expect(answer.text, contains('Possible sign meaning'));
    expect(answer.text, contains('The lower part of the image is obscured.'));
  });

  test('a saved-picture overview reads its analysis without another AI answer', () async {
    final now = DateTime.now();
    final source = {
      'id': 'saved',
      'status': 'completed',
      'captured_at': now.subtract(const Duration(seconds: 10)).toIso8601String(),
      'expires_at': now.add(const Duration(minutes: 2)).toIso8601String(),
      'result': {'description': 'A desk and a silver laptop.'},
    };
    final client = MockClient((request) async {
      return http.Response(switch (request.url.path) {
        '/status' => '{"schema_version":4}',
        '/sessions' => '{"id":"session"}',
        '/analyses/saved' => jsonEncode(source),
        _ => throw StateError('Unexpected endpoint: ${request.url.path}'),
      }, 200);
    });
    final store = AppStore(
      apiFactory: (settings) => WorldApi(settings, client: client),
    );
    addTearDown(store.dispose);
    store.settings = const AppSettings(
      demo: false, baseUrl: 'https://worldlens.example', token: 'test',
    );
    await store.connect();
    store.selected = Analysis(source);

    await store.ask('What’s in front of me?');

    expect(store.answer?.isCaptureRead, isTrue);
    expect(store.answer?.text, 'A desk and a silver laptop.');
  });

  test('a live overview uses a recent scene analysis from the active session', () {
    final now = DateTime.utc(2026, 11, 30, 15);
    Analysis frame(String id, String session, int age, Json result, {bool expired = false}) =>
        Analysis({
          'id': id,
          'session_id': session,
          'status': 'completed',
          'captured_at': now.subtract(Duration(seconds: age)).toIso8601String(),
          'expires_at': now.add(Duration(seconds: expired ? -1 : 60)).toIso8601String(),
          'result': {'description': 'Visible scene.', ...result},
        });
    final frames = [
      frame('answer-only', 'session', 1, {'live_question': true}),
      frame('expired', 'session', 2, {}, expired: true),
      frame('different-session', 'other', 2, {}),
      frame('ocr', 'session', 3, {'scan_options': {'mode': 'read'}}),
      frame('too-old', 'session', 16, {}),
      frame('current-scene', 'session', 8, {}),
    ];
    expect(selectLiveQuestionFrame(
      frames,
      session: 'session',
      now: now,
      maximumAge: const Duration(seconds: 15),
      sceneOnly: true,
    )?.id, 'current-scene');
  });

  test('Lebanese Arabic is routed to a description and Arabic speech', () {
    expect(VoiceCommand.parse('شو في قدّامي؟').kind, CommandKind.scan);
    expect(readingParts('أرى كوباً.', 'ar').single.language, 'ar');
    expect(readingParts('٢٠٤', 'ar').single.language, 'ar');
  });
}

Future<void> runCloudVoiceConsentTest() async {
  const settings = AppSettings(
    demo: false,
    baseUrl: 'https://worldlens.example',
    token: 'test',
  );
  final client = MockClient((request) async {
    return http.Response(switch (request.url.path) {
      '/status' =>
        '{"schema_version":5,"chirp_voice":true,"azure_speech_available":true}',
      '/sessions' => '{"id":"session"}',
      '/sessions/session/consent' => '{}',
      _ => throw StateError('Unexpected endpoint: ${request.url.path}'),
    }, 200);
  });
  final store = AppStore(
    apiFactory: (value) => WorldApi(value, client: client),
  );
  addTearDown(store.dispose);
  await store.load();
  store.settings = settings;
  await store.connect();
  expect(store.offerGoogleVoice, isTrue);
  expect(store.offerAzureSpeech, isFalse);
  expect(store.useGoogleVoice, isFalse);

  await store.grantSession(cloudVoiceConsent: true);
  expect(store.useGoogleVoice, isTrue);
  expect(store.useAzureSpeech, isFalse);
  await store.grantSession(cloudVoiceConsent: false);
  expect(store.useGoogleVoice, isFalse);
  expect(store.googleVoiceEnabled, isTrue);
  final prefs = await SharedPreferences.getInstance();
  expect(prefs.getBool('google_hd_voice'), isTrue);
  expect(prefs.getBool('azure_speech_enabled'), isFalse);
}
