import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../api.dart';
import '../session.dart';
import '../strings.dart';

class LoginScreen extends ConsumerStatefulWidget {
  const LoginScreen({super.key});

  @override
  ConsumerState<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends ConsumerState<LoginScreen> {
  final _identifier = TextEditingController();
  final _password = TextEditingController();
  final _otp = TextEditingController();
  bool _isStudent = true;
  bool _otpStep = false;
  bool _busy = false;
  String? _error;
  String? _hint;

  @override
  void dispose() {
    _identifier.dispose();
    _password.dispose();
    _otp.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final session = ref.read(sessionProvider);
    final identifier = _identifier.text.trim();
    if (_busy) return;
    if (identifier.isEmpty ||
        (!_isStudent && _password.text.isEmpty && !_otpStep) ||
        (_otpStep && _otp.text.length != 6)) {
      setState(() => _error = _otpStep
          ? t('Enter the six-digit code.')
          : t('Complete the sign-in fields.'));
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      if (!_otpStep) {
        final devOtp = await session.requestOtp(identifier,
            password: _isStudent ? null : _password.text);
        if (!mounted) return;
        _password.clear();
        setState(() {
          _otpStep = true;
          _hint = devOtp != null ? 'Test mode code: $devOtp' : t('codeSent');
        });
      } else {
        await session.verifyOtp(identifier, _otp.text.trim(),
            isStudent: _isStudent);
      }
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } on PlatformException catch (e) {
      if (mounted)
        setState(() => _error = e.code == 'DEVICE_KEY'
            ? 'Secure signing is unavailable on this phone. Ask your warden for an in-person check.'
            : 'Could not access secure storage. Unlock your phone and try again.');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 400),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Center(
                      child: Image.asset('assets/ggu.png',
                          width: 192,
                          semanticLabel: 'Godavari Global University')),
                  const SizedBox(height: 32),
                  Text(t('appTitle'),
                      style: Theme.of(context).textTheme.headlineMedium,
                      textAlign: TextAlign.center),
                  const SizedBox(height: 24),
                  if (!_otpStep) const LanguagePicker(),
                  if (!_otpStep)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 12),
                      child: Text(
                        _isStudent
                            ? t('studentHint')
                            : 'Use your staff email and password to receive a code.',
                        textAlign: TextAlign.center,
                      ),
                    ),
                  if (!_otpStep) ...[
                    SegmentedButton<bool>(
                      segments: [
                        ButtonSegment(value: true, label: Text(t('student'))),
                        ButtonSegment(value: false, label: Text(t('staff'))),
                      ],
                      selected: {_isStudent},
                      onSelectionChanged: _busy
                          ? null
                          : (s) => setState(() {
                                _isStudent = s.first;
                                _identifier.clear();
                                _password.clear();
                                _error = null;
                              }),
                    ),
                    const SizedBox(height: 16),
                    TextField(
                      controller: _identifier,
                      enabled: !_busy,
                      keyboardType: _isStudent
                          ? TextInputType.text
                          : TextInputType.emailAddress,
                      textCapitalization: _isStudent
                          ? TextCapitalization.characters
                          : TextCapitalization.none,
                      autocorrect: false,
                      decoration: InputDecoration(
                        labelText: _isStudent ? t('rollNumber') : t('email'),
                        border: const OutlineInputBorder(),
                      ),
                    ),
                    if (!_isStudent) ...[
                      const SizedBox(height: 12),
                      TextField(
                        controller: _password,
                        enabled: !_busy,
                        obscureText: true,
                        decoration: InputDecoration(
                            labelText: t('password'),
                            border: const OutlineInputBorder()),
                      ),
                    ],
                  ] else ...[
                    Text(_hint ?? '', textAlign: TextAlign.center),
                    const SizedBox(height: 16),
                    TextField(
                      controller: _otp,
                      autofocus: true,
                      keyboardType: TextInputType.number,
                      maxLength: 6,
                      inputFormatters: [FilteringTextInputFormatter.digitsOnly],
                      decoration: InputDecoration(
                          labelText: t('code'),
                          border: const OutlineInputBorder()),
                    ),
                  ],
                  if (_error != null) ...[
                    const SizedBox(height: 12),
                    Text(_error!,
                        style: TextStyle(
                            color: Theme.of(context).colorScheme.error)),
                  ],
                  const SizedBox(height: 16),
                  FilledButton(
                    onPressed: _busy ? null : _submit,
                    child: _busy
                        ? const SizedBox(
                            width: 20,
                            height: 20,
                            child: CircularProgressIndicator(strokeWidth: 2))
                        : Text(_otpStep ? t('signIn') : t('sendCode')),
                  ),
                  if (_otpStep)
                    TextButton(
                      onPressed: _busy
                          ? null
                          : () => setState(() {
                                _otpStep = false;
                                _otp.clear();
                                _error = null;
                              }),
                      child: Text(t('back')),
                    ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
