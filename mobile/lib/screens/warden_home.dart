import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../api.dart';
import '../session.dart';
import '../strings.dart';
import 'survey_screen.dart';
import 'room_rounds.dart';

/// Staff workspace.
class WardenHome extends ConsumerStatefulWidget {
  const WardenHome({super.key});

  @override
  ConsumerState<WardenHome> createState() => _WardenHomeState();
}

class _WardenHomeState extends ConsumerState<WardenHome> {
  int _tab = 0;
  String _query = '';
  Timer? _debounce;
  Timer? _expiry;
  bool _whole = false;
  String? _notice;
  List<dynamic> _students = [];
  List<dynamic> _requests = [];
  int _total = 0;
  int _offset = 0;
  int _generation = 0;
  static const _size = 50;
  String? _error;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _expiry?.cancel();
    super.dispose();
  }

  Future<void> _load({int? offset}) async {
    final generation = ++_generation;
    final start = offset ?? _offset;
    final api = ref.read(sessionProvider).api;
    setState(() => _loading = true);
    try {
      final elapsed = Stopwatch()..start();
      final profile = ref.read(sessionProvider).role == 'warden'
          ? await api.get('/auth/me')
          : null;
      final grants = (profile?['temporary_coverage'] as List?) ?? [];
      final page = await api.get(
          '/students?limit=$_size&offset=$start&q=${Uri.encodeQueryComponent(_query)}');
      final requests = await api.get('/device-change-requests?status=pending');
      if (!mounted || generation != _generation) return;
      if (start > 0 && page['total'] <= start) {
        await _load(offset: 0);
        return;
      }
      setState(() {
        _expiry?.cancel();
        _whole = (profile?['hostel_ids'] as List?)?.isNotEmpty == true ||
            grants.any((g) => g['block'] == null);
        _notice = null;
        if (grants.isNotEmpty) {
          final ends = grants.map((g) => DateTime.parse(g['ends_at'])).toList()
            ..sort();
          final left =
              ends.first.difference(DateTime.parse(profile['server_time'])) -
                  elapsed.elapsed;
          final ist =
              ends.first.toUtc().add(const Duration(hours: 5, minutes: 30));
          _notice =
              'Temporary assignments: ${grants.length}. Next expiry ${ist.toString().substring(0, 16)} IST';
          _expiry = Timer(left, () {
            if (!mounted) return;
            setState(() {
              _students = [];
              _requests = [];
              _total = 0;
              _whole = false;
              _notice = null;
            });
            _load(offset: 0);
          });
        }
        _offset = start;
        _students = page['items'] as List<dynamic>;
        _total = page['total'] as int;
        _requests = requests as List<dynamic>;
        _error = null;
      });
    } on ApiException catch (e) {
      if (mounted && generation == _generation)
        setState(() {
          _error = e.message;
          _whole = false;
          _notice = null;
          _students = [];
          _requests = [];
          _total = 0;
        });
    } finally {
      if (mounted && generation == _generation)
        setState(() => _loading = false);
    }
  }

  Future<void> _decide(String id, bool approve) async {
    final note = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(approve ? t('approve') : t('reject')),
        content: TextField(
            controller: note,
            decoration: InputDecoration(labelText: t('reason'))),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: Text(t('cancel'))),
          FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: Text(t('confirm'))),
        ],
      ),
    );
    final reason = note.text.trim();
    if (ok != true || !mounted) return;
    try {
      await ref
          .read(sessionProvider)
          .api
          .post('/device-change-requests/$id/decision', {
        'approve': approve,
        'note': reason.isEmpty ? null : reason,
      });
      if (mounted) await _load();
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    final session = ref.watch(sessionProvider);
    final canDecide = session.role == 'warden' || session.role == 'super_admin';
    return Scaffold(
      appBar: AppBar(
        title: Text(_tab == 2
            ? 'Attendance'
            : _tab == 0
                ? '${t('students')} ($_total)'
                : t('requests')),
        actions: [
          if (session.role == 'super_admin' ||
              (session.role == 'warden' && _whole))
            IconButton(
              icon: const Icon(Icons.explore),
              tooltip: t('survey'),
              onPressed: () => Navigator.of(context).push(
                  MaterialPageRoute(builder: (_) => const SurveyScreen())),
            ),
          if (_tab != 2)
            IconButton(icon: const Icon(Icons.refresh), onPressed: _load),
          IconButton(
              icon: const Icon(Icons.logout),
              tooltip: t('signOut'),
              onPressed: session.logout),
        ],
      ),
      body: _tab == 2
          ? RoomRounds(api: session.api, write: canDecide)
          : Column(
              children: [
                if (_loading) const LinearProgressIndicator(),
                if (_notice != null)
                  Padding(
                      padding: const EdgeInsets.all(12), child: Text(_notice!)),
                if (_error != null)
                  Padding(
                    padding: const EdgeInsets.all(12),
                    child: Text(_error!,
                        style: TextStyle(
                            color: Theme.of(context).colorScheme.error)),
                  ),
                Expanded(
                    child:
                        _tab == 0 ? _studentList() : _requestList(canDecide)),
              ],
            ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _tab,
        onDestinationSelected: (i) => setState(() => _tab = i),
        destinations: [
          NavigationDestination(
              icon: const Icon(Icons.people), label: t('students')),
          NavigationDestination(
            icon: Badge(
              isLabelVisible: _requests.isNotEmpty,
              label: Text('${_requests.length}'),
              child: const Icon(Icons.phonelink_setup),
            ),
            label: t('requests'),
          ),
          const NavigationDestination(
              icon: Icon(Icons.fact_check_outlined), label: 'Attendance'),
        ],
      ),
    );
  }

  Widget _studentList() {
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.all(12),
          child: TextField(
            decoration: InputDecoration(
              prefixIcon: const Icon(Icons.search),
              hintText: t('search'),
              border: const OutlineInputBorder(),
            ),
            onChanged: (value) {
              _debounce?.cancel();
              _debounce = Timer(const Duration(milliseconds: 400), () {
                _query = value.trim();
                _offset = 0;
                _load(offset: 0);
              });
            },
          ),
        ),
        Expanded(
          child: ListView.builder(
            key: ValueKey('$_query/$_offset'),
            itemCount: _students.length,
            itemBuilder: (context, i) {
              final s = _students[i] as Map<String, dynamic>;
              return ListTile(
                title: Text('${s['name']}'),
                subtitle: Text(
                    '${s['roll_number']}  ·  ${s['block'] ?? '-'} / ${s['room'] ?? '-'}'),
                trailing: Icon(
                  s['device_bound'] == true
                      ? Icons.phonelink_lock
                      : Icons.phonelink_off,
                  color: s['device_bound'] == true ? Colors.green : Colors.grey,
                ),
              );
            },
          ),
        ),
        if (_total > _size)
          SafeArea(
              top: false,
              child:
                  Row(mainAxisAlignment: MainAxisAlignment.center, children: [
                IconButton(
                    tooltip: 'Previous page',
                    onPressed: _loading || _offset == 0
                        ? null
                        : () => _load(offset: _offset - _size),
                    icon: const Icon(Icons.chevron_left)),
                Text('${_offset + 1}–${_offset + _students.length} of $_total'),
                IconButton(
                    tooltip: 'Next page',
                    onPressed: _loading || _offset + _size >= _total
                        ? null
                        : () => _load(offset: _offset + _size),
                    icon: const Icon(Icons.chevron_right)),
              ])),
      ],
    );
  }

  Widget _requestList(bool canDecide) {
    if (_requests.isEmpty) return Center(child: Text(t('noRequests')));
    return ListView.builder(
      itemCount: _requests.length,
      itemBuilder: (context, i) {
        final r = _requests[i] as Map<String, dynamic>;
        return Card(
          margin: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('${r['student_name']}  (${r['roll_number']})',
                    style: Theme.of(context).textTheme.titleMedium),
                Text('${r['platform']} ${r['model'] ?? ''}'),
                if (canDecide)
                  Row(
                    mainAxisAlignment: MainAxisAlignment.end,
                    children: [
                      TextButton(
                          onPressed: () => _decide('${r['id']}', false),
                          child: Text(t('reject'))),
                      const SizedBox(width: 8),
                      FilledButton(
                          onPressed: () => _decide('${r['id']}', true),
                          child: Text(t('approve'))),
                    ],
                  ),
              ],
            ),
          ),
        );
      },
    );
  }
}
