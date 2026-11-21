import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:image/image.dart' as imaging;

import 'api.dart';
import 'models.dart';
import 'finder_cue.dart';
import 'screens/distance_page.dart';
import 'store.dart';
import 'widgets.dart';

// Kept for importing legacy images; live capture uses WebRTC.
Uint8List prepareCapture(Uint8List bytes) {
  var image = imaging.decodeImage(bytes);
  if (image == null) throw ApiException('The camera image could not be read.');
  image = imaging.bakeOrientation(image);
  if (image.width > 1280 || image.height > 1280) {
    image = image.width >= image.height
        ? imaging.copyResize(image, width: 1280)
        : imaging.copyResize(image, height: 1280);
  }
  return Uint8List.fromList(imaging.encodeJpg(image, quality: 85));
}

class LivePage extends StatefulWidget {
  const LivePage({
    super.key,
    required this.store,
    required this.onAsk,
    required this.onSpeak,
    required this.onRepeat,
    required this.onStopSpeech,
  });
  final AppStore store;
  final void Function(Analysis) onAsk, onSpeak;
  final VoidCallback onRepeat, onStopSpeech;
  @override
  State<LivePage> createState() => LivePageState();
}

class LivePageState extends State<LivePage> with WidgetsBindingObserver {
  final _renderer = RTCVideoRenderer();
  final _target = TextEditingController();
  RTCPeerConnection? _peer;
  MediaStream? _media;
  Timer? _poll;
  int _generation = 0;
  bool _opening = false,
      _rendererReady = false,
      _foreground = true,
      _disposed = false;
  String? _issue;
  ScanMode _mode = ScanMode.describe;
  AppStore get store => widget.store;
  bool get finding => _mode == ScanMode.find;
  FinderCue? get currentCue => !finding || _media == null || !store.streaming || !store.consented
      ? null : FinderCue.from(store.latest, _target.text, DateTime.now());

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _poll = Timer.periodic(const Duration(seconds: 3), (_) async {
      await store.pollMemory();
      if (mounted && !store.consented && _peer != null) {
        await _stop(markServer: false);
      }
    });
  }

  void selectMode(ScanMode mode) {
    if (_opening || _media != null || store.streaming || mode == _mode) return;
    setState(() {
      _mode = mode;
      _issue = null;
    });
  }

  bool _shareWithAdmin = false;
  Future<bool> _permission() async {
    _shareWithAdmin = false;
    bool everyone = false, cloud = false;
    final needsCloud = store.capabilities['cloud_processing'] == true;
    return await showDialog<bool>(
          context: context,
          barrierDismissible: false,
          builder: (context) => StatefulBuilder(
            builder: (context, change) => AlertDialog(
              title: const Text('Ask everyone before starting'),
              content: SingleChildScrollView(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(
                      store.capabilities['consent_text'] as String? ??
                          'Only record with everyone’s explicit permission.',
                    ),
                    CheckboxListTile(
                      contentPadding: EdgeInsets.zero,
                      title: const Text('Everyone present explicitly agrees.'),
                      value: everyone,
                      onChanged: (v) => change(() => everyone = v!),
                    ),
                    if (store.cloudAccount) CheckboxListTile(
                      contentPadding: EdgeInsets.zero,
                      title: const Text('Also share this session with a dashboard administrator'),
                      subtitle: const Text('Includes the protected live view and its recent memory.'),
                      value: _shareWithAdmin,
                      onChanged: (v) => change(() => _shareWithAdmin = v == true),
                    ),
                    if (needsCloud)
                      CheckboxListTile(
                        contentPadding: EdgeInsets.zero,
                        title: const Text(
                          'They also agree to sending covered frames to Hugging Face cloud AI.',
                        ),
                        value: cloud,
                        onChanged: (v) => change(() => cloud = v!),
                      ),
                  ],
                ),
              ),
              actions: [
                TextButton(
                  onPressed: () => Navigator.pop(context, false),
                  child: const Text('No / unsure'),
                ),
                FilledButton(
                  onPressed: everyone && (!needsCloud || cloud)
                      ? () => Navigator.pop(context, true)
                      : null,
                  child: const Text('They agree — start'),
                ),
              ],
            ),
          ),
        ) ??
        false;
  }

  Future<void> _start() async {
    if (_opening || _peer != null) return;
    FocusManager.instance.primaryFocus?.unfocus();
    final ticket = ++_generation;
    setState(() {
      _opening = true;
      _issue = null;
    });
    try {
      if (_mode == ScanMode.find && _target.text.trim().isEmpty) {
        throw ApiException('Enter an object to find.');
      }
      if (!await _permission()) {
        await store.revokeSession();
        return;
      }
      if (!mounted || !_foreground || ticket != _generation) return;
      await store.grantSession(shareWithAdmin: _shareWithAdmin);
      if (!mounted || !_foreground || ticket != _generation) {
        await store.stopSession();
        return;
      }
      final ice = store.capabilities['webrtc_turn'] == true
          ? await store.api.ice(store.sessionId!)
          : <String, dynamic>{'iceServers': []};
      if (!mounted || !_foreground || ticket != _generation) return;
      if (!_rendererReady) {
        await _renderer.initialize();
        _rendererReady = true;
      }
      final media = await navigator.mediaDevices.getUserMedia({
        'audio': false,
        'video': {
          'facingMode': 'environment',
          'width': 640,
          'height': 480,
          'frameRate': 10,
        },
      });
      if (!mounted || !_foreground || ticket != _generation) {
        for (final track in media.getTracks()) {
          await track.stop();
        }
        await media.dispose();
        return;
      }
      _media = media;
      _renderer.srcObject = media;
      final peer = await createPeerConnection(ice);
      if (!mounted || !_foreground || ticket != _generation) {
        await peer.close();
        return;
      }
      _peer = peer;
      peer.onConnectionState = (connection) {
        if (!mounted || _peer != peer) return;
        if (connection == RTCPeerConnectionState.RTCPeerConnectionStateFailed ||
            connection ==
                RTCPeerConnectionState.RTCPeerConnectionStateDisconnected) {
          setState(
            () => _issue = 'Live camera disconnected. Check your connection and start again.',
          );
          unawaited(_stop());
        }
      };
      for (final track in media.getVideoTracks()) {
        await peer.addTrack(track, media);
      }
      final gathered = Completer<void>();
      peer.onIceGatheringState = (value) {
        if (value == RTCIceGatheringState.RTCIceGatheringStateComplete &&
            !gathered.isCompleted) {
          gathered.complete();
        }
      };
      await peer.setLocalDescription(await peer.createOffer());
      if (peer.iceGatheringState !=
          RTCIceGatheringState.RTCIceGatheringStateComplete) {
        await gathered.future.timeout(const Duration(seconds: 15));
      }
      final description = await peer.getLocalDescription();
      final answer = await store.api.offer(
        store.sessionId!,
        description!.sdp!,
        ScanRequest(
          mode: _mode,
          target: _mode == ScanMode.find ? _target.text.trim() : '',
        ),
      );
      if (!mounted || !_foreground || ticket != _generation) return;
      await peer.setRemoteDescription(
        RTCSessionDescription(
          answer['sdp'] as String,
          answer['type'] as String,
        ),
      );
      if (!mounted || !_foreground || ticket != _generation) return;
      store.streaming = true;
      if (mounted) setState(() {});
    } catch (e) {
      if (mounted) setState(() => _issue = AppStore.friendly(e));
      await _stop();
    } finally {
      if (mounted && !_disposed) setState(() => _opening = false);
    }
  }

  Future<void> _stop({bool markServer = true, bool notify = true}) async {
    ++_generation;
    if (notify) widget.onStopSpeech();
    final media = _media, peer = _peer;
    _media = null;
    _peer = null;
    if (_rendererReady) _renderer.srcObject = null;
    for (final track in media?.getTracks() ?? <MediaStreamTrack>[]) {
      await track.stop();
    }
    await media?.dispose();
    await peer?.close();
    store.streaming = false;
    if (markServer) {
      try {
        await store.stopSession();
      } catch (e) {
        store.report(e);
      }
    }
    if (mounted && !_disposed) setState(() => _opening = false);
  }

  Future<void> _revoke() async {
    await _stop(markServer: false);
    await store.revokeSession();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _foreground =
        state == AppLifecycleState.resumed ||
        state == AppLifecycleState.inactive;
    if (!_foreground) unawaited(_stop());
  }

  @override
  void dispose() {
    _disposed = true;
    _poll?.cancel();
    _target.dispose();
    WidgetsBinding.instance.removeObserver(this);
    unawaited(
      _stop(notify: false).whenComplete(() async {
        if (_rendererReady) await _renderer.dispose();
      }),
    );
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final live = _media != null;
    final finding = _mode == ScanMode.find;
    return ListView(
      padding: const EdgeInsets.all(20),
      children: [
        Section(
          finding ? 'Find an object' : 'Describe surroundings',
          subtitle: finding
              ? 'Hear where an object appears in the camera view.'
              : 'Live video with permission. Short answers from recent memory.',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (finding) ...[
                TextField(
                  controller: _target,
                  enabled: !live && !_opening,
                  maxLength: 80,
                  decoration: const InputDecoration(
                    labelText: 'Object to find',
                  ),
                ),
                if (!live && !_opening) Wrap(spacing: 8, children: [
                  for (final name in ['Chair', 'Backpack', 'Cup'])
                    ActionChip(label: Text(name), onPressed: () => setState(() => _target.text = name.toLowerCase())),
                ]),
                if (defaultTargetPlatform == TargetPlatform.android &&
                    store.capabilities['depth_target_matching'] == true && !live && !_opening)
                  OutlinedButton.icon(icon: const Icon(Icons.straighten),
                    label: const Text('Measure distance · experimental'),
                    onPressed: () {
                      final name = _target.text.trim();
                      if (name.isEmpty) {setState(() => _issue = 'Choose an object first.'); return;}
                      Navigator.push(context, MaterialPageRoute<void>(
                        builder: (_) => DistancePage(store: store, target: name)));
                    }),
                const SizedBox(height: 12),
              ],
              if (live && finding)
                InfoCard(color: const Color(0xFFE5F4EB), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Semantics(header: true, child: const Text('Object position', style: TextStyle(fontWeight: FontWeight.bold))),
                  Semantics(liveRegion: !store.settings.autoSpeak, child: Text(currentCue?.text ?? 'Waiting for a fresh view.', style: Theme.of(context).textTheme.titleLarge)),
                  OutlinedButton.icon(onPressed: currentCue == null ? null : widget.onRepeat,
                    icon: const Icon(Icons.replay), label: const Text('Repeat position')),
                ])),
              if (live && _rendererReady)
                AspectRatio(
                  aspectRatio: 4 / 3,
                  child: ClipRRect(
                    borderRadius: BorderRadius.circular(22),
                    child: ColoredBox(
                      color: ink,
                      child: RTCVideoView(
                        _renderer,
                        objectFit:
                            RTCVideoViewObjectFit.RTCVideoViewObjectFitContain,
                      ),
                    ),
                  ),
                )
              else
                InfoCard(
                  child: Row(
                    children: [
                      const Icon(
                        Icons.videocam_off_outlined,
                        size: 28,
                        color: teal,
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Text(
                          _opening ? 'Connecting…' : 'Camera is stopped',
                          style: Theme.of(context).textTheme.titleMedium,
                        ),
                      ),
                    ],
                  ),
                ),
              const SizedBox(height: 12),
              if (_issue != null)
                Text(_issue!, style: const TextStyle(color: Colors.red)),
              const SizedBox(height: 12),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  FilledButton.icon(
                    onPressed:
                        _opening || !store.connected || store.settings.demo
                        ? null
                        : live
                        ? _stop
                        : _start,
                    icon: Icon(live ? Icons.stop : Icons.videocam_outlined),
                    label: Text(
                      live ? 'Stop live camera' : 'Start live camera',
                    ),
                  ),
                  OutlinedButton(
                    onPressed: store.sessionId == null ? null : _revoke,
                    child: const Text(
                      'Someone said no\nStop & delete',
                      textAlign: TextAlign.center,
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              const Text(
                'The phone preview is local. The server covers detected faces before analysis and storage. Detection can miss people.',
              ),
              if (store.settings.demo)
                OutlinedButton(
                  onPressed: store.loadExample,
                  child: const Text('Load labelled example'),
                ),
              const SizedBox(height: 12),
              DropdownButtonFormField<ScanMode>(
                isExpanded: true,
                initialValue: _mode,
                decoration: const InputDecoration(labelText: 'Capture mode'),
                items: const [
                  DropdownMenuItem(
                    value: ScanMode.describe,
                    child: Text('Describe'),
                  ),
                  DropdownMenuItem(
                    value: ScanMode.read,
                    child: Text('Read text'),
                  ),
                  DropdownMenuItem(
                    value: ScanMode.find,
                    child: Text('Find an object'),
                  ),
                ],
                onChanged: live || _opening
                    ? null
                    : (mode) => selectMode(mode!),
              ),
              const SizedBox(height: 12),
              Text(
                'Useful frames expire after ${store.capabilities['retention_minutes'] ?? 15} minutes, including bookmarks. No full video is recorded.',
              ),
            ],
          ),
        ),
        Section(
          'Latest observation',
          subtitle: 'From the most recent completed frame.',
          child: store.latest == null
              ? const EmptyState(
                  icon: Icons.image_outlined,
                  title: 'Waiting for a useful frame',
                  detail: 'Aim at a well-lit sign or object and hold the camera steady. AI can take several seconds.',
                )
              : ResultCard(
                  analysis: store.latest!,
                  onSave: store.latest!.isExample
                      ? null
                      : () => store.toggleSaved(store.latest!),
                  onSpeak: store.voiceOutput && !store.latest!.isExample
                      ? () => widget.onSpeak(store.latest!)
                      : null,
                  onAsk: () => widget.onAsk(store.latest!),
                ),
        ),
        const Text(
          'Research prototype. It cannot judge whether a route is safe. Use your usual mobility aid.',
        ),
      ],
    );
  }
}
