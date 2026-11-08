import 'package:flutter/material.dart';

import '../models.dart';
import '../store.dart';
import '../widgets.dart';

class HistoryPage extends StatefulWidget {
  const HistoryPage({
    super.key,
    required this.store,
    required this.onAsk,
    required this.onSpeak,
  });
  final AppStore store;
  final void Function(Analysis) onAsk, onSpeak;
  @override
  State<HistoryPage> createState() => _HistoryPageState();
}

class _HistoryPageState extends State<HistoryPage> {
  final _query = TextEditingController();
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
          'Saved moments',
          subtitle: 'Images and findings you choose to keep.',
          child: TextField(
            controller: _query,
            onSubmitted: widget.store.loadHistory,
            decoration: InputDecoration(
              labelText: 'Search descriptions, objects or text',
              suffixIcon: IconButton(
                tooltip: 'Search saved captures',
                onPressed: () => widget.store.loadHistory(_query.text),
                icon: const Icon(Icons.search),
              ),
            ),
          ),
        ),
        if (widget.store.historyLoading) const LinearProgressIndicator(),
        if (widget.store.history.isEmpty && !widget.store.historyLoading)
          EmptyState(
            icon: Icons.bookmark_border,
            title: widget.store.connected
                ? 'No saved captures found'
                : 'Connect to see your history',
            detail: 'Tap Save capture on a completed result. Unsaved server captures expire automatically.',
          ),
        for (final item in widget.store.history)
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
        const SizedBox(height: 16),
        const Text(
          'Latest 100 matching captures. Search is text-based in this version.',
          style: TextStyle(fontSize: 13),
        ),
      ],
    ),
  );
}
