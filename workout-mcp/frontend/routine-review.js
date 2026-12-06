// This module is served only on the authenticated, review-enabled Workout page.
const web = window.workoutWeb;
const element = (tag, text) => {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  return node;
};

const toggle = element('button', '이 루틴 점검하기');
toggle.id = 'routineReviewToggle';
toggle.type = 'button';
toggle.hidden = true;
toggle.setAttribute('aria-controls', 'routineReview');
toggle.setAttribute('aria-expanded', 'false');
const panel = element('section');
panel.id = 'routineReview';
panel.hidden = true;
panel.setAttribute('aria-labelledby', 'routineReviewTitle');
panel.innerHTML = `
  <header class="row"><h3 id="routineReviewTitle"></h3>
    <button type="button" id="reviewClose">점검 닫기</button></header>
  <form id="reviewForm"><fieldset id="reviewProfile">
    <div class="review-goals"><label>운동 목표
      <select id="reviewGoal" aria-label="운동 목표" required><option value="">선택하세요</option>
        <option value="strength">근력 향상</option><option value="hypertrophy">근육 발달</option>
        <option value="maintenance">현재 수준 유지</option></select></label>
      <label>우선 부위<select id="reviewPriority" aria-label="우선 부위"><option value="balanced">전체 균형</option>
        <option value="chest">가슴</option><option value="shoulders">어깨</option><option value="back">등</option>
        <option value="legs">하체</option><option value="arms">팔</option><option value="core">코어</option>
      </select></label></div>
    <details><summary>주간 루틴 계획 (선택)</summary>
      <p class="muted">각 루틴을 일주일에 몇 번 계획하는지 선택하세요. 계획을 모르면 비워 두세요.</p>
      <div class="review-goals" id="reviewWeek"></div></details>
    <button type="submit" class="primary">분석하기</button>
  </fieldset></form>
  <section id="reviewReport" hidden>
    <div id="reviewFindings"></div><div id="reviewCandidates"></div>
    <div class="review-actions">
      <button type="button" class="primary" id="reviewPreview">선택한 변경 미리보기</button>
      <button type="button" id="reviewRestart">조건 다시 선택</button></div>
  </section>
  <section id="reviewFinal" aria-label="선택한 변경 확인" hidden>
    <h4>선택한 변경 확인</h4><ul id="reviewChanges"></ul>
    <details id="reviewWarningDetails" hidden><summary id="reviewWarningLabel"></summary>
      <ul class="warning" id="reviewWarnings"></ul></details>
    <div class="review-actions"><button type="button" class="primary" id="reviewApply">이 변경 적용</button>
      <button type="button" id="reviewEdit">선택 다시 하기</button></div>
  </section>
  <p role="status" id="routineReviewStatus"></p>
  <button type="button" id="reviewReload" hidden>최신 루틴 다시 조회</button>`;
document.getElementById('routineTitle').closest('.row').after(toggle, panel);
const byId = id => document.getElementById(id);
const form = byId('reviewForm'), report = byId('reviewReport'), final = byId('reviewFinal');
const status = byId('routineReviewStatus');
let context = null, active = false, pending = null;
let analysis = null, selectionRevision = 0, token = null;
// If the connection breaks, resend exactly the previous operation and revision.
let retry = null;

