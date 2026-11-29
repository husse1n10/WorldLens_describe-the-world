import 'dart:async';
import 'dart:convert';

import 'package:audioplayers/audioplayers.dart';

/// Plays optional server audio while an answer or reading remains current.
class ServerSpeech {
  AudioPlayer? _player;
  Completer<void>? _stopped;

  Future<bool> play(
    String? audio,
    bool Function() active, {
    void Function()? onStarted,
  }) async {
    if (audio == null || audio.isEmpty || !active()) return false;
    StreamSubscription<void>? completion;
    final stopped = Completer<void>();
    _stopped = stopped;
    try {
      final bytes = base64Decode(audio);
      final player = _player ??= AudioPlayer();
      final finished = Completer<void>();
      completion = player.onPlayerComplete
          .take(1)
          .listen((_) => finished.complete());
      await player
          .play(BytesSource(bytes, mimeType: 'audio/wav'))
          .timeout(const Duration(seconds: 3));
      if (!active() || stopped.isCompleted) return false;
      onStarted?.call();
      await Future.any([finished.future, stopped.future])
          .timeout(const Duration(seconds: 90));
      return true;
    } catch (_) {
      if (identical(_stopped, stopped)) await stop();
      return false;
    } finally {
      if (identical(_stopped, stopped)) _stopped = null;
      await completion?.cancel();
    }
  }

  Future<void> stop() async {
    final stopped = _stopped;
    _stopped = null;
    if (stopped != null && !stopped.isCompleted) stopped.complete();
    try {
      await _player?.stop();
    } catch (_) {
      // Device speech remains available.
    }
  }

  Future<void> dispose() async {
    await stop();
    await _player?.dispose();
  }
}
