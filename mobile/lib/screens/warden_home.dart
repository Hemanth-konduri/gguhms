import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';

import '../api.dart';
import '../session.dart';
import '../strings.dart';
import 'leaves_screen.dart';
import 'room_rounds.dart';
import 'survey_screen.dart';

const _plum = Color(0xff41245c);
const _rose = Color(0xff9c1946);
const _gold = Color(0xfff1c27d);
const _ink = Color(0xff28232d);
const _canvas = Color(0xfffaf9f7);

String _initials(String name) {
  final parts =
      name.trim().split(RegExp(r'\s+')).where((p) => p.isNotEmpty).toList();
  if (parts.isEmpty) return 'ST';
  return parts.take(2).map((p) => p[0].toUpperCase()).join();
}

/// Full-featured staff workspace (Warden / Chief Warden / Super Admin).
class WardenHome extends ConsumerStatefulWidget {
  const WardenHome({super.key});

  @override
  ConsumerState<WardenHome> createState() => _WardenHomeState();
}

class _WardenHomeState extends ConsumerState<WardenHome> {
  int _tab = 0;
  Map<String, dynamic>? _today;
  int _scopeVersion = 0;
  final _search = TextEditingController();
  String _query = '';
  Timer? _debounce;
  Timer? _expiry;
  Timer? _clock;
  late DateTime _istNow;
  bool _whole = false;
  String? _notice;
  List<dynamic> _students = [];
  List<dynamic> _requests = [];
  int _total = 0;
  int _offset = 0;
  int _pendingLeaves = 0;
  int _generation = 0;
  static const _size = 50;
  String? _error;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _istNow = DateTime.now().toUtc().add(const Duration(hours: 5, minutes: 30));
    _clock = Timer.periodic(const Duration(seconds: 30), (_) {
      if (mounted) {
        setState(() {
          _istNow =
              DateTime.now().toUtc().add(const Duration(hours: 5, minutes: 30));
        });
      }
    });
    _load();
  }

  @override
  void dispose() {
    _search.dispose();
    _debounce?.cancel();
    _expiry?.cancel();
    _clock?.cancel();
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
      try {
        summary = Map<String, dynamic>.from(
            await api.get('/reports/overview?days=1'));
      } on ApiException {
        summary = null;
      }
      int pendingLeaves = 0;
      try {
        final lv = await api.get('/leaves/requests?status=pending&limit=1');
        pendingLeaves = (lv['total'] as num?)?.toInt() ?? 0;
      } on ApiException {
        pendingLeaves = 0;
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
        _pendingLeaves = pendingLeaves;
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
              'Temporary coverage (${grants.length}) · Next expiry ${ist.toString().substring(0, 16)} IST';
          _expiry = Timer(left, () {
            if (!mounted) return;
            setState(() {
              _students = [];
              _today = null;
              _scopeVersion++;
              _pendingLeaves = 0;
              Navigator.of(context).popUntil((route) => route.isFirst);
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
      if (mounted && generation == _generation) {
        setState(() => _error = e.message);
      }
    } catch (_) {
      if (mounted && generation == _generation) {
        setState(() => _error = 'Could not reach the server.');
      }
    } finally {
      if (mounted && generation == _generation) {
        setState(() => _loading = false);
      }
    }
  }

  Future<void> _decide(Map<String, dynamic> r, bool approve) async {
    final confirm = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(approve ? 'Approve phone change?' : 'Reject phone change?'),
        content: Text(
          '${r['student_name']} (${r['roll_number']})\n${r['platform']} ${r['model'] ?? ''}'
          '${approve ? '\n\nThis will unlink their previous phone.' : ''}',
        ),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: Text(t('cancel'))),
          FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: Text(approve ? t('approve') : t('reject'))),
        ],
      ),
    );
    if (confirm != true) return;
    try {
      await ref
          .read(sessionProvider)
          .api
          .post('/device-change-requests/${r['id']}/decision', {
        'approve': approve,
      });
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
            content: Text(
                approve ? 'Phone change approved.' : 'Phone change rejected.')),
      );
      _load();
    } on ApiException catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
    }
  }

  Future<void> _openStudent(String studentId, bool canWrite) async {
    final api = ref.read(sessionProvider).api;
    try {
      final s =
          Map<String, dynamic>.from(await api.get('/students/$studentId'));
      if (!mounted) return;
      await showModalBottomSheet<void>(
        context: context,
        isScrollControlled: true,
        useSafeArea: true,
        showDragHandle: true,
        backgroundColor: Colors.white,
        builder: (ctx) => Padding(
          padding: const EdgeInsets.fromLTRB(20, 4, 20, 28),
          child: SingleChildScrollView(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              mainAxisSize: MainAxisSize.min,
              children: [
                Row(
                  children: [
                    CircleAvatar(
                      radius: 26,
                      backgroundColor: _plum,
                      child: Text(
                        _initials('${s['name']}'),
                        style: const TextStyle(
                            color: Colors.white, fontWeight: FontWeight.w800),
                      ),
                    ),
                    const SizedBox(width: 14),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text('${s['name']}',
                              style: const TextStyle(
                                  fontSize: 18, fontWeight: FontWeight.w800)),
                          Text(
                            'Hostel ID: ${s['hostel_member_id'] ?? '-'} · Roll: ${s['roll_number']}',
                            style: const TextStyle(
                                fontSize: 12.5,
                                color: _plum,
                                fontWeight: FontWeight.w600),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
                const Divider(height: 24),
                _detailRow('Room / Bed',
                    'Block ${s['block'] ?? '-'} · Room ${s['room'] ?? '-'} · Bed ${s['bed'] ?? '-'}'),
                _detailRow('Phone', '${s['phone'] ?? '-'}'),
                _detailRow('Email', '${s['email'] ?? '-'}'),
                _detailRow('Parent',
                    '${s['parent_name'] ?? '-'} (${s['parent_phone'] ?? '-'})'),
                _detailRow('Date of birth', '${s['date_of_birth'] ?? '-'}'),
                _detailRow('Device',
                    s['device_bound'] == true ? 'Linked' : 'Unlinked'),
                _detailRow('Marking mode', '${s['marking_mode'] ?? 'pending'}'),
                if (canWrite && s['left_on'] == null) ...[
                  const SizedBox(height: 16),
                  Wrap(
                    spacing: 10,
                    runSpacing: 8,
                    children: [
                      if (s['device_bound'] == true)
                        OutlinedButton.icon(
                          icon: const Icon(Icons.phonelink_erase),
                          label: const Text('Unlink phone'),
                          onPressed: () async {
                            try {
                              final confirmed = await showDialog<bool>(
                                  context: ctx,
                                  builder: (dialog) => AlertDialog(
                                          title:
                                              const Text('Unlink this phone?'),
                                          content: Text(
                                              "Sign out ${s['name']} and require approval for a replacement phone?"),
                                          actions: [
                                            TextButton(
                                                onPressed: () => Navigator.pop(
                                                    dialog, false),
                                                child: const Text('Cancel')),
                                            FilledButton(
                                                onPressed: () =>
                                                    Navigator.pop(dialog, true),
                                                child: const Text('Unlink'))
                                          ]));
                              if (confirmed != true || !ctx.mounted) return;
                              await api.post(
                                  '/students/${s['id']}/device/revoke', {});
                              if (ctx.mounted) Navigator.pop(ctx);
                              _load();
                            } on ApiException catch (e) {
                              if (ctx.mounted) {
                                ScaffoldMessenger.of(ctx).showSnackBar(
                                    SnackBar(content: Text(e.message)));
                              }
                            }
                          },
                        ),
                      OutlinedButton.icon(
                        style: OutlinedButton.styleFrom(foregroundColor: _rose),
                        icon: const Icon(Icons.person_remove_outlined),
                        label: const Text('Mark exited'),
                        onPressed: () async {
                          final ok = await showDialog<bool>(
                            context: ctx,
                            builder: (d) => AlertDialog(
                              title: const Text('Mark student as exited?'),
                              content: Text(
                                  'End hostel access for ${s['name']} and release their bed?'),
                              actions: [
                                TextButton(
                                    onPressed: () => Navigator.pop(d, false),
                                    child: const Text('Cancel')),
                                FilledButton(
                                    onPressed: () => Navigator.pop(d, true),
                                    child: const Text('Confirm exit')),
                              ],
                            ),
                          );
                          if (ok != true) return;
                          try {
                            await api.post('/students/${s['id']}/exit', {
                              'expected_assignment': s['assignment_id'],
                            });
                            if (ctx.mounted) Navigator.pop(ctx);
                            _load();
                          } on ApiException catch (e) {
                            if (ctx.mounted) {
                              ScaffoldMessenger.of(ctx).showSnackBar(
                                  SnackBar(content: Text(e.message)));
                            }
                          }
                        },
                      ),
                    ],
                  ),
                ],
              ],
            ),
          ),
        ),
      );
    } on ApiException catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
    }
  }

  Widget _detailRow(String k, String v) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 5),
        child: Row(
          children: [
            Expanded(
              flex: 2,
              child: Text(k,
                  style: const TextStyle(fontSize: 13, color: Colors.black54)),
            ),
            Expanded(
              flex: 3,
              child: Text(v,
                  textAlign: TextAlign.right,
                  style: const TextStyle(
                      fontSize: 13, fontWeight: FontWeight.w600, color: _ink)),
            ),
          ],
        ),
      );

  @override
  Widget build(BuildContext context) {
    final session = ref.watch(sessionProvider);
    final canWrite = session.role == 'warden' || session.role == 'super_admin';
    final name = '${session.profile?['name'] ?? 'Staff'}';

    Widget body;
    if (_tab == 0) {
      body = _overview(session, canWrite, name);
    } else if (_tab == 1) {
      body = _studentList(canWrite);
    } else if (_tab == 2) {
      body = WardenLeavesScreen(session.api,
          key: ValueKey(_scopeVersion), onChanged: () => _load());
    } else if (_tab == 3) {
      body = _requestList(canWrite);
    } else {
      body = RoomRounds(
          key: ValueKey(_scopeVersion), api: session.api, write: canWrite);
    }

    return Scaffold(
      backgroundColor: _canvas,
      extendBody: false,
      appBar: _tab == 2
          ? null
          : AppBar(
              backgroundColor: Colors.white,
              surfaceTintColor: Colors.transparent,
              elevation: 0,
              centerTitle: true,
              leading: IconButton(
                icon: const Icon(Icons.refresh, color: _plum),
                tooltip: 'Refresh',
                onPressed: _load,
              ),
              title: Image.asset('assets/ggu.png', width: 92),
              actions: [
                if (session.role != 'warden' || _whole)
                  IconButton(
                    icon: const Icon(Icons.explore, color: _plum),
                    tooltip: 'Pilot survey',
                    onPressed: () => Navigator.of(context).push(
                      MaterialPageRoute(
                        builder: (_) => const SurveyScreen(),
                      ),
                    ),
                  ),
                IconButton(
                  icon: const Icon(Icons.logout_rounded, color: _rose),
                  tooltip: t('signOut'),
                  onPressed: session.logout,
                ),
              ],
            ),
      body: _error != null && _tab != 2
          ? Center(
              child: Padding(
                padding: const EdgeInsets.all(24),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(_error!, textAlign: TextAlign.center),
                    const SizedBox(height: 12),
                    FilledButton(onPressed: _load, child: const Text('Retry')),
                  ],
                ),
              ),
            )
          : body,
      bottomNavigationBar: _WardenFooter(
        selected: _tab,
        requestsCount: _requests.length,
        leavesCount: _pendingLeaves,
        onSelect: (i) => setState(() => _tab = i),
      ),
    );
  }

  Widget _overview(Session session, bool canWrite, String name) {
    final data = _today;
    final roleLabel = session.role == 'super_admin'
        ? 'Super Admin'
        : canWrite
            ? 'Warden'
            : 'Chief Warden · Read only';
    final dayDate = DateFormat('EEEE, d MMM yyyy').format(_istNow);
    final timeStr = DateFormat('h:mm a').format(_istNow);

    return RefreshIndicator(
      onRefresh: () => _load(offset: 0),
      child: ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.fromLTRB(18, 16, 18, 112),
        children: [
          Text(
            roleLabel,
            style: const TextStyle(
              color: _rose,
              fontSize: 11.5,
              letterSpacing: 0.9,
              fontWeight: FontWeight.w700,
            ),
          ),
          const SizedBox(height: 2),
          Text(
            name,
            style: const TextStyle(
              fontSize: 24,
              fontWeight: FontWeight.w800,
              color: _ink,
            ),
          ),
          Text(
            '$dayDate · $timeStr',
            style: const TextStyle(fontSize: 12.5, color: Colors.black54),
          ),
          if (_notice != null) ...[
            const SizedBox(height: 12),
            Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: const Color(0xfffff4e5),
                borderRadius: BorderRadius.circular(14),
                border: Border.all(color: const Color(0xfff0c987)),
              ),
              child: Text(
                _notice!,
                style: const TextStyle(
                    fontSize: 12.5,
                    fontWeight: FontWeight.w600,
                    color: Color(0xff6b3f00)),
              ),
            ),
          ],
          const SizedBox(height: 16),

          // Hero Card
          Container(
            padding: const EdgeInsets.all(20),
            decoration: BoxDecoration(
              color: _plum,
              borderRadius: BorderRadius.circular(22),
              boxShadow: const [
                BoxShadow(
                  color: Color(0x2841245c),
                  blurRadius: 18,
                  offset: Offset(0, 8),
                ),
              ],
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  "Today's Roll Calls · IST",
                  style: TextStyle(color: Color(0xffeadced), fontSize: 13),
                ),
                const SizedBox(height: 4),
                Text(
                  data != null
                      ? '${data['pending_beds']} pending entries'
                      : 'Loading summary…',
                  style: const TextStyle(
                    color: Colors.white,
                    fontSize: 24,
                    fontWeight: FontWeight.w800,
                  ),
                ),
                if (data != null)
                  Text(
                    '${data['unfinished']} unfinished · ${data['finalized']} finalized',
                    style: const TextStyle(color: _gold, fontSize: 13),
                  ),
                const Padding(
                  padding: EdgeInsets.symmetric(vertical: 14),
                  child: Divider(color: Color(0x33ffffff), height: 1),
                ),
                Wrap(
                  spacing: 12,
                  runSpacing: 8,
                  children: [
                    _heroStat('Residents', '$_total'),
                    _heroStat('Leave Pending', '$_pendingLeaves'),
                    _heroStat('Phone Req.', '${_requests.length}'),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(height: 18),

          const Text(
            'Management',
            style: TextStyle(
              fontSize: 16,
              fontWeight: FontWeight.w700,
              color: _ink,
            ),
          ),
          const SizedBox(height: 10),
          GridView.count(
            crossAxisCount: 2,
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            crossAxisSpacing: 12,
            mainAxisSpacing: 12,
            mainAxisExtent: 96 + MediaQuery.textScalerOf(context).scale(50),
            children: [
              _ActionCard(
                icon: Icons.assignment_turned_in_outlined,
                title: 'Leaves & Outings',
                subtitle: '$_pendingLeaves pending',
                color: _rose,
                onTap: () => setState(() => _tab = 2),
              ),
              _ActionCard(
                icon: Icons.fact_check_outlined,
                title: canWrite ? 'Start room rounds' : 'View room rounds',
                subtitle: 'Roll call & attendance',
                color: const Color(0xff147a4d),
                onTap: () => setState(() => _tab = 4),
              ),
              _ActionCard(
                icon: Icons.groups_outlined,
                title: 'Students',
                subtitle: '$_total residents',
                color: _plum,
                onTap: () => setState(() => _tab = 1),
              ),
              _ActionCard(
                icon: Icons.phonelink_setup_outlined,
                title: 'Phone Changes',
                subtitle: '${_requests.length} pending',
                color: const Color(0xff2563a8),
                onTap: () => setState(() => _tab = 3),
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _heroStat(String label, String value) => Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(value,
              style: const TextStyle(
                  color: Colors.white,
                  fontSize: 19,
                  fontWeight: FontWeight.w800)),
          Text(label,
              style: const TextStyle(color: Color(0xffdfd3ea), fontSize: 11.5)),
        ],
      );

  Widget _studentList(bool canWrite) {
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
          child: TextField(
            controller: _search,
            decoration: InputDecoration(
              prefixIcon: const Icon(Icons.search, color: _plum),
              hintText: 'Search name, Hostel ID, roll or room',
              filled: true,
              fillColor: Colors.white,
              border: OutlineInputBorder(
                borderRadius: BorderRadius.circular(14),
                borderSide: const BorderSide(color: Color(0xffe7e0ec)),
              ),
            ),
            onChanged: (value) {
              _debounce?.cancel();
              _debounce = Timer(const Duration(milliseconds: 350), () {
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
                      : 'No matching students.'))
              : ListView.builder(
                  padding: const EdgeInsets.fromLTRB(14, 4, 14, 100),
                  itemCount: _students.length,
                  itemBuilder: (context, i) {
                    final s = _students[i] as Map<String, dynamic>;
                    final hid = s['hostel_member_id'];
                    return Card(
                      color: Colors.white,
                      elevation: 0,
                      margin: const EdgeInsets.symmetric(vertical: 4),
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(14),
                        side: const BorderSide(color: Color(0xffe7e0ec)),
                      ),
                      child: ListTile(
                        onTap: () => _openStudent('${s['id']}', canWrite),
                        leading: CircleAvatar(
                          backgroundColor: const Color(0xffefe6f5),
                          child: Text(
                            _initials('${s['name']}'),
                            style: const TextStyle(
                                color: _plum, fontWeight: FontWeight.w700),
                          ),
                        ),
                        title: Text('${s['name']}',
                            style:
                                const TextStyle(fontWeight: FontWeight.w700)),
                        subtitle: Text(
                          '${hid != null ? '$hid · ' : ''}${s['roll_number']} · ${s['block'] ?? '-'} / ${s['room'] ?? '-'}',
                          style: const TextStyle(fontSize: 12),
                        ),
                        trailing: Icon(
                          s['device_bound'] == true
                              ? Icons.phonelink_lock
                              : Icons.phonelink_off,
                          color: s['device_bound'] == true
                              ? const Color(0xff147a4d)
                              : Colors.grey,
                        ),
                      ),
                    );
                  },
                ),
        ),
        if (_total > _size)
          Padding(
            padding: const EdgeInsets.only(bottom: 84),
            child: Row(mainAxisAlignment: MainAxisAlignment.center, children: [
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
            ]),
          ),
      ],
    );
  }

  Widget _requestList(bool canDecide) {
    if (_requests.isEmpty) {
      return Center(child: Text(t('noRequests')));
    }
    return ListView.builder(
      padding: const EdgeInsets.fromLTRB(14, 12, 14, 108),
      itemCount: _requests.length,
      itemBuilder: (context, i) {
        final r = _requests[i] as Map<String, dynamic>;
        return Card(
          color: Colors.white,
          elevation: 0,
          margin: const EdgeInsets.only(bottom: 10),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(16),
            side: const BorderSide(color: Color(0xffe7e0ec)),
          ),
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('${r['student_name']} (${r['roll_number']})',
                    style: const TextStyle(
                        fontWeight: FontWeight.w700, fontSize: 15)),
                Text('${r['platform']} ${r['model'] ?? ''}',
                    style: const TextStyle(color: Colors.black54)),
                if (canDecide) ...[
                  const SizedBox(height: 8),
                  Row(
                    mainAxisAlignment: MainAxisAlignment.end,
                    children: [
                      TextButton(
                          onPressed: () => _decide(r, false),
                          child: Text(t('reject'))),
                      const SizedBox(width: 8),
                      FilledButton(
                          style: FilledButton.styleFrom(backgroundColor: _plum),
                          onPressed: () => _decide(r, true),
                          child: Text(t('approve'))),
                    ],
                  ),
                ],
              ],
            ),
          ),
        );
      },
    );
  }
}

