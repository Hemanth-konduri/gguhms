import 'dart:async';
import 'package:flutter/material.dart';
import '../api.dart';

typedef RowData = Map<String, dynamic>;
List<RowData> rows(dynamic value) => (value as List).cast<RowData>();
List<RowData> pending(RowData room) =>
    rows(room['beds']).where((b) => b['revision'] == 0).toList();
const colors = {
  'present': Color(0xff096342),
  'absent': Color(0xffad253b),
  'pending': Color(0xff55586c),
  'leave': Color(0xff204e91),
  'late': Color(0xff825000),
  'Check ID': Color(0xff825000)
};
String label(RowData bed) => bed['nonce'] != null ? 'Check ID' : bed['status'];

class RoomRounds extends StatefulWidget {
  const RoomRounds({super.key, required this.api, required this.write});
  final Api api;
  final bool write;
  @override
  State<RoomRounds> createState() => _RoundsState();
}

class _RoundsState extends State<RoomRounds> {
  Timer? timer;
  List<RowData> calls = [];
  RowData? data;
  String? call, floor, room, error;
  String query = '';
  bool only = false, busy = false, loading = true;
  int seq = 0;
  String get path => '/attendance/$call/';
  List<RowData> get rooms => data == null ? [] : rows(data!['rooms']);
  @override
  void initState() {
    super.initState();
    load();
    timer = Timer.periodic(const Duration(seconds: 15), (_) {
      if (!busy &&
          !loading &&
          WidgetsBinding.instance.lifecycleState == AppLifecycleState.resumed)
        load();
    });
  }

  @override
  void dispose() {
    timer?.cancel();
    super.dispose();
  }

  Future<void> load() async {
    final id = ++seq;
    loading = true;
    try {
      final result = await widget.api
          .get(call == null ? '/attendance/rounds' : '${path}rooms');
      if (!mounted || id != seq) return;
      setState(() {
        error = null;
        if (call == null) {
          calls = rows(result);
        } else {
          data = result;
        }
      });
    } on ApiException catch (e) {
      if (mounted && id == seq)
        setState(() {
          error = e.message;
          data = null;
          calls = [];
        });
    } finally {
      if (mounted && id == seq) setState(() => loading = false);
    }
  }

  void back() {
    if (busy) return;
    if (room != null) {
      setState(() => room = null);
      return;
    }
    setState(() {
      call = null;
      data = null;
      floor = null;
      query = '';
      only = false;
      calls = [];
    });
    load();
  }

