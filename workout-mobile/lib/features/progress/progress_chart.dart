import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

typedef SessionRecord = Map<String, dynamic>;

/// The service supplies each weight as a display string for the target sets.
/// Plot the first set as entered, without comparing unlike units or estimating
/// missing weights. The workout service owns segment and status classification.
({double value, String unit})? firstSetWeight(String text) {
  final parts = text.trim().split(RegExp(r'\s*/\s*'));
  final weight = RegExp(r'^(\d+(?:\.\d+)?)(?:\s+(?:kg|lb))?$')
      .firstMatch(parts.first);
  if (weight == null) return null;
  final unit = RegExp(r'\s+(kg|lb)$').firstMatch(text)?.group(1) ?? '';
  return (value: double.parse(weight.group(1)!), unit: unit);
}

class ProgressChart extends StatefulWidget {
  const ProgressChart({super.key, required this.sessions});

  final List<SessionRecord> sessions;

  @override
  State<ProgressChart> createState() => _ProgressChartState();
}

class _ProgressChartState extends State<ProgressChart> {
  String metric = 'total';

  @override
  Widget build(BuildContext context) {
    final weights = [
      for (final day in widget.sessions)
        firstSetWeight(day['weights'] as String),
    ];
    final labels = {
      'total': '목표 세트 총 반복수 (회)',
      'volume': '운동량 (kg × 회)',
      for (final value in weights.nonNulls)
        'weight/${value.unit}':
            '첫 세트 중량 (${value.unit.isEmpty ? '단위 미기록' : value.unit})',
    };
    final selected = labels.containsKey(metric) ? metric : 'total';
    final points = <double?>[];
    for (var i = 0; i < widget.sessions.length; i++) {
      if (selected.startsWith('weight/')) {
        final weight = weights[i];
        points.add(
          weight != null && 'weight/${weight.unit}' == selected
              ? weight.value
              : null,
        );
      } else {
        points.add((widget.sessions[i][selected] as num?)?.toDouble());
      }
    }
    final values = points.nonNulls;
    final color = Theme.of(context).colorScheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        DropdownButton<String>(
          value: selected,
          isExpanded: true,
          items: labels.entries
              .map(
                (entry) => DropdownMenuItem(
                  value: entry.key,
                  child: Text(entry.value),
                ),
              )
              .toList(),
          onChanged: (value) {
            if (value != null) setState(() => metric = value);
          },
        ),
        if (values.isEmpty)
          const Padding(
            padding: EdgeInsets.symmetric(vertical: 16),
            child: Text('표시할 측정값이 없습니다.'),
          )
        else ...[
          Semantics(
            image: true,
            label:
                '${labels[selected]} · 최솟값 ${values.reduce(math.min)} · 최댓값 ${values.reduce(math.max)}',
            child: SizedBox(
              height: 140,
              child: CustomPaint(
                painter: _SeriesPainter(
                  points,
                  widget.sessions,
                  color.primary,
                  color.outlineVariant,
                  color.surface,
                  color.onSurfaceVariant,
                ),
              ),
            ),
          ),
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text(widget.sessions.first['date'] as String),
              if (widget.sessions.length > 1)
                Text(widget.sessions.last['date'] as String),
            ],
          ),
          const Text('같은 비교 구간만 선으로 연결합니다. 빈 점은 비교 제외, ▲는 증량 달성입니다.'),
        ],
      ],
    );
  }
}

class _SeriesPainter extends CustomPainter {
  _SeriesPainter(
    this.points,
    this.sessions,
    this.accent,
    this.grid,
    this.background,
    this.text,
  );

  final List<double?> points;
  final List<SessionRecord> sessions;
  final Color accent, grid, background, text;

  @override
  void paint(Canvas canvas, Size size) {
    final low = points.nonNulls.reduce(math.min);
    final high = points.nonNulls.reduce(math.max);
    final labels = [
      for (final v in {high, low})
        TextPainter(
          text: TextSpan(
            text: v.toStringAsFixed(v == v.roundToDouble() ? 0 : 1),
            style: TextStyle(fontSize: 11, color: text),
          ),
          textDirection: TextDirection.ltr,
        )..layout(),
    ];
    final left =
        labels.fold<double>(0.0, (w, label) => math.max(w, label.width)) + 8;
    const top = 15.0;
    final bottom = size.height - 8;
    final right = math.max(left, size.width - 6);
    double y(double v) => high == low
        ? (top + bottom) / 2
        : bottom - (v - low) / (high - low) * (bottom - top);
    final line = Paint()..strokeWidth = 2;
    for (var i = 0; i < labels.length; i++) {
      final h = y(i == 0 ? high : low);
      labels[i].paint(canvas, Offset(0, h - labels[i].height / 2));
      labels[i].dispose();
      canvas.drawLine(Offset(left, h), Offset(right, h), line..color = grid);
    }
    Offset? previous;
    int? segment;
    for (var i = 0; i < points.length; i++) {
      final value = points[i];
      if (value == null) {
        previous = null;
        continue;
      }
      final x = points.length == 1
          ? (left + right) / 2
          : left + i * (right - left) / (points.length - 1);
      final point = Offset(x, y(value));
      final row = sessions[i];
      final nextSegment = row['segment'] as int?;
      final included = nextSegment != null && row['excluded'] == null;
      if (included && segment == nextSegment && previous != null) {
        canvas.drawLine(previous, point, line..color = accent);
      }
      canvas.drawCircle(point, 4, Paint()..color = accent);
      if (!included) {
        canvas.drawCircle(point, 2.5, Paint()..color = background);
      } else {
        previous = point;
        segment = nextSegment;
      }
      if (row['event'] == 'weight_up') {
        canvas.drawPath(
          Path()
            ..moveTo(x, point.dy - 13)
            ..lineTo(x + 4, point.dy - 6)
            ..lineTo(x - 4, point.dy - 6)
            ..close(),
          Paint()..color = accent,
        );
      }
    }
  }

  @override
  bool shouldRepaint(_SeriesPainter old) =>
      old.points != points ||
      old.sessions != sessions ||
      old.accent != accent ||
      old.grid != grid ||
      old.background != background ||
      old.text != text;
}

class ProgressSparkline extends StatelessWidget {
  const ProgressSparkline({super.key, required this.values});
  final List<num> values;

  @override
  Widget build(BuildContext context) => Semantics(
    label: '최근 비교 구간 총 반복수 ${values.join(', ')}회',
    child: SizedBox(
      width: 96,
      height: 24,
      child: CustomPaint(
        painter: _SparkPainter(values, Theme.of(context).colorScheme.primary),
      ),
    ),
  );
}

class _SparkPainter extends CustomPainter {
  _SparkPainter(this.values, this.color);
  final List<num> values;
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    if (values.isEmpty) return;
    final low = values.reduce(math.min);
    final span = values.reduce(math.max) - low;
    final brush = Paint()
      ..color = color
      ..strokeWidth = 2;
    Offset? last;
    for (var i = 0; i < values.length; i++) {
      final x = values.length == 1
          ? size.width / 2
          : 3.0 + i * (size.width - 6) / (values.length - 1);
      final y = span == 0
          ? size.height / 2
          : size.height - 3 - (values[i] - low) / span * (size.height - 6);
      final point = Offset(x, y);
      if (last != null) canvas.drawLine(last, point, brush);
      last = point;
    }
    if (last != null) canvas.drawCircle(last, 2.5, brush);
  }

  @override
  bool shouldRepaint(_SparkPainter old) =>
      values != old.values || color != old.color;
}
