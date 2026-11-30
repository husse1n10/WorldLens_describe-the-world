// Keep bilingual signs in reading order. Punctuation and digits follow the
// surrounding words; an English/French lead-in keeps the user's chosen voice.
final _arabic = RegExp(
  r'[\u0620-\u063F\u0641-\u064A\u066E-\u066F\u0671-\u06D3\u0750-\u077F\u08A0-\u08C9\uFB50-\uFDFF\uFE70-\uFEFC]',
);
final _latin = RegExp(r'[A-Za-z\u00C0-\u024F]');

String plainReadingNotice(String text) {
  const notices = {
    'Detected text (may contain OCR errors):':
        'Here’s what I could read. Some words may be wrong.',
    'Texte détecté (peut contenir des erreurs d’OCR) :':
        'Voici ce que j’ai pu lire. Certains mots peuvent être incorrects.',
  };
  for (final notice in notices.entries) {
    if (text.startsWith(notice.key)) {
      return notice.value + text.substring(notice.key.length);
    }
  }
  return text;
}

List<({String text, String language})> readingParts(
  String text,
  String language,
) {
  final parts = <({String text, String language})>[];
  final latin = language == 'fr' ? 'fr-FR' : 'en-US';
  final fallback = language == 'ar' ? 'ar' : latin;
  for (final line in text.split('\n')) {
    String? current;
    var buffer = StringBuffer();
    void flush() {
      final value = buffer.toString().trim();
      if (value.isNotEmpty) {
        parts.add((text: value, language: current ?? fallback));
      }
      buffer = StringBuffer();
    }

    for (final rune in line.runes) {
      final c = String.fromCharCode(rune);
      final next = _arabic.hasMatch(c)
          ? 'ar'
          : _latin.hasMatch(c)
          ? latin
          : null;
      if (next != null && current != null && current != next) flush();
      if (next != null) current = next;
      buffer.write(c);
    }
    flush();
  }
  return parts;
}
