import 'models.dart';

/// Only a fresh detector-backed position may become a live direction.
class FinderCue {
  const FinderCue(this.key, this.text);
  final String key, text;

  static FinderCue? from(Analysis? frame, String target, DateTime now) {
    if (frame == null || frame.isDemo || frame.scanOptions['mode'] != 'find') {
      return null;
    }
    final age = now.difference(frame.capturedAt);
    if (age.isNegative || age > const Duration(seconds: 8)) return null;
    final found = frame.findResult;
    final name = (found['target'] as String? ?? '').trim();
    if (name.isEmpty || name.toLowerCase() != target.trim().toLowerCase()) {
      return null;
    }
    final positions = found['positions'];
    final direction =
        found['status'] == 'found' &&
            found['evidence_source'] == 'detector' &&
            positions is List &&
            positions.length == 1
        ? positions.first
        : null;
    final french = frame.language == 'fr';
    final phrase = switch (direction) {
      'left' => french ? 'à gauche' : 'to the left',
      'center' => french ? 'au centre' : 'in the center',
      'right' => french ? 'à droite' : 'to the right',
      _ => null,
    };
    return FinderCue(
      '$name/${phrase == null ? "unknown" : direction}',
      phrase == null
          ? (french
                ? 'Position de $name non confirmée.'
                : 'Position of $name unconfirmed.')
          : (french ? '$name possible, $phrase.' : 'Possible $name, $phrase.'),
    );
  }
}
