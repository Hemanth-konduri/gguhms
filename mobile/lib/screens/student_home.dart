import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';

import '../alerts.dart';
import '../api.dart';
import '../location_check.dart';
import '../session.dart';
import '../strings.dart';
import 'attendance_analytics.dart';
import 'calendar.dart';
import 'identity_screen.dart';
import 'leaves_screen.dart';
import 'student_profile_sheet.dart';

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

String _greeting(DateTime ist) {
  final h = ist.hour;
  if (h < 12) return 'Good morning';
  if (h < 17) return 'Good afternoon';
  return 'Good evening';
}

class StudentHome extends ConsumerStatefulWidget {
  const StudentHome({super.key});

  @override
  ConsumerState<StudentHome> createState() => _StudentHomeState();
}

class _StudentHomeState extends ConsumerState<StudentHome> {
  int page = 0;
  int revision = 0;
  bool _onboardingShown = false;
  late DateTime _istNow;
  Timer? _clock;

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
    WidgetsBinding.instance.addPostFrameCallback((_) => _checkOnboarding());
  }

  @override
  void dispose() {
    _clock?.cancel();
    super.dispose();
  }

  Future<void> _checkOnboarding() async {
    if (_onboardingShown || !mounted) return;
    final session = ref.read(sessionProvider);
    final profile = session.profile ?? const {};
    final student = Map<String, dynamic>.from(profile['student'] ?? const {});
    if (student['profile_complete'] == false) {
      _onboardingShown = true;
      await _openProfileEditor(session, isOnboarding: true);
    }
  }

  Future<void> _openProfileEditor(Session session,
      {bool isOnboarding = false}) async {
    final saved = await Navigator.push<bool>(
      context,
      MaterialPageRoute(
        builder: (_) => StudentProfileFormScreen(
          api: session.api,
          initial: session.profile ?? const {},
          isOnboarding: isOnboarding,
        ),
      ),
    );
    if (saved == true) {
      try {
        await session.refreshProfile();
      } catch (_) {}
      if (mounted) setState(() => revision++);
    }
  }

  Future<void> _refresh(Session session) async {
    try {
      await session.refreshProfile();
      if (mounted) setState(() => revision++);
    } on ApiException catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final session = ref.watch(sessionProvider);
    final profile = session.profile ?? const {};
    final student = Map<String, dynamic>.from(profile['student'] ?? const {});
    final name = (profile['name'] as String? ?? '').trim();
    final firstName =
        name.isEmpty ? 'Student' : name.split(RegExp(r'\s+')).first;
    final incomplete = student['profile_complete'] == false;

    Widget body;
    if (page == 1) {
      body =
          StudentLeavesScreen(session.api, key: ValueKey('leaves-$revision'));
    } else if (page == 2) {
      body = Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 640),
          child:
              AttendanceCalendar(session.api, key: ValueKey('cal-$revision')),
        ),
      );
    } else if (page == 3) {
      body = _buildAccountPage(session, profile, student, name);
    } else {
      body = _buildHomePage(
          session, profile, student, name, firstName, incomplete);
    }

    return Alerts(
      api: session.api,
      child: Scaffold(
        backgroundColor: _canvas,
        extendBody: false,
        appBar: page == 1
            ? null
            : AppBar(
                backgroundColor: Colors.white,
                surfaceTintColor: Colors.transparent,
                elevation: 0,
                centerTitle: true,
                leading: IconButton(
                  icon: const Icon(Icons.refresh_rounded, color: _plum),
                  tooltip: 'Refresh allocation',
                  onPressed: () => _refresh(session),
                ),
                title: Image.asset(
                  'assets/ggu.png',
                  width: 96,
                  semanticLabel: 'Godavari Global University',
                ),
                actions: [
                  Padding(
                    padding: const EdgeInsets.only(right: 12),
                    child: InkWell(
                      borderRadius: BorderRadius.circular(24),
                      onTap: () => setState(() => page = 3),
                      child: CircleAvatar(
                        radius: 18,
                        backgroundColor: _plum,
                        child: Text(
                          _initials(name),
                          style: const TextStyle(
                            color: Colors.white,
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                    ),
                  ),
                ],
              ),
        body: body,
        bottomNavigationBar: _CurvedFooter(
          selectedIndex: page,
          onSelect: (index) => setState(() => page = index),
        ),
      ),
    );
  }

  Widget _buildHomePage(
    Session session,
    Map<String, dynamic> profile,
    Map<String, dynamic> student,
    String name,
    String firstName,
    bool incomplete,
  ) {
    final dayDate = DateFormat('EEEE, d MMM yyyy').format(_istNow);
    final timeStr = DateFormat('h:mm a').format(_istNow);
    final hostelIdText = '${student['hostel_member_id'] ?? ''}'.trim();
    final academicLine = [
      student['academic_year'],
      student['branch'],
      student['section'] != null && '${student['section']}'.isNotEmpty
          ? 'Sec ${student['section']}'
          : null,
    ].where((e) => e != null && '$e'.trim().isNotEmpty).join(' · ');

    return RefreshIndicator(
      onRefresh: () => _refresh(session),
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 640),
          child: ListView(
            padding: const EdgeInsets.fromLTRB(18, 16, 18, 112),
            children: [
              // Greeting + Live Date / Day / Time
              Text(
                '${_greeting(_istNow)}, $firstName',
                style: const TextStyle(
                  fontSize: 24,
                  fontWeight: FontWeight.w800,
                  color: _ink,
                  letterSpacing: -0.4,
                ),
              ),
              const SizedBox(height: 3),
              Wrap(
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  const Icon(Icons.schedule_rounded,
                      size: 14, color: Color(0xff6f637a)),
                  const SizedBox(width: 5),
                  Text(
                    '$dayDate · $timeStr',
                    style: const TextStyle(
                      fontSize: 13,
                      color: Color(0xff6f637a),
                      fontWeight: FontWeight.w500,
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 16),

              // Incomplete profile banner
              if (incomplete)
                Container(
                  margin: const EdgeInsets.only(bottom: 14),
                  padding:
                      const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
                  decoration: BoxDecoration(
                    color: const Color(0xfffff4e5),
                    borderRadius: BorderRadius.circular(14),
                    border: Border.all(color: const Color(0xfff0c987)),
                  ),
                  child: Row(
                    children: [
                      const Icon(Icons.info_outline, color: Color(0xff895100)),
                      const SizedBox(width: 10),
                      const Expanded(
                        child: Text(
                          'Complete your Hostel ID, academic & parent details.',
                          style: TextStyle(
                            fontSize: 12.5,
                            fontWeight: FontWeight.w600,
                            color: Color(0xff6b3f00),
                          ),
                        ),
                      ),
                      TextButton(
                        onPressed: () =>
                            _openProfileEditor(session, isOnboarding: true),
                        child: const Text('Fill now'),
                      ),
                    ],
                  ),
                ),

              // Hero Student ID Card with large avatar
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
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.center,
                      children: [
                        Container(
                          padding: const EdgeInsets.all(3),
                          decoration: BoxDecoration(
                            shape: BoxShape.circle,
                            border: Border.all(color: _gold, width: 2.2),
                          ),
                          child: CircleAvatar(
                            radius: 36,
                            backgroundColor: const Color(0xff5b3780),
                            child: Text(
                              _initials(name),
                              style: const TextStyle(
                                fontSize: 24,
                                fontWeight: FontWeight.w800,
                                color: Colors.white,
                              ),
                            ),
                          ),
                        ),
                        const SizedBox(width: 16),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                name.isEmpty ? 'Student' : name,
                                style: const TextStyle(
                                  fontSize: 20,
                                  fontWeight: FontWeight.w800,
                                  color: Colors.white,
                                ),
                              ),
                              const SizedBox(height: 5),
                              Container(
                                padding: const EdgeInsets.symmetric(
                                    horizontal: 10, vertical: 4),
                                decoration: BoxDecoration(
                                  color: _gold.withValues(alpha: 0.2),
                                  borderRadius: BorderRadius.circular(20),
                                  border: Border.all(
                                      color: _gold.withValues(alpha: 0.7)),
                                ),
                                child: Text(
                                  hostelIdText.isNotEmpty
                                      ? 'Hostel ID: $hostelIdText'
                                      : 'Hostel ID: Not set',
                                  style: const TextStyle(
                                    fontSize: 12,
                                    fontWeight: FontWeight.w700,
                                    color: _gold,
                                  ),
                                ),
                              ),
                              const SizedBox(height: 6),
                              Text(
                                '${student['roll_number'] ?? ''}  ·  ${profile['phone'] ?? 'No phone'}',
                                style: const TextStyle(
                                  fontSize: 12.5,
                                  color: Color(0xffeadced),
                                ),
                              ),
                            ],
                          ),
                        ),
                      ],
                    ),
                    const Padding(
                      padding: EdgeInsets.symmetric(vertical: 14),
                      child: Divider(color: Color(0x33ffffff), height: 1),
                    ),
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                '${student['hostel'] ?? 'Hostel'}',
                                style: const TextStyle(
                                  fontSize: 15,
                                  fontWeight: FontWeight.w700,
                                  color: Colors.white,
                                ),
                              ),
                              Text(
                                student['bed'] == null
                                    ? 'No confirmed bed assignment'
                                    : 'Block ${student['block'] ?? '-'} · Floor ${student['floor'] ?? '-'} · Room ${student['room'] ?? '-'} · Bed ${student['bed'] ?? '-'}',
                                style: const TextStyle(
                                  fontSize: 12,
                                  color: Color(0xffe1d4ea),
                                ),
                              ),
                              if (academicLine.isNotEmpty) ...[
                                const SizedBox(height: 4),
                                Text(
                                  academicLine,
                                  style: const TextStyle(
                                    fontSize: 11.5,
                                    color: _gold,
                                    fontWeight: FontWeight.w600,
                                  ),
                                ),
                              ],
                            ],
                          ),
                        ),
                        IconButton(
                          tooltip: 'Edit profile',
                          onPressed: () => _openProfileEditor(session),
                          icon: const Icon(Icons.edit_outlined,
                              color: Colors.white70, size: 20),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 18),

              // Today's attendance check card
              Container(
                padding: const EdgeInsets.all(16),
                decoration: BoxDecoration(
                  color: Colors.white,
                  borderRadius: BorderRadius.circular(20),
                  border: Border.all(color: const Color(0xffe7e0ec)),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      t('today'),
                      style: const TextStyle(
                        fontSize: 16,
                        fontWeight: FontWeight.w700,
                        color: _ink,
                      ),
                    ),
                    const SizedBox(height: 8),
                    _RollCheck(session.api, key: ValueKey('roll-$revision')),
                  ],
                ),
              ),
              const SizedBox(height: 16),

              // Attendance Analytics with Ring Gauge & Bar Chart
              AttendanceAnalyticsCard(
                key: ValueKey('analytics-$revision'),
                api: session.api,
                onOpenCalendar: () => setState(() => page = 2),
              ),
              const SizedBox(height: 18),

              // Quick Features 2x2 Grid
              const Text(
                'Quick Features',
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
                  _QuickTile(
                    icon: Icons.exit_to_app_rounded,
                    title: 'Leaves & Outings',
                    subtitle: 'Slips & gate pass',
                    color: _rose,
                    onTap: () => setState(() => page = 1),
                  ),
                  _QuickTile(
                    icon: Icons.near_me_outlined,
                    title: t('location'),
                    subtitle: 'GPS & Wi-Fi test',
                    color: _plum,
                    onTap: () => showModalBottomSheet<void>(
                      context: context,
                      isScrollControlled: true,
                      useSafeArea: true,
                      showDragHandle: true,
                      backgroundColor: Colors.white,
                      builder: (_) => SafeArea(
                        child: SingleChildScrollView(
                          child: _LocationCard(session.api),
                        ),
                      ),
                    ),
                  ),
                  _QuickTile(
                    icon: Icons.badge_outlined,
                    title: t('identity'),
                    subtitle: 'Consent & appeals',
                    color: const Color(0xff147a4d),
                    onTap: () => Navigator.push(
                      context,
                      MaterialPageRoute(
                        builder: (_) => IdentityScreen(session.api),
                      ),
                    ),
                  ),
                  _QuickTile(
                    icon: Icons.calendar_month_rounded,
                    title: t('calendar'),
                    subtitle: 'Monthly history',
                    color: const Color(0xff2563a8),
                    onTap: () => setState(() => page = 2),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildAccountPage(
    Session session,
    Map<String, dynamic> profile,
    Map<String, dynamic> student,
    String name,
  ) {
    final rows = <(String, String)>[
      ('Hostel ID', '${student['hostel_member_id'] ?? 'Not set'}'),
      ('Roll number', '${student['roll_number'] ?? '-'}'),
      ('University email', '${profile['email'] ?? '-'}'),
      ('Personal email', '${student['personal_email'] ?? 'Not set'}'),
      ('Mobile number', '${profile['phone'] ?? 'Not set'}'),
      ('Date of birth', '${student['date_of_birth'] ?? 'Not set'}'),
      ('Academic year', '${student['academic_year'] ?? 'Not set'}'),
      ('Department', '${student['department'] ?? 'Not set'}'),
      ('Branch', '${student['branch'] ?? 'Not set'}'),
      ('Section', '${student['section'] ?? 'Not set'}'),
      ('Parent / Guardian', '${student['parent_name'] ?? 'Not set'}'),
      ('Parent phone', '${student['parent_phone'] ?? 'Not set'}'),
      ('Marking mode', '${student['marking_mode'] ?? 'pending'}'),
    ];

    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 640),
        child: ListView(
          padding: const EdgeInsets.fromLTRB(18, 18, 18, 112),
          children: [
            Row(
              children: [
                CircleAvatar(
                  radius: 32,
                  backgroundColor: _plum,
                  child: Text(
                    _initials(name),
                    style: const TextStyle(
                      fontSize: 22,
                      fontWeight: FontWeight.w800,
                      color: Colors.white,
                    ),
                  ),
                ),
                const SizedBox(width: 14),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        name,
                        style: const TextStyle(
                          fontSize: 20,
                          fontWeight: FontWeight.w800,
                          color: _ink,
                        ),
                      ),
                      Text(
                        '${student['hostel_member_id'] ?? 'Student'}',
                        style: const TextStyle(
                          color: _rose,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ],
                  ),
                ),
                FilledButton.tonalIcon(
                  onPressed: () => _openProfileEditor(session),
                  icon: const Icon(Icons.edit_outlined, size: 18),
                  label: const Text('Edit'),
                ),
              ],
            ),
            const SizedBox(height: 18),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
              decoration: BoxDecoration(
                color: Colors.white,
                borderRadius: BorderRadius.circular(18),
                border: Border.all(color: const Color(0xffe7e0ec)),
              ),
              child: Column(
                children: rows
                    .map(
                      (r) => Padding(
                        padding: const EdgeInsets.symmetric(vertical: 10),
                        child: Row(
                          children: [
                            Expanded(
                              flex: 2,
                              child: Text(
                                r.$1,
                                style: const TextStyle(
                                  fontSize: 13,
                                  color: Colors.black54,
                                ),
                              ),
                            ),
                            Expanded(
                              flex: 3,
                              child: Text(
                                r.$2,
                                textAlign: TextAlign.right,
                                style: const TextStyle(
                                  fontSize: 13.5,
                                  fontWeight: FontWeight.w600,
                                  color: _ink,
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                    )
                    .toList(),
              ),
            ),
            const SizedBox(height: 16),
            _ActionRow(
              icon: Icons.mail_outline,
              title: t('emailChange'),
              detail: '${profile['email'] ?? ''}',
              onTap: () => showDialog<void>(
                context: context,
                builder: (_) => _EmailChange(session: session),
              ),
            ),
            const SizedBox(height: 18),
            Text(t('language'),
                style: const TextStyle(fontWeight: FontWeight.w600)),
            const LanguagePicker(),
            const SizedBox(height: 14),
            const AlertControls(),
            const SizedBox(height: 8),
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton.icon(
                icon: const Icon(Icons.logout, color: _rose),
                label: Text(t('signOut'), style: const TextStyle(color: _rose)),
                onPressed: session.logout,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _CurvedFooter extends StatelessWidget {
  const _CurvedFooter({required this.selectedIndex, required this.onSelect});
  final int selectedIndex;
  final ValueChanged<int> onSelect;

  @override
  Widget build(BuildContext context) {
    final items = <(IconData, IconData, String)>[
      (Icons.home_outlined, Icons.home_rounded, t('home')),
      (Icons.exit_to_app_outlined, Icons.exit_to_app_rounded, 'Leaves'),
      (
        Icons.calendar_month_outlined,
        Icons.calendar_month_rounded,
        t('calendar')
      ),
      (Icons.person_outline, Icons.person_rounded, t('account')),
    ];

    return SafeArea(
      top: false,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
        child: Container(
          height: 52 + MediaQuery.textScalerOf(context).scale(16),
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
            mainAxisAlignment: MainAxisAlignment.spaceAround,
            children: List.generate(items.length, (i) {
              final active = i == selectedIndex;
              final item = items[i];
              return Expanded(
                child: InkWell(
                  borderRadius: BorderRadius.circular(20),
                  onTap: () => onSelect(i),
                  child: Column(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      AnimatedContainer(
                        duration: const Duration(milliseconds: 220),
                        padding: const EdgeInsets.symmetric(
                            horizontal: 14, vertical: 5),
                        decoration: BoxDecoration(
                          color: active
                              ? const Color(0xffede3f5)
                              : Colors.transparent,
                          borderRadius: BorderRadius.circular(16),
                        ),
                        child: Icon(
                          active ? item.$2 : item.$1,
                          size: 22,
                          color: active ? _plum : const Color(0xff6b6375),
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        item.$3,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          fontSize: 10.5,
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

class _QuickTile extends StatelessWidget {
  const _QuickTile({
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
  Widget build(BuildContext context) {
    return Material(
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
                  Text(
                    title,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontSize: 13.5,
                      fontWeight: FontWeight.w700,
                      color: _ink,
                    ),
                  ),
                  Text(
                    subtitle,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontSize: 11,
                      color: Colors.black54,
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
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
            style: FilledButton.styleFrom(
              backgroundColor: _rose,
              minimumSize: const Size.fromHeight(48),
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(14),
              ),
            ),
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
            leading: Icon(icon, color: _rose),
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
    if (mounted) {
      setState(() {
        busy = false;
        result = answer;
      });
    }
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
