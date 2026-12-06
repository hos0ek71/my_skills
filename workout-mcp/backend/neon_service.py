"""Workout tools backed exclusively by the hosted app's PostgreSQL (Neon) database."""

from datetime import date

from . import equipment, equipment_grouping, progress as progress_rules
from . import routines as routine_rules
from .postgres_store import LastWorkoutLookupFailed, StaleAgentRoutine
from .service import Blocked, Service, goal, today


class NeonWorkoutService(Service):
    mode = 'neon-demo'
    mixed_weights = True

    def __init__(self, store):
        super().__init__(None, None, draft_store=store)
        self.store = store

    def open(self, routine=None):
        day = date.fromisoformat(today())
        configs = self.routines()
        workout_ids = [rid for rid, config in configs.items() if config['exercises']]
        dates = {}
        lookup_failed = False
        if workout_ids:
            try:
                dates = self.store.last_workout_dates(workout_ids, day)
            except LastWorkoutLookupFailed:
                lookup_failed = True

        routines = []
        for rid, config in configs.items():
            last = dates.get(rid)
            if not config['exercises']:
                status = 'rest'
            elif lookup_failed:
                status = 'lookup_failed'
            elif last is not None:
                status = 'recorded'
            else:
                status = 'no_history'
            routines.append({
                'id': rid, 'label': config['label'], 'last_workout_status': status,
                'last_workout_date': last.isoformat() if last is not None else None,
                'days_since_last_workout': (day - last).days if last is not None else None,
            })
        return {'mode': self.mode, 'date': day.isoformat(), 'routines': routines, 'requested': routine}

    def routine(self, routine):
        config = self.routine_config(routine)
        slots = config.get('equipment', {})
        active_slots = {name: slot for name, slot in slots.items() if slot.get('equipment_options')}
        history_names = {name: active_slots.get(name, {}).get('legacy_name', name) for name, *_ in config['exercises']}
        history = self.store.history(list(history_names.values()))
        equipment_history = self.store.equipment_history([slot['slot_id'] for slot in active_slots.values()])
        day = today()
        exercises = []
        for name, count, low, high, rest in config['exercises']:
            slot = slots.get(name, {})
            exercise = {
                'name': name, 'count': count, 'low': low, 'high': high, 'rest': rest,
                **self._insights(name, history.get(history_names[name], []), (count, low, high), day),
            }
            if slot:
                exercise.update(slot)
                options = []
                confirmed = []
                for option in slot['equipment_options']:
                    records = equipment_history.get((slot['slot_id'], option['id']), [])
                    options.append({**option, **self._insights(name, records, (count, low, high), day)})
                    if records:
                        confirmed.append((records[-1]['date'], records[-1]['confirmed_at'], option['id']))
                exercise['equipment_options'] = options
                if options:
                    most_recent = max(confirmed, key=lambda item: item[:2])[2] if confirmed else None
                    exercise['preferred_equipment_id'] = most_recent or slot.get('default_equipment_id') or options[0]['id']
            exercises.append(exercise)
        return {
            'routine': routine, 'label': config['label'], 'date': day, 'source_verified': True,
            'note': config.get('note', ''), 'exercises': exercises,
        }

    @staticmethod
    def _insights(name, records, target, day):
        last = {**records[-1]['record'], 'date': records[-1]['date']} if records else None
        return {'history': last, 'history_status': 'verified' if last else 'no_history',
                'goal': goal(last, *target), 'progress': progress_rules.analyze(name, records, *target, day)}

    def normalize(self, payload):
        config = self.routine_config(payload['routine'])
        normal = self._normalize(payload, config)
        slots = config.get('equipment', {})
        for incoming, record in zip(payload['records'], normal['records']):
            slot = slots.get(record['name'], {})
            options = equipment.option_map(slot)
            option = incoming.get('equipment_id')
            if not options and not {'slot_id', 'equipment_id', 'selection_id'} & incoming.keys():
                continue
            if (not options or incoming.get('slot_id') != slot['slot_id']
                    or not isinstance(option, str) or option not in options):
                raise Blocked(f"{record['name']}: 최신 루틴에서 허용한 기구를 선택하세요.")
            record.update(slot_id=slot['slot_id'], equipment_id=option, equipment_label=options[option])
            if 'display_name' in slot:
                record['display_name'] = slot['display_name']
            display = record.get('display_name', record['name'])
            record['text'] = f"{display} · {options[option]}\n" + record['text'].split('\n', 1)[1]
        return normal

    def prepare(self, payload):
        version, _ = self.store.current_routines()
        normalized = self.normalize(payload)
        equipped = [idx for idx, record in enumerate(normalized['records']) if 'equipment_id' in record]
        if not equipped:
            return self.store.prepare(normalized, version)
        binding = payload.get('draft')
        draft_id = f"v1:{normalized['routine']}:{normalized['date']}"
        if (not isinstance(binding, dict) or binding.get('id') != draft_id
                or type(binding.get('revision')) is not int or binding['revision'] < 1):
            raise Blocked(equipment.REFRESH_DRAFT)
        snapshot = self.store.read(draft_id)
        data = snapshot['data']
        if (snapshot['revision'] != binding['revision'] or not isinstance(data, dict)
                or data.get('routine') != normalized['routine'] or data.get('date') != normalized['date']):
            raise Blocked(equipment.REFRESH_DRAFT)
        draft_slots = self.store._draft_slots(data)
        for idx in equipped:
            incoming = payload['records'][idx]
            record = normalized['records'][idx]
            if record['slot_id'] not in draft_slots or not isinstance(incoming.get('selection_id'), str):
                raise Blocked(equipment.REFRESH_DRAFT)
            active = equipment.active_sets(draft_slots[record['slot_id']], record['equipment_id'], incoming['selection_id'])
            fields = ('weight', 'reps', 'unit')
            values = [tuple(str(row.get(k) or '').strip() for k in fields) for row in active]
            if values != [tuple(str(row.get(k) or '').strip() for k in fields) for row in incoming['sets']]:
                raise Blocked(equipment.REFRESH_DRAFT)
        return self.store.prepare(normalized, version, draft={'id': draft_id, 'revision': binding['revision']})

    def commit(self, token):
        return self.store.commit(token)

    # Routines are stored per account; until the first change they are the file defaults (version 0).
    def routines(self):
        _, public = self.store.current_routines()
        return routine_rules.to_internal(public) if public is not None else routine_rules.default_internal()

    def list_routines(self, version=None):
        current_version, public = self.store.current_routines()
        if version is None or version == current_version:
            version, chosen = current_version, public
        elif version == 0:
            chosen = None
        else:
            chosen = self.store.routine_version(version)
        if chosen is None:
            chosen = routine_rules.to_public(routine_rules.default_internal())
        result = {
            'version': version, 'current_version': current_version, 'routines': chosen,
            'known_exercises': self.store.exercise_names(), 'history': self.store.routine_history(),
            'limits': routine_rules.LIMITS, 'equipment_presets': [equipment_grouping.high_row_preset()],
        }
        if version != current_version and public:
            restored = equipment.restore_fields(chosen, public)
            result['restore_routines'] = [{**routine, 'restore_version': version} for routine in restored]
        return result

    def propose_routines(self, routines, note='', *, expected_version=None, deadline=None, agent_source='chat'):
        note = ' '.join(str(note or '').split())[:200]
        current_version, public = self.store.current_routines()
        if expected_version is not None and current_version != expected_version:
            raise StaleAgentRoutine
        defaults = routine_rules.to_public(routine_rules.default_internal())
        old = public if public is not None else defaults
        requested = routine_rules.validate(routines, before_grouping=True)
        history = self.store.routine_versions() if current_version else []
        lines = []
        if any('restore_version' in routine for routine in routines):
            version = routines[0].get('restore_version')
            if type(version) is not int or version < 0 or any(
                type(routine.get('restore_version')) is not int or routine['restore_version'] != version
                for routine in routines
            ):
                raise Blocked('루틴 복원에는 이전 버전 조회의 restore_routines 전체를 사용하세요.')
            snapshot = self.store.routine_version(version) if version else defaults
            new = equipment.restore_fields(snapshot, old)
            if requested != new:
                raise Blocked('루틴 복원 내용이 변경됐습니다. 이전 버전의 restore_routines를 다시 조회하세요.')
        elif requested == old:
            new = requested
        else:
            try:
                new, lines = equipment_grouping.group(equipment.preserve_fields(requested, old), old, history)
            except equipment_grouping.GroupingConflict as error:
                return {'state': 'error', 'error': str(error), 'lines': [], 'warnings': [str(error)]}
        new = routine_rules.validate(new)
        configured = {e['slot_id']: (r['id'], e['legacy_name']) for r in new for e in r['exercises'] if 'slot_id' in e}
        if configured:
            for historical in history:
                for routine in historical:
                    for exercise in routine['exercises']:
                        slot = exercise.get('slot_id')
                        if slot in configured and configured[slot] != (routine['id'], exercise['legacy_name']):
                            raise Blocked('기존 기구 슬롯의 루틴 ID와 미지정 이력 이름은 바꿀 수 없습니다.')
        summary = routine_rules.summarize(old, new, self.store.exercise_names())
        summary['lines'] = lines + summary['lines']
        if old == new:
            return {'state': 'unchanged', 'message': '지금 루틴과 같습니다.', 'version': current_version,
                    **({'lines': lines, 'warnings': []} if lines else {})}
        if expected_version is None:
            token = self.store.propose_routines(current_version, new, note, summary)
        else:
            token = self.store.propose_routines(current_version, new, note,
                                                {**summary, '_agent_proposal': True, '_agent_source': agent_source}, deadline=deadline)
        return {'state': 'proposed', 'token': token, 'base_version': current_version, 'note': note,
                'routines': new, **summary,
                'message': '아직 적용되지 않았습니다. 변경 내용을 사용자에게 보여 주고 확인을 받은 뒤 apply_routine_change를 호출하세요.'}

    def apply_routines(self, token):
        return self.store.apply_routines(token)

    def confirm_agent_proposal(self, token, *, active_sources):
        return self.store.apply_routines(token, agent_only=True, active_sources=active_sources)

    def progress(self, exercise=None, slot_id=None, equipment_id=None):
        if slot_id is not None or equipment_id is not None:
            if exercise is not None or slot_id is None or equipment_id is None:
                raise Blocked('종목 이름을 빼고 슬롯과 기구 ID를 함께 보내 주세요.')
            return self._equipment_detail(equipment.identity(slot_id), equipment_id)
        routines = self.routines()
        targets, history_names, slots = {}, {}, []
        for config in routines.values():
            for name, count, low, high, _ in config['exercises']:
                targets.setdefault(name, (count, low, high))
                slot = config.get('equipment', {}).get(name, {})
                history_names.setdefault(name, slot.get('legacy_name', name) if slot.get('equipment_options') else name)
        for routine, config in routines.items():
            for name, count, low, high, _ in config['exercises']:
                slot = config.get('equipment', {}).get(name, {})
                if slot.get('equipment_options'):
                    slots.append((routine, name, (count, low, high), slot))
        day = today()
        if exercise is not None:
            if not isinstance(exercise, str) or exercise not in targets:
                raise Blocked(f'현재 루틴에 없는 종목입니다: {exercise}')
            legacy = history_names[exercise]
            records = self.store.history([legacy]).get(legacy, [])
            return {'date': day, 'exercise': progress_rules.analyze(exercise, records, *targets[exercise], day, detail=True)}
        history = self.store.history(list(dict.fromkeys(history_names.values())))
        overview = {
            'date': day,
            'basis': '같은 중량에서 목표 세트 총 반복수',
            'groups': [{'routine': rid, 'label': config['label'], 'exercises': [n for n, *_ in config['exercises']]}
                       for rid, config in routines.items() if config['exercises']],
            'exercises': {name: progress_rules.analyze(name, history.get(history_names[name], []), *target, day)
                          for name, target in targets.items()},
        }
        if slots:
            equipped = self.store.equipment_history([slot['slot_id'] for _, _, _, slot in slots])
            overview['equipment_slots'] = [{
                'routine': routine, 'name': name, 'slot_id': slot['slot_id'],
                **({'display_name': slot['display_name']} if 'display_name' in slot else {}),
                'options': [{**option, 'progress': progress_rules.analyze(
                    name, equipped.get((slot['slot_id'], option['id']), []), *target, day,
                )} for option in slot['equipment_options']],
            } for routine, name, target, slot in slots]
        return overview

    def _equipment_detail(self, slot_id, option_id):
        if option_id != equipment.UNSPECIFIED:
            equipment.identity(option_id)
        _, current = self.store.current_routines()
        versions = [current or [], *self.store.routine_versions()]
        for index, routines in enumerate(versions):
            for routine in routines:
                for exercise in routine['exercises']:
                    if exercise.get('slot_id') != slot_id:
                        continue
                    label = equipment.option_map(exercise).get(option_id)
                    if option_id == equipment.UNSPECIFIED:
                        legacy = exercise['legacy_name']
                        records = self.store.history([legacy]).get(legacy, [])
                        label = '기구 미지정'
                    elif label:
                        records = self.store.equipment_history([slot_id]).get((slot_id, option_id), [])
                    else:
                        continue
                    day = today()
                    details = progress_rules.analyze(exercise['name'], records, exercise['sets'],
                        exercise['reps_min'], exercise['reps_max'], day, detail=True)
                    display = {'display_name': exercise['display_name']} if 'display_name' in exercise else {}
                    return {'date': day, 'exercise': {**details, **display, 'slot_id': slot_id, 'equipment_id': option_id,
                                                       'equipment_label': label, 'archived': index > 0}}
        raise Blocked('이 계정의 루틴 이력에서 슬롯과 기구를 찾지 못했습니다.')
