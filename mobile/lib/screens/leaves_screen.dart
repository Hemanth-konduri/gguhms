import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../api.dart';

const _plum = Color(0xff41245c);

/// Student Home Leave & Released Outing Slips screen.
class StudentLeavesScreen extends StatefulWidget {
  const StudentLeavesScreen(this.api, {super.key});
  final Api api;

  @override
  State<StudentLeavesScreen> createState() => _StudentLeavesScreenState();
}

class _StudentLeavesScreenState extends State<StudentLeavesScreen> {
  List<dynamic> _outings = [];
  List<dynamic> _requests = [];
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final outings = await widget.api.get('/leaves/outings') as List<dynamic>;
      final mine =
          await widget.api.get('/leaves/requests/mine') as List<dynamic>;
      if (!mounted) return;
      setState(() {
        _outings = outings;
        _requests = mine;
      });
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _openForm({Map<String, dynamic>? outing}) async {
    final isOuting = outing != null;
    final dest = TextEditingController();
    final reason = TextEditingController();
    DateTime dep = isOuting
        ? DateTime.parse(outing['starts_at']).toLocal()
        : DateTime.now().add(const Duration(hours: 2));
    DateTime ret = isOuting
        ? DateTime.parse(outing['ends_at']).toLocal()
        : DateTime.now().add(const Duration(days: 2));
    String? formError;

    final saved = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      showDragHandle: true,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setModal) => Padding(
          padding: EdgeInsets.fromLTRB(
              20, 8, 20, MediaQuery.of(ctx).viewInsets.bottom + 20),
          child: SingleChildScrollView(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(
                  isOuting
                      ? 'Apply for Outing (${outing['outing_date']})'
                      : 'Apply for Home Leave',
                  style: Theme.of(ctx).textTheme.titleLarge,
                ),
                const SizedBox(height: 6),
                const Text(
                  'Parent call verification is required before approval.',
                  style: TextStyle(fontSize: 13, color: Colors.black54),
                ),
                const SizedBox(height: 14),
                TextField(
                  controller: dest,
                  maxLength: 160,
                  decoration: const InputDecoration(
                    labelText: 'Destination',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: reason,
                  maxLength: 240,
                  decoration: const InputDecoration(
                    labelText: 'Reason',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 10),
                Text('Departure: ${dep.toString().substring(0, 16)}'),
                Text('Expected return: ${ret.toString().substring(0, 16)}'),
                if (!isOuting)
                  Wrap(spacing: 8, children: [
                    TextButton(
                      onPressed: () async {
                        final picked = await showDatePicker(
                          context: ctx,
                          initialDate: dep,
                          firstDate: DateTime.now(),
                          lastDate:
                              DateTime.now().add(const Duration(days: 60)),
                        );
                        if (picked != null) {
                          setModal(() => dep = DateTime(picked.year,
                              picked.month, picked.day, dep.hour, dep.minute));
                        }
                      },
                      child: const Text('Change departure'),
                    ),
                    TextButton(
                      onPressed: () async {
                        final picked = await showDatePicker(
                          context: ctx,
                          initialDate: ret.isAfter(dep) ? ret : dep,
                          firstDate: dep,
                          lastDate:
                              DateTime.now().add(const Duration(days: 90)),
                        );
                        if (picked != null) {
                          setModal(() => ret = DateTime(picked.year,
                              picked.month, picked.day, ret.hour, ret.minute));
                        }
                      },
                      child: const Text('Change return'),
                    ),
                  ]),
                if (formError != null) ...[
                  const SizedBox(height: 8),
                  Text(formError!, style: const TextStyle(color: Colors.red)),
                ],
                const SizedBox(height: 14),
                FilledButton(
                  style: FilledButton.styleFrom(backgroundColor: _plum),
                  onPressed: () async {
                    try {
                      await widget.api.post('/leaves/requests', {
                        'kind': isOuting ? 'outing' : 'home_leave',
                        if (isOuting) 'outing_window_id': outing['id'],
                        'departure_at': dep.toUtc().toIso8601String(),
                        'expected_return_at': ret.toUtc().toIso8601String(),
                        'destination': dest.text.trim(),
                        'reason': reason.text.trim(),
                      });
                      if (ctx.mounted) Navigator.pop(ctx, true);
                    } on ApiException catch (e) {
                      setModal(() => formError = e.message);
                    }
                  },
                  child: const Text('Submit request'),
                ),
              ],
            ),
          ),
        ),
      ),
    );
    if (saved == true) _load();
  }

  Future<void> _showPass(Map<String, dynamic> req) async {
    try {
      final pass = await widget.api.get('/leaves/requests/${req['id']}/qr');
      if (!mounted) return;
      final token = '${pass['qr_token']}';
      await showDialog<void>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: Text('Gate Pass · ${pass['pass_code']}'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('Hostel ID: ${pass['hostel_member_id'] ?? '-'}',
                  style: const TextStyle(fontWeight: FontWeight.bold)),
              Text('Roll No: ${pass['roll_number']}'),
              const SizedBox(height: 12),
              const Text('Present this signed pass code at the university gate:',
                  style: TextStyle(fontSize: 13)),
              const SizedBox(height: 6),
              SelectableText(
                token,
                style: const TextStyle(
                    fontFamily: 'monospace',
                    fontSize: 12,
                    fontWeight: FontWeight.w600),
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () {
                Clipboard.setData(ClipboardData(text: token));
                ScaffoldMessenger.of(ctx).showSnackBar(
                  const SnackBar(content: Text('Gate pass token copied')),
                );
              },
              child: const Text('Copy token'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(ctx),
              child: const Text('Close'),
            ),
          ],
        ),
      );
    } on ApiException catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Leaves & Outings'),
        actions: [
          IconButton(icon: const Icon(Icons.refresh), onPressed: _load),
        ],
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : ListView(
              padding: const EdgeInsets.all(16),
              children: [
                if (_error != null)
                  Text(_error!, style: const TextStyle(color: Colors.red)),
                FilledButton.icon(
                  style: FilledButton.styleFrom(backgroundColor: _plum),
                  onPressed: () => _openForm(),
                  icon: const Icon(Icons.home_outlined),
                  label: const Text('Apply for Home Leave'),
                ),
                const SizedBox(height: 18),
                Text('Available Outings',
                    style: Theme.of(context).textTheme.titleMedium),
                const SizedBox(height: 6),
                if (_outings.isEmpty)
                  const Card(
                    child: Padding(
                      padding: EdgeInsets.all(14),
                      child: Text(
                        'No outing window is currently released for your hostel.',
                      ),
                    ),
                  )
                else
                  ..._outings.map((o) {
                    final w = Map<String, dynamic>.from(o);
                    return Card(
                      child: ListTile(
                        leading: const Icon(Icons.event_available, color: _plum),
                        title: Text('Outing · ${w['outing_date']}'),
                        subtitle: Text(
                          '${w['starts_at'].toString().substring(0, 16)} → ${w['ends_at'].toString().substring(0, 16)}',
                        ),
                        trailing: FilledButton(
                          onPressed: () => _openForm(outing: w),
                          child: const Text('Apply'),
                        ),
                      ),
                    );
                  }),
                const SizedBox(height: 18),
                Text('My Requests',
                    style: Theme.of(context).textTheme.titleMedium),
                const SizedBox(height: 6),
                if (_requests.isEmpty)
                  const Text('No leave or outing requests yet.')
                else
                  ..._requests.map((raw) {
                    final r = Map<String, dynamic>.from(raw);
                    final st = '${r['status']}';
                    final pv = r['parent_verified'];
                    return Card(
                      child: Padding(
                        padding: const EdgeInsets.all(14),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Row(
                              mainAxisAlignment: MainAxisAlignment.spaceBetween,
                              children: [
                                Text(
                                  '${r['kind'] == 'home_leave' ? 'Home Leave' : 'Outing'} · ${r['pass_code']}',
                                  style: const TextStyle(
                                      fontWeight: FontWeight.bold),
                                ),
                                Chip(label: Text(st.toUpperCase())),
                              ],
                            ),
                            Text('Hostel ID: ${r['hostel_member_id'] ?? '-'}'),
                            Text('${r['destination']} · ${r['reason']}'),
                            Text(
                              'Parent check: ${pv == true ? 'Verified YES' : pv == false ? 'Verified NO' : 'Pending call'}',
                              style: const TextStyle(fontSize: 12),
                            ),
                            const SizedBox(height: 8),
                            Wrap(spacing: 8, children: [
                              if (st == 'approved' || st == 'out')
                                FilledButton.icon(
                                  onPressed: () => _showPass(r),
                                  icon: const Icon(Icons.qr_code_2),
                                  label: const Text('Gate Pass'),
                                ),
                              if (st == 'pending' || st == 'approved')
                                TextButton(
                                  onPressed: () async {
                                    try {
                                      await widget.api.post(
                                        '/leaves/requests/${r['id']}/cancel',
                                        {'expected_revision': r['revision']},
                                      );
                                      _load();
                                    } on ApiException catch (e) {
                                      if (context.mounted) {
                                        ScaffoldMessenger.of(context)
                                            .showSnackBar(SnackBar(
                                                content: Text(e.message)));
                                      }
                                    }
                                  },
                                  child: const Text('Cancel'),
                                ),
                            ]),
                          ],
                        ),
                      ),
                    );
                  }),
              ],
            ),
    );
  }
}

