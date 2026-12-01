import 'api.dart';
import 'commands.dart';
import 'models.dart';

String _localized(String language, String en, String fr, String ar) =>
    language == 'ar'
    ? ar
    : language == 'fr'
    ? fr
    : en;

Answer unknownMemoryAnswer(String question, String language) => Answer.local(
  question,
  _localized(language, 'I don’t know.', 'Je ne sais pas.', 'لا أعرف.'),
  language,
);

RegExp _phrase(String phrase) {
  final pattern = RegExp.escape(VoiceCommand.normalize(phrase));
  final plural = RegExp(r'[a-z]$').hasMatch(pattern) ? '(?:es|s)?' : '';
  return RegExp(
    '(?:^|[^\\p{L}\\p{N}])$pattern$plural(?=\$|[^\\p{L}\\p{N}])',
    unicode: true,
  );
}

bool _mentions(String evidence, String subject) {
  final pattern = _phrase(subject);
  return evidence.split(RegExp(r'[.!?؟\n]+')).any((part) {
    final text = VoiceCommand.normalize(part);
    if (RegExp(
      r"\b(?:no|not|without|can't|cannot|isn't|aren't|maybe|might|unclear|aucun|aucune|sans|pas)\b|(?:^|\s)(?:لا|لم|بدون)\s",
    ).hasMatch(text)) {
      return false;
    }
    return pattern.hasMatch(text);
  });
}

String _sceneDetails(Analysis frame) {
  final caption = frame.liveDescription;
  final additional = <String, String>{};
  for (final object in frame.items('objects')) {
    final label = (object['label'] as String? ?? '').trim();
    if (label.isEmpty || _mentions(caption, label)) continue;
    final name = frame.language == 'en' ? _englishNoun(label) : label;
    final position = switch (object['position']) {
      'left' => _localized(
        frame.language,
        'on the left',
        'à gauche',
        'على اليسار',
      ),
      'center' => _localized(
        frame.language,
        'in the center',
        'au centre',
        'في الوسط',
      ),
      'right' => _localized(
        frame.language,
        'on the right',
        'à droite',
        'على اليمين',
      ),
      _ => '',
    };
    additional.putIfAbsent(
      VoiceCommand.normalize(label),
      () => position.isEmpty ? name : '$name $position',
    );
  }
  if (additional.isEmpty) return caption;
  final list = additional.values.take(4).join(', ');
  final objects = _localized(
    frame.language,
    'I can also see $list.',
    'Je vois aussi $list.',
    'أرى أيضًا $list.',
  );
  return '${_sceneOpening(caption, frame.language)} $objects';
}

String _sentence(String text) =>
    RegExp(r'[.!?؟]$').hasMatch(text) ? text : '$text.';

String _sceneOpening(String caption, String language) {
  final label = caption.replaceFirst(RegExp(r'[.!?؟]+$'), '');
  if (language != 'en' ||
      !RegExp(r'^[a-z]+$', caseSensitive: false).hasMatch(label)) {
    return _sentence(caption);
  }
  return 'I can see ${_englishNoun(label.toLowerCase())}.';
}

String _englishNoun(String label) {
  if (RegExp(r'^(?:a|an|the|some)\s|^(?:people|furniture)$').hasMatch(label) ||
      (label.endsWith('s') && !RegExp(r'(?:ss|bus)$').hasMatch(label))) {
    return label;
  }
  final article = 'aeiou'.contains(label[0].toLowerCase()) ? 'an' : 'a';
  return '$article $label';
}

bool _hasSceneDetail(String text) {
  final normalized = VoiceCommand.normalize(text);
  final words = normalized.replaceFirst(
    RegExp(
      r'^(?:i (?:can make out|can see|see)|there is|there are|je (?:vois|distingue)|il y a|أرى)\s+',
    ),
    '',
  );
  return words
              .split(RegExp(r'\s+'))
              .where(
                (word) => !const {
                  'a',
                  'an',
                  'the',
                  'un',
                  'une',
                  'le',
                  'la',
                }.contains(word),
              )
              .length >=
          3 &&
      !RegExp(
        r"^(?:i (?:do not|don't|cannot|can't|am not)|i'm not|unable|je ne|لا |لست )",
      ).hasMatch(normalized);
}

