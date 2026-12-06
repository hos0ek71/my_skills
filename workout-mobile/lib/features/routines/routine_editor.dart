import 'package:material_ui/material_ui.dart';

import '../../core/workout_repository.dart';

/// Mutates only the screen's detached working copy. Equipment slot identity and
/// fields outside this form are carried through in the full-set proposal.
class RoutineEditor extends StatefulWidget {
  const RoutineEditor({super.key, required this.routines});
  final List<Json> routines;

  @override
  State<RoutineEditor> createState() => _RoutineEditorState();
}

class _RoutineEditorState extends State<RoutineEditor> {
  Widget field(
    Json record,
    String key,
    String label, {
    bool integer = false,
    bool readOnly = false,
  }) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: TextFormField(
        initialValue: record[key]?.toString() ?? '',
        decoration: InputDecoration(labelText: label),
        readOnly: readOnly,
        keyboardType: integer ? TextInputType.number : TextInputType.text,
        onChanged: (text) {
          // Keep invalid input in the draft so the server can report the exact field.
          record[key] = integer ? int.tryParse(text) ?? text : text;
        },
      ),
    );
  }

  Widget positionActions(List<dynamic> rows, int index, String kind) {
    void move(int offset) => setState(() {
      final item = rows.removeAt(index);
      rows.insert(index + offset, item);
    });
    return Wrap(
      children: [
        IconButton(
          tooltip: '$kind 위로',
          onPressed: index > 0 ? () => move(-1) : null,
          icon: const Icon(Icons.arrow_upward),
        ),
        IconButton(
          tooltip: '$kind 아래로',
          onPressed: index + 1 < rows.length ? () => move(1) : null,
          icon: const Icon(Icons.arrow_downward),
        ),
        IconButton(
          tooltip: '$kind 삭제',
          onPressed: () => setState(() => rows.removeAt(index)),
          icon: const Icon(Icons.delete_outline),
        ),
      ],
    );
  }

  Widget exercise(List<dynamic> exercises, int index) {
    final item = exercises[index] as Json;
    return Card(
      key: ObjectKey(item),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          children: [
            field(item, 'name', '종목 이름', readOnly: item['slot_id'] != null),
            if (item['equipment_options'] is List)
              Align(
                alignment: Alignment.centerLeft,
                child: Text(
                  (item['equipment_options'] as List)
                      .map((o) => o['label'])
                      .join(' / '),
                ),
              ),
            field(item, 'sets', '세트 수', integer: true),
            Row(
              children: [
                Expanded(
                  child: field(item, 'reps_min', '최소 반복', integer: true),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: field(item, 'reps_max', '최대 반복', integer: true),
                ),
              ],
            ),
            field(item, 'rest_seconds', '휴식 (초)', integer: true),
            positionActions(exercises, index, '종목'),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final routines = widget.routines;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (var i = 0; i < routines.length; i++)
          Card(
            key: ObjectKey(routines[i]),
            child: ExpansionTile(
              maintainState: true,
              title: Text(
                routines[i]['label'] == ''
                    ? '새 루틴'
                    : routines[i]['label'] as String,
              ),
              childrenPadding: const EdgeInsets.symmetric(horizontal: 12),
              children: [
                field(
                  routines[i],
                  'id',
                  '루틴 ID',
                  readOnly: (routines[i]['exercises'] as List).any(
                    (e) => e['slot_id'] != null,
                  ),
                ),
                field(routines[i], 'label', '표시 이름'),
                field(routines[i], 'body', '부위'),
                field(routines[i], 'note', '메모'),
                for (
                  var j = 0;
                  j < (routines[i]['exercises'] as List).length;
                  j++
                )
                  exercise(routines[i]['exercises'] as List, j),
                OutlinedButton(
                  onPressed: () => setState(() {
                    (routines[i]['exercises'] as List).add(<String, dynamic>{
                      'name': '',
                      'sets': 3,
                      'reps_min': 8,
                      'reps_max': 12,
                      'rest_seconds': 90,
                    });
                  }),
                  child: const Text('종목 추가'),
                ),
                positionActions(routines, i, '루틴'),
              ],
            ),
          ),
        TextButton.icon(
          icon: const Icon(Icons.add),
          label: const Text('루틴 추가'),
          onPressed: () => setState(
            () => routines.add(<String, dynamic>{
              'id': '',
              'label': '',
              'body': '',
              'note': '',
              'exercises': <Json>[],
            }),
          ),
        ),
      ],
    );
  }
}
