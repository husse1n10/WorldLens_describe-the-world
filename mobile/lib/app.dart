import 'dart:async';

import 'package:flutter_tts/flutter_tts.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'live_page.dart';
import 'models.dart';
import 'store.dart';
import 'widgets.dart';
import 'feedback_policy.dart';
import 'screens/assistant_page.dart';
import 'screens/history_page.dart';
import 'screens/settings_page.dart';

class WorldApp extends StatelessWidget {
  const WorldApp({super.key, required this.store});
  final AppStore store;
  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'AI That Describes the World',
    debugShowCheckedModeBanner: false,
    theme: ThemeData(
      useMaterial3: true,
      scaffoldBackgroundColor: canvas,
      colorScheme: ColorScheme.fromSeed(
        seedColor: teal,
        primary: teal,
        surface: canvas,
        onSurface: ink,
      ),
      appBarTheme: const AppBarTheme(
        backgroundColor: canvas,
        foregroundColor: ink,
        centerTitle: false,
      ),
      textTheme: ThemeData.light().textTheme.apply(
        bodyColor: ink,
        displayColor: ink,
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          minimumSize: const Size(48, 52),
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          minimumSize: const Size(48, 52),
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: Colors.white,
        border: OutlineInputBorder(borderRadius: BorderRadius.circular(14)),
      ),
      navigationBarTheme: const NavigationBarThemeData(
        backgroundColor: Colors.white,
        indicatorColor: Color(0xFFCEE9DC),
      ),
    ),
    home: WorldHome(store: store),
  );
}

class WorldHome extends StatefulWidget {
  const WorldHome({super.key, required this.store});
  final AppStore store;
  @override
  State<WorldHome> createState() => _WorldHomeState();
}

