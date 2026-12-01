(() => {
  'use strict';
  const status = document.getElementById('seStatus');
  document.querySelectorAll('a[href^="#source-"]').forEach(link => link.addEventListener('click', () => {
    const source = document.getElementById(link.getAttribute('href').slice(1));
    const details = source?.closest('details');
    if (details) details.open = true;
  }));
  document.querySelectorAll('[data-copy-link]').forEach(button => button.addEventListener('click', async () => {
    const input = document.getElementById(button.dataset.copyLink);
    try { await navigator.clipboard.writeText(input.value); status.textContent = 'Link copied. Ready to paste into your message.'; }
    catch (_) { input.focus(); input.select(); status.textContent = 'Select and copy this link.'; }
  }));
  document.querySelectorAll('[data-print]').forEach(button => button.addEventListener('click', () => window.print()));
  document.querySelectorAll('form[data-working]').forEach(form => form.addEventListener('submit', event => {
    if (form.dataset.busy) { event.preventDefault(); return; }
    form.dataset.busy = '1';
    // Keep the submitter enabled so its action value is included in the POST.
    form.setAttribute('aria-busy', 'true');
    if(event.submitter){event.submitter.dataset.idleLabel=event.submitter.textContent;event.submitter.textContent='Working…';}
    if (status) status.textContent = 'Working… This may take a few seconds.';
  }));
  window.addEventListener('pageshow', () => document.querySelectorAll('form[data-working]').forEach(form => {
    delete form.dataset.busy; form.removeAttribute('aria-busy');
    form.querySelectorAll('[data-idle-label]').forEach(button => {button.textContent=button.dataset.idleLabel;delete button.dataset.idleLabel;});
  }));
  const view = document.getElementById('prospectView');
  if (view) {
    const record = () => {
      if (document.visibilityState !== 'visible') return;
      document.removeEventListener('visibilitychange', record);
      fetch(view.action, {method: 'POST', body: new FormData(view), credentials: 'same-origin', keepalive: true}).catch(() => {});
    };
    document.addEventListener('visibilitychange', record); record();
  }
  const dialog = document.getElementById('prospectGuru');
  if (!dialog) return;
  const mount = document.getElementById('prospectGuruMount');
  let frame = null, loaded = false;
  const finish = () => { dialog.close(); dialog.classList.remove('se-browsing'); mount.replaceChildren(); frame = null; loaded = false; };
  document.querySelector('[data-open-prospect-guru]')?.addEventListener('click', () => {
    if (!frame) {
      frame = document.createElement('iframe'); frame.src = mount.dataset.src;
      frame.title = 'Talk to Guru about your business'; frame.allow = 'microphone; autoplay';
      frame.referrerPolicy = 'no-referrer'; frame.addEventListener('load', () => { loaded = true; });
      mount.appendChild(frame);
    }
    dialog.showModal();
  });
  const close = () => {
    if (!frame || !loaded) { finish(); return; }
    frame.contentWindow.postMessage({source: 'aibg-prospect-host', type: 'close'}, location.origin);
    if (status) status.textContent = 'Ending the conversation. If the connection is interrupted, use End call in Guru’s window to retry.';
  };
  document.querySelector('[data-close-prospect-guru]')?.addEventListener('click', close);
  dialog.addEventListener('cancel', event => { event.preventDefault(); close(); });
  window.addEventListener('message', event => {
    if (event.origin !== location.origin || event.source !== frame?.contentWindow || event.data?.source !== 'aibg-prospect-guru') return;
    if (['close', 'closed'].includes(event.data.type)) { finish(); if(status) status.textContent = 'Conversation ended.'; }
    if (event.data.type === 'browse') dialog.classList.add('se-browsing');
  });
})();
