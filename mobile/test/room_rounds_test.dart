import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import '../lib/api.dart';
import '../lib/screens/room_rounds.dart';

class RoundApi extends Api {
  bool saved = false;
  @override
  Future<dynamic> get(String path) async {
    if (path == '/attendance/rounds')
      return [
        {'id': 'c', 'hostel': 'Hostel', 'block': 'River'}
      ];
    return {
      'live': true,
      'block': 'River',
      'finalized': false,
      'other': 0,
      'totals': {
        'pending': saved ? 0 : 1,
        'present': 1,
        'absent': saved ? 1 : 0
      },
      'rooms': [
        {
          'id': 'r',
          'number': '101',
          'floor': 'Ground',
          'capacity': 4,
          'beds': [
            {
              'bed': 1,
              'student_id': 's',
              'name': 'First',
              'roll_number': '001',
              'status': saved ? 'absent' : 'pending',
              'revision': saved ? 1 : 0
            },
            {
              'bed': 2,
              'student_id': 'b',
              'name': 'Second',
              'roll_number': '002',
              'status': 'present',
              'revision': 1,
              'source': 'App + ID'
            }
          ]
        }
      ]
    };
  }

  @override
  Future<dynamic> post(String path, [Map<String, dynamic>? body]) async {
    expect(path, '/attendance/c/manual');
    expect(body?['targets'], [
      {'student_id': 's', 'revision': 0}
    ]);
    expect(body?['status'], 'absent');
    saved = true;
  }
}

void main() {
  testWidgets(
      'Round on a narrow phone preserves the other bed and waits for confirmation',
      (tester) async {
    tester.view.physicalSize = const Size(340, 740);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final api = RoundApi();
    await tester.pumpWidget(
        MaterialApp(home: Scaffold(body: RoomRounds(api: api, write: true))));
    await tester.pumpAndSettle();
    Future<void> tap(String text) async {
      await tester.tap(find.text(text));
      await tester.pumpAndSettle();
    }

    await tap('River');
    await tap('Room 101');
    expect(find.text('App + ID'), findsOneWidget);
    expect(find.text('No roster entry'), findsNWidgets(2));
    await tap('First');
    await tap('Mark absent');
    expect(api.saved, isFalse);
    await tap('Confirm');
    expect(find.text('absent'), findsOneWidget);
    expect(find.text('App + ID'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });
}
