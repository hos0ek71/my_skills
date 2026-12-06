import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';

import 'core/workout_repository.dart';
import 'features/progress/progress_screen.dart';
import 'features/review/review_screen.dart';
import 'features/routines/routines_screen.dart';
import 'features/workout/workout_screen.dart';

void main() {
  if (!kDebugMode) {
    runApp(
      const MaterialApp(
        home: Scaffold(body: Center(child: Text('로컬 개발 빌드가 필요합니다.'))),
      ),
    );
    return;
  }
  const configured = String.fromEnvironment('WORKOUT_DEV_URL');
  final android = !kIsWeb && defaultTargetPlatform == TargetPlatform.android;
  final base = configured.isEmpty
      ? 'http://${android ? '10.0.2.2' : '127.0.0.1'}:8765'
      : configured;
  runApp(
    WorkoutApp(
      repository: LocalWorkoutRepository(
        base: Uri.parse(base),
        client: http.Client(),
      ),
    ),
  );
}

ThemeData _theme(Brightness brightness) {
  final dark = brightness == Brightness.dark;
  final accent = dark ? const Color(0xff4caa86) : const Color(0xff176c52);
  final background = dark ? const Color(0xff181a1c) : Colors.white;
  final line = dark ? const Color(0xff42484d) : const Color(0xffdce0e4);
  final scheme = ColorScheme.fromSeed(seedColor: accent, brightness: brightness)
      .copyWith(
        primary: accent,
        surface: background,
        outlineVariant: line,
        onSurface: dark ? const Color(0xfff3f5f6) : const Color(0xff182027),
        surfaceContainerLow: dark
            ? const Color(0xff24272a)
            : const Color(0xfff6f7f8),
      );
  final buttonShape = RoundedRectangleBorder(
    borderRadius: BorderRadius.circular(9),
  );
  return ThemeData(
    colorScheme: scheme,
    scaffoldBackgroundColor: background,
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(shape: buttonShape),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        foregroundColor: scheme.onSurface,
        side: BorderSide(color: line),
        shape: buttonShape,
      ),
    ),
    cardTheme: CardThemeData(
      color: background,
      elevation: 0,
      shape: RoundedRectangleBorder(
        side: BorderSide(color: line),
        borderRadius: BorderRadius.circular(14),
      ),
    ),
    inputDecorationTheme: InputDecorationThemeData(
      border: OutlineInputBorder(borderRadius: BorderRadius.circular(8)),
    ),
  );
}

class WorkoutApp extends StatelessWidget {
  const WorkoutApp({super.key, required this.repository});
  final WorkoutRepository repository;

  @override
  Widget build(BuildContext context) => MaterialApp(
    title: '운동 기록',
    debugShowCheckedModeBanner: false,
    theme: _theme(Brightness.light),
    darkTheme: _theme(Brightness.dark),
    locale: const Locale('ko'),
    supportedLocales: const [Locale('ko')],
    localizationsDelegates: GlobalMaterialLocalizations.delegates,
    home: _WorkoutHome(repository: repository),
  );
}

class _WorkoutHome extends StatefulWidget {
  const _WorkoutHome({required this.repository});
  final WorkoutRepository repository;

  @override
  State<_WorkoutHome> createState() => _WorkoutHomeState();
}

class _WorkoutHomeState extends State<_WorkoutHome> {
  final _workout = GlobalKey<WorkoutScreenState>();
  Json? _status;
  String? _connectionError;
  bool _connecting = false;
  int _tab = 0;
  bool _changing = false;
  final _visited = {0};
  int _progressVersion = 0;
  int _routinesVersion = 0;
  int _reviewVersion = 0;

  @override
  void initState() {
    super.initState();
    unawaited(_connect());
  }

