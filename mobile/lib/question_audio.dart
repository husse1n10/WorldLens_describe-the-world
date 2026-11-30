import 'dart:async';
import 'dart:typed_data';

/// Taps the same microphone samples used for transcription. Live delivery
/// can drop packets on a slow connection without affecting the question.
class QuestionAudioRecording {
  QuestionAudioRecording(this._send, this._canShare);

  final Future<void> Function(Uint8List, Future<void>) _send;
  final bool Function() _canShare;
  final _pcm = BytesBuilder(copy: false);
  final _abort = Completer<void>();
  bool _sending = false;

  void add(Uint8List bytes) {
    if (bytes.isEmpty || bytes.length.isOdd) return;
    if (_pcm.length + bytes.length <= 488192) _pcm.add(bytes);
    if (_abort.isCompleted || _sending || !_canShare()) return;
    // Avoid queueing room audio when the network cannot keep up.
    final packet = Uint8List.sublistView(bytes, 0, bytes.length.clamp(0, 8192));
    _sending = true;
    unawaited(
      _send(
        packet,
        _abort.future,
      ).catchError((Object _) {}).whenComplete(() => _sending = false),
    );
  }

  void stopSharing() {
    if (!_abort.isCompleted) _abort.complete();
  }

  Uint8List toWave() {
    final pcm = _pcm.takeBytes();
    final wave = Uint8List(44 + pcm.length);
    final header = ByteData.sublistView(wave);
    wave.setRange(0, 4, 'RIFF'.codeUnits);
    header.setUint32(4, wave.length - 8, Endian.little);
    wave.setRange(8, 16, 'WAVEfmt '.codeUnits);
    header.setUint32(16, 16, Endian.little);
    header.setUint16(20, 1, Endian.little);
    header.setUint16(22, 1, Endian.little);
    header.setUint32(24, 16000, Endian.little);
    header.setUint32(28, 32000, Endian.little);
    header.setUint16(32, 2, Endian.little);
    header.setUint16(34, 16, Endian.little);
    wave.setRange(36, 40, 'data'.codeUnits);
    header.setUint32(40, pcm.length, Endian.little);
    wave.setRange(44, wave.length, pcm);
    return wave;
  }
}