function say(message) { status.textContent = message; }
function list(texts) {
  const ul = element('ul');
  ul.append(...texts.map(text => element('li', text)));
  return ul;
}
function selected() {
  return [...byId('reviewCandidates').querySelectorAll('input:checked')].map(input => input.value);
}
function updateControls() {
  const busy = Boolean(pending);
  byId('reviewProfile').disabled = busy;
  byId('reviewClose').disabled = busy || Boolean(token || retry);
  byId('reviewRestart').disabled = busy || Boolean(retry);
  byId('reviewPreview').disabled = busy || !selected().length;
  byId('reviewCandidates').querySelectorAll('input').forEach(input => {
    input.disabled = busy || Boolean(token || retry);
  });
  byId('reviewEdit').disabled = busy || retry === 'confirm';
  byId('reviewApply').disabled = busy || retry === 'cancel';
  byId('reviewReload').disabled = busy;
}
function clearReport() {
  analysis = null;
  selectionRevision = 0;
  token = null;
  retry = null;
  report.hidden = final.hidden = byId('reviewReload').hidden = true;
  form.hidden = false;
  for (const id of ['reviewFindings', 'reviewCandidates', 'reviewChanges', 'reviewWarnings']) {
    byId(id).replaceChildren();
  }
}
function resetView() {
  pending?.controller.abort();
  pending = null;
  panel.hidden = true;
  toggle.setAttribute('aria-expanded', 'false');
  clearReport();
  form.reset();
  byId('routineReviewTitle').textContent = '';
  byId('reviewWeek').replaceChildren();
  say('');
  updateControls();
}
function changeContext(next) {
  // The editor refreshes its plan while finishing our own confirm request.
  const applying = ['confirm', 'reload', 'cancel'].includes(pending?.action) &&
    next && context && next.routine === context.routine && next.date === context.date;
  if (!applying && (!next || next.plan !== context?.plan || next.date !== context?.date)) resetView();
  context = next;
  toggle.hidden = !active || !context;
}
web.onReviewContext = changeContext;
web.addSessionListener(signedIn => {
  active = signedIn;
  resetView();
  changeContext(active ? web.agentWorkout?.reviewContext() : null);
});

function open() {
  if (toggle.hidden || !context || !panel.hidden) return;
  byId('routineReviewTitle').textContent = context.routine + ' 루틴 점검';
  const options = context.routines.map(routine => {
    const label = element('label', routine.label);
    const count = element('select');
    count.dataset.routine = routine.id;
    count.setAttribute('aria-label', routine.label + ' 주간 계획 횟수');
    for (let n = 0; n <= 7; n++) count.add(new Option(n === 0 ? '미지정' : n + '회', String(n)));
    label.append(count);
    return label;
  });
  byId('reviewWeek').replaceChildren(...options);
  panel.hidden = false;
  toggle.setAttribute('aria-expanded', 'true');
  byId('reviewGoal').focus();
}
toggle.onclick = () => {
  if (panel.hidden) open();
  else if (!byId('reviewClose').disabled) byId('reviewClose').click();
};
byId('reviewClose').onclick = () => { resetView(); toggle.focus(); };
byId('reviewRestart').onclick = () => { clearReport(); say(''); byId('reviewGoal').focus(); };

function start(action) {
  if (!active || !context || panel.hidden || pending) return null;
  pending = {action, epoch: web.sessionEpoch(), controller: new AbortController()};
  updateControls();
  return pending;
}
const current = request => request === pending && request.epoch === web.sessionEpoch();
function finish(request) {
  if (current(request)) { pending = null; updateControls(); }
}

