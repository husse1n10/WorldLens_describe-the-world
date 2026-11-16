import 'dart:typed_data';

typedef Json = Map<String, dynamic>;

const worldLensUrl = 'https://worldlens-demo.francecentral.cloudapp.azure.com';

class AppSettings {
  const AppSettings({
    this.demo = true,
    this.baseUrl = '',
    this.token = '',
    this.intervalSeconds = 60,
    this.autoSpeak = true,
    this.language = 'en',
    this.briefSpeech = true,
    this.vibrate = false,
    this.alertCooldownSeconds = 120,
    this.trafficSignals = false,
  });
  final bool demo;
  final String baseUrl;
  final String token;
  final int intervalSeconds;
  final bool autoSpeak;
  final String language;
  final bool briefSpeech, vibrate, trafficSignals;
  final int alertCooldownSeconds;

  AppSettings copyWith({
    bool? demo,
    String? baseUrl,
    String? token,
    String? language,
    bool? autoSpeak,
  }) => AppSettings(
    demo: demo ?? this.demo,
    baseUrl: baseUrl ?? this.baseUrl,
    token: token ?? this.token,
    intervalSeconds: intervalSeconds,
    autoSpeak: autoSpeak ?? this.autoSpeak,
    language: language ?? this.language,
    briefSpeech: briefSpeech,
    vibrate: vibrate,
    alertCooldownSeconds: alertCooldownSeconds,
    trafficSignals: trafficSignals,
  );
}

class SignReading {
  SignReading(Json result, this.language)
    : text = result['text'] as String,
      provider = result['read_provider'] as String?,
      expiresAt = DateTime.parse(result['expires_at'] as String);

  final String text, language;
  final String? provider;
  final DateTime expiresAt;
}

enum ScanMode { describe, read, find }

class ScanRequest {
  const ScanRequest({this.mode = ScanMode.describe, this.target = ''});
  final ScanMode mode;
  final String target;
}

class Analysis {
  Analysis(this.json, {this.image});
  final Json json;
  Uint8List? image;
  String get id => json['id'] as String;
  String get status => json['status'] as String;
  bool get isDemo => json['mode'] == 'demo';
  bool get isExample => id == 'demo-example';
  bool get saved => json['saved'] == true;
  DateTime get capturedAt =>
      DateTime.parse(json['captured_at'] as String).toLocal();
  Json get result => json['result'] as Json? ?? {};
  String get description => result['description'] as String? ?? '';
  List<Json> items(String name) => (result[name] as List? ?? []).cast<Json>();
  List<String> texts(String name) =>
      (result[name] as List? ?? []).cast<String>();
  String get language => result['language'] as String? ?? 'en';
  List<Json> get findings => items('findings');
  Json get quality => result['image_quality'] as Json? ?? {};
  Json get findResult => result['find_result'] as Json? ?? {};
  Json get scanOptions => result['scan_options'] as Json? ?? {};
  bool isStaleAt(DateTime now) =>
      !isExample && now.difference(capturedAt).inSeconds >= 60;
  static Analysis example() => Analysis({
    'id': 'demo-example',
    'status': 'completed',
    'mode': 'demo',
    'saved': false,
    'model': 'Illustrated example · no model',
    'captured_at': DateTime.now().toUtc().toIso8601String(),
    'result': {
      'language': 'en',
      'schema_version': 3,
      'scan_options': {
        'mode': 'describe',
        'target': '',
        'language': 'en',
        'traffic_signals': false,
      },
      'description':
          'Example only: a hallway with a door in the center and a chair on the left. A sign on the door reads “Staff only”.',
      'objects': [
        {
          'label': 'Door',
          'position': 'center',
          'detail': 'Illustrated example',
        },
        {'label': 'Chair', 'position': 'left', 'detail': 'Illustrated example'},
      ],
      'readable_text': ['Staff only'],
      'findings': [
        {
          'category': 'door',
          'label': 'Door',
          'position': 'center',
          'state': 'closed',
          'handle_position': 'right',
          'signal_type': 'unknown',
          'uncertain': false,
          'priority': 'information',
          'detail': 'Synthetic example of a closed door.',
          'evidence': 'A rectangular door panel is shown in the illustration.',
          'message':
              'Example only: the door appears closed, in the center. Handle on the right.',
          'fingerprint': 'aaaaaaaaaaaaaaaaaaaa',
        },
        {
          'category': 'obstacle',
          'label': 'Chair',
          'position': 'left',
          'state': 'unknown',
          'handle_position': 'unknown',
          'signal_type': 'unknown',
          'uncertain': true,
          'priority': 'caution',
          'detail': 'Its position in a walking path cannot be established.',
          'evidence': 'A chair icon is shown on the left.',
          'message': 'Example only: a chair is visible on the left.',
          'fingerprint': 'bbbbbbbbbbbbbbbbbbbb',
        },
      ],
      'image_quality': {'issues': [], 'guidance': []},
      'find_result': {
        'status': 'not_requested',
        'target': '',
        'message': '',
        'detail': '',
        'positions': [],
      },
      'signs': [
        {
          'text': 'Staff only',
          'meaning': 'Entry is restricted to staff.',
          'restriction': true,
          'uncertain': false,
        },
      ],
      'alerts': [
        {
          'message':
              'Example alert: restriction sign visible. Crossing cannot be determined from one image.',
        },
      ],
      'limitations': [
        'Synthetic example. It does not describe your surroundings.',
      ],
    },
  });
}

class Answer {
  Answer(this.json);
  final Json json;
  String get id => json['id'] as String;
  String get text => json['answer'] as String;
  String get question => json['question'] as String;
  String? get analysisId => json['analysis_id'] as String?;
  DateTime? get capturedAt => json['captured_at'] == null
      ? null
      : DateTime.parse(json['captured_at'] as String).toLocal();
}

class CaptureGate {
  bool busy = false;
  int _generation = 0;
  int? begin() {
    if (busy) return null;
    busy = true;
    return _generation;
  }

  bool isCurrent(int ticket) => ticket == _generation;
  void finish(int ticket) {
    if (isCurrent(ticket)) busy = false;
  }

  void reset() {
    _generation++;
    busy = false;
  }
}
