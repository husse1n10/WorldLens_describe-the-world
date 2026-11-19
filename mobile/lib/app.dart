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
import 'screens/photo_page.dart';
import 'api.dart';
import 'reading_voice.dart';
import 'screens/history_page.dart';
import 'screens/settings_page.dart';
import 'screens/sign_page.dart';
import 'screens/worldlens_home.dart';

class WorldApp extends StatelessWidget {
  const WorldApp({
    super.key,
    required this.store,
    this.startInLocalMode = false,
  });
  final AppStore store;
  final bool startInLocalMode;
  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'WorldLens',
    debugShowCheckedModeBanner: false,
    theme: ThemeData(
      useMaterial3: true,
      fontFamily: 'Atkinson Next',
      materialTapTargetSize: MaterialTapTargetSize.padded,
      scaffoldBackgroundColor: canvas,
      colorScheme: ColorScheme.fromSeed(
        seedColor: teal,
        primary: teal,
        surface: canvas,
        onSurface: ink,
      ),
      appBarTheme: const AppBarTheme(
        backgroundColor: canvas,
        surfaceTintColor: Colors.transparent,
        foregroundColor: ink,
        centerTitle: false,
      ),
      textTheme: ThemeData.light().textTheme
          .apply(fontFamily: 'Atkinson Next', bodyColor: ink, displayColor: ink)
          .copyWith(
            bodyMedium: const TextStyle(
              fontFamily: 'Atkinson Next',
              fontSize: 16,
              height: 1.45,
              color: ink,
            ),
            titleLarge: const TextStyle(
              fontFamily: 'Atkinson Next',
              fontSize: 22,
              height: 1.24,
              fontWeight: FontWeight.w700,
              color: ink,
            ),
            labelLarge: const TextStyle(
              fontFamily: 'Atkinson Next',
              fontSize: 16,
              fontWeight: FontWeight.w700,
            ),
          ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          minimumSize: const Size(48, 52),
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(14),
          ),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          minimumSize: const Size(48, 52),
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(14),
          ),
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: Colors.white,
        focusedBorder: OutlineInputBorder(
          borderSide: const BorderSide(color: Color(0xFF175DA1), width: 3),
          borderRadius: BorderRadius.circular(14),
        ),
        border: OutlineInputBorder(borderRadius: BorderRadius.circular(14)),
      ),
      navigationBarTheme: const NavigationBarThemeData(
        backgroundColor: Colors.white,
        indicatorColor: Color(0xFFFFE96B),
      ),
    ),
    home: WorldHome(store: store, startInLocalMode: startInLocalMode),
  );
}

class WorldHome extends StatefulWidget {
  const WorldHome({
    super.key,
    required this.store,
    this.startInLocalMode = false,
  });
  final AppStore store;
  final bool startInLocalMode;
  @override
  State<WorldHome> createState() => _WorldHomeState();
}