Future<Answer> answerLiveOverview(
  WorldApi api,
  Analysis frame,
  String question,
  String language,
) async {
  final details = _sceneDetails(frame);
  if (frame.language == language && _hasSceneDetail(details)) {
    return Answer.fromCapture(frame, question, reply: _sentence(details));
  }

  final request = _localized(
    language,
    'Describe the main objects, their visible features and positions. Use one or two short sentences.',
    'Décris les objets principaux, leur apparence et leur position. Utilise une ou deux phrases courtes.',
    'صف الأشياء الرئيسية الظاهرة وملامحها ومواقعها في جملة أو جملتين قصيرتين.',
  );
  try {
    final answer = await api
        .ask(frame.id, request, language: language)
        .timeout(const Duration(seconds: 8));
    final description = Analysis({
      'result': {'description': answer.text, 'language': language},
    }).liveDescription;
    if (answer.analysisId == frame.id && _hasSceneDetail(description)) {
      return Answer.fromCapture(
        frame,
        question,
        reply: description,
        language: language,
      );
    }
  } on Exception {
    // The saved analysis is usable even if the provider is busy or offline.
  }

  final label = frame.liveDescription.replaceFirst(RegExp(r'[.!?؟]+$'), '');
  final fallback = _localized(
    language,
    'I can’t make out more detail.',
    'Je ne distingue pas plus de détails.',
    'لا أستطيع تمييز تفاصيل إضافية.',
  );
  final reply =
      frame.language != language ||
          !_mentions(label, label) ||
          label.split(RegExp(r'\s+')).length > 3
      ? fallback
      : '${_sceneOpening(label, language)} $fallback';
  return Answer.fromCapture(frame, question, reply: reply, language: language);
}

class VoiceMemoryQuestion {
  const VoiceMemoryQuestion(this.subject, {required this.reading});

  final String subject;
  final bool reading;

  static VoiceMemoryQuestion? parse(String question) {
    final text = VoiceCommand.memoryQuestionText(question);
    final reading = RegExp(
      r'^(?:(?:what|which words?|what text) (?:was|were) (?:written|printed)(?: (?:on|in|over|above) (.+))?|'
      r'what did (.+) (?:say|read)|(?:qu.est-ce qui|qu.etait-il|que) (?:etait )?ecrit(?: (?:sur|dans) (.+))?|'
      r'(?:شو|ماذا|ما) كان مكتوب(?: (?:على|علي|عال|ع) (.+))?)$',
    ).firstMatch(text);
    if (reading != null) {
      return VoiceMemoryQuestion(
        _subject(reading.groups([1, 2, 3, 4]).nonNulls.firstOrNull),
        reading: true,
      );
    }
    final sighting = RegExp(
      r'^(?:did i (?:see|pass(?:ed)?(?: by| past)?|walk(?:ed)? (?:by|past))|'
      r'(?:ai-je|est-ce que j.ai) (?:vu|passe(?: devant)?)|هل (?:رايت|مررت(?: بجانب)?)) (.+)$',
    ).firstMatch(text);
    return sighting == null
        ? null
        : VoiceMemoryQuestion(_subject(sighting[1]), reading: false);
  }

  static String _subject(String? value) {
    final subject = (value ?? '').replaceFirst(
      RegExp(
        r"^(?:the|an?|my|this|that|some|le|la|les|un|une|des|du)\s+|^l'|^ال",
      ),
      '',
    );
    return const {
          'it',
          'there',
          'that',
          'this',
          'you',
          'ceci',
          'cela',
          'هذا',
          'ذلك',
        }.contains(subject)
        ? ''
        : subject.trim();
  }

