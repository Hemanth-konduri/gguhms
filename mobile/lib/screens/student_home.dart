import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../session.dart';
import '../api.dart';
import '../location_check.dart';
import '../strings.dart';

/// Student profile, linked phone and voluntary location check.
/// Phase 4 adds the Mark button and today's status; Phase 6 adds calendar and summary.
class StudentHome extends ConsumerWidget {
  const StudentHome({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final session = ref.watch(sessionProvider);
    final profile = session.profile ?? const {};
    final student = Map<String, dynamic>.from(profile['student'] ?? const {});
    return Scaffold(
      appBar: AppBar(
        title: Text(t('appTitle')),
        actions: [
          IconButton(
              icon: const Icon(Icons.refresh),
              tooltip: 'Refresh allocation',
              onPressed: () async {
                try {
                  await session.refreshProfile();
                } on ApiException catch (e) {
                  if (context.mounted)
                    ScaffoldMessenger.of(context).showSnackBar(SnackBar(
                        content: Text(
                            'Could not refresh. Showing previous details. ${e.message}')));
                }
              }),
          IconButton(
              icon: const Icon(Icons.logout),
              tooltip: t('signOut'),
              onPressed: session.logout),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Card(
            child: ListTile(
              leading: const CircleAvatar(child: Icon(Icons.person)),
              title: Text('${profile['name'] ?? ''}'),
              subtitle: Text('${student['roll_number'] ?? ''}'),
            ),
          ),
          Card(
            child: Column(
              children: [
                ListTile(
                  title: Text('${student['hostel'] ?? 'Hostel'}'),
                  subtitle: Text(student['bed'] == null
                      ? 'No confirmed bed assignment'
                      : 'Block ${student['block']} · Floor ${student['floor']}\nRoom ${student['room']} · Bed ${student['bed']}'),
                ),
                ListTile(
                    title: Text(t('markingMode')),
                    trailing: Text('${student['marking_mode'] ?? ''}')),
                ListTile(
                    leading: const Icon(Icons.phonelink_lock),
                    title: Text(t('phoneLinked'))),
              ],
            ),
          ),
          Card(
            child: ListTile(
              leading: const Icon(Icons.email_outlined),
              title: const Text('Confirm email change'),
              subtitle: Text('${profile['email'] ?? ''}'),
              onTap: () => showDialog<void>(
                context: context,
                builder: (_) => _EmailChange(session: session),
              ),
            ),
          ),
          _LocationCard(session.api),
          Card(
            child: ListTile(
              leading: const Icon(Icons.event_available),
              title: Text(t('todayTitle')),
              subtitle: Text(t('todayPending')),
            ),
          ),
        ],
      ),
    );
  }
}

class _LocationCard extends StatefulWidget {
  const _LocationCard(this.api);
  final Api api;
  @override
  State<_LocationCard> createState() => _LocationCardState();
}

class _LocationCardState extends State<_LocationCard> {
  bool busy = false;
  String? result;

  Future<void> run() async {
    setState(() {
      busy = true;
      result = null;
    });
    String answer;
    try {
      answer = await checkLocation(widget.api);
    } on ApiException catch (e) {
      answer = e.message;
    } catch (_) {
      answer =
          'Could not finish the check. Check GPS and internet access, then retry.';
    }
    if (mounted)
      setState(() {
        busy = false;
        result = answer;
      });
  }

  @override
  Widget build(BuildContext context) => Card(
          child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('Hostel location',
              style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 6),
          const Text(
              'Send one GPS reading and the connected Wi-Fi access point ID. Only the check result is logged. This does not mark attendance.'),
          const SizedBox(height: 12),
          FilledButton.icon(
              onPressed: busy ? null : run,
              icon: const Icon(Icons.my_location),
              label: Text(busy ? 'Checking…' : 'Check location')),
          if (result != null) Semantics(liveRegion: true, child: Text(result!)),
        ]),
      ));
}

class _EmailChange extends StatefulWidget {
  const _EmailChange({required this.session});
  final Session session;
  @override
  State<_EmailChange> createState() => _EmailChangeState();
}

class _EmailChangeState extends State<_EmailChange> {
  final oldCode = TextEditingController();
  final newCode = TextEditingController();
  bool busy = false;
  String? error;

  @override
  void dispose() {
    oldCode.dispose();
    newCode.dispose();
    super.dispose();
  }

  Future<void> confirm() async {
    setState(() => busy = true);
    try {
      final session = widget.session;
      await session.api
          .post('/students/${session.profile!['id']}/email-change/confirm', {
        'old_code': oldCode.text.trim(),
        'new_code': newCode.text.trim(),
      });
      if (mounted) Navigator.pop(context);
      await session.logout();
    } catch (_) {
      if (mounted) {
        setState(() {
          busy = false;
          error = 'Unable to confirm. Check the codes and your connection.';
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Confirm email change'),
        scrollable: true,
        content: Column(mainAxisSize: MainAxisSize.min, children: [
          const Text(
              'Check the new address in your original inbox. Only confirm a change you requested. You will be signed out.'),
          for (final field in [oldCode, newCode])
            TextField(
                controller: field,
                keyboardType: TextInputType.number,
                obscureText: true,
                maxLength: 6,
                enabled: !busy,
                decoration: InputDecoration(
                    labelText: field == oldCode
                        ? 'Current inbox code'
                        : 'New inbox code')),
          if (error != null) Text(error!),
        ]),
        actions: [
          TextButton(
              onPressed: busy ? null : () => Navigator.pop(context),
              child: const Text('Cancel')),
          FilledButton(
              onPressed: busy ? null : confirm, child: const Text('Confirm')),
        ],
      );
}
