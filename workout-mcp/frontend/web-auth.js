// Web-only sign-in shell. Inlined into /app before the widget script; not used inside ChatGPT.
window.workoutWeb = (() => {
  let resolveReady;
  let mounted = null;
  let displayedUserId;
  let activeUserId = null;
  let epoch = 0;
  let hasPendingDraft = () => false;
  let onSessionVisibility = () => {};
  const sessionListeners = new Set();
  const draftRecovery = '저장되지 않은 임시 기록이 이 탭에 있습니다. 기존 계정으로 다시 로그인해 저장하거나 복사하세요.';
  const ready = new Promise(resolve => { resolveReady = resolve; });
  const style = document.createElement('style');
  style.textContent = 'body.signed-out #mode,body.signed-out #selector,body.signed-out #session,body.signed-out #progressView,body.signed-out #status{display:none}'
    + '#webAuth{margin:4px 0 12px}#webAccount{display:flex;align-items:center;justify-content:space-between;gap:8px;font-size:13px;color:var(--sub)}'
    + '#webAccount button{padding:6px 10px;font-size:13px}#webSignIn{display:flex;justify-content:center}';
  document.head.append(style);

  const byId = id => document.getElementById(id);
  function shell() {
    if (byId('webAuth')) return;
    const box = document.createElement('section');
    box.id = 'webAuth';
    box.innerHTML = '<div id="webAccount" hidden><span id="webUser"></span><button type="button" id="webSignOut">로그아웃</button></div>'
      + '<div id="webSignIn"></div><p id="webAuthStatus" class="status" role="status"></p>';
    document.querySelector('main h1').after(box);
    byId('webSignOut').onclick = async () => {
      await window.Clerk.signOut();
      if (hasPendingDraft()) showSignIn('기록을 보려면 로그인하세요.');
      else location.reload();
    };
  }
  function unmountSignIn() {
    if (mounted) { window.Clerk.unmountSignIn(mounted); mounted = null; }
  }
  function protectWorkout(hidden) {
    const visibilityChanged = document.body.classList.contains('signed-out') !== hidden;
    document.body.classList.toggle('signed-out', hidden);
    if (visibilityChanged) onSessionVisibility(!hidden);
  }
  function showOtherAccount() {
    changeActiveUser(null);
    protectWorkout(true);
    byId('webAccount').hidden = true;
    if (!hasPendingDraft()) {
      location.reload();
      return;
    }
    unmountSignIn();
    byId('webUser').textContent = '다른 계정으로 로그인됨';
    byId('webAuthStatus').textContent = draftRecovery;
    byId('webAccount').hidden = false;
  }
  function signedIn() {
    shell();
    const userId = window.Clerk.user?.id;
    if (!userId) return showSignIn('기록을 보려면 로그인하세요.');
    if (displayedUserId && displayedUserId !== userId) return showOtherAccount();
    displayedUserId = userId;
    changeActiveUser(userId);
    unmountSignIn();
    protectWorkout(false);
    byId('webUser').textContent = window.Clerk.user?.primaryEmailAddress?.emailAddress || '로그인됨';
    byId('webAccount').hidden = false;
    byId('webAuthStatus').textContent = '';
    resolveReady();
  }
  function showSignIn(message) {
    shell();
    const userId = window.Clerk?.user?.id;
    if (window.Clerk?.session && displayedUserId && userId && userId !== displayedUserId) return showOtherAccount();
    changeActiveUser(null);
    protectWorkout(true);
    byId('webAccount').hidden = true;
    byId('webAuthStatus').textContent = hasPendingDraft() ? draftRecovery : message;
    if (!mounted && window.Clerk?.loaded) { mounted = byId('webSignIn'); window.Clerk.mountSignIn(mounted); }
  }

  function changeActiveUser(userId) {
    if (userId === activeUserId) return;
    activeUserId = userId;
    epoch++;
    sessionListeners.forEach(listener => listener(Boolean(activeUserId)));
  }

  window.addEventListener('load', async () => {
    shell();
    document.body.classList.add('signed-out');
    try {
      await window.Clerk.load({ ui: { ClerkUI: window.__internal_ClerkUICtor } });
    } catch (error) {
      byId('webAuthStatus').textContent = '로그인 서비스를 불러오지 못했습니다. 새로고침해 주세요. ' + (error?.message || '');
      return;
    }
    if (window.Clerk.isSignedIn) signedIn();
    else showSignIn('기록을 보려면 로그인하세요.');
    window.Clerk.addListener(({ session }) => {
      if (session) signedIn();
      else showSignIn('기록을 보려면 로그인하세요.');
    });
  });

  return {
    ready,
    endpoint: '/api/tool',
    sessionEpoch: () => epoch,
    addSessionListener: listener => {
      sessionListeners.add(listener);
      listener(Boolean(activeUserId));
    },
    setDraftGuard: check => { hasPendingDraft = check; },
    setSessionVisibilityListener: listener => { onSessionVisibility = listener; },
    token: async () => {
      const session = window.Clerk?.session;
      return session && window.Clerk.user?.id === displayedUserId ? session.getToken() : null;
    },
    unauthorized: () => showSignIn('로그인이 만료되었습니다. 다시 로그인해 주세요.'),
  };
})();
