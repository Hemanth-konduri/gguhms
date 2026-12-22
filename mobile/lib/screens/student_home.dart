import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../session.dart';
import 'calendar.dart';
import '../alerts.dart';
import '../api.dart';
import '../location_check.dart';
import '../strings.dart';
import 'identity_screen.dart';
import 'leaves_screen.dart';

const _plum = Color(0xff41245c);
const _ink = Color(0xff28232d);
const _canvas = Color(0xfffaf9f7);

class StudentHome extends ConsumerStatefulWidget {
  const StudentHome({super.key});

  @override
  ConsumerState<StudentHome> createState() => _StudentHomeState();
}

class _StudentHomeState extends ConsumerState<StudentHome> {
  int page = 0;
  int revision = 0;

  @override
  Widget build(BuildContext context) {
    final session = ref.watch(sessionProvider);
    final profile = session.profile ?? const {};
    final student = Map<String, dynamic>.from(profile['student'] ?? const {});
    final name = (profile['name'] as String? ?? '').trim();
    final firstName = name.split(RegExp(r'\s+')).first;
    final type = Theme.of(context).textTheme;
    return Alerts(
        api: session.api,
        child: Scaffold(
          backgroundColor: _canvas,
          appBar: AppBar(
            backgroundColor: Colors.white,
            surfaceTintColor: Colors.transparent,
            title: Row(children: [
              Image.asset('assets/ggu.png',
                  width: 76, semanticLabel: 'Godavari Global University'),
              const SizedBox(width: 14),
              Flexible(
                  child: Text(t('hostels'),
                      style: const TextStyle(fontWeight: FontWeight.w600))),
            ]),
            actions: [
              IconButton(
                  icon: const Icon(Icons.refresh_rounded),
                  tooltip: 'Refresh allocation',
                  onPressed: () async {
                    try {
                      await session.refreshProfile();
                      if (mounted) setState(() => revision++);
                    } on ApiException catch (e) {
                      if (context.mounted) {
                        ScaffoldMessenger.of(context)
                            .showSnackBar(SnackBar(content: Text(e.message)));
                      }
                    }
                  }),
            ],
          ),
          body: page == 1
              ? Center(
                  child: ConstrainedBox(
                      constraints: const BoxConstraints(maxWidth: 640),
                      child: AttendanceCalendar(session.api,
                          key: ValueKey(revision))))
              : SafeArea(
                  top: false,
                  child: Center(
                      child: ConstrainedBox(
                          constraints: const BoxConstraints(maxWidth: 640),
                          child: ListView(
                            key: PageStorageKey(page),
                            padding: const EdgeInsets.fromLTRB(20, 22, 20, 24),
                            children: page == 0
                                ? [
                                    Text(
                                        firstName.isEmpty
                                            ? 'Student home'
                                            : '${t('greeting')}, $firstName',
                                        style: type.headlineMedium?.copyWith(
                                            color: _ink,
                                            fontWeight: FontWeight.w700)),
                                    const SizedBox(height: 16),
                                    ClipRRect(
                                        borderRadius: BorderRadius.circular(18),
                                        child: ColoredBox(
                                            color: _plum,
                                            child: Column(
                                                crossAxisAlignment:
                                                    CrossAxisAlignment.stretch,
                                                children: [
                                                  Image.asset(
                                                      'assets/campus.png',
                                                      height: 104,
                                                      fit: BoxFit.cover,
                                                      excludeFromSemantics:
                                                          true),
                                                  Padding(
                                                      padding: const EdgeInsets
                                                          .fromLTRB(
                                                          18, 14, 18, 16),
                                                      child: Column(
                                                          crossAxisAlignment:
                                                              CrossAxisAlignment
                                                                  .start,
                                                          children: [
                                                            Text(t('residence'),
                                                                style: const TextStyle(
                                                                    color: Color(
                                                                        0xffeadced))),
                                                            const SizedBox(
                                                                height: 3),
                                                            Text(
                                                                '${student['hostel'] ?? 'Hostel assignment pending'}',
                                                                style: type.titleLarge?.copyWith(
                                                                    color: Colors
                                                                        .white,
                                                                    fontWeight:
                                                                        FontWeight
                                                                            .bold)),
                                                            const SizedBox(
                                                                height: 6),
                                                            Text(
                                                                student['bed'] ==
                                                                        null
                                                                    ? t('noBed')
                                                                    : '${t('block')} ${student['block']} · ${t('floor')} ${student['floor']}\n${t('room')} ${student['room']} · ${t('bed')} ${student['bed']}',
                                                                style: const TextStyle(
                                                                    color: Colors
                                                                        .white,
                                                                    height:
                                                                        1.45)),
                                                          ]))
                                                ]))),
                                    const SizedBox(height: 22),
                                    Text(t('todayTitle'),
                                        style: type.titleLarge?.copyWith(
                                            fontWeight: FontWeight.bold)),
                                    const SizedBox(height: 6),
                                    _RollCheck(session.api,
                                        key: ValueKey(revision)),
                                    const SizedBox(height: 20),
                                    _ActionRow(
                                        icon: Icons.near_me_outlined,
                                        title: t('location'),
                                        detail: t('locationHint'),
                                        onTap: () => showModalBottomSheet<void>(
                                            context: context,
                                            isScrollControlled: true,
                                            useSafeArea: true,
                                            showDragHandle: true,
                                            backgroundColor: Colors.white,
                                            builder: (_) => SafeArea(
                                                child: SingleChildScrollView(
                                                    child: _LocationCard(
                                                        session.api))))),
                                    const SizedBox(height: 8),
                                    _ActionRow(
                                        icon: Icons.badge_outlined,
                                        title: t('identity'),
                                        detail: t('identityHint'),
                                        onTap: () => Navigator.push(
                                            context,
                                            MaterialPageRoute(
                                                builder: (_) => IdentityScreen(
                                                    session.api)))),
                                    const SizedBox(height: 8),
                                    _ActionRow(
                                        icon: Icons.exit_to_app_outlined,
                                        title: 'Leaves & Outings',
                                        detail:
                                            'Home leave slips, released outings & gate pass',
                                        onTap: () => Navigator.push(
                                            context,
                                            MaterialPageRoute(
                                                builder: (_) =>
                                                    StudentLeavesScreen(
                                                        session.api)))),
                                  ]
                                : [
                                    Text(t('profile'),
                                        style: type.headlineMedium?.copyWith(
                                            fontWeight: FontWeight.bold)),
                                    const SizedBox(height: 20),
                                    Text(name, style: type.titleLarge),
                                    Text('${student['roll_number'] ?? ''}'),
                                    const Divider(height: 32),
                                    ListTile(
                                        contentPadding: EdgeInsets.zero,
                                        leading: const Icon(
                                            Icons.phonelink_lock_outlined),
                                        title: Text(t('linked')),
                                        subtitle: Text(t('phoneLinked'))),
                                    ListTile(
                                        contentPadding: EdgeInsets.zero,
                                        leading: const Icon(
                                            Icons.fact_check_outlined),
                                        title: Text(t('markingMode')),
                                        subtitle: Text(
                                            '${student['marking_mode'] ?? 'Pending'}')),
                                    const SizedBox(height: 12),
                                    _ActionRow(
                                        icon: Icons.mail_outline,
                                        title: t('emailChange'),
                                        detail: '${profile['email'] ?? ''}',
                                        onTap: () => showDialog<void>(
                                            context: context,
                                            builder: (_) => _EmailChange(
                                                session: session))),
                                    const SizedBox(height: 20),
                                    Text(t('language')),
                                    const LanguagePicker(),
                                    const SizedBox(height: 14),
                                    const AlertControls(),
                                    Align(
                                        alignment: Alignment.centerLeft,
                                        child: TextButton.icon(
                                            icon: const Icon(Icons.logout),
                                            label: Text(t('signOut')),
                                            onPressed: session.logout)),
                                  ],
                          )))),
          bottomNavigationBar: NavigationBar(
            backgroundColor: Colors.white,
            indicatorColor: const Color(0xffebdeef),
            selectedIndex: page,
            onDestinationSelected: (index) => setState(() => page = index),
            destinations: [
              NavigationDestination(
                  icon: Icon(Icons.home_outlined),
                  selectedIcon: Icon(Icons.home),
                  label: t('home')),
              NavigationDestination(
                  icon: const Icon(Icons.calendar_month_outlined),
                  selectedIcon: const Icon(Icons.calendar_month),
                  label: t('calendar')),
              NavigationDestination(
                  icon: Icon(Icons.person_outline),
                  selectedIcon: Icon(Icons.person),
                  label: t('account')),
            ],
          ),
        ));
  }
}

