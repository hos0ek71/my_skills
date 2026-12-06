import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:workout_mobile/core/workout_repository.dart';
import 'package:workout_mobile/features/workout/workout_screen.dart';

import 'workout_draft_test.dart' show day, draftId, plan, routine;

class _WorkoutFixture implements WorkoutRepository {
  final calls = <String>[];
  Json? stored;
  int revision = 0;
  bool rejectDraft = false;
  bool loseCommitReply = false;
  bool committed = false;

  @override
  Future<Json> get(String path, [Map<String, String>? query]) =>
      throw UnimplementedError();

  @override
  Future<Json> post(String path, Json body) async {
    expect(path, '/api/tool');
    final String name = body['name'];
    final Json args = body['arguments'];
    calls.add(name);
    final Json result;
    switch (name) {
      case 'open_workout':
        result = {
          'date': day,
          'routines': [
            {
              'id': routine,
              'label': '등 운동',
              'last_workout_status': 'recorded',
              'days_since_last_workout': 1,
              'last_workout_date': '2026-03-01',
            },
          ],
        };
      case 'get_routine':
        result = plan();
      case 'get_draft':
        result = {'id': draftId, 'data': stored, 'revision': revision};
      case 'save_draft':
        if (rejectDraft)
          throw const WorkoutApiException('다른 화면에서 임시 기록 수정됨. 덮어쓰기 차단');
        expect(args['revision'], revision);
        stored = args['data'];
        result = {'id': draftId, 'revision': ++revision};
      case 'prepare_save':
        result = {
          'state': committed ? 'duplicate' : 'prepared',
          if (!committed) 'token': 'preview-1',
          'preview': {
            'date': day,
            'memo': '',
            'records': [
              {
                'name': '하이로우',
                'reps': [8],
                'unit': 'kg',
                'weights': ['15'],
              },
            ],
          },
        };
      case 'commit_save':
        expect(args['token'], 'preview-1');
        if (loseCommitReply) {
          loseCommitReply = false;
          throw const WorkoutApiException('응답 시간이 초과되었습니다.');
        }
        committed = true;
        result = {'state': 'verified'};
      default:
        throw StateError(name);
    }
    return {'structuredContent': result};
  }
}

Future<void> _open(WidgetTester tester, _WorkoutFixture repo) async {
  await tester.pumpWidget(
    MaterialApp(
      home: Scaffold(body: WorkoutScreen(repository: repo)),
    ),
  );
  await tester.pumpAndSettle();
  expect(find.text('어제 · 2026-03-01'), findsOneWidget);
  await tester.tap(find.text('등 운동'));
  await tester.pumpAndSettle();
}

Future<void> _tap(WidgetTester tester, String label) async {
  final target = find.text(label);
  await tester.scrollUntilVisible(
    target,
    120,
    scrollable: find.byType(Scrollable).first,
  );
  await tester.ensureVisible(target);
  await tester.tap(target);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('작은 화면에서 완료·미리보기·사용자 확인 및 중복 결과', (tester) async {
    tester.view.physicalSize = const Size(320, 568);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final repo = _WorkoutFixture()..loseCommitReply = true;
    await _open(tester, repo);
    await tester.tap(find.byType(Checkbox));
    await tester.pump(const Duration(milliseconds: 500));
    await _tap(tester, '저장 검증 및 미리보기');
    expect(repo.calls, contains('prepare_save'));
    expect(repo.calls, isNot(contains('commit_save')));
    await _tap(tester, '확인 · 운동 기록 저장');
    expect(repo.committed, isFalse);
    await _tap(tester, '확인 · 운동 기록 저장');
    expect(repo.committed, isTrue);
    await _tap(tester, '저장 검증 및 미리보기');
    expect(find.text('확인 · 운동 기록 저장'), findsNothing);
    await tester.scrollUntilVisible(
      find.text('이미 저장된 기록이에요.'),
      120,
      scrollable: find.byType(Scrollable).first,
    );
    expect(tester.takeException(), isNull);
  });

  testWidgets('기구 전환과 연속 입력 이후 날짜별 임시 기록을 다시 연다', (tester) async {
    final repo = _WorkoutFixture();
    await _open(tester, repo);
    final card = find.byKey(const ValueKey('slot:row'));
    final fields = find.descendant(
      of: card,
      matching: find.byType(TextFormField),
    );
    await tester.ensureVisible(fields.first);
    await tester.enterText(fields.first, '2');
    await tester.enterText(fields.first, '27.5');
    await tester.enterText(fields.at(1), '11');
    final picker = find
        .descendant(of: card, matching: find.byType(DropdownButton<String>))
        .first;
    FocusManager.instance.primaryFocus?.unfocus();
    await tester.pumpAndSettle();
    await Scrollable.ensureVisible(tester.element(picker), alignment: 0.5);
    await tester.pumpAndSettle();
    expect(picker.hitTestable(), findsOneWidget);
    await tester.tap(picker);
    await tester.pumpAndSettle();
    await tester.tap(find.text('nautilus').last);
    await tester.pumpAndSettle();
    expect(tester.widget<TextFormField>(fields.first).initialValue, '15');
    await tester.ensureVisible(fields.first);
    await tester.enterText(fields.first, '35');
    final state = tester.state<WorkoutScreenState>(find.byType(WorkoutScreen));
    expect(await state.flushBeforeLeave(), isTrue);
    await tester.pump();
    final variants = repo.stored!['records'].single['equipment_drafts'];
    expect(variants['life-fitness']['sets'].single['weight'], '27.5');
    expect(variants['life-fitness']['sets'].single['reps'], '11');
    expect(variants['nautilus']['sets'].single['weight'], '35');
    await state.refreshAfterRoutineChange();
    await tester.pumpAndSettle();
    expect(tester.widget<TextFormField>(fields.first).initialValue, '35');
    expect(tester.takeException(), isNull);
  });

  testWidgets('충돌 시 화면 이동을 차단하고 편집 내용을 유지한다', (tester) async {
    final repo = _WorkoutFixture()..rejectDraft = true;
    await _open(tester, repo);
    await tester.tap(find.byType(Checkbox));
    await tester.pump(const Duration(milliseconds: 500));
    final state = tester.state<WorkoutScreenState>(find.byType(WorkoutScreen));
    expect(await state.flushBeforeLeave(), isFalse);
    expect(find.text('운동 진행률   1/1 완료'), findsOneWidget);
    expect(repo.stored, isNull);
    repo.rejectDraft = false;
    expect(await state.flushBeforeLeave(), isTrue);
    await tester.pump();
    expect(repo.revision, 1);
    expect(
      repo.stored!['records'].single['selected_equipment_id'],
      'life-fitness',
    );
  });
}
