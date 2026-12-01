import 'package:ai_describes_world/emergency_button.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  testWidgets('SOS sends once after two seconds and cancels on early release', (
    tester,
  ) async {
    var alerts = 0;
    await tester.pumpWidget(
      MaterialApp(
        home: Center(
          child: EmergencyButton(onSend: () async {
            alerts++;
            return true;
          }),
        ),
      ),
    );

    final target = tester.getCenter(find.text('SOS'));
    final shortPress = await tester.startGesture(target);
    await tester.pump(const Duration(milliseconds: 1999));
    expect(alerts, 0);
    await shortPress.up();
    await tester.pump(const Duration(milliseconds: 100));
    expect(alerts, 0);

    final held = await tester.startGesture(target);
    await tester.pump(const Duration(seconds: 2));
    expect(alerts, 1);
    await tester.pump(const Duration(seconds: 2));
    expect(alerts, 1);
    await held.up();
  });
}
