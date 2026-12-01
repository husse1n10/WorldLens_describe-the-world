import 'package:ai_describes_world/door_alert_gate.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('announces after two live detections and rearms after the door leaves view', () {
    final gate = DoorAlertGate();
    bool frame(int time, {bool closed = true, bool canSpeak = true}) =>
        gate.observe(capturedMs: time, closed: closed, canSpeak: canSpeak);
    expect(frame(0), isFalse);
    expect(frame(600, closed: false), isFalse);
    expect(frame(1200), isFalse);
    expect(frame(1800), isTrue);
    expect(frame(2400), isFalse);
    expect(frame(4000, closed: false), isFalse);
    expect(frame(4900), isFalse);
    expect(frame(5500), isTrue);
  });

  test('waits for speech availability and rejects duplicate frames', () {
    final gate = DoorAlertGate();
    expect(gate.observe(capturedMs: 1, closed: true, canSpeak: true), isFalse);
    expect(gate.observe(capturedMs: 1, closed: true, canSpeak: true), isFalse);
    expect(gate.observe(capturedMs: 550, closed: true, canSpeak: false), isFalse);
    expect(gate.observe(capturedMs: 1100, closed: true, canSpeak: true), isTrue);
    gate.reset();
    expect(gate.observe(capturedMs: 1650, closed: true, canSpeak: true), isFalse);
  });
}
