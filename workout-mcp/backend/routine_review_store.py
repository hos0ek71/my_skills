"""Short-lived owner-scoped review metadata and a coherent projection of confirmed records."""

from contextlib import contextmanager, nullcontext
from datetime import date, timedelta
from time import monotonic

import psycopg

from . import routines
from .postgres_store import PostgresWorkoutStore, owner_key
from .service import today


class ReviewError(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status, self.code = status, code


class TransactionStore(PostgresWorkoutStore):
    """Let the existing proposal service share the transaction that supersedes a selection."""

    def __init__(self, store, connection):
        super().__init__(store.dsn, equipment_read_only=store.equipment_read_only)
        self.connection = connection

    def connect(self):
        return nullcontext(self.connection)


class ReviewStore:
    def __init__(self, workout):
        self.workout = workout

    def initialize(self):
        with self.workout.connect() as connection:
            connection.execute('SELECT pg_advisory_xact_lock(87880001)')
            connection.execute(
                'CREATE TABLE IF NOT EXISTS workout_private_routine_reviews ('
                'owner text NOT NULL, id text NOT NULL, routine text NOT NULL, fingerprint text NOT NULL, '
                "expires_at timestamptz NOT NULL DEFAULT (clock_timestamp() + interval '15 minutes'), "
                'candidates jsonb NOT NULL, revision integer NOT NULL DEFAULT 0, last_command jsonb, '
                'last_response jsonb, PRIMARY KEY(owner,id))'
            )
            connection.execute(
                'CREATE INDEX IF NOT EXISTS workout_private_review_expiry '
                'ON workout_private_routine_reviews (expires_at)'
            )
            # Maintenance also reclaims expired reports of accounts that do not visit again.
            connection.execute("DELETE FROM workout_private_routine_reviews "
                               "WHERE expires_at < CURRENT_TIMESTAMP - interval '15 minutes'")

    @contextmanager
    def transaction(self, deadline, *, read_only=False):
        owner = owner_key()
        try:
            with self.workout.connect() as connection:
                if read_only:
                    connection.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                self.workout._agent_statement_timeout(connection, deadline)
                if not read_only:
                    self.workout._lock_workout(connection, owner)
                    self.workout._agent_statement_timeout(connection, deadline)
                yield connection, owner
                if monotonic() >= deadline:
                    raise ReviewError(504, 'review_timeout')
        except (TimeoutError, psycopg.errors.QueryCanceled):
            raise ReviewError(504, 'review_timeout') from None
        except psycopg.Error:
            raise ReviewError(503, 'review_unavailable') from None

    def snapshot(self, connection, owner, routine):
        day = date.fromisoformat(today())
        start = day - timedelta(days=day.weekday() + 8 * 7)
        version, public = self.workout._current_routines(connection, owner)
        if public is None:
            public = routines.to_public(routines.default_internal())
        selected = next((r for r in public if r['id'] == routine), None)
        if selected is None:
            raise ReviewError(404, 'review_routine_unavailable')
        # Older sessions are needed only for the selected targets. The progress
        # algorithm follows the weight segment backwards from its last session.
        names = sorted({name for ex in selected['exercises'] for name in (ex['name'], ex.get('legacy_name')) if name})
        slots = [ex['slot_id'] for ex in selected['exercises'] if ex.get('slot_id')]
        rows = connection.execute(
            'SELECT routine, exercise, workout_date, slot_id, equipment_id, '
            "jsonb_strip_nulls(jsonb_build_object('reps',record->'reps','weights',record->'weights',"
            "'weight',record->'weight','unit',record->'unit','bodyweight',record->'bodyweight',"
            "'source',record->'source')) FROM ("
            "SELECT routine, exercise, workout_date, record->>'slot_id' AS slot_id, "
            "record->>'equipment_id' AS equipment_id, false AS native, record "
            'FROM workout_private_records WHERE owner=%s AND workout_date<=%s UNION ALL '
            "SELECT routine, record->>'name', workout_date, slot_id, equipment_id, true, record "
            'FROM workout_private_equipment_records WHERE owner=%s AND workout_date<=%s'
            ') combined WHERE workout_date >= %s OR (routine=%s AND (exercise=ANY(%s) OR slot_id=ANY(%s))) '
            'ORDER BY workout_date, routine, native, exercise, slot_id, equipment_id',
            (owner, day, owner, day, start, routine, names, slots),
        )
        records = {}
        for rid, name, recorded_day, slot, option, record in rows:
            item = {'routine': rid, 'exercise': name, 'date': recorded_day.isoformat(), 'record': record}
            if slot and option:
                item.update(slot_id=slot, equipment_id=option)
                # The native row sorts last and supersedes an explicitly identified historical copy.
                identity = (rid, recorded_day, slot, option)
            else:
                # Unspecified and two different equipment options can all be legitimate on one day.
                identity = (rid, recorded_day, name)
            records[identity] = item
        return {'routine': routine, 'today': day.isoformat(), 'base_version': version,
                'routines': public, 'records': list(records.values())}
