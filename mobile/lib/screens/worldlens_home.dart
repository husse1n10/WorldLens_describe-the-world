import 'package:flutter/material.dart';

import '../store.dart';
import '../widgets.dart';

const worldLensYellow = Color(0xFFFFD60A);

class WorldLensSignIn extends StatefulWidget {
  const WorldLensSignIn({
    super.key,
    required this.store,
    required this.onLocal,
  });

  final AppStore store;
  final VoidCallback onLocal;

  @override
  State<WorldLensSignIn> createState() => _WorldLensSignInState();
}

class _WorldLensSignInState extends State<WorldLensSignIn> {
  final _form = GlobalKey<FormState>();
  final _username = TextEditingController();
  final _password = TextEditingController();
  bool _showPassword = false, _signupAvailable = false, _creating = false;
  String _status = '';

  @override
  void initState() {
    super.initState();
    widget.store.signupAvailable().then((value) {if (mounted) setState(() => _signupAvailable = value);});
  }

  Future<void> _submit() async {
    if (_form.currentState?.validate() != true) return;
    FocusScope.of(context).unfocus();
    final password = _password.text;
    if (_creating) {
      if (await widget.store.register(_username.text, password) && mounted) {
        _password.clear();
        setState(() { _creating = false; _status = 'Account created. Sign in with your password.'; });
      }
    } else {
      await widget.store.signIn(_username.text, password);
    }
  }