class _RollCheck extends StatefulWidget {
  const _RollCheck(this.api, {super.key});
  final Api api;
  @override
  State<_RollCheck> createState() => _RollCheckState();
}

class _RollCheckState extends State<_RollCheck> {
  bool busy = false;
  String? result;
  bool ready = false;

  @override
  void initState() {
    super.initState();
    check(preview: true);
  }

  Future<void> check({bool preview = false}) async {
    setState(() => busy = true);
    try {
      final call = await widget.api.get('/attendance/current');
      if (!mounted) return;
      ready = call['status'] == 'ready';
      switch (call['status']) {
        case 'ready':
          final end = DateTime.parse(call['ends_at'])
              .toUtc()
              .add(const Duration(hours: 5, minutes: 30));
          result = '${t("openUntil")} ${end.toString().substring(11, 16)} IST';
          if (preview) return;
          final proceed = await showDialog<bool>(
              context: context,
              builder: (context) => AlertDialog(
                    title: Text(t('verifyTitle')),
                    content: Text(t('verifyHint')),
                    actions: [
                      TextButton(
                          onPressed: () => Navigator.pop(context, false),
                          child: Text(t('cancel'))),
                      FilledButton(
                          onPressed: () => Navigator.pop(context, true),
                          child: Text(t('verify'))),
                    ],
                  ));
          if (!mounted || proceed != true) return;
          result = await checkLocation(widget.api,
              callId: call['call_id'] as String);
          ready = false;
        case 'verified':
          result = '${t('recorded')} · ${t(call["attendance"] ?? "pending")}';
        case 'awaiting_identity':
          result = t('showID');
        default:
          final latest = await widget.api.get('/attendance/latest');
          if (latest == null) {
            result = t('noOpen');
          } else {
            final start = DateTime.parse(latest['starts_at'])
                .toUtc()
                .add(const Duration(hours: 5, minutes: 30));
            final label = language.value != 'en'
                ? t(latest['status'] ?? 'pending')
                : const {
                      'present': 'Present',
                      'late': 'Late',
                      'absent': 'Absent',
                      'leave': 'On leave',
                    }[latest['status']] ??
                    'Pending warden review';
            result =
                '${t('latest')} · ${start.toString().substring(0, 16)} IST\n$label';
          }
      }
    } on ApiException catch (e) {
      result = e.message;
    } catch (_) {
      result = 'Could not complete the check. Try again.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) =>
      Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (result != null)
          Semantics(
              liveRegion: true,
              child: Container(
                  padding: const EdgeInsets.all(14),
                  decoration: BoxDecoration(
                      color: const Color(0xfff1ecf8),
                      borderRadius: BorderRadius.circular(14)),
                  child: Text(result!,
                      style: const TextStyle(
                          fontWeight: FontWeight.w600, color: _plum))))
        else
          Text(t('hint')),
        const SizedBox(height: 10),
        FilledButton(
            onPressed: busy ? null : check,
            child: Text(busy
                ? t('checking')
                : ready
                    ? t('verify')
                    : t('check'))),
      ]);
}

