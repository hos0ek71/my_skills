import 'package:material_ui/material_ui.dart';

import '../../core/workout_repository.dart';
import 'progress_chart.dart';

typedef _Json = Map<String, dynamic>;

class ProgressScreen extends StatefulWidget {
  const ProgressScreen({super.key, required this.repository});
  final WorkoutRepository repository;

  @override
  State<ProgressScreen> createState() => _ProgressScreenState();
}

class _ProgressScreenState extends State<ProgressScreen> {
  late Future<_Json> overview = load();

  // Retries can complete before FutureBuilder subscribes on the next frame.
  Future<_Json> load() => widget.repository.tool('get_progress')..ignore();

  void refresh() => setState(() {
    overview = load();
  });

  Widget exerciseRow(String label, _Json data, Map<String, dynamic> lookup) {
    final last = data['latest'] as _Json?;
    return Card(
      child: ListTile(
        title: Text(label),
        subtitle: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(data['status']['label'] as String),
            if (last != null) Text('${last['weights']} · 총 ${last['total']}회'),
            if ((data['spark'] as List?)?.isNotEmpty == true)
              ProgressSparkline(values: (data['spark'] as List).cast<num>()),
          ],
        ),
        trailing: const Icon(Icons.chevron_right),
        onTap: () => Navigator.of(context).push(
          MaterialPageRoute<void>(
            builder: (_) => ProgressDetailScreen(
              repository: widget.repository,
              label: label,
              lookup: lookup,
            ),
          ),
        ),
      ),
    );
  }

  Iterable<Widget> groupRows(_Json group, _Json data) sync* {
    final byName = {
      for (final slot in (data['equipment_slots'] as List? ?? []).cast<_Json>())
        if (slot['routine'] == group['routine']) slot['name'] as String: slot,
    };
    yield Padding(
      padding: const EdgeInsets.only(top: 16, bottom: 4),
      child: Text(
        group['label'] as String,
        style: Theme.of(context).textTheme.titleMedium,
      ),
    );
    for (final name in (group['exercises'] as List).cast<String>()) {
      final slot = byName[name];
      if (slot == null) {
        yield exerciseRow(name, data['exercises'][name] as _Json, {
          'exercise': name,
        });
      } else {
        final display = slot['display_name'] ?? name;
        for (final option in (slot['options'] as List).cast<_Json>()) {
          yield exerciseRow(
            '$display · ${option['label']}',
            option['progress'] as _Json,
            {'slot_id': slot['slot_id'], 'equipment_id': option['id']},
          );
        }
        yield exerciseRow(
          '$display · 기구 미지정',
          data['exercises'][name] as _Json,
          {'slot_id': slot['slot_id'], 'equipment_id': 'unspecified'},
        );
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<_Json>(
      future: overview,
      builder: (context, snapshot) {
        if (snapshot.connectionState != ConnectionState.done) {
          return const Center(child: CircularProgressIndicator());
        }
        if (snapshot.hasError) return _LoadError(snapshot.error, refresh);
        final data = snapshot.requireData;
        return ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Row(
              children: [
                const Expanded(child: Text('같은 중량에서 목표 세트의 총 반복수를 비교합니다.')),
                IconButton(
                  tooltip: '새로고침',
                  onPressed: refresh,
                  icon: const Icon(Icons.refresh),
                ),
              ],
            ),
            for (final group in (data['groups'] as List).cast<_Json>())
              ...groupRows(group, data),
          ],
        );
      },
    );
  }
}

class ProgressDetailScreen extends StatefulWidget {
  const ProgressDetailScreen({
    super.key,
    required this.repository,
    required this.label,
    required this.lookup,
  });
  final WorkoutRepository repository;
  final String label;
  final Map<String, dynamic> lookup;

  @override
  State<ProgressDetailScreen> createState() => _ProgressDetailScreenState();
}

class _ProgressDetailScreenState extends State<ProgressDetailScreen> {
  late Future<_Json> details = load();
  Future<_Json> load() =>
      widget.repository.tool('get_progress', widget.lookup)..ignore();

  static const events = {
    'weight_up': '증량 달성',
    'adapting': '새 중량 적응 중',
    'new_config': '구성 변경',
    'gap': '공백 후 재시작',
  };

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(widget.label)),
      body: SafeArea(
        child: FutureBuilder<_Json>(
          future: details,
          builder: (context, snapshot) {
            if (snapshot.connectionState != ConnectionState.done) {
              return const Center(child: CircularProgressIndicator());
            }
            if (snapshot.hasError) {
              return _LoadError(
                snapshot.error,
                () => setState(() {
                  details = load();
                }),
              );
            }
            final p = snapshot.requireData['exercise'] as _Json;
            final rows = (p['sessions'] as List).cast<_Json>();
            final target = p['target'] as _Json;
            final last = p['latest'] as _Json?;
            return ListView(
              padding: const EdgeInsets.all(16),
              children: [
                Align(
                  alignment: Alignment.centerLeft,
                  child: Chip(label: Text(p['status']['label'] as String)),
                ),
                if (p['status']['detail'] != '')
                  Text(p['status']['detail'] as String),
                Text(
                  "${p['basis']} · ${target['sets']}세트 × ${target['reps_min']}~${target['reps_max']}회",
                ),
                if (p['archived'] == true) const Text('보관된 기구 이력'),
                if (last == null) const Text('기록이 없습니다.'),
                if (last != null) ...[
                  const SizedBox(height: 16),
                  ProgressChart(sessions: rows),
                  const Divider(),
                  Text(
                    "${last['date']} · ${last['weights']} · 총 ${last['total']}회",
                  ),
                  if (last['delta'] != null)
                    Text("직전 비교 기록 대비 ${last['delta']}회"),
                  Text(
                    "목표 범위 상단 도달 ${last['top_reached']}/${target['sets']}세트",
                  ),
                  if (last['pr'] != null) Text("같은 중량 기록 · ${last['pr']}"),
                  Text(
                    "운동량 ${last['volume'] ?? '—'} · 추정 1RM ${last['e1rm'] ?? '—'}",
                  ),
                  const Divider(),
                  Text(
                    '최근 운동 기록',
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                  for (final row in rows.reversed.take(15))
                    ListTile(
                      contentPadding: EdgeInsets.zero,
                      title: Text("${row['date']} · ${row['weights']}"),
                      subtitle: Text(
                        [
                          "${(row['reps'] as List).join('/')}회 · 총 ${row['total']}회",
                          events[row['event']],
                          row['excluded'] as String?,
                          row['pr'] as String?,
                        ].nonNulls.join('\n'),
                      ),
                    ),
                ],
              ],
            );
          },
        ),
      ),
    );
  }
}

class _LoadError extends StatelessWidget {
  const _LoadError(this.error, this.retry);
  final Object? error;
  final VoidCallback retry;

  @override
  Widget build(BuildContext context) => ListView(
    padding: const EdgeInsets.all(16),
    children: [
      Text('기록 조회 실패 · $error'),
      OutlinedButton(onPressed: retry, child: const Text('다시 조회')),
    ],
  );
}
