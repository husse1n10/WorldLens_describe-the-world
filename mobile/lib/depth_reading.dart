import 'dart:math' as math;

/// Use the same consistency checks as the object mode, in a fixed central region.
/// The inner half of the box samples the central fifth of the camera image.
double? stableCentreMetres(List<List<int>> grids, int side) {
  const centre = [.3, .3, .7, .7];
  return stableTargetMetres(const [centre, centre, centre], grids, side);
}

/// Distances refer to the matched object in the three sampled camera views.
double? stableTargetMetres(
  List<List<double>> boxes,
  List<List<int>> grids,
  int side,
) {
  if (boxes.length != 3 || grids.length != 3 || side < 1) return null;
  final readings = <double>[];
  List<double>? previous;
  for (var n = 0; n < boxes.length; ++n) {
    final box = boxes[n], grid = grids[n];
    if (box.length != 4 ||
        grid.length != side * side ||
        box.any((v) => !v.isFinite || v < 0 || v > 1)) {
      return null;
    }
    final w = box[2] - box[0], h = box[3] - box[1];
    if (w <= 0 || h <= 0) return null;
    if (previous != null) {
      final overlap =
          math.max(
            0.0,
            math.min(box[2], previous[2]) - math.max(box[0], previous[0]),
          ) *
          math.max(
            0.0,
            math.min(box[3], previous[3]) - math.max(box[1], previous[1]),
          );
      final union =
          w * h +
          (previous[2] - previous[0]) * (previous[3] - previous[1]) -
          overlap;
      if (overlap < .55 * union) return null;
    }
    previous = box;
    final pixels = <int>[];
    var candidates = 0;
    for (var i = 0; i < grid.length; i++) {
      final x = (i % side + .5) / side, y = (i ~/ side + .5) / side;
      if (x < box[0] + .25 * w ||
          x > box[2] - .25 * w ||
          y < box[1] + .25 * h ||
          y > box[3] - .25 * h) {
        continue;
      }
      candidates++;
      if (grid[i] >= 450 && grid[i] <= 4500) pixels.add(grid[i]);
    }
    if (pixels.length < 8 || pixels.length < candidates * .4) return null;
    pixels.sort();
    final middle = pixels[pixels.length ~/ 2].toDouble();
    if (pixels[(pixels.length * .9).floor()] -
            pixels[(pixels.length * .1).floor()] >
        math.max(180, middle * .15)) {
      return null;
    }
    readings.add(middle);
  }
  readings.sort();
  if (readings.last - readings.first > math.max(150, readings[1] * .12)) {
    return null;
  }
  return (readings[1] / 500).round() / 2;
}

/// Returns null when there is too little reliable depth in the forward region.
bool? forwardDepth(List<int> grid, int side) {
  if (side < 4 || grid.length != side * side) return null;
  final edge = (side * .35).ceil();
  var reliable = 0;
  var near = 0;
  for (var y = edge; y < side - edge; y++) {
    for (var x = edge; x < side - edge; x++) {
      final mm = grid[y * side + x];
      if (mm < 450 || mm > 4500) continue;
      reliable++;
      if (mm <= 1200) near++;
    }
  }
  final region = side - edge * 2;
  if (reliable < 8 || reliable < region * region * .5) return null;
  return near >= reliable * .6;
}

class DepthWarningEvidence {
  Duration? _previousNear;
  Duration? _lastWarning;

  void reset() {
    _previousNear = null;
    _lastWarning = null;
  }

  bool observe(bool? near, Duration now) {
    final previous = _previousNear;
    _previousNear = near == true ? now : null;
    if (near != true ||
        previous == null ||
        now - previous > const Duration(milliseconds: 900)) {
      return false;
    }
    final warning = _lastWarning;
    if (warning != null && now - warning < const Duration(seconds: 3)) {
      return false;
    }
    _lastWarning = now;
    return true;
  }
}
