import 'package:material_ui/material_ui.dart';

import '../../core/workout_repository.dart';
import 'review_chat.dart';
import 'review_model.dart';

class ReviewScreen extends StatefulWidget {
  const ReviewScreen({
    super.key,
    required this.repository,
    this.beforeApply,
    this.onApplied,
  });
  final WorkoutRepository repository;
  final Future<bool> Function()? beforeApply;
  final VoidCallback? onApplied;

  @override
  State<ReviewScreen> createState() => _ReviewScreenState();
}

class _ReviewScreenState extends State<ReviewScreen> {
  late ReviewModel model;

  void _initialize() {
    model = ReviewModel(
      widget.repository,
      beforeApply: widget.beforeApply,
      onApplied: widget.onApplied,
    );
    model.load();
  }

  @override
  void initState() {
    super.initState();
    _initialize();
  }

  @override
  void didUpdateWidget(ReviewScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.repository != oldWidget.repository) {
      model.dispose();
      _initialize();
    }
  }

  @override
  void dispose() {
    model.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: model,
    builder: (context, _) {
      final report = model.report;
      final proposal = model.proposal;
      final idle = model.pending == null;
      return ListView(
        padding: const EdgeInsets.all(16),
        keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
        children: [
          Text('루틴 종합 점검', style: Theme.of(context).textTheme.headlineSmall),
          if (model.chatEnabled)
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton.icon(
                icon: const Icon(Icons.chat_bubble_outline),
                label: const Text('AI 채팅'),
                onPressed: idle && proposal == null && model.retry == null
                    ? () async {
                        var changed = false;
                        await Navigator.of(context).push<void>(
                          MaterialPageRoute(
                            builder: (_) => ReviewChat(
                              repository: widget.repository,
                              beforeApply: widget.beforeApply,
                              onApplied: () {
                                changed = true;
                                widget.onApplied?.call();
                              },
                            ),
                          ),
                        );
                        if (changed && mounted) {
                          model.restart();
                          await model.load();
                        }
                      }
                    : null,
              ),
            ),
          if (!idle) const LinearProgressIndicator(),
          if (!model.loaded && idle)
            OutlinedButton(
              onPressed: model.load,
              child: const Text('연결 다시 시도'),
            ),
          if (model.loaded && !model.reviewEnabled)
            const Text('로컬 어댑터에서 루틴 점검을 활성화해 주세요.'),
          if (model.loaded && model.reviewEnabled && report == null) ...[
            if (model.routines.isEmpty) const Text('점검할 루틴이 없습니다.'),
            _select('루틴', model.routine, {
              for (final r in model.routines)
                r['id'] as String: (r['label'] ?? r['id']) as String,
            }, (value) => model.routine = value),
            _select('운동 목표', model.goal, const {
              'strength': '근력 향상',
              'hypertrophy': '근육 발달',
              'maintenance': '현재 수준 유지',
            }, (value) => model.goal = value),
            _select('우선 부위', model.priority, const {
              'balanced': '전체 균형',
              'chest': '가슴',
              'shoulders': '어깨',
              'back': '등',
              'legs': '하체',
              'arms': '팔',
              'core': '코어',
            }, (value) => model.priority = value),
            ExpansionTile(
              title: const Text('주간 루틴 계획 (선택)'),
              children: [
                for (final r in model.routines)
                  _select(
                    '${r['label'] ?? r['id']} 주간 계획 횟수',
                    '${model.week[r['id']] ?? 0}',
                    {for (var n = 0; n <= 7; n++) '$n': n == 0 ? '미지정' : '$n회'},
                    (value) => model.week[r['id'] as String] = int.parse(value),
                  ),
              ],
            ),
            FilledButton(
              onPressed: idle && model.canAnalyze ? model.analyze : null,
              child: const Text('분석하기'),
            ),
          ],
          if (report != null && proposal == null) ...[
            Text('점검 결과', style: Theme.of(context).textTheme.titleLarge),
            Text('서버 분석 · 루틴 버전 ${report['base_version']}'),
            for (final section in {
              'keep': '유지할 점',
              'advice': '개선 방향',
              'uncertain': '판단을 보류한 점',
            }.entries)
              if (lines(report[section.key]).isNotEmpty)
                _section(section.value, lines(report[section.key])),
            for (final axis in objects(report['axes']))
              ExpansionTile(
                title: Text(axis['title'] as String),
                subtitle: Text(axis['summary'] as String),
                children: [
                  for (final item in objects(axis['evidence']))
                    ListTile(title: Text(item['text'] as String)),
                ],
              ),
            ..._candidates(report),
            if (objects(report['candidates']).isNotEmpty)
              FilledButton(
                onPressed: idle && model.selected.isNotEmpty
                    ? model.preview
                    : null,
                child: const Text('선택한 변경 미리보기'),
              ),
            OutlinedButton(
              onPressed: idle && model.retry == null ? model.restart : null,
              child: const Text('조건 다시 선택'),
            ),
          ],
          if (proposal != null) ...[
            _section('선택한 변경 확인', proposal.changes),
            if (proposal.warnings.isNotEmpty)
              _section('확인할 사항', proposal.warnings),
            FilledButton(
              onPressed: idle && model.retry != ReviewAction.cancel
                  ? model.apply
                  : null,
              child: const Text('이 변경 적용'),
            ),
            OutlinedButton(
              onPressed: idle && model.retry != ReviewAction.apply
                  ? model.cancel
                  : null,
              child: const Text('미리보기 취소'),
            ),
          ],
          if (model.notice.isNotEmpty)
            Semantics(liveRegion: true, child: Text(model.notice)),
        ],
      );
    },
  );

  Widget _section(String label, List<String> values) => Card(
    child: Padding(
      padding: const EdgeInsets.all(14),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(label, style: Theme.of(context).textTheme.titleMedium),
          for (final value in values)
            Padding(padding: const EdgeInsets.only(top: 6), child: Text(value)),
        ],
      ),
    ),
  );

  Widget _select(
    String label,
    String? value,
    Map<String, String> options,
    ValueChanged<String> change,
  ) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 6),
    child: InputDecorator(
      decoration: InputDecoration(labelText: label),
      child: DropdownButtonHideUnderline(
        child: DropdownButton<String>(
          isExpanded: true,
          value: value,
          hint: const Text('선택하세요'),
          items: [
            for (final opt in options.entries)
              DropdownMenuItem(value: opt.key, child: Text(opt.value)),
          ],
          onChanged: model.pending != null
              ? null
              : (next) {
                  if (next != null) setState(() => change(next));
                },
        ),
      ),
    ),
  );

  List<Widget> _candidates(Json report) {
    final candidates = objects(report['candidates']);
    if (candidates.isEmpty) return [const Text('현재 적용할 변경 제안이 없습니다.')];
    final evidence = {
      for (final axis in objects(report['axes']))
        for (final e in objects(axis['evidence'])) e['id']: e['text'] as String,
    };
    final names = {for (final c in candidates) c['id']: c['exercise']};
    return [
      Text('적용할 변경 선택', style: Theme.of(context).textTheme.titleMedium),
      for (final c in candidates)
        CheckboxListTile(
          title: Text("${c['exercise']} · ${_change(c)}"),
          subtitle: Text(
            [
              c['reason'] as String,
              for (final id in lines(c['evidence_ids']))
                if (evidence[id] != null) evidence[id]!,
              if (lines(c['requires']).isNotEmpty)
                '함께 선택할 변경 · ${lines(c['requires']).map((id) => names[id]).join(', ')}',
            ].join('\n'),
          ),
          value: model.selected.contains(c['id']),
          onChanged: model.pending != null || model.retry != null
              ? null
              : (checked) => model.choose(c['id'] as String, checked == true),
        ),
    ];
  }

  String _change(Json c) {
    const labels = {
      'reps': '반복 범위',
      'sets': '세트 수',
      'rest_seconds': '계획 휴식',
      'position': '종목 순서',
    };
    const units = {
      'reps': '회',
      'sets': '세트',
      'rest_seconds': '초',
      'position': '번째',
    };
    String value(dynamic v) =>
        '${v is List ? v.join('~') : v}${units[c['kind']] ?? ''}';
    return "${labels[c['kind']] ?? c['kind']} ${value(c['before'])} → ${value(c['after'])}";
  }
}
