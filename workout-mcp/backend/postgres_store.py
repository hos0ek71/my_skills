"""User-scoped drafts, confirmations and exercise history in PostgreSQL."""

import json
import os
from hashlib import sha256
from uuid import uuid4

import psycopg
from mcp.server.auth.middleware.auth_context import get_access_token
from psycopg.types.json import Jsonb

from . import routines as routine_rules
from .workbook import Blocked

STALE_ROUTINE = '루틴이 바뀌었습니다. 저장 미리보기를 다시 열어 주세요.'


class LastWorkoutLookupFailed(Blocked):
    """The routine list can still be used when only the date lookup fails."""


def owner_for(issuer, subject):
    """Stable row owner for one account: hash of the token issuer and subject."""
    identity = json.dumps([issuer, subject], separators=(',', ':')).encode('utf-8')
    return sha256(identity).hexdigest()


def owner_key():
    actor = get_access_token()
    issuer = actor.claims.get('iss') if actor and actor.claims else None
    if not issuer or not actor.subject:
        raise Blocked('운동 기록을 사용하려면 로그인하세요.')
    return owner_for(issuer, actor.subject)


class PostgresWorkoutStore:
    def __init__(self, dsn):
        self.dsn = dsn

    def connect(self):
        return psycopg.connect(self.dsn or os.environ['DATABASE_URL'], connect_timeout=8)

    def initialize(self):
        with self.connect() as connection:
            connection.execute('SELECT pg_advisory_xact_lock(87880001)')
            connection.execute(
                'CREATE TABLE IF NOT EXISTS workout_private_drafts ('
                'owner TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL, data TEXT NOT NULL, '
                'PRIMARY KEY (owner, id))'
            )

            connection.execute(
                'CREATE TABLE IF NOT EXISTS workout_private_records ('
                'owner TEXT NOT NULL, workout_date DATE NOT NULL, exercise TEXT NOT NULL, '
                'routine TEXT NOT NULL, memo TEXT NOT NULL, record JSONB NOT NULL, '
                'PRIMARY KEY (owner, workout_date, exercise))'
            )
            connection.execute(
                'CREATE INDEX IF NOT EXISTS workout_private_recent '
                'ON workout_private_records (owner, exercise, workout_date DESC)'
            )
            connection.execute(
                'CREATE TABLE IF NOT EXISTS workout_private_confirmations ('
                'owner TEXT NOT NULL, token TEXT NOT NULL, payload JSONB NOT NULL, '
                'result JSONB, created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP, '
                'PRIMARY KEY (owner, token))'
            )
            # Every applied routine change is a new version; version 0 is the file default (no row).
            connection.execute(
                'CREATE TABLE IF NOT EXISTS workout_private_routines ('
                'owner TEXT NOT NULL, version INTEGER NOT NULL, routines JSONB NOT NULL, note TEXT NOT NULL, '
                'created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY (owner, version))'
            )
            connection.execute(
                'CREATE TABLE IF NOT EXISTS workout_private_routine_proposals ('
                'owner TEXT NOT NULL, token TEXT NOT NULL, base_version INTEGER NOT NULL, routines JSONB NOT NULL, '
                'note TEXT NOT NULL, summary JSONB NOT NULL, applied_version INTEGER, '
                'created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY (owner, token))'
            )

    def read(self, draft_id):
        key = (owner_key(), draft_id)
        try:
            with self.connect() as connection:
                row = connection.execute(
                    'SELECT revision, data FROM workout_private_drafts WHERE owner=%s AND id=%s', key,
                ).fetchone()
        except psycopg.Error:
            raise Blocked('임시 기록 DB 조회 실패. 다시 시도하세요.') from None
        return {'id': draft_id, 'revision': row[0], 'data': json.loads(row[1])} if row else {
            'id': draft_id, 'revision': 0, 'data': None,
        }

    def save(self, draft_id, revision, encoded):
        key = (owner_key(), draft_id)
        try:
            with self.connect() as connection:
                if revision == 0:
                    changed = connection.execute(
                        'INSERT INTO workout_private_drafts (owner, id, revision, data) VALUES (%s, %s, 1, %s) '
                        'ON CONFLICT (owner, id) DO NOTHING RETURNING revision',
                        (*key, encoded),
                    ).fetchone()
                else:
                    changed = connection.execute(
                        'UPDATE workout_private_drafts SET revision=revision+1, data=%s '
                        'WHERE owner=%s AND id=%s AND revision=%s RETURNING revision',
                        (encoded, *key, revision),
                    ).fetchone()
                if not changed:
                    current = connection.execute(
                        'SELECT revision, data FROM workout_private_drafts WHERE owner=%s AND id=%s', key,
                    ).fetchone()
                    if current != (revision + 1, encoded):
                        raise Blocked('다른 화면에서 임시 기록 수정됨. 덮어쓰기 차단')
        except psycopg.Error:
            raise Blocked('임시 기록 DB 저장 실패. 다시 시도하세요.') from None
        return {'id': draft_id, 'revision': revision + 1}

    def latest(self, exercises):
        owner = owner_key()
        try:
            with self.connect() as connection:
                rows = connection.execute(
                    'SELECT DISTINCT ON (exercise) exercise, workout_date, record '
                    'FROM workout_private_records WHERE owner=%s AND exercise=ANY(%s) '
                    'ORDER BY exercise, workout_date DESC',
                    (owner, exercises),
                ).fetchall()
        except psycopg.Error:
            raise Blocked('확정 기록 DB 조회 실패. 다시 시도하세요.') from None
        return {name: {**record, 'date': day.isoformat()} for name, day, record in rows}

    def history(self, exercises):
        """All confirmed records for these exercises, oldest first."""
        rows = self._query(
            'SELECT exercise, workout_date, record FROM workout_private_records '
            'WHERE owner=%s AND exercise=ANY(%s) ORDER BY exercise, workout_date',
            (owner_key(), list(exercises)), '확정 기록 DB 조회 실패. 다시 시도하세요.',
        )
        result = {}
        for name, day, record in rows:
            result.setdefault(name, []).append({'date': day.isoformat(), 'record': record})
        return result

    def last_workout_dates(self, routine_ids, day):
        owner = owner_key()
        try:
            with self.connect() as connection:
                rows = connection.execute(
                    'SELECT routine, MAX(workout_date) FROM workout_private_records '
                    'WHERE owner=%s AND routine=ANY(%s) AND workout_date<=%s '
                    "AND record->>'source' IS DISTINCT FROM 'drive-import' "
                    'GROUP BY routine',
                    (owner, routine_ids, day),
                ).fetchall()
        except psycopg.Error:
            raise LastWorkoutLookupFailed('마지막 운동 날짜를 조회하지 못했습니다.') from None
        return dict(rows)

    def prepare(self, payload, routine_version):
        owner = owner_key()
        token = uuid4().hex
        try:
            with self.connect() as connection:
                self._lock_workout(connection, owner)
                current, _ = self._current_routines(connection, owner)
                if current != routine_version:
                    raise Blocked(STALE_ROUTINE)
                if not self._new_records(connection, owner, payload):
                    return {'state': 'duplicate', 'preview': payload, 'message': '이미 저장된 운동 기록입니다.'}
                connection.execute(
                    'INSERT INTO workout_private_confirmations (owner, token, payload) VALUES (%s,%s,%s)',
                    (owner, token, Jsonb(payload)),
                )
        except psycopg.Error:
            raise Blocked('저장 미리보기 DB 요청 실패. 다시 시도하세요.') from None
        return {'state': 'prepared', 'token': token, 'preview': payload}

    def commit(self, token):
        owner = owner_key()
        try:
            with self.connect() as connection:
                self._lock_workout(connection, owner)
                confirmation = connection.execute(
                    'SELECT payload, result, created_at >= CURRENT_TIMESTAMP - INTERVAL \'15 minutes\' '
                    'FROM workout_private_confirmations WHERE owner=%s AND token=%s',
                    (owner, token),
                ).fetchone()
                if confirmation is None:
                    raise Blocked('저장 확인 요청을 찾을 수 없습니다.')
                payload, previous, valid = confirmation
                if previous is not None:
                    return previous
                if not valid:
                    raise Blocked('확인 시간이 지났습니다. 저장 미리보기를 다시 열어 주세요.')

                _, current = self._current_routines(connection, owner)
                order = self._exercise_orders(current).get(payload['routine'])
                if order is None or any(record['name'] not in order for record in payload['records']):
                    raise Blocked(STALE_ROUTINE)
                records = self._new_records(connection, owner, payload)
                for record in records:
                    connection.execute(
                        'INSERT INTO workout_private_records '
                        '(owner, workout_date, exercise, routine, memo, record) VALUES (%s,%s,%s,%s,%s,%s)',
                        (owner, payload['date'], record['name'], payload['routine'], payload['memo'], Jsonb(record)),
                    )
                result = {
                    'state': 'verified', 'mode': 'neon-demo', 'preview': payload,
                    'message': '운동 기록을 저장했습니다.' if records else '이미 저장된 운동 기록입니다.',
                }
                connection.execute(
                    'UPDATE workout_private_confirmations SET result=%s WHERE owner=%s AND token=%s',
                    (Jsonb(result), owner, token),
                )
        except psycopg.Error:
            raise Blocked('운동 기록 DB에 저장하지 못했습니다.') from None
        return result

    def _new_records(self, connection, owner, payload):
        rows = connection.execute(
            'SELECT exercise, record FROM workout_private_records '
            'WHERE owner=%s AND workout_date=%s AND exercise=ANY(%s)',
            (owner, payload['date'], [record['name'] for record in payload['records']]),
        ).fetchall()
        existing = dict(rows)
        pending = []
        for record in payload['records']:
            previous = existing.get(record['name'])
            if previous is None:
                pending.append(record)
            elif previous != record:
                raise Blocked(f'{record["name"]}: 이 날짜에 다른 값으로 이미 저장된 기록이 있습니다. 저장된 기록은 아직 수정할 수 없습니다.')
        return pending

    # Routine versions -------------------------------------------------------------------------

    @staticmethod
    def _lock_workout(connection, owner):
        # Keep preview issuance, commit and routine application ordered across app instances.
        connection.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))', (owner,))

    @staticmethod
    def _current_routines(connection, owner):
        row = connection.execute(
            'SELECT version, routines FROM workout_private_routines WHERE owner=%s ORDER BY version DESC LIMIT 1',
            (owner,),
        ).fetchone()
        return row or (0, None)

    @staticmethod
    def _exercise_orders(routines):
        if routines is None:
            routines = routine_rules.to_public(routine_rules.default_internal())
        return {routine['id']: [exercise['name'] for exercise in routine['exercises']] for routine in routines}

    def _query(self, sql, params, message):
        try:
            with self.connect() as connection:
                return connection.execute(sql, params).fetchall()
        except psycopg.Error:
            raise Blocked(message) from None

    def current_routines(self):
        owner = owner_key()
        try:
            with self.connect() as connection:
                return self._current_routines(connection, owner)
        except psycopg.Error:
            raise Blocked('루틴 DB 조회 실패. 다시 시도하세요.') from None

    def routine_version(self, version):
        rows = self._query(
            'SELECT routines FROM workout_private_routines WHERE owner=%s AND version=%s',
            (owner_key(), version), '루틴 DB 조회 실패. 다시 시도하세요.',
        )
        if not rows:
            raise Blocked(f'루틴 버전 {version}을(를) 찾을 수 없습니다.')
        return rows[0][0]

    def routine_history(self, limit=5):
        rows = self._query(
            'SELECT version, note, created_at, '
            '(SELECT array_agg(r->>\'id\') FROM jsonb_array_elements(routines) r) '
            'FROM workout_private_routines WHERE owner=%s ORDER BY version DESC LIMIT %s',
            (owner_key(), limit), '루틴 DB 조회 실패. 다시 시도하세요.',
        )
        history = [{'version': v, 'note': note, 'applied_at': at.isoformat(), 'routine_ids': ids or []}
                   for v, note, at, ids in rows]
        return history + [{'version': 0, 'note': '기본 루틴', 'applied_at': None, 'routine_ids': None}]

    def exercise_names(self):
        rows = self._query(
            'SELECT DISTINCT exercise FROM workout_private_records WHERE owner=%s ORDER BY exercise',
            (owner_key(),), '운동 기록 DB 조회 실패. 다시 시도하세요.',
        )
        return [name for (name,) in rows]

    def propose_routines(self, base_version, routines, note, summary):
        owner, token = owner_key(), uuid4().hex
        try:
            with self.connect() as connection:
                connection.execute(
                    'DELETE FROM workout_private_routine_proposals WHERE owner=%s AND applied_version IS NULL '
                    'AND created_at < CURRENT_TIMESTAMP - INTERVAL \'1 day\'', (owner,),
                )
                connection.execute(
                    'INSERT INTO workout_private_routine_proposals (owner, token, base_version, routines, note, summary) '
                    'VALUES (%s,%s,%s,%s,%s,%s)',
                    (owner, token, base_version, Jsonb(routines), note, Jsonb(summary)),
                )
        except psycopg.Error:
            raise Blocked('루틴 변경 미리보기 저장 실패. 다시 시도하세요.') from None
        return token

    def apply_routines(self, token):
        owner = owner_key()
        try:
            with self.connect() as connection:
                self._lock_workout(connection, owner)
                row = connection.execute(
                    'SELECT base_version, routines, note, summary, applied_version, '
                    'created_at >= CURRENT_TIMESTAMP - INTERVAL \'15 minutes\' '
                    'FROM workout_private_routine_proposals WHERE owner=%s AND token=%s',
                    (owner, token),
                ).fetchone()
                if row is None:
                    raise Blocked('루틴 변경 제안을 찾을 수 없습니다. 미리보기를 다시 만들어 주세요.')
                base_version, routines, note, summary, applied_version, fresh = row
                if applied_version is not None:
                    return {'state': 'applied', 'version': applied_version, 'already_applied': True,
                            'lines': summary['lines'], 'message': '이미 적용된 변경입니다.'}
                if not fresh:
                    raise Blocked('루틴 변경 제안이 만료되었습니다(15분). 미리보기를 다시 만들어 주세요.')
                current, previous = self._current_routines(connection, owner)
                if current != base_version:
                    raise Blocked('미리보기 이후 루틴이 바뀌었습니다. 지금 루틴으로 미리보기를 다시 만들어 주세요.')
                new_orders = self._exercise_orders(routines)
                changed = [routine for routine, order in self._exercise_orders(previous).items()
                           if new_orders.get(routine) != order]
                version = current + 1
                connection.execute(
                    'INSERT INTO workout_private_routines (owner, version, routines, note) VALUES (%s,%s,%s,%s)',
                    (owner, version, Jsonb(routines), note),
                )
                connection.execute(
                    'UPDATE workout_private_routine_proposals SET applied_version=%s WHERE owner=%s AND token=%s',
                    (version, owner, token),
                )
                if changed:
                    connection.execute(
                        "DELETE FROM workout_private_confirmations "
                        "WHERE owner=%s AND result IS NULL AND payload->>'routine'=ANY(%s)",
                        (owner, changed),
                    )
        except psycopg.Error:
            raise Blocked('루틴 변경 적용 실패. 같은 제안으로 다시 시도하세요.') from None
        return {'state': 'applied', 'version': version, 'previous_version': base_version, 'lines': summary['lines'],
                'routine_ids': [r['id'] for r in routines],
                'message': f'루틴을 버전 {version}으로 바꿨습니다. 버전 {base_version}으로 되돌릴 수 있습니다.'}
