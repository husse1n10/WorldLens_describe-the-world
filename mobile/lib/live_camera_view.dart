import 'package:flutter/material.dart';

class LiveCameraNotice {
  const LiveCameraNotice(
    this.title,
    this.detail,
    this.icon, {
    this.warning = false,
  });

  final String title, detail;
  final IconData icon;
  final bool warning;
}

class LiveCameraView extends StatelessWidget {
  const LiveCameraView({
    super.key,
    required this.preview,
    required this.cameraStatus,
    required this.cameraOn,
    required this.menu,
    required this.notice,
    this.primaryAction,
    this.onFind,
    this.onRepeat,
    this.onStop,
    this.emergencyAction,
  });

  final Widget preview, menu;
  final Widget? primaryAction, emergencyAction;
  final String cameraStatus;
  final bool cameraOn;
  final LiveCameraNotice notice;
  final VoidCallback? onFind, onRepeat, onStop;

  static const navy = Color(0xff11263f);
  static const yellow = Color(0xffffdc59);
  static const _muted = Color(0xffdce9f8);

  @override
  Widget build(BuildContext context) {
    return ColoredBox(
      color: const Color(0xff0b1524),
      child: Stack(
        fit: StackFit.expand,
        children: [
          preview,
          const IgnorePointer(
            child: DecoratedBox(
              decoration: BoxDecoration(
                gradient: LinearGradient(
                  begin: Alignment.topCenter,
                  end: Alignment.bottomCenter,
                  stops: [0, .24, .48, 1],
                  colors: [
                    Color(0xa6091526),
                    Colors.transparent,
                    Colors.transparent,
                    Color(0xf20b1524),
                  ],
                ),
              ),
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Flexible(
                      child: Semantics(
                        liveRegion: true,
                        child: DecoratedBox(
                          decoration: BoxDecoration(
                            color: navy,
                            borderRadius: BorderRadius.circular(24),
                          ),
                          child: Padding(
                            padding: const EdgeInsets.symmetric(
                              horizontal: 14,
                              vertical: 10,
                            ),
                            child: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Icon(
                                  cameraOn
                                      ? Icons.videocam
                                      : Icons.videocam_off_outlined,
                                  color: cameraOn ? yellow : _muted,
                                  size: 20,
                                ),
                                const SizedBox(width: 8),
                                Flexible(
                                  child: Text(
                                    cameraStatus,
                                    style: const TextStyle(
                                      color: Colors.white,
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    menu,
                  ],
                ),
                Expanded(
                  child: Align(
                    alignment: Alignment.bottomCenter,
                    child: ConstrainedBox(
                      constraints: const BoxConstraints(maxWidth: 540),
                      child: SingleChildScrollView(
                        primary: false,
                        keyboardDismissBehavior:
                            ScrollViewKeyboardDismissBehavior.onDrag,
                        child: SizedBox(
                          width: double.infinity,
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              _NoticeCard(notice: notice),
                              if (primaryAction != null) ...[
                                const SizedBox(height: 10),
                                primaryAction!,
                              ],
                              if (cameraOn) ...[
                                const SizedBox(height: 8),
                                LayoutBuilder(
                                  builder: (context, constraints) {
                                    final stacked =
                                        constraints.maxWidth <
                                        320 *
                                            MediaQuery.textScalerOf(context)
                                                .scale(14) /
                                            14;
                                    final find = _secondary(
                                      'Find an object',
                                      Icons.search,
                                      onFind,
                                    );
                                    final repeat = _secondary(
                                      'Repeat answer',
                                      Icons.replay,
                                      onRepeat,
                                    );
                                    return stacked
                                        ? Column(
                                            crossAxisAlignment:
                                                CrossAxisAlignment.stretch,
                                            children: [
                                              find,
                                              const SizedBox(height: 6),
                                              repeat,
                                            ],
                                          )
                                        : Row(
                                            children: [
                                              Expanded(child: find),
                                              const SizedBox(width: 8),
                                              Expanded(child: repeat),
                                            ],
                                          );
                                  },
                                ),
                              ],
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
                if (onStop != null) ...[
                  const SizedBox(height: 8),
                  Stack(
                    alignment: Alignment.center,
                    children: [
                      if (emergencyAction != null)
                        Align(alignment: Alignment.centerLeft, child: emergencyAction),
                      _secondary('Stop camera', Icons.stop_circle_outlined, onStop),
                    ],
                  ),
                ],
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _secondary(String label, IconData icon, VoidCallback? action) =>
      OutlinedButton.icon(
        style: OutlinedButton.styleFrom(
          backgroundColor: navy,
          disabledBackgroundColor: navy,
          foregroundColor: Colors.white,
          disabledForegroundColor: const Color(0xffa0b3c9),
          side: const BorderSide(color: Color(0xff607a96)),
          minimumSize: const Size(48, 52),
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        ),
        onPressed: action,
        icon: Icon(icon, size: 19),
        label: Text(label, textAlign: TextAlign.center),
      );
}

class _NoticeCard extends StatelessWidget {
  const _NoticeCard({required this.notice});

  final LiveCameraNotice notice;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      liveRegion: true,
      container: true,
      child: Material(
        color: LiveCameraView.navy,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(24),
          side: BorderSide(
            color: notice.warning
                ? LiveCameraView.yellow
                : const Color(0xff426481),
          ),
        ),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 14),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  ExcludeSemantics(
                    child: Icon(
                      notice.icon,
                      color: LiveCameraView.yellow,
                      size: 22,
                    ),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      notice.title,
                      style: const TextStyle(
                        color: Colors.white,
                        fontSize: 23,
                        fontWeight: FontWeight.w800,
                        height: 1.15,
                      ),
                    ),
                  ),
                ],
              ),
              if (notice.detail.isNotEmpty) ...[
                const SizedBox(height: 6),
                Text(
                  notice.detail,
                  style: const TextStyle(
                    color: LiveCameraView._muted,
                    fontSize: 16,
                    height: 1.3,
                  ),
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}
