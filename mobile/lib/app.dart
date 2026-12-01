import 'walking_cues.dart';

import 'package:image/image.dart' as imaging;

import 'dart:async';

import 'package:flutter_tts/flutter_tts.dart';
import 'package:flutter/foundation.dart';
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
import 'voice_language_picker.dart';
import 'server_speech.dart';
import 'screens/history_page.dart';
import 'screens/settings_page.dart';
import 'screens/sign_page.dart';
import 'screens/worldlens_home.dart';

enum _QuestionVoice { google, azure }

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
  final _serverSpeech = ServerSpeech();
  String? _voicePlayback;
  bool _speaking = false, _foreground = true;
  bool _localMode = false, _signCamera = false;
  bool _openPhotoPicker = false, _connectionAlerted = false;
  Future<void>? _urgentAudio;
  bool _wasConnected = false, _wasConsented = false;
  String? _lastSpoken, _lastAnswerSpoken, _finderKey;
  AppSettings? _lastSettings;
  final _walking = WalkingCues();
  final _feedback = FeedbackPolicy();

  String? _feedbackId, _staleAnnounced;
  Timer? _statusTimer;
  AppStore get store => widget.store;
  @override
  void initState() {
    super.initState();
    _localMode =
        widget.startInLocalMode ||
        (!store.settings.demo && !store.cloudAccount);
    if (_localMode || store.cloudAccount) _tab = live;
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
    if (store.connected && !_wasConnected && !_localMode) _tab = live;
    _wasConnected = store.connected;
    if (!identical(_lastSettings, store.settings)) {
      _lastSettings = store.settings;
      _stopSpeech();
      _feedback.reset();
      _feedbackId = _staleAnnounced = null;
    }
    setState(() {});
    final latest = store.latest, answer = store.answer;
    if (_tab == question && store.asking && answer == null) {
      _lastAnswerSpoken = null;
    }
    if (latest != null && latest.id != _feedbackId) {
      _feedbackId = latest.id;
      final feedback = _feedback.evaluate(
        latest,
        store.settings,
        DateTime.now(),
      );
      if (_foreground && feedback.vibrate && _tab != live) {
        unawaited(HapticFeedback.mediumImpact().catchError((Object _) {}));
      }
    }
    final finder = _livePage.currentState;
    if (!store.connectionIssue || !store.streaming) _connectionAlerted = false;
    if (_foreground &&
        _tab == live &&
        store.streaming &&
        store.connectionIssue &&
        !_connectionAlerted &&
        finder?.microphoneActive != true) {
      _connectionAlerted = true;
      _stopSpeech();
      unawaited(
        _speak(textOverride: 'Connection lost. Live assistance is paused.'),
      );
    }
    _walking.session(store.consented ? store.sessionId : null);
    if (_foreground &&
        _tab == live &&
        store.streaming &&
        store.connected &&
        store.settings.autoSpeak &&
        !store.connectionIssue &&
        finder?.microphoneActive != true &&
        latest != null) {
      final now = DateTime.now();
      final onDeviceDoors = !kIsWeb && defaultTargetPlatform == TargetPlatform.android;
      final hazard = (onDeviceDoors ? null : _walking.closedDoor(latest, now)) ??
          _walking.obstacle(latest, now);
      if (hazard != null) {
        if (_speaking) _stopSpeech();
        _lastSpoken = null;
        _urgentAudio = _speak(textOverride: hazard, language: latest.language);
        return;
      }
      if (!_walking.fresh(latest, now) ||
          _speaking || finder?.voiceActive == true || store.asking) {
        return;
      }
      final direction = _walking.direction(
        latest,
        finder?.walkingTarget ?? '',
        now,
      );
      final manualCue = finder?.currentCue;
      if (direction != null) {
        unawaited(_speak(textOverride: direction, language: latest.language));
      } else if (manualCue != null && _finderKey != manualCue.key) {
        _finderKey = manualCue.key;
        unawaited(
          _speak(textOverride: manualCue.text, language: latest.language),
        );
      } else if (latest.id != _lastSpoken) {
        _lastSpoken = latest.id;
        final bytes = latest.image;
        final width = bytes == null
            ? 0
            : imaging.JpegDecoder().startDecode(bytes)?.width ?? 0;
        final sign = _walking.sign(latest, now, width);
        if (sign != null) {
          unawaited(_speak(textOverride: sign, language: latest.language));
        }
      }
    } else if (_foreground &&
        _tab == question &&
        store.settings.autoSpeak &&
        store.voiceOutput &&
        !_speaking &&
        answer != null &&
        answer.id != 'demo' &&
        answer.id != _lastAnswerSpoken) {
      _lastAnswerSpoken = answer.id;
      unawaited(_speakAnswer(answer));
    }
  }

  void _stopSpeech({bool announce = false}) {
    ++_speechGeneration;
    _lastSpoken = store.latest?.id;
    _lastAnswerSpoken = store.answer?.id;
    unawaited(_tts.stop().catchError((Object _) => 0));
    if (mounted) setState(() => _speaking = false);
    unawaited(_serverSpeech.stop());
    if (announce) store.announce('voiceStopped');
  }

  Future<void> _speakMemoryCapture(Analysis item) async {
    final settings = store.settings;
    try {
      final frame = item.isDemo ? item : await store.api.analysis(item.id);
      if (mounted && _foreground && _tab == memory &&
          identical(settings, store.settings)) {
        await _speak(textOverride: frame.spokenDescription, language: frame.language);
      }
    } catch (error) {
      if (mounted && _tab == memory && identical(settings, store.settings)) {
        store.report(error);
      }
    }
  }

  Future<void> _speakAnswer(Answer answer, {
    String? prefix,
    VoidCallback? onStarted,
  }) => _speak(
    questionId: answer.isCaptureRead ? null : answer.id,
    language: answer.language,
    textOverride: answer.text,
    prefix: prefix,
    onStarted: onStarted,
  );

  Future<void> _speak({
    String? analysisId,
    String? questionId,
    String? language,
    String style = 'full',
    List<String> exclude = const [],
    String? textOverride,
    String? prefix,
    String? encodedAudio,
    VoidCallback? onStarted,
  }) async {
    if (_speaking) return;
    final ticket = ++_speechGeneration;
    setState(() => _speaking = true);
    try {
      final originalText =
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
      final text = plainReadingNotice(originalText);
      bool active() => mounted && _foreground && ticket == _speechGeneration;
      if (!active()) return;
      final locale = language ?? store.settings.language;
      var audio = store.useGoogleVoice ? encodedAudio : null;
      String? fallbackReason;
      String? provider;
      final hasQuestion = questionId != null && questionId != 'unavailable';
      final voices = [
        if (hasQuestion && locale != 'ar' && store.useGoogleVoice)
          _QuestionVoice.google,
        if (hasQuestion && store.useAzureSpeech) _QuestionVoice.azure,
      ];
      final requestsServerVoice = voices.isNotEmpty;
      var azureAudio = false;
      for (final voice in voices) {
        if (!active()) return;
        final requestsAzure = voice == _QuestionVoice.azure;
        setState(
          () => _voicePlayback = requestsAzure
              ? 'Requesting Azure Speech…'
              : 'Requesting Google HD voice…',
        );
        try {
          final payload = await store.api.questionSpeechWithVoice(
            questionId!,
            language: locale,
            azureSpeech: requestsAzure,
          );
          final wav = payload['audio_wav'];
          final spoken = payload['text'];
          final matches =
              spoken == text ||
              (requestsAzure && spoken is String && spoken.endsWith(' $text'));
          if (matches &&
              (!requestsAzure ||
                  (payload['audio_provider'] == 'azure_speech' &&
                      payload['language'] == locale)) &&
              wav is String &&
              wav.isNotEmpty) {
            audio = wav;
            provider = payload['audio_provider'] as String?;
            azureAudio = requestsAzure && spoken != text;
            break;
          }
          fallbackReason = 'Server returned no matching audio';
        } on TimeoutException {
          fallbackReason = 'Server audio timed out';
          break;
        } catch (_) {
          fallbackReason = 'Server audio request failed';
        }
      }
      if (!active()) return;
      if (audio != null && prefix != null && !azureAudio) {
        await speakReading(_tts, prefix, locale, active, onStarted: onStarted);
      }
      final played = await _serverSpeech.play(
        audio,
        active,
        onStarted: () {
          if (requestsServerVoice && active()) {
            setState(
              () => _voicePlayback = switch (provider) {
                'azure_speech' => 'Playing Azure Speech',
                'chirp' => 'Playing Google HD voice',
                'piper' => 'Playing Piper fallback',
                _ => 'Playing server audio · provider unreported',
              },
            );
          }
          if (prefix == null || azureAudio) onStarted?.call();
        },
      );
      if (!played && active()) {
        if (requestsServerVoice) {
          final reason = fallbackReason ?? 'Server audio could not play';
          setState(() => _voicePlayback = 'Android voice · $reason');
        }
        final fallback = prefix != null && (audio == null || azureAudio)
            ? '$prefix $text'
            : text;
        await speakReading(
          _tts,
          fallback,
          locale,
          active,
          onStarted: audio != null && prefix != null && !azureAudio
              ? null
              : onStarted,
        );
      }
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
      if (cue == null) {
        store.announceText('Waiting for a fresh view.');
        return;
      }
      _stopSpeech();
      unawaited(
        _speak(textOverride: cue.text, language: store.latest?.language),
      );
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

  void _openFinder() {
    _openLiveMode(ScanMode.describe);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && _tab == live) _livePage.currentState?.openFinder();
    });
  }

  void _navigate(int page) {
    if (_tab == page) return;
    _stopSpeech();
    setState(() {
      if (_tab == photo && page == live) {
        _livePage.currentState?.resumeAfterPhoto();
      }
      _tab = page;
      if (page != sign) _signCamera = false;
      if (page != photo) _openPhotoPicker = false;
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
    unawaited(_serverSpeech.dispose());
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
        find: _openFinder,
        photo: mediaReady ? () => _navigate(photo) : null,
        photoHint: mediaReady ? null : unavailable,
      ),
      LivePage(
        key: _livePage,
        store: store,
        active: _tab == live && !showLogin,
        voicePlayback: store.useGoogleVoice || store.useAzureSpeech ? _voicePlayback : null,
        onMenu: (action) => _navigate(
          {'settings': settings, 'memory': memory, 'home': home}[action]!,
        ),
        lastSign: () => _walking.lastSign,
        resetFinder: _walking.resetFinder,
        onAsk: _askAbout,
        onSpeak: (a) => _speak(analysisId: a.id, language: a.language),
        onRepeat: _repeat,
        onStopSpeech: () => _stopSpeech(announce: true),
        onPauseSpeech: () => _stopSpeech(),
        onDoorAlert: (text, language) {
          if (!_foreground || _tab != live || !store.consented) return;
          if (_speaking) _stopSpeech();
          _urgentAudio = _speak(textOverride: text, language: language);
        },
        onCommandSpeech: (text, {language}) async {
          final session = store.sessionId;
          await _urgentAudio;
          if (mounted &&
              _foreground &&
              _tab == live &&
              store.sessionId == session) {
            await _speak(textOverride: text, language: language);
          }
        },
        onAnswerSpeech: (answer, prefix, onStarted) async {
          final session = store.sessionId;
          await _urgentAudio;
          if (mounted &&
              _foreground &&
              _tab == live &&
              store.sessionId == session) {
            await _speakAnswer(answer, prefix: prefix, onStarted: onStarted);
          }
        },
        onOpenGallery: () {
          _openPhotoPicker = true;
          _navigate(photo);
        },
      ),
      AssistantPage(
        active: _tab == question && !showLogin,
        openLive: () => _navigate(live),
        openPhoto: mediaReady ? () => _navigate(photo) : null,
        store: store,
        onStopSpeech: () => _stopSpeech(),
        onSpeak: _speakAnswer,
      ),
      HistoryPage(
        store: store,
        onAsk: _askAbout,
        onSpeak: _speakMemoryCapture,
        onSpeakSign: (reading) => _speak(
          textOverride: reading.text,
          language: reading.language,
          encodedAudio: reading.audio,
        ),
        onSpeakAnswer: _speakAnswer,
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
          openPicker: _openPhotoPicker,
          onAsk: _askAbout,
          onSpeak: (text) => _speak(textOverride: text),
        )
      else
        const SizedBox.shrink(),
    ];
    final cameraOn = store.streaming || _signCamera;
    final rootPage = store.settings.demo && !_localMode ? home : live;
    final cameraHome = !showLogin && _tab == live && !store.settings.demo;
    return PopScope(
      canPop: showLogin || _tab == rootPage,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop && !showLogin) _navigate(rootPage);
      },
      child: Scaffold(
        appBar: cameraHome
            ? null
            : AppBar(
                toolbarHeight:
                    64 +
                    (MediaQuery.textScalerOf(context).scale(18) - 18).clamp(
                          0,
                          72,
                        ) *
                        2,
                leading: !showLogin && _tab != rootPage
                    ? IconButton(
                        tooltip: 'Home',
                        icon: const Icon(Icons.arrow_back),
                        onPressed: () => _navigate(rootPage),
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
                        style: TextStyle(
                          fontSize: 18,
                          fontWeight: FontWeight.w800,
                        ),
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
              else if (!showLogin && !cameraHome)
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
                  ((_tab == live && !cameraHome) || _tab == question))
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
        bottomNavigationBar: showLogin || cameraHome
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
                    _navigate(value == 1 ? memory : rootPage),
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
                decoration: const InputDecoration(labelText: 'Description and fallback language'),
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
              VoiceLanguagePicker(store: store),
              if (defaultTargetPlatform == TargetPlatform.android)
                SwitchListTile(
                  title: const Text('Hold Volume Up to find an object'),
                  subtitle: const Text(
                    'While the live camera is running, hold Volume Up until it vibrates, say the object name, then release.',
                  ),
                  value: store.volumeTalkEnabled,
                  onChanged: store.setVolumeTalkEnabled,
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
              if (store.capabilities['chirp_voice'] == true)
                SwitchListTile(
                  title: const Text('Google HD voice'),
                  subtitle: const Text(
                    'Sends answer and sign text to Google to generate audio. Android speech is available as a fallback.',
                  ),
                  value: store.googleVoiceEnabled,
                  onChanged: store.setGoogleVoiceEnabled,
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