  Future<void> send(
      String action, RowData payload, String title, String question,
      {bool correction = false}) async {
    final expected = call;
    String reason = '';
    final ok = await showDialog<bool>(
        context: context,
        builder: (ctx) => StatefulBuilder(
            builder: (ctx, update) => AlertDialog(
                    title: Text(title),
                    scrollable: true,
                    content: Column(mainAxisSize: MainAxisSize.min, children: [
                      Text(question),
                      if (correction)
                        TextField(
                            maxLength: 240,
                            decoration: const InputDecoration(
                                labelText: 'Correction reason'),
                            onChanged: (v) => update(() => reason = v.trim()))
                    ]),
                    actions: [
                      TextButton(
                          onPressed: () => Navigator.pop(ctx, false),
                          child: const Text('Cancel')),
                      FilledButton(
                          onPressed: correction && reason.isEmpty
                              ? null
                              : () => Navigator.pop(ctx, true),
                          child: const Text('Confirm'))
                    ])));
    if (!mounted || ok != true || busy || expected != call || data == null)
      return;
    if (correction) payload['reason'] = reason;
    ++seq;
    setState(() => busy = true);
    try {
      await widget.api.post(path + action, payload);
      if (mounted)
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(
            content: Text(action == 'finalize'
                ? 'Attendance finalized'
                : 'Attendance saved'),
            duration: const Duration(seconds: 2)));
    } on ApiException catch (e) {
      if (mounted)
        ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(content: Text('${e.message} Check the refreshed room.')));
    } finally {
      if (mounted) {
        await load();
        if (mounted) setState(() => busy = false);
      }
    }
  }

  Future<void> mark(RowData r, List<RowData> targets, String status) {
    return send(
        'manual',
        {
          'room_id': r['id'],
          'targets': [
            for (final b in targets)
              {'student_id': b['student_id'], 'revision': b['revision']}
          ],
          'checked_in_person': true,
          'status': status
        },
        'Mark $status?',
        'Room ${r["number"]} · Confirm you checked in person.\n\n' +
            targets.map((b) => '${b["name"]} · ${b["roll_number"]}').join('\n'),
        correction: targets.first['revision'] != 0);
  }

  Future<void> decide(RowData r, RowData b) async {
    final action = await showModalBottomSheet<String>(
        context: context,
        useSafeArea: true,
        builder: (ctx) => SafeArea(
                child: ListView(
                    shrinkWrap: true,
                    padding: const EdgeInsets.all(20),
                    children: [
                  Text(b['name'], style: Theme.of(ctx).textTheme.titleLarge),
                  Text(
                      '${b["roll_number"]} · Room ${r["number"]} · Bed ${b["bed"]}'),
                  const SizedBox(height: 14),
                  if (b['nonce'] != null)
                    FilledButton(
                        onPressed: () => Navigator.pop(ctx, 'confirm'),
                        child: const Text('Confirm student ID'))
                  else
                    for (final s in [
                      'present',
                      'absent',
                      if (b['approved_leave'] == true) 'leave'
                    ])
                      if (b['status'] != s)
                        Padding(
                            padding: const EdgeInsets.only(bottom: 8),
                            child: FilledButton.icon(
                                style: FilledButton.styleFrom(
                                    backgroundColor: colors[s]),
                                onPressed: () => Navigator.pop(ctx, s),
                                icon: Icon(
                                    s == 'present' ? Icons.check : Icons.close),
                                label: Text('Mark $s'))),
                  TextButton(
                      onPressed: () => Navigator.pop(ctx),
                      child:
                          Text(b['revision'] == 0 ? 'Check later' : 'Cancel'))
                ])));
    if (!mounted || action == null) return;
    if (action == 'confirm') {
      await send(
          'confirm',
          {'nonce': b['nonce'], 'checked_in_person': true},
          'Confirm ID?',
          'Have you matched ${b["name"]} to their student ID in person?');
    } else {
      await mark(r, [b], action);
    }
  }

  Widget tile(Color color, VoidCallback? tap, List<Widget> children) =>
      Material(
          color: color.withValues(alpha: 0.075),
          shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(16),
              side: BorderSide(color: color.withValues(alpha: 0.26))),
          child: InkWell(
              borderRadius: BorderRadius.circular(16),
              onTap: tap,
              child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: children))));
  Widget grid(List<Widget> items) => LayoutBuilder(builder: (context, c) {
        final columns = c.maxWidth < 270
            ? 1
            : c.maxWidth > 670
                ? 4
                : 2;
        return Wrap(spacing: 12, runSpacing: 12, children: [
          for (final item in items)
            SizedBox(
                width: (c.maxWidth - (columns - 1) * 12) / columns, child: item)
        ]);
      });
  Widget bedTile(RowData r, int n) {
    final b = rows(r['beds']).where((v) => v['bed'] == n).firstOrNull;
    final color = b == null ? Colors.blueGrey : colors[label(b)]!;
    return tile(
        color,
        b != null && widget.write && data!['live'] ? () => decide(r, b) : null,
        [
          Icon(Icons.bed_outlined, size: 36, color: color),
          Text('Bed $n'),
          const SizedBox(height: 12),
          if (b == null)
            const Text('No roster entry')
          else ...[
            Text(b['name'],
                style: const TextStyle(fontWeight: FontWeight.bold)),
            Text(b['hostel_member_id'] ?? b['roll_number'],
                style: const TextStyle(fontSize: 12)),
            if (b['approved_leave'] == true && b['revision'] == 0)
              const Text('Approved leave'),
            const SizedBox(height: 8),
            Text(label(b),
                style: TextStyle(fontWeight: FontWeight.bold, color: color)),
            if (b['source'] != null)
              Text(b['source'], style: const TextStyle(fontSize: 12))
          ]
        ]);
  }

  void enter(RowData r) => setState(() {
        room = r['id'];
        floor = r['floor'];
        query = '';
      });
  @override
  Widget build(BuildContext context) {
    final d = data;
    final current = rooms.where((r) => r['id'] == room).firstOrNull;
    final floors = rooms.map((r) => r['floor'] as String).toSet();
    final active = floor ?? floors.firstOrNull;
    final index = current == null ? -1 : rooms.indexOf(current);
    final next = [...rooms.skip(index + 1), if (index > 0) ...rooms.take(index)]
        .where((r) => pending(r).isNotEmpty)
        .firstOrNull;
    final available = current == null
        ? <RowData>[]
        : pending(current)
            .where((b) => b['nonce'] == null && b['approved_leave'] != true)
            .toList();
    final shown = rooms.where((r) =>
        (!only || pending(r).isNotEmpty) &&
        (query.isEmpty
            ? r['floor'] == active
            : [
                r['number'],
                for (final b in rows(r['beds'])) ...[
                  b['name'],
                  b['roll_number']
                ]
              ].any((v) => v.toString().toLowerCase().contains(query))));
    return PopScope(
        canPop: call == null,
        onPopInvokedWithResult: (didPop, _) {
          if (!didPop) back();
        },
        child: AbsorbPointer(
            absorbing: busy,
            child: RefreshIndicator(
                onRefresh: load,
                child: ListView(
                    key: ValueKey(room ?? call ?? 'calls'),
                    physics: const AlwaysScrollableScrollPhysics(),
                    padding: const EdgeInsets.fromLTRB(16, 4, 16, 28),
                    children: [
                      Row(children: [
                        if (call != null)
                          IconButton(
                              onPressed: back,
                              icon: const Icon(Icons.arrow_back),
                              tooltip: 'Back'),
                        Expanded(
                            child: Text(
                                current != null
                                    ? 'Room ${current["number"]}'
                                    : d?['block'] ?? 'Open roll calls',
                                style: Theme.of(context).textTheme.titleLarge)),
                        IconButton(
                            onPressed: load,
                            icon: const Icon(Icons.refresh),
                            tooltip: 'Refresh rounds')
                      ]),
                      if (busy || loading) const LinearProgressIndicator(),
                      if (error != null) Text(error!),
                      if (call == null) ...[
                        if (calls.isEmpty && !loading && error == null)
                          Text(widget.write
                              ? 'No open roll calls. Open a scheduled call in the staff portal, then refresh.'
                              : 'No open roll calls in your assigned hostels.'),
                        for (final c in calls)
                          ListTile(
                              contentPadding: EdgeInsets.zero,
                              leading: const Icon(Icons.apartment),
                              title: Text(c['block']),
                              subtitle: Text(c['hostel']),
                              trailing: const Icon(Icons.chevron_right),
                              onTap: () {
                                setState(() => call = c['id']);
                                load();
                              })
                      ],
                      if (d != null) ...[
                        if (!d['live'])
                          Text(d['finalized']
                              ? 'Finalized'
                              : 'Closed · Review the roster in the portal'),
                        if (current != null)
                          Text('${d["block"]} · ${current["floor"]}'),
                        const SizedBox(height: 8),
                        Wrap(spacing: 12, runSpacing: 6, children: [
                          for (final e in (d['totals'] as RowData).entries)
                            Text('${e.value} ${e.key}',
                                style: TextStyle(
                                    color: colors[e.key],
                                    fontWeight: FontWeight.w600))
                        ]),
                        if (d['other'] > 0)
                          Text(
                              '${d["other"]} outside this layout. Review the roster after closing.'),
                        const SizedBox(height: 16),
                        if (current == null) ...[
                          TextField(
                              decoration: const InputDecoration(
                                  hintText: 'Room, name or roll number',
                                  prefixIcon: Icon(Icons.search),
                                  border: OutlineInputBorder()),
                              onChanged: (s) => setState(
                                  () => query = s.trim().toLowerCase())),
                          Wrap(spacing: 8, children: [
                            if (query.isEmpty)
                              for (final f in floors)
                                ChoiceChip(
                                    label: Text(f),
                                    selected: f == active,
                                    onSelected: (_) =>
                                        setState(() => floor = f)),
                            FilterChip(
                                label: const Text('Pending only'),
                                selected: only,
                                onSelected: (v) => setState(() => only = v))
                          ]),
                          if (shown.isEmpty) const Text('No matching rooms'),
                          grid([
                            for (final r in shown)
                              tile(const Color(0xff432070), () => enter(r), [
                                Text('Room ${r["number"]}',
                                    style: const TextStyle(
                                        fontWeight: FontWeight.bold,
                                        fontSize: 17)),
                                Text(r['floor']),
                                Wrap(children: [
                                  for (final b in rows(r['beds']).take(12))
                                    Icon(Icons.bed,
                                        size: 19, color: colors[label(b)])
                                ]),
                                Text('${pending(r).length} pending')
                              ])
                          ]),
                        ] else ...[
                          grid([
                            for (int i = 1; i <= current['capacity']; i++)
                              bedTile(current, i)
                          ]),
                          if (widget.write && d['live'] && available.isNotEmpty)
                            OutlinedButton(
                                onPressed: () =>
                                    mark(current, available, 'present'),
                                child: Text(
                                    'Mark ${available.length} pending present')),
                        ],
                        if (next != null)
                          Padding(
                              padding: const EdgeInsets.only(top: 16),
                              child: FilledButton(
                                  onPressed: () => enter(next),
                                  child: Text(
                                      'Next pending · Room ${next["number"]}'))),
                        if (widget.write &&
                            !d['finalized'] &&
                            d['totals']['pending'] == 0)
                          FilledButton(
                              onPressed: () => send(
                                  'finalize',
                                  {},
                                  'Finalize ${d["block"]}?',
                                  'This ends the call. Only a Super Admin can correct finalized attendance.'),
                              child: const Text('Finalize attendance'))
                      ]
                    ]))));
  }
}
