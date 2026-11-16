import 'dart:async';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_tts/flutter_tts.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../api.dart';
import '../live_page.dart';
import '../models.dart';
import '../sign_framing.dart';
import '../store.dart';
import '../widgets.dart';

class SignPage extends StatefulWidget {
  const SignPage({super.key, required this.store, required this.onCamera});
  final AppStore store;
  final ValueChanged<bool> onCamera;

  @override
  State<SignPage> createState() => _SignPageState();
}

class _SignPageState extends State<SignPage> with WidgetsBindingObserver {
  final _renderer = RTCVideoRenderer();
  final _tts = FlutterTts();
  Timer? _timer;
  MediaStream? _camera;
  WorldApi? _client;
  String? _session;
  SignReading? _reading;
  SignFrame? _previous;
  SignCue? _cue;
  DateTime? _readyAt, _lastCueAt;
  int _generation = 0, _readyFrames = 0, _speechGeneration = 0;
  bool _initialized = false, _guided = false, _sampling = false;
  bool _opening = false,
      _readingFrame = false,
      _speaking = false,
      _disposing = false;
  bool _manualRequested = false;
  String _status = 'Open the sign camera to get started.';

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    unawaited(_loadPreference());
  }

  Future<void> _loadPreference() async {
    final prefs = await SharedPreferences.getInstance();
    if (mounted)
      setState(() => _guided = prefs.getBool('guided_capture') ?? false);
  }

  Future<bool?> _consent() async {
    var agreed = false, useAzure = false;
    final offerAzure =
        widget.store.capabilities['azure_sign_consent_version'] != null;
    return showDialog<bool>(
      context: context,
      builder: (context) => StatefulBuilder(
        builder: (context, change) => AlertDialog(
          title: const Text('Permission to read a sign'),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Text(
                  'WorldLens covers detected faces on the server before reading the photo. Face detection can miss people.',
                ),
                CheckboxListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Everyone in view explicitly agrees.'),
                  value: agreed,
                  onChanged: (value) => change(() => agreed = value == true),
                ),
                if (offerAzure)
                  CheckboxListTile(
                    contentPadding: EdgeInsets.zero,
                    title: const Text(
                      'Allow Azure to read the face-covered photo (optional).',
                    ),
                    subtitle: const Text(
                      'Azure may keep the image and result for up to 24 hours.',
                    ),
                    value: useAzure,
                    onChanged: (value) =>
                        change(() => useAzure = value == true),
                  ),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: agreed ? () => Navigator.pop(context, useAzure) : null,
              child: const Text('Agree and open camera'),
            ),
          ],
        ),
      ),
    );
  }

  bool _current(int ticket) => mounted && ticket == _generation;

  Future<void> _open() async {
    if (_opening || _camera != null) return;
    final ticket = ++_generation;
    final store = widget.store;
    final version =
        store.capabilities['sign_consent_version'] ??
        store.capabilities['azure_sign_consent_version'];
    if (version is! String || store.capabilities['privacy_ready'] != true)
      return;
    setState(() {
      _opening = true;
      _reading = null;
    });
    String? session;
    WorldApi? client;
    try {
      final cloud = await _consent();
      if (cloud == null || !_current(ticket)) return;
      client = store.api;
      session = await client.session();
      if (!_current(ticket)) return;
      await client.signConsent(session, version, cloud);
      if (!_current(ticket)) return;
      if (!_initialized) {
        await _renderer.initialize();
        _initialized = true;
        if (!mounted) {
          await _renderer.dispose();
          return;
        }
      }
      if (!_current(ticket)) return;
      final camera = await navigator.mediaDevices.getUserMedia({
        'audio': false,
        'video': {'facingMode': 'environment', 'width': 1280, 'height': 720},
      });
      if (!_current(ticket)) {
        await _release(camera);
        return;
      }
      _session = session;
      _client = client;
      session = null;
      _camera = camera;
      _renderer.srcObject = camera;
      widget.onCamera(true);
      _previous = null;
      _cue = null;
      _readyAt = null;
      _lastCueAt = null;
      _readyFrames = 0;
      _status = 'Center the sign and hold still.';
      _timer = Timer.periodic(
        const Duration(milliseconds: 420),
        (_) => _sample(),
      );
    } catch (e) {
      if (_current(ticket)) _status = AppStore.friendly(e);
    } finally {
      if (client != null && session != null)
        await _deleteSession(client, session);
      if (_current(ticket)) setState(() => _opening = false);
    }
  }

  Future<Uint8List> _frame(MediaStreamTrack track) async {
    final cache = await getTemporaryDirectory();
    final temporary = await cache.createTemp('worldlens-sign-');
    final file = File('${temporary.path}/frame.jpg');
    try {
      await WebRTC.invokeMethod<void, Object>('captureFrame', {
        'trackId': track.id,
        'peerConnectionId': '',
        'path': file.path,
      });
      return await file.readAsBytes();
    } finally {
      await temporary.delete(recursive: true);
    }
  }

  Future<void> _sample() async {
    final tracks = _camera?.getVideoTracks();
    if (tracks == null ||
        tracks.isEmpty ||
        _sampling ||
        _readingFrame ||
        (!_manualRequested && !_guided))
      return;
    final ticket = _generation;
    _sampling = true;
    try {
      final bytes = await _frame(
        tracks.first,
      ).timeout(const Duration(seconds: 4));
      if (!_current(ticket)) return;
      if (_manualRequested) {
        _manualRequested = false;
        await _read(bytes, ticket);
        return;
      }
      final frame = await compute(SignFrame.measure, bytes);
      if (!_current(ticket) || !_guided) return;
      final cue = frame.cueSince(_previous);
      _previous = frame;
      if (cue != SignCue.ready) {
        _readyAt = null;
        _readyFrames = 0;
      } else {
        _readyAt ??= DateTime.now();
        ++_readyFrames;
      }
      if (_cue != cue) {
        _cue = cue;
        final french = widget.store.settings.language == 'fr';
        final message = switch (cue) {
          SignCue.dark =>
            french ? 'Cherchez plus de lumière.' : 'Find brighter light.',
          SignCue.aim =>
            french ? 'Centrez le texte du panneau.' : 'Center the sign text.',
          SignCue.steady =>
            french
                ? 'Gardez le téléphone immobile.'
                : 'Hold the camera steady.',
          SignCue.ready =>
            french
                ? 'Texte détecté. Ne bougez plus.'
                : 'Text detected. Hold still.',
        };
        setState(() => _status = message);
        final now = DateTime.now();
        final last = _lastCueAt;
        if (cue == SignCue.ready ||
            (last == null || now.difference(last).inSeconds >= 3)) {
          _lastCueAt = now;
          unawaited(_say(message, french ? 'fr' : 'en'));
        }
      }
      final wait = _readyAt == null
          ? Duration.zero
          : DateTime.now().difference(_readyAt!);
      if (_readyFrames >= 3 &&
          wait.inMilliseconds >= 900 &&
          (!_speaking || wait.inMilliseconds >= 2600)) {
        await _read(bytes, ticket);
      }
    } on TimeoutException {
      if (_current(ticket)) {
        setState(
          () =>
              _status = 'The camera stopped responding. Open it and try again.',
        );
        await _closeCamera();
      }
    } catch (_) {
      if (_current(ticket) && _manualRequested) {
        _manualRequested = false;
        setState(
          () =>
              _status = 'Could not take the photo. Hold steady and try again.',
        );
      }
    } finally {
      _sampling = false;
    }
  }

  Future<void> _read(Uint8List bytes, int ticket) async {
    final client = _client, session = _session;
    if (client == null || session == null) return;
    final language = widget.store.settings.language;
    setState(() {
      _readingFrame = true;
      _status = 'Reading the sign…';
    });
    try {
      final image = await compute(prepareCapture, bytes);
      if (!_current(ticket)) return;
      final reading = SignReading(
        await client.readSign(session, image),
        language,
      );
      if (!_current(ticket)) return;
      if (reading.text.trim().isEmpty) {
        setState(
          () => _status =
              'No clear text found. Move closer and try another photo.',
        );
        await _closeCamera();
        return;
      }
      widget.store.rememberSign(reading);
      setState(() {
        _reading = reading;
        _status = 'Sign read.';
      });
      await _closeCamera();
      if (mounted && identical(_reading, reading))
        unawaited(_say(reading.text, language));
    } catch (e) {
      if (_current(ticket)) {
        setState(() => _status = AppStore.friendly(e));
        await _closeCamera();
      }
    } finally {
      if (mounted) setState(() => _readingFrame = false);
    }
  }

  Future<void> _say(String text, String language) async {
    final ticket = ++_speechGeneration;
    _speaking = true;
    try {
      await _tts.stop();
      await _tts.setLanguage(language == 'fr' ? 'fr-FR' : 'en-US');
      await _tts.awaitSpeakCompletion(true);
      if (mounted && ticket == _speechGeneration)
        await _tts.speak(text).timeout(const Duration(seconds: 8));
    } catch (_) {
      // The text remains available when the device voice is unavailable.
    } finally {
      if (ticket == _speechGeneration) _speaking = false;
    }
  }

  Future<void> _release(MediaStream camera) async {
    for (final track in camera.getTracks()) {
      await track.stop();
    }
    await camera.dispose();
  }

  Future<void> _deleteSession(WorldApi client, String session) async {
    try {
      await client.revokeSession(session);
    } catch (_) {
      /* Retention still applies on the server. */
    }
  }

  Future<void> _closeCamera() async {
    ++_generation;
    ++_speechGeneration;
    _speaking = false;
    _manualRequested = false;
    unawaited(_tts.stop().catchError((Object _) => 0));
    _timer?.cancel();
    final camera = _camera, client = _client, session = _session;
    _camera = null;
    _client = null;
    _session = null;
    if (_initialized) _renderer.srcObject = null;
    if (mounted && !_disposing) {
      setState(() => _opening = false);
      if (camera != null) widget.onCamera(false);
    }
    try {
      if (camera != null) await _release(camera);
    } finally {
      if (client != null && session != null)
        await _deleteSession(client, session);
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.paused ||
        state == AppLifecycleState.detached ||
        state == AppLifecycleState.hidden) {
      unawaited(_tts.stop().catchError((Object _) => 0));
      if (_camera != null || _opening) unawaited(_closeCamera());
    }
  }

  @override
  void dispose() {
    _disposing = true;
    WidgetsBinding.instance.removeObserver(this);
    unawaited(_tts.stop().catchError((Object _) => 0));
    unawaited(_closeCamera());
    if (_initialized) unawaited(_renderer.dispose());
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final reading = _reading;
    final result = reading != null && reading.expiresAt.isAfter(DateTime.now())
        ? reading
        : null;
    final busy = _opening || _readingFrame;
    return ListView(
      padding: const EdgeInsets.all(20),
      children: [
        Section(
          'Read a sign',
          child: InfoCard(
            child: Semantics(liveRegion: true, child: Text(_status)),
          ),
        ),
        if (_camera != null)
          AspectRatio(
            aspectRatio: 4 / 3,
            child: ClipRRect(
              borderRadius: BorderRadius.circular(16),
              child: Stack(
                fit: StackFit.expand,
                children: [
                  ColoredBox(color: ink, child: RTCVideoView(_renderer)),
                  Center(
                    child: FractionallySizedBox(
                      widthFactor: .67,
                      heightFactor: .60,
                      child: DecoratedBox(
                        decoration: BoxDecoration(
                          border: Border.all(
                            color: const Color(0xFFFFD60A),
                            width: 3,
                          ),
                          borderRadius: BorderRadius.circular(10),
                        ),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        if (result != null)
          InfoCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Semantics(header: true, child: const Text('Sign says')),
                const SizedBox(height: 8),
                SelectableText(
                  result.text,
                  style: Theme.of(context).textTheme.headlineSmall,
                ),
                const SizedBox(height: 12),
                FilledButton.icon(
                  onPressed: () => _say(result.text, result.language),
                  icon: const Icon(Icons.volume_up_outlined),
                  label: const Text('Read aloud'),
                ),
              ],
            ),
          ),
        SwitchListTile(
          title: const Text('Guided capture'),
          subtitle: const Text(
            'Takes a photo when text is centered and steady.',
          ),
          value: _guided,
          onChanged: busy
              ? null
              : (value) async {
                  setState(() {
                    _guided = value;
                    _previous = null;
                    _readyAt = null;
                    _readyFrames = 0;
                    _cue = null;
                  });
                  final prefs = await SharedPreferences.getInstance();
                  await prefs.setBool('guided_capture', value);
                },
        ),
        if (_camera == null)
          FilledButton(
            onPressed: busy ? null : _open,
            child: Text(
              result == null ? 'Open sign camera' : 'Scan another sign',
            ),
          )
        else ...[
          FilledButton(
            onPressed: busy
                ? null
                : () {
                    _manualRequested = true;
                    unawaited(_sample());
                  },
            child: const Text('Take photo'),
          ),
          OutlinedButton(
            onPressed: () async {
              setState(() => _status = 'Camera stopped.');
              await _closeCamera();
            },
            child: const Text('Stop camera'),
          ),
        ],
      ],
    );
  }
}
