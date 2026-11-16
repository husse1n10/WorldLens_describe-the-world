import 'dart:typed_data';

import 'package:image/image.dart' as imaging;

enum SignCue { dark, aim, steady, ready }

class SignFrame {
  const SignFrame(
    this.values,
    this.width,
    this.height,
    this.hasText,
    this.light,
  );

  final Uint8List values;
  final int width, height;
  final bool hasText;
  final double light;

  static SignFrame measure(Uint8List bytes) {
    final source = imaging.decodeImage(bytes);
    if (source == null) throw const FormatException('Camera frame unavailable');
    final image = source.width >= source.height
        ? imaging.copyResize(source, width: 144)
        : imaging.copyResize(source, height: 144);
    final left = image.width ~/ 6, top = image.height ~/ 5;
    final width = image.width - 2 * left, height = image.height - 2 * top;
    final values = Uint8List(width * height);
    var bright = 0, textRows = 0;
    for (var y = 0; y < height; ++y) {
      var rising = 0, falling = 0, last = 0;
      for (var x = 0; x < width; ++x) {
        final value = image.getPixel(x + left, y + top).luminance.round();
        values[y * width + x] = value;
        bright += value;
        if (x != 0) {
          if (value - last > 27) ++rising;
          if (last - value > 27) ++falling;
        }
        last = value;
      }
      if (rising >= 5 && falling >= 5) ++textRows;
    }
    return SignFrame(
      values,
      width,
      height,
      textRows >= 3,
      bright / values.length,
    );
  }

  SignCue cueSince(SignFrame? previous) {
    if (light < 42) return SignCue.dark;
    if (!hasText) return SignCue.aim;
    if (previous == null ||
        previous.width != width ||
        previous.height != height) {
      return SignCue.steady;
    }
    // Compare a small central region with a few pixel shifts for handheld motion.
    var best = double.infinity;
    for (var dy = -2; dy <= 2; dy += 2) {
      for (var dx = -2; dx <= 2; dx += 2) {
        var change = 0, samples = 0;
        for (var y = 2; y < height - 2; y += 3) {
          for (var x = 2; x < width - 2; x += 3) {
            change +=
                (values[y * width + x] -
                        previous.values[(y + dy) * width + x + dx])
                    .abs();
            ++samples;
          }
        }
        if (samples > 0 && change / samples < best) best = change / samples;
      }
    }
    return best <= 10 ? SignCue.ready : SignCue.steady;
  }
}
