import 'package:ai_describes_world/live_consent_dialog.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

const startLabel = 'Everyone agrees. Start camera.';
const declineLabel = 'No / I’m unsure';
const shareLabel = 'Share this session with a dashboard administrator';
const micLabel = 'Share microphone during voice questions';
const readLabel = 'Allow Azure to read signs in this session';
const describeLabel = 'Allow Azure to describe scenes and read signs';

Future<void> openDialog(
  WidgetTester tester,
  ValueChanged<LiveConsent?> onResult, {
  bool requiresCloudConsent = false,
  bool offerCloudVoice = false,
  bool canShareQuestionAudio = false,
  double textScale = 1,
}) async {
  await tester.pumpWidget(
    MaterialApp(
      builder: (context, child) => MediaQuery(
        data: MediaQuery.of(context)
            .copyWith(textScaler: TextScaler.linear(textScale)),
        child: child!,
      ),
      home: Scaffold(
        body: Builder(
          builder: (context) => TextButton(
            onPressed: () async => onResult(
              await showDialog<LiveConsent>(
                context: context,
                barrierDismissible: false,
                builder: (_) => LiveConsentDialog(
                  consentText: 'Ask for permission before sending video. The server covers detected faces before saving useful frames.',
                  canShareWithAdmin: true,
                  canShareQuestionAudio: canShareQuestionAudio,
                  requiresCloudConsent: requiresCloudConsent,
                  offerAzureSpeech: offerCloudVoice,
                  offerGoogleVoice: offerCloudVoice,
                  azureReadingVersion: 'signs',
                  azureLiveVersion: 'scenes',
                ),
              ),
            ),
            child: const Text('Open consent'),
          ),
        ),
      ),
    ),
  );
  await tester.tap(find.text('Open consent'));
  await tester.pumpAndSettle();
}

void main() {
  for (final cloudVoice in [true, false]) {
    testWidgets(
      'Cloud voice can be accepted or declined at camera start ($cloudVoice)',
      (tester) async {
        LiveConsent? result;
        await openDialog(
          tester,
          (value) => result = value,
          offerCloudVoice: true,
        );
        expect(find.textContaining('sends voice questions'), findsOneWidget);
        expect(
          find.textContaining('sends answer and sign text'),
          findsOneWidget,
        );
        await tester.tap(
          find.text(
            cloudVoice
                ? 'Everyone agrees. Start with cloud voice.'
                : 'Everyone agrees. Use device voice.',
          ),
        );
        await tester.pumpAndSettle();
        expect(result?.cloudVoiceConsent, cloudVoice);
        expect(result?.shareWithAdmin, isFalse);
        expect(result?.azureReadingConsent, isNull);
      },
    );
  }

  testWidgets('One tap starts with optional permissions off', (tester) async {
    LiveConsent? result;
    await openDialog(tester, (value) => result = value);

    expect(find.text('Optional settings'), findsOneWidget);
    expect(find.text(shareLabel), findsNothing);
    expect(find.text(readLabel), findsNothing);
    expect(find.text(describeLabel), findsNothing);
    await tester.tap(find.text(startLabel));
    await tester.pumpAndSettle();

    expect(result, (
      shareWithAdmin: false,
      shareQuestionAudio: false,
      azureReadingConsent: null,
      cloudVoiceConsent: null,
    ));
  });

  testWidgets('Optional permissions require deliberate choices', (
    tester,
  ) async {
    LiveConsent? result;
    await openDialog(tester, (value) => result = value);
    await tester.tap(find.text('Optional settings'));
    await tester.pumpAndSettle();

    final share = find.widgetWithText(CheckboxListTile, shareLabel);
    final read = find.widgetWithText(CheckboxListTile, readLabel);
    final describe = find.widgetWithText(CheckboxListTile, describeLabel);
    for (final item in [share, read, describe]) {
      expect(tester.widget<CheckboxListTile>(item).value, isFalse);
    }
    await tester.tap(share);
    await tester.ensureVisible(read);
    await tester.tap(read);
    await tester.ensureVisible(describe);
    await tester.tap(describe);
    await tester.pumpAndSettle();
    expect(tester.widget<CheckboxListTile>(read).value, isFalse);
    expect(tester.widget<CheckboxListTile>(describe).value, isTrue);

    await tester.tap(find.text(startLabel));
    await tester.pumpAndSettle();
    expect(result, (
      shareWithAdmin: true,
      shareQuestionAudio: false,
      azureReadingConsent: 'scenes',
      cloudVoiceConsent: null,
    ));
  });

  testWidgets('Microphone sharing is a separate opt-in', (tester) async {
    LiveConsent? result;
    await openDialog(tester, (value) => result = value,
        canShareQuestionAudio: true);
    await tester.tap(find.text('Optional settings'));
    await tester.pumpAndSettle();
    final mic = find.widgetWithText(CheckboxListTile, micLabel);
    expect(tester.widget<CheckboxListTile>(mic).value, isFalse);
    await tester.ensureVisible(mic);
    await tester.tap(mic);
    await tester.tap(find.text(startLabel));
    await tester.pumpAndSettle();
    expect(result?.shareQuestionAudio, isTrue);
    expect(result?.shareWithAdmin, isFalse);
  });

  testWidgets('Both actions fit with doubled text on a small screen', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(360, 640);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final results = <LiveConsent?>[];
    await openDialog(tester, results.add, textScale: 2);

    final start = find.widgetWithText(FilledButton, startLabel);
    final decline = find.widgetWithText(OutlinedButton, declineLabel);
    expect(start.hitTestable(), findsOneWidget);
    expect(decline.hitTestable(), findsOneWidget);
    expect(tester.getSize(start).height, greaterThanOrEqualTo(64));
    expect(tester.getSize(start).width, tester.getSize(decline).width);
    final semantics = tester.ensureSemantics();
    try {
      await tester.pump();
      expect(find.bySemanticsLabel(startLabel), findsOneWidget);
      expect(find.bySemanticsLabel(declineLabel), findsOneWidget);
      expect(tester.takeException(), isNull);
    } finally {
      semantics.dispose();
    }

    await tester.tap(decline);
    await tester.pumpAndSettle();
    expect(results, <LiveConsent?>[null]);
  });

  testWidgets('A cloud-only backend still needs separate cloud agreement', (
    tester,
  ) async {
    LiveConsent? result;
    await openDialog(
      tester,
      (value) => result = value,
      requiresCloudConsent: true,
    );
    final start = find.widgetWithText(FilledButton, startLabel);
    expect(tester.widget<FilledButton>(start).onPressed, isNull);
    await tester.tap(find.byType(CheckboxListTile).first);
    await tester.pumpAndSettle();
    await tester.tap(start);
    await tester.pumpAndSettle();
    expect(result, (
      shareWithAdmin: false,
      shareQuestionAudio: false,
      azureReadingConsent: null,
      cloudVoiceConsent: null,
    ));
  });
}