  Future<void> _connect() async {
    if (_connecting) return;
    setState(() {
      _connecting = true;
      _connectionError = null;
    });
    try {
      final status = await widget.repository.get('/dev/status');
      if (status['synthetic'] != true) {
        throw const WorkoutApiException('합성 개발 서버인지 확인할 수 없습니다.');
      }
      if (mounted) setState(() => _status = status);
    } catch (error) {
      if (mounted) setState(() => _connectionError = error.toString());
    } finally {
      _connecting = false;
    }
  }

  Future<bool> _flush() async =>
      await _workout.currentState?.flushBeforeLeave() ?? true;

  Future<void> _navigate(int next) async {
    if (next == _tab || _changing) return;
    _changing = true;
    try {
      if (_tab == 0 && !await _flush()) return;
      if (!mounted) return;
      FocusManager.instance.primaryFocus?.unfocus();
      setState(() {
        _visited.add(next);
        _tab = next;
        if (next == 1) _progressVersion++;
      });
    } finally {
      _changing = false;
    }
  }

  void _routineChanged() {
    final state = _workout.currentState;
    if (state != null) unawaited(state.refreshAfterRoutineChange());
    setState(() {
      if (_tab != 2) _routinesVersion++;
      if (_tab != 3) _reviewVersion++;
    });
  }

  @override
  Widget build(BuildContext context) {
    final status = _status;
    final ready = status != null;
    final hasReview =
        status?['review'] == true || status?['chat'] == 'synthetic';
    final titles = ['운동 기록', '진행 상황', '루틴 관리', if (hasReview) '루틴 점검'];
    return Scaffold(
      appBar: AppBar(
        title: Text(titles[_tab]),
        actions: const [
          Padding(padding: EdgeInsets.only(right: 16), child: Text('합성 데이터')),
        ],
      ),
      body: SafeArea(
        child: Align(
          alignment: Alignment.topCenter,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 680),
            child: ready
                ? IndexedStack(
                    index: _tab,
                    sizing: StackFit.expand,
                    children: [
                      WorkoutScreen(
                        key: _workout,
                        repository: widget.repository,
                      ),
                      if (_visited.contains(1))
                        ProgressScreen(
                          key: ValueKey('progress-$_progressVersion'),
                          repository: widget.repository,
                        )
                      else
                        const SizedBox.shrink(),
                      if (_visited.contains(2))
                        RoutinesScreen(
                          key: ValueKey('routines-$_routinesVersion'),
                          repository: widget.repository,
                          beforeApply: _flush,
                          onApplied: _routineChanged,
                        )
                      else
                        const SizedBox.shrink(),
                      if (_visited.contains(3))
                        ReviewScreen(
                          key: ValueKey('review-$_reviewVersion'),
                          repository: widget.repository,
                          beforeApply: _flush,
                          onApplied: _routineChanged,
                        )
                      else
                        const SizedBox.shrink(),
                    ],
                  )
                : Center(
                    child: _connectionError != null
                        ? Padding(
                            padding: const EdgeInsets.all(16),
                            child: Column(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Text(
                                  _connectionError!,
                                  textAlign: TextAlign.center,
                                ),
                                TextButton(
                                  onPressed: _connect,
                                  child: const Text('다시 연결'),
                                ),
                              ],
                            ),
                          )
                        : const CircularProgressIndicator(),
                  ),
          ),
        ),
      ),
      bottomNavigationBar: ready
          ? NavigationBar(
              selectedIndex: _tab,
              onDestinationSelected: _navigate,
              destinations: [
                const NavigationDestination(
                  icon: Icon(Icons.fitness_center),
                  label: '기록',
                ),
                const NavigationDestination(
                  icon: Icon(Icons.show_chart),
                  label: '진행',
                ),
                const NavigationDestination(
                  icon: Icon(Icons.list_alt),
                  label: '루틴',
                ),
                if (hasReview)
                  const NavigationDestination(
                    icon: Icon(Icons.fact_check_outlined),
                    label: '점검',
                  ),
              ],
            )
          : null,
    );
  }
}
