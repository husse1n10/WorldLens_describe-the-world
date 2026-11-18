import 'dart:math' as math;
import 'dart:typed_data';

import 'package:image/image.dart' as imaging;

enum SignCue {
  dark,
  glare,
  aim,
  closer,
  wider,
  left,
  right,
  up,
  down,
  steady,
  ready,
}

typedef _Band = ({int left, int right, int top, int bottom});

class SignFrame {
  SignFrame._(this.pixels, this.width, this.height, this.light, this.band);
  final Uint8List pixels;
  final int width, height;
  final double light;
  final _Band? band;
  double get centerX => (band!.left + band!.right) / (2 * width);
  double get centerY => (band!.top + band!.bottom) / (2 * height);

  static SignFrame measure(Uint8List bytes) {
    final source = imaging.decodeImage(bytes);
    if (source == null) throw const FormatException('Camera frame unavailable');
    final upright = imaging.bakeOrientation(source);
    final image = upright.width >= upright.height
        ? imaging.copyResize(
            upright,
            width: 320,
            interpolation: imaging.Interpolation.average,
          )
        : imaging.copyResize(
            upright,
            height: 320,
            interpolation: imaging.Interpolation.average,
          );
    final gray = Uint8List(image.width * image.height);
    for (final pixel in image) {
      gray[pixel.y * image.width + pixel.x] = pixel.luminance.round();
    }
    return fromGray(gray, image.width, image.height);
  }

  static SignFrame fromGray(Uint8List gray, int w, int h) {
    final light = gray.fold<int>(0, (sum, p) => sum + p) / gray.length;
    // Group repeated strokes into lines; reject plain borders and vertical stripes.
    final gap = math.max(8, (math.min(w, h) * .12).round());
    _Band? best, active;
    double bestScore = 0;
    var strength = 0;
    void finish() {
      final b = active;
      active = null;
      if (b == null) return;
      final rows = b.bottom - b.top + 1;
      var cross = 0;
      if (rows >= 4 && rows <= h * .36) {
        for (int x = b.left; x <= b.right; x++) {
          for (int y = b.top + 1; y <= b.bottom; y++) {
            final i = y * w + x;
            if ((gray[i] - gray[i - w]).abs() >= 26) {
              cross++;
              break;
            }
          }
        }
        final dx = (b.left + b.right) / (2 * w) - .5,
            dy = (b.top + b.bottom) / (2 * h) - .5;
        final score = strength / (.2 + math.sqrt(dx * dx + dy * dy));
        if (cross >= math.max(4, (b.right - b.left) * .12) &&
            score > bestScore) {
          best = b;
          bestScore = score;
        }
      }
      strength = 0;
    }

    for (var y = 1; y < h - 1; y++) {
      var first = 0, last = -gap, strokes = 0, left = 0, right = 0, count = 0;
      for (var x = 1; x < w - 1; x++) {
        final i = y * w + x;
        if (x - last < 2 || (gray[i] - gray[i - 1]).abs() < 26) continue;
        if (x - last > gap) {
          first = x;
          strokes = 0;
        }
        last = x;
        if (++strokes >= 6 && strokes > count) {
          left = first;
          right = x;
          count = strokes;
        }
      }
      final old = active;
      if (count == 0 ||
          (old != null &&
              math.min(old.right, right) - math.max(old.left, left) <
                  (right - left) * .5))
        finish();
      if (count == 0) continue;
      final prev = active;
      active = (
        left: math.min(prev?.left ?? left, left),
        right: math.max(prev?.right ?? right, right),
        top: prev?.top ?? y,
        bottom: y,
      );
      strength += count;
    }
    finish();
    return SignFrame._(gray, w, h, light, best);
  }

