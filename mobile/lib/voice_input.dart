import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:path_provider/path_provider.dart';
import 'package:record/record.dart';

import 'api.dart';
import 'models.dart';
import 'question_audio.dart';
import 'store.dart';

enum VoiceInputPhase { idle, openingMicrophone, listening, processing }

/// Push-to-talk only. No background microphone or automatic command execution
/// after the page, app lifecycle or backend settings change.
class VoiceInputButton extends StatefulWidget {
  const VoiceInputButton({
    super.key,
    required this.store,
    required this.onTranscript,
    this.onActivity,
    this.onPhase,
    this.onSubmitted,
    this.onTranscribed,
    this.beforeRecording,
    this.onError,
    this.holdToTalk = false,
    this.liveCamera = false,
    this.shareQuestionAudio = false,
    this.speaking = false,
    this.label,
    this.enabled = true,
  });
  final AppStore store;
  final bool enabled;
  final Future<void> Function(VoiceTranscript) onTranscript;
  final ValueChanged<bool>? onActivity;
  final ValueChanged<VoiceInputPhase>? onPhase;
  final VoidCallback? onSubmitted;
  final ValueChanged<Duration>? onTranscribed;
  final VoidCallback? beforeRecording;
  final Future<void> Function(Object)? onError;
  final bool holdToTalk, liveCamera, speaking, shareQuestionAudio;
  final String? label;
  @override
  State<VoiceInputButton> createState() => VoiceInputButtonState();
}

