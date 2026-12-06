import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:workout_mobile/core/workout_repository.dart';

void main() {
  final local = Uri.parse('http://127.0.0.1:8765');

  test('기본 주소는 로컬 개발 어댑터만 허용한다', () {
    for (final url in [
      'https://example.org',
      'http://127.0.0.1.example.org',
      'http://user@127.0.0.1',
    ]) {
      expect(
        () => LocalWorkoutRepository(
          base: Uri.parse(url),
          client: MockClient(
            (_) async => throw StateError('unexpected request'),
          ),
        ),
        throwsArgumentError,
      );
    }
  });

  test('도구 호출은 JSON을 전송하고 한글 결과를 복원한다', () async {
    final repository = LocalWorkoutRepository(
      base: local,
      client: MockClient((request) async {
        expect(request.url, local.resolve('/api/tool'));
        expect(request.method, 'POST');
        expect(request.followRedirects, isFalse);
        expect(jsonDecode(request.body)['arguments']['routine'], 'PUSH A');
        return http.Response.bytes(
          utf8.encode('{"structuredContent":{"label":"운동 기록"}}'),
          200,
        );
      }),
    );
    expect(
      (await repository.tool('get_routine', {'routine': 'PUSH A'}))['label'],
      '운동 기록',
    );
    await expectLater(repository.get('//example.org/'), throwsArgumentError);
  });

  test('충돌 응답은 상태와 오류 코드를 보존한다', () async {
    final repository = LocalWorkoutRepository(
      base: local,
      client: MockClient(
        (_) async =>
            http.Response('{"state":"error","error":"stale_proposal"}', 409),
      ),
    );
    await expectLater(
      repository.post('/api/agent/confirm', {}),
      throwsA(
        isA<WorkoutApiException>()
            .having((e) => e.status, 'status', 409)
            .having((e) => e.code, 'code', 'stale_proposal'),
      ),
    );
  });
}
