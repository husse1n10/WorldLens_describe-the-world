import 'dart:io';
import 'dart:ui' as ui;

import 'package:ai_describes_world/app.dart';
import 'package:ai_describes_world/models.dart';
import 'package:ai_describes_world/observation_panel.dart';
import 'package:ai_describes_world/store.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  const fontPath = String.fromEnvironment('PREVIEW_FONT');
  const write = bool.fromEnvironment('WRITE_PREVIEWS');
  const arabicFontPath = String.fromEnvironment('ARABIC_PREVIEW_FONT');
  testWidgets('render main app screens for visual review', (tester) async {
    if (!write) return;
    if (fontPath.isNotEmpty) {
      await tester.runAsync(() async {
        final data = await File(fontPath).readAsBytes();
        await (FontLoader(
          'Roboto',
        )..addFont(Future.value(ByteData.sublistView(data)))).load();
        final icons = await File(
          '${File(fontPath).parent.path}/MaterialIcons-Regular.otf',
        ).readAsBytes();
        await (FontLoader(
          'MaterialIcons',
        )..addFont(Future.value(ByteData.sublistView(icons)))).load();
      });
    }
    tester.view.physicalSize = const Size(412, 915);
    if (arabicFontPath.isNotEmpty) {
      await tester.runAsync(() async {
        final data = await File(arabicFontPath).readAsBytes();
        await (FontLoader(
          'ArabicPreview',
        )..addFont(Future.value(ByteData.sublistView(data)))).load();
      });
    }
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final key = GlobalKey();
    final store = AppStore();
    await tester.pumpWidget(
      RepaintBoundary(
        key: key,
        child: WorldApp(store: store, startInLocalMode: true),
      ),
    );
    await tester.pumpAndSettle();
    Future<void> save(String name) async {
      await tester.runAsync(() async {
        final boundary =
            key.currentContext!.findRenderObject()! as RenderRepaintBoundary;
        final image = await boundary.toImage(pixelRatio: 1);
        final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
        final out = File('../docs/previews/$name.png');
        await out.parent.create(recursive: true);
        await out.writeAsBytes(bytes!.buffer.asUint8List());
        image.dispose();
      });
    }

    await save('Live');
    store.loadExample();
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(
      find.text('Latest observation'),
      400,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.pumpAndSettle();
    await save('Dashboard');
    await tester.scrollUntilVisible(
      find.textContaining('Detailed observations'),
      250,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.pumpAndSettle();
    await save('Observations');
    await tester.tap(find.text('Ask AI').last);
    await tester.pumpAndSettle();
    await save('Assistant');
    await tester.tap(find.text('Settings').last);
    await tester.pumpAndSettle();
    await save('Settings');
    await tester.scrollUntilVisible(
      find.text('Repeat-alert cooldown'),
      200,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.pumpAndSettle();
    await save('Feedback-settings');
    await tester.pumpWidget(
      RepaintBoundary(
        key: key,
        child: MaterialApp(
          debugShowCheckedModeBanner: false,
          theme: ThemeData(
            fontFamily: 'ArabicPreview',
            fontFamilyFallback: const ['Roboto'],
          ),
          home: Scaffold(
            appBar: AppBar(title: const Text('مثال تجريبي • العربية')),
            body: SingleChildScrollView(
              padding: const EdgeInsets.all(20),
              child: ObservationPanel(
                analysis: Analysis({
                  'id': 'demo-example',
                  'mode': 'demo',
                  'status': 'completed',
                  'captured_at': DateTime.now().toIso8601String(),
                  'result': {
                    'language': 'ar',
                    'image_quality': {
                      'guidance': [
                        'مثال فقط: تبدو الصورة ضبابية. ثبّت الهاتف عند التصوير مجدداً.',
                      ],
                    },
                    'find_result': {
                      'message': 'مثال فقط: تطابق محتمل مع الحقيبة على اليسار.',
                    },
                    'findings': [
                      {
                        'label': 'درج',
                        'message': 'مثال فقط: درج محتمل على اليمين.',
                        'evidence': 'حواف متتابعة في الرسم.',
                        'detail': '',
                        'priority': 'caution',
                        'uncertain': true,
                      },
                    ],
                  },
                }),
              ),
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('إرشادات الكاميرا'), findsOneWidget);
    expect(find.text('نتيجة البحث'), findsOneWidget);
    await tester.ensureVisible(find.text('إرشادات الكاميرا'));
    await tester.pumpAndSettle();
    await save('Arabic-observations');
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    store.dispose();
  }, skip: !write);
}
