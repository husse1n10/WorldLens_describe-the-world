import 'package:ai_describes_world/live_camera_view.dart';
import 'package:ai_describes_world/store.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

Future<void> showCamera(
  WidgetTester tester, {
  double textScale = 1,
  LiveCameraNotice notice = const LiveCameraNotice(
    'Ready to listen',
    '',
    Icons.mic,
  ),
  String action = 'Ask a question',
  VoidCallback? ask,
  VoidCallback? find,
  VoidCallback? repeat,
  VoidCallback? stop,
  VoidCallback? tapPreview,
}) async {
  tester.view.physicalSize = const Size(360, 640);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await tester.pumpWidget(
    MaterialApp(
      builder: (context, child) => MediaQuery(
        data: MediaQuery.of(context)
            .copyWith(textScaler: TextScaler.linear(textScale)),
        child: child!,
      ),
      home: Scaffold(
        body: LiveCameraView(
          preview: GestureDetector(
            behavior: HitTestBehavior.opaque,
            onTap: tapPreview,
            child: const ColoredBox(color: Colors.white),
          ),
          cameraStatus: 'Camera started',
          cameraOn: true,
          menu: IconButton(
            onPressed: () {},
            icon: const Icon(Icons.more_vert),
            tooltip: 'Camera menu',
          ),
          notice: notice,
          primaryAction: FilledButton(
            onPressed: ask,
            style: FilledButton.styleFrom(minimumSize: const Size(0, 68)),
            child: Text(action),
          ),
          onFind: find,
          onRepeat: repeat,
          onStop: stop,
        ),
      ),
    ),
  );
}

void main() {
  testWidgets('The camera controls are labeled and activate independently', (
    tester,
  ) async {
    final actions = <String>[];
    await showCamera(
      tester,
      ask: () => actions.add('ask'),
      find: () => actions.add('find'),
      repeat: () => actions.add('repeat'),
      stop: () => actions.add('stop'),
      tapPreview: () => actions.add('preview'),
    );
    final primary = find.widgetWithText(FilledButton, 'Ask a question');
    expect(tester.getSize(primary).width, greaterThan(300));
    expect(tester.getSize(primary).height, greaterThanOrEqualTo(68));
    for (final label in [
      'Ask a question',
      'Find an object',
      'Repeat answer',
      'Stop camera',
    ]) {
      await tester.tap(find.text(label));
      await tester.pump();
    }
    await tester.tapAt(const Offset(180, 150));
    expect(actions, ['ask', 'find', 'repeat', 'stop', 'preview']);
  });

  testWidgets('Stop stays reachable during recording with 200% text', (
    tester,
  ) async {
    var stopped = false;
    await showCamera(
      tester,
      textScale: 2,
      notice: const LiveCameraNotice(
        'Listening',
        'Speak now.',
        Icons.graphic_eq,
      ),
      action: 'Send question',
      ask: () {},
      stop: () => stopped = true,
    );
    expect(find.text('Listening'), findsOneWidget);
    expect(find.text('Send question').hitTestable(), findsOneWidget);
    expect(find.text('Stop camera').hitTestable(), findsOneWidget);
    final semantics = tester.ensureSemantics();
    try {
      await tester.pump();
      expect(find.bySemanticsLabel('Stop camera'), findsOneWidget);
    } finally {
      semantics.dispose();
    }
    await tester.tap(find.text('Stop camera'));
    expect(stopped, isTrue);
    expect(tester.takeException(), isNull);
  });

  test('Tap-to-ask is optional and can be saved and cleared', () async {
    SharedPreferences.setMockInitialValues({});
    final store = AppStore();
    addTearDown(store.dispose);
    expect(store.tapPreviewToAsk, isFalse);
    await store.setTapPreviewToAsk(true);
    expect(store.tapPreviewToAsk, isTrue);
    final prefs = await SharedPreferences.getInstance();
    expect(prefs.getBool('live_tap_preview_to_ask'), isTrue);
    await store.setTapPreviewToAsk(false);
    expect(store.tapPreviewToAsk, isFalse);
    expect(prefs.getBool('live_tap_preview_to_ask'), isFalse);
  });
}
