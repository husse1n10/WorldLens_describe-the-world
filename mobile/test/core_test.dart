import 'dart:convert';

import 'package:ai_describes_world/api.dart';
import 'package:ai_describes_world/models.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  test(
    'capture gate rejects overlap and ignores previous connection results',
    () {
      final gate = CaptureGate();
      final old = gate.begin()!;
      expect(gate.begin(), isNull);
      gate.reset();
      final current = gate.begin()!;
      expect(gate.isCurrent(old), isFalse);
      gate.finish(old);
      expect(gate.busy, isTrue);
      gate.finish(current);
      expect(gate.busy, isFalse);
    },
  );
  test('image authentication stays in headers, never the URL', () async {
    final api = WorldApi(
      const AppSettings(
        baseUrl: 'https://backend.example',
        token: 'private-token',
      ),
      client: MockClient((request) async {
        expect(request.url.query, isEmpty);
        expect(request.headers['Authorization'], 'Bearer private-token');
        return http.Response.bytes([1, 2, 3], 200);
      }),
    );
    expect(await api.image('capture-id'), [1, 2, 3]);
    api.close();
  });
  test('server failures remain failures, not empty detections', () async {
    final api = WorldApi(
      const AppSettings(baseUrl: 'https://backend.example'),
      client: MockClient(
        (request) async => http.Response(
          jsonEncode({'detail': 'Invalid app access token.'}),
          401,
        ),
      ),
    );
    await expectLater(
      api.status(),
      throwsA(
        isA<ApiException>().having(
          (e) => e.message,
          'message',
          contains('token'),
        ),
      ),
    );
    api.close();
  });
  test('history search encodes user input as one query value', () async {
    final api = WorldApi(
      const AppSettings(baseUrl: 'https://backend.example'),
      client: MockClient((request) async {
        expect(request.url.queryParameters['q'], 'door & sign?');
        return http.Response('{"items":[]}', 200);
      }),
    );
    expect(await api.history('door & sign?'), isEmpty);
    api.close();
  });
}