  SignCue cueSince(SignFrame? previous) {
    if (light < 46) return SignCue.dark;
    final b = band;
    if (b == null) return light >= 238 ? SignCue.glare : SignCue.aim;
    if (b.bottom - b.top + 1 <
        math.max(5, (math.min(width, height) * .036).round()))
      return SignCue.closer;
    if (b.right - b.left > width * .9) return SignCue.wider;
    final x = centerX, y = centerY;
    final horizontal = x < .31 || b.left < width * .045
        ? SignCue.left
        : x > .69 || b.right > width * .955
        ? SignCue.right
        : null;
    final vertical = y < .29 || b.top < height * .045
        ? SignCue.up
        : y > .71 || b.bottom > height * .955
        ? SignCue.down
        : null;
    if (horizontal != null &&
        (vertical == null || (x - .5).abs() >= (y - .5).abs()))
      return horizontal;
    if (vertical != null) return vertical;
    if (previous?.band == null ||
        previous!.width != width ||
        previous.height != height)
      return SignCue.steady;
    final dx = ((x - previous.centerX) * width).round(),
        dy = ((y - previous.centerY) * height).round();
    final drift = math.max(4, math.min(width, height) * .035);
    if (dx * dx + dy * dy > drift * drift) return SignCue.steady;
    var difference = 0.0, samples = 0;
    final exposure = light - previous.light;
    for (var row = b.top; row <= b.bottom; row += 2) {
      for (var col = b.left; col <= b.right; col += 2) {
        if (col - dx < 0 ||
            col - dx >= width ||
            row - dy < 0 ||
            row - dy >= height)
          continue;
        difference +=
            (pixels[row * width + col] -
                    previous.pixels[(row - dy) * width + col - dx] -
                    exposure)
                .abs();
        samples++;
      }
    }
    return samples > 0 && difference / samples < 18
        ? SignCue.ready
        : SignCue.steady;
  }
}

class GuidedShutter {
  Duration? _since;
  double _x = 0, _y = 0;
  int _frames = 0;
  bool _taken = false;

  void reset() {
    _since = null;
    _frames = 0;
    _taken = false;
  }

  bool observe(
    SignCue cue,
    SignFrame frame,
    Duration elapsed, {
    required bool speaking,
  }) {
    if (_taken) return false;
    if (cue != SignCue.ready) {
      _since = null;
      _frames = 0;
      return false;
    }
    if (_since == null ||
        (frame.centerX - _x).abs() > .04 ||
        (frame.centerY - _y).abs() > .04) {
      _since = elapsed;
      _x = frame.centerX;
      _y = frame.centerY;
      _frames = 0;
    }
    ++_frames;
    final hold = (elapsed - _since!).inMilliseconds;
    _taken = _frames >= 3 && hold >= 900 && (!speaking || hold >= 2600);
    return _taken;
  }
}

String framingMessage(SignCue cue, String language) {
  final (en, fr) = switch (cue) {
    SignCue.dark => ('Try a brighter light.', 'Cherchez plus de lumière.'),
    SignCue.glare => (
      'Tilt the phone away from glare.',
      'Inclinez le téléphone pour éviter le reflet.',
    ),
    SignCue.aim => (
      'Slowly sweep your phone to find text.',
      'Balayez lentement pour trouver du texte.',
    ),
    SignCue.closer => (
      'Bring the phone closer to the sign.',
      'Rapprochez le téléphone du panneau.',
    ),
    SignCue.wider => (
      'Move the phone back a little.',
      'Reculez un peu le téléphone.',
    ),
    SignCue.left => ('Aim a little left.', 'Visez un peu à gauche.'),
    SignCue.right => ('Aim a little right.', 'Visez un peu à droite.'),
    SignCue.up => ('Tilt the phone up.', 'Inclinez le téléphone vers le haut.'),
    SignCue.down => (
      'Tilt the phone down.',
      'Inclinez le téléphone vers le bas.',
    ),
    SignCue.steady => (
      'Hold still for a moment.',
      'Gardez le téléphone immobile un instant.',
    ),
    SignCue.ready => (
      'Text detected. Hold still.',
      'Texte détecté. Ne bougez plus.',
    ),
  };
  return language == 'fr' ? fr : en;
}
