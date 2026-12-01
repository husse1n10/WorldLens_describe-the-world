import 'dart:async';
import 'dart:typed_data';

import 'package:ai_describes_world/api.dart';
import 'package:ai_describes_world/models.dart';
import 'package:ai_describes_world/store.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

Analysis capture(String id) => Analysis({
  'id': id,
  'status': 'completed',
  'mode': 'remote',
  'saved': false,
  'captured_at': DateTime.now().toUtc().toIso8601String(),
  'result': {
    'description': 'Capture $id',
    'objects': [],
    'signs': [],
    'readable_text': [],
    'limitations': [],
  },
}, image: Uint8List.fromList([1, 2, 3]));

class FakeApi extends WorldApi {
  FakeApi() : super(const AppSettings(baseUrl: 'https://example.invalid'));
  final searches = <String, Completer<List<Analysis>>>{};
  Completer<Answer>? pendingAnswer;
  Completer<Analysis>? pendingSave, pendingUpload;
  int uploads = 0, saves = 0;
  Object? uploadError;
  @override
  Future<Json> status() async => {'mode': 'remote', 'schema_version': 4};
  @override
  Future<String> session() async => 'session';
  @override
  Future<Json> consent(String id, bool allow, bool cloud, {bool shareWithAdmin = false, String version = '2026-10-v1'}) async => {
    'consent': 'allowed',
  };
  @override
  Future<Json> revokeSession(String id) async => {'files_pending_cleanup': 0};
  @override
  Future<Json> stopSession(String id) async => {'stopped': true};
  @override
  Future<Json> sessionInfo(String id) async => {
    'consent': 'allowed',
    'streaming': false,
  };
  @override
  Future<List<Analysis>> recent(String sessionId) async => [];

  @override
  Future<List<Analysis>> history(String q) =>
      (searches[q] ??= Completer()).future;
  @override
  Future<Answer> ask(String id, String q, {String? language}) =>
      (pendingAnswer = Completer()).future;
  @override
  Future<Answer> askMemory(String sessionId, String question, {String? language, int recentSeconds = 300}) =>
      (pendingAnswer = Completer()).future;
  @override
  Future<Analysis> save(String id, bool saved) {
    saves++;
    return (pendingSave ??= Completer()).future;
  }

  @override
  Future<Analysis> upload(
    Uint8List bytes, {
    required String sessionId,
    required String requestId,
    required int sequence,
    required DateTime capturedAt,
    ScanRequest scan = const ScanRequest(),
  }) async {
    uploads++;
    if (uploadError != null) throw uploadError!;
    return (pendingUpload ??= Completer()).future;
  }

  @override
  Future<Uint8List> image(String id) async => Uint8List.fromList([4, 5, 6]);
}