class _WorldHomeState extends State<WorldHome> with WidgetsBindingObserver {
  int _tab = 0, _speechGeneration = 0;
  final FlutterTts _tts = FlutterTts();
  bool _speaking = false, _foreground = true;
  String? _lastSpoken, _lastAnswerSpoken;
  AppSettings? _lastSettings;
  final _feedback = FeedbackPolicy();
  FeedbackDecision? _latestFeedback;
  String? _feedbackId, _staleAnnounced;
  Timer? _statusTimer;
  AppStore get store => widget.store;
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    store.addListener(_changed);
    _lastSettings = store.settings;
    _statusTimer = Timer.periodic(const Duration(seconds: 15), (_) {
      if (!mounted || !_foreground) return;
      unawaited(store.checkConnection());
      final result = store.latest;
      if (result != null &&
          result.isStaleAt(DateTime.now()) &&
          _staleAnnounced != result.id) {
        _staleAnnounced = result.id;
        store.announce('stale');
      }
    });
    if (!store.settings.demo) {
      WidgetsBinding.instance.addPostFrameCallback((_) => store.connect());
    }
  }

  void _changed() {
    if (!mounted) return;
    if (!identical(_lastSettings, store.settings)) {
      _lastSettings = store.settings;
      _stopSpeech();
      _feedback.reset();
      _feedbackId = _staleAnnounced = null;
    }
    if (!store.consented && store.latest == null) _stopSpeech();
    setState(() {});
    final latest = store.latest, answer = store.answer;
    if (latest != null && latest.id != _feedbackId) {
      _feedbackId = latest.id;
      _latestFeedback = _feedback.evaluate(
        latest,
        store.settings,
        DateTime.now(),
      );
      if (_foreground && _latestFeedback!.vibrate) {
        unawaited(HapticFeedback.mediumImpact().catchError((Object _) {}));
      }
    }
    if (_foreground &&
        store.settings.autoSpeak &&
        store.voiceOutput &&
        !_speaking &&
        !store.asking &&
        latest != null &&
        !latest.isExample &&
        !latest.isStaleAt(DateTime.now()) &&
        latest.id != _lastSpoken) {
      _lastSpoken = latest.id;
      unawaited(
        _speak(
          analysisId: latest.id,
          language: latest.language,
          style: store.settings.briefSpeech ? 'brief' : 'full',
          exclude: _latestFeedback?.excluded ?? [],
        ),
      );
    } else if (_foreground &&
        store.settings.autoSpeak &&
        store.voiceOutput &&
        !_speaking &&
        answer != null &&
        answer.id != 'demo' &&
        answer.id != _lastAnswerSpoken) {
      _lastAnswerSpoken = answer.id;
      unawaited(_speak(questionId: answer.id));
    }
  }

  void _stopSpeech({bool announce = false}) {
    ++_speechGeneration;
    _lastSpoken = store.latest?.id;
    _lastAnswerSpoken = store.answer?.id;
    unawaited(_tts.stop().catchError((Object _) => 0));
    if (mounted) setState(() => _speaking = false);
    if (announce) store.announce('voiceStopped');
  }

  Future<void> _speak({
    String? analysisId,
    String? questionId,
    String? language,
    String style = 'full',
    List<String> exclude = const [],
  }) async {
    if (_speaking) return;
    final ticket = ++_speechGeneration;
    setState(() => _speaking = true);
    try {
      final text = questionId == "unavailable"
          ? store.answer!.text
          : await store.api.speechText(
              analysisId: analysisId,
              questionId: questionId,
              language: language,
              style: style,
              excludeFingerprints: exclude,
            );
      if (!mounted || !_foreground || ticket != _speechGeneration) return;
      await _tts.setLanguage(
        (language ?? store.settings.language) == 'fr' ? 'fr-FR' : 'en-US',
      );
      await _tts.awaitSpeakCompletion(true);
      if (!mounted || !_foreground || ticket != _speechGeneration) return;
      await _tts.speak(text);
      if (mounted && ticket == _speechGeneration) {
        setState(() => _speaking = false);
      }
    } catch (e) {
      if (mounted && ticket == _speechGeneration) {
        setState(() => _speaking = false);
        store.report(e);
      }
    }
  }

  void _repeat() {
    final result = store.latest;
    if (result == null) {
      store.announce('noRepeat');
    } else if (!store.voiceOutput || result.isExample) {
      store.announceText(result.description);
    } else {
      _stopSpeech();
      unawaited(_speak(analysisId: result.id, language: result.language));
    }
  }

  void _askAbout(Analysis item) {
    unawaited(store.select(item));
    setState(() => _tab = 1);
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _foreground = state == AppLifecycleState.resumed;
    if (!_foreground) _stopSpeech();
  }

  @override
  void dispose() {
    ++_speechGeneration;
    WidgetsBinding.instance.removeObserver(this);
    store.removeListener(_changed);
    _statusTimer?.cancel();
    unawaited(_tts.stop().catchError((Object _) => 0));
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final demo = store.settings.demo || store.capabilities['mode'] == 'demo';
    final pages = [
      LivePage(
        store: store,
        onAsk: _askAbout,
        onSpeak: (a) => _speak(analysisId: a.id, language: a.language),
        onRepeat: _repeat,
        onStopSpeech: () => _stopSpeech(announce: true),
      ),
      AssistantPage(
        store: store,
        onStopSpeech: () => _stopSpeech(),
        onSpeak: (a) => _speak(questionId: a.id),
      ),
      HistoryPage(
        store: store,
        onAsk: _askAbout,
        onSpeak: (a) => _speak(analysisId: a.id, language: a.language),
      ),
      SettingsPage(store: store),
    ];
    return Scaffold(
      appBar: AppBar(
        toolbarHeight:
            64 +
            (MediaQuery.textScalerOf(context).scale(18) - 18).clamp(0, 72) * 2,
        title: const Text(
          'Describe the World',
          style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800),
        ),
        actions: [
          IconButton(
            tooltip: 'Stop spoken audio',
            onPressed: () => _stopSpeech(announce: true),
            icon: const Icon(Icons.volume_off_outlined),
          ),
        ],
      ),
      body: SafeArea(
        child: Column(
          children: [
            Container(
              width: double.infinity,
              color: demo ? const Color(0xFFFFF0D1) : const Color(0xFFE0EEE6),
              padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 9),
              child: Text(
                demo
                    ? 'DEMO · No live AI analysis'
                    : store.connectionIssue
                    ? store.words.get('connectionLost')
                    : store.connected
                    ? 'CONNECTED · Permission required before streaming'
                    : store.connecting
                    ? 'Connecting to your backend…'
                    : 'OFFLINE · Check Settings',
                style: const TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
            if (store.notice != null)
              Padding(
                padding: const EdgeInsets.symmetric(
                  horizontal: 16,
                  vertical: 6,
                ),
                child: Semantics(
                  liveRegion: true,
                  label: store.notice!,
                  excludeSemantics: true,
                  child: Text(
                    store.notice!,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    textDirection: store.settings.language == 'ar'
                        ? TextDirection.rtl
                        : TextDirection.ltr,
                    style: const TextStyle(fontSize: 13),
                  ),
                ),
              ),
            if (store.error != null)
              Container(
                color: const Color(0xFFFFE5E0),
                padding: const EdgeInsets.only(left: 16),
                child: Row(
                  children: [
                    Expanded(
                      child: Semantics(
                        liveRegion: true,
                        label: store.error!,
                        excludeSemantics: true,
                        child: Text(
                          store.error!,
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(color: Color(0xFF802319)),
                        ),
                      ),
                    ),
                    IconButton(
                      tooltip: 'Dismiss message',
                      onPressed: store.clearError,
                      icon: const Icon(Icons.close),
                    ),
                  ],
                ),
              ),
            if (_speaking)
              const LinearProgressIndicator(
                semanticsLabel: 'Spoken audio active',
              ),
            Expanded(child: pages[_tab]),
          ],
        ),
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _tab,
        onDestinationSelected: (v) {
          if (_tab == 0 && v != 0) store.announce('paused');
          setState(() => _tab = v);
          if (v == 2) unawaited(store.loadHistory());
        },
        destinations: const [
          NavigationDestination(
            icon: Icon(Icons.videocam_outlined),
            selectedIcon: Icon(Icons.videocam),
            label: 'Live',
          ),
          NavigationDestination(
            icon: Icon(Icons.chat_bubble_outline),
            selectedIcon: Icon(Icons.chat_bubble),
            label: 'Ask AI',
          ),
          NavigationDestination(
            icon: Icon(Icons.bookmark_border),
            selectedIcon: Icon(Icons.bookmark),
            label: 'Saved',
          ),
          NavigationDestination(icon: Icon(Icons.tune), label: 'Settings'),
        ],
      ),
    );
  }
}
