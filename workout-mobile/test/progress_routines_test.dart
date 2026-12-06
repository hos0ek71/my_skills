import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:workout_mobile/core/workout_repository.dart';
import 'package:workout_mobile/features/progress/progress_chart.dart';
import 'package:workout_mobile/features/progress/progress_screen.dart';
import 'package:workout_mobile/features/routines/routines_screen.dart';

class _Tools implements WorkoutRepository {
  _Tools(this.respond);
  final FutureOr<Json> Function(String, Json) respond;
  final calls = <Json>[];

  @override
  Future<Json> get(String path, [Map<String, String>? query]) =>
      throw UnimplementedError();

  @override
  Future<Json> post(String path, Json body) async {
    expect(path, '/api/tool');
    calls.add(body);
    return {
      'structuredContent': await respond(
        body['name'] as String,
        body['arguments'] as Json,
      ),
    };
  }
}

void main() {
  test(
    'weight series keeps units and set order and omits unmeasured sessions',
    () {
      expect(firstSetWeight('22.5 / 20 / 20 kg'), (value: 22.5, unit: 'kg'));
      expect(firstSetWeight('90 lb'), (value: 90.0, unit: 'lb'));
      expect(firstSetWeight('25'), (value: 25.0, unit: ''));
      expect(firstSetWeight('— / 20 kg'), isNull);
      expect(firstSetWeight('맨몸'), isNull);
    },
  );

  testWidgets('machine lookup stays distinct from unspecified history', (
    tester,
  ) async {
    final empty = <String, dynamic>{
      'name': '하이로우',
      'status': {'label': '기록 없음', 'detail': ''},
      'target': {'sets': 2, 'reps_min': 8, 'reps_max': 12},
      'basis': '목표 세트',
      'latest': null,
      'sessions': [],
    };
    final api = _Tools((name, args) {
      expect(name, 'get_progress');
      if (args.isNotEmpty) return {'exercise': empty};
      return {
        'groups': [
          {
            'routine': 'B',
            'label': '등',
            'exercises': ['하이로우'],
          },
        ],
        'exercises': {'하이로우': empty},
        'equipment_slots': [
          {
            'routine': 'B',
            'name': '하이로우',
            'slot_id': 'row',
            'options': [
              {'id': 'lf', 'label': '라이프', 'progress': empty},
              {'id': 'nt', 'label': '너틸러스', 'progress': empty},
            ],
          },
        ],
      };
    });
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: ProgressScreen(repository: api)),
      ),
    );
    await tester.pumpAndSettle();
    for (final entry in {'너틸러스': 'nt', '기구 미지정': 'unspecified'}.entries) {
      await tester.tap(find.text('하이로우 · ${entry.key}'));
      await tester.pumpAndSettle();
      expect(api.calls.last['arguments'], {
        'slot_id': 'row',
        'equipment_id': entry.value,
      });
      expect(find.text('기록이 없습니다.'), findsOneWidget);
      await tester.pageBack();
      await tester.pumpAndSettle();
    }
  });

  testWidgets(
    'progress refresh and detail retries recover from a fast failure',
    (tester) async {
      var overviewCalls = 0;
      var detailCalls = 0;
      final api = _Tools((name, args) {
        final empty = <String, dynamic>{
          'status': {'label': '기록 없음', 'detail': ''},
          'latest': null,
          'sessions': [],
          'basis': '목표 세트',
          'target': {'sets': 2, 'reps_min': 8, 'reps_max': 12},
        };
        if (args.isNotEmpty) {
          if (++detailCalls < 3) throw const WorkoutApiException('상세 연결 실패');
          return {'exercise': empty};
        }
        if (++overviewCalls == 2) throw const WorkoutApiException('목록 연결 실패');
        return {
          'groups': [
            {
              'routine': 'B',
              'label': '등',
              'exercises': ['로우'],
            },
          ],
          'exercises': {'로우': empty},
        };
      });
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: ProgressScreen(repository: api)),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byTooltip('새로고침'));
      await tester.pumpAndSettle();
      expect(find.textContaining('목록 연결 실패'), findsOneWidget);
      await tester.tap(find.text('다시 조회'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('로우'));
      await tester.pumpAndSettle();
      for (var i = 0; i < 2; i++) {
        expect(find.textContaining('상세 연결 실패'), findsOneWidget);
        await tester.tap(find.text('다시 조회'));
        await tester.pumpAndSettle();
      }
      expect(find.text('기록이 없습니다.'), findsOneWidget);
      expect(overviewCalls, 3);
      expect(detailCalls, 3);
    },
  );

  testWidgets(
    'historical restore sends full snapshot and requires approval after preview',
    (tester) async {
      final restore = [
        {
          'id': 'R',
          'label': '이전',
          'body': '등',
          'exercises': [],
          'restore_version': 0,
        },
      ];
      final applied = Completer<Json>();
      var didApply = false;
      final api = _Tools((name, args) {
        switch (name) {
          case 'list_routines':
            final historical = args['version'] == 0;
            return {
              'version': historical ? 0 : 2,
              'current_version': 2,
              'history': [
                {'version': 2, 'note': '수정'},
                {'version': 0, 'note': '기본'},
              ],
              'routines': [
                {'id': 'R', 'label': '등 운동', 'body': '등', 'exercises': []},
              ],
              if (historical) 'restore_routines': restore,
            };
          case 'propose_routine_change':
            expect(args['routines'], restore);
            expect(args['expected_version'], 2);
            return {
              'state': 'proposed',
              'token': 'same',
              'base_version': 2,
              'lines': ['등 운동 변경'],
              'warnings': ['이력 확인'],
            };
          case 'apply_routine_change':
            expect(args, {'token': 'same'});
            return applied.future;
          default:
            fail('Unexpected call $name');
        }
      });
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: RoutinesScreen(
              repository: api,
              beforeApply: () async => true,
              onApplied: () => didApply = true,
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byType(DropdownButton<int>));
      await tester.pumpAndSettle();
      await tester.tap(find.text('버전 0 · 기본').last);
      await tester.pumpAndSettle();
      await tester.tap(find.text('이 버전 복원 미리보기'));
      await tester.pumpAndSettle();
      expect(find.text('주의 · 이력 확인'), findsOneWidget);
      await tester.tap(find.text('미리보기 취소'));
      await tester.pumpAndSettle();
      expect(
        api.calls.where((c) => c['name'] == 'apply_routine_change'),
        isEmpty,
      );
      await tester.tap(find.text('이 버전 복원 미리보기'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('승인하고 적용'));
      await tester.pump();
      await tester.tap(find.text('승인하고 적용'));
      expect(
        api.calls.where((c) => c['name'] == 'apply_routine_change'),
        hasLength(1),
      );
      applied.complete({
        'state': 'applied',
        'version': 3,
        'message': '복원했습니다.',
      });
      await tester.pumpAndSettle();
      expect(didApply, isTrue);
      expect(find.text('복원했습니다.'), findsOneWidget);
    },
  );

  testWidgets(
    'editing one routine retains other routines and equipment identities',
    (tester) async {
      final equipment = {
        'name': '하이로우',
        'sets': 3,
        'reps_min': 8,
        'reps_max': 12,
        'rest_seconds': 90,
        'slot_id': 'row',
        'legacy_name': '하이로우',
        'default_equipment_id': 'lf',
        'equipment_options': [
          {'id': 'lf', 'label': '라이프'},
        ],
      };
      final first = {
        'id': 'A',
        'label': '가슴 운동',
        'body': '가슴',
        'note': '',
        'exercises': [],
      };
      final second = {
        'id': 'B',
        'label': '등 운동',
        'body': '등',
        'note': '',
        'exercises': [equipment],
      };
      final api = _Tools((name, args) {
        if (name == 'list_routines') {
          return {
            'version': 2,
            'current_version': 2,
            'routines': [first, second],
            'history': [
              {'version': 2, 'note': '루틴 변경'},
            ],
          };
        }
        expect(name, 'propose_routine_change');
        expect(args['expected_version'], 2);
        expect(args['routines'], [
          {...first, 'label': '월요일 가슴'},
          second,
        ]);
        return {
          'state': 'proposed',
          'token': 'abc',
          'base_version': 2,
          'lines': ['가슴 운동 → 월요일 가슴'],
          'warnings': [],
        };
      });
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: RoutinesScreen(repository: api)),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('루틴 편집'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('가슴 운동'));
      await tester.pumpAndSettle();
      final label = find.widgetWithText(TextFormField, '표시 이름').first;
      await tester.enterText(label, '월요일 가슴');
      FocusManager.instance.primaryFocus?.unfocus();
      await tester.pumpAndSettle();
      final preview = find.widgetWithText(FilledButton, '변경 미리보기');
      await tester.scrollUntilVisible(
        preview.hitTestable(),
        220,
        scrollable: find.byType(Scrollable).first,
      );
      await tester.pumpAndSettle();
      await tester.tap(preview.hitTestable());
      await tester.pumpAndSettle();
      expect(find.text('• 가슴 운동 → 월요일 가슴'), findsOneWidget);
      expect(api.calls.map((c) => c['name']), [
        'list_routines',
        'propose_routine_change',
      ]);
    },
  );

  testWidgets(
    'server revision conflict is shown and never treated as an applied change',
    (tester) async {
      final api = _Tools((name, args) {
        if (name == 'list_routines') {
          return {
            'version': 1,
            'current_version': 1,
            'routines': [
              {
                'id': 'A',
                'label': '등 운동',
                'body': '등',
                'note': '',
                'exercises': [],
              },
            ],
            'history': [
              {'version': 1, 'note': ''},
            ],
          };
        }
        expect(name, 'propose_routine_change');
        expect(args['expected_version'], 1);
        throw const WorkoutApiException('루틴 버전 충돌', status: 409);
      });
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: RoutinesScreen(repository: api)),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('루틴 편집'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('변경 미리보기'));
      await tester.pumpAndSettle();
      expect(find.textContaining('루틴 버전 충돌'), findsOneWidget);
      expect(find.text('승인하고 적용'), findsNothing);
    },
  );
}
