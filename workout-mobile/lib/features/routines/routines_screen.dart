import 'dart:convert';

import 'package:material_ui/material_ui.dart';

import '../../core/workout_repository.dart';
import '../progress/progress_screen.dart';
import 'routine_editor.dart';

class RoutinesScreen extends StatefulWidget {
  const RoutinesScreen({
    super.key,
    required this.repository,
    this.beforeApply,
    this.onApplied,
  });

  final WorkoutRepository repository;
  final Future<bool> Function()? beforeApply;
  final VoidCallback? onApplied;

  @override
  State<RoutinesScreen> createState() => _RoutinesScreenState();
}

class _RoutinesScreenState extends State<RoutinesScreen> {
  late Future<Json> version = fetchVersion(null);
  List<Json>? edits;
  Json? proposal;
  bool busy = false;
  String? message;

  Future<Json> fetchVersion(int? value) => widget.repository.tool(
    'list_routines',
    {if (value != null) 'version': value},
  )..ignore();

  void showVersion(int? value) => setState(() {
    version = fetchVersion(value);
    edits = null;
    proposal = null;
    message = null;
  });

  Future<void> preview(Json snapshot) async {
    if (busy) return;
    setState(() {
      busy = true;
      message = null;
    });
    final restore = snapshot['version'] != snapshot['current_version'];
    try {
      final result = await widget.repository.tool('propose_routine_change', {
        'routines': restore ? snapshot['restore_routines'] : edits,
        'expected_version': snapshot['current_version'],
        'note': restore ? "버전 ${snapshot['version']} 복원" : '모바일 루틴 편집',
      });
      if (!mounted) return;
      setState(() {
        if (result['state'] == 'proposed' && result['token'] is String) {
          proposal = result;
        } else {
          message = result['message'] as String? ?? '미리보기를 만들지 못했습니다.';
        }
      });
    } catch (error) {
      if (mounted) setState(() => message = '미리보기 실패 · $error');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> apply() async {
    final pending = proposal;
    if (busy || pending == null) return;
    setState(() {
      busy = true;
      message = null;
    });
    try {
      final flush = widget.beforeApply;
      if (flush != null && !await flush()) {
        if (mounted) setState(() => message = '운동 초안 저장 상태를 확인한 뒤 다시 시도해 주세요.');
        return;
      }
      if (!mounted) return;
      final result = await widget.repository.tool('apply_routine_change', {
        'token': pending['token'],
      });
      if (!mounted) return;
      if (result['state'] != 'applied') {
        setState(
          () => message = result['message']?.toString() ?? '루틴 변경에 실패했습니다.',
        );
        return;
      }
      showVersion(null);
      setState(
        () => message =
            result['message'] as String? ?? "버전 ${result['version']} 적용 완료",
      );
      widget.onApplied?.call();
    } catch (error) {
      // A lost response can be retried with the same idempotent proposal token.
      if (mounted) setState(() => message = '적용 실패 · $error');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<Json>(
      future: version,
      builder: (context, state) {
        if (state.connectionState != ConnectionState.done) {
          return const Center(child: CircularProgressIndicator());
        }
        if (state.hasError) {
          return ListView(
            padding: const EdgeInsets.all(16),
            children: [
              Text('루틴 조회 실패 · ${state.error}'),
              OutlinedButton(
                onPressed: () => showVersion(null),
                child: const Text('다시 조회'),
              ),
            ],
          );
        }
        final snapshot = state.requireData;
        final current = snapshot['version'] == snapshot['current_version'];
        final draft = edits;
        final pending = proposal;
        final displayed = (snapshot['routines'] as List).cast<Json>();
        return ListView(
          padding: const EdgeInsets.all(16),
          keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    '현재 버전 ${snapshot['current_version']}',
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                ),
                if (draft == null && pending == null)
                  IconButton(
                    tooltip: '현재 루틴 새로고침',
                    onPressed: busy ? null : () => showVersion(null),
                    icon: const Icon(Icons.refresh),
                  ),
              ],
            ),
            if (message != null)
              Semantics(liveRegion: true, child: Text(message!)),
            if (pending != null) ...[
              Text('변경 미리보기', style: Theme.of(context).textTheme.titleLarge),
              Text("기준 버전 ${pending['base_version']}"),
              for (final line in pending['lines'] as List) Text('• $line'),
              for (final warning in pending['warnings'] as List)
                Text('주의 · $warning'),
              const SizedBox(height: 12),
              FilledButton(
                onPressed: busy ? null : apply,
                child: const Text('승인하고 적용'),
              ),
              OutlinedButton(
                onPressed: busy
                    ? null
                    : () => setState(() {
                        proposal = null;
                        message = null;
                      }),
                child: const Text('미리보기 취소'),
              ),
            ] else if (draft != null) ...[
              Text("현재 버전 ${snapshot['current_version']} 편집"),
              IgnorePointer(
                ignoring: busy,
                child: RoutineEditor(routines: draft),
              ),
              FilledButton(
                onPressed: busy ? null : () => preview(snapshot),
                child: const Text('변경 미리보기'),
              ),
              OutlinedButton(
                onPressed: busy
                    ? null
                    : () => setState(() {
                        edits = null;
                        message = null;
                      }),
                child: const Text('편집 취소'),
              ),
            ] else ...[
              DropdownButton<int>(
                value: snapshot['version'] as int,
                isExpanded: true,
                items: (snapshot['history'] as List)
                    .cast<Json>()
                    .map(
                      (row) => DropdownMenuItem<int>(
                        value: row['version'] as int,
                        child: Text(
                          "버전 ${row['version']}${row['version'] == snapshot['current_version'] ? ' · 현재' : ''} · ${row['note'] ?? ''}",
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                    )
                    .toList(),
                onChanged: busy ? null : showVersion,
              ),
              for (final routine in displayed)
                Card(
                  child: ExpansionTile(
                    key: ValueKey('${snapshot['version']}-${routine['id']}'),
                    title: Text(routine['label'] as String),
                    subtitle: Text(
                      "${routine['body']} · ${(routine['exercises'] as List).length}종목",
                    ),
                    children: [
                      if ((routine['note'] ?? '') != '')
                        ListTile(title: Text(routine['note'] as String)),
                      for (final e
                          in (routine['exercises'] as List).cast<Json>())
                        ListTile(
                          title: Text(
                            (e['display_name'] ?? e['name']) as String,
                          ),
                          subtitle: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                "${e['sets']}세트 × ${e['reps_min']}~${e['reps_max']}회 · 휴식 ${e['rest_seconds']}초",
                              ),
                              if (e['equipment_options'] != null)
                                Wrap(
                                  spacing: 6,
                                  children: [
                                    for (final option
                                        in (e['equipment_options'] as List)
                                            .cast<Json>())
                                      ActionChip(
                                        label: Text(option['label'] as String),
                                        onPressed: () {
                                          Navigator.push(
                                            context,
                                            MaterialPageRoute<void>(
                                              builder: (_) => ProgressDetailScreen(
                                                repository: widget.repository,
                                                label:
                                                    "${e['display_name'] ?? e['name']} · ${option['label']}",
                                                lookup: {
                                                  'slot_id': e['slot_id'],
                                                  'equipment_id': option['id'],
                                                },
                                              ),
                                            ),
                                          );
                                        },
                                      ),
                                  ],
                                ),
                            ],
                          ),
                        ),
                    ],
                  ),
                ),
              if (current)
                OutlinedButton(
                  onPressed: busy
                      ? null
                      : () => setState(() {
                          edits = (jsonDecode(jsonEncode(displayed)) as List)
                              .cast<Json>();
                          message = null;
                        }),
                  child: const Text('루틴 편집'),
                )
              else if (snapshot['restore_routines'] != null)
                FilledButton(
                  onPressed: busy ? null : () => preview(snapshot),
                  child: const Text('이 버전 복원 미리보기'),
                ),
            ],
            if (busy) const LinearProgressIndicator(),
          ],
        );
      },
    );
  }
}
