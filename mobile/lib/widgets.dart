import 'package:flutter/material.dart';

import 'models.dart';
import 'observation_panel.dart';
import 'ui.dart';
export 'ui.dart';

class ExampleScene extends StatelessWidget {
  const ExampleScene({super.key});
  @override
  Widget build(BuildContext context) => Semantics(
    label: 'Synthetic illustration: chair on the left and staff-only door in the center.',
    child: ExcludeSemantics(
      child: Container(
        height: 160,
        decoration: BoxDecoration(
          color: const Color(0xFFE5EBE7),
          borderRadius: BorderRadius.circular(16),
        ),
        child: Row(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            const Icon(
              Icons.chair_outlined,
              size: 56,
              color: Color(0xFF536F65),
            ),
            const SizedBox(width: 36),
            Container(
              width: 92,
              height: 130,
              decoration: BoxDecoration(
                color: const Color(0xFFB9CFC3),
                border: Border.all(color: teal, width: 3),
              ),
              child: const Column(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Text(
                    'STAFF\nONLY',
                    textAlign: TextAlign.center,
                    textScaler: TextScaler.noScaling,
                    style: TextStyle(fontWeight: FontWeight.w800),
                  ),
                  SizedBox(height: 12),
                  Icon(Icons.door_front_door_outlined),
                ],
              ),
            ),
          ],
        ),
      ),
    ),
  );
}

class ResultCard extends StatelessWidget {
  const ResultCard({
    super.key,
    required this.analysis,
    this.onSave,
    this.onSpeak,
    this.onAsk,
  });
  final Analysis analysis;
  final VoidCallback? onSave, onSpeak, onAsk;
  @override
  Widget build(BuildContext context) {
    final objects = analysis.items('objects'), signs = analysis.items('signs');
    final age = DateTime.now().difference(analysis.capturedAt).inMinutes;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (analysis.isDemo)
          const Padding(
            padding: EdgeInsets.only(bottom: 12),
            child: InfoCard(
              color: Color(0xFFFFF0D1),
              child: Text(
                'DEMO EXAMPLE · No AI analyzed your surroundings.',
                style: TextStyle(fontWeight: FontWeight.w700),
              ),
            ),
          ),
        Text(
          analysis.isExample ? 'Illustrated example' : 'Analyzed capture',
          style: const TextStyle(fontWeight: FontWeight.w700),
        ),
        const SizedBox(height: 4),
        Text(captureTime(analysis.capturedAt)),
        if (!analysis.isExample)
          Text(
            age >= 1
                ? '$age min old · recorded view'
                : 'Recorded view · not the live camera',
            style: TextStyle(color: age >= 1 ? const Color(0xFF855100) : teal),
          ),
        const SizedBox(height: 14),
        if (analysis.image != null)
          ClipRRect(
            borderRadius: BorderRadius.circular(16),
            child: Image.memory(
              analysis.image!,
              width: double.infinity,
              height: 180,
              fit: BoxFit.contain,
              semanticLabel: 'Captured image used for these findings',
            ),
          ),
        if (analysis.isExample) const ExampleScene(),
        const SizedBox(height: 14),
        InfoCard(
          child: Semantics(
            liveRegion: analysis.scanOptions['mode'] != 'find',
            child: Text(
              analysis.description,
              style: const TextStyle(fontSize: 18, height: 1.5),
            ),
          ),
        ),
        const SizedBox(height: 12),
        ObservationPanel(analysis: analysis),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            if (onSpeak != null)
              OutlinedButton.icon(
                onPressed: onSpeak,
                icon: const Icon(Icons.volume_up_outlined),
                label: const Text('Read aloud'),
              ),
            if (onAsk != null)
              OutlinedButton.icon(
                onPressed: onAsk,
                icon: const Icon(Icons.chat_bubble_outline),
                label: const Text('Ask about this'),
              ),
            if (onSave != null)
              OutlinedButton.icon(
                onPressed: onSave,
                icon: Icon(
                  analysis.saved ? Icons.bookmark : Icons.bookmark_border,
                ),
                label: Text(analysis.saved ? 'Saved · remove' : 'Save capture'),
              ),
          ],
        ),
        const SizedBox(height: 18),
        for (final alert in analysis.items('alerts'))
          Padding(
            padding: const EdgeInsets.only(bottom: 14),
            child: InfoCard(
              color: const Color(0xFFFFF0D1),
              child: Semantics(
                liveRegion: true,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text(
                      'Observation alert',
                      style: TextStyle(fontWeight: FontWeight.w700),
                    ),
                    const SizedBox(height: 8),
                    Text(alert['message'] as String),
                  ],
                ),
              ),
            ),
          ),
        Section(
          'Objects · ${objects.length}',
          child: objects.isEmpty
              ? const Text('No object observations returned.')
              : Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: objects
                      .map(
                        (o) => Container(
                          padding: const EdgeInsets.all(12),
                          decoration: BoxDecoration(
                            color: const Color(0xFFE4F0EA),
                            borderRadius: BorderRadius.circular(14),
                          ),
                          child: Text(
                            '${o['label']} · ${o['position']}${(o['detail'] as String? ?? '').isEmpty ? '' : '\n${o['detail']}'}',
                          ),
                        ),
                      )
                      .toList(),
                ),
        ),
        Section(
          'Text & signs',
          child: InfoCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (analysis.texts('readable_text').isEmpty && signs.isEmpty)
                  const Text('No readable text or signs returned.'),
                for (final text in analysis.texts('readable_text'))
                  Padding(
                    padding: const EdgeInsets.only(bottom: 8),
                    child: Text(
                      '“$text”',
                      style: const TextStyle(
                        fontSize: 18,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ),
                for (final sign in signs)
                  Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Text(
                      '${sign['restriction'] == true ? 'Restriction sign' : 'Sign'}${(sign['text'] as String? ?? '').isEmpty ? '' : ': “${sign['text']}”'}\n${sign['uncertain'] == true ? 'Uncertain: ' : ''}${sign['meaning']}',
                    ),
                  ),
              ],
            ),
          ),
        ),
        if (analysis.texts('limitations').isNotEmpty)
          Section(
            'What is uncertain',
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: analysis
                  .texts('limitations')
                  .map(
                    (v) => Padding(
                      padding: const EdgeInsets.only(bottom: 8),
                      child: Text('• $v'),
                    ),
                  )
                  .toList(),
            ),
          ),
        Text(
          'Source: ${analysis.json['model']}\nAll observations returned by this analysis are shown. The model may miss objects.',
          style: Theme.of(context).textTheme.bodySmall,
        ),
        const SizedBox(height: 20),
      ],
    );
  }
}
