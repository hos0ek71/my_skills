"""User-scoped drafts, confirmations and exercise history in PostgreSQL."""

import json
import os
from hashlib import sha256
from time import monotonic
from uuid import uuid4

import psycopg
from mcp.server.auth.middleware.auth_context import get_access_token
from psycopg.types.json import Jsonb

from . import equipment
from . import routines as routine_rules
from .workbook import Blocked

STALE_ROUTINE = '루틴이 바뀌었습니다. 저장 미리보기를 다시 열어 주세요.'


class LastWorkoutLookupFailed(Blocked):
    """The routine list can still be used when only the date lookup fails."""


class StaleAgentRoutine(Blocked):
    """The routine changed while the isolated agent was preparing its proposal."""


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
    def __init__(self, dsn, *, equipment_read_only=False):
        self.dsn = dsn
        self.equipment_read_only = equipment_read_only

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
                'CREATE TABLE IF NOT EXISTS workout_private_equipment_records ('
                'owner TEXT NOT NULL, workout_date DATE NOT NULL, slot_id TEXT NOT NULL, equipment_id TEXT NOT NULL, '
                'routine TEXT NOT NULL, memo TEXT NOT NULL, record JSONB NOT NULL, '
                'confirmed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(), '
                'PRIMARY KEY (owner, workout_date, slot_id, equipment_id))'
            )
            connection.execute(
                'CREATE INDEX IF NOT EXISTS workout_private_equipment_recent '
                'ON workout_private_equipment_records (owner, slot_id, equipment_id, workout_date DESC)'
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
                self._lock_workout(connection, key[0])
                current = connection.execute(
                    'SELECT revision, data FROM workout_private_drafts WHERE owner=%s AND id=%s', key,
                ).fetchone()
                if current == (revision + 1, encoded):
                    return {'id': draft_id, 'revision': revision + 1}
                if (current[0] if current else 0) != revision:
                    raise Blocked('다른 화면에서 임시 기록 수정됨. 덮어쓰기 차단')
                self._protect_draft(connection, *key, encoded, current[1] if current else None)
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
                    raise Blocked('다른 화면에서 임시 기록 수정됨. 덮어쓰기 차단')
        except psycopg.Error:
            raise Blocked('임시 기록 DB 저장 실패. 다시 시도하세요.') from None
        return {'id': draft_id, 'revision': revision + 1}

    @staticmethod
    def _draft_slots(data):
        if not isinstance(data, dict) or not isinstance(data.get('records'), list):
            return {}
        records = [record for record in data['records']
                   if isinstance(record, dict) and isinstance(record.get('slot_id'), str)]
        by_slot = {record['slot_id']: record for record in records}
        if len(records) != len(by_slot):
            raise Blocked(equipment.REFRESH_DRAFT)
        return by_slot

    def _protect_draft(self, connection, owner, draft_id, encoded, previous):
        old = self._draft_slots(json.loads(previous)) if previous else {}
        data = json.loads(encoded)
        new = self._draft_slots(data)
        required = set()
        if draft_id.startswith('v1:') and ':' in draft_id[3:]:
            routine_id = draft_id[3:].rsplit(':', 1)[0]
            _, routines = self._current_routines(connection, owner)
            required = {e['slot_id'] for e in self._exercise_rules(routines).get(routine_id, {}).values()
                        if e.get('equipment_options')}
        if self.equipment_read_only and (required or old or new):
            raise Blocked(equipment.READ_ONLY)
        if not (required | old.keys()) <= new.keys():
            raise Blocked(equipment.REFRESH_DRAFT)
        if new and f"v1:{data.get('routine')}:{data.get('date')}" != draft_id:
            raise Blocked(equipment.REFRESH_DRAFT)
        for slot, entry in new.items():
            variants = entry.get('equipment_drafts')
            if not isinstance(variants, dict):
                raise Blocked(equipment.REFRESH_DRAFT)
            prior = old.get(slot, {})
            if not prior.get('equipment_drafts', {}).keys() <= variants.keys():
                raise Blocked(equipment.REFRESH_DRAFT)
            if 'unassigned' in prior and entry.get('unassigned') != prior['unassigned']:
                raise Blocked(equipment.REFRESH_DRAFT)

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
                    'SELECT routine, MAX(workout_date) FROM ('
                    'SELECT routine, workout_date FROM workout_private_records '
                    'WHERE owner=%s AND routine=ANY(%s) AND workout_date<=%s '
                    "AND record->>'source' IS DISTINCT FROM 'drive-import' "
                    'UNION ALL '
                    'SELECT routine, workout_date FROM workout_private_equipment_records '
                    'WHERE owner=%s AND routine=ANY(%s) AND workout_date<=%s'
                    ') AS confirmed GROUP BY routine',
                    (owner, routine_ids, day, owner, routine_ids, day),
                ).fetchall()
        except psycopg.Error:
            raise LastWorkoutLookupFailed('마지막 운동 날짜를 조회하지 못했습니다.') from None
        return dict(rows)

    def equipment_history(self, slot_ids):
        result = {}
        if slot_ids:
            rows = self._query(
                'SELECT slot_id, equipment_id, workout_date, record, confirmed_at '
                'FROM workout_private_equipment_records WHERE owner=%s AND slot_id=ANY(%s) '
                'ORDER BY workout_date, confirmed_at',
                (owner_key(), list(slot_ids)), '기구 운동 기록을 조회하지 못했습니다.',
            )
            for slot, option, day, record, confirmed_at in rows:
                result.setdefault((slot, option), []).append({
                    'date': day.isoformat(), 'record': record, 'confirmed_at': confirmed_at,
                })
        return result

    def prepare(self, payload, routine_version, *, draft=None):
        owner = owner_key()
        token = uuid4().hex
        try:
            with self.connect() as connection:
                self._lock_workout(connection, owner)
                current, _ = self._current_routines(connection, owner)
                if current != routine_version:
                    raise Blocked(STALE_ROUTINE)
                if draft:
                    if self.equipment_read_only:
                        raise Blocked(equipment.READ_ONLY)
                    self._match_draft(connection, owner, draft)
                if not self._new_records(connection, owner, payload):
                    return {'state': 'duplicate', 'preview': payload, 'message': '이미 저장된 운동 기록입니다.'}
                connection.execute(
                    'INSERT INTO workout_private_confirmations (owner, token, payload) VALUES (%s,%s,%s)',
                    (owner, token, Jsonb({**payload, '_draft': draft} if draft else payload)),
                )
        except psycopg.Error:
            raise Blocked('저장 미리보기 DB 요청 실패. 다시 시도하세요.') from None
        return {'state': 'prepared', 'token': token, 'preview': payload}

    @staticmethod
    def _match_draft(connection, owner, draft):
        found = connection.execute(
            'SELECT revision FROM workout_private_drafts WHERE owner=%s AND id=%s', (owner, draft['id']),
        ).fetchone()
        if found != (draft['revision'],):
            raise Blocked(equipment.REFRESH_DRAFT)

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
                allowed = self._exercise_rules(current).get(payload['routine'])
                if allowed is None or any(not self._record_allowed(record, allowed) for record in payload['records']):
                    raise Blocked(STALE_ROUTINE)
                draft = payload.pop('_draft', None)
                if draft:
                    if self.equipment_read_only:
                        raise Blocked(equipment.READ_ONLY)
                    self._match_draft(connection, owner, draft)
                records = self._new_records(connection, owner, payload)
                for record in records:
                    common = (payload['routine'], payload['memo'], Jsonb(record))
                    if 'equipment_id' in record:
                        connection.execute(
                            'INSERT INTO workout_private_equipment_records '
                            '(owner, workout_date, slot_id, equipment_id, routine, memo, record) '
                            'VALUES (%s,%s,%s,%s,%s,%s,%s)',
                            (owner, payload['date'], record['slot_id'], record['equipment_id'], *common),
                        )
                    else:
                        connection.execute(
                            'INSERT INTO workout_private_records '
                            '(owner, workout_date, exercise, routine, memo, record) VALUES (%s,%s,%s,%s,%s,%s)',
                            (owner, payload['date'], record['name'], *common),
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

    @staticmethod
    def _record_allowed(record, allowed):
        current = allowed.get(record['name'])
        if current is None:
            return False
        options = equipment.option_map(current)
        if not options:
            return 'equipment_id' not in record
        return (record.get('slot_id') == current['slot_id']
                and record.get('equipment_id') in options
                and record.get('equipment_label') == options[record['equipment_id']])

    def _new_records(self, connection, owner, payload):
        rows = connection.execute(
            'SELECT exercise, record FROM workout_private_records '
            'WHERE owner=%s AND workout_date=%s AND exercise=ANY(%s)',
            (owner, payload['date'], [r['name'] for r in payload['records'] if 'equipment_id' not in r]),
        ).fetchall()
        existing = dict(rows)
        slots = [record['slot_id'] for record in payload['records'] if 'equipment_id' in record]
        equipped = {}
        if slots:
            equipped = {(slot, option): record for slot, option, record in connection.execute(
                'SELECT slot_id, equipment_id, record FROM workout_private_equipment_records '
                'WHERE owner=%s AND workout_date=%s AND slot_id=ANY(%s)', (owner, payload['date'], slots),
            ).fetchall()}
        pending = []
        for record in payload['records']:
            if 'equipment_id' in record:
                previous = equipped.get((record['slot_id'], record['equipment_id']))
                comparable = ('weights', 'reps', 'unit', 'bodyweight')
                same = previous is not None and all(previous.get(k) == record.get(k) for k in comparable)
            else:
                previous = existing.get(record['name'])
                same = previous == record
            if previous is None:
                pending.append(record)
            elif not same:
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
    def _exercise_rules(routines):
        if routines is None:
            routines = routine_rules.to_public(routine_rules.default_internal())
        return {routine['id']: {exercise['name']: exercise for exercise in routine['exercises']} for routine in routines}

    @classmethod
    def _exercise_orders(cls, routines):
        return {routine: [(name, equipment.fields(exercise)) for name, exercise in exercises.items()]
                for routine, exercises in cls._exercise_rules(routines).items()}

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

    def routine_versions(self):
        return [row[0] for row in self._query(
            'SELECT routines FROM workout_private_routines WHERE owner=%s ORDER BY version DESC',
            (owner_key(),), '루틴 이력을 조회하지 못했습니다.',
        )]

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

    def propose_routines(self, base_version, routines, note, summary, *, deadline=None):
        owner, token = owner_key(), uuid4().hex
        try:
            with self.connect() as connection:
                if deadline is not None:
                    self._agent_statement_timeout(connection, deadline)
                    self._lock_workout(connection, owner)
                    self._agent_statement_timeout(connection, deadline)
                    if self._current_routines(connection, owner)[0] != base_version:
                        raise StaleAgentRoutine
                connection.execute(
                    'DELETE FROM workout_private_routine_proposals WHERE owner=%s AND applied_version IS NULL '
                    'AND created_at < CURRENT_TIMESTAMP - INTERVAL \'1 day\'', (owner,),
                )
                connection.execute(
                    'INSERT INTO workout_private_routine_proposals (owner, token, base_version, routines, note, summary) '
                    'VALUES (%s,%s,%s,%s,%s,%s)',
                    (owner, token, base_version, Jsonb(routines), note, Jsonb(summary)),
                )
                if deadline is not None and monotonic() >= deadline:
                    raise TimeoutError
        except psycopg.Error as error:
            if deadline is not None and isinstance(error, psycopg.errors.QueryCanceled):
                raise TimeoutError from None
            raise Blocked('루틴 변경 미리보기 저장 실패. 다시 시도하세요.') from None
        return token

    @staticmethod
    def _agent_statement_timeout(connection, deadline):
        milliseconds = int((deadline - monotonic()) * 1000)
        if milliseconds <= 0:
            raise TimeoutError
        connection.execute("SELECT set_config('statement_timeout', %s, true)", (str(milliseconds),))

    def apply_routines(self, token, *, agent_only=False, active_sources=()):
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
                is_agent = summary.get('_agent_proposal') is True
                if is_agent != agent_only:
                    raise Blocked('루틴 변경 제안을 찾을 수 없습니다. 미리보기를 다시 만들어 주세요.')
                if applied_version is not None:
                    return {'state': 'applied', 'version': applied_version, 'already_applied': True,
                            'lines': summary['lines'], 'message': '이미 적용된 변경입니다.'}
                # Applied results are idempotent. Pending legacy agent proposals have
                # no reliable feature identity and must be previewed again.
                if agent_only and summary.get('_agent_source') not in active_sources:
                    raise Blocked('루틴 변경 제안을 찾을 수 없습니다. 미리보기를 다시 만들어 주세요.')
                if not fresh:
                    raise Blocked('루틴 변경 제안이 만료되었습니다(15분). 미리보기를 다시 만들어 주세요.')
                current, previous = self._current_routines(connection, owner)
                if current != base_version:
                    raise Blocked('미리보기 이후 루틴이 바뀌었습니다. 지금 루틴으로 미리보기를 다시 만들어 주세요.')
                new_orders = self._exercise_orders(routines)
                if self.equipment_read_only:
                    old_slots = self._configured_slots(self._exercise_rules(previous))
                    new_slots = self._configured_slots(self._exercise_rules(routines))
                    if old_slots != new_slots:
                        raise Blocked(equipment.READ_ONLY)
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

    @staticmethod
    def _configured_slots(routines):
        return {(routine, name): equipment.fields(exercise)
                for routine, exercises in routines.items() for name, exercise in exercises.items()
                if exercise.get('slot_id')}
