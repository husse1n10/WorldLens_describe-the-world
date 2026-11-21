import 'package:flutter/material.dart';

import 'models.dart';
import 'strings.dart';
import 'ui.dart';

class ObservationPanel extends StatelessWidget {
  const ObservationPanel({super.key, required this.analysis});
  final Analysis analysis;

  @override
  Widget build(BuildContext context) {
    final words = Words(analysis.language);
    final guidance = (analysis.quality['guidance'] as List? ?? [])
        .cast<String>();
    final findings = [
      ...analysis.findings.where((f) => f['priority'] == 'caution'),
      ...analysis.findings.where((f) => f['priority'] != 'caution'),
    ];
    final focus = analysis.findResult['message'] as String? ?? '';
    return Directionality(
      textDirection: analysis.language == 'ar'
          ? TextDirection.rtl
          : TextDirection.ltr,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (guidance.isNotEmpty)
            Section(
              words.get('quality'),
              child: InfoCard(
                color: const Color(0xFFFFF0D1),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    for (final message in guidance)
                      Padding(
                        padding: const EdgeInsets.only(bottom: 8),
                        child: Text(message),
                      ),
                  ],
                ),
              ),
            ),
          if (focus.isNotEmpty && focus.trim() != analysis.description.trim())
            Section(
              words.get('findResult'),
              child: InfoCard(child: Text(focus)),
            ),
          if (findings.isNotEmpty)
            Section(
              '${words.get('findings')} · ${findings.length}',
              subtitle: words.get('recorded'),
              child: Column(
                children: [
                  for (final finding in findings)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 12),
                      child: InfoCard(
                        color: finding['priority'] == 'caution'
                            ? const Color(0xFFFFF5E2)
                            : Colors.white,
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Wrap(
                              spacing: 8,
                              runSpacing: 6,
                              children: [
                                Text(
                                  finding['label'] as String? ?? '',
                                  style: const TextStyle(
                                    fontSize: 18,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                                Text(
                                  words.get(
                                    finding['uncertain'] == true
                                        ? 'uncertain'
                                        : 'reported',
                                  ),
                                  style: const TextStyle(fontSize: 13),
                                ),
                              ],
                            ),
                            const SizedBox(height: 8),
                            Text(
                              finding['message'] as String? ??
                                  finding['detail'] as String? ??
                                  '',
                            ),
                            if ((finding['detail'] as String? ?? '')
                                    .isNotEmpty &&
                                !(finding['message'] as String? ?? '').contains(
                                  finding['detail'] as String,
                                ))
                              Padding(
                                padding: const EdgeInsets.only(top: 8),
                                child: Text(finding['detail'] as String),
                              ),
                            if ((finding['evidence'] as String? ?? '')
                                .isNotEmpty)
                              Padding(
                                padding: const EdgeInsets.only(top: 8),
                                child: Text(
                                  '${words.get('evidence')}: ${finding['evidence'] as String}',
                                  style: const TextStyle(fontSize: 13),
                                ),
                              ),
                          ],
                        ),
                      ),
                    ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}