class _WorldHomeState extends State<WorldHome> with WidgetsBindingObserver {
  static const home = 0,
      live = 1,
      question = 2,
      memory = 3,
      settings = 4,
      sign = 5,
      photo = 6;
  int _tab = home, _speechGeneration = 0;
  final _livePage = GlobalKey<LivePageState>();
  final FlutterTts _tts = FlutterTts();
  bool _speaking = false, _foreground = true;
  bool _localMode = false, _signCamera = false;
  bool _wasConnected = false, _wasConsented = false;
  String? _lastSpoken, _lastAnswerSpoken, _finderKey, _finderSession;
  AppSettings? _lastSettings;
  final _feedback = FeedbackPolicy();
  FeedbackDecision? _latestFeedback;
  String? _feedbackId, _staleAnnounced;
  Timer? _statusTimer;
  AppStore get store => widget.store;
  @override
  void initState() {
    super.initState();
    _localMode =
        widget.startInLocalMode ||
        (!store.settings.demo && !store.cloudAccount);
    if (_localMode) _tab = live;
    _wasConnected = store.connected;
    _wasConsented = store.consented;
    WidgetsBinding.instance.addObserver(this);
    store.addListener(_changed);
    _lastSettings = store.settings;
    _statusTimer = Timer.periodic(const Duration(seconds: 15), (_) {
      if (!mounted || !_foreground) return;
      store.expireMemory();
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
    if ((!store.connected && _wasConnected) ||
        (!store.consented && _wasConsented)) {
      _stopSpeech();
    }
    _wasConsented = store.consented;
    if (store.connected && !_wasConnected && !_localMode) _tab = home;
    _wasConnected = store.connected;
    if (!identical(_lastSettings, store.settings)) {
      _lastSettings = store.settings;
      _stopSpeech();
      _feedback.reset();
      _feedbackId = _staleAnnounced = null;
    }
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
    final finder = _livePage.currentState;
    final cue = finder?.currentCue;
    if (cue == null || _finderSession != store.sessionId) _finderKey = null;
    _finderSession = store.sessionId;
    if (_foreground &&
        _tab == live &&
        store.settings.autoSpeak &&
        store.voiceOutput &&
        !_speaking &&
        !store.asking &&
        latest != null &&
        !latest.isExample &&
        !latest.isStaleAt(DateTime.now()) &&
        latest.id != _lastSpoken) {
      _lastSpoken = latest.id;
      if (finder?.finding == true && latest.scanOptions['mode'] == 'find') {
        if (cue == null || _finderKey == cue.key) return;
        _finderKey = cue.key;
        unawaited(_speak(textOverride: cue.text, language: latest.language));
        return;
      }
      unawaited(
        _speak(
          analysisId: latest.id,
          language: latest.language,
          style: store.settings.briefSpeech ? 'brief' : 'full',
          exclude: _latestFeedback?.excluded ?? [],
        ),
      );
    } else if (_foreground &&
        _tab == question &&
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
    String? textOverride,
  }) async {
    if (_speaking) return;
    final ticket = ++_speechGeneration;
    setState(() => _speaking = true);
    try {
      final text =
          textOverride ??
          (questionId == "unavailable"
              ? store.answer!.text
              : await store.api.speechText(
                  analysisId: analysisId,
                  questionId: questionId,
                  language: language,
                  style: style,
                  excludeFingerprints: exclude,
                ));
      if (!mounted || !_foreground || ticket != _speechGeneration) return;
      await speakReading(
        _tts,
        text,
        language ?? store.settings.language,
        () => mounted && _foreground && ticket == _speechGeneration,
      );
      if (mounted && ticket == _speechGeneration) {
        setState(() => _speaking = false);
      }
    } catch (e) {
      if (mounted && ticket == _speechGeneration) {
        setState(() => _speaking = false);
        store.report(
          e is ReadingVoiceUnavailable ? ApiException(e.toString()) : e,
        );
      }
    }
  }

  void _repeat() {
    if (_livePage.currentState?.finding == true && store.streaming) {
      final cue = _livePage.currentState?.currentCue;
      if (cue == null) {store.announceText('Waiting for a fresh view.'); return;}
      _stopSpeech();
      unawaited(_speak(textOverride: cue.text, language: store.latest?.language));
      return;
    }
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
    _navigate(question);
  }

  void _openLiveMode(ScanMode mode) {
    _livePage.currentState?.selectMode(mode);
    _navigate(live);
  }

  void _navigate(int page) {
    if (_tab == page) return;
    _stopSpeech();
    setState(() {
      _tab = page;
      if (page != sign) _signCamera = false;
    });
    if (page == memory) unawaited(store.loadHistory());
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
    final showLogin =
        !store.connected &&
        !_localMode &&
        (store.cloudAccount || store.settings.demo);
    final mediaReady =
        store.connected &&
        !store.streaming &&
        store.capabilities['privacy_ready'] == true;
    final signReady =
        mediaReady &&
        (store.capabilities['sign_consent_version'] != null ||
            store.capabilities['azure_sign_consent_version'] != null);
    final unavailable = store.streaming
        ? 'Stop the live camera to use this action.'
        : !store.connected
        ? 'Connect to WorldLens in Settings.'
        : 'Image processing is unavailable on the server.';
    final pages = [
      WorldLensActions(
        readSign: signReady ? () => _navigate(sign) : null,
        signHint: signReady ? null : unavailable,
        ask: () => _navigate(question),
        live: () => _openLiveMode(ScanMode.describe),
        find: store.streaming ? null : () => _openLiveMode(ScanMode.find),
        findHint: store.streaming
            ? 'Stop the live camera to change modes.'
            : null,
        photo: mediaReady ? () => _navigate(photo) : null,
        photoHint: mediaReady ? null : unavailable,
      ),
      LivePage(
        key: _livePage,
        store: store,
        onAsk: _askAbout,
        onSpeak: (a) => _speak(analysisId: a.id, language: a.language),
        onRepeat: _repeat,
        onStopSpeech: () => _stopSpeech(announce: true),
      ),
      AssistantPage(
        active: _tab == question && !showLogin,
        openLive: () => _navigate(live),
        openPhoto: mediaReady ? () => _navigate(photo) : null,
        store: store,
        onStopSpeech: () => _stopSpeech(),
        onSpeak: (a) => _speak(questionId: a.id),
      ),
      HistoryPage(
        store: store,
        onAsk: _askAbout,
        onSpeak: (a) => _speak(analysisId: a.id, language: a.language),
        onSpeakSign: (reading) =>
            _speak(textOverride: reading.text, language: reading.language),
        onSpeakAnswer: (answer) => _speak(questionId: answer.id),
      ),
      store.cloudAccount ? _cloudSettings() : SettingsPage(store: store),
      if (_tab == sign)
        SignPage(
          store: store,
          onCamera: (active) {
            if (mounted && _tab == sign) setState(() => _signCamera = active);
          },
        )
      else
        const SizedBox.shrink(),
      if (_tab == photo)
        PhotoPage(
          store: store,
          onAsk: _askAbout,
          onSpeak: (text) => _speak(textOverride: text),
        )
      else
        const SizedBox.shrink(),
    ];
    final cameraOn = store.streaming || _signCamera;
    final rootPage = _localMode ? live : home;
    return PopScope(
      canPop: showLogin || _tab == rootPage,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop && !showLogin) _navigate(rootPage);
      },
      child: Scaffold(
        appBar: AppBar(
          toolbarHeight:
              64 +
              (MediaQuery.textScalerOf(context).scale(18) - 18).clamp(0, 72) *
                  2,
          leading: !showLogin && _tab != home && _tab != memory
              ? IconButton(
                  tooltip: 'Home',
                  icon: const Icon(Icons.arrow_back),
                  onPressed: () => _navigate(home),
                )
              : null,
          title: const Row(
            children: [
              CircleAvatar(
                radius: 16,
                backgroundColor: worldLensYellow,
                foregroundColor: ink,
                child: Icon(Icons.visibility_outlined, size: 20),
              ),
              SizedBox(width: 8),
              Flexible(
                child: Text(
                  'WorldLens',
                  style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800),
                ),
              ),
            ],
          ),
          actions: [
            if (_speaking)
              IconButton(
                tooltip: 'Stop spoken audio',
                onPressed: () => _stopSpeech(announce: true),
                icon: const Icon(Icons.volume_off_outlined),
              ),
            if (!showLogin)
              IconButton(
                tooltip: 'Settings',
                icon: const Icon(Icons.tune),
                onPressed: () => _navigate(settings),
              ),
          ],
        ),
        body: SafeArea(
          child: Column(
            children: [
              if (!showLogin && store.streaming && _tab != live)
                SizedBox(
                  width: double.infinity,
                  child: TextButton.icon(
                    onPressed: () => _navigate(live),
                    icon: const Icon(Icons.videocam),
                    label: const Text('Camera on · Open live controls'),
                  ),
                )
              else if (!showLogin)
                Container(
                  width: double.infinity,
                  color: demo
                      ? const Color(0xFFFFF0D1)
                      : const Color(0xFFF0F4FA),
                  padding: const EdgeInsets.symmetric(
                    horizontal: 20,
                    vertical: 9,
                  ),
                  child: Text(
                    demo
                        ? 'DEMO · No live AI analysis'
                        : store.connectionIssue
                        ? store.words.get('connectionLost')
                        : store.connected
                        ? (cameraOn ? 'Camera on' : 'Camera off')
                        : store.connecting
                        ? 'Connecting to your backend…'
                        : 'OFFLINE · Check Settings',
                    style: const TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
              if (!showLogin &&
                  store.notice != null &&
                  (_tab == live || _tab == question))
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
              Expanded(
                child: showLogin
                    ? WorldLensSignIn(
                        store: store,
                        onLocal: () {
                          setState(() => _localMode = true);
                          _navigate(settings);
                        },
                      )
                    : IndexedStack(
                        index: _tab,
                        children: [
                          for (final (index, page) in pages.indexed)
                            Semantics(
                              scopesRoute: true,
                              namesRoute: true,
                              explicitChildNodes: true,
                              label: const [
                                'Home',
                                'Live camera',
                                'Ask a question',
                                'Memory',
                                'Settings',
                                'Read a sign',
                                'Analyze a photo',
                              ][index],
                              child: page,
                            ),
                        ],
                      ),
              ),
            ],
          ),
        ),
        bottomNavigationBar: showLogin
            ? null
            : _localMode
            ? NavigationBar(
                selectedIndex: switch (_tab) {
                  question => 1,
                  memory => 2,
                  settings => 3,
                  _ => 0,
                },
                onDestinationSelected: (value) =>
                    _navigate([live, question, memory, settings][value]),
                destinations: const [
                  NavigationDestination(
                    icon: Icon(Icons.videocam_outlined),
                    label: 'Live',
                  ),
                  NavigationDestination(
                    icon: Icon(Icons.chat_bubble_outline),
                    label: 'Ask AI',
                  ),
                  NavigationDestination(
                    icon: Icon(Icons.bookmark_border),
                    label: 'Saved',
                  ),
                  NavigationDestination(
                    icon: Icon(Icons.tune),
                    label: 'Settings',
                  ),
                ],
              )
            : NavigationBar(
                selectedIndex: _tab == memory ? 1 : 0,
                onDestinationSelected: (value) =>
                    _navigate(value == 1 ? memory : home),
                destinations: const [
                  NavigationDestination(
                    icon: Icon(Icons.home_outlined),
                    selectedIcon: Icon(Icons.home),
                    label: 'Home',
                  ),
                  NavigationDestination(
                    icon: Icon(Icons.history),
                    label: 'Memory',
                  ),
                ],
              ),
      ),
    );
  }

  Widget _cloudSettings() => ListView(
    padding: const EdgeInsets.all(20),
    children: [
      Section(
        'Settings',
        child: InfoCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              DropdownButtonFormField<String>(
                key: ValueKey(store.settings.language),
                initialValue: store.settings.language,
                decoration: const InputDecoration(labelText: 'Spoken language'),
                items: const [
                  DropdownMenuItem(value: 'en', child: Text('English')),
                  DropdownMenuItem(value: 'fr', child: Text('Français')),
                ],
                onChanged: (value) {
                  if (value != null) {
                    unawaited(store.updateVoicePreferences(language: value));
                  }
                },
              ),
              SwitchListTile(
                title: const Text('Automatic speech'),
                subtitle: const Text(
                  'Speak camera cues and new results. Read aloud is always available for sign readings.',
                ),
                value: store.settings.autoSpeak,
                onChanged: (value) =>
                    store.updateVoicePreferences(autoSpeak: value),
              ),
              OutlinedButton(
                onPressed: store.streaming
                    ? null
                    : () async {
                        try {
                          await store.signOut();
                          if (mounted) {
                            setState(() {
                              _localMode = false;
                              _tab = home;
                            });
                          }
                        } catch (e) {
                          store.report(e);
                        }
                      },
                child: const Text('Sign out'),
              ),
              if (store.streaming)
                const Text('Stop the live camera before signing out.'),
            ],
          ),
        ),
      ),
    ],
  );
}
