import 'dart:typed_data';

import 'package:ai_describes_world/reading_text.dart';
import 'package:ai_describes_world/sign_framing.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:image/image.dart' as imaging;

SignFrame letters(int left, int top, {int exposure = 175}) {
  const w = 160, h = 100;
  final gray = Uint8List(w * h)..fillRange(0, w * h, exposure);
  // Repeated E-shaped strokes, with both horizontal and vertical edges.
  for (var character = 0; character < 5; ++character) {
    for (var y = 0; y < 12; ++y) {
      for (var x = 0; x < 6; ++x) {
        if (x < 2 || y < 2 || (y >= 5 && y <= 6) || y >= 10) {
          gray[(top + y) * w + left + character * 8 + x] = exposure - 135;
        }
      }
    }
  }
  return SignFrame.fromGray(gray, w, h);
}

void main() {
  test('off-center lettering produces directions for all four edges', () {
    expect(letters(4, 44).cueSince(null), SignCue.left);
    expect(letters(118, 44).cueSince(null), SignCue.right);
    expect(letters(60, 4).cueSince(null), SignCue.up);
    expect(letters(60, 82).cueSince(null), SignCue.down);
  });
  test(
    'small hand shifts and exposure changes can settle; a large jump restarts',
    () {
      final first = letters(60, 44);
      expect(first.cueSince(null), SignCue.steady);
      expect(letters(62, 44, exposure: 182).cueSince(first), SignCue.ready);
      expect(letters(75, 44).cueSince(first), SignCue.steady);
    },
  );
  test('plain dark, white and striped scenes do not trigger capture', () {
    SignFrame plain(int level) => SignFrame.fromGray(
      Uint8List.fromList(List.filled(10000, level)),
      100,
      100,
    );
    expect(plain(15).cueSince(null), SignCue.dark);
    expect(plain(247).cueSince(null), SignCue.glare);
    expect(plain(130).cueSince(null), SignCue.aim);
    final pixels = Uint8List.fromList(
      List.generate(10000, (i) => (i % 100 ~/ 4).isEven ? 50 : 200),
    );
    final stripes = SignFrame.fromGray(pixels, 100, 100);
    expect(stripes.cueSince(stripes), SignCue.aim);
  });
  test('shutter captures on the third steady sample at the normal cadence', () {
    final latch = GuidedShutter();
    final frame = letters(60, 44);
    bool tick(int ms) =>
        latch.observe(SignCue.ready, frame, Duration(milliseconds: ms));
    expect(tick(0), isFalse);
    expect(tick(420), isFalse);
    expect(tick(840), isTrue);
    expect(tick(1260), isFalse);
    latch.reset();
    expect(tick(1680), isFalse);
    expect(tick(2100), isFalse);
    expect(tick(2520), isTrue);
  });
  test('shutter restarts the steady interval after movement', () {
    final latch = GuidedShutter();
    final frame = letters(60, 44);
    bool tick(int ms, [SignCue cue = SignCue.ready]) =>
        latch.observe(cue, frame, Duration(milliseconds: ms));
    expect(tick(0), isFalse);
    expect(tick(420), isFalse);
    expect(tick(840, SignCue.steady), isFalse);
    expect(tick(1260), isFalse);
    expect(tick(1680), isFalse);
    expect(tick(2100), isTrue);
  });
  test('measures encoded camera images', () {
    final source = imaging.Image(width: 320, height: 180)
      ..clear(imaging.ColorRgb8(15, 15, 15));
    expect(
      SignFrame.measure(imaging.encodeJpg(source)).cueSince(null),
      SignCue.dark,
    );
  });
  test('bilingual reading preserves original words, numbers and order', () {
    expect(readingParts('صيدلية ٢٤\nPharmacie centrale', 'fr'), [
      (text: 'صيدلية ٢٤', language: 'ar'),
      (text: 'Pharmacie centrale', language: 'fr-FR'),
    ]);
    expect(readingParts('Gate B مخرج 2', 'en'), [
      (text: 'Gate B', language: 'en-US'),
      (text: 'مخرج 2', language: 'ar'),
    ]);
    expect(readingParts('  \n ', 'en'), isEmpty);
  });
}
