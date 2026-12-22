import 'package:flutter/material.dart';
import 'package:intl/intl.dart';
import '../api.dart';
import '../strings.dart';

typedef Entry = Map<String, dynamic>;
const tones = {
  'present': Color(0xff11633e),
  'absent': Color(0xffa11c39),
  'leave': Color(0xff204f91),
  'pending': Color(0xff535065),
  'late': Color(0xff895100)
};
const symbols = {
  'present': Icons.check_circle,
  'absent': Icons.cancel,
  'leave': Icons.event_available,
  'pending': Icons.schedule,
  'late': Icons.watch_later
};
DateTime indiaNow() =>
    DateTime.now().toUtc().add(const Duration(hours: 5, minutes: 30));

class AttendanceCalendar extends StatefulWidget {
  const AttendanceCalendar(this.api, {super.key});
  final Api api;
  @override
  State<AttendanceCalendar> createState() => _CalendarState();
}

class _CalendarState extends State<AttendanceCalendar> {
  late DateTime month;
  int? selected;
  int version = 0;
  Entry? data;
  bool failed = false;
  @override
  void initState() {
    super.initState();
    final date = indiaNow();
    month = DateTime.utc(date.year, date.month);
    load();
  }

  Future<void> load() async {
    final generation = ++version;
    setState(() {
      data = null;
      failed = false;
    });
    try {
      final response = await widget.api
          .get('/student-calendar?year=${month.year}&month=${month.month}');
      if (mounted && generation == version) setState(() => data = response);
    } catch (_) {
      if (mounted && generation == version) setState(() => failed = true);
    }
  }

  void move(int n) {
    selected = null;
    month = DateTime.utc(month.year, month.month + n);
    load();
  }

