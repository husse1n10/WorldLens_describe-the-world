import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:path_provider/path_provider.dart';
import 'package:record/record.dart';

import 'api.dart';
import 'store.dart';

/// Push-to-talk only. No background microphone or automatic command execution
/// after the page, app lifecycle or backend settings change.
class VoiceInputButton extends StatefulWidget {
  const VoiceInputButton({
    super.key,
    required this.store,
    required this.onTranscript,
    this.onActivity,
    this.beforeRecording,
    this.label,
    this.enabled = true,
  });
  final AppStore store;
  final bool enabled;
  final Future<void> Function(String) onTranscript;
  final ValueChanged<bool>? onActivity;
  final VoidCallback? beforeRecording;
  final String? label;
  @override
  State<VoiceInputButton> createState() => _VoiceInputButtonState();
}

class _VoiceInputButtonState extends State<VoiceInputButton>
    with WidgetsBindingObserver {
  AudioRecorder? _recorder;
  Timer? _limit;
  String? _path;
  bool _recording = false, _working = false, _foreground = true;
  int _generation = 0;
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  Future<void> _removeFile() async {
    final path = _path;
    _path = null;
    if (path != null) {
      try {
        await File(path).delete();
      } catch (_) {
        /* Already removed. */
      }
    }
  }

  Future<void> _start() async {
    if (_working || _recording || !widget.store.voiceInput) return;
    final ticket = ++_generation;
    final settings = widget.store.settings;
    setState(() => _working = true);
    widget.beforeRecording?.call();
    widget.onActivity?.call(true);
    try {
      _recorder ??= AudioRecorder();
      if (!await _recorder!.hasPermission()) {
        throw ApiException('Allow microphone access or use a typed command.');
      }
      if (!mounted || !_foreground || ticket != _generation) return;
      final directory = await getTemporaryDirectory();
      if (!mounted || !_foreground || ticket != _generation) return;
      _path =
          '${directory.path}/world_command_${DateTime.now().microsecondsSinceEpoch}.wav';
      await _recorder!.start(
        const RecordConfig(
          encoder: AudioEncoder.wav,
          sampleRate: 16000,
          numChannels: 1,
        ),
        path: _path!,
      );
      if (!mounted ||
          !_foreground ||
          ticket != _generation ||
          !identical(settings, widget.store.settings)) {
        await _recorder!.cancel();
        await _removeFile();
        return;
      }
      setState(() => _recording = true);
      _limit = Timer(const Duration(seconds: 15), _finish);
    } catch (e) {
      if (mounted && ticket == _generation) widget.store.report(e);
    } finally {
      if (mounted) {
        setState(() => _working = false);
        if (!_recording) widget.onActivity?.call(false);
      }
    }
  }

  Future<void> _finish() async {
    if (!_recording) return;
    _limit?.cancel();
    final ticket = ++_generation;
    final settings = widget.store.settings;
    final api = widget.store.api;
    setState(() {
      _recording = false;
      _working = true;
    });
    try {
      final path = await _recorder!.stop();
      if (path == null) throw ApiException('No recording was captured.');
      if (!mounted || !_foreground || ticket != _generation) return;
      final bytes = await File(path).readAsBytes();
      if (!mounted || !_foreground || ticket != _generation) return;
      final transcript = await api.transcribe(
        bytes,
        sessionId: widget.store.sessionId!,
      );
      if (!mounted ||
          !_foreground ||
          ticket != _generation ||
          !identical(settings, widget.store.settings)) {
        return;
      }
      await widget.onTranscript(transcript);
    } catch (e) {
      if (mounted &&
          _foreground &&
          ticket == _generation &&
          identical(settings, widget.store.settings)) {
        widget.store.report(e);
      }
    } finally {
      await _removeFile();
      if (mounted) {
        setState(() => _working = false);
        widget.onActivity?.call(false);
      }
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _foreground = state == AppLifecycleState.resumed;
    if (!_foreground) {
      ++_generation;
      _limit?.cancel();
      if (_recording) {
        unawaited(_recorder!.cancel().whenComplete(_removeFile));
        setState(() => _recording = false);
        widget.onActivity?.call(false);
      }
    }
  }

  @override
  void dispose() {
    ++_generation;
    _foreground = false;
    _limit?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    final recorder = _recorder;
    if (recorder != null) {
      unawaited(
        recorder
            .cancel()
            .whenComplete(recorder.dispose)
            .whenComplete(_removeFile),
      );
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final words = widget.store.words;
    return OutlinedButton.icon(
      onPressed: _recording
          ? _finish
          : _working ||
                !widget.enabled ||
                !widget.store.voiceInput ||
                widget.store.busy ||
                widget.store.asking
          ? null
          : _start,
      icon: Icon(_recording ? Icons.stop_circle_outlined : Icons.mic_none),
      label: Text(
        _recording
            ? '${words.get('recording')} · 15s'
            : _working
            ? words.get('transcribing')
            : widget.label ?? words.get('voice'),
      ),
    );
  }
}
