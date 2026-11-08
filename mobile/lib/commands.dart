import 'models.dart';

enum CommandKind { scan, read, find, repeat, stop, unknown }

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
      .replaceAll(RegExp(r'[.!?؟،,:;]+$'), '')
      .replaceAll(RegExp(r'\s+'), ' ')
      .trim();

  static VoiceCommand parse(String value) {
    final text = normalize(value);
    const commands = {
      CommandKind.scan: [
        'scan',
        'scan now',
        'describe',
        'describe the scene',
        'describe surroundings',
        'decris',
        'decris la scene',
        'decris les alentours',
        'scanner',
        'صف',
        'صف المشهد',
        'وصف المشهد',
        'صف المكان',
        'شو قدامي',
        'حلل الصورة',
      ],
      CommandKind.read: [
        'read',
        'read this',
        'read the text',
        'read the sign',
        'lis',
        'lis ceci',
        'lis le texte',
        'lis le panneau',
        'اقرا',
        'اقرا النص',
        'اقرا اللافتة',
        'اقرا هذا',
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
      r'^(?:find|look for|where is|where are|trouve|cherche|ou est|ou sont|ابحث عن|دور علي|دور على|وين|اين)\s+(.+)$',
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
