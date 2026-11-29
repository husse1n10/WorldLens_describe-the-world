import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';

import '../models.dart';
import '../store.dart';
import '../voice_language_picker.dart';
import '../widgets.dart';

class SettingsPage extends StatefulWidget {
  const SettingsPage({super.key, required this.store});
  final AppStore store;
  @override
  State<SettingsPage> createState() => _SettingsPageState();
}

class _SettingsPageState extends State<SettingsPage> {
  final _form = GlobalKey<FormState>();
  late final TextEditingController _url, _token;
  late bool _demo, _autoSpeak, _briefSpeech, _vibrate, _trafficSignals;
  late int _cooldown;
  late String _language;
  bool _saving = false;
  @override
  void initState() {
    super.initState();
    final s = widget.store.settings;
    _url = TextEditingController(text: s.baseUrl);
    _token = TextEditingController(text: s.token);
    _demo = s.demo;
    _autoSpeak = s.autoSpeak;
    _language = s.language == 'fr' ? 'fr' : 'en';
    _briefSpeech = s.briefSpeech;
    _vibrate = s.vibrate;
    _trafficSignals = s.trafficSignals;
    _cooldown = s.alertCooldownSeconds;
  }

  @override
  void dispose() {
    _url.dispose();
    _token.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (!_form.currentState!.validate()) return;
    setState(() => _saving = true);
    try {
      await widget.store.configure(
        AppSettings(
          demo: _demo,
          baseUrl: _url.text.trim(),
          token: _token.text.trim(),
          autoSpeak: _autoSpeak,
          language: _language,
          briefSpeech: _briefSpeech,
          vibrate: _vibrate,
          alertCooldownSeconds: _cooldown,
          trafficSignals: _trafficSignals,
        ),
      );
      if (mounted && widget.store.error == null) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              _demo ? 'Demo settings saved.' : 'Backend connected.',
            ),
          ),
        );
      }
    } catch (e) {
      widget.store.report(e);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) => Form(
    key: _form,
    child: ListView(
      padding: const EdgeInsets.all(20),
      children: [
        Section(
          'Make it yours',
          subtitle: 'Choose how the camera connects to AI.',
          child: InfoCard(
            child: SwitchListTile.adaptive(
              contentPadding: EdgeInsets.zero,
              title: const Text('Demo mode'),
              subtitle: const Text(
                'Explore the interface without sending images.',
              ),
              value: _demo,
              onChanged: (v) => setState(() => _demo = v),
            ),
          ),
        ),
        Section(
          'Backend connection',
          child: Column(
            children: [
              TextFormField(
                controller: _url,
                enabled: !_demo,
                keyboardType: TextInputType.url,
                autocorrect: false,
                decoration: const InputDecoration(
                  labelText: 'Backend URL',
                  hintText: 'https://your-backend.example',
                ),
                validator: (value) {
                  if (_demo) return null;
                  final uri = Uri.tryParse(value!.trim());
                  if (uri == null ||
                      uri.host.isEmpty ||
                      !['http', 'https'].contains(uri.scheme) ||
                      uri.userInfo.isNotEmpty ||
                      uri.hasQuery ||
                      uri.hasFragment) {
                    return 'Enter a valid backend URL without credentials or a query.';
                  }
                  if (!kDebugMode && uri.scheme != 'https') {
                    return 'Release builds require HTTPS.';
                  }
                  return null;
                },
              ),
              const SizedBox(height: 16),
              TextFormField(
                controller: _token,
                enabled: !_demo,
                obscureText: true,
                autocorrect: false,
                enableSuggestions: false,
                decoration: const InputDecoration(
                  labelText: 'App access token',
                ),
                validator: (v) => !_demo && v!.trim().length < 32
                    ? 'Use the APP_TOKEN from your backend .env file.'
                    : null,
              ),
              const SizedBox(height: 12),
              const Text(
                'Provider API keys stay on the backend. The app stores only its own access token in secure storage.',
                style: TextStyle(fontSize: 13),
              ),
            ],
          ),
        ),
        Section(
          'Description settings',
          child: InfoCard(
            child: Column(
              children: [
                DropdownButtonFormField<String>(
                  initialValue: _language,
                  isExpanded: true,
                  decoration: const InputDecoration(
                    labelText: 'Description and fallback language',
                  ),
                  items: const [
                    DropdownMenuItem(value: 'en', child: Text('English')),
                    DropdownMenuItem(value: 'fr', child: Text('Français')),
                  ],
                  onChanged: (v) => setState(() => _language = v!),
                ),
                VoiceLanguagePicker(store: widget.store),
                const SizedBox(height: 12),
                const Text(
                  'The laptop selects sharp, useful frames from the live stream automatically.',
                ),
                SwitchListTile.adaptive(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Read new results aloud'),
                  subtitle: const Text(
                    'Uses your phone’s installed English or French voice.',
                  ),
                  value: _autoSpeak,
                  onChanged: (v) => setState(() => _autoSpeak = v),
                ),
                if (widget.store.capabilities['chirp_voice'] == true)
                  SwitchListTile(
                    title: const Text('Google HD voice'),
                    subtitle: const Text(
                      'Sends answer and sign text to Google to generate audio.',
                    ),
                    value: widget.store.googleVoiceEnabled,
                    onChanged: (enabled) async {
                      await widget.store.setGoogleVoiceEnabled(enabled);
                      if (mounted) setState(() {});
                    },
                  ),
                SwitchListTile.adaptive(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Short announcements'),
                  subtitle: const Text(
                    'Read the most relevant observations first. Read aloud gives full details.',
                  ),
                  value: _briefSpeech,
                  onChanged: (v) => setState(() => _briefSpeech = v),
                ),
                SwitchListTile.adaptive(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Vibration for new caution observations'),
                  subtitle: const Text(
                    'Only for recent captures. Vibration does not mean a hazard is confirmed.',
                  ),
                  value: _vibrate,
                  onChanged: (v) => setState(() => _vibrate = v),
                ),
                DropdownButtonFormField<int>(
                  initialValue: _cooldown,
                  isExpanded: true,
                  decoration: const InputDecoration(
                    labelText: 'Repeat-alert cooldown',
                  ),
                  items: const [
                    DropdownMenuItem(value: 30, child: Text('30 seconds')),
                    DropdownMenuItem(value: 60, child: Text('1 minute')),
                    DropdownMenuItem(value: 120, child: Text('2 minutes')),
                  ],
                  onChanged: (v) => setState(() => _cooldown = v!),
                ),
                const SizedBox(height: 12),
                SwitchListTile.adaptive(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Experimental traffic-signal descriptions'),
                  subtitle: const Text(
                    'Recorded signal appearance only. Do not use it to decide when to cross.',
                  ),
                  value: _trafficSignals,
                  onChanged: (v) => setState(() => _trafficSignals = v),
                ),
                const Text(
                  'Local AI supports English and French. Install the matching device voice. Setup screens remain English.',
                  style: TextStyle(fontSize: 13),
                ),
              ],
            ),
          ),
        ),
        FilledButton.icon(
          onPressed:
              _saving ||
                  widget.store.busy ||
                  widget.store.asking ||
                  widget.store.connecting
              ? null
              : _save,
          icon: const Icon(Icons.check),
          label: Text(
            _saving
                ? 'Connecting…'
                : _demo
                ? 'Save settings'
                : 'Save & connect',
          ),
        ),
        if (!widget.store.settings.demo && !widget.store.connected)
          Padding(
            padding: const EdgeInsets.only(top: 10),
            child: OutlinedButton(
              onPressed: widget.store.connecting ? null : widget.store.connect,
              child: const Text('Retry saved connection'),
            ),
          ),
        const SizedBox(height: 24),
        Section(
          'Privacy & accessibility',
          child: const InfoCard(
            child: Text(
              'With everyone’s permission, live video goes to your laptop. Detected faces are covered before AI, dashboard display and storage. All frames expire after the configured retention period, including bookmarks. Someone said no: stop and delete the session.\n\nUse Android TalkBack or iOS VoiceOver to navigate and read text. Camera and microphone permissions are requested when you use them.\n\nThis research prototype describes recorded images. It cannot guarantee obstacle avoidance or determine that you crossed a restricted zone.',
            ),
          ),
        ),
        Text(
          'Version 0.4.0 · WebRTC + local AI + SQLite/MySQL\n${widget.store.connected ? 'Server: ${widget.store.capabilities['mode']} · ${widget.store.capabilities['model']}' : 'Backend not connected'}',
          style: const TextStyle(fontSize: 13),
        ),
      ],
    ),
  );
}
