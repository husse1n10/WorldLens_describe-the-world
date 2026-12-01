import 'dart:convert';

import 'package:ai_describes_world/api.dart';
import 'package:ai_describes_world/commands.dart';
import 'package:ai_describes_world/models.dart';
import 'package:ai_describes_world/voice_answers.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  final askedAt = DateTime.now();
  Json frame(
    String id,
    String caption, {
    List<Json> objects = const [],
    List<String> text = const [],
    List<Json> ocr = const [],
    String session = 'mine',
    int secondsAgo = 8,
    bool expired = false,
  }) => {
    'id': id,
    'session_id': session,
    'status': 'completed',
    'captured_at': askedAt
        .subtract(Duration(seconds: secondsAgo))
        .toIso8601String(),
    'expires_at': askedAt
        .add(Duration(minutes: expired ? -1 : 5))
        .toIso8601String(),
    'result': {
      'description': caption,
      'objects': objects,
      'readable_text': text,
      'ocr_evidence': ocr,
      'limitations': ['AI may be mistaken.'],
    },
  };

  WorldApi client(Future<http.Response> Function(http.Request) handler) =>
      WorldApi(
        const AppSettings(baseUrl: 'https://worldlens.example'),
        client: MockClient(handler),
      );

  Future<Answer> recall(String question, List<Json> frames) {
    expect(VoiceCommand.refersToMemory(question), isTrue);
    final query = VoiceMemoryQuestion.parse(question)!;
    final api = client((request) async {
      expect(request.method, 'GET');
      expect(request.url.path, '/history');
      expect(request.url.queryParameters['session_id'], 'mine');
      return http.Response(jsonEncode({'items': frames}), 200);
    });
    return query.answer(
      api,
      'mine',
      question,
      'en',
      askedAt,
      current: () => true,
    );
  }

  test('current sign reading and object finder retain their commands', () {
    expect(VoiceCommand.refersToMemory('What does this sign say?'), isFalse);
    expect(
      VoiceCommand.parse('What does this sign say?').kind,
      CommandKind.read,
    );
    expect(VoiceCommand.refersToMemory('Find a red chair.'), isFalse);
    expect(VoiceCommand.parse('Find a red chair.').kind, CommandKind.find);
    expect(
      VoiceCommand.asksForSceneOverview('What do you see in front of me?'),
      isTrue,
    );
    expect(
      VoiceMemoryQuestion.parse('What did the box say earlier?')?.subject,
      'box',
    );
  });

  test('live overview uses the detailed saved description and adds distinct objects', () async {
    final api = client((_) async => throw StateError('No new analysis needed'));
    final scene = Analysis(
      frame(
        'live',
        'Possible observation: Door with glass panels and a handle.',
        objects: [
          {'label': 'door'},
          {'label': 'chair', 'position': 'right'},
        ],
      ),
    );
    final answer = await answerLiveOverview(
      api,
      scene,
      'What’s in front of me?',
      'en',
    );
    expect(
      answer.text,
      'Door with glass panels and a handle. I can also see a chair on the right.',
    );
    expect(answer.analysisId, 'live');
    expect(answer.text, isNot(contains('Possible')));
    expect(scene.spokenDescription, contains('AI may be mistaken.'));
  });

  test(
    'a one-word live caption is expanded using the same frame only',
    () async {
      final scene = Analysis(frame('live', 'Possible observation: Door.'));
      final api = client((request) async {
        expect(request.method, 'POST');
        expect(request.url.path, '/questions');
        final payload = jsonDecode(request.body) as Json;
        expect(payload['analysis_id'], scene.id);
        expect(payload['session_id'], isNull);
        expect(payload['question'], contains('visible features'));
        return http.Response(
          jsonEncode({
            'id': 'answer',
            'analysis_id': scene.id,
            'language': 'en',
            'answer': 'Possible observation: A wooden door has a glass panel and a silver handle.',
          }),
          200,
        );
      });
      final answer = await answerLiveOverview(
        api,
        scene,
        'What’s in front of me?',
        'en',
      );
      expect(
        answer.text,
        'A wooden door has a glass panel and a silver handle.',
      );
      expect(answer.analysisId, scene.id);
    },
  );

  test(
    'failed live reanalysis speaks the known object and admits missing detail',
    () async {
      final api = client((_) async => http.Response('{}', 429));
      final scene = Analysis(frame('live', 'Door'));
      final answer = await answerLiveOverview(
        api,
        scene,
        'What’s in front of me?',
        'en',
      );
      expect(answer.text, 'I can see a door. I can’t make out more detail.');
    },
  );

  test(
    'past door question speaks saved text from the matching frame',
    () async {
      final answer = await recall('What was written on the door?', [
        frame('laptop', 'A laptop on a desk.', text: ['SETTINGS']),
        frame(
          'door',
          'A door with a handle.',
          ocr: [
            {'text': 'Room 204', 'score': .97},
          ],
          secondsAgo: 52,
        ),
      ]);
      expect(answer.analysisId, 'door');
      expect(
        answer.text,
        'I could read “Room 204” in the earlier frame with the door.',
      );
    },
  );

  test(
    'conflicting or weak OCR for the requested object leads to uncertainty',
    () async {
      const question = 'What was written on the box previously?';
      for (final frames in [
        [
          frame('one', 'A box on the table.', text: ['FIRST', 'SECOND']),
        ],
        [
          frame(
            'one',
            'A box on the table.',
            text: ['BLUR'],
            ocr: [
              {'text': 'BLUR', 'score': .45},
            ],
          ),
        ],
        [
          frame('one', 'A box on the table.', text: ['FIRST']),
          frame('two', 'A box on the floor.', text: ['SECOND']),
        ],
      ]) {
        final answer = await recall(question, frames);
        expect(answer.text, 'I don’t know.');
        expect(answer.analysisId, isNull);
      }
    },
  );

  test('past sighting needs the requested color attached to the chair in a valid frame', () async {
    const question = 'Did I passed by a red chair?';
    final unrelated = frame('unrelated', 'A red box beside a blue chair.');
    final negative = frame('negative', 'No red chair is visible.');
    final match = frame(
      'chair',
      'Possible observation: There is a red chair next to a window.',
      secondsAgo: 98,
    );
    final answer = await recall(question, [unrelated, negative, match]);
    expect(answer.text, 'Yes, an earlier frame shows a red chair.');
    expect(answer.analysisId, 'chair');
    final unknown = await recall(question, [
      unrelated,
      negative,
      frame('other', 'A red chair.', session: 'shared'),
      frame('future', 'A red chair.', secondsAgo: -1),
      frame('expired', 'A red chair.', expired: true),
    ]);
    expect(unknown.text, 'I don’t know.');
  });
}
