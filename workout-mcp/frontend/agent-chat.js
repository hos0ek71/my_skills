const web = window.workoutWeb;
const live = document.getElementById('workoutAgentScript')?.dataset.agentMode === 'live';
const node = (tag, text, className) => {
  const element = document.createElement(tag);
  if (text != null) element.textContent = text;
  if (className) element.className = className;
  return element;
};

const errors = {
  agent_disabled: 'AI 채팅이 꺼져 있습니다. 기존 운동 화면을 이용해 주세요.',
  agent_not_configured: 'AI 채팅이 설정되지 않았습니다. 기존 운동 화면을 이용해 주세요.',
  login_required: '로그인이 만료되었습니다. 다시 로그인해 주세요.',
  invalid_model_output: 'AI 응답을 검증하지 못했습니다. 요청을 다시 보내 주세요.',
  agent_quota_exhausted: '무료 사용량을 모두 사용했습니다. 기존 운동 기록은 계속 이용할 수 있습니다.',
  agent_rate_limited: '호출이 일시적으로 제한됐습니다. 잠시 뒤 다시 시도해 주세요.',
  agent_unavailable: 'AI 서비스에 연결할 수 없습니다. 기존 운동 기록은 계속 이용할 수 있습니다.',
  workout_unavailable: '운동 데이터를 읽지 못했습니다. 기존 운동 화면에서 다시 확인해 주세요.',
  agent_timeout: 'AI가 시간 안에 응답하지 않았습니다. 요청을 다시 보내 주세요.',
  stale_routine: '루틴이 바뀌었습니다. 최신 루틴을 확인하고 새 미리보기를 요청해 주세요.',
  stale_proposal: '변경 제안이 만료됐거나 루틴이 바뀌었습니다. 새 미리보기를 요청해 주세요.',
  proposal_unavailable: '변경 제안을 찾을 수 없습니다. 새 미리보기를 요청해 주세요.',
  invalid_agent_request: '요청 형식이 올바르지 않습니다. 운동 요청을 다시 입력해 주세요.',
};

const trigger = node('button', 'AI 채팅');
trigger.id = 'agentToggle';
trigger.hidden = true;
trigger.setAttribute('aria-controls', 'agentDialog');
trigger.setAttribute('aria-expanded', 'false');

const panel = node('section');
panel.id = 'agentDialog';
panel.hidden = true;
panel.setAttribute('role', 'dialog');
panel.setAttribute('aria-labelledby', 'agentTitle');
panel.innerHTML = `
  <header class="agent-heading">
    <div class="row"><h2 id="agentTitle">AI 채팅</h2><button type="button" id="agentClose">채팅 닫기</button></div>
    <p class="muted" id="agentMode"></p>
  </header>
  <div id="agentStream">
    <div id="agentMessages" role="log" aria-label="채팅 메시지"></div>
    <section id="agentProposal" aria-label="루틴 변경 미리보기" hidden>
      <h3>루틴 변경 미리보기</h3><ul id="agentChanges"></ul>
      <details id="agentWarningDetails" hidden><summary class="warning" id="agentWarningLabel"></summary>
        <ul id="agentWarnings"></ul></details>
      <div class="row"><button class="primary" id="agentApprove" type="button">변경 승인</button>
        <button id="agentCancel" type="button">취소</button></div>
    </section>
  </div>
  <form id="agentComposer">
    <label for="agentInput">운동 요청</label>
    <div class="row">
      <textarea id="agentInput" rows="2" maxlength="1000" placeholder="오늘 운동 루틴 목록을 보여 줘."></textarea>
      <button class="primary" id="agentSend" type="submit">보내기</button>
    </div>
    <p id="agentStatus" role="status"></p>
    <button id="agentRefresh" type="button" hidden>최신 루틴 다시 조회</button>
  </form>`;
document.body.append(panel);

const byId = id => panel.querySelector('#' + id);
byId('agentMode').textContent = live
  ? 'Gemma 4 · Cloudflare에 공개 운동 요청만 전송합니다. 예: PULL B 루틴을 보여 줘.'
  : '합성 검증 · 오늘 운동, 진행 기록 또는 루틴 변경을 물어보세요.';
const input = byId('agentInput'), status = byId('agentStatus');
const messages = byId('agentMessages'), preview = byId('agentProposal');
const approve = byId('agentApprove'), cancel = byId('agentCancel'), refresh = byId('agentRefresh');
let proposalToken = null;
let pending = null;

