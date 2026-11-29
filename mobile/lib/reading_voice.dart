import 'package:flutter_tts/flutter_tts.dart';

import 'reading_text.dart';
export 'reading_text.dart';

class ReadingVoiceUnavailable implements Exception {
  const ReadingVoiceUnavailable(this.arabic);
  final bool arabic;
  @override
  String toString() => arabic
      ? 'Arabic voice unavailable. Add an Arabic voice in Android text-to-speech settings, then tap Read aloud.'
      : 'Voice unavailable. Check Android text-to-speech settings and try again.';
}

Future<void> speakReading(
  FlutterTts tts,
  String text,
  String language,
  bool Function() active, {
  void Function()? onStarted,
}) async {
  final parts = readingParts(text, language);
  String? installedArabic;
  var started = false;
  tts.setStartHandler(() {
    if (started || !active()) return;
    started = true;
    onStarted?.call();
  });
  await tts.awaitSpeakCompletion(true);
  for (final part in parts) {
    if (!active()) return;
    var locale = part.language;
    if (locale == 'ar') {
      if (installedArabic == null) {
        final available = await tts.getLanguages;
        if (!active()) return;
        final locales = available is List
            ? available.whereType<String>()
            : const <String>[];
        installedArabic = locales
            .where((s) => s.toLowerCase().split(RegExp('[-_]')).first == 'ar')
            .firstOrNull;
        if (installedArabic == null) throw const ReadingVoiceUnavailable(true);
      }
      locale = installedArabic.replaceAll('_', '-');
    }
    final selected = await tts.setLanguage(locale);
    if (!active()) return;
    if (selected == 0) throw ReadingVoiceUnavailable(part.language == 'ar');
    final spoken = await tts.speak(part.text);
    if (active() && spoken == 0) {
      throw ReadingVoiceUnavailable(part.language == 'ar');
    }
  }
}
