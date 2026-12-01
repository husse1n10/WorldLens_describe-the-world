import 'dart:typed_data';

import 'reading_text.dart';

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
      audio = result['audio_wav'] as String?,
      expiresAt = DateTime.parse(result['expires_at'] as String);

  final String text, language;
  final String? provider, audio;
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
  bool get isSceneCapture =>
      status == 'completed' &&
      !isDemo &&
      description.trim().isNotEmpty &&
      (scanOptions['mode'] == null || scanOptions['mode'] == 'describe') &&
      result['live_question'] != true;

  bool availableAt(DateTime now) {
    final expiry = DateTime.tryParse(json['expires_at']?.toString() ?? '');
    return !capturedAt.isAfter(now) && (expiry == null || expiry.isAfter(now));
  }

  String get liveDescription {
    final caption = description.trim().replaceFirst(
      RegExp(
        r'^(?:possible observation|observation possible|ملاحظة محتملة)\s*:\s*',
        caseSensitive: false,
      ),
      '',
    );
    if (caption.isEmpty) {
      return switch (language) {
        'fr' => 'Je ne distingue pas bien ce qui est devant la caméra.',
        'ar' => 'لست متأكدًا مما يظهر أمام الكاميرا.',
        _ => 'I’m not sure what’s in view.',
      };
    }
    final objects = RegExp(
      r'^(Possible objects are visible|Des objets possibles sont visibles)\s*:\s*(.+)$',
      caseSensitive: false,
    ).firstMatch(caption);
    if (objects == null) return caption;
    final list = objects[2]!.replaceAll(RegExp(r'\s*;\s*'), ', ');
    return language == 'fr' ? 'Je distingue $list' : 'I can make out $list';
  }

  String get spokenDescription {
    final parts = <String>[];
    final seen = <String>{};
    String localized(String en, String fr, String ar) =>
        language == 'ar' ? ar : language == 'fr' ? fr : en;

    void add(String? value) {
      final text = value?.trim();
      if (text == null || text.isEmpty) return;
      final key = text.toLowerCase().replaceFirst(RegExp(r'[.!?؟]+$'), '');
      if (seen.add(key)) {
        parts.add(RegExp(r'[.!?؟]$').hasMatch(text) ? text : '$text.');
      }
    }

    add(description);
    add(findResult['message'] as String?);
    for (final object in items('objects')) {
      final label = (object['label'] as String?)?.trim();
      if (label == null || label.isEmpty) continue;
      final position = switch (object['position']) {
        'left' => localized('on the left', 'à gauche', 'على اليسار'),
        'center' => localized('in the center', 'au centre', 'في الوسط'),
        'right' => localized('on the right', 'à droite', 'على اليمين'),
        _ => '',
      };
      final location = position.isEmpty ? label : '$label $position';
      if (!description.toLowerCase().contains(location.toLowerCase())) {
        add(localized('Possible object, $location', 'Objet possible, $location', 'جسم محتمل، $location'));
      }
      add(object['detail'] as String?);
    }
    for (final finding in findings) {
      final message = finding['message'] as String? ?? '';
      final detail = (finding['detail'] as String? ?? '').trim();
      add(message);
      if (detail.isNotEmpty && !message.contains(detail)) add(detail);
      add(finding['evidence'] as String?);
    }
    final readings = {
      ...texts('readable_text'),
      ...items('signs').map((sign) => sign['text']).whereType<String>(),
    }.map((text) => text.trim()).where((text) => text.isNotEmpty).toSet();
    if (readings.isNotEmpty) {
      add(localized('Here’s what I could read. Some words may be wrong.', 'Voici ce que j’ai pu lire. Certains mots peuvent être incorrects.', 'هذا ما استطعت قراءته. بعض الكلمات قد تكون غير صحيحة.'));
      for (final text in readings) {
        add(text);
      }
    }
    for (final sign in items('signs')) {
      final meaning = (sign['meaning'] as String?)?.trim();
      if (meaning == null || meaning.isEmpty) continue;
      add(sign['uncertain'] == true
          ? localized('Possible sign meaning, $meaning', 'Sens possible du panneau, $meaning', 'المعنى المحتمل للافتة، $meaning')
          : meaning);
    }
    for (final alert in items('alerts')) {
      add(alert['message'] as String?);
    }
    for (final limitation in texts('limitations')) {
      add(limitation);
    }
    for (final guidance in (quality['guidance'] as List? ?? []).whereType<String>()) {
      add(guidance);
    }
    return parts.join('\n');
  }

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
      'description': 'Example only: a hallway with a door in the center and a chair on the left. A sign on the door reads “Staff only”.',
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
          'message': 'Example only: the door appears closed, in the center. Handle on the right.',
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
          'message': 'Example alert: restriction sign visible. Crossing cannot be determined from one image.',
        },
      ],
      'limitations': [
        'Synthetic example. It does not describe your surroundings.',
      ],
    },
  });
}

typedef VoiceTranscript = ({String text, String language});

class Answer {
  Answer(this.json, {this.isCaptureRead = false});

  factory Answer.fromCapture(
    Analysis capture,
    String question, {
    bool brief = false,
    String? reply,
    String? language,
  }) => Answer({
    'id': 'capture:${capture.id}',
    'analysis_id': capture.id,
    'question': question,
    'answer': reply ?? (brief ? capture.liveDescription : capture.spokenDescription),
    'language': language ?? capture.language,
    'captured_at': capture.json['captured_at'],
    'expires_at': capture.json['expires_at'] ??
        DateTime.now().add(const Duration(minutes: 1)).toIso8601String(),
  }, isCaptureRead: true);

  factory Answer.local(String question, String reply, String language) => Answer({
    'id': 'unavailable',
    'question': question,
    'answer': reply,
    'language': language,
    'expires_at': DateTime.now().add(const Duration(minutes: 1)).toIso8601String(),
  }, isCaptureRead: true);

  final Json json;
  final bool isCaptureRead;
  String get id => json['id'] as String;
  String get text => plainReadingNotice(json['answer'] as String);
  String get question => json['question'] as String;
  String? get language => json['language'] as String?;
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