class _ActionCard extends StatelessWidget {
  const _ActionCard({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.color,
    required this.onTap,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final Color color;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Material(
        color: Colors.white,
        borderRadius: BorderRadius.circular(18),
        child: InkWell(
          borderRadius: BorderRadius.circular(18),
          onTap: onTap,
          child: Container(
            padding: const EdgeInsets.all(14),
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(18),
              border: Border.all(color: const Color(0xffe7e0ec)),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Container(
                  padding: const EdgeInsets.all(8),
                  decoration: BoxDecoration(
                    color: color.withValues(alpha: 0.12),
                    borderRadius: BorderRadius.circular(10),
                  ),
                  child: Icon(icon, size: 20, color: color),
                ),
                Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(title,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                            fontSize: 13.5, fontWeight: FontWeight.w700)),
                    Text(subtitle,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                            fontSize: 11, color: Colors.black54)),
                  ],
                ),
              ],
            ),
          ),
        ),
      );
}

class _WardenFooter extends StatelessWidget {
  const _WardenFooter({
    required this.selected,
    required this.requestsCount,
    required this.leavesCount,
    required this.onSelect,
  });

  final int selected;
  final int requestsCount;
  final int leavesCount;
  final ValueChanged<int> onSelect;

  @override
  Widget build(BuildContext context) {
    final items = <(IconData, String)>[
      (Icons.home_rounded, 'Home'),
      (Icons.groups_rounded, 'Students'),
      (Icons.assignment_turned_in_rounded, 'Leaves'),
      (Icons.phonelink_setup_rounded, 'Phones'),
      (Icons.fact_check_rounded, 'Rounds'),
    ];
    return SafeArea(
      top: false,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
        child: Container(
          height: 46 + MediaQuery.textScalerOf(context).scale(16),
          padding: const EdgeInsets.symmetric(horizontal: 4),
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
            children: List.generate(items.length, (i) {
              final active = i == selected;
              final count = i == 2
                  ? leavesCount
                  : i == 3
                      ? requestsCount
                      : 0;
              return Expanded(
                child: InkWell(
                  borderRadius: BorderRadius.circular(18),
                  onTap: () => onSelect(i),
                  child: Column(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      Badge(
                        isLabelVisible: count > 0,
                        label: Text('$count'),
                        child: Icon(
                          items[i].$1,
                          size: 21,
                          color: active ? _plum : const Color(0xff6b6375),
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        items[i].$2,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          fontSize: 10,
                          fontWeight:
                              active ? FontWeight.w700 : FontWeight.w500,
                          color: active ? _plum : const Color(0xff6b6375),
                        ),
                      ),
                    ],
                  ),
                ),
              );
            }),
          ),
        ),
      ),
    );
  }
}
