import 'models.dart';

class FeedbackDecision {
  const FeedbackDecision({
    required this.excluded,
    required this.vibrate,
    required this.stale,
  });
  final List<String> excluded;
  final bool vibrate, stale;
}

/// Suppresses repeated automatic alerts, never removes dashboard observations.
class FeedbackPolicy {
  final Map<String, DateTime> _announced = {};
  void reset() => _announced.clear();

  FeedbackDecision evaluate(
    Analysis result,
    AppSettings settings,
    DateTime now,
  ) {
    _announced.removeWhere((_, when) => now.difference(when).inSeconds > 600);
    final stale = result.isStaleAt(now);
    final excluded = <String>[];
    var newCaution = false;
    for (final alert in result.items('alerts')) {
      final key = alert['fingerprint'] as String?;
      if (key == null || !RegExp(r'^[a-f0-9]{20}$').hasMatch(key)) continue;
      final previous = _announced[key];
      final duplicate =
          previous != null &&
          now.difference(previous).inSeconds < settings.alertCooldownSeconds;
      if (duplicate || stale || result.isDemo) {
        excluded.add(key);
      } else {
        _announced[key] = now;
        if (alert['priority'] == 'caution') newCaution = true;
      }
    }
    if (_announced.length > 256) {
      final keys = _announced.keys.take(_announced.length - 256).toList();
      for (final key in keys) {
        _announced.remove(key);
      }
    }
    return FeedbackDecision(
      excluded: excluded,
      vibrate: settings.vibrate && newCaution && !stale && !result.isDemo,
      stale: stale,
    );
  }
}
