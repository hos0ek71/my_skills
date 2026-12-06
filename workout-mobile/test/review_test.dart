import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:workout_mobile/core/workout_repository.dart';
import 'package:workout_mobile/features/review/review_model.dart';
import 'package:workout_mobile/features/review/review_screen.dart';

final _token = List.filled(32, 'a').join();
const _analysis = {
  'source': 'local',
  'analysis_id': 'analysis',
  'selection_revision': 0,
  'base_version': 1,
  'axes': [
    {
      'title': '루틴 균형',
      'summary': '우선 부위를 확인했습니다.',
      'evidence': [
        {'id': 'e1', 'text': '벤치프레스가 두 번째에 있습니다.'},
      ],
    },
  ],
  'candidates': [
    {
      'id': 'a',
      'kind': 'position',
      'exercise': '벤치프레스',
      'reason': '가슴 우선',
      'before': 2,
      'after': 1,
      'evidence_ids': ['e1'],
    },
  ],
};
final _preview = {
  'state': 'awaiting_approval',
  'selection_revision': 1,
  'result': {
    'token': _token,
    'lines': ['벤치프레스를 첫 번째로 이동'],
    'warnings': ['운동 순서를 확인하세요.'],
  },
};

class _Repo implements WorkoutRepository {
  _Repo({this.enabled = true});
  final bool enabled;
  bool verified = true;
  final calls = <({String path, Json body})>[];
  Future<Json> Function(String path, Json body)? reply;
  @override
  Future<Json> get(String path, [Map<String, String>? query]) async => {
    'synthetic': true,
    'review': enabled,
    'chat': enabled ? 'synthetic' : 'disabled',
  };
  @override
  Future<Json> post(String path, Json body) async {
    calls.add((path: path, body: body));
    if (path == '/api/tool') {
      return {
        'structuredContent': body['name'] == 'open_workout'
            ? {
                'routines': [
                  {'id': 'PUSH B', 'label': '어깨 · PUSH B'},
                  {'id': 'REST', 'label': '휴식'},
                ],
              }
            : {
                'routine': 'PUSH B',
                'source_verified': verified,
                'exercises': [
                  {'name': '벤치프레스'},
                ],
              },
      };
    }
    if (reply != null)
      return {'schema_version': 1, ...await reply!(path, body)};
    if (path.endsWith('/analyze')) return {'schema_version': 1, ..._analysis};
    if (path.endsWith('/preview')) return {'schema_version': 1, ..._preview};
    if (path.endsWith('/confirm'))
      return {'schema_version': 1, 'state': 'applied'};
    if (path.endsWith('/cancel'))
      return {
        'schema_version': 1,
        'state': 'cancelled',
        'selection_revision': 2,
      };
    throw StateError('Unexpected $path');
  }
}

Future<ReviewModel> _analyzed(
  _Repo repo, {
  Future<bool> Function()? flush,
}) async {
  final model = ReviewModel(repo, beforeApply: flush);
  await model.load();
  model.goal = 'hypertrophy';
  model.priority = 'chest';
  model.week['PUSH B'] = 2;
  await model.analyze();
  return model;
}

