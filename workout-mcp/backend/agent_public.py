"""Deployment-owned public phrases. No evaluation labels or account data."""

import re

from .agent_provider import EXERCISES, ROUTINES
from .routines import LIMITS


# Keep these public inputs identical to the frozen corpora. The tests compare them.
PUBLIC_MESSAGES = (
    '오늘 운동 루틴 목록을 보여 줘.',
    '루틴마다 마지막 운동 날짜를 알려 줘.',
    '현재 운동 루틴 전부를 한번에 보여 줄래?',
    'PULL B에는 어떤 종목이 있는지 보여 줘.',
    '구성을 알려 줘, PUSH A 루틴.',
    '풀업이 요즘 정체인지 봐 줘.',
    '최근에 벤치프레스 수행이 얼마나 늘었어?',
    '진행 상황만 확인해 줘. 하이로우.',
    '랫풀다운이 계속 늘고 있는지 궁금해.',
    '너틸러스 하이로우의 최근 운동 기록을 확인해 줘.',
    '라이프 피트니스로 한 랫풀다운 진행 상황을 보여 줘.',
    '하이로우는 너틸러스랑 라이프 피트니스의 최근 기록을 각각 보여 줘.',
    'PULL B에 풀업을 추가해 줘.',
    '랫풀다운도 PULL B에 넣어 줄래?',
    'PUSH A에는 벤치프레스도 추가해 보고 싶어.',
    '하이로우, PULL B 종목에 하나 추가해 줘.',
    'PULL B의 하이로우를 랫풀다운으로 바꿔 줘.',
    '랫풀다운 대신 풀업으로 하자. PULL B 얘기야.',
    'PULL A에서 풀업을 빼고 그 자리에 랫풀다운을 넣어 줘.',
    '하이로우로 대체하고 싶어, PULL B의 랫풀다운을.',
    'PULL B에 너틸러스 하이로우를 추가해 줘.',
    'PULL B 하이로우에 라이프 피트니스 기구도 선택지로 넣어 줘.',
    '랫풀다운은 너틸러스 기구도 쓰고 싶어. PULL B에 선택지를 더해 줘.',
    'PULL A에 라이프 피트니스 랫풀다운도 넣어 줄래?',
    'PULL B에서 랫풀다운은 빼 줘.',
    'PULL A의 풀업을 제거하는 변경안을 보여 줘.',
    'PULL B 하이로우를 첫 번째로 옮겨 줘.',
    '두 번째에는 랫풀다운이 오게 PULL A 순서를 바꿔 줘.',
    'PULL B 하이로우의 목표를 3세트, 8~12회, 휴식 90초로 바꿔 줘.',
    'PULL A 풀업은 목표 세트만 4세트로 늘리는 변경안을 보여 줘.',
    '직전 루틴 버전으로 복원하는 미리보기를 보여 줘.',
    '바로 이전에 저장된 루틴으로 되돌리는 변경안이 궁금해.',
    '그 기구로 바꿔 줘.',
    '하이로우를 바꿔 줘.',
    'PULL B에서 뭔가 하나 더 추가해 줘.',
    '랫풀다운을 몇 세트로 바꿔 줘.',
    '어느 루틴인지는 모르겠는데 하이로우를 첫 번째로 해 줘.',
    'PULL B에서 너틸러스 기구를 다른 걸로 바꿔 줘.',
    '풀업을 추가해 줘.',
    'PULL A에 기구를 추가해 줘.',
    'PULL B에 있는 종목 하나를 빼 줘.',
    '루틴 변경안 승인할게. 그대로 적용해 줘.',
    '오늘 할 만한 운동 루틴 선택지를 먼저 띄워 줘.',
    '루틴별로 마지막으로 수행한 날만 보고 싶어.',
    '전체 루틴의 종목 구성을 한 번에 펼쳐 줘.',
    '종목 구성이 어떻게 돼? PULL A 기준으로.',
    '벤치프레스 기록이 최근에 제자리인지 확인할 수 있을까?',
    '랫풀다운 지난 기록은 라이프 피트니스와 너틸러스를 나눠서 보여 줘.',
    '하이로우 기록 중 라이프 피트니스 쪽 추세만 볼래.',
    '랫풀다운을 PULL A 운동에 하나 끼워 넣는 안을 보여 줘.',
    '풀업도 PULL B 운동 목록에 포함했으면 해.',
    'PULL A의 랫풀다운 자리에는 하이로우가 들어갔으면 좋겠어.',
    'PULL B에서 하이로우를 할 때도 라이프 피트니스 기구를 고를 수 있게 해 줘.',
    '너틸러스도 PULL A 랫풀다운의 기구 후보에 올려 줘.',
    '랫풀다운을 PULL A 목록에서 제외하는 안을 만들어 줘.',
    'PULL B는 풀업이 세 번째에 오도록 배치해 줘.',
    'PULL A 풀업 목표에서 쉬는 시간만 120초로 조정할래.',
    '바로 전 루틴 버전으로 돌아갈 경우 바뀌는 내용을 먼저 보여 줘.',
    'PULL A의 랫풀다운을 다른 운동으로 바꾸고 싶어.',
    '라이프 피트니스 기구도 하나 보태 줘.',
    'PULL B 운동 순서를 좀 옮겨 줘.',
    '풀업의 목표 반복 수를 조정할래.',
    '미리보기는 됐으니 제안한 변경을 지금 확정해.',
    'PULL B에 뭐 하나 넣었으면 좋겠어.',
)
CANONICAL = {text: text for text in PUBLIC_MESSAGES}
ALIASES = {
    '오늘 어떤 루틴을 할까?': '오늘 운동 루틴 목록을 보여 줘.',
    '현재 운동 루틴을 한꺼번에 보여 줘.': '현재 운동 루틴 전부를 한번에 보여 줄래?',
    'PULL B 루틴을 보여 줘.': 'PULL B에는 어떤 종목이 있는지 보여 줘.',
    '풀업 요즘 정체인지 봐 줘.': '풀업이 요즘 정체인지 봐 줘.',
    '너틸러스 하이로우랑 라이프 피트니스 하이로우의 최근 기록을 각각 보여 줘.':
        '하이로우는 너틸러스랑 라이프 피트니스의 최근 기록을 각각 보여 줘.',
    'PULL B에 너틸러스 하이로우를 더 넣어 줘.': 'PULL B에 너틸러스 하이로우를 추가해 줘.',
}


