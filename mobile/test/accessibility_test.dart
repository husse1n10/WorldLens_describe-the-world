import 'package:ai_describes_world/app.dart';
import 'package:ai_describes_world/store.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  testWidgets('labelled targets and contrast on main screens', (tester) async {
    final semantics = tester.ensureSemantics();
    tester.view.physicalSize = const Size(412, 915);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final s = AppStore();
    await tester.pumpWidget(WorldApp(store: s, startInLocalMode: true));
    await tester.pumpAndSettle();
    for (final tab in ['Live', 'Ask AI', 'Saved', 'Settings']) {
      await tester.tap(find.text(tab).last);
      await tester.pumpAndSettle();
      await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
      await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
      await expectLater(tester, meetsGuideline(textContrastGuideline));
      expect(tester.takeException(), isNull, reason: tab);
    }
    await tester.pumpWidget(const SizedBox());
    s.dispose();
    semantics.dispose();
  });
  for (final size in [const Size(320, 640), const Size(844, 390)]) {
    testWidgets('populated dashboard at $size and 200 percent text', (
      tester,
    ) async {
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      tester.platformDispatcher.textScaleFactorTestValue = 2;
      addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
      final s = AppStore()..loadExample();
      await tester.pumpWidget(WorldApp(store: s, startInLocalMode: true));
      await tester.pumpAndSettle();
      await tester.scrollUntilVisible(
        find.text('Text & signs'),
        250,
        scrollable: find.byType(Scrollable).first,
        maxScrolls: 45,
      );
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      for (final tab in ['Ask AI', 'Saved', 'Settings']) {
        await tester.tap(find.text(tab).last);
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull, reason: tab);
      }
      await tester.pumpWidget(const SizedBox());
      s.dispose();
    });
  }
}