class _ActionRow extends StatelessWidget {
  const _ActionRow(
      {required this.icon,
      required this.title,
      required this.detail,
      required this.onTap});
  final IconData icon;
  final String title;
  final String detail;
  final VoidCallback onTap;
  @override
  Widget build(BuildContext context) => Material(
        color: Colors.white,
        shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(14),
            side: const BorderSide(color: Color(0xffe5e0da))),
        clipBehavior: Clip.antiAlias,
        child: ListTile(
            contentPadding:
                const EdgeInsets.symmetric(horizontal: 14, vertical: 5),
            leading: Icon(icon, color: const Color(0xff9c1946)),
            title: Text(title,
                style: const TextStyle(fontWeight: FontWeight.w600)),
            subtitle: Text(detail),
            trailing: const Icon(Icons.chevron_right),
            onTap: onTap),
      );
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
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(t('Hostel location'),
              style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 6),
          Text(t(
              'Send one GPS reading and the connected Wi-Fi access point ID. Only the check result is logged. This does not mark attendance.')),
          const SizedBox(height: 12),
          FilledButton.icon(
              onPressed: busy ? null : run,
              icon: const Icon(Icons.my_location),
              label: Text(busy ? t('checking') : t('Check location'))),
          if (result != null) Semantics(liveRegion: true, child: Text(result!)),
        ]),
      );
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
        title: Text(t('emailChange')),
        scrollable: true,
        content: Column(mainAxisSize: MainAxisSize.min, children: [
          Text(t(
              'Check the new address in your original inbox. Only confirm a change you requested. You will be signed out.')),
          for (final field in [oldCode, newCode])
            TextField(
                controller: field,
                keyboardType: TextInputType.number,
                obscureText: true,
                maxLength: 6,
                enabled: !busy,
                decoration: InputDecoration(
                    labelText: field == oldCode
                        ? t('Current inbox code')
                        : t('New inbox code'))),
          if (error != null) Text(error!),
        ]),
        actions: [
          TextButton(
              onPressed: busy ? null : () => Navigator.pop(context),
              child: Text(t('cancel'))),
          FilledButton(
              onPressed: busy ? null : confirm, child: Text(t('Confirm'))),
        ],
      );
}
