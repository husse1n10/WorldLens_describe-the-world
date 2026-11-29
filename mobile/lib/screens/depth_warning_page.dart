import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_tts/flutter_tts.dart';

import '../depth_reading.dart';
import '../reading_voice.dart';
import 'depth_camera_preview.dart';

class DepthWarningPage extends StatefulWidget {
  const DepthWarningPage({super.key});

  @override
  State<DepthWarningPage> createState() => _DepthWarningPageState();
}

class _DepthWarningPageState extends State<DepthWarningPage>
    with WidgetsBindingObserver {
  static const _depth = MethodChannel('worldlens/depth');
  final _voice = FlutterTts();
  final _evidence = DepthWarningEvidence();
  final _clock = Stopwatch();
  Timer? _statusTimer;
  bool _running = false, _opening = false;
  int _generation = 0;
  Duration? _lastReliable;
  String _status = 'Ready for supervised test';
  String? _issue;
  DepthCameraFrame? _preview;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _depth.setMethodCallHandler(_onDepth);
  }

  Future<void> _onDepth(MethodCall call) async {
    if (!mounted || !_running) return;
    if (call.method == 'previewFrame') {
      setState(() => _preview = DepthCameraFrame(call.arguments as Map));
      return;
    }
    if (call.method != 'watchSample') return;
    final packet = call.arguments as Map;
    final ranges = packet['ranges'] as Int32List;
    final side = packet['side'] as int;
    final sample = forwardDepth(ranges, side);
    final now = _clock.elapsed;
    if (sample == null) {
      _evidence.observe(null, now);
      return;
    }
    _lastReliable = now;
    if (_evidence.observe(sample, now)) {
      unawaited(HapticFeedback.heavyImpact().catchError((Object _) {}));
    }
    _show(sample ? 'Surface detected nearby' : 'Depth readings active');
  }

  void _show(String status) {
    if (mounted && _status != status) setState(() => _status = status);
  }

  Future<void> _start() async {
    if (_running || _opening) return;
    final generation = ++_generation;
    _evidence.reset();
    _lastReliable = null;
    _clock
      ..reset()
      ..start();
    setState(() {
      _running = _opening = true;
      _status = 'Starting camera';
      _issue = null;
      _preview = null;
    });
    _statusTimer = Timer.periodic(const Duration(milliseconds: 500), (_) {
      if (!_running ||
          _clock.elapsed - (_lastReliable ?? Duration.zero) <
              const Duration(seconds: 3)) {
        return;
      }
      _evidence.observe(null, _clock.elapsed);
      const unavailable = 'Depth unavailable';
      if (_status == unavailable) return;
      _show(unavailable);
      if (!MediaQuery.accessibleNavigationOf(context)) {
        unawaited(
          speakReading(
            _voice,
            unavailable,
            'en',
            () => mounted && _running && generation == _generation,
          ).catchError((Object _) {}),
        );
      }
    });
    String? issue;
    try {
      await _depth.invokeMethod<void>('watch');
    } on PlatformException catch (error) {
      issue = error.message ?? 'Depth unavailable on this phone';
    } catch (_) {
      issue = 'Depth unavailable on this phone';
    } finally {
      if (mounted) {
        setState(() => _opening = false);
        if (_generation == generation) {
          _statusTimer?.cancel();
          _clock.stop();
          setState(() {
            _running = false;
            _status = issue == null ? 'Test stopped' : 'Depth unavailable';
            _issue = issue;
            _preview = null;
          });
        }
      }
    }
  }

  void _stop() {
    if (!_running) return;
    ++_generation;
    _statusTimer?.cancel();
    _clock.stop();
    if (mounted) {
      setState(() {
        _running = false;
        _status = 'Test stopped';
        _issue = null;
        _preview = null;
      });
    }
    unawaited(_voice.stop().catchError((Object _) => 0));
    unawaited(_depth.invokeMethod<void>('cancel').catchError((Object _) {}));
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.hidden ||
        state == AppLifecycleState.paused ||
        state == AppLifecycleState.detached) {
      _stop();
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _depth.setMethodCallHandler(null);
    _statusTimer?.cancel();
    if (_running) {
      unawaited(_depth.invokeMethod<void>('cancel').catchError((Object _) {}));
    }
    unawaited(_voice.stop().catchError((Object _) => 0));
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final unavailable = _status == 'Depth unavailable';
    final title = _status == 'Starting camera' && _preview != null
        ? 'Waiting for reliable depth'
        : _status;
    final String? detail =
        _issue ??
        (unavailable
            ? 'Warnings paused. In good light, aim at a visible edge and shift the phone slightly sideways.'
            : _running && _lastReliable == null
            ? 'Hold the phone forward and centre the surface you want to test.'
            : null);
    return Scaffold(
      appBar: AppBar(title: const Text('Obstacle warning test')),
      body: SafeArea(
        top: false,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
          children: [
            DepthCameraPreview(active: _running, frame: _preview),
            const SizedBox(height: 16),
            DepthStatus(
              label: title,
              detail: detail,
              icon: unavailable ? Icons.sensors_off : Icons.sensors,
            ),
            const SizedBox(height: 12),
            const Text('Supervised use only. Keep your usual mobility aid.'),
            const SizedBox(height: 16),
            FilledButton.icon(
              onPressed: _running
                  ? _stop
                  : _opening
                  ? null
                  : _start,
              icon: Icon(_running ? Icons.stop : Icons.play_arrow),
              label: Text(_running ? 'Stop test' : 'Start supervised test'),
            ),
          ],
        ),
      ),
    );
  }
}
