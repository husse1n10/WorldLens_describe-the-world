import 'dart:async';
import 'dart:typed_data';

import 'package:ai_describes_world/question_audio.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test(
    'live sharing is bounded and transcription keeps the same samples',
    () async {
      var allowed = false;
      final packets = <Uint8List>[];
      final request = Completer<void>();
      Future<void>? stopSignal;
      final recording = QuestionAudioRecording((bytes, abort) {
        packets.add(bytes);
        stopSignal = abort;
        return request.future;
      }, () => allowed);

      recording.add(Uint8List.fromList([1, 2]));
      expect(packets, isEmpty);
      allowed = true;
      recording.add(Uint8List.fromList([3, 4]));
      recording.add(Uint8List.fromList([5, 6]));
      expect(packets.single, [3, 4]);

      recording.stopSharing();
      await stopSignal;
      request.complete();
      await Future<void>.delayed(Duration.zero);
      recording.add(Uint8List.fromList([7, 8]));
      expect(packets, hasLength(1));

      final wave = recording.toWave();
      expect(String.fromCharCodes(wave.take(4)), 'RIFF');
      final header = ByteData.sublistView(wave);
      expect(header.getUint16(22, Endian.little), 1);
      expect(header.getUint32(24, Endian.little), 16000);
      expect(header.getUint32(40, Endian.little), 8);
      expect(wave.skip(44), [1, 2, 3, 4, 5, 6, 7, 8]);
    },
  );
}
