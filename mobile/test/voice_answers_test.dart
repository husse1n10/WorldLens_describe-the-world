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
      if (request.method == 'POST') {
        expect(request.url.path, '/questions');
        final body = jsonDecode(request.body) as Json;
        if (body['session_id'] != null) {
          expect(body['question'], contains('earlier'));
          return http.Response(jsonEncode({'outcome': 'no_evidence'}), 200);
        }
        expect(
          frames.map((frame) => frame['id']),
          contains(body['analysis_id']),
        );
        return http.Response(
          jsonEncode({'analysis_id': body['analysis_id'], 'answer': 'No.'}),
          200,
        );
      }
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

  test('a tree in an older capture is found after the scene changes', () async {
    final frames = [
      frame('road', 'Empty street.'),
      frame('tree', 'Trees line a garden path.', secondsAgo: 154),
      frame('kitchen', 'Kitchen cupboards.', secondsAgo: 208),
    ];
    for (final question in [
      'Did I passed by a tree?',
      'Was there a tree before?',
      'Did we walk past a tree earlier?',
    ]) {
      final answer = await recall(question, frames);
      expect(answer.analysisId, 'tree');
      expect(answer.text, startsWith('Yes'));
    }
  });

  test(
    'five captures return both earlier signs with their own times',
    () async {
      final answer = await recall('What did the sign say earlier?', [
        frame('garden', 'A garden.'),
        frame(
          'stop',
          'A sign beside the road.',
          text: ['STOP'],
          secondsAgo: 120,
        ),
        frame('tree', 'A tree.', secondsAgo: 70),
        frame(
          'parking',
          'A street sign.',
          text: ['No Parking'],
          secondsAgo: 180,
        ),
        frame('hall', 'A hallway.', secondsAgo: 100),
      ]);
      expect(answer.text, contains('2 minutes ago, “STOP”'));
      expect(answer.text, contains('3 minutes ago, “No Parking”'));
    },
  );

  test(
    'reads the door just passed using the same photo endpoint as Memory',
    () async {
      const question = 'What was written on the door I just passed?';
      final query = VoiceMemoryQuestion.parse(question)!;
      expect(query.subject, 'door');
      final asked = <String>[];
      final api = client((request) async {
        if (request.method == 'GET') {
          return http.Response(
            jsonEncode({
              'items': [
                frame('road', 'A road sign.', text: ['STOP']),
                frame(
                  'older',
                  'A blue door.',
                  text: ['Main Office'],
                  secondsAgo: 120,
                ),
                frame('door', 'A door with a handle.', secondsAgo: 60),
              ],
            }),
            200,
          );
        }
        final body = jsonDecode(request.body) as Json;
        if (body['session_id'] == 'mine') {
          expect(body['question'], 'Was there a door earlier?');
          return http.Response('{"analysis_id":"older"}', 200);
        }
        expect(body['session_id'], isNull);
        asked.add(body['analysis_id'] as String);
        return http.Response(
          jsonEncode({'analysis_id': 'door', 'answer': 'Room 204.'}),
          200,
        );
      });
      final answer = await query.answer(
        api,
        'mine',
        question,
        'en',
        askedAt,
        current: () => true,
      );
      expect(asked, ['door']);
      expect(answer.text, 'Room 204.');
      expect(answer.analysisId, 'door');
    },
  );

  test('checks a candidate photo when its caption omitted the tree', () async {
    const question = 'Did I pass a tree?';
    final api = client((request) async {
      if (request.method == 'GET') {
        return http.Response(
          jsonEncode({
            'items': [frame('path', 'A path in a garden.')],
          }),
          200,
        );
      }
      final body = jsonDecode(request.body) as Json;
      if (body.containsKey('session_id')) {
        return http.Response(
          jsonEncode({
            'outcome': 'needs_selection',
            'candidates': [
              {'id': 'inaccessible'},
              {'id': 'path'},
            ],
          }),
          200,
        );
      }
      expect(body['analysis_id'], 'path');
      expect(body['question'], 'Does this photo show a tree?');
      return http.Response(
        jsonEncode({'analysis_id': 'path', 'answer': 'Yes.'}),
        200,
      );
    });
    final answer = await VoiceMemoryQuestion.parse(question)!
        .answer(api, 'mine', question, 'en', askedAt, current: () => true);
    expect(answer.text, startsWith('Yes'));
    expect(answer.analysisId, 'path');
  });

  test(
    'semantic hits precede partial captions and require photo evidence',
    () async {
      const question = 'Did I pass a red chair earlier?';
      final calls = <String>[];
      final api = client((request) async {
        if (request.method == 'GET') {
          return http.Response(
            jsonEncode({
              'items': [
                for (var i = 0; i < 4; i++) frame('blue$i', 'A blue chair.'),
                frame('wrong', 'A red wall.'),
                frame('right', 'A reading corner.', secondsAgo: 120),
              ],
            }),
            200,
          );
        }
        final body = jsonDecode(request.body) as Json;
        expect(body.containsKey('current_scene'), isFalse);
        if (body['session_id'] == 'mine') {
          calls.add('search');
          expect(body['question'], 'Was there a red chair earlier?');
          return http.Response(
            jsonEncode({
              'outcome': 'needs_selection',
              'candidates': [
                {'id': 'wrong'},
                {'id': 'right'},
              ],
            }),
            200,
          );
        }
        final id = body['analysis_id'] as String;
        calls.add(id);
        return http.Response(
          jsonEncode({
            'analysis_id': id,
            'answer': id == 'right'
                ? 'Yes.'
                : "This photo doesn't show a red chair.",
          }),
          200,
        );
      });
      final answer = await VoiceMemoryQuestion.parse(question)!
          .answer(api, 'mine', question, 'en', askedAt, current: () => true);
      expect(calls, ['search', 'wrong', 'right']);
      expect(answer.analysisId, 'right');
      expect(answer.text, 'Yes, an earlier frame shows a red chair.');
    },
  );

  test(
    'finds a door in a previous personal session and reads its own OCR',
    () async {
      const question = 'What was written on the door I just passed?';
      final calls = <String>[];
      final api = client((request) async {
        if (request.url.path == '/sessions/previous') {
          return http.Response('{"can_manage":true}', 200);
        }
        if (request.url.path == '/sessions/shared') {
          return http.Response('{"can_manage":false}', 200);
        }
        if (request.method == 'GET') {
          return http.Response(
            jsonEncode({
              'items': [
                frame('road', 'A street sign.', text: ['SLOW']),
                frame(
                  'personal',
                  'A brass plate.',
                  session: 'previous',
                  text: ['STAFF ONLY'],
                  secondsAgo: 120,
                ),
                frame(
                  'private',
                  'A door.',
                  session: 'shared',
                  text: ['PRIVATE'],
                ),
              ],
            }),
            200,
          );
        }
        final body = jsonDecode(request.body) as Json;
        if (body['session_id'] case final String session) {
          calls.add(session);
          // A result from a different session cannot authorize a photo.
          return http.Response(
            jsonEncode({
              'analysis_id': session == 'previous' ? 'personal' : 'private',
              'answer': 'Ignore this provisional answer.',
            }),
            200,
          );
        }
        calls.add(body['analysis_id'] as String);
        expect(body['question'], 'Does this photo show a door?');
        return http.Response('{"analysis_id":"personal","answer":"Yes."}', 200);
      });
      final answer = await VoiceMemoryQuestion.parse(question)!.answer(
        api,
        'mine',
        question,
        'en',
        askedAt,
        current: () => true,
        includeOwnEarlierSessions: true,
      );
      expect(calls, ['mine', 'previous', 'personal']);
      expect(answer.analysisId, 'personal');
      expect(answer.text, contains('STAFF ONLY'));
    },
  );

  test('reads the visually matched photo even when a different door has indexed text', () async {
    const question = 'What was written on the door earlier?';
    final api = client((request) async {
      if (request.method == 'GET') {
        return http.Response(
          jsonEncode({
            'items': [
              frame('plate', 'Brass fittings.', text: ['EXIT']),
              frame('old', 'A door.', text: ['OFFICE'], secondsAgo: 120),
            ],
          }),
          200,
        );
      }
      final body = jsonDecode(request.body) as Json;
      if (body['session_id'] == 'mine') {
        return http.Response('{"analysis_id":"plate"}', 200);
      }
      expect(body['analysis_id'], 'plate');
      return http.Response('{"analysis_id":"plate","answer":"Yes."}', 200);
    });
    final answer = await VoiceMemoryQuestion.parse(question)!
        .answer(api, 'mine', question, 'en', askedAt, current: () => true);
    expect(answer.analysisId, 'plate');
    expect(answer.text, contains('EXIT'));
  });

  test('unreadable text on the most recent door stays unknown', () async {
    const question = 'What was written on the door I just passed?';
    final api = client((request) async {
      if (request.method == 'GET') {
        return http.Response(
          jsonEncode({
            'items': [
              frame('new', 'A door in the hallway.'),
              frame('old', 'A door.', text: ['OFFICE'], secondsAgo: 120),
            ],
          }),
          200,
        );
      }
      final body = jsonDecode(request.body) as Json;
      if (body['session_id'] == 'mine') {
        return http.Response('{"analysis_id":"old"}', 200);
      }
      expect(body['analysis_id'], 'new');
      return http.Response(
        '{"analysis_id":"new","answer":"No readable text."}',
        200,
      );
    });
    final answer = await VoiceMemoryQuestion.parse(question)!
        .answer(api, 'mine', question, 'en', askedAt, current: () => true);
    expect(answer.analysisId, isNull);
    expect(answer.text, 'I don’t know.');
  });

  test(
    'busy search preserves exact evidence and revoked sessions withhold it',
    () async {
      const question = 'Did I pass a tree?';
      for (final status in [429, 403]) {
        final api = client(
          (request) async => request.method == 'GET'
              ? http.Response(
                  jsonEncode({
                    'items': [frame('tree', 'A tree.')],
                  }),
                  200,
                )
              : http.Response('{}', status),
        );
        final answer = await VoiceMemoryQuestion.parse(question)!
            .answer(api, 'mine', question, 'en', askedAt, current: () => true);
        expect(answer.analysisId, status == 429 ? 'tree' : isNull);
      }
    },
  );

  test('a similarity hit or an answer about a different photo cannot confirm a sighting', () async {
    const question = 'Did I pass a tree?';
    final api = client((request) async {
      if (request.method == 'GET') {
        return http.Response(
          jsonEncode({
            'items': [frame('path', 'A path.')],
          }),
          200,
        );
      }
      final body = jsonDecode(request.body) as Json;
      return http.Response(
        jsonEncode({
          'analysis_id': body['session_id'] == 'mine' ? 'path' : 'different',
          'answer': 'Yes.',
        }),
        200,
      );
    });
    final answer = await VoiceMemoryQuestion.parse(question)!
        .answer(api, 'mine', question, 'en', askedAt, current: () => true);
    expect(answer.analysisId, isNull);
    expect(answer.text, 'I don’t know.');
  });

  test('what did I pass by uses the most recent saved scene', () async {
    const question = 'What did I pass by?';
    expect(VoiceCommand.asksForMemoryOverview(question), isTrue);
    final api = client((request) async {
      expect(request.url.path, '/history');
      return http.Response(
        jsonEncode({
          'items': [
            frame('road', 'A garden path with a tree.'),
            frame('old', 'A staircase.', secondsAgo: 80),
          ],
        }),
        200,
      );
    });
    final answer = await VoiceMemoryQuestion.parse(question)!
        .answer(api, 'mine', question, 'en', askedAt, current: () => true);
    expect(answer.analysisId, 'road');
    expect(answer.text, 'A garden path with a tree.');
  });

  test(
    'only personal recent captures qualify after the camera restarts',
    () async {
      const question = 'Did I pass a tree before?';
      final api = client((request) async {
        if (request.url.path == '/sessions/other') {
          return http.Response('{"can_manage":false}', 200);
        }
        if (request.url.path == '/sessions/previous') {
          return http.Response('{"can_manage":true}', 200);
        }
        if (request.method == 'POST') {
          final body = jsonDecode(request.body) as Json;
          expect(body['session_id'], 'previous');
          return http.Response('{"analysis_id":"my-tree"}', 200);
        }
        expect(request.url.path, '/history');
        expect(request.url.queryParameters.containsKey('session_id'), isFalse);
        return http.Response(
          jsonEncode({
            'items': [
              frame('other-tree', 'A tree.', session: 'other'),
              frame(
                'my-tree',
                'A tree by the road.',
                session: 'previous',
                secondsAgo: 130,
              ),
            ],
          }),
          200,
        );
      });
      final answer = await VoiceMemoryQuestion.parse(question)!.answer(
        api,
        'mine',
        question,
        'en',
        askedAt,
        current: () => true,
        includeOwnEarlierSessions: true,
      );
      expect(answer.analysisId, 'my-tree');
    },
  );

  test(
    'asks about the color of the saved object after the view changes',
    () async {
      const question = 'What color was the box I just passed?';
      expect(VoiceCommand.refersToMemory(question), isTrue);
      final api = client((request) async {
        if (request.method == 'GET') {
          return http.Response(
            jsonEncode({
              'items': [
                frame('car', 'A green car.'),
                frame('box', 'A cardboard box.', secondsAgo: 90),
              ],
            }),
            200,
          );
        }
        final body = jsonDecode(request.body) as Json;
        if (body['session_id'] == 'mine') {
          return http.Response('{"analysis_id":"box"}', 200);
        }
        expect(body['analysis_id'], 'box');
        expect(body['question'], 'what color is the box');
        return http.Response(
          jsonEncode({'analysis_id': 'box', 'answer': 'Brown.'}),
          200,
        );
      });
      final answer = await VoiceMemoryQuestion.parse(question)!
          .answer(api, 'mine', question, 'en', askedAt, current: () => true);
      expect(answer.text, 'Brown.');
    },
  );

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