  @override
  void dispose() {
    _username.dispose();
    _password.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final busy = widget.store.signingIn || widget.store.connecting;
    return ListView(
      padding: const EdgeInsets.all(20),
      children: [
        Section(
          _creating ? 'Create your account' : 'Sign in to WorldLens',
          subtitle:
              'Read signs, ask questions, and revisit what your camera saw.',
          child: InfoCard(
            child: Form(
              key: _form,
              child: AutofillGroup(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    TextFormField(
                      controller: _username,
                      enabled: !busy,
                      maxLength: 32,
                      autocorrect: false,
                      autofillHints: const [AutofillHints.username],
                      textInputAction: TextInputAction.next,
                      decoration: const InputDecoration(
                        labelText: 'Username',
                        counterText: '',
                      ),
                      validator: (value) =>
                          value == null || value.trim().isEmpty
                          ? 'Enter your username.'
                          : null,
                    ),
                    const SizedBox(height: 12),
                    TextFormField(
                      controller: _password,
                      enabled: !busy,
                      maxLength: 128,
                      obscureText: !_showPassword,
                      autocorrect: false,
                      enableSuggestions: false,
                      autofillHints: [_creating ? AutofillHints.newPassword : AutofillHints.password],
                      onFieldSubmitted: (_) => _submit(),
                      decoration: InputDecoration(
                        labelText: 'Password',
                        suffixIcon: IconButton(
                          tooltip: _showPassword
                              ? 'Hide password'
                              : 'Show password',
                          onPressed: busy
                              ? null
                              : () => setState(
                                  () => _showPassword = !_showPassword,
                                ),
                          icon: Icon(
                            _showPassword
                                ? Icons.visibility_off_outlined
                                : Icons.visibility_outlined,
                          ),
                        ),
                        counterText: '',
                      ),
                      validator: (value) => value == null || value.isEmpty
                          ? 'Enter your password.'
                          : _creating && value.length < 15 ? 'Use at least 15 characters.' : null,
                    ),
                    const SizedBox(height: 16),
                    FilledButton(
                      onPressed: busy ? null : _submit,
                      child: Text(busy ? 'Connecting…' : _creating ? 'Create account' : 'Sign in'),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
        if (_status.isNotEmpty) Semantics(liveRegion: true, child: Text(_status)),
        if (_signupAvailable) TextButton(
          onPressed: busy ? null : () { _password.clear(); setState(() { _creating = !_creating; _status = ''; }); },
          child: Text(_creating ? 'Back to sign in' : 'Create an account'),
        ),
        if (widget.store.cloudAccount && widget.store.settings.token.isNotEmpty)
          OutlinedButton.icon(
            onPressed: busy ? null : widget.store.connect,
            icon: const Icon(Icons.refresh),
            label: const Text('Retry saved connection'),
          ),
        TextButton(
          onPressed: busy ? null : widget.onLocal,
          child: const Text('Local server or demo'),
        ),
      ],
    );
  }
}

class WorldLensActions extends StatelessWidget {
  const WorldLensActions({
    super.key,
    required this.readSign,
    required this.ask,
    required this.live,
    required this.find,
    required this.photo,
    this.signHint,
    this.findHint,
    this.photoHint,
  });
  final VoidCallback? readSign, find, photo;
  final VoidCallback ask, live;
  final String? signHint, findHint, photoHint;

  @override
  Widget build(BuildContext context) => ListView(
    padding: const EdgeInsets.fromLTRB(20, 20, 20, 28),
    children: [
      Section(
        'What would you like to do?',
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            _HomeAction(
              icon: Icons.center_focus_strong_outlined,
              title: 'Live session',
              detail: 'Start the camera to describe surroundings or ask for help by voice.',
              action: live,
              primary: true,
            ),
            _HomeAction(
              icon: Icons.document_scanner_outlined,
              title: 'Read a sign',
              detail:
                  signHint ?? 'Point your camera at text and hear it aloud.',
              action: readSign,
            ),
            _HomeAction(
              icon: Icons.graphic_eq,
              title: 'Ask a question',
              detail: 'Ask about a photo or a recent camera view.',
              action: ask,
            ),
            _HomeAction(
              icon: Icons.search,
              title: 'Find an object',
              detail: findHint ?? 'Choose an object and hear where it appears.',
              action: find,
            ),
            _HomeAction(
              icon: Icons.photo_library_outlined,
              title: 'Analyze a photo',
              detail: photoHint ?? 'Choose a picture already on your phone.',
              action: photo,
            ),
          ],
        ),
      ),
    ],
  );
}

class _HomeAction extends StatelessWidget {
  const _HomeAction({
    required this.icon,
    required this.title,
    required this.detail,
    required this.action,
    this.primary = false,
  });
  final IconData icon;
  final String title, detail;
  final VoidCallback? action;
  final bool primary;

  @override
  Widget build(BuildContext context) {
    final large = MediaQuery.textScalerOf(context).scale(16) >= 24;
    final tint = switch (icon) {
      Icons.graphic_eq => const Color(0xFFEDE5FB),
      Icons.search => const Color(0xFFDDF2E8),
      Icons.photo_library_outlined => const Color(0xFFFBE8D6),
      _ => const Color(0xFFE1ECFA),
    };
    final accent = primary ? worldLensYellow : teal;
    final foreground = primary ? Colors.white : ink;
    final symbol = ExcludeSemantics(
      child: DecoratedBox(
        decoration: BoxDecoration(
          color: primary ? worldLensYellow : tint,
          borderRadius: BorderRadius.circular(14),
        ),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Icon(icon, size: primary ? 30 : 24, color: ink),
        ),
      ),
    );
    final copy = Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          title,
          style: TextStyle(
            fontSize: primary ? 25 : 20,
            height: 1.2,
            fontWeight: FontWeight.w700,
            color: foreground,
          ),
        ),
        const SizedBox(height: 5),
        Text(
          detail,
          style: TextStyle(
            fontSize: 16,
            height: 1.4,
            color: primary ? const Color(0xFFDAE6F6) : const Color(0xFF3E5064),
          ),
        ),
      ],
    );
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Semantics(
        button: true,
        enabled: action != null,
        label: title,
        hint: detail,
        onTap: action,
        child: ExcludeSemantics(
          child: Material(
            color: primary ? const Color(0xFF112D47) : Colors.white,
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(primary ? 24 : 18),
              side: BorderSide(color: primary ? teal : const Color(0xFFB8C6D5)),
            ),
            clipBehavior: Clip.antiAlias,
            child: InkWell(
              onTap: action,
              child: Padding(
                padding: EdgeInsets.all(primary ? 22 : 16),
                child: primary || large
                    ? Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              symbol,
                              const Spacer(),
                              Icon(
                                action == null
                                    ? Icons.lock_outline
                                    : Icons.arrow_forward,
                                color: accent,
                              ),
                            ],
                          ),
                          const SizedBox(height: 16),
                          copy,
                        ],
                      )
                    : Row(
                        children: [
                          symbol,
                          const SizedBox(width: 14),
                          Expanded(child: copy),
                          const SizedBox(width: 6),
                          Icon(
                            action == null
                                ? Icons.lock_outline
                                : Icons.chevron_right,
                            color: accent,
                          ),
                        ],
                      ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
