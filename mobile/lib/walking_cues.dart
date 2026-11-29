import 'models.dart';

/// Select speech from the current camera frame only. A box in the image
/// describes where something appears, never a measured distance.
class WalkingCues {
  final _seenLines = <String>{};
  final _hazards = <String, DateTime>{};
  String? lastSign;
  String? _session;
  String? _finderPosition;

  void session(String? id) {
    if (_session == id) return;
    _session = id;
    _seenLines.clear();
    _hazards.clear();
    lastSign = null;
    _finderPosition = null;
  }

  void resetFinder() => _finderPosition = null;

  bool fresh(Analysis frame, DateTime now) {
    final age = now.difference(frame.capturedAt);
    return _session != null &&
        frame.json['session_id'] == _session &&
        !frame.isDemo &&
        frame.status == 'completed' &&
        !age.isNegative &&
        age <= const Duration(seconds: 8);
  }

  String? obstacle(Analysis frame, DateTime now) {
    if (!fresh(frame, now)) return null;
    _hazards.removeWhere((_, seen) => now.difference(seen).inSeconds > 15);
    for (final object in frame.items('objects')) {
      final label = object['source_label'];
      const obstacles = {
        'person',
        'bicycle',
        'car',
        'motorcycle',
        'bus',
        'truck',
        'chair',
        'bench',
        'suitcase',
        'couch',
        'dining table',
        'backpack',
      };
      final box = object['box'];
      if (object['source'] != 'yolox' ||
          !obstacles.contains(label) ||
          (object['score'] as num? ?? 0) < .65 ||
          box is! List ||
          box.length != 4 ||
          !box.every((v) => v is num)) {
        continue;
      }
      if (box[0] > .55 ||
          box[2] < .45 ||
          box[3] < .7 ||
          box[3] - box[1] < .24) {
        continue;
      }
      final seen = _hazards.containsKey(label);
      _hazards[label as String] = now;
      if (!seen) {
        return frame.language == 'fr'
            ? 'Obstacle possible devant vous.'
            : 'Possible obstacle ahead.';
      }
    }
    return null;
  }

  String? sign(Analysis frame, DateTime now, int width) {
    if (!fresh(frame, now) || width <= 0) return null;
    final lines = <String>[];
    for (final region in frame.items('ocr_evidence')) {
      final text = (region['text'] as String? ?? '').trim();
      final box = region['box'];
      if (text.isEmpty ||
          (region['score'] as num? ?? 0) < .8 ||
          box is! List ||
          box.length != 4 ||
          !box.every((p) => p is List && p.length == 2 && p.first is num)) {
        continue;
      }
      final x =
          box.fold<double>(0, (sum, p) => sum + (p.first as num).toDouble()) /
          (4 * width);
      if (x < .20 || x > .80) continue;
      final key = text.toLowerCase().replaceAll(RegExp(r'\s+'), ' ');
      if (_seenLines.add(key)) lines.add(text);
    }
    if (lines.isEmpty) return null;
    lastSign = lines.join('. ');
    return lastSign;
  }

  String? direction(Analysis frame, String target, DateTime now) {
    if (target.isEmpty || !fresh(frame, now)) return null;
    final matches = frame
        .items('objects')
        .where(
          (o) =>
              o['source'] == 'yolox' &&
              (o['score'] as num? ?? 0) >= .6 &&
              [
                o['label'],
                o['source_label'],
              ].any((v) => v?.toString().toLowerCase() == target),
        );
    final positions = matches.map((o) => o['position']).toSet();
    if (positions.length != 1) {
      _finderPosition = null;
      return null;
    }
    final position = positions.single;
    if (!{'left', 'center', 'right'}.contains(position) ||
        position == _finderPosition) {
      return null;
    }
    _finderPosition = position;
    if (frame.language == 'fr') {
      final side = {
        'left': 'à gauche',
        'center': 'au centre',
        'right': 'à droite',
      }[position];
      return '$target, $side.';
    }
    return '$target, $position.';
  }
}
