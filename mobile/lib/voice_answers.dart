import 'dart:async';

import 'package:http/http.dart' show ClientException;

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
  const VoiceMemoryQuestion(
    this.subject, {
    required this.reading,
    this.detail = false,
    this.hasDetailSubject = false,
  });

  final String subject;
  final bool reading;
  final bool detail;
  final bool hasDetailSubject;
  static final _uncertainSighting = RegExp(
    r"\b(?:no|not|without|absent|maybe|might|could|cannot|uncertain|unsure|unclear|unknown|unable|possible|possibly|\w+n't|non|pas|aucun|aucune|sans)\b|لست|لا |لم ",
  );

  static VoiceMemoryQuestion? parse(String question) {
    final text = VoiceCommand.memoryQuestionText(question);
    final reading = RegExp(
      r'^(?:(?:what|which words?|what text) (?:was|were|is) (?:written|printed)(?: (?:on|in|over|above) (.+))?|'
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
      r'^(?:did (?:i|we|you) (?:just )?(?:see|pass(?:ed)?(?: by| past)?|walk(?:ed)? (?:by|past))|'
      r'have (?:i|we|you) (?:seen|passed(?: by)?)|was there|were there|'
      r'(?:ai-je|est-ce que j.ai) (?:vu|passe(?: devant)?)|هل (?:رايت|مررت(?: بجانب)?)) (.+)$',
    ).firstMatch(text);
    if (sighting != null) {
      return VoiceMemoryQuestion(_subject(sighting[1]), reading: false);
    }
    if (!VoiceCommand.refersToMemory(question) &&
        !VoiceCommand.asksForMemoryOverview(question)) {
      return null;
    }
    final attribute = RegExp(
      r'^(?:what colou?r (?:was|were|is)|where (?:was|were)|describe|what did) (.+?)(?: look like)?$',
    ).firstMatch(text);
    return VoiceMemoryQuestion(
      _subject(attribute?[1] ?? text),
      reading: false,
      detail: true,
      hasDetailSubject: attribute != null,
    );
  }

  static String _subject(String? value) {
    final subject = VoiceCommand.memoryQuestionText(value ?? '').replaceFirst(
      RegExp(
        r"^(?:the|an?|any|my|this|that|some|le|la|les|un|une|des|du)\s+|^l'|^ال",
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
        : subject.trim().replaceFirst(
            RegExp(r'^(?:last|previous|latest)\s+'),
            '',
          );
  }

  bool _shows(Analysis frame) {
    // A label printed on a sign isn't a sighting of the object it names.
    final caption = frame.liveDescription
        .replaceAll(
          RegExp(
            r'''[“"][^”"]*[”"]|\b(?:reads?|says?|labelled|labeled)\s+[^.!?]+''',
            caseSensitive: false,
          ),
          '',
        )
        .split(RegExp(r'[.!?؟\n]+'))
        .where(
          (part) => !_uncertainSighting.hasMatch(VoiceCommand.normalize(part)),
        )
        .join('. ');
    final useCaption =
        frame.scanOptions['mode'] != 'find' ||
        frame.findResult['status'] == 'found';
    if (useCaption && _mentions(caption, subject)) return true;
    final color = RegExp(
      r'^(red|blue|green|yellow|orange|purple|pink|white|black|brown|gray|grey|silver) (.+)$',
    ).firstMatch(subject);
    if (useCaption && color != null) {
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
              _mentions('$label ${object['detail'] ?? ''}', subject) ||
              (color != null &&
                  _mentions(label, color[2]!) &&
                  VoiceCommand.normalize(object['detail']?.toString() ?? '') ==
                      color[1]));
    })) {
      return true;
    }
    if (frame.findResult['status'] == 'found' &&
        _mentions(frame.findResult['target']?.toString() ?? '', subject)) {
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
                ? [
                    ...frame.texts('readable_text'),
                    ...frame
                        .items('signs')
                        .map((item) => item['text'])
                        .whereType<String>(),
                  ]
                : ocr
                      .where((region) => (region['score'] as num? ?? 0) >= .8)
                      .map((region) => region['text'])
                      .whereType<String>())
            .map((line) => line.trim())
            .where((line) => line.isNotEmpty)
            .toSet();
    if (lines.isEmpty && ocr.isEmpty) {
      final marker = RegExp(
        r'''\b(?:reads?|says?|reading|saying|marked|labelled|labeled)\s*[: ,]*[“"]([^”"\n]+)[”"]''',
        caseSensitive: false,
      );
      for (final part in frame.description.split(RegExp(r'[.!?\n]'))) {
        final quote = marker.firstMatch(part);
        if (quote == null) continue;
        final context = part.substring(0, quote.start);
        if (subject.isEmpty || _mentions(context, subject)) {
          lines.add(quote[1]!.trim());
        }
      }
    }
    if (subject.isEmpty) return lines.isEmpty ? null : lines.join(' / ');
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
    if (tied.length == 1) return tied.single;
    // Avoid attributing the text on a nearby box or screen to a door.
    return lines.length == 1 && !_hasCompetingSurface(frame)
        ? lines.single
        : null;
  }

  bool _hasCompetingSurface(Analysis frame) =>
      RegExp(
        r'\b(?:doors?|boxes|box|screens?|laptops?|phones?|posters?|bottles?)\b',
      ).allMatches(VoiceCommand.normalize(frame.description)).any((match) {
        final surface = match[0]!;
        return !_mentions(surface, subject) && !_mentions(subject, surface);
      });

  // Prefer the same evidence the user sees when opening a Memory photo.
  int _relevance(Analysis frame) {
    if (subject.isEmpty) return _read(frame) != null ? 3 : 0;
    if (_shows(frame)) return 3;
    if (reading &&
        const {
          'sign',
          'label',
          'notice',
          'panneau',
          'لافتة',
        }.contains(subject) &&
        frame.items('signs').isNotEmpty) {
      return 3;
    }
    final terms = VoiceCommand.normalize(subject)
        .split(RegExp(r'[^\p{L}\p{N}]+', unicode: true))
        .where(
          (word) =>
              word.length > 1 &&
              !const {
                'what',
                'which',
                'where',
                'were',
                'was',
                'the',
                'there',
                'did',
                'see',
                'just',
                'with',
                'near',
                'beside',
                'next',
                'to',
                'on',
                'in',
                'of',
                'me',
                'my',
                'look',
                'like',
                'behind',
                'front',
                'and',
                'how',
                'many',
                'before',
                'red',
                'blue',
                'green',
                'black',
                'white',
                'yellow',
                'brown',
                'orange',
              }.contains(word),
        )
        .toSet();
    final evidence = [
      frame.description,
      ...frame.items('objects').map((o) => o['label'] ?? ''),
    ].join(' ');
    return terms.any((word) => _mentions(evidence, word)) ? 1 : 0;
  }

  static Future<Map<String, Analysis>> _loadFrames(
    WorldApi api,
    String session,
    DateTime askedAt,
    bool Function() current,
    bool includeOwnEarlierSessions,
  ) async {
    final ownership = {session: true};
    final frames = <String, Analysis>{};
    for (var offset = 0; current() && offset < 5000; offset += 100) {
      final page = await api.recentMemoryPage(
        includeOwnEarlierSessions ? null : session,
        offset,
      );
      for (final frame in page) {
        final ownerSession = frame.json['session_id'];
        if (!current()) return {};
        if (ownerSession is! String ||
            frame.status != 'completed' ||
            frame.isDemo ||
            frame.capturedAt.isAfter(askedAt) ||
            !frame.availableAt(DateTime.now())) {
          continue;
        }
        if (ownerSession != session && !includeOwnEarlierSessions) continue;
        if (!ownership.containsKey(ownerSession)) {
          try {
            ownership[ownerSession] = await api.ownsMemorySession(ownerSession);
          } on ApiException catch (error) {
            if (error.status != 403 && error.status != 404) rethrow;
            ownership[ownerSession] = false;
          }
        }
        if (ownership[ownerSession] == true) frames[frame.id] = frame;
      }
      if (page.length < 100) break;
    }
    return frames;
  }

  Answer? _storedReading(
    Iterable<Analysis> matches,
    String question,
    String language,
    DateTime askedAt,
  ) {
    final readings = <String, Analysis>{};
    for (final frame in matches) {
      final line = _read(frame);
      if (line == null) continue;
      if (!readings.keys.any(
        (old) => old.toLowerCase() == line.toLowerCase(),
      )) {
        readings[line] = frame;
      }
    }
    if ((subject.isEmpty || (subject == 'sign' && readings.length > 1)) &&
        readings.isNotEmpty) {
      final entries = readings.entries.take(2).toList();
      final reply = entries
          .map((entry) {
            final minutes = askedAt
                .difference(entry.value.capturedAt)
                .inMinutes;
            return _localized(
              language,
              minutes == 0
                  ? 'Just now, “${entry.key}”.'
                  : 'About $minutes ${minutes == 1 ? 'minute' : 'minutes'} ago, “${entry.key}”.',
              minutes == 0
                  ? 'À l’instant, « ${entry.key} ».'
                  : 'Il y a $minutes min, « ${entry.key} ».',
              minutes == 0
                  ? 'منذ لحظات، «${entry.key}».'
                  : 'قبل $minutes دقائق، «${entry.key}».',
            );
          })
          .join(' ');
      return Answer.fromCapture(
        entries.first.value,
        question,
        reply: reply,
        language: language,
      );
    }
    if (readings.length > 1) return unknownMemoryAnswer(question, language);
    if (readings.isNotEmpty) {
      final line = readings.keys.single;
      return Answer.fromCapture(
        readings.values.single,
        question,
        language: language,
        reply: _localized(
          language,
          'I could read “$line” in the earlier frame with the $subject.',
          'J’ai pu lire « $line » dans l’image précédente avec $subject.',
          'استطعت قراءة «$line» في الصورة السابقة التي يظهر فيها $subject.',
        ),
      );
    }
    return null;
  }

  Future<Answer> answer(
    WorldApi api,
    String session,
    String question,
    String language,
    DateTime askedAt, {
    required bool Function() current,
    bool includeOwnEarlierSessions = false,
  }) async {
    final unknown = unknownMemoryAnswer(question, language);
    final frames = await _loadFrames(
      api,
      session,
      askedAt,
      current,
      includeOwnEarlierSessions,
    );
    if (!current() || frames.isEmpty) return unknown;
    final recent = frames.values.toList()
      ..sort((a, b) => b.capturedAt.compareTo(a.capturedAt));
    final wording = VoiceCommand.memoryQuestionText(question);
    if (VoiceCommand.asksForMemoryOverview(question) ||
        const {
          'what did i see',
          'what was in front of me',
          'what did we see',
        }.contains(wording)) {
      final scene = recent.where((frame) => frame.isSceneCapture).firstOrNull;
      if (scene == null) return unknown;
      if (VoiceCommand.readsLatestMemory(question)) {
        return Answer.fromCapture(scene, question);
      }
      if (scene.language == language) {
        return Answer.fromCapture(
          scene,
          question,
          reply: scene.liveDescription,
        );
      }
      return answerLiveOverview(api, scene, question, language);
    }
    if (subject.isEmpty && !reading) return unknown;
    final ranks = {for (final frame in recent) frame.id: _relevance(frame)};
    final sessions = <String, List<Analysis>>{};
    for (final frame in recent) {
      sessions
          .putIfAbsent(frame.json['session_id'] as String, () => [])
          .add(frame);
    }
    final last = RegExp(r'\b(?:just|last|latest|most recent)\b')
        .hasMatch(VoiceCommand.normalize(question));
    // Ask the existing session search for visual matches before using partial
    // captions. A subject-only visual question also finds a door whose caption
    // omitted "door". Read its lettering separately once the photo is verified.
    final search = _searchQuestion(question, language);
    final checked = <String>{};
    final unavailable = <String>{};
    for (final scope in sessions.entries) {
      if (!current()) return unknown;
      final views = scope.value;
      final ranked = await _searchSession(
        api,
        scope.key,
        views,
        search,
        language,
      );
      if (ranked == null) {
        unavailable.add(scope.key);
        continue;
      }
      if (!current()) return unknown;
      final visible = views.where((frame) => frame.availableAt(DateTime.now()));
      final exact = visible.where((frame) => ranks[frame.id] == 3).toList();
      if (exact.isNotEmpty && !reading && !detail) {
        return _sighting(exact.first, question, language);
      }
      if (reading && !last) {
        // Preserve the chronological readings when the question could refer
        // to two signs. Similarity order cannot determine which one was read last.
        final matches = recent.where(
          (frame) =>
              !unavailable.contains(frame.json['session_id']) &&
              ranks[frame.id] == 3 &&
              frame.availableAt(DateTime.now()),
        );
        final answer = _storedReading(matches, question, language, askedAt);
        if (answer != null &&
            (answer.analysisId == null ||
                subject.isEmpty ||
                subject == 'sign' ||
                ranked.isEmpty ||
                ranked.first.id == answer.analysisId)) {
          return answer;
        }
      }
      final preferred = <String, Analysis>{
        for (final frame in ranked) frame.id: frame,
        for (final frame in exact) frame.id: frame,
      }.values.toList();
      if (last) preferred.sort((a, b) => b.capturedAt.compareTo(a.capturedAt));
      final candidates = <String, Analysis>{
        for (final frame in preferred) frame.id: frame,
        for (final frame in visible.where((f) => ranks[f.id] == 1))
          frame.id: frame,
      };
      final answer = await _verifyCandidates(
        api,
        candidates.values.take(3),
        ranks,
        checked,
        question,
        language,
        askedAt,
        current,
        last: last,
      );
      if (answer != null) return answer;
    }
    if (!current() || (detail && !hasDetailSubject)) return unknown;
    // Older records can lack embeddings and captions. Keep the small, existing
    // photo fallback only after searching all eligible sessions.
    final seen = <String>{};
    final views = recent
        .where(
          (frame) =>
              !unavailable.contains(frame.json['session_id']) &&
              !checked.contains(frame.id) &&
              (frame.description.isEmpty || seen.add(frame.description)),
        )
        .toList();
    if (views.isEmpty) return unknown;
    final sample = {views.first, views[views.length ~/ 2], views.last};
    return await _verifyCandidates(
          api,
          sample,
          ranks,
          checked,
          question,
          language,
          askedAt,
          current,
          last: last,
        ) ??
        unknown;
  }

  String _searchQuestion(String question, String language) {
    if (detail && !hasDetailSubject) return '$question (earlier)';
    if (subject.isEmpty) {
      return _localized(
        language,
        'A sign or label with writing (earlier)',
        'Un panneau ou une étiquette avec une inscription auparavant',
        'لافتة أو ملصق عليه كتابة من قبل',
      );
    }
    return _localized(
      language,
      'Was there ${_englishNoun(subject)} earlier?',
      'Y avait-il $subject auparavant ?',
      'هل ظهر $subject من قبل؟',
    );
  }

  /// Null means that the source session disappeared or its permission changed.
  static Future<List<Analysis>?> _searchSession(
    WorldApi api,
    String session,
    List<Analysis> views,
    String search,
    String language,
  ) async {
    try {
      final result = await api.askMemory(
        session,
        search,
        language: language,
        recentSeconds:
            (DateTime.now().difference(views.last.capturedAt).inSeconds + 5)
                .clamp(10, 86400),
      );
      final byId = {for (final frame in views) frame.id: frame};
      final ids = {
        result.analysisId,
        ...((result.json['candidates'] as List?) ?? []).whereType<Json>().map(
          (item) => item['id'],
        ),
      };
      return [for (final id in ids) ?byId[id]];
    } on ApiException catch (error) {
      if (const {403, 404, 410}.contains(error.status)) return null;
      if (!const {422, 429, 500, 501, 502, 503, 504}.contains(error.status)) {
        rethrow;
      }
    } on TimeoutException {
      // The already loaded protected history can still contain exact evidence.
    } on ClientException {
      // A failed similarity lookup need not discard a saved caption or OCR.
    }
    return [];
  }

  Answer _sighting(Analysis frame, String question, String language) =>
      Answer.fromCapture(
        frame,
        question,
        language: language,
        reply: _localized(
          language,
          'Yes, an earlier frame shows ${_englishNoun(subject)}.',
          'Oui, je vois $subject dans une image précédente.',
          'نعم، أرى $subject في صورة سابقة.',
        ),
      );

  Future<Answer?> _verifyCandidates(
    WorldApi api,
    Iterable<Analysis> candidates,
    Map<String, int> ranks,
    Set<String> checked,
    String question,
    String language,
    DateTime askedAt,
    bool Function() current, {
    required bool last,
  }) async {
    for (final frame in candidates) {
      if (!current()) return unknownMemoryAnswer(question, language);
      if (!checked.add(frame.id)) continue;
      if (!frame.availableAt(DateTime.now())) continue;
      try {
        final needsCheck =
            (!detail || hasDetailSubject) &&
            subject.isNotEmpty &&
            ranks[frame.id] != 3;
        if (needsCheck) {
          final prompt = _localized(
            language,
            'Does this photo show ${_englishNoun(subject)}?',
            'Est-ce que cette photo montre $subject ?',
            'هل يظهر $subject في هذه الصورة؟',
          );
          final check = await api.ask(frame.id, prompt, language: language);
          if (!current()) return unknownMemoryAnswer(question, language);
          final text = VoiceCommand.normalize(check.text);
          final positive =
              RegExp(r'^(?:yes|oui|نعم)(?:$|[\s,.،])').hasMatch(text) ||
              _mentions(text, subject);
          if (check.analysisId != frame.id ||
              !positive ||
              _uncertainSighting.hasMatch(text)) {
            continue;
          }
          if (!reading && !detail && frame.availableAt(DateTime.now())) {
            return _sighting(frame, question, language);
          }
          if (!frame.availableAt(DateTime.now())) continue;
        }
        if (reading) {
          final stored = _storedReading([frame], question, language, askedAt);
          if (stored != null) return stored;
          // The saved-photo reader can return all text in a frame. It cannot
          // attribute unlinked lettering to one of two competing surfaces.
          if (subject.isNotEmpty &&
              _hasCompetingSurface(frame) &&
              (frame.items('ocr_evidence').isNotEmpty ||
                  frame.texts('readable_text').isNotEmpty)) {
            if (last) return unknownMemoryAnswer(question, language);
            continue;
          }
        }
        final prompt = reading
            ? _localized(
                language,
                subject.isEmpty
                    ? 'Read the visible text in this image.'
                    : 'What is written on the $subject in this image?',
                subject.isEmpty
                    ? 'Quel texte est visible sur cette image ?'
                    : 'Quel texte est écrit sur $subject dans cette image ?',
                subject.isEmpty
                    ? 'ما النص الظاهر في هذه الصورة؟'
                    : 'ما المكتوب على $subject في هذه الصورة؟',
              )
            : VoiceCommand.memoryQuestionText(question)
                  .replaceFirst(RegExp(r'\bwas\b'), 'is')
                  .replaceFirst(RegExp(r'\bwere\b'), 'are');
        final result = await api.ask(frame.id, prompt, language: language);
        if (!current()) return unknownMemoryAnswer(question, language);
        final reply = result.text.trim();
        if (result.analysisId == frame.id &&
            frame.availableAt(DateTime.now()) &&
            reply.isNotEmpty &&
            !(reading &&
                RegExp(
                  r'^(?:no|non|لا)[.!؟]?$',
                  caseSensitive: false,
                ).hasMatch(reply)) &&
            !RegExp(
              r"i don.t know|cannot (?:read|tell)|no (?:readable |visible )?text|couldn.t read|je ne sais pas|لا أعرف",
              caseSensitive: false,
            ).hasMatch(reply)) {
          return Answer.fromCapture(
            frame,
            question,
            reply: reply,
            language: language,
          );
        }
        // Once the most recent matching door is established, words from an
        // older door cannot answer what was on the one the user just passed.
        if (last && reading) return unknownMemoryAnswer(question, language);
      } on ApiException catch (error) {
        if (error.status != 404 && error.status != 410) rethrow;
      }
    }
    return null;
  }
}
