import 'package:flutter_test/flutter_test.dart';
import 'package:workout_mobile/core/workout_repository.dart';
import 'package:workout_mobile/main.dart';

class _Adapter implements WorkoutRepository {
  bool synthetic = false;
  bool online = true;
  final tools = <String>[];

  @override
  Future<Json> get(String path, [Map<String, String>? query]) async {
    expect(path, '/dev/status');
    if (!online) throw const WorkoutApiException('연결 실패');
    return {'synthetic': synthetic, 'review': false, 'chat': 'disabled'};
  }

  @override
  Future<Json> post(String path, Json body) async {
    expect(path, '/api/tool');
    tools.add(body['name'] as String);
    return {
      'structuredContent': {'date': '2026-03-01', 'routines': []},
    };
  }
}

void main() {
  testWidgets('합성 서버 확인 전에는 도구를 호출하지 않으며 재연결할 수 있다', (tester) async {
    final repository = _Adapter()..online = false;
    await tester.pumpWidget(WorkoutApp(repository: repository));
    await tester.pumpAndSettle();
    expect(find.text('연결 실패'), findsOneWidget);
    repository.online = true;
    await tester.tap(find.text('다시 연결'));
    await tester.pumpAndSettle();
    expect(repository.tools, isEmpty);
    expect(find.text('합성 개발 서버인지 확인할 수 없습니다.'), findsOneWidget);
    repository.synthetic = true;
    await tester.tap(find.text('다시 연결'));
    await tester.pumpAndSettle();
    expect(find.text('오늘은 어떤 운동을 할까?'), findsOneWidget);
    expect(repository.tools, ['open_workout']);
    expect(find.text('점검'), findsNothing);
  });
}
