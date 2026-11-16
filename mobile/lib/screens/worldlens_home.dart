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

  Future<void> _submit() async {
    if (_form.currentState?.validate() != true) return;
    FocusScope.of(context).unfocus();
    final password = _password.text;
    _password.clear();
    await widget.store.signIn(_username.text, password);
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
          'Sign in to WorldLens',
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
                      obscureText: true,
                      autocorrect: false,
                      enableSuggestions: false,
                      autofillHints: const [AutofillHints.password],
                      onFieldSubmitted: (_) => _submit(),
                      decoration: const InputDecoration(
                        labelText: 'Password',
                        counterText: '',
                      ),
                      validator: (value) => value == null || value.isEmpty
                          ? 'Enter your password.'
                          : null,
                    ),
                    const SizedBox(height: 16),
                    FilledButton(
                      onPressed: busy ? null : _submit,
                      child: Text(busy ? 'Connecting…' : 'Sign in'),
                    ),
                  ],
                ),
              ),
            ),
          ),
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
  });

  final VoidCallback? readSign;
  final VoidCallback ask, live;

  @override
  Widget build(BuildContext context) => ListView(
    padding: const EdgeInsets.all(20),
    children: [
      Section(
        'What would you like to do?',
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            _task(
              context,
              Icons.document_scanner_outlined,
              'Read a sign',
              readSign,
            ),
            const SizedBox(height: 12),
            _task(context, Icons.mic_none, 'Ask a question', ask),
            const SizedBox(height: 16),
            OutlinedButton.icon(
              onPressed: live,
              icon: const Icon(Icons.videocam_outlined),
              label: const Text('Describe surroundings'),
            ),
          ],
        ),
      ),
    ],
  );

  Widget _task(
    BuildContext context,
    IconData icon,
    String label,
    VoidCallback? action,
  ) => FilledButton(
    onPressed: action,
    style: FilledButton.styleFrom(
      minimumSize: const Size(0, 72),
      padding: const EdgeInsets.all(16),
      backgroundColor: worldLensYellow,
      foregroundColor: ink,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(14),
        side: const BorderSide(color: ink, width: 1.5),
      ),
    ),
    child: Row(
      children: [
        Icon(icon),
        const SizedBox(width: 12),
        Expanded(
          child: Text(
            label,
            style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800),
          ),
        ),
        const Icon(Icons.chevron_right),
      ],
    ),
  );
}