Future<AppStore> connected(FakeApi api) async {
  final s = AppStore(apiFactory: (_) => api);
  s.settings = const AppSettings(
    demo: false,
    baseUrl: 'https://example.invalid',
    token: 'test-token',
  );
  await s.connect();
  if (s.connected) await s.grantSession();
  return s;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() {
    SharedPreferences.setMockInitialValues({});
    FlutterSecureStorage.setMockInitialValues({});
  });
  test('newest history query wins out of order', () async {
    final a = FakeApi();
    final s = await connected(a);
    final old = s.loadHistory('old'), recent = s.loadHistory('new');
    a.searches['new']!.complete([capture('new')]);
    await recent;
    a.searches['old']!.complete([capture('old')]);
    await old;
    expect(s.history.single.id, 'new');
    expect(s.historyLoading, false);
    s.dispose();
  });
  test('changing backend discards old history', () async {
    final a = FakeApi();
    final s = await connected(a);
    final old = s.loadHistory();
    await s.configure(const AppSettings(demo: true));
    a.searches['']!.complete([capture('old-private')]);
    await old;
    expect(s.history, isEmpty);
    expect(s.historyLoading, false);
    expect(s.connected, false);
    s.dispose();
  });
  test('late answer cannot attach to another image', () async {
    final a = FakeApi();
    final s = await connected(a);
    await s.select(capture('one'));
    final pending = s.ask('What?');
    await s.select(capture('two'));
    a.pendingAnswer!.complete(
      Answer({
        'id': 'q',
        'analysis_id': 'one',
        'question': 'What?',
        'answer': 'Old answer',
      }),
    );
    await pending;
    expect(s.selected!.id, 'two');
    expect(s.answer, isNull);
    expect(s.asking, false);
    s.dispose();
  });
  test('overlapping captures send only one image', () async {
    final a = FakeApi();
    final s = await connected(a);
    final image = Completer<Uint8List>();
    final first = s.analyze(() => image.future);
    await s.analyze(() async => throw StateError('double capture'));
    image.complete(Uint8List.fromList([1]));
    await Future<void>.delayed(Duration.zero);
    expect(a.uploads, 1);
    a.pendingUpload!.complete(capture('new'));
    await first;
    expect(s.busy, false);
    expect(s.latest!.id, 'new');
    expect(s.latest!.image, [4, 5, 6]);
    s.dispose();
  });
  test('failed analysis retains previous success', () async {
    final a = FakeApi()..uploadError = ApiException('Queue is full.');
    final s = await connected(a);
    s.latest = capture('previous');
    await s.analyze(() async => Uint8List.fromList([1]));
    expect(s.latest!.id, 'previous');
    expect(s.error, 'Queue is full.');
    expect(s.busy, false);
    s.dispose();
  });
  test('demo never uploads camera', () async {
    final a = FakeApi();
    final s = AppStore(apiFactory: (_) => a);
    await s.analyze(() async => throw StateError('must not capture'));
    expect(a.uploads, 0);
    expect(s.error, contains('Demo mode'));
    s.dispose();
  });
  test('repeated save produces one mutation', () async {
    final a = FakeApi();
    final s = await connected(a);
    final item = capture('one');
    final first = s.toggleSaved(item);
    await s.toggleSaved(item);
    expect(a.saves, 1);
    a.pendingSave!.complete(capture('one'));
    await Future<void>.delayed(Duration.zero);
    a.searches['']!.complete([]);
    await first;
    s.dispose();
  });
  test('disposed store ignores late error', () async {
    final a = FakeApi();
    final s = await connected(a);
    final pending = s.loadHistory();
    s.dispose();
    a.searches['']!.completeError(ApiException('Late failure'));
    await pending;
    expect(s.error, isNull);
  });
  test('connecting alone never grants camera permission', () async {
    final api = FakeApi();
    final store = AppStore(apiFactory: (_) => api);
    store.settings = const AppSettings(
      demo: false,
      baseUrl: 'https://example.invalid',
      token: 'test',
    );
    await store.connect();
    expect(store.consented, false);
    await store.analyze(() async => throw StateError('Camera must stay off'));
    expect(api.uploads, 0);
    store.dispose();
  });
  test('revocation clears memory and discards an unfinished answer', () async {
    final api = FakeApi();
    final store = await connected(api);
    await store.select(capture('private'));
    store.latest = store.selected;
    final request = store.ask('What is here?');
    await store.revokeSession();
    api.pendingAnswer!.complete(
      Answer({
        'id': 'late',
        'analysis_id': 'private',
        'answer': 'private',
        'question': 'What?',
      }),
    );
    await request;
    expect(store.consented, false);
    expect(store.latest, isNull);
    expect(store.selected, isNull);
    expect(store.answer, isNull);
    store.dispose();
  });
  test('question without a selected frame searches session memory', () async {
    final api = FakeApi();
    final store = await connected(api);
    final request = store.ask('What did the sign say?');
    api.pendingAnswer!.complete(
      Answer({
        'id': 'unavailable',
        'analysis_id': null,
        'answer': 'Not sure',
        'question': 'What?',
      }),
    );
    await request;
    expect(store.answer!.text, 'Not sure');
    store.dispose();
  });
}