class VoiceInputButtonState extends State<VoiceInputButton>
    with WidgetsBindingObserver {
  AudioRecorder? _recorder;
  Timer? _limit;
  StreamSubscription<Amplitude>? _levels;
  StreamSubscription<Uint8List>? _audioStream;
  QuestionAudioRecording? _questionAudio;
  String? _path, _objectSearchLanguage;
  bool _recording = false, _working = false, _foreground = true;
  bool _held = false, _usingHold = false, _requestingPermission = false;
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

  bool get _canStart =>
      _foreground &&
      !_working &&
      !_recording &&
      widget.enabled &&
      widget.store.voiceInput &&
      !widget.store.busy &&
      !widget.store.asking;

  bool get capturing => _recording || _requestingPermission || _starting;
  bool _starting = false;

  bool beginHold({bool objectSearch = false}) {
    if (!_canStart || _starting) return false;
    unawaited(_start(hold: true, objectSearch: objectSearch));
    return true;
  }

  void cancelHold() {
    _held = false;
    if (_usingHold) _cancelCapture();
  }

  void toggleRecording({bool objectSearch = false}) {
    if (_recording) {
      if (!_usingHold) unawaited(_finish());
    } else {
      unawaited(_start(objectSearch: objectSearch));
    }
  }

  void endHold() {
    _held = false;
    if (_usingHold) unawaited(_finish());
  }

  Future<void> _start({bool hold = false, bool objectSearch = false}) async {
    if (!_canStart) return;
    _objectSearchLanguage = objectSearch ? widget.store.objectSearchVoiceLanguage : null;
    _starting = true;
    _usingHold = _held = hold;
    final ticket = ++_generation;
    final settings = widget.store.settings;
    setState(() => _working = true);
    widget.beforeRecording?.call();
    widget.onActivity?.call(true);
    widget.onPhase?.call(VoiceInputPhase.openingMicrophone);
    try {
      _recorder ??= AudioRecorder();
      _requestingPermission = true;
      final permitted = await _recorder!.hasPermission();
      _requestingPermission = false;
      if (!permitted) {
        throw ApiException('Allow microphone access or use a typed command.');
      }
      if (!mounted ||
          !_foreground ||
          ticket != _generation ||
          (hold && !_held)) {
        return;
      }
      final session = widget.store.sessionId;
      if (widget.shareQuestionAudio && session != null) {
        final api = widget.store.api;
        final stream = await _recorder!.startStream(
          const RecordConfig(
            encoder: AudioEncoder.pcm16bits,
            sampleRate: 16000,
            numChannels: 1,
            streamBufferSize: 4096,
          ),
        );
        if (!mounted || !_foreground || ticket != _generation || (hold && !_held)) {
          await _recorder!.cancel();
          return;
        }
        final audio = QuestionAudioRecording(
          (bytes, abort) => api.pushQuestionAudio(session, bytes, abort),
          () => mounted && _foreground && _recording && ticket == _generation &&
              widget.shareQuestionAudio && identical(settings, widget.store.settings) &&
              widget.store.streaming && widget.store.consented && session == widget.store.sessionId,
        );
        _questionAudio = audio;
        _audioStream = stream.listen(audio.add, onError: (Object _) {});
      } else {
        final directory = await getTemporaryDirectory();
        if (!mounted || !_foreground || ticket != _generation || (hold && !_held)) {
          return;
        }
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
      }
      if (!mounted ||
          !_foreground ||
          ticket != _generation ||
          (hold && !_held) ||
          !identical(settings, widget.store.settings)) {
        await _recorder!.cancel();
        await _clearQuestionAudio();
        await _removeFile();
        return;
      }
      setState(() => _recording = true);
      widget.onPhase?.call(VoiceInputPhase.listening);
      if (widget.holdToTalk) {
        unawaited(HapticFeedback.mediumImpact().catchError((Object _) {}));
      }
      if (objectSearch && !hold) {
        DateTime? lastSpeech;
        _levels = _recorder!
            .onAmplitudeChanged(const Duration(milliseconds: 200))
            .listen((level) {
              if (!_recording) return;
              final now = DateTime.now();
              if (level.current > -38) lastSpeech = now;
              if (lastSpeech != null &&
                  now.difference(lastSpeech!).inMilliseconds > 1000) {
                unawaited(_finish());
              }
            }, onError: (Object _) {});
      }
      _limit = Timer(const Duration(seconds: 15), _finish);
    } catch (e) {
      if (mounted && _foreground && ticket == _generation) {
        await _report(e);
      }
    } finally {
      _starting = false;
      _requestingPermission = false;
      if (mounted) {
        setState(() => _working = false);
        if (!_recording) {
          widget.onActivity?.call(false);
          widget.onPhase?.call(VoiceInputPhase.idle);
        }
      }
    }
  }

  Future<void> _finish() async {
    if (!_recording) return;
    _limit?.cancel();
    unawaited(_levels?.cancel());
    _levels = null;
    final questionAudio = _questionAudio;
    questionAudio?.stopSharing();
    if (widget.holdToTalk) {
      unawaited(HapticFeedback.selectionClick().catchError((Object _) {}));
    }
    final ticket = ++_generation;
    final settings = widget.store.settings;
    final api = widget.store.api;
    final session = widget.store.sessionId;
    setState(() {
      _recording = false;
      _working = true;
    });
    widget.onSubmitted?.call();
    widget.onPhase?.call(VoiceInputPhase.processing);
    try {
      final path = await _recorder!.stop();
      if (path == null && questionAudio == null) {
        throw ApiException('No recording was captured.');
      }
      if (!mounted ||
          !_foreground ||
          ticket != _generation ||
          session == null ||
          session != widget.store.sessionId) {
        return;
      }
      final bytes = questionAudio?.toWave() ?? await File(path!).readAsBytes();
      if (questionAudio != null && bytes.length == 44) {
        throw ApiException('No recording was captured.');
      }
      if (!mounted || !_foreground || ticket != _generation) return;
      final objectSearchLanguage = _objectSearchLanguage;
      final transcription = Stopwatch()..start();
      final transcript = await api.transcribe(
        bytes,
        sessionId: session,
        fallbackLanguage: objectSearchLanguage ?? widget.store.voiceQuestionFallback,
        detectLanguage: objectSearchLanguage == null &&
            widget.store.detectVoiceQuestionLanguage,
        azureSpeech: widget.store.useAzureSpeech,
      );
      transcription.stop();
      if (!mounted ||
          !_foreground ||
          ticket != _generation ||
          session != widget.store.sessionId ||
          !identical(settings, widget.store.settings)) {
        return;
      }
      if (objectSearchLanguage == null) {
        widget.store.rememberVoiceQuestionLanguage(transcript.language);
      }
      widget.onTranscribed?.call(transcription.elapsed);
      await widget.onTranscript(transcript);
    } catch (e) {
      if (mounted &&
          _foreground &&
          ticket == _generation &&
          identical(settings, widget.store.settings)) {
        await _report(e);
      }
    } finally {
      await _clearQuestionAudio();
      await _removeFile();
      if (mounted) {
        setState(() => _working = false);
        widget.onActivity?.call(false);
        widget.onPhase?.call(VoiceInputPhase.idle);
      }
    }
  }

  Future<void> _clearQuestionAudio() async {
    _questionAudio?.stopSharing();
    _questionAudio = null;
    final subscription = _audioStream;
    _audioStream = null;
    await subscription?.cancel();
  }

  Future<void> _report(Object error) async {
    final onError = widget.onError;
    if (onError != null) {
      await onError(error);
    } else {
      widget.store.report(error);
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _foreground =
        state == AppLifecycleState.resumed ||
        (_requestingPermission && state == AppLifecycleState.inactive);
    if (!_foreground) _cancelCapture();
  }

  void _cancelCapture() {
    ++_generation;
    _limit?.cancel();
    unawaited(_levels?.cancel());
    _levels = null;
    unawaited(_clearQuestionAudio());
    if (!_recording) return;
    setState(() {
      _recording = false;
      _working = true;
    });
    unawaited(
      _recorder!.cancel().catchError((Object _) {}).whenComplete(() async {
        await _removeFile();
        if (mounted) {
          setState(() => _working = false);
          widget.onActivity?.call(false);
          widget.onPhase?.call(VoiceInputPhase.idle);
        }
      }),
    );
  }

  @override
  void dispose() {
    ++_generation;
    _foreground = false;
    _limit?.cancel();
    unawaited(_levels?.cancel());
    _levels = null;
    unawaited(_clearQuestionAudio());
    WidgetsBinding.instance.removeObserver(this);
    final recorder = _recorder;
    if (recorder != null) {
      unawaited(
        recorder
            .cancel()
            .catchError((Object _) {})
            .whenComplete(recorder.dispose)
            .whenComplete(_removeFile),
      );
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final words = widget.store.words;
    final french = widget.store.settings.language == 'fr';
    if (widget.liveCamera) {
      final label = _recording
          ? (_usingHold ? 'Release to send' : 'Send question')
          : widget.speaking
          ? 'Speaking…'
          : _starting
          ? 'Opening microphone…'
          : _working
          ? 'Thinking…'
          : widget.label ?? 'Ask a question';
      return FilledButton.icon(
        style: FilledButton.styleFrom(
          minimumSize: const Size(0, 68),
          backgroundColor: const Color(0xffffdc59),
          disabledBackgroundColor: const Color(0xff273f58),
          foregroundColor: const Color(0xff0b1524),
          disabledForegroundColor: Colors.white,
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
          textStyle: const TextStyle(fontSize: 19, fontWeight: FontWeight.w800),
        ),
        onPressed: _recording && !_usingHold
            ? _finish
            : _canStart
            ? toggleRecording
            : null,
        icon: Icon(_recording ? Icons.send_rounded : Icons.mic_none),
        label: Text(label, textAlign: TextAlign.center),
      );
    }
    return OutlinedButton.icon(
      style: widget.holdToTalk
          ? OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(104))
          : null,
      onPressed: _recording
          ? _finish
          : _canStart
          ? toggleRecording
          : null,
      icon: Icon(_recording ? Icons.stop_circle_outlined : Icons.mic_none),
      label: Text(
        _recording
            ? widget.holdToTalk
                  ? (_usingHold
                        ? (french
                              ? 'Écoute. Relâchez pour envoyer.'
                              : 'Listening. Release to send.')
                        : (french
                              ? 'Écoute. Activez de nouveau pour envoyer.'
                              : 'Listening. Activate again to send.'))
                  : '${words.get('recording')} · 15s'
            : _working
            ? words.get('transcribing')
            : widget.label ?? words.get('voice'),
      ),
    );
  }
}
