"""Create a local review, then compose only the chosen changes into one existing approval token."""

import json
from copy import deepcopy
from hashlib import sha256
from time import monotonic
from uuid import uuid4

from psycopg.types.json import Jsonb

from . import routines
from .agent_engine import REQUEST_SECONDS
from .neon_service import NeonWorkoutService
from .routine_review_store import ReviewError, ReviewStore, TransactionStore
from .workbook import Blocked


def _fingerprint(snapshot):
    # No raw records, private notes or inference state are copied into the report table.
    canonical = json.dumps(['routine-review-v1', snapshot], separators=(',', ':'), sort_keys=True)
    return sha256(canonical.encode()).hexdigest()


def _deadline(deadline):
    return deadline if deadline is not None else monotonic() + REQUEST_SECONDS


def _scope_candidates(candidates):
    ids = {c['id']: uuid4().hex for c in candidates}
    if len(ids) != len(candidates):
        raise ReviewError(503, 'invalid_review')
    result = []
    for candidate in candidates:
        scoped = {**candidate, 'id': ids[candidate['id']]}
        if candidate.get('requires'):
            try:
                scoped['requires'] = [ids[key] for key in candidate['requires']]
            except KeyError:
                raise ReviewError(503, 'invalid_review') from None
        result.append(scoped)
    return result


def _apply_selection(public, routine, patches):
    desired = deepcopy(public)
    rows = next(plan['exercises'] for plan in desired if plan['id'] == routine)
    by_name = {row['name']: row for row in rows}
    selected = {patch['id'] for patch in patches}
    edited = set()
    order_detail = []
    for patch in patches:
        name, kind = patch['exercise'], patch['kind']
        row = by_name.get(name)
        field = (None if kind == 'position' else name, kind)
        if row is None or field in edited or not set(patch.get('requires', ())) <= selected:
            raise ReviewError(409, 'review_selection_conflict')
        edited.add(field)
        before, after = patch['before'], patch['after']
        if kind == 'position':
            if type(after) is not int or not 1 <= after <= len(rows) or rows.index(row) + 1 != before:
                raise ReviewError(409, 'invalid_review_change')
            previous = ' → '.join(item['name'] for item in rows)
            rows.remove(row)
            rows.insert(after - 1, row)
            following = ' → '.join(item['name'] for item in rows)
            order_detail = [f'이전 순서 · {previous}', f'변경 순서 · {following}']
        elif kind == 'reps':
            if (before != [row['reps_min'], row['reps_max']] or not isinstance(after, list) or len(after) != 2
                    or not all(type(n) is int for n in after)):
                raise ReviewError(409, 'invalid_review_change')
            row['reps_min'], row['reps_max'] = after
        elif kind in ('sets', 'rest_seconds') and row[kind] == before and type(after) is int:
            row[kind] = after
        else:
            raise ReviewError(409, 'invalid_review_change')
    try:
        canonical = routines.validate(desired)
    except Blocked:
        raise ReviewError(409, 'invalid_review_change') from None
    if canonical != desired:
        raise ReviewError(409, 'unexpected_review_change')
    return desired, order_detail