/// Warden / Chief Warden / Super Admin mobile quick leave review queue.
class WardenLeavesScreen extends StatefulWidget {
  const WardenLeavesScreen(this.api, {super.key});
  final Api api;

  @override
  State<WardenLeavesScreen> createState() => _WardenLeavesScreenState();
}

class _WardenLeavesScreenState extends State<WardenLeavesScreen> {
  List<dynamic> _items = [];
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final res = await widget.api.get('/leaves/requests?status=pending');
      if (!mounted) return;
      setState(() => _items = (res['items'] as List<dynamic>));
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _act(String path, Map<String, dynamic> body) async {
    try {
      await widget.api.post(path, body);
      _load();
    } on ApiException catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Leave & Outing Queue'),
        actions: [
          IconButton(icon: const Icon(Icons.refresh), onPressed: _load),
        ],
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
              ? Center(child: Text(_error!))
              : _items.isEmpty
                  ? const Center(child: Text('No pending leave requests.'))
                  : ListView.builder(
                      padding: const EdgeInsets.all(14),
                      itemCount: _items.length,
                      itemBuilder: (ctx, i) {
                        final r = Map<String, dynamic>.from(_items[i]);
                        final pv = r['parent_verified'];
                        return Card(
                          child: Padding(
                            padding: const EdgeInsets.all(14),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  '${r['hostel_member_id'] ?? r['roll_number']} · ${r['student_name']}',
                                  style: const TextStyle(
                                      fontWeight: FontWeight.bold, fontSize: 15),
                                ),
                                Text(
                                    'Roll: ${r['roll_number']} · ${r['kind'] == 'home_leave' ? 'Home Leave' : 'Outing'} · ${r['pass_code']}'),
                                Text('${r['destination']} — ${r['reason']}'),
                                Text(
                                  'Parent check: ${pv == true ? 'YES' : pv == false ? 'NO' : 'Pending call'}',
                                  style: const TextStyle(fontSize: 12),
                                ),
                                const SizedBox(height: 8),
                                Wrap(spacing: 8, children: [
                                  OutlinedButton(
                                    onPressed: () => _act(
                                      '/leaves/requests/${r['id']}/parent-verify',
                                      {
                                        'expected_revision': r['revision'],
                                        'verified': true,
                                      },
                                    ),
                                    child: const Text('Parent YES'),
                                  ),
                                  OutlinedButton(
                                    onPressed: () => _act(
                                      '/leaves/requests/${r['id']}/parent-verify',
                                      {
                                        'expected_revision': r['revision'],
                                        'verified': false,
                                      },
                                    ),
                                    child: const Text('Parent NO'),
                                  ),
                                  FilledButton(
                                    style: FilledButton.styleFrom(
                                        backgroundColor: _plum),
                                    onPressed: pv == true
                                        ? () => _act(
                                              '/leaves/requests/${r['id']}/decision',
                                              {
                                                'expected_revision':
                                                    r['revision'],
                                                'approve': true,
                                              },
                                            )
                                        : null,
                                    child: const Text('Approve'),
                                  ),
                                  TextButton(
                                    onPressed: () => _act(
                                      '/leaves/requests/${r['id']}/decision',
                                      {
                                        'expected_revision': r['revision'],
                                        'approve': false,
                                      },
                                    ),
                                    child: const Text('Reject'),
                                  ),
                                ]),
                              ],
                            ),
                          ),
                        );
                      },
                    ),
    );
  }
}
