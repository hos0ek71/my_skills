import 'dart:convert';
import 'dart:math';

typedef WorkoutJson = Map<String, dynamic>;

List<WorkoutJson> entries(dynamic value) => (value as List).cast<WorkoutJson>();

String exerciseKey(WorkoutJson e) =>
    e['slot_id'] == null ? 'name:${e['name']}' : 'slot:${e['slot_id']}';

final _random = Random.secure();
String _newId() => List.generate(
  16,
  (_) => _random.nextInt(256).toRadixString(16).padLeft(2, '0'),
).join();

bool bodyweightExercise(String name) => name == '풀업' || name == '딥스';

WorkoutJson _newVariant(WorkoutJson exercise, List<WorkoutJson> goals) => {
  'name': exercise['name'],
  'done': false,
  'sets': [
    for (final goal in goals)
      {
        ...goal,
        'id': _newId(),
        'active': true,
        'bodyweight':
            goal['bodyweight'] ?? bodyweightExercise(exercise['name']),
      },
  ],
};

class WorkoutDraft {
  WorkoutDraft._(this.plan, this.data, this.revision);

  factory WorkoutDraft.restore(
    WorkoutJson plan,
    String date,
    WorkoutJson response,
  ) {
    final id = 'v1:${plan['routine']}:$date';
    if (response['id'] != id || response['revision'] is! int) {
      throw const FormatException('요청한 운동일의 임시 기록을 확인할 수 없습니다.');
    }
    final WorkoutJson data =
        response['data'] ??
        {'routine': plan['routine'], 'date': date, 'memo': '', 'records': []};
    if (data['date'] != date || data['routine'] != plan['routine']) {
      throw const FormatException('임시 기록의 날짜 또는 루틴이 일치하지 않습니다.');
    }
    final old = <String, WorkoutJson>{};
    for (final record in entries(data['records'])) {
      _validateRecord(record);
      final key = exerciseKey(record);
      if (old.containsKey(key)) {
        throw const FormatException('임시 기록에 중복된 운동이 있습니다.');
      }
      old[key] = record;
    }
    final result = WorkoutDraft._(plan, {...data}, response['revision']);
    final merged = <WorkoutJson>[];
    final ordinaryNames = result.exercises
        .where((e) => e['slot_id'] == null)
        .map((e) => e['name'])
        .toSet();
    for (final exercise in result.exercises) {
      final key = exerciseKey(exercise);
      final previous = old.remove(key);
      if (exercise['slot_id'] == null) {
        merged.add(
          previous ?? _newVariant(exercise, entries(exercise['goal'])),
        );
        continue;
      }
      final record =
          previous ??
          {
            'name': exercise['name'],
            'slot_id': exercise['slot_id'],
            'equipment_drafts': <String, dynamic>{},
          };
      record['name'] = exercise['name'];
      final legacyName = exercise['legacy_name'];
      if (previous == null && !ordinaryNames.contains(legacyName)) {
        final legacy = old.remove('name:$legacyName');
        if (legacy != null) record['unassigned'] = legacy;
      }
      final options = entries(exercise['equipment_options']);
      if (options.isEmpty) {
        record['selected_equipment_id'] = null;
        record['ordinary'] ??= _newVariant(exercise, entries(exercise['goal']));
      } else {
        final selected = options
            .where((o) => o['id'] == record['selected_equipment_id'])
            .firstOrNull;
        final preferred = options
            .where((o) => o['id'] == exercise['preferred_equipment_id'])
            .firstOrNull;
        result._choose(
          exercise,
          record,
          selected ?? preferred ?? options.first,
        );
      }
      merged.add(record);
    }
    // Preserve drafts belonging to removed exercises and inactive equipment.
    result.data['records'] = [...merged, ...old.values];
    return result;
  }

  static void _validateRecord(WorkoutJson row) {
    bool validEntry(dynamic entry) =>
        entry is WorkoutJson &&
        entry['done'] is bool &&
        entry['sets'] is List &&
        entries(entry['sets']).every(
          (s) =>
              s['id'] is String &&
              s['active'] is bool &&
              [null, '', 'kg', 'lb'].contains(s['unit']),
        ) &&
        entries(entry['sets']).any((s) => s['active'] == true);
    final variants = row['equipment_drafts'];
    final valid =
        row['name'] is String &&
        (row['slot_id'] == null
            ? validEntry(row)
            : variants is WorkoutJson &&
                  variants.values.every(validEntry) &&
                  [
                    row['ordinary'],
                    row['unassigned'],
                  ].every((v) => v == null || validEntry(v)));
    if (!valid)
      throw const FormatException('임시 기록 형식을 확인할 수 없습니다. 기존 기록을 보존했습니다.');
  }