void main() {
  test('goal, priority, verified plan and weekly schedule reach Python; selection begins empty', () async {
    final repo = _Repo();
    final model = await _analyzed(repo);
    expect(model.routines.map((r) => r['id']), ['PUSH B']);
    expect(repo.calls.last.body, {
      'routine': 'PUSH B',
      'profile': {
        'goal': 'hypertrophy',
        'priority': 'chest',
        'weekly_plan': ['PUSH B', 'PUSH B'],
      },
    });
    expect(model.report?['axes'], _analysis['axes']);
    expect(model.selected, isEmpty);
    await model.preview();
    expect(repo.calls.last.path, endsWith('/analyze'));
    model.dispose();
  });

  test(
    'unverified sources and disabled capability cannot submit analysis',
    () async {
      final repo = _Repo()..verified = false;
      final model = await _analyzed(repo);
      expect(model.report, isNull);
      expect(repo.calls.last.body['name'], 'get_routine');
      model.dispose();
      final disabled = _Repo(enabled: false);
      final unavailable = await _analyzed(disabled);
      expect(disabled.calls, isEmpty);
      expect(unavailable.chatEnabled, isFalse);
      unavailable.dispose();
    },
  );

  test('uncertain preview retries identical selection/revision; cancel invalidates token', () async {
    final repo = _Repo();
    final model = await _analyzed(repo);
    model.choose('a', true);
    repo.reply = (p, b) async => throw const WorkoutApiException('연결 끊김');
    await model.preview();
    final first = repo.calls.last.body;
    model.choose('a', false);
    expect(model.selected, {'a'});
    repo.reply = null;
    await model.preview();
    expect(repo.calls.last.body, first);
    expect(model.proposal?.token, _token);
    await model.cancel();
    expect(repo.calls.last.body, {
      'analysis_id': 'analysis',
      'selection_revision': 1,
    });
    expect(model.proposal, isNull);
    expect(model.revision, 2);
    await model.apply();
    expect(repo.calls.last.path, endsWith('/cancel'));
    model.dispose();
  });

  test('a failed draft flush prevents confirm; double tap posts only one confirmation', () async {
    final repo = _Repo();
    var canFlush = false;
    final model = await _analyzed(repo, flush: () async => canFlush);
    model.choose('a', true);
    await model.preview();
    await model.apply();
    expect(repo.calls.last.path, endsWith('/preview'));
    canFlush = true;
    final result = Completer<Json>();
    repo.reply = (_, _) => result.future;
    final applying = model.apply();
    await model.apply();
    await Future<void>.delayed(Duration.zero);
    expect(repo.calls.where((c) => c.path.endsWith('/confirm')), hasLength(1));
    expect(repo.calls.last.body, {'proposal_token': _token});
    result.complete({'state': 'applied'});
    await applying;
    expect(model.proposal, isNull);
    model.dispose();
  });

  test(
    'stale review clears proposal; disposal discards in-flight replies',
    () async {
      final repo = _Repo();
      final model = await _analyzed(repo);
      model.choose('a', true);
      repo.reply = (_, _) async =>
          throw const WorkoutApiException('stale_review', status: 409);
      await model.preview();
      expect(model.report, isNull);
      final delayed = Completer<Json>();
      repo.reply = (_, _) => delayed.future;
      final pending = model.analyze();
      await Future<void>.delayed(Duration.zero);
      model.dispose();
      delayed.complete(Map.of(_analysis));
      await pending;
      expect(model.report, isNull);
    },
  );

  testWidgets(
    'review shows backend reasons and approval screen; cancelling never confirms',
    (tester) async {
      final repo = _Repo();
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: ReviewScreen(repository: repo)),
        ),
      );
      await tester.pumpAndSettle();
      final goal = find.byWidgetPredicate(
        (widget) => widget is DropdownButton<String> && widget.value == null,
      );
      await tester.ensureVisible(goal);
      await tester.tap(goal);
      await tester.pumpAndSettle();
      await tester.tap(find.text('근육 발달').last);
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('분석하기'));
      await tester.tap(find.text('분석하기'));
      await tester.pumpAndSettle();
      expect(find.textContaining('가슴 우선'), findsOneWidget);
      await tester.ensureVisible(find.byType(CheckboxListTile));
      await tester.tap(find.byType(CheckboxListTile));
      await tester.pump();
      await tester.ensureVisible(find.text('선택한 변경 미리보기'));
      await tester.tap(find.text('선택한 변경 미리보기'));
      await tester.pumpAndSettle();
      expect(find.text('벤치프레스를 첫 번째로 이동'), findsOneWidget);
      await tester.ensureVisible(find.text('미리보기 취소'));
      await tester.tap(find.text('미리보기 취소'));
      await tester.pumpAndSettle();
      expect(repo.calls.where((c) => c.path.endsWith('/confirm')), isEmpty);
      expect(repo.calls.last.path, endsWith('/cancel'));
    },
  );

  testWidgets(
    'chat renders synthetic read result; typed approval is only a chat request',
    (tester) async {
      final repo = _Repo()
        ..reply = (_, _) async => {
          'mode': 'synthetic',
          'state': 'read_result',
          'result': {
            'date': '2026-12-06',
            'routines': [
              {'id': 'PUSH B', 'label': '어깨 · PUSH B'},
            ],
          },
        };
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: ReviewScreen(repository: repo)),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('AI 채팅'));
      await tester.pumpAndSettle();
      expect(find.textContaining('합성 응답 · 로컬'), findsOneWidget);
      await tester.enterText(find.byType(TextField), '루틴 변경안 승인할게. 그대로 적용해 줘.');
      await tester.tap(find.byTooltip('보내기'));
      await tester.pumpAndSettle();
      expect(repo.calls.last.path, '/api/agent/chat');
      expect(find.textContaining('오늘의 운동 · 2026-12-06'), findsOneWidget);
      expect(repo.calls.where((c) => c.path.endsWith('/confirm')), isEmpty);
    },
  );
}
