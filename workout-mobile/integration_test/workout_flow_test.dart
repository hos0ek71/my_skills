import 'package:flutter/foundation.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:integration_test/integration_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:workout_mobile/core/workout_repository.dart';
import 'package:workout_mobile/main.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('새 합성 서버에서 운동 선택, 미리보기, 확정 저장, 이력 조회', (tester) async {
    final android = defaultTargetPlatform == TargetPlatform.android;
    const configured = String.fromEnvironment('WORKOUT_DEV_URL');
    final endpoint = configured.isEmpty
        ? Uri.http(android ? '10.0.2.2:8765' : '127.0.0.1:8765')
        : Uri.parse(configured);
    final client = http.Client();
    addTearDown(client.close);
    final repository = LocalWorkoutRepository(base: endpoint, client: client);
    final status = await repository.get('/dev/status');
    expect(status['synthetic'], isTrue);
    final choice = await repository.tool('open_workout');
    final plan = await repository.tool('get_routine', {'routine': 'PUSH A'});
    final today = choice['date'];
    final exercise = plan['exercises'].first['name'] as String;
    expect(
      plan['exercises'].first['history']['date'],
      isNot(today),
      reason: '이 테스트는 새 합성 서버에서 한 번 실행합니다.',
    );

    await tester.pumpWidget(WorkoutApp(repository: repository));
    await tester.pumpAndSettle();
    await tester.tap(find.text(plan['label'] as String));
    await tester.pumpAndSettle();
    final checkbox = find.byWidgetPredicate(
      (w) => w is Checkbox && w.semanticLabel == '$exercise 완료',
    );
    await tester.ensureVisible(checkbox);
    await tester.tap(checkbox);
    await tester.pumpAndSettle();

    Future<void> press(String label) async {
      final button = find.widgetWithText(FilledButton, label);
      await tester.scrollUntilVisible(
        button,
        350,
        scrollable: find.byType(Scrollable).first,
        maxScrolls: 120,
      );
      await tester.ensureVisible(button);
      await tester.tap(button);
      await tester.pumpAndSettle();
    }

    await press('저장 검증 및 미리보기');
    final before = await repository.tool('get_routine', {'routine': 'PUSH A'});
    expect(before['exercises'].first['history']['date'], isNot(today));
    await press('확인 · 운동 기록 저장');
    final after = await repository.tool('get_routine', {'routine': 'PUSH A'});
    expect(after['exercises'].first['history']['date'], today);
    await tester.tap(find.text('진행'));
    await tester.pumpAndSettle();
    expect(find.text(exercise), findsWidgets);
  });
}
