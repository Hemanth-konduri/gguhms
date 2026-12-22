import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:mobile_scanner/mobile_scanner.dart';
import '../api.dart';
import '../session.dart';

const _plum = Color(0xff41245c);
const _rose = Color(0xff9c1946);
const _canvas = Color(0xfffaf9f7);

/// Dedicated least-privilege Gate Security mobile console.
/// Can ONLY verify QR/Hostel ID passes and log OUT / IN timestamps.
class GateHome extends ConsumerStatefulWidget {
  const GateHome({super.key});

  @override
  ConsumerState<GateHome> createState() => _GateHomeState();
}

class _GateHomeState extends ConsumerState<GateHome> {
  int _tab = 0;
  final _search = TextEditingController();
  String _signed = "";
  List<dynamic> _matches = [];
  List<dynamic> _out = [];
  List<dynamic> _ready = [];
  bool _busy = false;
  String? _error;
  String? _notice;

  @override
  void initState() {
    super.initState();
    _loadActive();
  }

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  Future<void> _loadActive() async {
    final api = ref.read(sessionProvider).api;
    try {
      final res = await api.get('/gate/active');
      if (!mounted) return;
      setState(() {
        _out = (res['currently_out'] as List?) ?? [];
        _ready = (res['ready_to_depart'] as List?) ?? [];
        _error = null;
      });
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  Future<void> _camera() async {
    bool captured = false;
    final token = await Navigator.of(context).push<String>(MaterialPageRoute(
        builder: (ctx) => Scaffold(
            appBar: AppBar(title: const Text('Scan a gate pass')),
            body: MobileScanner(
                errorBuilder: (_, error) => const Center(
                    child: Text(
                        'Camera unavailable. Go back and verify the physical ID instead.')),
                onDetect: (capture) {
                  if (captured ||
                      !ctx.mounted ||
                      ModalRoute.of(ctx)?.isCurrent != true) return;
                  for (final code in capture.barcodes) {
                    final value = code.rawValue;
                    if (value != null &&
                        RegExp(r'^(HL|OT)-[0-9]{6}-[A-F0-9]{8}\.[0-9a-f]{32}$')
                            .hasMatch(value)) {
                      captured = true;
                      Navigator.pop(ctx, value);
                      return;
                    }
                  }
                }))));
    if (!mounted || token == null) return;
    _search.text = token;
    await _lookup();
  }

  String _ist(String value) =>
      '${DateTime.parse(value).toUtc().add(const Duration(hours: 5, minutes: 30)).toString().substring(0, 16)} IST';

  Future<void> _lookup() async {
    final q = _search.text.trim();
    if (q.isEmpty || _busy) return;
    _matches = [];
    _signed = "";
    _search.clear();
    setState(() {
      _busy = true;
      _error = null;
      _notice = null;
    });
    try {
      final rows = await ref
          .read(sessionProvider)
          .api
          .post('/gate/lookup', {'q': q}) as List<dynamic>;
      if (!mounted) return;
      setState(() {
        _matches = rows;
        if (rows.isNotEmpty && q.startsWith("${rows.first['pass_code']}."))
          _signed = q;
        if (rows.isEmpty) _error = 'No matching gate pass found.';
      });
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _scan(Map<String, dynamic> p, String action) async {
    final token = _signed;
    final signed = _tab == 0 && token.startsWith("${p['pass_code']}.");
    final approve = await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
                title: Text(action == 'checkout' ? 'Check out?' : 'Check in?'),
                content: Text(
                    "${p['student_name']} · ${p['roll_number']}\n${signed ? 'Verify the signed pass.' : 'Confirm you checked the physical university ID.'}"),
                actions: [
                  TextButton(
                      onPressed: () => Navigator.pop(ctx, false),
                      child: const Text('Cancel')),
                  FilledButton(
                      onPressed: () => Navigator.pop(ctx, true),
                      child: const Text('Confirm'))
                ]));
    if (!mounted || approve != true) return;
    setState(() {
      _busy = true;
      _error = null;
      _notice = null;
    });
    try {
      final body = <String, dynamic>{'expected_revision': p['revision']};
      if (signed) {
        body['qr_token'] = token;
      } else {
        body['checked_id'] = true;
      }
      final updated = Map<String, dynamic>.from(
        await ref
            .read(sessionProvider)
            .api
            .post('/gate/passes/${p['id']}/$action', body),
      );
      if (!mounted) return;
      setState(() {
        _matches = [];
        _signed = "";
        _search.clear();
        _notice = action == 'checkout'
            ? '${updated['student_name']} checked OUT.'
            : updated['late_return'] == true
                ? '${updated['student_name']} checked IN (LATE RETURN).'
                : '${updated['student_name']} checked IN.';
      });
      await _loadActive();
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _passCard(Map<String, dynamic> p) {
    final overdue = p['overdue'] == true;
    final status = '${p['status']}';
    final late = p['late_return'] == true;
    final badgeText = overdue
        ? 'OVERDUE'
        : status == 'out'
            ? 'OUT'
            : status == 'approved'
                ? 'APPROVED'
                : late
                    ? 'RETURNED LATE'
                    : 'RETURNED';
    final badgeColor = (overdue || late)
        ? const Color(0xffb51f43)
        : (status == 'approved' || status == 'returned')
            ? const Color(0xff147a4d)
            : _plum;

    return Card(
      color: Colors.white,
      elevation: 0,
      margin: const EdgeInsets.only(bottom: 12),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(18),
        side: BorderSide(
          color: overdue ? const Color(0xffb51f43) : const Color(0xffe7e0ec),
          width: overdue ? 1.5 : 1,
        ),
      ),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        '${p['student_name']}',
                        style: const TextStyle(
                            fontSize: 16, fontWeight: FontWeight.w700),
                      ),
                      Text(
                        'Hostel ID: ${p['hostel_member_id'] ?? '-'} · Roll: ${p['roll_number']}',
                        style: const TextStyle(
                            fontSize: 12.5,
                            fontWeight: FontWeight.w600,
                            color: _plum),
                      ),
                    ],
                  ),
                ),
                Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                  decoration: BoxDecoration(
                    color: badgeColor.withValues(alpha: 0.12),
                    borderRadius: BorderRadius.circular(20),
                  ),
                  child: Text(
                    badgeText,
                    style: TextStyle(
                        fontSize: 11,
                        fontWeight: FontWeight.w700,
                        color: badgeColor),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Text(
              '${p['hostel_name']}${p['block'] != null ? ' / Block ${p['block']}' : ''} · ${p['kind'] == 'home_leave' ? 'Home Leave' : 'Outing'} · ${p['pass_code']}',
              style: const TextStyle(fontSize: 12.5, color: Colors.black54),
            ),
            Text(
              '${_ist(p['departure_at'])} → ${_ist(p['expected_return_at'])}',
              style: const TextStyle(fontSize: 12, color: Colors.black54),
            ),
            const SizedBox(height: 10),
            if (status == 'approved')
              FilledButton.icon(
                style: FilledButton.styleFrom(
                  backgroundColor: _plum,
                  minimumSize: const Size.fromHeight(44),
                ),
                onPressed: _busy ? null : () => _scan(p, 'checkout'),
                icon: const Icon(Icons.logout_rounded),
                label: const Text('Mark OUT'),
              ),
            if (status == 'out')
              FilledButton.icon(
                style: FilledButton.styleFrom(
                  backgroundColor: _rose,
                  minimumSize: const Size.fromHeight(44),
                ),
                onPressed: _busy ? null : () => _scan(p, 'checkin'),
                icon: const Icon(Icons.login_rounded),
                label: const Text('Mark IN'),
              ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final session = ref.watch(sessionProvider);
    final items = _tab == 0
        ? _matches
        : _tab == 1
            ? _out
            : _ready;

    return Scaffold(
      backgroundColor: _canvas,
      extendBody: false,
      appBar: AppBar(
        backgroundColor: Colors.white,
        surfaceTintColor: Colors.transparent,
        centerTitle: true,
        leading: IconButton(
          icon: const Icon(Icons.refresh_rounded, color: _plum),
          onPressed: _loadActive,
        ),
        title: Image.asset('assets/ggu.png', width: 92),
        actions: [
          IconButton(
            tooltip: 'Sign out',
            icon: const Icon(Icons.logout_rounded, color: _rose),
            onPressed: session.logout,
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 16, 16, 110),
        children: [
          const Text(
            'Gate Security Console',
            style: TextStyle(fontSize: 22, fontWeight: FontWeight.w800),
          ),
          Text(
            session.profile?['name'] ?? 'Security Guard',
            style: const TextStyle(color: Colors.black54, fontSize: 13),
          ),
          const SizedBox(height: 14),
          if (_tab == 0) ...[
            OutlinedButton.icon(
                onPressed: _busy ? null : _camera,
                icon: const Icon(Icons.qr_code_scanner),
                label: const Text('Scan gate pass')),
            const SizedBox(height: 10),
            Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: _search,
                    autocorrect: false,
                    enableSuggestions: false,
                    enabled: !_busy,
                    onChanged: (_) {
                      if (_matches.isNotEmpty) setState(() => _matches = []);
                    },
                    onSubmitted: (_) => _lookup(),
                    decoration: InputDecoration(
                      hintText: 'Hostel ID, pass or roll',
                      prefixIcon:
                          const Icon(Icons.qr_code_scanner, color: _plum),
                      filled: true,
                      fillColor: Colors.white,
                      border: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(14),
                      ),
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                FilledButton(
                  style: FilledButton.styleFrom(
                    backgroundColor: _plum,
                    minimumSize: const Size(84, 54),
                  ),
                  onPressed: _busy ? null : _lookup,
                  child: const Text('Verify'),
                ),
              ],
            ),
            const SizedBox(height: 14),
          ],
          if (_error != null)
            Container(
              margin: const EdgeInsets.only(bottom: 12),
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: const Color(0xfffdecef),
                borderRadius: BorderRadius.circular(12),
              ),
              child: Text(_error!,
                  style: const TextStyle(
                      color: Color(0xffb51f43), fontWeight: FontWeight.w600)),
            ),
          if (_notice != null)
            Container(
              margin: const EdgeInsets.only(bottom: 12),
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: const Color(0xffeaf7f1),
                borderRadius: BorderRadius.circular(12),
              ),
              child: Text(_notice!,
                  style: const TextStyle(
                      color: Color(0xff147a4d), fontWeight: FontWeight.w600)),
            ),
          if (items.isEmpty)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 32),
              child: Center(
                child: Text(
                  _tab == 0
                      ? 'Scan a QR pass or enter a Hostel ID to verify.'
                      : _tab == 1
                          ? 'No students currently checked OUT.'
                          : 'No approved passes waiting to depart.',
                  style: const TextStyle(color: Colors.black54),
                ),
              ),
            )
          else
            ...items.map((raw) => _passCard(Map<String, dynamic>.from(raw))),
        ],
      ),
      bottomNavigationBar: SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
          child: Container(
            height: 64,
            padding: const EdgeInsets.symmetric(horizontal: 8),
            decoration: BoxDecoration(
              color: Colors.white,
              borderRadius: BorderRadius.circular(26),
              border: Border.all(color: const Color(0xffe7e0ec)),
              boxShadow: const [
                BoxShadow(
                  color: Color(0x1a28153b),
                  blurRadius: 18,
                  offset: Offset(0, 6),
                ),
              ],
            ),
            child: Row(
              children: [
                _footBtn(0, Icons.qr_code_scanner, 'Scan'),
                _footBtn(1, Icons.logout_rounded, 'OUT (${_out.length})'),
                _footBtn(
                    2, Icons.verified_outlined, 'Ready (${_ready.length})'),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _footBtn(int idx, IconData icon, String label) {
    final active = _tab == idx;
    return Expanded(
      child: InkWell(
        borderRadius: BorderRadius.circular(20),
        onTap: () => setState(() => _tab = idx),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(icon, size: 22, color: active ? _plum : Colors.black45),
            const SizedBox(height: 2),
            Text(
              label,
              style: TextStyle(
                fontSize: 10.5,
                fontWeight: active ? FontWeight.w700 : FontWeight.w500,
                color: active ? _plum : Colors.black54,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