class ReviewError extends Error {
  constructor(code, httpStatus) { super(code); this.status = httpStatus; }
}
async function post(path, body, request) {
  const bearer = await web.token();
  if (!current(request)) throw Error('context changed');
  if (!bearer) { web.unauthorized(); throw Error('signed out'); }
  const response = await fetch(path, {method: 'POST', cache: 'no-store', signal: request.controller.signal,
    headers: {'Content-Type': 'application/json', Authorization: 'Bearer ' + bearer},
    body: JSON.stringify(body)});
  if (!current(request)) throw Error('context changed');
  if (response.status === 401) { web.unauthorized(); throw Error('signed out'); }
  const data = await response.json();
  if (!current(request)) throw Error('context changed');
  if (data?.schema_version !== 1) throw Error('invalid response');
  if (!response.ok || data.state === 'error') throw new ReviewError(data.error, response.status);
  return data;
}
function failure(error, action) {
  if (error instanceof ReviewError) {
    if ([404, 409, 410].includes(error.status)) {
      clearReport();
      say('점검이 만료되었거나 루틴 또는 기록이 바뀌었습니다. 다시 분석해 주세요.');
      return;
    }
    if (error.status === 400 || error.status === 422) {
      retry = null;
      say(action === 'preview' ? '함께 적용할 수 없는 선택입니다. 변경안을 다시 골라 주세요.' :
        '입력한 목표와 주간 계획을 확인해 주세요.');
      return;
    }
  }
  if (action !== 'analyze') retry = action;
  const hints = {analyze: '분석 결과를 받지 못했습니다. 다시 분석해 주세요.',
    preview: '미리보기 결과를 받지 못했습니다. 같은 선택으로 다시 시도해 주세요.',
    cancel: '취소 결과를 받지 못했습니다. 선택 다시 하기를 눌러 확인해 주세요.',
    confirm: '적용 결과를 받지 못했습니다. 같은 변경으로 다시 시도해 주세요.'};
  say(hints[action]);
}
function itemSection(parent, heading, texts) {
  if (texts.length) parent.append(element('h4', heading), list(texts));
}
function displayValue(kind, value) {
  if (kind === 'reps') return value.join('~') + '회';
  return String(value) + ({sets: '세트', rest_seconds: '초', position: '번째'}[kind] || '');
}
function showReport(data) {
  if (!data.analysis_id || !Number.isInteger(data.selection_revision) ||
      !Array.isArray(data.axes) || !Array.isArray(data.candidates)) throw Error('invalid report');
  analysis = data;
  selectionRevision = data.selection_revision;
  const findings = byId('reviewFindings');
  findings.replaceChildren();
  const source = data.source === 'model' ? '모델 종합' : '서버 분석';
  findings.append(element('h4', '점검 결과'), element('small', source + ' · 루틴 버전 ' + data.base_version));
  itemSection(findings, '유지할 점', data.keep || []);
  itemSection(findings, '개선 방향', data.advice || []);
  itemSection(findings, '판단을 보류한 점', data.uncertain || []);
  const evidence = new Map();
  for (const axis of data.axes) {
    const details = element('details');
    details.append(element('summary', axis.title), element('p', axis.summary));
    const entries = axis.evidence || [];
    for (const item of entries) evidence.set(item.id, item.text);
    if (entries.length) details.append(list(entries.map(item => item.text)));
    findings.append(details);
  }
  const choices = byId('reviewCandidates');
  choices.replaceChildren(element('h4', '적용할 변경 선택'));
  const options = element('div');
  options.className = 'review-options';
  for (const candidate of data.candidates) {
    const label = element('label');
    label.className = 'review-choice';
    const check = element('input');
    check.type = 'checkbox';
    check.value = candidate.id;
    check.onchange = updateControls;
    const kind = {sets: '세트 수', reps: '반복 범위', rest_seconds: '계획 휴식', position: '종목 순서'}[candidate.kind];
    const wording = candidate.exercise + ' · ' + kind + ' ' + displayValue(candidate.kind, candidate.before) +
      ' → ' + displayValue(candidate.kind, candidate.after);
    const description = element('span', wording);
    description.append(element('small', candidate.reason));
    const citations = (candidate.evidence_ids || []).map(id => evidence.get(id)).filter(Boolean);
    if (citations.length) description.append(element('small', citations.join(' · ')));
    label.append(check, description);
    options.append(label);
  }
  if (options.childElementCount) choices.append(options);
  else choices.append(element('p', '현재 적용할 변경 제안이 없습니다.'));
  form.hidden = true;
  report.hidden = false;
  byId('reviewPreview').hidden = !data.candidates.length;
  say('');
}
form.onsubmit = async event => {
  event.preventDefault();
  const weeklyPlan = [];
  for (const select of byId('reviewWeek').querySelectorAll('select')) {
    for (let i = 0; i < Number(select.value); i++) weeklyPlan.push(select.dataset.routine);
  }
  if (weeklyPlan.length > 7) { say('주간 루틴 계획을 7회 이내로 선택해 주세요.'); return; }
  const request = start('analyze');
  if (!request) return;
  say('루틴과 확정 기록을 분석하는 중…');
  try {
    const data = await post('/api/routine-review/analyze', {routine: context.routine,
      profile: {goal: byId('reviewGoal').value, priority: byId('reviewPriority').value, weekly_plan: weeklyPlan}}, request);
    showReport(data);
  } catch (error) {
    if (current(request)) failure(error, 'analyze');
  } finally { finish(request); }
};

