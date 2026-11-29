import 'package:flutter/material.dart';

const ink = Color(0xFF0B1626),
    teal = Color(0xFF142D4D),
    canvas = Color(0xFFF5F7FA);
String captureTime(DateTime v) {
  String p(int n) => n.toString().padLeft(2, '0');
  return '${p(v.day)}/${p(v.month)}/${v.year} · ${p(v.hour)}:${p(v.minute)}:${p(v.second)}';
}

class Section extends StatelessWidget {
  const Section(this.title, {super.key, required this.child, this.subtitle});
  final String title;
  final String? subtitle;
  final Widget child;
  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: 22),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Semantics(
          header: true,
          child: Text(
            title,
            style: Theme.of(context).textTheme.titleLarge?.copyWith(
              height: 1.16,
              fontSize: 30,
              fontWeight: FontWeight.w800,
            ),
          ),
        ),
        if (subtitle != null)
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Text(subtitle!),
          ),
        const SizedBox(height: 14),
        child,
      ],
    ),
  );
}

class InfoCard extends StatelessWidget {
  const InfoCard({super.key, required this.child, this.color = Colors.white});
  final Widget child;
  final Color color;
  @override
  Widget build(BuildContext context) => Material(
    color: color,
    shape: RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(16),
      side: const BorderSide(color: Color(0xFFD8E2EF)),
    ),
    child: SizedBox(
      width: double.infinity,
      child: Padding(padding: const EdgeInsets.all(18), child: child),
    ),
  );
}

class EmptyState extends StatelessWidget {
  const EmptyState({
    super.key,
    required this.icon,
    required this.title,
    required this.detail,
  });
  final IconData icon;
  final String title, detail;
  @override
  Widget build(BuildContext context) => InfoCard(
    child: Column(
      children: [
        Icon(icon, size: 38, color: teal),
        const SizedBox(height: 14),
        Text(
          title,
          textAlign: TextAlign.center,
          style: Theme.of(context).textTheme.titleMedium,
        ),
        const SizedBox(height: 8),
        Text(detail, textAlign: TextAlign.center),
      ],
    ),
  );
}
