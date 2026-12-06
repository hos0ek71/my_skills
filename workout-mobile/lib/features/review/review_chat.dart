import 'package:material_ui/material_ui.dart';

import '../../core/workout_repository.dart';
import 'review_model.dart';

class ReviewChat extends StatefulWidget {
  const ReviewChat({
    super.key,
    required this.repository,
    this.beforeApply,
    this.onApplied,
  });
  final WorkoutRepository repository;
  final Future<bool> Function()? beforeApply;
  final VoidCallback? onApplied;

  @override
  State<ReviewChat> createState() => _ReviewChatState();
}

class _ReviewChatState extends State<ReviewChat> {
  final input = TextEditingController();
  final scroll = ScrollController();
  final messages = <({bool user, String text})>[];
  Proposal? proposal;
  bool busy = false, uncertain = false;
  String notice = '';

  @override
  void dispose() {
    input.dispose();
    scroll.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    final message = input.text.trim();
    if (busy || proposal != null || message.isEmpty || message.length > 1000)
      return;
    setState(() {
      busy = true;
      notice = '';
      messages.add((user: true, text: message));
      input.clear();
    });
    try {
      final data = await requestReview(widget.repository, '/api/agent/chat', {
        'message': message,
      });
      if (!mounted) return;
      if (data['mode'] != 'synthetic')
        throw const FormatException('지원하지 않는 채팅 모드');
      switch (data['state']) {
        case 'read_result':
          messages.add((user: false, text: _read(data['result'])));
        case 'needs_clarification':
          messages.add((user: false, text: data['message'] as String));
        case 'unchanged':
          messages.add((user: false, text: '이미 같은 루틴이 적용되어 있습니다.'));
        case 'awaiting_approval':
          proposal = Proposal.fromJson(data['result'] as Json);
        default:
          throw const FormatException();
      }
    } catch (_) {
      if (mounted) {
        input.text = message;
        notice = '응답을 확인하지 못했습니다. 같은 요청을 다시 보낼 수 있습니다.';
      }
    } finally {
      if (mounted) {
        setState(() => busy = false);
        _scrollToEnd();
      }
    }
  }

