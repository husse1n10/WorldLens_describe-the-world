import 'package:flutter_test/flutter_test.dart';

import 'package:ai_describes_world/depth_reading.dart';
import 'package:ai_describes_world/finder_cue.dart';
import 'package:ai_describes_world/models.dart';

void main() {
  test('fresh, matching detector evidence gives one repeatable direction', () {
    final now = DateTime.utc(2026, 11, 18);
    final frame = Analysis({
      'id': 'frame',
      'mode': 'local',
      'captured_at': now.toIso8601String(),
      'result': {
        'scan_options': {'mode': 'find'},
        'find_result': {
          'target': 'chair',
          'status': 'found',
          'evidence_source': 'detector',
          'positions': ['left'],
        },
      },
    });
    expect(
      FinderCue.from(frame, 'Chair', now)?.text,
      'Possible chair, to the left.',
    );
    expect(FinderCue.from(frame, 'backpack', now), isNull);
    expect(
      FinderCue.from(frame, 'chair', now.add(const Duration(seconds: 9))),
      isNull,
    );
    frame.findResult['status'] = 'uncertain';
    expect(
      FinderCue.from(frame, 'chair', now)?.text,
      'Position of chair unconfirmed.',
    );
  });
  test('depth estimates require three matched views with enough consistent samples', () {
    final boxes = List.generate(3, (_) => <double>[.1, .1, .9, .9]);
    final grids = List.generate(3, (_) => List<int>.filled(256, 1510));
    expect(stableTargetMetres(boxes, grids, 16), 1.5);
    expect(stableTargetMetres([], grids, 16), isNull);
    grids[2].fillRange(0, 256, 2800);
    expect(stableTargetMetres(boxes, grids, 16), isNull);
    grids[2].fillRange(0, 256, 0);
    expect(stableTargetMetres(boxes, grids, 16), isNull);
    grids[2].fillRange(0, 256, 1510);
    boxes[2] = [0, 0, .42, .42];
    expect(stableTargetMetres(boxes, grids, 16), isNull);
  });
}
