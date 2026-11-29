import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../api.dart';
import '../depth_reading.dart';
import '../store.dart';

import 'package:flutter_tts/flutter_tts.dart';

import '../reading_voice.dart';
import 'depth_camera_preview.dart';

class DistancePage extends StatefulWidget {
  const DistancePage({
    super.key,
    required this.store,
    this.target,
    this.startImmediately = false,
  });
  final AppStore store;
  final String? target;
  final bool startImmediately;
  @override
  State<DistancePage> createState() => _DistancePageState();
}

class _DistancePageState extends State<DistancePage>
    with WidgetsBindingObserver {
  static const channel = MethodChannel('worldlens/depth');
  final voice = FlutterTts();
  bool busy = false, _matching = false;
  DepthCameraFrame? _preview;
  String? _estimate;
  int _samples = 0;

  Future<void> _onCameraEvent(MethodCall call) async {
    if (!mounted || !busy || _matching) return;
    if (call.method == 'previewFrame') {
      setState(() => _preview = DepthCameraFrame(call.arguments as Map));
    } else if (call.method == 'measureProgress') {
      setState(() => _samples = call.arguments as int);
    }
  }

  Future<void> _readMessage() async {
    final ticket = generation;
    try {
      await voice.stop();
      if (mounted && ticket == generation) {
        await speakReading(
          voice,
          message,
          'en',
          () => mounted && ticket == generation,
        );
      }
    } catch (_) {
      /* The message remains available to TalkBack. */
    }
  }

  int generation = 0;
  String message = '';
  WorldApi? client;
  String? session;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    channel.setMethodCallHandler(_onCameraEvent);
    widget.store.addListener(_connectionChanged);
    if (widget.startImmediately && widget.target == null) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) unawaited(_measure());
      });
    }
  }

  void _connectionChanged() {
    if (busy &&
        widget.target != null &&
        (!widget.store.connected || !identical(client, widget.store.api))) {
      _cancel();
    }
  }

  Future<void> _remove(WorldApi api, String id) async {
    try {
      await api.revokeSession(id);
    } catch (_) {
      // This endpoint keeps neither images nor measurements.
    }
  }

  void _cancel() {
    generation++;
    unawaited(voice.stop().catchError((Object _) => 0));
    unawaited(channel.invokeMethod<void>('cancel').catchError((Object _) {}));
    final id = session, api = client;
    session = null;
    if (id != null && api != null) unawaited(_remove(api, id));
    if (mounted && busy) {
      setState(() {
        busy = false;
        _preview = null;
        _matching = false;
        message = 'Measurement stopped.';
      });
    }
  }

  Future<void> _measure() async {
    final target = widget.target;
    if (busy ||
        (target != null &&
            (!widget.store.connected || widget.store.streaming))) {
      return;
    }
    final ticket = ++generation;
    final api = target == null ? null : widget.store.api;
    final version = widget.store.capabilities['consent_version'];
    bool current() => mounted && ticket == generation;
    client = api;
    unawaited(voice.stop().catchError((Object _) => 0));
    setState(() {
      busy = true;
      _preview = null;
      _estimate = null;
      _samples = 0;
      _matching = false;
      message = '';
    });
    String? id;
    try {
      if (api != null) {
        if (version is! String) {
          throw ApiException('Reconnect to WorldLens and try again.');
        }
        id = await api.session();
        if (!current()) return;
        session = id;
        await api.signConsent(id, version, false);
        if (!current()) return;
      }
      final packet = await channel.invokeMapMethod<String, dynamic>(
        'capture',
        target != null,
      );
      if (!current()) return;
      if (packet == null) {
        throw ApiException('No depth reading was returned.');
      }
      final clock = Stopwatch()..start();
      final frames = (packet['samples'] as List).cast<Map>();
      final grids = [for (final frame in frames) frame['ranges'] as Int32List];
      final side = frames.first['side'] as int;
      final double? metres;
      if (target == null) {
        metres = stableCentreMetres(grids, side);
      } else {
        setState(() {
          _matching = true;
          _preview = null;
        });
        final boxes = await api!.depthBoxes(
          id!,
          target,
          frames.first['rotation'] as int,
          [for (final frame in frames) frame['jpeg'] as Uint8List],
        );
        if (!current()) return;
        metres = stableTargetMetres(boxes, grids, side);
      }
      final fresh =
          clock.elapsedMilliseconds + (packet['ageMs'] as int) <= 6000;
      setState(() {
        if (metres == null || !fresh) {
          message = target == null
              ? 'Aim at a visible edge in better light. Shift the phone slightly sideways and retry.'
              : 'Distance unavailable. Keep one object in view and try again.';
          return;
        }
        final distance = metres == metres.truncate() ? metres.toInt() : metres;
        final unit = metres == 1 ? 'metre' : 'metres';
        _estimate = 'About $distance $unit';
        final subject = target == null
            ? 'the surface you aimed at'
            : 'the $target';
        message =
            'At the time of measurement, $subject was about $distance $unit away.';
      });
    } on PlatformException catch (e) {
      if (current()) {
        setState(
          () => message = e.message ?? 'Depth unavailable on this phone.',
        );
      }
    } catch (e) {
      if (current()) {
        setState(
          () => message = e is ApiException
              ? e.message
              : target == null
              ? 'Distance unavailable. Try again.'
              : 'Distance unavailable. Check the connection and try again.',
        );
      }
    } finally {
      if (session == id) session = null;
      if (id != null && api != null) await _remove(api, id);
      if (mounted && ticket == generation) {
        setState(() {
          busy = false;
          _preview = null;
          _matching = false;
        });
        if (widget.store.settings.autoSpeak &&
            !MediaQuery.accessibleNavigationOf(context)) {
          unawaited(_readMessage());
        }
      }
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.paused ||
        state == AppLifecycleState.detached) {
      if (busy) {
        _cancel();
      } else {
        unawaited(voice.stop().catchError((Object _) => 0));
      }
    }
  }

  @override
  void dispose() {
    busy = false;
    channel.setMethodCallHandler(null);
    _cancel();
    widget.store.removeListener(_connectionChanged);
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final target = widget.target;
    final String label;
    final String detail;
    if (busy) {
      label = _matching
          ? 'Checking the object'
          : _preview == null
          ? 'Preparing measurement'
          : _preview!.tracking
          ? 'Measuring'
          : 'Waiting for tracking';
      detail = _matching
          ? 'Checking the object in three frames.'
          : _preview?.tracking == true
          ? (_samples == 0
                ? 'Centre a visible edge. Shift the phone slightly sideways if needed.'
                : 'Keep the aim point steady. $_samples of 3 depth readings.')
          : 'Aim at a visible edge and shift the phone slightly sideways.';
    } else if (_estimate != null) {
      label = _estimate!;
      detail = target == null
          ? 'Distance to the aimed surface.'
          : 'Distance to the $target.';
    } else if (message.isNotEmpty) {
      label = message == 'Measurement stopped.'
          ? 'Measurement stopped'
          : 'Distance unavailable';
      detail = message == 'Measurement stopped.'
          ? 'You can start again when ready.'
          : message;
    } else {
      label = target == null
          ? 'Ready to measure'
          : 'Measure distance to $target';
      detail = target == null
          ? 'Stand still. Centre the surface you want to measure.'
          : 'Aim at one $target. Three photos go to the server for matching with permission.';
    }
    return Scaffold(
      appBar: AppBar(title: const Text('Measure distance')),
      body: SafeArea(
        top: false,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
          children: [
            DepthCameraPreview(active: busy && !_matching, frame: _preview),
            const SizedBox(height: 16),
            DepthStatus(
              label: label,
              detail: detail,
              icon: _estimate != null
                  ? Icons.straighten
                  : Icons.center_focus_strong,
            ),
            const SizedBox(height: 16),
            FilledButton.icon(
              onPressed: busy ? _cancel : _measure,
              icon: Icon(busy ? Icons.stop : Icons.straighten),
              label: Text(
                busy
                    ? 'Stop measuring'
                    : target != null
                    ? 'Everyone agrees · measure'
                    : message.isEmpty
                    ? 'Measure distance'
                    : _estimate == null
                    ? 'Try again'
                    : 'Measure again',
              ),
            ),
            if (message.isNotEmpty && !busy)
              TextButton.icon(
                onPressed: _readMessage,
                icon: const Icon(Icons.volume_up_outlined),
                label: const Text('Read result aloud'),
              ),
          ],
        ),
      ),
    );
  }
}