  void _scrollToEnd() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && scroll.hasClients)
        scroll.jumpTo(scroll.position.maxScrollExtent);
    });
  }

  Future<void> _confirm() async {
    final token = proposal?.token;
    if (busy || token == null) return;
    setState(() {
      busy = true;
      notice = '';
    });
    try {
      if (widget.beforeApply != null && !await widget.beforeApply!()) {
        notice = '운동 초안을 저장한 후 다시 승인해 주세요.';
        return;
      }
      if (!mounted) return;
      final result = await requestReview(
        widget.repository,
        '/api/agent/confirm',
        {'proposal_token': token},
      );
      if (!mounted) return;
      if (result['state'] != 'applied') throw const FormatException();
      proposal = null;
      uncertain = false;
      messages.add((user: false, text: '루틴 변경을 적용했습니다.'));
      widget.onApplied?.call();
    } catch (e) {
      if (!mounted) return;
      if (e is WorkoutApiException && [404, 409, 410].contains(e.status)) {
        proposal = null;
        uncertain = false;
        notice = '제안이 만료되었거나 루틴이 바뀌었습니다. 새 미리보기를 요청해 주세요.';
      } else {
        uncertain = true;
        notice = '적용 여부를 확인하지 못했습니다. 같은 제안에서 다시 승인해 주세요.';
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  String _plan(Json exercise) {
    final goals = objects(exercise['goal']);
    final names = objects(exercise['equipment_options']).map((e) => e['label']);
    return [
      "${exercise['display_name'] ?? exercise['name']} · "
          "${exercise['count'] ?? exercise['sets']}세트 × "
          "${exercise['low'] ?? exercise['reps_min']}~${exercise['high'] ?? exercise['reps_max']}회 · "
          "휴식 ${exercise['rest'] ?? exercise['rest_seconds']}초",
      if (goals.any((g) => (g['reps'] ?? '').toString().isNotEmpty))
        goals
            .map(
              (g) =>
                  "${g['bodyweight'] == true ? '맨몸' : "${g['weight'] ?? '—'} ${g['unit'] ?? ''}"} × ${g['reps'] ?? '—'}",
            )
            .join(' / '),
      if (names.isNotEmpty) names.join(' · '),
    ].join('\n');
  }

  String _progress(Json e) {
    final status = e['status'] as Json;
    final latest = e['latest'] as Json?;
    return [
      [
        e['display_name'] ?? e['name'],
        e['equipment_label'],
        status['label'],
      ].whereType<String>().where((v) => v.isNotEmpty).join(' · '),
      if (latest != null)
        "${latest['date']} · ${latest['weights']} · ${latest['reps']}회",
      if ((status['detail'] ?? '') != '') status['detail'],
    ].join('\n');
  }

  String _read(dynamic result) {
    if (result is List) {
      return objects(result)
          .map((row) => _progress(row['exercise'] as Json))
          .join('\n\n');
    }
    if (result is! Json) throw const FormatException();
    if (result['exercise'] is Json)
      return _progress(result['exercise'] as Json);
    if (result['routines'] is List) {
      return [
        if (result['date'] != null) "오늘의 운동 · ${result['date']}",
        for (final r in objects(result['routines']))
          [
            r['label'] ?? r['id'],
            if (r['last_workout_status'] == 'recorded')
              "마지막 운동 ${r['last_workout_date']}",
            if (r['last_workout_status'] == 'no_history') '기록 없음',
            if (r['last_workout_status'] == 'lookup_failed') '마지막 운동 조회 실패',
            ...objects(r['exercises']).map(_plan),
          ].join('\n'),
      ].join('\n\n');
    }
    if (result['exercises'] is List) {
      return [
        result['label'] ?? result['routine'],
        ...objects(result['exercises']).map(_plan),
      ].join('\n');
    }
    throw const FormatException('잘못된 운동 응답');
  }

  @override
  Widget build(BuildContext context) {
    final preview = proposal;
    return PopScope(
      canPop: !busy && !uncertain,
      child: Scaffold(
        appBar: AppBar(title: const Text('AI 채팅')),
        body: SafeArea(
          child: Column(
            children: [
              Expanded(
                child: ListView(
                  controller: scroll,
                  padding: const EdgeInsets.all(14),
                  children: [
                    const Text('합성 응답 · 로컬 운동 자료로 요청을 검증합니다.'),
                    for (final m in messages)
                      Card(
                        child: ListTile(
                          title: Text(m.user ? '내 요청' : '합성 응답'),
                          subtitle: Text(m.text),
                        ),
                      ),
                    if (preview != null)
                      Card(
                        child: Padding(
                          padding: const EdgeInsets.all(12),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                '루틴 변경 미리보기',
                                style: Theme.of(context).textTheme.titleMedium,
                              ),
                              for (final line in preview.changes) Text(line),
                              if (preview.warnings.isNotEmpty)
                                ExpansionTile(
                                  title: const Text('확인할 사항'),
                                  children: [
                                    for (final line in preview.warnings)
                                      ListTile(title: Text(line)),
                                  ],
                                ),
                              Wrap(
                                spacing: 8,
                                children: [
                                  FilledButton(
                                    onPressed: busy ? null : _confirm,
                                    child: const Text('변경 승인'),
                                  ),
                                  OutlinedButton(
                                    onPressed: busy || uncertain
                                        ? null
                                        : () => setState(() {
                                            proposal = null;
                                            notice = '변경 제안을 취소했습니다.';
                                          }),
                                    child: const Text('취소'),
                                  ),
                                ],
                              ),
                            ],
                          ),
                        ),
                      ),
                    if (notice.isNotEmpty)
                      Semantics(liveRegion: true, child: Text(notice)),
                    if (busy) const LinearProgressIndicator(),
                  ],
                ),
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(12, 0, 12, 8),
                child: Row(
                  children: [
                    Expanded(
                      child: TextField(
                        controller: input,
                        enabled: !busy && preview == null,
                        minLines: 1,
                        maxLines: 2,
                        maxLength: 1000,
                        decoration: const InputDecoration(
                          labelText: '운동 요청',
                          hintText: '오늘 운동 루틴 목록을 보여 줘.',
                        ),
                      ),
                    ),
                    IconButton(
                      tooltip: '보내기',
                      onPressed: busy || preview != null ? null : _send,
                      icon: const Icon(Icons.send),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
