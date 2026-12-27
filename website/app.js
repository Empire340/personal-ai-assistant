(() => {
  const landing = document.querySelector('#landing-view');
  const app = document.querySelector('#app-view');
  const modal = document.querySelector('#auth-modal');
  const modalTitle = document.querySelector('#modal-title');
  const modalCopy = document.querySelector('#modal-copy');
  const toast = document.querySelector('#toast');
  let toastTimer;
  let activeView = 'chat';
  let currentVoiceText = '';

  function showToast(message) {
    toast.textContent = message;
    toast.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove('show'), 2500);
  }

  function openDashboard(view = 'chat') {
    landing.classList.add('hidden');
    app.classList.remove('hidden');
    document.querySelector('.footer').classList.add('hidden');
    setView(view);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  function openLanding() {
    app.classList.add('hidden');
    landing.classList.remove('hidden');
    document.querySelector('.footer').classList.remove('hidden');
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  function setView(view) {
    activeView = view;
    document.querySelectorAll('.workspace-panel').forEach(panel => panel.classList.add('hidden'));
    const panel = document.querySelector(`#${view}-panel`);
    if (panel) panel.classList.remove('hidden');
    document.querySelectorAll('.side-link').forEach(link => link.classList.toggle('active', link.dataset.view === view));
    document.querySelector('#crumb-current').textContent = view.toUpperCase();
  }

  document.querySelectorAll('[data-open-auth]').forEach(button => {
    button.addEventListener('click', () => {
      const signup = button.dataset.openAuth === 'signup';
      modalTitle.textContent = signup ? 'Let’s make it personal.' : 'Welcome back.';
      modalCopy.textContent = signup ? 'Create your own space to think, make, and share.' : 'Sign-in is a backend feature. You can still explore the demo workspace.';
      modal.classList.remove('hidden');
      document.querySelector('#auth-email').focus();
    });
  });

  document.querySelector('.modal-close').addEventListener('click', () => modal.classList.add('hidden'));
  modal.addEventListener('click', event => { if (event.target === modal) modal.classList.add('hidden'); });
  document.addEventListener('keydown', event => { if (event.key === 'Escape') modal.classList.add('hidden'); });
  document.querySelector('#auth-form').addEventListener('submit', event => {
    event.preventDefault();
    modal.classList.add('hidden');
    openDashboard('chat');
    showToast('Welcome to your Empire AI demo space.');
  });

  document.querySelectorAll('[data-nav="home"]').forEach(link => link.addEventListener('click', event => { event.preventDefault(); openLanding(); }));
  document.querySelectorAll('[data-scroll]').forEach(link => link.addEventListener('click', event => {
    event.preventDefault();
    document.querySelector(`#${link.dataset.scroll}`).scrollIntoView({ behavior: 'smooth' });
  }));
  document.querySelectorAll('[data-view]').forEach(button => button.addEventListener('click', () => setView(button.dataset.view)));
  document.querySelector('#new-chat').addEventListener('click', () => {
    document.querySelector('#messages').innerHTML = '<div class="day-stamp">TODAY · JUST NOW</div><div class="message assistant-message"><span class="message-mark">m</span><div><p>Fresh start. What would you like to think through?</p><span class="message-time">just now</span></div></div>';
    document.querySelector('#chat-input').focus();
  });

  function addMessage(text, fromUser) {
    const messages = document.querySelector('#messages');
    const wrapper = document.createElement('div');
    wrapper.className = `message ${fromUser ? 'user-message' : 'assistant-message'}`;
    if (!fromUser) {
      const mark = document.createElement('span');
      mark.className = 'message-mark';
      mark.textContent = 'm';
      wrapper.append(mark);
    }
    const content = document.createElement('div');
    const paragraph = document.createElement('p');
    paragraph.textContent = text;
    const time = document.createElement('span');
    time.className = 'message-time';
    time.textContent = 'just now';
    content.append(paragraph, time);
    wrapper.append(content);
    messages.append(wrapper);
    messages.scrollTop = messages.scrollHeight;
  }

  function respondToChat(text) {
    const lower = text.toLowerCase();
    let reply = 'I’m here with you. Tell me a little more about what would feel useful next.';
    if (lower.includes('voice')) reply = 'That could make a lovely voice note. I’ve opened Voice Studio so you can shape the words and choose a feeling.';
    else if (lower.includes('thank')) reply = 'Let’s keep it warm and genuine. What’s the one thing you most want them to know?';
    else if (lower.includes('casual')) reply = 'Sure — I can make it more relaxed and conversational. This prototype keeps the sample chat local.';
    setTimeout(() => addMessage(reply, false), 350);
    if (lower.includes('voice')) setTimeout(() => setView('voice'), 500);
  }

  document.querySelector('#chat-form').addEventListener('submit', event => {
    event.preventDefault();
    const input = document.querySelector('#chat-input');
    const value = input.value.trim();
    if (!value) return;
    addMessage(value, true);
    input.value = '';
    respondToChat(value);
  });
  document.querySelectorAll('[data-prompt]').forEach(button => button.addEventListener('click', () => {
    if (button.dataset.prompt.includes('voice')) { setView('voice'); return; }
    document.querySelector('#chat-input').value = button.dataset.prompt;
    document.querySelector('#chat-input').focus();
  }));

  const voiceText = document.querySelector('#voice-text');
  voiceText.addEventListener('input', () => {
    const words = voiceText.value.trim() ? voiceText.value.trim().split(/\s+/).length : 0;
    document.querySelector('#word-count').textContent = `${words} ${words === 1 ? 'word' : 'words'}`;
  });
  document.querySelectorAll('[data-fill]').forEach(button => button.addEventListener('click', () => {
    voiceText.value = button.dataset.fill;
    voiceText.dispatchEvent(new Event('input'));
    voiceText.focus();
  }));

  function updateVoicePreview(text) {
    currentVoiceText = text.trim();
    const canSpeak = 'speechSynthesis' in window && 'SpeechSynthesisUtterance' in window;
    document.querySelector('#play-voice').disabled = !currentVoiceText || !canSpeak;
    document.querySelector('#download-note').disabled = !currentVoiceText;
    document.querySelector('#preview-status').textContent = currentVoiceText ? 'PREVIEW READY' : 'READY WHEN YOU ARE';
    document.querySelector('#preview-duration').textContent = currentVoiceText ? `${Math.max(5, Math.round(currentVoiceText.split(/\s+/).length / 2.4))} sec · ${document.querySelector('#emotion-choice').value}` : 'Your note will appear here';
  }
  document.querySelector('#generate-voice').addEventListener('click', () => {
    if (!voiceText.value.trim()) { voiceText.focus(); showToast('Add a few words to your note first.'); return; }
    updateVoicePreview(voiceText.value);
    document.querySelector('#preview-wave').classList.add('playing');
    setTimeout(() => document.querySelector('#preview-wave').classList.remove('playing'), 1500);
    showToast('Your voice note preview is ready.');
  });
  document.querySelector('#emotion-choice').addEventListener('change', () => { if (currentVoiceText) updateVoicePreview(currentVoiceText); });
  document.querySelector('#play-voice').addEventListener('click', () => {
    if (!currentVoiceText || !('speechSynthesis' in window)) { showToast('Voice preview is not supported by this browser.'); return; }
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(currentVoiceText);
    utterance.rate = document.querySelector('#emotion-choice').value === 'joyful' ? 1.08 : document.querySelector('#emotion-choice').value === 'calm' ? .88 : 1;
    utterance.pitch = document.querySelector('#emotion-choice').value === 'joyful' ? 1.08 : 1;
    const voices = window.speechSynthesis.getVoices();
    const preferred = voices.find(voice => /natural|samantha|aria|jenny|zira/i.test(voice.name));
    if (preferred) utterance.voice = preferred;
    utterance.onstart = () => document.querySelector('#preview-wave').classList.add('playing');
    utterance.onend = () => document.querySelector('#preview-wave').classList.remove('playing');
    window.speechSynthesis.speak(utterance);
  });
  document.querySelector('#download-note').addEventListener('click', () => {
    if (!currentVoiceText) return;
    const file = new Blob([currentVoiceText], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(file);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = 'empire-voice-note.txt';
    anchor.click();
    URL.revokeObjectURL(url);
  });
  document.querySelectorAll('[data-share]').forEach(button => button.addEventListener('click', async () => {
    if (!currentVoiceText) { showToast('Create a voice note preview first.'); return; }
    if (button.dataset.share === 'Copy link') {
      try { await navigator.clipboard.writeText(currentVoiceText); showToast('Note text copied.'); }
      catch { showToast('Sharing needs a connected account in the full product.'); }
    } else showToast(`${button.dataset.share} publishing needs a connected account.`);
  }));
  document.querySelectorAll('[data-speak]').forEach(button => button.addEventListener('click', () => {
    if (!('speechSynthesis' in window)) { showToast('Voice preview is not supported by this browser.'); return; }
    const utterance = new SpeechSynthesisUtterance(button.dataset.speak);
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(utterance);
  }));
  document.querySelector('#clear-memory').addEventListener('click', () => {
    if (confirm('Reset the sample memory shown in this demo?')) showToast('Sample memory reset. A real account needs secure saved preferences.');
  });
  document.querySelector('#add-memory').addEventListener('click', () => showToast('Memory editing will connect to your account in the full product.'));
  document.querySelectorAll('.preference-edit').forEach(button => button.addEventListener('click', () => showToast('Preference editing will connect to your account in the full product.')));

  document.querySelectorAll('.recent-link').forEach(button => button.addEventListener('click', () => {
    setView('chat');
    showToast(`Opened “${button.textContent}” in the demo.`);
  }));
})();
