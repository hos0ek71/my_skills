#!/usr/bin/env python3
"""AI가 근거를 검토해 만든 항목 점수 JSON을 받아 총점·확인률을 계산한다."""
import argparse
import json
import math
from pathlib import Path
FACT={'job':30,'fit':20,'work':14,'growth':7,'commute':10,'benefits':7}
REVIEW={'review_work':6,'review_growth':3,'review_rating':3}

def validate_weights(weights):
    if (not isinstance(weights, dict) or set(weights) != set(FACT) | set(REVIEW)
            or any(type(weight) is not int or weight < 0 for weight in weights.values())
            or sum(weights.values()) != 100):
        raise ValueError('가중치는 9개 기본 키 각각의 0 이상 정수이며 합계가 100이어야 합니다.')
    return weights


def calculate(scores, penalty=0, weights=None):
    if set(scores)-set(FACT)-set(REVIEW): raise ValueError('알 수 없는 항목')
    if penalty not in (0,10): raise ValueError('감점은 0 또는 10')
    values={k:v for k,v in scores.items() if v is not None}
    for v in values.values():
        if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not 0<=v<=5:
            raise ValueError('점수는 0~5의 유한한 숫자 또는 null')
    weights = (FACT | REVIEW) if weights is None else validate_weights(weights)
    fw = sum(weights[k] for k in FACT if k in values)
    rw = sum(weights[k] for k in REVIEW if k in values)
    coverage = fw + rw
    if not fw: return dict(total=None,coverage=coverage,fact_coverage=0)
    baseline = sum(values[k] / 5 * weights[k] for k in FACT if k in values) / fw * 100
    # Missing reviews are neutral: only provided reviews take their fixed weight.
    total = baseline * (1 - rw / 100) + sum(values[k] / 5 * weights[k] for k in REVIEW if k in values) - penalty
    return dict(total=round(max(0,min(100,total)),1),coverage=coverage,fact_coverage=fw)

def main():
    p=argparse.ArgumentParser(); p.add_argument('json'); a=p.parse_args()
    rows=json.loads(Path(a.json).read_text(encoding='utf-8'))
    print(json.dumps([dict(row_id=r['row_id'],**calculate(r['scores'],r.get('penalty',0))) for r in rows],ensure_ascii=False,indent=2))
if __name__=='__main__': main()
