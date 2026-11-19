import 'package:flutter/material.dart';

import '../models.dart';
import '../store.dart';

class NoticeControls extends StatefulWidget {
  const NoticeControls({super.key, required this.store, required this.photo});
  final AppStore store;
  final Analysis photo;
  @override
  State<NoticeControls> createState() => _NoticeControlsState();
}

class _NoticeControlsState extends State<NoticeControls> {
  final name = TextEditingController();
  bool busy = false;
  String message = '';
  @override
  void dispose() {
    name.dispose();
    super.dispose();
  }

  Future<void> _submit(String action) async {
    if (busy) return;
    if (name.text.trim().isEmpty) {
      setState(() => message = 'Enter a notice name first.');
      return;
    }
    setState(() {
      busy = true;
      message = '';
    });
    try {
      final answer = await widget.store.api.compareNotice(
        widget.photo.json['session_id'] as String,
        widget.photo.id,
        name.text.trim(),
        action,
        widget.store.settings.language,
      );
      if (mounted && widget.store.connected) setState(() => message = answer);
    } catch (e) {
      if (mounted) setState(() => message = AppStore.friendly(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => ExpansionTile(
    title: const Text('Compare a notice'),
    children: [
      const Text(
        'Remember this reading under a name. Open a later photo from the same session and compare it using that name.',
      ),
      TextField(
        controller: name,
        enabled: !busy,
        maxLength: 64,
        decoration: const InputDecoration(labelText: 'Notice name'),
      ),
      Wrap(
        spacing: 8,
        children: [
          OutlinedButton(
            onPressed: busy ? null : () => _submit('remember'),
            child: const Text('Remember this reading'),
          ),
          FilledButton(
            onPressed: busy ? null : () => _submit('compare'),
            child: const Text('Compare readings'),
          ),
        ],
      ),
      if (message.isNotEmpty) Semantics(liveRegion: true, child: Text(message)),
    ],
  );
}
