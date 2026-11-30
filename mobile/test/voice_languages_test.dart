import 'dart:convert';
import 'dart:typed_data';

import 'package:ai_describes_world/api.dart';
import 'package:ai_describes_world/commands.dart';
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