  bool _shows(Analysis frame) {
    final caption = frame.isSceneCapture ? frame.liveDescription : '';
    if (_mentions(caption, subject)) return true;
    final color = RegExp(
      r'^(red|blue|green|yellow|orange|purple|pink|white|black|brown|gray|grey|silver) (.+)$',
    ).firstMatch(subject);
    if (color != null) {
      final property = color[1]!;
      final object = color[2]!;
      if (_mentions(caption, '$object is $property') ||
          _mentions(caption, '$object with $property upholstery')) {
        return true;
      }
    }
    if (frame.items('objects').any((object) {
      final label = object['label'] as String? ?? '';
      return label.isNotEmpty &&
          (_mentions(label, subject) ||
              _mentions('$label ${object['detail'] ?? ''}', subject));
    })) {
      return true;
    }
    return frame.findings.any(
      (item) => _mentions(
        '${item['label'] ?? ''} ${item['evidence'] ?? ''}',
        subject,
      ),
    );
  }

  String? _read(Analysis frame) {
    final ocr = frame.items('ocr_evidence');
    final lines =
        (ocr.isEmpty
                ? frame.texts('readable_text')
                : ocr
                      .where((region) => (region['score'] as num? ?? 0) >= .8)
                      .map((region) => region['text'])
                      .whereType<String>())
            .map((line) => line.trim())
            .where((line) => line.isNotEmpty)
            .toSet();
    if (lines.length == 1) return lines.single;
    // A scene can include other signs. Only choose among multiple lines when
    // the saved caption explicitly attaches the OCR wording to the subject.
    final tied = lines.where(
      (line) => frame.liveDescription
          .split(RegExp(r'[.!?؟\n]'))
          .any(
            (part) =>
                _mentions(part, subject) &&
                RegExp(
                  r'\b(?:says?|reads?|written|printed|indique|dit|ecrit)\b|مكتوب',
                ).hasMatch(VoiceCommand.normalize(part)) &&
                _mentions(part, line),
          ),
    );
    return tied.length == 1 ? tied.single : null;
  }

  Future<Answer> answer(
    WorldApi api,
    String session,
    String question,
    String language,
    DateTime askedAt, {
    required bool Function() current,
  }) async {
    final unknown = unknownMemoryAnswer(question, language);
    if (subject.isEmpty) return unknown;
    Analysis? source;
    String? readingText;
    for (var offset = 0; offset < 5000 && current(); offset += 100) {
      final frames = await api.recentMemoryPage(session, offset);
      if (!current()) return unknown;
      for (final frame in frames) {
        if (frame.json['session_id'] != session ||
            frame.status != 'completed' ||
            frame.isDemo ||
            frame.result['live_question'] == true ||
            !frame.availableAt(DateTime.now()) ||
            !frame.capturedAt.isBefore(askedAt) ||
            !_shows(frame)) {
          continue;
        }
        if (!reading) {
          final reply = _localized(
            language,
            'Yes, an earlier frame shows ${_englishNoun(subject)}.',
            'Oui, je vois $subject dans une image précédente.',
            'نعم، أرى $subject في صورة سابقة.',
          );
          return Answer.fromCapture(
            frame,
            question,
            reply: reply,
            language: language,
          );
        }
        final line = _read(frame);
        if (line == null) continue;
        if (readingText != null &&
            readingText.toLowerCase() != line.toLowerCase()) {
          return unknown;
        }
        if (source == null || frame.capturedAt.isAfter(source.capturedAt)) {
          source = frame;
          readingText = line;
        }
      }
      if (frames.length < 100) break;
    }
    if (source == null ||
        readingText == null ||
        !source.availableAt(DateTime.now())) {
      return unknown;
    }
    final reply = _localized(
      language,
      'I could read “$readingText” in the earlier frame with the $subject.',
      'J’ai pu lire « $readingText » dans l’image précédente avec $subject.',
      'استطعت قراءة «$readingText» في الصورة السابقة التي يظهر فيها $subject.',
    );
    return Answer.fromCapture(
      source,
      question,
      reply: reply,
      language: language,
    );
  }
}