function say(text, isError = false) {
  status.textContent = text;
  status.classList.toggle('warning', isError);
}
function clearPreview() {
  proposalToken = null;
  preview.hidden = true;
  byId('agentChanges').replaceChildren();
  byId('agentWarnings').replaceChildren();
}
function updateButtons() {
  byId('agentSend').disabled = Boolean(pending);
  approve.disabled = Boolean(pending);
  cancel.disabled = Boolean(pending);
  refresh.disabled = Boolean(pending);
}
function setOpen(open, focus = true) {
  panel.hidden = !open;
  document.body.classList.toggle('agent-panel-open', open);
  trigger.setAttribute('aria-expanded', String(open));
  if (open) input.focus();
  else if (focus && !trigger.hidden) trigger.focus();
}
function followStream() {
  if (!panel.hidden) {
    const stream = byId('agentStream');
    stream.scrollTop = stream.scrollHeight;
  }
}
function append(content) {
  messages.append(content);
  followStream();
}

trigger.onclick = () => setOpen(panel.hidden);
byId('agentClose').onclick = () => setOpen(false);
panel.addEventListener('keydown', event => {
  if (event.key === 'Escape' && !event.isComposing) {
    event.preventDefault();
    setOpen(false);
  }
});
input.addEventListener('keydown', event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault();
    byId('agentComposer').requestSubmit();
  }
});

function sizeForKeyboard() {
  const viewport = window.visualViewport;
  if (!viewport) return;
  panel.style.setProperty('--agent-viewport', `${viewport.height}px`);
  panel.style.setProperty('--agent-keyboard', `${Math.max(0, innerHeight - viewport.height - viewport.offsetTop)}px`);
}
window.visualViewport?.addEventListener('resize', sizeForKeyboard);
window.visualViewport?.addEventListener('scroll', sizeForKeyboard);
sizeForKeyboard();

function start() {
  if (pending || trigger.hidden) return;
  const request = {epoch: web.sessionEpoch(), abort: new AbortController()};
  pending = request;
  updateButtons();
  return request;
}
function current(request) {
  return pending === request && request.epoch === web.sessionEpoch();
}
function finish(request) {
  if (!current(request)) return;
  pending = null;
  updateButtons();
  followStream();
}

web.addSessionListener(active => {
  if (active && !trigger.isConnected) document.getElementById('webSignOut').before(trigger);
  trigger.hidden = !active;
  pending?.abort.abort();
  pending = null;
  input.value = '';
  messages.replaceChildren();
  clearPreview();
  refresh.hidden = true;
  say('');
  setOpen(false, false);
  updateButtons();
});

async function requestAgent(path, body, request) {
  const access = await web.token();
  if (!current(request)) return;
  if (!access) {
    web.unauthorized();
    return;
  }
  const response = await fetch('/api/agent/' + path, {
    method: 'POST', signal: request.abort.signal,
    headers: {'Content-Type': 'application/json', Authorization: 'Bearer ' + access},
    body: JSON.stringify(body),
  });
  if (!current(request)) return;
  if (response.status === 401) {
    web.unauthorized();
    return;
  }
  const data = await response.json();
  if (!current(request)) return;
  if (data?.schema_version !== 1 || typeof data.state !== 'string') throw Error('Invalid agent response');
  return data;
}

function displayPlan(exercise) {
  const sets = exercise.count ?? exercise.sets;
  const min = exercise.low ?? exercise.reps_min;
  const max = exercise.high ?? exercise.reps_max;
  const rest = exercise.rest ?? exercise.rest_seconds;
  return `${exercise.display_name || exercise.name} · 목표 ${sets}세트 × ${min}~${max}회 · 휴식 ${rest}초`;
}
function displayRead(result) {
  const content = node('section', null, 'agent-reply');
  if (Array.isArray(result)) {
    content.append(node('h3', '기구별 진행 비교'));
    for (const item of result) {
      const exercise = item.exercise;
      const card = node('details');
      const latest = exercise.latest;
      const label = [exercise.display_name || exercise.name, exercise.equipment_label,
        latest?.date, latest?.weights, exercise.status.label].filter(Boolean).join(' · ');
      const detail = node('div');
      web.agentWorkout.renderProgress(detail, exercise);
      card.append(node('summary', label), detail);
      content.append(card);
    }
  } else if (result.exercise) {
    web.agentWorkout.renderProgress(content, result.exercise);
  } else if (Array.isArray(result.routines) && result.date) {
    content.append(node('h3', '오늘의 운동 · ' + result.date));
    const list = node('ul');
    for (const routine of result.routines) {
      const history = {
        recorded: ' · 마지막 운동 ' + routine.last_workout_date,
        no_history: ' · 기록 없음', lookup_failed: ' · 마지막 운동 조회 실패',
      }[routine.last_workout_status] || '';
      list.append(node('li', routine.label + history));
    }
    content.append(list);
  } else if (Array.isArray(result.routines)) {
    content.append(node('h3', '전체 운동 루틴'));
    for (const routine of result.routines) {
      const details = node('details');
      const list = node('ul');
      for (const exercise of routine.exercises) list.append(node('li', displayPlan(exercise)));
      details.append(node('summary', routine.label || routine.id), list);
      content.append(details);
    }
  } else if (Array.isArray(result.exercises)) {
    content.append(node('h3', result.label || result.routine));
    const list = node('ol');
    for (const exercise of result.exercises) {
      const item = node('li', displayPlan(exercise));
      if (exercise.goal?.some(set => set.weight || set.reps)) {
        const goals = exercise.goal.map(set => `${set.bodyweight ? '맨몸' : set.weight || '—'}${set.unit ? ' ' + set.unit : ''} × ${set.reps || '—'}`);
        item.append(node('p', goals.join(' / '), 'muted'));
      }
      if (exercise.equipment_options?.length) {
        item.append(node('p', exercise.equipment_options.map(option => option.label).join(' · '), 'muted'));
      }
      list.append(item);
    }
    content.append(list);
  } else {
    throw Error('Invalid workout result');
  }
  append(content);
}
function displayProposal(result) {
  if (!/^[a-f0-9]{32}$/.test(result?.token)) throw Error('Invalid proposal');
  proposalToken = result.token;
  byId('agentChanges').replaceChildren(...(result.lines || []).map(line => node('li', line)));
  byId('agentWarnings').replaceChildren(...(result.warnings || []).map(line => node('li', line)));
  const warnings = byId('agentWarningDetails');
  warnings.open = false;
  warnings.hidden = !result.warnings?.length;
  byId('agentWarningLabel').textContent = `경고 ${result.warnings?.length || 0}건 보기`;
  preview.hidden = false;
  followStream();
}
function showError(data) {
  say(errors[data.error] || errors.agent_unavailable, true);
}

