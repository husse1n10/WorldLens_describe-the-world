import 'package:flutter/material.dart';

import 'store.dart';

const voiceLanguageLabels = {
  'auto': 'Automatic',
  'en': 'English',
  'fr': 'Français',
  'ar': 'العربية',
};

class VoiceLanguagePicker extends StatelessWidget {
  const VoiceLanguagePicker({super.key, required this.store});

  final AppStore store;

  @override
  Widget build(BuildContext context) {
    final choices = store.voiceQuestionChoices;
    final language = choices.contains(store.voiceQuestionLanguage)
        ? store.voiceQuestionLanguage
        : store.voiceQuestionFallback;
    final picker = DropdownButtonFormField<String>(
      key: ValueKey(language),
      initialValue: language,
      isExpanded: true,
      decoration: InputDecoration(
        labelText: 'Voice question language',
        helperText: choices.contains('auto')
            ? 'Automatic can use your last question language as a fallback.'
            : 'Choose the language you use for voice questions.',
        helperMaxLines: 3,
      ),
      items: [
        for (final value in choices)
          DropdownMenuItem(
            value: value,
            child: Text(voiceLanguageLabels[value]!),
          ),
      ],
      onChanged: (value) {
        if (value != null) store.setVoiceQuestionLanguage(value);
      },
    );
    if (store.capabilities['azure_speech_available'] != true) return picker;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        picker,
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          title: const Text('Azure Speech (optional)'),
          subtitle: const Text(
            'Sends voice recordings and answer text to Microsoft. Turn it on only when everyone being recorded agrees.',
          ),
          value: store.azureSpeechEnabled,
          onChanged: store.setAzureSpeechEnabled,
        ),
      ],
    );
  }
}
