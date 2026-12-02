// Web-only sign-in shell. Inlined into /app before the widget script; not used inside ChatGPT.
window.workoutWeb = (() => {
  let resolveReady;
  let mounted = null;
  let displayedUserId;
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
    byId('webSignOut').onclick = () => window.Clerk.signOut().then(() => location.reload());
  }
  function signedIn() {
    shell();
    const userId = window.Clerk.user?.id;
    if (!userId) return showSignIn('기록을 보려면 로그인하세요.');
    if (displayedUserId && displayedUserId !== userId) {
      // A different account must start without the previous account's rendered records or draft state.
      document.body.classList.add('signed-out');
      location.reload();
      return;
    }
    displayedUserId = userId;
    if (mounted) { window.Clerk.unmountSignIn(mounted); mounted = null; }
    document.body.classList.remove('signed-out');
    byId('webUser').textContent = window.Clerk.user?.primaryEmailAddress?.emailAddress || '로그인됨';
    byId('webAccount').hidden = false;
    byId('webAuthStatus').textContent = '';
    resolveReady();
  }
  function showSignIn(message) {
    shell();
    document.body.classList.add('signed-out');
    byId('webAccount').hidden = true;
    byId('webAuthStatus').textContent = message || '';
    if (!mounted && window.Clerk?.loaded) { mounted = byId('webSignIn'); window.Clerk.mountSignIn(mounted); }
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
    token: async () => {
      const session = window.Clerk?.session;
      return session && window.Clerk.user?.id === displayedUserId ? session.getToken() : null;
    },
    unauthorized: () => showSignIn('로그인이 만료되었습니다. 다시 로그인해 주세요.'),
  };
})();
