import 'dart:typed_data';

import 'package:flutter/material.dart';

class DepthCameraFrame {
  DepthCameraFrame(Map<Object?, Object?> event)
    : image = MemoryImage(event['jpeg'] as Uint8List),
      turns = (event['rotation'] as int) ~/ 90,
      tracking = event['tracking'] == true;

  final MemoryImage image;
  final int turns;
  final bool tracking;
}

class DepthCameraPreview extends StatefulWidget {
  const DepthCameraPreview({
    super.key,
    required this.active,
    required this.frame,
  });

  final bool active;
  final DepthCameraFrame? frame;

  @override
  State<DepthCameraPreview> createState() => _DepthCameraPreviewState();
}

class _DepthCameraPreviewState extends State<DepthCameraPreview> {
  @override
  void didUpdateWidget(DepthCameraPreview oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.frame != widget.frame) oldWidget.frame?.image.evict();
  }

  @override
  void dispose() {
    widget.frame?.image.evict();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final frame = widget.frame;
    return ClipRRect(
      borderRadius: BorderRadius.circular(20),
      child: ColoredBox(
        color: const Color(0xff0b1626),
        child: ConstrainedBox(
          constraints: BoxConstraints(
            maxHeight: (MediaQuery.sizeOf(context).height * .43).clamp(
              140,
              360,
            ),
          ),
          child: AspectRatio(
            aspectRatio: 4 / 3,
            child: Stack(
              alignment: Alignment.center,
              children: [
                if (frame != null)
                  Positioned.fill(
                    child: ExcludeSemantics(
                      child: RotatedBox(
                        quarterTurns: frame.turns,
                        child: Image(
                          image: frame.image,
                          fit: BoxFit.cover,
                          gaplessPlayback: true,
                        ),
                      ),
                    ),
                  ),
                if (frame == null)
                  Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(
                        widget.active
                            ? Icons.videocam_outlined
                            : Icons.videocam_off_outlined,
                        color: Colors.white,
                        size: 32,
                      ),
                      const SizedBox(height: 12),
                      Text(
                        widget.active ? 'Starting camera…' : 'Camera off',
                        textAlign: TextAlign.center,
                        style: const TextStyle(color: Colors.white),
                      ),
                    ],
                  ),
                if (frame != null)
                  ExcludeSemantics(
                    child: Stack(
                      alignment: Alignment.center,
                      children: [
                        Icon(
                          Icons.center_focus_weak,
                          size: 84,
                          color: Colors.black87,
                        ),
                        Icon(
                          Icons.center_focus_weak,
                          size: 78,
                          color: const Color(0xffffdb70),
                        ),
                      ],
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class DepthStatus extends StatelessWidget {
  const DepthStatus({
    super.key,
    required this.label,
    this.detail,
    this.icon = Icons.info_outline,
  });

  final String label;
  final String? detail;
  final IconData icon;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Semantics(
      liveRegion: true,
      child: DecoratedBox(
        decoration: BoxDecoration(
          color: theme.colorScheme.surface,
          border: Border.all(color: theme.colorScheme.outlineVariant),
          borderRadius: BorderRadius.circular(16),
        ),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(icon, color: theme.colorScheme.primary),
              const SizedBox(width: 12),
              Flexible(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      label,
                      style: theme.textTheme.titleMedium?.copyWith(
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    if (detail != null) ...[
                      const SizedBox(height: 4),
                      Text(detail!),
                    ],
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