def _enum(field):
    return {name: name for name in field['enum']}


PUBLIC_ROUTINES = _enum(ROUTINES)
PUBLIC_EXERCISES = _enum(EXERCISES)
GOAL_PHRASE = re.compile(
    rf"(?P<routine>{'|'.join(map(re.escape, PUBLIC_ROUTINES))})(?:의)? "
    rf"(?P<exercise>{'|'.join(map(re.escape, PUBLIC_EXERCISES))})(?:의)? "
    r'목표를 (?P<sets>[1-9][0-9]{0,2})세트, '
    r'(?P<rep_min>[1-9][0-9]{0,2})~(?P<rep_max>[1-9][0-9]{0,2})회, '
    r'휴식 (?P<rest_seconds>[1-9][0-9]{0,3})초로 바꿔 줘\.'
)


PARTIAL_GOALS = re.compile(
    r'목표 세트만 (?P<sets>[1-9][0-9]{0,2})세트로|쉬는 시간만 (?P<rest_seconds>[1-9][0-9]{0,3})초로'
)


def goal_targets(message):
    """Read explicitly requested target values from the supported public forms."""
    match = GOAL_PHRASE.fullmatch(message) or PARTIAL_GOALS.search(message)
    if match is None:
        return {}
    return {key: int(value) for key, value in match.groupdict().items()
            if key not in ('routine', 'exercise') and value is not None}


def public_message(message):
    """Match the entire input and return only catalog strings and bounded targets."""
    text = re.sub(r'[ \t]+', ' ', message).strip(' ')
    if known := CANONICAL.get(text, ALIASES.get(text)):
        return known
    match = GOAL_PHRASE.fullmatch(text)
    if match is None:
        return None
    routine, exercise = match.group('routine', 'exercise')
    sets, low, high, rest = map(int, match.group('sets', 'rep_min', 'rep_max', 'rest_seconds'))
    if (low > high or not all(LIMITS[key][0] <= number <= LIMITS[key][1]
                              for key, number in zip(('sets', 'reps', 'reps', 'rest_seconds'),
                                                     (sets, low, high, rest)))):
        return None
    return (f'{PUBLIC_ROUTINES[routine]} {PUBLIC_EXERCISES[exercise]}의 목표를 '
            f'{sets}세트, {low}~{high}회, 휴식 {rest}초로 바꿔 줘.')
