import 'models.dart';

enum CommandKind { scan, read, find, gallery, distance, repeat, stop, unknown }

class VoiceCommand {
  const VoiceCommand(this.kind, {this.target = ''});
  final CommandKind kind;
  final String target;
  ScanRequest get scan => ScanRequest(
    mode: kind == CommandKind.find
        ? ScanMode.find
        : kind == CommandKind.read
        ? ScanMode.read
        : ScanMode.describe,
    target: target,
  );

  static String normalize(String value) => value
      .toLowerCase()
      .replaceAll(RegExp(r'[\u064B-\u065F\u0670]'), '')
      .replaceAll(RegExp('[أإآ]'), 'ا')
      .replaceAll('ى', 'ي')
      .replaceAll('é', 'e')
      .replaceAll('è', 'e')
      .replaceAll('ê', 'e')
      .replaceAll('à', 'a')
      .replaceAll('ù', 'u')
      .replaceAll('ç', 'c')
      .replaceAll('’', "'")
      .replaceAll(RegExp(r'[.!?؟،,:;]+$'), '')
      .replaceAll(RegExp(r'\s+'), ' ')
      .trim();

  static VoiceCommand parse(String value) {
    final text = normalize(value)
        .replaceFirst(RegExp(r'^(?:please|can you|could you|peux-tu)\s+'), '')
        .replaceFirst(RegExp(r',?\s+please$'), '');
    const commands = {
      CommandKind.scan: [
        'scan',
        'scan now',
        'describe',
        'describe the scene',
        'describe what you see',
        'describe surroundings',
        'describe my surroundings',
        'describe what is in front of me',
        'what is in front of me',
        "what's in front of me",
        'analyze photo',
        'analyze a photo',
        'analyze this photo',
        'take a photo',
        'take a photo and describe it',
        'analyse la photo',
        'decris',
        'decris la scene',
        'decris les alentours',
        'scanner',
        'صف',
        'صف المشهد',
        'وصف المشهد',
        'صف المكان',
        'شو قدامي',
        'شو في قدامي',
        'شو في امامي',
        'ما الذي امامي',
        "qu'est-ce qu'il y a devant moi",
        "qu'est ce qu'il y a devant moi",
        'حلل الصورة',
      ],
      CommandKind.read: [
        'read',
        'read this',
        'read the text',
        'read the sign',
        'read this sign',
        'what does this sign say',
        'lis',
        'lis ceci',
        'lis le texte',
        'lis le panneau',
        'اقرا',
        'اقرا النص',
        'اقرا اللافتة',
        'اقرا هذا',
      ],
      CommandKind.distance: [
        'measure distance',
        'measure the distance',
        'how far away is this',
        'how far is this',
        'how far away is that',
        'how far away is it',
        'how far is it',
        'mesure la distance',
        'a quelle distance est-ce',
        "c'est a quelle distance",
      ],
      CommandKind.gallery: [
        'open the gallery',
        'choose a photo from my gallery',
        'analyze a photo from my gallery',
        'analyse une photo de ma galerie',
        'ouvre la galerie',
      ],
      CommandKind.repeat: [
        'repeat',
        'repeat that',
        'repete',
        'repete ca',
        'كرر',
        'عيد',
        'اعد الوصف',
      ],
      CommandKind.stop: [
        'stop',
        'stop speaking',
        'stop talking',
        'arrete',
        'arrete de parler',
        'توقف',
        'توقف عن الكلام',
        'وقف',
        'وقف الحكي',
        'اسكت',
      ],
    };
    for (final entry in commands.entries) {
      if (entry.value.contains(text)) return VoiceCommand(entry.key);
    }
    // Anchored verbs prevent incidental words in questions becoming commands.
    final find = RegExp(
      r"^(?:find(?: for)?|look for|where is|where are|where's|trouve|cherche|ou est|ou sont|ابحث عن|دور علي|دور على|وين|اين)\s+(.+)$",
    ).firstMatch(text);
    if (find != null) {
      final target = find.group(1)!.trim();
      if (target.isNotEmpty && target.length <= 80) {
        return VoiceCommand(CommandKind.find, target: target);
      }
    }
    return const VoiceCommand(CommandKind.unknown);
  }
}