async function refreshWorkout(request) {
  const result = await web.agentWorkout.syncRoutine(null, () => current(request));
  if (!current(request)) return;
  const failed = Boolean(result.editor || result.refreshFailed);
  refresh.hidden = !failed;
  return failed;
}

byId('agentComposer').onsubmit = async event => {
  event.preventDefault();
  const message = input.value.trim();
  if (!message) return;
  const request = start();
  if (!request) return;
  input.value = '';
  append(node('p', message, 'agent-request'));
  say('운동 요청을 확인 중…');
  try {
    const data = await requestAgent('chat', {message}, request);
    if (!current(request)) return;
    say('');
    switch (data.state) {
      case 'read_result': displayRead(data.result); break;
      case 'awaiting_approval': displayProposal(data.result); break;
      case 'needs_clarification': {
        const hint = live ? '\n공개 예문으로 다시 입력하거나 기존 운동 화면을 이용해 주세요.' : '';
        append(node('p', data.message + hint, 'agent-reply'));
        break;
      }
      case 'unchanged': append(node('p', '이미 같은 루틴이 적용되어 있습니다.', 'agent-reply')); break;
      case 'error':
        if (data.error === 'stale_routine') {
          clearPreview();
          await refreshWorkout(request);
          if (!current(request)) return;
        }
        showError(data);
        break;
      default: showError({error: 'invalid_model_output'});
    }
  } catch (_) {
    if (current(request)) say('요청을 완료하지 못했습니다. 다시 시도해 주세요.', true);
  } finally {
    finish(request);
  }
};

cancel.onclick = () => {
  clearPreview();
  say('변경 제안을 취소했습니다.');
  input.focus();
};

approve.onclick = async () => {
  const token = proposalToken;
  if (!token) return;
  const request = start();
  if (!request) return;
  say('임시 기록을 확인하고 루틴 변경을 적용하는 중…');
  try {
    const outcome = await web.agentWorkout.syncRoutine(
      () => requestAgent('confirm', {proposal_token: token}, request), () => current(request),
    );
    if (!current(request)) return;
    const data = outcome.reply;
    if (outcome.editor === 'draft_failed') {
      say('임시 기록을 저장하지 못했습니다. 운동 화면에서 저장을 다시 시도하거나 임시 기록을 복사해 주세요.', true);
    } else if (outcome.editor === 'busy') {
      say('운동 화면에서 처리 중인 작업이 끝난 뒤 다시 승인해 주세요.', true);
    } else if (data?.state === 'applied') {
      clearPreview();
      refresh.hidden = !outcome.refreshFailed;
      say(outcome.refreshFailed ? '변경은 적용됐지만 화면을 갱신하지 못했습니다.' : '루틴 변경을 적용했습니다.',
        outcome.refreshFailed);
    } else if (data?.state === 'error') {
      if (['proposal_unavailable', 'stale_proposal'].includes(data.error)) clearPreview();
      if (data.error === 'stale_proposal') await refreshWorkout(request);
      if (current(request)) showError(data);
    }
  } catch (_) {
    if (current(request)) say('적용 결과를 받지 못했습니다. 같은 제안에서 다시 시도해 주세요.', true);
  } finally {
    finish(request);
  }
};

refresh.onclick = async () => {
  const request = start();
  if (!request) return;
  try {
    const failed = await refreshWorkout(request);
    if (!current(request)) return;
    say(failed ? '아직 최신 루틴을 불러오지 못했습니다.' : '최신 루틴을 표시했습니다.', failed);
  } finally {
    finish(request);
  }
};
