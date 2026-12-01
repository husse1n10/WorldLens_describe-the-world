import 'package:flutter/material.dart';

typedef LiveConsent = ({
  bool shareWithAdmin,
  bool shareQuestionAudio,
  String? azureReadingConsent,
  bool? cloudVoiceConsent,
});

class LiveConsentDialog extends StatefulWidget {
  const LiveConsentDialog({
    super.key,
    required this.consentText,
    required this.canShareWithAdmin,
    required this.requiresCloudConsent,
    this.canShareQuestionAudio = false,
    this.canUseAdminAssistance = false,
    this.azureReadingVersion,
    this.azureLiveVersion,
    this.offerAzureSpeech = false,
    this.offerGoogleVoice = false,
  });

  final String consentText;
  final bool canShareWithAdmin, requiresCloudConsent, canShareQuestionAudio;
  final bool canUseAdminAssistance;
  final String? azureReadingVersion, azureLiveVersion;
  final bool offerAzureSpeech, offerGoogleVoice;

  @override
  State<LiveConsentDialog> createState() => _LiveConsentDialogState();
}

class _LiveConsentDialogState extends State<LiveConsentDialog> {
  bool _shareWithAdmin = false;
  bool _shareQuestionAudio = false;
  bool _cloudAgreed = false;
  String? _azureVersion;

  @override
  Widget build(BuildContext context) {
    final readingVersion = widget.requiresCloudConsent
        ? null
        : widget.azureReadingVersion;
    final liveVersion = widget.requiresCloudConsent
        ? null
        : widget.azureLiveVersion;
    final canStart = !widget.requiresCloudConsent || _cloudAgreed;
    final offerCloudVoice = widget.offerAzureSpeech || widget.offerGoogleVoice;
    void start(bool? cloudVoiceConsent) => Navigator.pop<LiveConsent>(context, (
      shareWithAdmin: _shareWithAdmin,
      shareQuestionAudio: _shareQuestionAudio,
      azureReadingConsent: _azureVersion,
      cloudVoiceConsent: cloudVoiceConsent,
    ));

    return AlertDialog(
      scrollable: true,
      title: const Text('Ask everyone before starting'),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(widget.consentText),
          if (offerCloudVoice) ...[
            const SizedBox(height: 12),
            const Text('Cloud voice'),
            if (widget.offerAzureSpeech)
              const Text(
                'Azure Speech sends voice questions and answer text to Microsoft.',
              ),
            if (widget.offerGoogleVoice)
              const Text(
                'Google HD voice sends answer and sign text to Google for playback.',
              ),
          ],
          if (widget.requiresCloudConsent)
            CheckboxListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text(
                'They also agree to sending covered frames to Hugging Face cloud AI.',
              ),
              value: _cloudAgreed,
              onChanged: (value) =>
                  setState(() => _cloudAgreed = value == true),
            ),
          if (widget.canShareWithAdmin ||
              widget.canShareQuestionAudio ||
              readingVersion != null ||
              liveVersion != null)
            ExpansionTile(
              tilePadding: EdgeInsets.zero,
              title: const Text('Optional settings'),
              children: [
                if (widget.canShareWithAdmin)
                  CheckboxListTile(
                    contentPadding: EdgeInsets.zero,
                    title: const Text(
                      'Share this session with a dashboard administrator',
                    ),
                    subtitle: Text(
                      widget.canUseAdminAssistance
                          ? 'Includes the protected live view and recent memory. An administrator can speak to you, and you can send an SOS alert.'
                          : 'Includes the protected live view and its recent memory.',
                    ),
                    value: _shareWithAdmin,
                    onChanged: (value) =>
                        setState(() => _shareWithAdmin = value == true),
                  ),
                if (widget.canShareQuestionAudio)
                  CheckboxListTile(
                    contentPadding: EdgeInsets.zero,
                    title: const Text(
                      'Share microphone during voice questions',
                    ),
                    subtitle: const Text(
                      'Authorized dashboard viewers can hear the room while you record a question or object name. Ask everyone before enabling this.',
                    ),
                    value: _shareQuestionAudio,
                    onChanged: (value) =>
                        setState(() => _shareQuestionAudio = value == true),
                  ),
                if (readingVersion != null)
                  CheckboxListTile(
                    contentPadding: EdgeInsets.zero,
                    title: const Text(
                      'Allow Azure to read signs in this session',
                    ),
                    subtitle: const Text(
                      'WorldLens sends one face-covered photo when you ask it to read text.',
                    ),
                    value: _azureVersion == readingVersion,
                    onChanged: (value) => setState(
                      () =>
                          _azureVersion = value == true ? readingVersion : null,
                    ),
                  ),
                if (liveVersion != null)
                  CheckboxListTile(
                    contentPadding: EdgeInsets.zero,
                    title: Text(
                      readingVersion == null
                          ? 'Allow Azure to describe scenes'
                          : 'Allow Azure to describe scenes and read signs',
                    ),
                    subtitle: const Text(
                      'When you ask, a face-covered photo is sent to Microsoft Azure. Face covering can miss people.',
                    ),
                    value: _azureVersion == liveVersion,
                    onChanged: (value) => setState(
                      () => _azureVersion = value == true ? liveVersion : null,
                    ),
                  ),
              ],
            ),
        ],
      ),
      actions: [
        SizedBox(
          width: double.infinity,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              FilledButton(
                style: FilledButton.styleFrom(minimumSize: const Size(0, 64)),
                onPressed: canStart
                    ? () => start(offerCloudVoice ? true : null)
                    : null,
                child: Text(
                  offerCloudVoice
                      ? 'Everyone agrees. Start with cloud voice.'
                      : 'Everyone agrees. Start camera.',
                  textAlign: TextAlign.center,
                ),
              ),
              if (offerCloudVoice) ...[
                const SizedBox(height: 8),
                OutlinedButton(
                  onPressed: canStart ? () => start(false) : null,
                  child: const Text(
                    'Everyone agrees. Use device voice.',
                    textAlign: TextAlign.center,
                  ),
                ),
              ],
              const SizedBox(height: 8),
              OutlinedButton(
                onPressed: () => Navigator.pop(context),
                child: const Text(
                  'No / I’m unsure',
                  textAlign: TextAlign.center,
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }
}
