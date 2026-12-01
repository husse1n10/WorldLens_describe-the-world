import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

class EmergencyButton extends StatefulWidget {
  const EmergencyButton({super.key, required this.onSend});

  final Future<bool> Function() onSend;

  @override
  State<EmergencyButton> createState() => _EmergencyButtonState();
}

class _EmergencyButtonState extends State<EmergencyButton> {
  Timer? _hold;
  int? _pointer;
  bool _sending = false;
  bool _sent = false;

  void _start(PointerDownEvent event) {
    if (_pointer != null || _sending) return;
    setState(() {
      _pointer = event.pointer;
      _hold = Timer(const Duration(seconds: 2), _send);
      _sent = false;
    });
  }

  void _cancel(PointerEvent event) {
    if (_pointer != event.pointer) return;
    _hold?.cancel();
    setState(() {
      _pointer = null;
      _hold = null;
    });
  }

  Future<void> _send() async {
    setState(() {
      _hold = null;
      _sending = true;
    });
    unawaited(HapticFeedback.heavyImpact());
    final sent = await widget.onSend();
    if (mounted) {
      setState(() {
        _sending = false;
        _sent = sent;
      });
    }
  }

  @override
  void dispose() {
    _hold?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final holding = _hold != null;
    return Semantics(
      button: true,
      label: _sent ? 'Emergency alert sent' : 'Emergency. Hold for two seconds.',
      liveRegion: _sent,
      child: Listener(
        behavior: HitTestBehavior.opaque,
        onPointerDown: _start,
        onPointerUp: _cancel,
        onPointerCancel: _cancel,
        onPointerMove: (event) {
          if (!(Offset.zero & (context.size ?? Size.zero)).contains(event.localPosition)) {
            _cancel(event);
          }
        },
        child: ExcludeSemantics(
          child: Container(
            width: 54,
            height: 48,
            alignment: Alignment.center,
            decoration: BoxDecoration(
              color: holding || _sending ? const Color(0xffa82222) : const Color(0xba771d25),
              borderRadius: BorderRadius.circular(16),
              border: Border.all(color: const Color(0xfff4b0b0)),
            ),
            child: _sending
                ? const SizedBox.square(
                    dimension: 17,
                    child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                  )
                : _sent
                ? const Icon(Icons.check, size: 20, color: Colors.white)
                : const Text('SOS', style: TextStyle(color: Colors.white, fontWeight: FontWeight.w800)),
          ),
        ),
      ),
    );
  }
}
