import 'dart:async';
import 'dart:convert';

import 'package:flutter/services.dart' show Clipboard, ClipboardData;
import 'package:material_ui/material_ui.dart';

import '../../core/workout_repository.dart';
import '../progress/progress_screen.dart';
import 'workout_draft.dart';

class WorkoutScreen extends StatefulWidget {
  const WorkoutScreen({super.key, required this.repository});
  final WorkoutRepository repository;

  @override
  WorkoutScreenState createState() => WorkoutScreenState();
}

class WorkoutScreenState extends State<WorkoutScreen>
    with WidgetsBindingObserver {
  WorkoutJson? _choices;
  WorkoutDraft? _session;
  DraftWriter? _writer;
  Timer? _timer;
  bool _busy = false;
  bool _draftFailed = false;
  int _generation = 0;
  int _viewEpoch = 0;
  String _status = '';
  String _draftStatus = '';
  String? _token;
  WorkoutJson? _preview;

  Future<WorkoutJson> _tool(String name, [WorkoutJson args = const {}]) =>
      widget.repository.tool(name, args);

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _loadChoices();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if ((state == AppLifecycleState.inactive ||
            state == AppLifecycleState.paused) &&
        _writer != null &&
        _writer!.saved != _writer!.changed) {
      unawaited(_flush());
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _timer?.cancel();
    _generation++;
    super.dispose();
  }

  bool _current(int generation) => mounted && generation == _generation;

  Future<void> _loadChoices() async {
    final generation = ++_generation;
    setState(() {
      _busy = true;
      _status = '';
    });
    try {
      final choices = await _tool('open_workout');
      if (!_current(generation)) return;
      setState(() {
        _choices = choices;
        _session = null;
        _writer = null;
        _preview = null;
        _token = null;
      });
    } catch (error) {
      if (_current(generation)) setState(() => _status = '루틴 조회 실패 · $error');
    } finally {
      if (_current(generation)) setState(() => _busy = false);
    }
  }

  Future<bool> _flush() async {
    _timer?.cancel();
    final writer = _writer;
    if (writer == null) return true;
    try {
      await writer.flush();
      if (!mounted || !identical(writer, _writer)) return false;
      if (writer.saved > 0) {
        setState(() {
          _draftStatus = '임시 기록 저장됨';
          _draftFailed = false;
        });
      }
      return true;
    } catch (error) {
      if (mounted && identical(writer, _writer)) {
        setState(() {
          _draftStatus = '임시 저장 실패 · $error';
          _draftFailed = true;
        });
      }
      return false;
    }
  }

  Future<bool> flushBeforeLeave() async {
    if (_busy) return false;
    return _flush();
  }

  Future<void> refreshAfterRoutineChange() async {
    final session = _session;
    if (!await flushBeforeLeave() || !mounted) return;
    if (session == null) {
      await _loadChoices();
    } else {
      await _open(session.plan['routine'], session.data['date']);
    }
  }

  void _bind(WorkoutDraft session, String draftStatus) {
    _viewEpoch++;
    _session = session;
    _writer = DraftWriter(session, (data) => _tool('save_draft', data));
    _token = null;
    _preview = null;
    _draftStatus = draftStatus;
    _draftFailed = false;
  }

  Future<void> _open(
    String routine,
    String date, {
    bool discard = false,
  }) async {
    if (_busy) return;
    final generation = ++_generation;
    setState(() {
      _busy = true;
      _status = '';
    });
    try {
      if (!discard && !await _flush()) return;
      final plan = await _tool('get_routine', {'routine': routine});
      final response = await _tool('get_draft', {'id': 'v1:$routine:$date'});
      if (!_current(generation)) return;
      if (plan['routine'] != routine) throw const FormatException('루틴 응답 불일치');
      final session = WorkoutDraft.restore(plan, date, response);
      setState(
        () => _bind(
          session,
          response['data'] == null ? '입력값은 자동으로 임시 저장됩니다.' : '기존 임시 기록 복원됨',
        ),
      );
    } catch (error) {
      if (_current(generation))
        setState(() => _status = '운동 기록 조회 실패 · $error');
    } finally {
      if (_current(generation)) setState(() => _busy = false);
    }
  }

  void _edit(VoidCallback edit) {
    if (_busy) return;
    setState(() {
      edit();
      _writer!.changed++;
      _token = null;
      _preview = null;
      _status = '';
      _draftStatus = '미저장 변경 있음';
    });
    _timer?.cancel();
    _timer = Timer(const Duration(milliseconds: 450), _flush);
  }

  Future<void> _changeDate() async {
    final session = _session!;
    final initial = DateTime.parse(session.data['date']);
    final date = await showDatePicker(
      context: context,
      initialDate: initial,
      firstDate: DateTime(1900),
      lastDate: DateTime(2200),
    );
    if (!mounted || date == null || !identical(session, _session)) return;
    final day = date.toIso8601String().split('T').first;
    if (day != session.data['date']) await _open(session.plan['routine'], day);
  }

  Future<void> _recover() async {
    final session = _session!;
    _timer?.cancel();
    final discard = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('최신 임시 기록을 열까요?'),
        content: const Text('이 화면의 미저장 변경이 사라집니다. 보관하려면 먼저 임시 기록을 복사하세요.'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('취소'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('다시 열기'),
          ),
        ],
      ),
    );
    if (mounted && discard == true && identical(session, _session)) {
      await _open(session.data['routine'], session.data['date'], discard: true);
    }
  }

  // Check both sides of preparation, as the routine can change in another view.
  Future<bool> _samePlan(WorkoutDraft current) async {
    final plan = await _tool('get_routine', {
      'routine': current.data['routine'],
    });
    if (!mounted || !identical(current, _session)) return false;
    if (plan['routine'] != current.data['routine'] ||
        plan['source_verified'] != true) {
      throw const FormatException('최신 운동 기록을 확인할 수 없습니다.');
    }
    final merged = WorkoutDraft.restore(plan, current.data['date'], {
      'id': current.id,
      'revision': current.revision,
      'data': jsonDecode(jsonEncode(current.data)),
    });
    if (merged.structure == current.structure) return true;
    setState(() {
      _bind(merged, '최신 루틴에 입력값을 복원했습니다.');
      _writer!.changed++;
      _status = '루틴이 변경됐습니다. 종목을 확인한 뒤 다시 미리보기를 열어 주세요.';
    });
    await _flush();
    return false;
  }

  Future<void> _prepare() async {
    if (_busy || _session == null) return;
    final session = _session!;
    setState(() {
      _busy = true;
      _status = '';
      _token = null;
      _preview = null;
    });
    try {
      if (!await _flush() || !await _samePlan(session)) return;
      final reply = await _tool('prepare_save', {'payload': session.payload()});
      if (!await _samePlan(session)) return;
      final duplicate = reply['state'] == 'duplicate';
      if (!duplicate && reply['token'] is! String) {
        throw const FormatException('저장 확인 요청을 읽을 수 없습니다.');
      }
      setState(() {
        _preview = reply['preview'];
        _token = duplicate ? null : reply['token'];
        _status = duplicate ? '이미 저장된 기록이에요.' : '검증 완료 · 내용을 확인한 뒤 저장하세요.';
      });
    } catch (error) {
      if (mounted) setState(() => _status = '저장하지 못했어요 · $error');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _commit() async {
    final token = _token;
    if (token == null || _busy) return;
    setState(() {
      _busy = true;
      _status = '저장하는 중…';
    });
    try {
      final reply = await _tool('commit_save', {'token': token});
      if (!mounted) return;
      setState(() {
        _token = null;
        _preview = reply['preview'] ?? _preview;
        _status = '저장 완료 · ${reply['message'] ?? '운동 기록을 저장했습니다.'}';
      });
    } catch (error) {
      if (mounted)
        setState(() {
          final message = error.toString();
          if (message.contains('시간이 지났') ||
              message.contains('찾을 수 없') ||
              message.contains('루틴이 바뀌었') ||
              message.contains('다시 미리보기')) {
            _token = null;
            _preview = null;
          }
          _status = '저장 실패 · $message';
        });
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  String _history(WorkoutJson row) {
    final days = row['days_since_last_workout'];
    return switch (row['last_workout_status']) {
      'recorded' =>
        '${days == 0
            ? '오늘'
            : days == 1
            ? '어제'
            : '$days일 전'} · ${row['last_workout_date']}',
      'no_history' => '기록 없음',
      'lookup_failed' => '조회 실패',
      _ => '',
    };
  }

  List<Widget> _selector() => [
    Text('오늘은 어떤 운동을 할까?', style: Theme.of(context).textTheme.titleLarge),
    const SizedBox(height: 12),
    if (_choices != null)
      LayoutBuilder(
        builder: (context, box) {
          final width = box.maxWidth < 320
              ? box.maxWidth
              : (box.maxWidth - 8) / 2;
          return Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final row in entries(_choices!['routines']))
                SizedBox(
                  width: width,
                  child: OutlinedButton(
                    style: OutlinedButton.styleFrom(
                      alignment: Alignment.centerLeft,
                      padding: const EdgeInsets.all(12),
                    ),
                    onPressed: () => _open(row['id'], _choices!['date']),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(row['label']),
                        if (_history(row).isNotEmpty)
                          Text(
                            _history(row),
                            style: Theme.of(context).textTheme.bodySmall,
                          ),
                      ],
                    ),
                  ),
                ),
            ],
          );
        },
      ),
    if (!_busy)
      TextButton(onPressed: _loadChoices, child: const Text('루틴 새로고침')),
  ];

  Widget _exerciseCard(WorkoutDraft s, int i) {
    final exercise = s.exercises[i];
    final name = exercise['display_name'] ?? exercise['name'];
    final option = s.option(i);
    final cfg = {...exercise, ...?option};
    final variant = s.variant(i);
    final sets = s.activeSets(i);
    final options = entries(exercise['equipment_options'] ?? []);
    final WorkoutJson? history = cfg['history'];
    final goals = entries(cfg['goal']);
    return Card(
      key: ValueKey(exerciseKey(exercise)),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    name,
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                ),
                Checkbox(
                  value: variant['done'] == true,
                  semanticLabel: '$name 완료',
                  onChanged: (v) => _edit(() => variant['done'] = v == true),
                ),
                const Text('완료'),
              ],
            ),
            if (options.isNotEmpty)
              InputDecorator(
                decoration: const InputDecoration(labelText: '기구'),
                child: DropdownButtonHideUnderline(
                  child: DropdownButton<String>(
                    isExpanded: true,
                    value: option?['id'],
                    items: [
                      for (final o in options)
                        DropdownMenuItem<String>(
                          value: o['id'],
                          child: Text(o['label']),
                        ),
                    ],
                    onChanged: (id) {
                      if (id != null && id != option?['id']) {
                        _edit(
                          () => s.choose(
                            i,
                            options.firstWhere((o) => o['id'] == id),
                          ),
                        );
                      }
                    },
                  ),
                ),
              ),
            Container(
              margin: const EdgeInsets.symmetric(vertical: 8),
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: Theme.of(context).colorScheme.surfaceContainerLow,
                borderRadius: BorderRadius.circular(10),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    history == null
                        ? cfg['history_status'] == 'no_history'
                              ? '최근 기록 없음'
                              : '최근 기록 조회 미완료'
                        : '최근 · ${history['date']} · ${_recordText(history)}',
                  ),
                  Text(
                    '목표 ${cfg['count']}세트 × ${cfg['low']}~${cfg['high']}회 · 휴식 ${cfg['rest']}초',
                  ),
                  Text(
                    goals
                        .map(
                          (g) =>
                              "${g['bodyweight'] == true ? '맨몸' : _value(g['weight'])} × ${_value(g['reps'])}",
                        )
                        .join(' / '),
                  ),
                ],
              ),
            ),
            if (cfg['progress']?['status']?['label'] != null)
              Text('진행 상황 · ${cfg['progress']['status']['label']}'),
            TextButton(
              onPressed: () async {
                if (!await _flush() || !mounted) return;
                await Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) => ProgressDetailScreen(
                      repository: widget.repository,
                      label: name,
                      lookup: option == null
                          ? {'exercise': exercise['name']}
                          : {
                              'slot_id': exercise['slot_id'],
                              'equipment_id': option['id'],
                            },
                    ),
                  ),
                );
              },
              child: const Text('진행 상세'),
            ),
            Row(
              children: [
                const Text('중량 단위   '),
                DropdownButton<String>(
                  value: sets.firstOrNull?['unit'] ?? '',
                  items: [
                    for (final u in ['', 'kg', 'lb'])
                      DropdownMenuItem(
                        value: u,
                        child: Text(u.isEmpty ? '미지정' : u),
                      ),
                  ],
                  onChanged: (unit) => _edit(() {
                    for (final set in entries(variant['sets'])) {
                      set['unit'] = unit == '' ? null : unit;
                    }
                  }),
                ),
              ],
            ),
            for (var j = 0; j < sets.length; j++)
              _setRow(exercise, sets[j], j, sets.length),
            OutlinedButton(
              onPressed: sets.length < 5
                  ? () => _edit(() => s.addSet(i))
                  : null,
              child: const Text('＋ 세트 추가'),
            ),
          ],
        ),
      ),
    );
  }

  String _value(dynamic v) => v == null || v == '' ? '—' : '$v';
  String _recordText(WorkoutJson r) {
    final reps = r['reps'] as List;
    final List weights = r['weights'] ?? List.filled(reps.length, r['weight']);
    return [
      for (var i = 0; i < reps.length; i++)
        '${r['bodyweight'] == true ? '맨몸' : "${_value(weights[i])}${r['unit'] ?? ''}"} × ${reps[i]}',
    ].join(' / ');
  }

  Widget _setRow(WorkoutJson e, WorkoutJson s, int j, int count) => Padding(
    key: ValueKey(s['id']),
    padding: const EdgeInsets.symmetric(vertical: 4),
    child: Row(
      children: [
        Text('${j + 1}세트  '),
        Expanded(
          child: TextFormField(
            initialValue: '${s['weight'] ?? ''}',
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
            decoration: const InputDecoration(labelText: '중량', isDense: true),
            onChanged: (v) => _edit(() {
              s['weight'] = v;
              s['bodyweight'] =
                  bodyweightExercise(e['name']) &&
                  (v.isEmpty || num.tryParse(v) == 0);
            }),
          ),
        ),
        const SizedBox(width: 8),
        Expanded(
          child: TextFormField(
            initialValue: '${s['reps'] ?? ''}',
            keyboardType: TextInputType.number,
            decoration: const InputDecoration(labelText: '반복수', isDense: true),
            onChanged: (v) => _edit(() => s['reps'] = v),
          ),
        ),
        IconButton(
          tooltip: '${j + 1}세트 삭제',
          icon: const Icon(Icons.remove),
          onPressed: count <= 1 ? null : () => _edit(() => s['active'] = false),
        ),
      ],
    ),
  );

  List<Widget> _editor(WorkoutDraft s) => [
    Row(
      children: [
        Expanded(
          child: Text(
            s.plan['label'],
            style: Theme.of(context).textTheme.titleLarge,
          ),
        ),
        TextButton(
          onPressed: () async {
            if (await _flush() && mounted) await _loadChoices();
          },
          child: const Text('루틴 선택'),
        ),
      ],
    ),
    OutlinedButton.icon(
      onPressed: _changeDate,
      icon: const Icon(Icons.calendar_today),
      label: Text("운동 날짜 · ${s.data['date']}"),
    ),
    if ((s.plan['note'] ?? '') != '') Text(s.plan['note']),
    const SizedBox(height: 8),
    Text('운동 진행률   ${s.completed}/${s.exercises.length} 완료'),
    LinearProgressIndicator(
      value: s.exercises.isEmpty ? 0 : s.completed / s.exercises.length,
    ),
    if (s.exercises.isEmpty) const Text('휴식일 · 저장할 운동 없음'),
    if (s.records.length > s.exercises.length)
      const Text('현재 루틴에서 제외된 종목의 임시 기록을 보관 중입니다.'),
    for (var i = 0; i < s.exercises.length; i++) _exerciseCard(s, i),
    TextFormField(
      key: ValueKey('memo-${s.id}'),
      initialValue: s.data['memo'],
      decoration: const InputDecoration(
        labelText: '운동 메모',
        hintText: '자극, 자세, 다음 목표',
      ),
      minLines: 2,
      maxLines: 5,
      onChanged: (v) => _edit(() => s.data['memo'] = v),
    ),
    const SizedBox(height: 16),
    Text('저장 미리보기', style: Theme.of(context).textTheme.titleMedium),
    if (s.completed == 0) const Text('저장하려면 끝낸 종목의 완료를 체크하세요.'),
    Text(_draftStatus),
    if (_draftFailed) ...[
      OutlinedButton(onPressed: _flush, child: const Text('임시 저장 다시 시도')),
      TextButton(onPressed: _recover, child: const Text('최신 임시 기록 다시 열기')),
    ],
    OutlinedButton(
      onPressed: () async {
        await Clipboard.setData(
          ClipboardData(
            text: const JsonEncoder.withIndent('  ').convert(s.data),
          ),
        );
        if (mounted) setState(() => _status = '임시 기록을 복사했습니다.');
      },
      child: const Text('임시 기록 복사'),
    ),
    FilledButton(
      onPressed: s.completed > 0 && s.plan['source_verified'] == true
          ? _prepare
          : null,
      child: const Text('저장 검증 및 미리보기'),
    ),
    if (_preview != null) ...[
      Text("${_preview!['date']} · ${s.plan['label']}"),
      for (final r in entries(_preview!['records']))
        Text(
          '${r['display_name'] ?? r['name']}${r['equipment_label'] == null ? '' : " · ${r['equipment_label']}"} · ${_recordText(r)}',
        ),
      if ((_preview!['memo'] ?? '') != '') Text("메모 · ${_preview!['memo']}"),
    ],
    if (_token != null)
      FilledButton(onPressed: _commit, child: const Text('확인 · 운동 기록 저장')),
    if (_token != null)
      TextButton(
        onPressed: () => setState(() {
          _preview = null;
          _token = null;
          _status = '저장을 취소했습니다.';
        }),
        child: const Text('취소'),
      ),
  ];

  @override
  Widget build(BuildContext context) {
    final session = _session;
    return Align(
      alignment: Alignment.topCenter,
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 680),
        child: AbsorbPointer(
          absorbing: _busy,
          child: ListView(
            key: ValueKey(
              session == null ? 'choices' : '${session.id}/$_viewEpoch',
            ),
            padding: const EdgeInsets.all(16),
            keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
            children: [
              if (_busy) const LinearProgressIndicator(),
              if (session == null) ..._selector() else ..._editor(session),
              if (_status.isNotEmpty)
                Semantics(
                  liveRegion: true,
                  child: Padding(
                    padding: const EdgeInsets.symmetric(vertical: 10),
                    child: Text(_status),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}