byId('reviewPreview').onclick = async () => {
  if (!analysis || !selected().length) return;
  const request = start('preview');
  if (!request) return;
  say('선택한 변경을 확인하는 중…');
  try {
    const data = await post('/api/routine-review/preview', {
      analysis_id: analysis.analysis_id, selected_ids: selected(), selection_revision: selectionRevision,
    }, request);
    if (!Number.isInteger(data.selection_revision)) throw Error('invalid revision');
    if (data.state === 'unchanged') {
      clearReport();
      say('선택한 내용은 이미 현재 루틴과 같습니다.');
    } else {
      if (data.state !== 'awaiting_approval' || !/^[a-f0-9]{32}$/.test(data.result?.token) ||
          !Array.isArray(data.result.lines)) throw Error('invalid preview');
      token = data.result.token;
      selectionRevision = data.selection_revision;
      retry = null;
      byId('reviewChanges').replaceChildren(...data.result.lines.map(line => element('li', line)));
      const warnings = data.result.warnings || [];
      const details = byId('reviewWarningDetails');
      details.hidden = warnings.length === 0;
      details.open = false;
      byId('reviewWarningLabel').textContent = `확인할 사항 ${warnings.length}개`;
      byId('reviewWarnings').replaceChildren(...warnings.map(line => element('li', line)));
      report.hidden = true;
      final.hidden = false;
      say('아직 적용되지 않았습니다.');
    }
  } catch (error) {
    if (current(request)) failure(error, 'preview');
  } finally { finish(request); }
};
function done(message, refreshFailed = false) {
  clearReport();
  form.hidden = true;
  say(message);
  byId('reviewReload').hidden = !refreshFailed;
}
byId('reviewEdit').onclick = async () => {
  if (!analysis || !token) return;
  const request = start('cancel');
  if (!request) return;
  try {
    const data = await post('/api/routine-review/cancel', {
      analysis_id: analysis.analysis_id, selection_revision: selectionRevision,
    }, request);
    if (data.state === 'applied') {
      const result = await web.agentWorkout.syncRoutine(null, () => current(request));
      if (current(request)) done('이미 적용된 변경입니다.', result.refreshFailed || result.editor);
    } else {
      if (data.state !== 'cancelled' || !Number.isInteger(data.selection_revision)) throw Error('invalid revision');
      token = retry = null;
      selectionRevision = data.selection_revision;
      final.hidden = true;
      report.hidden = false;
      say('미리보기를 취소했습니다. 적용할 변경을 다시 선택하세요.');
    }
  } catch (error) {
    if (current(request)) failure(error, 'cancel');
  } finally { finish(request); }
};
byId('reviewApply').onclick = async () => {
  if (!token) return;
  const request = start('confirm');
  if (!request) return;
  say('임시 기록을 저장하고 변경을 적용하는 중…');
  try {
    const outcome = await web.agentWorkout.syncRoutine(
      () => post('/api/agent/confirm', {proposal_token: token}, request), () => current(request));
    if (!current(request)) return;
    if (outcome.editor === 'draft_failed') say('임시 기록을 저장하지 못했습니다. 운동 화면에서 저장을 다시 시도해 주세요.');
    else if (outcome.editor === 'busy') say('운동 기록 처리가 끝난 뒤 다시 적용해 주세요.');
    else if (outcome.reply?.state === 'applied') {
      done(outcome.refreshFailed ? '변경을 적용했습니다. 최신 루틴을 다시 조회해 주세요.' :
        '선택한 변경을 적용했습니다.', outcome.refreshFailed);
    } else throw Error('invalid confirmation');
  } catch (error) {
    if (current(request)) failure(error, 'confirm');
  } finally { finish(request); }
};
byId('reviewReload').onclick = async () => {
  const request = start('reload');
  if (!request) return;
  try {
    const result = await web.agentWorkout.syncRoutine(null, () => current(request));
    if (current(request)) done(result.refreshFailed || result.editor ? '최신 루틴을 불러오지 못했습니다.' :
      '최신 루틴을 표시했습니다.', result.refreshFailed || result.editor);
  } finally { finish(request); }
};
