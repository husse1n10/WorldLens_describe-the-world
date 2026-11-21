import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../api.dart';
import '../depth_reading.dart';
import '../store.dart';
import '../widgets.dart';

import 'package:flutter_tts/flutter_tts.dart';

import '../reading_voice.dart';

class DistancePage extends StatefulWidget {
  const DistancePage({super.key, required this.store, required this.target});
  final AppStore store;
  final String target;
  @override
  State<DistancePage> createState() => _DistancePageState();
}

class _DistancePageState extends State<DistancePage>
    with WidgetsBindingObserver {
  static const channel = MethodChannel('worldlens/depth');
  final voice = FlutterTts();
  bool busy = false;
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
    widget.store.addListener(_connectionChanged);
  }

  void _connectionChanged() {
    if (busy &&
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
        message = 'Measurement stopped.';
      });
    }
  }

  Future<void> _measure() async {
    if (busy || !widget.store.connected || widget.store.streaming) return;
    final ticket = ++generation, api = widget.store.api;
    final version = widget.store.capabilities['consent_version'];
    bool current() => mounted && ticket == generation;
    client = api;
    unawaited(voice.stop().catchError((Object _) => 0));
    setState(() {
      busy = true;
      message = 'Aim at one ${widget.target}. Gathering depth readings…';
    });
    String? id;
    try {
      if (version is! String) {
        throw ApiException('Reconnect to WorldLens and try again.');
      }
      id = await api.session();
      if (!current()) return;
      session = id;
      await api.signConsent(id, version, false);
      if (!current()) return;
      final packet = await channel.invokeMapMethod<String, dynamic>('capture');
      final clock = Stopwatch()..start();
      if (!current() || packet == null) return;
      final frames = (packet['samples'] as List).cast<Map>();
      setState(
        () => message = 'Checking that all three views show the same object…',
      );
      final boxes = await api.depthBoxes(
        id,
        widget.target,
        frames.first['rotation'] as int,
        [for (final frame in frames) frame['jpeg'] as Uint8List],
      );
      if (!current()) return;
      final meters = stableTargetMetres(boxes, [
        for (final frame in frames) frame['ranges'] as Int32List,
      ], frames.first['side'] as int);
      final fresh =
          clock.elapsedMilliseconds + (packet['ageMs'] as int) <= 6000;
      setState(
        () => message = meters == null || !fresh
            ? 'Distance unavailable. Keep one object in view and try again.'
            : 'In this capture, the ${widget.target} was about ${meters == meters.truncate() ? meters.toInt() : meters} ${meters == 1 ? "metre" : "metres"} away.',
      );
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
              : 'Distance unavailable. Check the connection and try again.',
        );
      }
    } finally {
      if (session == id) session = null;
      if (id != null) await _remove(api, id);
      if (mounted && ticket == generation) {
        setState(() => busy = false);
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
    _cancel();
    widget.store.removeListener(_connectionChanged);
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Measure distance')),
    body: ListView(
      padding: const EdgeInsets.all(20),
      children: [
        Section(
          'Distance to ${widget.target}',
          subtitle: 'Experimental · stationary use',
          child: const InfoCard(
            child: Text(
              'Stand still and aim at one object. With permission from everyone in view, WorldLens takes three photos. The server covers detected faces and matches the object. These photos are discarded. Depth stays on this phone.',
            ),
          ),
        ),
        FilledButton.icon(
          onPressed: busy ? _cancel : _measure,
          icon: Icon(busy ? Icons.stop : Icons.straighten),
          label: Text(busy ? 'Stop measuring' : 'Everyone agrees · measure'),
        ),
        if (message.isNotEmpty && !busy)
          OutlinedButton.icon(
            onPressed: _readMessage,
            icon: const Icon(Icons.volume_up_outlined),
            label: const Text('Read result aloud'),
          ),
        if (message.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 16),
            child: Semantics(
              liveRegion: true,
              child: InfoCard(child: Text(message)),
            ),
          ),
      ],
    ),
  );
}