class RoutineReviewService:
    def __init__(self, service, *, analyzer=None):
        self.store = ReviewStore(service.store)
        self.analyzer = analyzer

    def initialize(self):
        self.store.initialize()

    def analyze(self, routine, profile, *, deadline=None):
        limit = _deadline(deadline)
        with self.store.transaction(limit, read_only=True) as (connection, owner):
            snapshot = self.store.snapshot(connection, owner, routine)
        plans = {r['id']: r['exercises'] for r in snapshot['routines']}
        if not plans[routine] or any(rid not in plans for rid in profile.get('weekly_plan', ())):
            raise ReviewError(400, 'invalid_review_routine')
        if self.analyzer is None:
            from .routine_review_analysis import analyze
        else:
            analyze = self.analyzer
        report = analyze(snapshot, profile)
        scoped = _scope_candidates(report['candidates'])
        patches = [{k: c[k] for k in ('id', 'exercise', 'kind', 'before', 'after', 'requires') if k in c}
                   for c in scoped]
        aid = uuid4().hex
        with self.store.transaction(limit) as (connection, owner):
            # Keep an expired report for the remainder of its outstanding token's cancellation window.
            connection.execute("DELETE FROM workout_private_routine_reviews "
                               "WHERE owner=%s AND expires_at < clock_timestamp() - interval '15 minutes'", (owner,))
            connection.execute(
                'INSERT INTO workout_private_routine_reviews (owner,id,routine,fingerprint,candidates) '
                'VALUES (%s,%s,%s,%s,%s)', (owner, aid, routine, _fingerprint(snapshot), Jsonb(patches)),
            )
        return {**report, 'analysis_id': aid, 'candidates': scoped,
                'base_version': snapshot['base_version'], 'selection_revision': 0}

    def preview(self, analysis_id, selected_ids, selection_revision, *, deadline=None):
        if (not isinstance(selected_ids, list) or not all(isinstance(key, str) for key in selected_ids)
                or len(selected_ids) != len(set(selected_ids))):
            raise ReviewError(400, 'invalid_review_selection')
        return self._change(analysis_id, selection_revision, ['preview', sorted(selected_ids)], _deadline(deadline))

    def cancel(self, analysis_id, selection_revision, *, deadline=None):
        return self._change(analysis_id, selection_revision, ['cancel'], _deadline(deadline))

    def _change(self, analysis_id, revision, command, limit):
        if type(revision) is not int or revision < 0:
            raise ReviewError(400, 'invalid_review_revision')
        with self.store.transaction(limit) as (connection, owner):
            row = connection.execute(
                'SELECT routine,fingerprint,candidates,revision,last_command,last_response,expires_at>clock_timestamp() '
                'FROM workout_private_routine_reviews WHERE owner=%s AND id=%s',
                (owner, analysis_id),
            ).fetchone()
            if row is None:
                raise ReviewError(404, 'review_unavailable')
            routine, digest, choices, current, last, previous, fresh = row
            token = (previous or {}).get('result', {}).get('token')
            cancel = command[0] == 'cancel'
            if not fresh and not cancel:
                raise ReviewError(409, 'review_expired')
            retry = revision == current - 1 and command == last
            if revision != current and not retry:
                raise ReviewError(409, 'review_selection_conflict')
            if token:
                proposal = connection.execute(
                    "SELECT applied_version, base_version, created_at >= clock_timestamp() - interval '15 minutes' "
                    "FROM workout_private_routine_proposals WHERE owner=%s AND token=%s "
                    "AND summary->'_agent_proposal'='true'::jsonb "
                    "AND (summary->>'_agent_source'='review' OR "
                    "(applied_version IS NOT NULL AND NOT (summary ? '_agent_source')))",
                    (owner, token),
                ).fetchone()
                if proposal and proposal[0] is not None:
                    if cancel:
                        return {'state': 'applied', 'version': proposal[0], 'already_applied': True,
                                'selection_revision': current}
                    raise ReviewError(409, 'review_already_applied')
                if retry:
                    if not proposal or not proposal[2]:
                        raise ReviewError(409, 'review_expired')
                    if self.store.workout._current_routines(connection, owner)[0] != proposal[1]:
                        raise ReviewError(409, 'stale_review')
                    return previous
            if cancel:
                if retry:
                    return previous
                output = {'state': 'cancelled'}
            else:
                snapshot = self.store.snapshot(connection, owner, routine)
                if _fingerprint(snapshot) != digest:
                    raise ReviewError(409, 'stale_review')
                if retry:
                    return previous
                if token:
                    raise ReviewError(409, 'review_selection_locked')
                ids = set(command[1])
                patches = [c for c in choices if c['id'] in ids]
                if len(patches) != len(ids):
                    raise ReviewError(400, 'invalid_review_selection')
                output = self._preview(connection, snapshot, patches, limit)
            if token:
                connection.execute(
                    'DELETE FROM workout_private_routine_proposals WHERE owner=%s AND token=%s AND applied_version IS NULL',
                    (owner, token),
                )
            output['selection_revision'] = current + 1
            connection.execute(
                'UPDATE workout_private_routine_reviews SET revision=%s,last_command=%s,last_response=%s '
                'WHERE owner=%s AND id=%s',
                (current + 1, Jsonb(command), Jsonb(output), owner, analysis_id),
            )
            return output

    def _preview(self, connection, snapshot, patches, limit):
        version = snapshot['base_version']
        public = snapshot['routines']
        desired, order_lines = _apply_selection(public, snapshot['routine'], patches)
        if desired == public:
            return {'state': 'unchanged', 'result': {'base_version': version, 'lines': [], 'warnings': []}}
        bound = TransactionStore(self.store.workout, connection)
        try:
            result = NeonWorkoutService(bound).propose_routines(
                desired, expected_version=version, deadline=limit, agent_source='review')
        except Blocked:
            raise ReviewError(409, 'invalid_review_change') from None
        if result['state'] != 'proposed' or result['routines'] != desired:
            # Exiting this transaction rolls back any token the domain service just issued.
            raise ReviewError(409, 'unexpected_review_change')
        return {'state': 'awaiting_approval', 'result': {
            'token': result['token'], 'base_version': version, 'lines': result['lines'] + order_lines,
            'warnings': result['warnings'],
        }}
