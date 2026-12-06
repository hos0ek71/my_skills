import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:workout_mobile/features/workout/workout_draft.dart';

const day = '2026-03-02';
const routine = 'PULL B';
const draftId = 'v1:PULL B:2026-03-02';
WorkoutJson plan() => {
  'routine': routine,
  'date': day,
  'label': routine,
  'source_verified': true,
  'exercises': [
    {
      'slot_id': 'row',
      'name': '하이로우',
      'preferred_equipment_id': 'life-fitness',
      'count': 1,
      'low': 8,
      'high': 12,
      'rest': 90,
      'goal': [],
      'equipment_options': [
        for (final id in ['life-fitness', 'nautilus'])
          {
            'id': id,
            'label': id,
            'history_status': 'no_history',
            'goal': [
              {'weight': '15', 'reps': '8', 'unit': 'kg'},
            ],
          },
      ],
    },
  ],
};

WorkoutDraft fresh() => WorkoutDraft.restore(plan(), day, {
  'id': draftId,
  'revision': 0,
  'data': null,
});

void main() {
  test('기구 전환과 복원은 기구별 입력과 선택 식별자를 구분한다', () {
    final s = fresh();
    s.activeSets(0).first['weight'] = '22.5';
    s.variant(0)['done'] = true;
    final firstSelection = s.record(0)['selection_id'];
    s.choose(0, entries(s.exercises[0]['equipment_options'])[1]);
    expect(s.activeSets(0).first['weight'], '15');
    expect(s.completed, 0);
    s.activeSets(0).first['weight'] = '40';
    final restored = WorkoutDraft.restore(plan(), day, {
      'id': draftId,
      'revision': 3,
      'data': jsonDecode(jsonEncode(s.data)),
    });
    expect(restored.activeSets(0).first['weight'], '40');
    restored.choose(0, entries(restored.exercises[0]['equipment_options'])[0]);
    expect(restored.activeSets(0).first['weight'], '22.5');
    expect(restored.completed, 1);
    final payload = restored.payload();
    expect(payload['records'].single['equipment_id'], 'life-fitness');
    expect(payload['records'].single['selection_id'], isNot(firstSelection));
    expect(payload['draft'], {'id': draftId, 'revision': 3});
  });

  test('비활성 세트와 제외된 종목은 초안에만 보관한다', () {
    final s = fresh();
    s.addSet(0);
    s.activeSets(0)[0]['active'] = false;
    s.variant(0)['done'] = true;
    s.records.add({
      'name': '이전 종목',
      'done': true,
      'sets': [
        {'id': 'old', 'weight': '10', 'reps': '8', 'active': true},
      ],
    });
    final recovered = WorkoutDraft.restore(plan(), day, {
      'id': draftId,
      'revision': 2,
      'data': s.data,
    });
    expect(recovered.records.length, 2);
    expect(recovered.payload()['records'].length, 1);
    expect(recovered.payload()['records'].single['sets'].length, 1);
    recovered.addSet(0);
    expect(recovered.activeSets(0).length, 2);
  });

  test('응답 유실 후 같은 revision과 스냅샷으로 재시도한 뒤 최신 입력을 전송한다', () async {
    final draft = fresh();
    final writes = <WorkoutJson>[];
    final pending = Completer<WorkoutJson>();
    final writer = DraftWriter(draft, (args) async {
      writes.add(args);
      if (writes.length == 1) return pending.future;
      return {'id': draftId, 'revision': args['revision'] + 1};
    });
    writer.changed++;
    final failed = expectLater(writer.flush(), throwsStateError);
    draft.data['memo'] = '나중 입력';
    writer.changed++;
    pending.completeError(StateError('응답 유실'));
    await failed;
    await writer.flush();
    expect(writes.length, 3);
    expect(writes[0], writes[1]);
    expect(writes.map((r) => r['revision']), [0, 0, 1]);
    expect(writes[2]['data']['memo'], '나중 입력');
    expect(writer.saved, 2);
  });

  test('다른 날짜 및 잘못된 초안은 편집하지 않는다', () {
    expect(
      () => WorkoutDraft.restore(plan(), day, {'id': 'other', 'revision': 4}),
      throwsFormatException,
    );
    expect(
      () => WorkoutDraft.restore(plan(), day, {
        'id': draftId,
        'revision': 4,
        'data': {
          'routine': routine,
          'date': day,
          'records': [
            {'name': '하이로우', 'sets': []},
          ],
        },
      }),
      throwsFormatException,
    );
  });
}
