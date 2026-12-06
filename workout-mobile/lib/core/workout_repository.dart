import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

typedef Json = Map<String, dynamic>;

abstract interface class WorkoutRepository {
  Future<Json> get(String path, [Map<String, String>? query]);
  Future<Json> post(String path, Json body);
}

class WorkoutApiException implements Exception {
  const WorkoutApiException(
    this.message, {
    this.status,
    this.code,
    this.body = const {},
  });
  final String message;
  final int? status;
  final String? code;
  final Json body;

  @override
  String toString() => message;
}

extension WorkoutTools on WorkoutRepository {
  Future<Json> tool(String name, [Json arguments = const {}]) async {
    final response = await post('/api/tool', {
      'name': name,
      'arguments': arguments,
    });
    final content = response['structuredContent'];
    if (response['isError'] == true || content is! Json) {
      throw const WorkoutApiException('운동 도구의 응답을 읽을 수 없습니다.');
    }
    final result = content['result'] ?? content;
    if (result is! Json) {
      throw const WorkoutApiException('운동 도구 결과 형식이 올바르지 않습니다.');
    }
    if (result['state'] == 'error') {
      throw WorkoutApiException(
        result['error']?.toString() ?? '운동 요청에 실패했습니다.',
        body: result,
      );
    }
    return result;
  }
}

/// This transport only connects debug builds to the isolated local adapter.
class LocalWorkoutRepository implements WorkoutRepository {
  LocalWorkoutRepository({required this.base, required http.Client client})
    : _client = client {
    if (!kDebugMode ||
        base.scheme != 'http' ||
        !const {'127.0.0.1', '10.0.2.2', '::1'}.contains(base.host) ||
        base.userInfo.isNotEmpty ||
        base.hasQuery ||
        base.hasFragment ||
        (base.path.isNotEmpty && base.path != '/')) {
      throw ArgumentError('합성 개발 서버의 로컬 HTTP 주소가 필요합니다.');
    }
  }

  final Uri base;
  final http.Client _client;

  @override
  Future<Json> get(String path, [Map<String, String>? query]) =>
      _request('GET', path, query: query);

  @override
  Future<Json> post(String path, Json body) =>
      _request('POST', path, body: body);

  Future<Json> _request(
    String method,
    String path, {
    Map<String, String>? query,
    Json? body,
  }) async {
    final endpoint = Uri.parse(path);
    if (!path.startsWith('/') ||
        endpoint.hasAuthority ||
        endpoint.hasScheme ||
        endpoint.hasFragment ||
        endpoint.pathSegments.contains('..')) {
      throw ArgumentError.value(path, 'path');
    }
    final url = base.resolveUri(endpoint);
    final request =
        http.Request(
            method,
            query == null ? url : url.replace(queryParameters: query),
          )
          ..followRedirects = false
          ..headers['Accept'] = 'application/json';
    if (body != null) {
      request.headers['Content-Type'] = 'application/json; charset=utf-8';
      request.bodyBytes = utf8.encode(jsonEncode(body));
    }
    try {
      final response = await _client
          .send(request)
          .then(http.Response.fromStream)
          .timeout(const Duration(seconds: 45));
      final ok = response.statusCode >= 200 && response.statusCode < 300;
      Object? decoded;
      try {
        decoded = jsonDecode(utf8.decode(response.bodyBytes));
      } on FormatException {
        throw WorkoutApiException(
          '개발 서버 응답을 읽을 수 없습니다.',
          status: response.statusCode,
        );
      }
      if (decoded is! Json) {
        throw WorkoutApiException(
          '개발 서버 응답 형식이 올바르지 않습니다.',
          status: response.statusCode,
        );
      }
      if (!ok || decoded['state'] == 'error') {
        final error = decoded['error']?.toString();
        throw WorkoutApiException(
          error ?? '개발 서버 요청 실패 (${response.statusCode})',
          status: response.statusCode,
          code: error,
          body: decoded,
        );
      }
      return decoded;
    } on TimeoutException {
      throw const WorkoutApiException('응답 시간이 초과되었습니다. 연결을 확인해 주세요.');
    } on http.ClientException {
      throw const WorkoutApiException('개발 서버에 연결하지 못했습니다. 서버 실행 상태를 확인해 주세요.');
    }
  }
}
