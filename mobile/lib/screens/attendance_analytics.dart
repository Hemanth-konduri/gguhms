import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:intl/intl.dart';

import '../api.dart';

const _plum = Color(0xff41245c);
const _presentColor = Color(0xff147a4d);
const _lateColor = Color(0xffc97a00);
const _absentColor = Color(0xffb51f43);
const _leaveColor = Color(0xff2563a8);

/// Live monthly attendance analytics card with circular ring gauge and bar chart.
class AttendanceAnalyticsCard extends StatefulWidget {
  const AttendanceAnalyticsCard({
    super.key,
    required this.api,
    required this.onOpenCalendar,
  });

  final Api api;
  final VoidCallback onOpenCalendar;

  @override
  State<AttendanceAnalyticsCard> createState() =>
      _AttendanceAnalyticsCardState();
}

class _AttendanceAnalyticsCardState extends State<AttendanceAnalyticsCard> {
  Map<String, dynamic>? _totals;
  bool _loading = true;
  bool _failed = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final ist =
        DateTime.now().toUtc().add(const Duration(hours: 5, minutes: 30));
    try {
      final res = await widget.api.get(
        '/student-calendar?year=${ist.year}&month=${ist.month}',
      );
      if (!mounted) return;
      setState(() {
        _totals = Map<String, dynamic>.from(res['totals'] ?? const {});
        _loading = false;
      });
    } catch (_) {
      if (mounted) {
        setState(() {
          _failed = true;
          _loading = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final ist =
        DateTime.now().toUtc().add(const Duration(hours: 5, minutes: 30));
    final monthLabel = DateFormat('MMMM yyyy').format(ist);

    final present = (_totals?['present'] as num?)?.toInt() ?? 0;
    final late = (_totals?['late'] as num?)?.toInt() ?? 0;
    final absent = (_totals?['absent'] as num?)?.toInt() ?? 0;
    final leave = (_totals?['leave'] as num?)?.toInt() ?? 0;
    final pending = (_totals?['pending'] as num?)?.toInt() ?? 0;
    final counted = present + late + absent;
    final pct = counted > 0 ? ((present + late) / counted * 100) : 0.0;

    final ringColor = counted == 0
        ? const Color(0xffb7abc2)
        : pct >= 75
            ? _presentColor
            : pct >= 60
                ? _lateColor
                : _absentColor;

    final maxVal = [present, late, absent, leave, 1].reduce(math.max);

    return Container(
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(20),
        border: Border.all(color: const Color(0xffe7e0ec)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Wrap(
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    'Attendance Analysis',
                    style: TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.w700,
                      color: Color(0xff28232d),
                    ),
                  ),
                  Text(
                    monthLabel,
                    style: const TextStyle(fontSize: 12, color: Colors.black54),
                  ),
                ],
              ),
              TextButton(
                onPressed: widget.onOpenCalendar,
                child: const Text('Calendar ›'),
              ),
            ],
          ),
          const SizedBox(height: 14),
          if (_loading)
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 24),
              child: Center(child: CircularProgressIndicator(strokeWidth: 2.5)),
            )
          else if (_failed)
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 12),
              child: Text(
                'Unable to load attendance analytics right now.',
                style: TextStyle(color: Colors.black54, fontSize: 13),
              ),
            )
          else ...[
            Wrap(
              alignment: WrapAlignment.center,
              runSpacing: 12,
              spacing: 18,
              children: [
                SizedBox(
                  width: 112,
                  height: 112,
                  child: CustomPaint(
                    painter: _RingGaugePainter(
                      fraction: counted == 0 ? 0 : (pct / 100).clamp(0.0, 1.0),
                      color: ringColor,
                    ),
                    child: Center(
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Text(
                            counted == 0 ? '—' : '${pct.toStringAsFixed(0)}%',
                            style: TextStyle(
                              fontSize: 22,
                              fontWeight: FontWeight.w800,
                              color: ringColor,
                            ),
                          ),
                          const Text(
                            'Attendance',
                            style:
                                TextStyle(fontSize: 10, color: Colors.black54),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
                SizedBox(
                  width: 264,
                  child: SizedBox(
                    height: 88 + MediaQuery.textScalerOf(context).scale(28),
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.end,
                      mainAxisAlignment: MainAxisAlignment.spaceAround,
                      children: [
                        _Bar(
                            label: 'Present',
                            value: present,
                            max: maxVal,
                            color: _presentColor),
                        _Bar(
                            label: 'Late',
                            value: late,
                            max: maxVal,
                            color: _lateColor),
                        _Bar(
                            label: 'Absent',
                            value: absent,
                            max: maxVal,
                            color: _absentColor),
                        _Bar(
                            label: 'Leave',
                            value: leave,
                            max: maxVal,
                            color: _leaveColor),
                      ],
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 14),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                _StatChip('Present', present, _presentColor),
                _StatChip('Late', late, _lateColor),
                _StatChip('Absent', absent, _absentColor),
                _StatChip('Leave', leave, _leaveColor),
                if (pending > 0) _StatChip('Pending', pending, _plum),
              ],
            ),
          ],
        ],
      ),
    );
  }
}

class _RingGaugePainter extends CustomPainter {
  _RingGaugePainter({required this.fraction, required this.color});
  final double fraction;
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final center = size.center(Offset.zero);
    final radius = (size.shortestSide - 12) / 2;
    const stroke = 11.0;

    final trackPaint = Paint()
      ..color = const Color(0xffefe9f3)
      ..style = PaintingStyle.stroke
      ..strokeWidth = stroke
      ..strokeCap = StrokeCap.round;

    final activePaint = Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = stroke
      ..strokeCap = StrokeCap.round;

    canvas.drawCircle(center, radius, trackPaint);
    if (fraction > 0) {
      canvas.drawArc(
        Rect.fromCircle(center: center, radius: radius),
        -math.pi / 2,
        2 * math.pi * fraction,
        false,
        activePaint,
      );
    }
  }

  @override
  bool shouldRepaint(covariant _RingGaugePainter old) =>
      old.fraction != fraction || old.color != color;
}

class _Bar extends StatelessWidget {
  const _Bar({
    required this.label,
    required this.value,
    required this.max,
    required this.color,
  });

  final String label;
  final int value;
  final int max;
  final Color color;

  @override
  Widget build(BuildContext context) {
    final h = (value / max).clamp(0.06, 1.0) * 72;
    return Expanded(
        child: Column(
      mainAxisAlignment: MainAxisAlignment.end,
      children: [
        Text(
          '$value',
          style: TextStyle(
            fontSize: 11,
            fontWeight: FontWeight.w700,
            color: color,
          ),
        ),
        const SizedBox(height: 4),
        AnimatedContainer(
          duration: const Duration(milliseconds: 350),
          width: 24,
          height: value == 0 ? 6 : h,
          decoration: BoxDecoration(
            color: value == 0 ? const Color(0xffe8e2ec) : color,
            borderRadius: BorderRadius.circular(7),
          ),
        ),
        const SizedBox(height: 5),
        FittedBox(
            fit: BoxFit.scaleDown,
            child: Text(
              label,
              style: const TextStyle(fontSize: 10, color: Colors.black54),
            )),
      ],
    ));
  }
}

class _StatChip extends StatelessWidget {
  const _StatChip(this.label, this.count, this.color);
  final String label;
  final int count;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.1),
        borderRadius: BorderRadius.circular(20),
      ),
      child: Text(
        '$label: $count',
        style: TextStyle(
          fontSize: 11.5,
          fontWeight: FontWeight.w600,
          color: color,
        ),
      ),
    );
  }
}
