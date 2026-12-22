import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../api.dart';
import '../session.dart';
import '../strings.dart';
import 'survey_screen.dart';
import 'room_rounds.dart';
import 'leaves_screen.dart';

/// Staff workspace.
class WardenHome extends ConsumerStatefulWidget {
  const WardenHome({super.key});

  @override
  ConsumerState<WardenHome> createState() => _WardenHomeState();
}

class _WardenHomeState extends ConsumerState<WardenHome> {
  int _tab = 3;
  Map<String, dynamic>? _today;
  int _scopeVersion = 0;
  final _search = TextEditingController();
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
    _search.dispose();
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
      Map<String, dynamic>? summary;
      if (_tab == 3) {
        try {
          summary = Map<String, dynamic>.from(
              await api.get('/reports/overview?days=1'));
        } on ApiException {
          // The directory and rounds can still work while the report is unavailable.
        }
      }
      final page = await api.get(
          '/students?limit=$_size&offset=$start&q=${Uri.encodeQueryComponent(_query)}');
      final requests = await api.get('/device-change-requests?status=pending');
      if (!mounted || generation != _generation) return;
      if (start > 0 && page['total'] <= start) {
        await _load(offset: 0);
        return;
      }
      setState(() {
        _today = summary;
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
              _today = null;
              _scopeVersion++;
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
          _today = null;
          _scopeVersion++;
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

  Future<void> _decide(Map<String, dynamic> request, bool approve) async {
    final id = request['id'];
    String reason = '';
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(approve ? t('approve') : t('reject')),
        scrollable: true,
        content: Column(mainAxisSize: MainAxisSize.min, children: [
          Text(
              '${request["student_name"]} · ${request["roll_number"]}\n${request["platform"]} ${request["model"] ?? ""}'),
          if (approve)
            const Text(
                'Verify the student in person. Approval signs out their previous phone.'),
          TextField(
              onChanged: (value) => reason = value.trim(),
              decoration: InputDecoration(labelText: t('reason')))
        ]),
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
        title: Text(_tab == 3
            ? 'GGU Hostels'
            : _tab == 2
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
            IconButton(
                icon: const Icon(Icons.refresh),
                tooltip: t('refresh'),
                onPressed: _load),
          IconButton(
              icon: const Icon(Icons.logout),
              tooltip: t('signOut'),
              onPressed: session.logout),
        ],
      ),
      body: _tab == 2
          ? RoomRounds(
              key: ValueKey(_scopeVersion), api: session.api, write: canDecide)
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
                    child: _tab == 3
                        ? _overview(session, canDecide)
                        : _tab == 0
                            ? _studentList()
                            : _requestList(canDecide)),
              ],
            ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: (_tab + 1) % 4,
        onDestinationSelected: (i) => _switch((i + 3) % 4),
        labelBehavior: NavigationDestinationLabelBehavior.onlyShowSelected,
        destinations: [
          const NavigationDestination(
              icon: Icon(Icons.home_outlined), label: 'Home'),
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

  void _switch(int next) {
    _debounce?.cancel();
    _search.clear();
    setState(() {
      _tab = next;
      _query = '';
      _offset = 0;
      _students = [];
      _today = null;
    });
    _load(offset: 0);
  }

  Widget _overview(Session session, bool write) {
    final data = _today;
    final totals = data?['totals'];
    final role = session.role == 'super_admin'
        ? 'Super Admin'
        : write
            ? 'Warden'
            : 'Chief Warden · Read only';
    return RefreshIndicator(
        onRefresh: () => _load(offset: 0),
        child: ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.all(18),
            children: [
              Text(role,
                  style: const TextStyle(
                      color: Color(0xffaa1942), fontWeight: FontWeight.bold)),
              Text(session.profile?['name'] ?? 'Staff home',
                  style: Theme.of(context).textTheme.headlineSmall),
              const SizedBox(height: 16),
              Card(
                child: ListTile(
                  leading: const Icon(Icons.assignment_turned_in_outlined),
                  title: const Text('Leaves & Outings'),
                  subtitle: const Text('Verify parent calls & approve passes'),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => Navigator.push(
                    context,
                    MaterialPageRoute(
                      builder: (_) => WardenLeavesScreen(session.api),
                    ),
                  ),
                ),
              ),
              const SizedBox(height: 12),
              Container(
                  padding: const EdgeInsets.all(20),
                  decoration: BoxDecoration(
                      color: const Color(0xff432070),
                      borderRadius: BorderRadius.circular(20)),
                  child: DefaultTextStyle(
                      style: const TextStyle(color: Colors.white, height: 1.45),
                      child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            const Text("Today's roll calls · IST"),
                            if (data != null) ...[
                              Text('${data["pending_beds"]} pending entries',
                                  style: const TextStyle(
                                      fontSize: 23,
                                      fontWeight: FontWeight.bold)),
                              Text(
                                  '${data["unfinished"]} unfinished · ${data["finalized"]} finalized'),
                            ] else
                              Text(_loading
                                  ? 'Checking…'
                                  : 'Summary unavailable. Pull down to retry.'),
                            const SizedBox(height: 14),
                            FilledButton.icon(
                                style: FilledButton.styleFrom(
                                    backgroundColor: Colors.white,
                                    foregroundColor: const Color(0xff432070)),
                                onPressed: () => _switch(2),
                                icon: const Icon(Icons.meeting_room_outlined),
                                label: Text(write
                                    ? 'Start room rounds'
                                    : 'View room rounds')),
                          ]))),
              const SizedBox(height: 14),
              ListTile(
                  leading: const Icon(Icons.people_outline),
                  title: Text(t('students')),
                  subtitle: Text('$_total active residents'),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => _switch(0)),
              ListTile(
                  leading: const Icon(Icons.phonelink_setup),
                  title: Text(t('requests')),
                  subtitle: Text('${_requests.length} pending'),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => _switch(1)),
              if (data != null) ...[
                const Divider(height: 32),
                Text('Finalized attendance',
                    style: Theme.of(context).textTheme.titleMedium),
                Text(
                    '${totals["present"]} present · ${totals["late"]} late · ${totals["absent"]} absent · ${totals["leave"]} on leave'),
                if ((data['blocks'] as List).isEmpty)
                  const Text('No roll calls opened today.'),
                for (final b in data['blocks'])
                  ListTile(
                      contentPadding: EdgeInsets.zero,
                      title: Text('${b["hostel"]} · ${b["block"]}'),
                      subtitle: Text(
                          '${b["pending_beds"]} pending · ${b["absent"]} confirmed absent'),
                      trailing:
                          Text(b['rate'] == null ? '—' : '${b["rate"]}%')),
              ]
            ]));
  }

  Widget _studentList() {
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.all(12),
          child: TextField(
            controller: _search,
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
          child: !_loading && _students.isEmpty
              ? Center(
                  child: Text(_query.isEmpty
                      ? 'No students in your assigned area.'
                      : 'No results. Try a name or roll number.'))
              : ListView.builder(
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
                        color: s['device_bound'] == true
                            ? Colors.green
                            : Colors.grey,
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
                  Wrap(
                    alignment: WrapAlignment.end,
                    children: [
                      TextButton(
                          onPressed: () => _decide(r, false),
                          child: Text(t('reject'))),
                      const SizedBox(width: 8),
                      FilledButton(
                          onPressed: () => _decide(r, true),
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