  Future<void> appeal(Entry item) async {
    String text = '';
    final accepted = await showDialog<bool>(
        context: context,
        builder: (ctx) => StatefulBuilder(
            builder: (context, update) => AlertDialog(
                    scrollable: true,
                    title: Text(t('correction')),
                    content: Column(mainAxisSize: MainAxisSize.min, children: [
                      Text(
                          '${item["start"].substring(0, 16).replaceAll("T", " ")} IST · ${t(item["status"])}'),
                      TextField(
                          maxLines: 3,
                          maxLength: 300,
                          decoration: InputDecoration(labelText: t('explain')),
                          onChanged: (s) => update(() => text = s.trim()))
                    ]),
                    actions: [
                      TextButton(
                          onPressed: () => Navigator.pop(ctx),
                          child: Text(t('cancel'))),
                      FilledButton(
                          onPressed: text.isEmpty
                              ? null
                              : () => Navigator.pop(ctx, true),
                          child: Text(t('submit')))
                    ])));
    if (!mounted || accepted != true) return;
    try {
      await widget.api.post('/student-calendar/requests/${item["id"]}',
          {'revision': item['revision'], 'reason': text});
    } catch (_) {
      if (mounted)
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(t('requestFailed'))));
    }
    if (mounted) await load();
  }

  @override
  Widget build(BuildContext context) {
    final today = indiaNow();
    final first = month.weekday % 7;
    final days = DateTime.utc(month.year, month.month + 1, 0).day;
    final entries = (data?['items'] as List? ?? []).cast<Entry>();
    final totals = data?['totals'];
    final dateFormat = DateFormat.yMMMM(language.value);
    final heading = Theme.of(context)
        .textTheme
        .titleLarge
        ?.copyWith(fontWeight: FontWeight.bold);
    final daily = <int, List<Entry>>{};
    for (final e in entries) {
      final n = int.parse(e['start'].substring(8, 10));
      (daily[n] ??= []).add(e);
    }
    final list = selected == null ? entries : daily[selected] ?? <Entry>[];
    return RefreshIndicator(
        onRefresh: load,
        child: ListView(
            key: ValueKey(month),
            padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
            physics: const AlwaysScrollableScrollPhysics(),
            children: [
              Row(children: [
                IconButton(
                    tooltip: t('prev'),
                    onPressed: month.year == 2000 && month.month == 1
                        ? null
                        : () => move(-1),
                    icon: const Icon(Icons.chevron_left)),
                Expanded(
                    child: Text(dateFormat.format(month),
                        textAlign: TextAlign.center, style: heading)),
                IconButton(
                    tooltip: t('next'),
                    onPressed:
                        month.isBefore(DateTime.utc(today.year, today.month))
                            ? () => move(1)
                            : null,
                    icon: const Icon(Icons.chevron_right))
              ]),
              if (failed) ...[
                Text(t('failed')),
                TextButton(onPressed: load, child: Text(t('retry')))
              ] else if (data == null)
                const LinearProgressIndicator()
              else ...[
                const SizedBox(height: 10),
                Container(
                    padding: const EdgeInsets.all(18),
                    decoration: BoxDecoration(
                        color: const Color(0xff392d66),
                        borderRadius: BorderRadius.circular(18)),
                    child: DefaultTextStyle(
                        style:
                            const TextStyle(color: Colors.white, height: 1.4),
                        child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(t('summary')),
                              Text(
                                  totals['rate'] == null
                                      ? '—'
                                      : '${totals["rate"]}%',
                                  style: const TextStyle(
                                      fontWeight: FontWeight.bold,
                                      fontSize: 34)),
                              Wrap(spacing: 16, runSpacing: 6, children: [
                                for (final status in [
                                  'present',
                                  'late',
                                  'absent',
                                  'leave'
                                ])
                                  Text('${totals[status]} ${t(status)}')
                              ]),
                              const SizedBox(height: 10),
                              Text(t('basis'),
                                  style: const TextStyle(
                                      color: Color(0xffe7e1f6), fontSize: 12))
                            ]))),
                const SizedBox(height: 16),
                Material(
                    color: Colors.white,
                    borderRadius: BorderRadius.circular(16),
                    child: Padding(
                        padding: const EdgeInsets.symmetric(vertical: 12),
                        child: Table(children: [
                          TableRow(children: [
                            for (final label
                                in MaterialLocalizations.of(context)
                                    .narrowWeekdays)
                              Center(child: Text(label))
                          ]),
                          for (int w = 0; w * 7 < days + first; w++)
                            TableRow(children: [
                              for (int i = 0; i < 7; i++)
                                day(w * 7 + i - first + 1, days, daily)
                            ])
                        ]))),
                Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      TextButton(
                          onPressed: () => setState(() => selected = null),
                          child: Text(t('all'))),
                      IconButton(
                          onPressed: load,
                          icon: const Icon(Icons.refresh),
                          tooltip: t('refresh'))
                    ]),
                if (list.isEmpty) Text(t(selected == null ? 'none' : 'noDay')),
                ...list.map((e) => Card(
                    color: Colors.white,
                    elevation: 0,
                    margin: const EdgeInsets.only(bottom: 10),
                    child: Padding(
                        padding: const EdgeInsets.all(14),
                        child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              Row(children: [
                                Icon(symbols[e['status']],
                                    color: tones[e['status']]),
                                const SizedBox(width: 8),
                                Expanded(
                                    child: Text(t(e['status']),
                                        style: TextStyle(
                                            fontWeight: FontWeight.bold,
                                            color: tones[e['status']]))),
                                Flexible(
                                    child: Text(t(e['finalized']
                                        ? 'final'
                                        : 'provisional')))
                              ]),
                              const SizedBox(height: 8),
                              Text(
                                  '${e["start"].substring(0, 16).replaceAll("T", " ")} IST'),
                              if (e['review'] != null)
                                Text('${t("review")} · ${t(e["review"])}'),
                              if (e['can_request'])
                                Align(
                                    alignment: Alignment.centerLeft,
                                    child: TextButton(
                                        onPressed: () => appeal(e),
                                        child: Text(t('correction'))))
                            ]))))
              ]
            ]));
  }

  Widget day(int n, int days, Map<int, List<Entry>> daily) {
    if (n < 1 || n > days) return const SizedBox();
    final records = daily[n] ?? [];
    final active = n == selected;
    return Semantics(
        button: true,
        selected: active,
        label: '$n ${records.map((e) => t(e["status"])).join(", ")}',
        child: InkWell(
            onTap: () => setState(() => selected = active ? null : n),
            child: Container(
                constraints: const BoxConstraints(minHeight: 50),
                decoration: BoxDecoration(
                    color: active ? const Color(0xffefe6fa) : null,
                    borderRadius: BorderRadius.circular(12)),
                child: Column(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      Text('$n',
                          style: TextStyle(
                              fontWeight: records.isEmpty
                                  ? FontWeight.normal
                                  : FontWeight.bold)),
                      Wrap(children: [
                        for (final e in records.take(2))
                          Icon(symbols[e['status']],
                              color: tones[e['status']], size: 14)
                      ])
                    ]))));
  }
}
