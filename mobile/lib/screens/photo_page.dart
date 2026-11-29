import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:uuid/uuid.dart';

import '../api.dart';
import '../models.dart';
import '../store.dart';
import '../widgets.dart';

class PhotoPage extends StatefulWidget {
  const PhotoPage({
    super.key,
    required this.store,
    required this.onAsk,
    required this.onSpeak,
    this.openPicker = false,
  });
  final AppStore store;
  final ValueChanged<Analysis> onAsk;
  final ValueChanged<String> onSpeak;
  final bool openPicker;

  @override
  State<PhotoPage> createState() => _PhotoPageState();
}

class _PhotoPageState extends State<PhotoPage> with WidgetsBindingObserver {
  static const _channel = MethodChannel('worldlens/photos');
  Uint8List? _bytes;
  Analysis? _result;
  DateTime? _expires;
  Timer? _expiry;
  var _mode = ScanMode.describe;
  var _status = 'Choose a photo from your phone.';
  var _busy = false, _picking = false;
  int _generation = 0;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    if (widget.openPicker) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) unawaited(_choose());
      });
    }
  }

  bool _current(int ticket) => mounted && _generation == ticket;
  Future<void> _choose() async {
    if (_busy || _picking) return;
    setState(() => _picking = true);
    try {
      final bytes = await _channel.invokeMethod<Uint8List>('choosePhoto');
      if (!mounted || bytes == null) return;
      _expiry?.cancel();
      setState(() {
        _result = null;
        _expires = null;
        _bytes = bytes;
        _status = 'Photo selected. Choose what to do, then tap Analyze photo.';
      });
    } on PlatformException catch (e) {
      if (mounted) {
        setState(
          () => _status = e.message ?? 'Could not open the photo. Try again.',
        );
      }
    } finally {
      if (mounted) setState(() => _picking = false);
    }
  }

  Future<void> _analyze() async {
    final bytes = _bytes;
    if (bytes == null || _busy || _picking) return;
    final store = widget.store;
    final version = store.capabilities['consent_version'];
    if (!store.connected ||
        store.streaming ||
        store.capabilities['privacy_ready'] != true ||
        version is! String) {
      setState(
        () => _status = 'Stop the live camera and check the server connection, then try again.',
      );
      return;
    }
    final client = store.api,
        cloud = store.capabilities['cloud_processing'] == true;
    final ticket = ++_generation;
    setState(() => _busy = true);
    String? session;
    var keepResult = false;
    try {
      final allow = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Analyze this photo?'),
          content: SingleChildScrollView(
            child: Text(
              'Choose a photo that everyone pictured has agreed to share. WorldLens sends this photo to the server and covers detected faces before analysis. Face detection can miss people.'
              '${cloud ? ' Your server uses a cloud AI provider.' : ''}'
              ' Results stay in Memory for about ${store.capabilities['retention_minutes'] ?? 15} minutes.',
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: const Text('Agree and analyze'),
            ),
          ],
        ),
      );
      if (allow != true || !_current(ticket)) return;
      setState(() => _status = 'Sending your selected photo…');
      session = await client.session();
      if (!_current(ticket)) return;
      await client.signConsent(session, version, cloud);
      if (!_current(ticket)) return;
      final job = await client.upload(
        bytes,
        sessionId: session,
        requestId: const Uuid().v4(),
        sequence: 1,
        capturedAt: DateTime.now(),
        scan: ScanRequest(mode: _mode),
      );
      final result = await client.waitForAnalysis(
        job,
        active: () => _current(ticket),
        onProgress: (value) {
          if (_status != value) setState(() => _status = value);
        },
      );
      if (!_current(ticket) || result == null) return;
      final expires =
          DateTime.tryParse(result.json['expires_at']?.toString() ?? '') ??
          DateTime.now().add(
            Duration(
              minutes: store.capabilities['retention_minutes'] as int? ?? 15,
            ),
          );
      if (!expires.isAfter(DateTime.now())) {
        throw ApiException('This result expired. Choose the photo again.');
      }
      keepResult = true;
      setState(() {
        _bytes = null;
        _result = result;
        _expires = expires;
        _status = 'Photo analyzed.';
      });
      _expiry = Timer(expires.difference(DateTime.now()), _clearExpired);
      if (store.settings.autoSpeak && _resultText.isNotEmpty) {
        widget.onSpeak(_resultText);
      }
    } catch (e) {
      if (_current(ticket)) setState(() => _status = AppStore.friendly(e));
    } finally {
      if (_current(ticket)) setState(() => _busy = false);
      if (session != null) {
        try {
          if (keepResult) {
            await client.stopSession(session);
          } else {
            await client.revokeSession(session);
          }
        } catch (_) {
          /* The server applies its retention deadline. */
        }
      }
    }
  }

  void _clearExpired() {
    if (mounted && _expires?.isAfter(DateTime.now()) == false) {
      setState(() {
        _result = null;
        _expires = null;
        _status = 'Photo expired. Choose another photo.';
      });
    }
  }

  String get _resultText {
    final result = _result;
    if (result == null) return '';
    if (_mode == ScanMode.read) {
      final lines = {
        ...result.texts('readable_text'),
        for (final sign in result.items('signs'))
          if (sign['text'] is String) sign['text'] as String,
      };
      final text = lines
          .map((line) => line.trim())
          .where((line) => line.isNotEmpty)
          .join('\n');
      return text.isEmpty ? 'No clear text found.' : text;
    }
    return result.description.trim().isEmpty
        ? 'No description available.'
        : result.description;
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _clearExpired();
    if (state == AppLifecycleState.paused && _busy) {
      ++_generation;
      setState(() {
        _busy = false;
        _status = 'Analysis interrupted. Tap Analyze photo to try again.';
      });
    }
  }

  @override
  void dispose() {
    ++_generation;
    _expiry?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ListView(
    padding: const EdgeInsets.all(20),
    children: [
      Section(
        'Analyze a photo',
        subtitle: 'Describe a saved picture or hear its text.',
        child: InfoCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              OutlinedButton.icon(
                onPressed: _busy || _picking ? null : _choose,
                icon: const Icon(Icons.photo_library_outlined),
                label: Text(
                  _bytes == null && _result == null
                      ? 'Choose a photo'
                      : 'Choose another photo',
                ),
              ),
              const SizedBox(height: 12),
              const Text('JPEG, PNG or WebP · up to 6 MB'),
            ],
          ),
        ),
      ),
      if (_result == null) ...[
        DropdownButtonFormField<ScanMode>(
          initialValue: _mode,
          isExpanded: true,
          decoration: const InputDecoration(
            labelText: 'What should WorldLens do?',
          ),
          items: const [
            DropdownMenuItem(
              value: ScanMode.describe,
              child: Text('Describe the photo'),
            ),
            DropdownMenuItem(
              value: ScanMode.read,
              child: Text('Read its text'),
            ),
          ],
          onChanged: _busy
              ? null
              : (v) {
                  if (v != null) setState(() => _mode = v);
                },
        ),
        const SizedBox(height: 14),
        FilledButton(
          onPressed: _bytes == null || _busy || _picking ? null : _analyze,
          child: const Text('Analyze photo'),
        ),
      ],
      const SizedBox(height: 16),
      Semantics(liveRegion: true, child: Text(_status)),
      if (_result != null)
        Section(
          'Photo result',
          child: InfoCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                SelectableText(
                  _resultText,
                  style: Theme.of(context).textTheme.titleLarge,
                ),
                const SizedBox(height: 12),
                FilledButton.icon(
                  onPressed: () => widget.onSpeak(_resultText),
                  icon: const Icon(Icons.volume_up_outlined),
                  label: const Text('Read aloud'),
                ),
                OutlinedButton(
                  onPressed: () => widget.onAsk(_result!),
                  child: const Text('Ask about this photo'),
                ),
              ],
            ),
          ),
        ),
    ],
  );
}