  final WorkoutJson plan;
  final WorkoutJson data;
  int revision;

  String get id => 'v1:${data['routine']}:${data['date']}';
  List<WorkoutJson> get exercises => entries(plan['exercises']);
  List<WorkoutJson> get records => entries(data['records']);
  WorkoutJson record(int index) => records[index];
  WorkoutJson? option(int i) =>
      entries(exercises[i]['equipment_options'] ?? [])
          .where((o) => o['id'] == record(i)['selected_equipment_id'])
          .firstOrNull;

  WorkoutJson variant(int i) {
    final row = record(i);
    if (row['slot_id'] == null) return row;
    final id = row['selected_equipment_id'];
    return id == null ? row['ordinary'] : row['equipment_drafts'][id];
  }

  void _choose(WorkoutJson exercise, WorkoutJson record, WorkoutJson option) {
    final id = option['id'];
    if (record['selected_equipment_id'] != id ||
        record['selection_id'] == null) {
      record['selection_id'] = _newId();
    }
    record['selected_equipment_id'] = id;
    record['equipment_drafts'][id] ??= {
      ..._newVariant(exercise, entries(option['goal'])),
      'label_at_edit': option['label'],
    };
  }

  void choose(int i, WorkoutJson option) =>
      _choose(exercises[i], record(i), option);

  List<WorkoutJson> activeSets(int i) =>
      entries(variant(i)['sets']).where((s) => s['active'] == true).toList();

  void addSet(int i) {
    final sets = entries(variant(i)['sets']);
    final hidden = sets.where((s) => s['active'] != true).firstOrNull;
    if (hidden != null) {
      hidden['active'] = true;
    } else {
      sets.add({...sets.last, 'id': _newId(), 'active': true, 'reps': ''});
    }
  }

  int get completed => List.generate(
    exercises.length,
    variant,
  ).where((v) => v['done'] == true).length;

  WorkoutJson payload() {
    final selected = <WorkoutJson>[];
    for (var i = 0; i < exercises.length; i++) {
      if (variant(i)['done'] != true) continue;
      final equipment = option(i);
      selected.add({
        'name': exercises[i]['name'],
        if (equipment != null) ...{
          'slot_id': record(i)['slot_id'],
          'equipment_id': equipment['id'],
          'selection_id': record(i)['selection_id'],
        },
        'sets': [
          for (final s in activeSets(i))
            {
              for (final k in ['weight', 'reps', 'unit', 'bodyweight']) k: s[k],
            },
        ],
      });
    }
    return {
      'routine': data['routine'],
      'date': data['date'],
      'memo': data['memo'],
      'records': selected,
      if (selected.any((r) => r.containsKey('equipment_id')))
        'draft': {'id': id, 'revision': revision},
    };
  }

  String get structure => jsonEncode([
    for (final exercise in exercises)
      [
        exerciseKey(exercise),
        exercise['name'],
        exercise['display_name'],
        for (final o in entries(exercise['equipment_options'] ?? []))
          [o['id'], o['label']],
      ],
  ]);
}

/// Serializes revisions and retries an unacknowledged snapshot before newer edits.
class DraftWriter {
  DraftWriter(this.draft, this.save);
  final WorkoutDraft draft;
  final Future<WorkoutJson> Function(WorkoutJson) save;
  int changed = 0;
  int saved = 0;
  int _pendingVersion = 0;
  WorkoutJson? _pending;
  Future<void>? _running;

  Future<void> flush() => _running ??= _flush().whenComplete(() {
    _running = null;
  });

  Future<void> _flush() async {
    while (saved != changed) {
      if (_pending == null) {
        _pendingVersion = changed;
        _pending = {
          'id': draft.id,
          'revision': draft.revision,
          'data': jsonDecode(jsonEncode(draft.data)),
        };
      }
      final result = await save(_pending!);
      if (result['id'] != draft.id ||
          result['revision'] != draft.revision + 1) {
        throw const FormatException('임시 저장 응답을 확인할 수 없습니다.');
      }
      draft.revision = result['revision'];
      saved = _pendingVersion;
      _pending = null;
    }
  }
}
