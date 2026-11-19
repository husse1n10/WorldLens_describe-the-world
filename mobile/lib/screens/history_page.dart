import 'package:flutter/material.dart';

import '../models.dart';
import 'notice_controls.dart';
import '../store.dart';
import '../widgets.dart';

class HistoryPage extends StatefulWidget {
  const HistoryPage({
    super.key,
    required this.store,
    required this.onAsk,
    required this.onSpeak,
    this.onSpeakSign,
    this.onSpeakAnswer,
  });
  final AppStore store;
  final void Function(Analysis) onAsk, onSpeak;
  final void Function(SignReading)? onSpeakSign;
  final void Function(Answer)? onSpeakAnswer;
  @override
  State<HistoryPage> createState() => _HistoryPageState();
}

class _HistoryPageState extends State<HistoryPage> {
  final _query = TextEditingController();
  late int _filter = widget.store.cloudAccount ? 0 : 1;
  @override
  void dispose() {
    _query.dispose();
    super.dispose();
  }

  Future<void> _details(Analysis item) async {
    await widget.store.select(item);
    if (!mounted) return;
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      builder: (context) => DraggableScrollableSheet(
        expand: false,
        initialChildSize: 0.9,
        builder: (context, scroll) => ListView(
          controller: scroll,
          padding: const EdgeInsets.all(24),
          children: [
            Align(
              alignment: Alignment.centerRight,
              child: IconButton(
                tooltip: 'Close capture',
                onPressed: () => Navigator.pop(context),
                icon: const Icon(Icons.close),
              ),
            ),
            ResultCard(
              analysis: item,
              onSpeak: widget.store.voiceOutput
                  ? () => widget.onSpeak(item)
                  : null,
              onAsk: () {
                Navigator.pop(context);
                widget.onAsk(item);
              },
            ),
            if (widget.store.capabilities['notice_comparison'] == true && item.json['session_id'] is String && !item.isDemo)
              NoticeControls(store: widget.store, photo: item),
            OutlinedButton.icon(
              onPressed: () async {
                final approved = await showDialog<bool>(
                  context: context,
                  builder: (context) => AlertDialog(
                    title: const Text('Delete this capture?'),
                    content: const Text(
                      'Its image, findings and saved questions will be removed from the backend.',
                    ),
                    actions: [
                      TextButton(
                        onPressed: () => Navigator.pop(context, false),
                        child: const Text('Cancel'),
                      ),
                      TextButton(
                        onPressed: () => Navigator.pop(context, true),
                        child: const Text('Delete'),
                      ),
                    ],
                  ),
                );
                if (approved == true) {
                  final deleted = await widget.store.delete(item);
                  if (deleted && context.mounted) Navigator.pop(context);
                }
              },
              icon: const Icon(Icons.delete_outline),
              label: const Text('Delete capture'),
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) => RefreshIndicator(
    onRefresh: () => widget.store.loadHistory(_query.text),
    child: ListView(
      padding: const EdgeInsets.all(20),
      physics: const AlwaysScrollableScrollPhysics(),
      children: [
        Section(
          'Memory',
          subtitle: 'Your recent signs, photos, and answers.',
          child: Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final (index, label) in [
                'Signs',
                'Photos',
                'Past questions',
              ].indexed)
                ChoiceChip(
                  label: Text(label),
                  selected: index == _filter,
                  onSelected: (_) => setState(() => _filter = index),
                ),
            ],
          ),
        ),
        if (_filter == 0) ...[
          if (widget.store.signs.isEmpty)
            const EmptyState(
              icon: Icons.document_scanner_outlined,
              title: 'No recent signs',
              detail: 'Use Read a sign to add a reading.',
            ),
          for (final reading in widget.store.signs.where(
            (item) => item.expiresAt.isAfter(DateTime.now()),
          ))
            Card(
              child: ListTile(
                title: Text(reading.text),
                trailing: IconButton(
                  tooltip: 'Read sign aloud',
                  icon: const Icon(Icons.volume_up_outlined),
                  onPressed: () => widget.onSpeakSign?.call(reading),
                ),
              ),
            ),
        ],
        if (_filter == 2) ...[
          if (widget.store.questions.isEmpty)
            const EmptyState(
              icon: Icons.chat_bubble_outline,
              title: 'No recent questions',
              detail: 'Questions from the current camera session appear here.',
            ),
          for (final answer in widget.store.questions)
            Card(
              child: ListTile(
                title: Text(answer.question),
                subtitle: Text(answer.text),
                trailing: IconButton(
                  tooltip: 'Read answer aloud',
                  icon: const Icon(Icons.volume_up_outlined),
                  onPressed: () => widget.onSpeakAnswer?.call(answer),
                ),
              ),
            ),
        ],
        if (_filter == 1) ...[
          TextField(
            controller: _query,
            onSubmitted: widget.store.loadHistory,
            decoration: InputDecoration(
              labelText: 'Search descriptions, objects or text',
              suffixIcon: IconButton(
                tooltip: 'Search photos',
                onPressed: () => widget.store.loadHistory(_query.text),
                icon: const Icon(Icons.search),
              ),
            ),
          ),
          if (widget.store.historyLoading) const LinearProgressIndicator(),
          if (widget.store.history.isEmpty && !widget.store.historyLoading)
            EmptyState(
              icon: Icons.bookmark_border,
              title: widget.store.connected
                  ? 'No recent photos found'
                  : 'Connect to see your history',
              detail:
                  'Photos from a camera session appear here and expire with session memory.',
            ),
          for (final item in widget.store.history.where(
            (item) => item.status == 'completed',
          ))
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: Card(
                margin: EdgeInsets.zero,
                color: Colors.white,
                child: ListTile(
                  contentPadding: const EdgeInsets.all(16),
                  minVerticalPadding: 16,
                  leading: Icon(
                    item.isDemo ? Icons.science_outlined : Icons.photo_outlined,
                    color: teal,
                  ),
                  title: Text(
                    item.description,
                    maxLines: 3,
                    overflow: TextOverflow.ellipsis,
                  ),
                  subtitle: Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Text(
                      '${item.isDemo ? 'DEMO · ' : ''}${captureTime(item.capturedAt)}',
                    ),
                  ),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => _details(item),
                ),
              ),
            ),
        ],
      ],
    ),
  );
}
