(() => {
  const fileInput = document.getElementById('pdf-file');
  const uploadText = document.getElementById('upload-button-text');
  const emptyDocument = document.getElementById('document-empty');
  const loadedDocument = document.getElementById('document-loaded');
  const progress = document.getElementById('progress');
  const progressMessage = document.getElementById('progress-message');
  const progressCount = document.getElementById('progress-count');
  const progressBar = document.getElementById('progress-bar');
  const clearButton = document.getElementById('clear-document');
  const question = document.getElementById('question');
  const sendButton = document.getElementById('send-button');
  const form = document.getElementById('ask-form');
  const messages = document.getElementById('messages');
  const welcome = document.getElementById('welcome');
  const errorBox = document.getElementById('inline-error');
  const toast = document.getElementById('toast');
  let busy = false;
  let hasDocument = false;
  let pollTimer = null;

  function showError(message) {
    errorBox.textContent = message;
    errorBox.hidden = false;
  }
  function clearError() {
    errorBox.textContent = '';
    errorBox.hidden = true;
  }
  function setComposerState() {
    question.disabled = !hasDocument || busy;
    sendButton.disabled = !hasDocument || busy || !question.value.trim();
    question.placeholder = hasDocument ? 'Ask anything about this document…' : 'Upload a PDF to start asking questions…';
  }
  function setReady(documentInfo) {
    hasDocument = Boolean(documentInfo);
    emptyDocument.hidden = hasDocument;
    loadedDocument.hidden = !hasDocument;
    clearButton.hidden = !hasDocument;
    if (documentInfo) {
      window.document.getElementById('document-name').textContent = documentInfo.name;
      window.document.getElementById('page-count').textContent = String(documentInfo.pages);
      window.document.getElementById('chunk-count').textContent = String(documentInfo.chunks);
    }
    setComposerState();
  }
  function appendMessage(role, text, sources = []) {
    welcome.hidden = true;
    const row = window.document.createElement('article');
    row.className = `message ${role}`;
    if (role === 'assistant') {
      const avatar = window.document.createElement('div');
      avatar.className = 'avatar';
      avatar.textContent = 'J';
      row.append(avatar);
    }
    const content = window.document.createElement('div');
    content.className = 'message-content';
    if (role === 'assistant') {
      const meta = window.document.createElement('div');
      meta.className = 'message-meta';
      meta.textContent = 'JARVIS';
      content.append(meta);
    }
    const body = window.document.createElement('div');
    body.className = 'message-text';
    body.textContent = text;
    content.append(body);
    if (role === 'assistant' && sources.length) {
      const sourceArea = window.document.createElement('div');
      sourceArea.className = 'sources';
      const label = window.document.createElement('span');
      label.className = 'sources-label';
      label.textContent = 'Sources';
      sourceArea.append(label);
      [...new Set(sources)].sort((a, b) => a - b).forEach((page) => {
        const badge = window.document.createElement('span');
        badge.className = 'source-badge';
        const icon = window.document.createElement('i');
        icon.textContent = '▤';
        badge.append(icon, window.document.createTextNode(`Page ${page}`));
        sourceArea.append(badge);
      });
      content.append(sourceArea);
    }
    row.append(content);
    if (role === 'user') {
      row.setAttribute('aria-label', 'Your question');
    }
    messages.append(row);
    row.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }
  function addThinking() {
    const row = window.document.createElement('div');
    row.className = 'thinking';
    row.id = 'thinking';
    const avatar = window.document.createElement('div');
    avatar.className = 'avatar';
    avatar.textContent = 'J';
    const copy = window.document.createElement('div');
    copy.className = 'thinking-copy';
    copy.append(window.document.createTextNode('JARVIS is thinking'));
    const dots = window.document.createElement('span');
    dots.className = 'typing-dots';
    for (let i = 0; i < 3; i += 1) dots.append(window.document.createElement('i'));
    copy.append(dots);
    row.append(avatar, copy);
    messages.append(row);
    row.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }
  async function apiStatus() {
    const response = await fetch('/api/status', { cache: 'no-store' });
    if (!response.ok) return;
    const status = await response.json();
    if (status.stage === 'embedding') {
      progress.hidden = false;
      progressMessage.textContent = 'Creating local search index…';
      progressCount.textContent = `${status.processed} / ${status.total}`;
      progressBar.style.width = status.total ? `${Math.max(5, status.processed / status.total * 100)}%` : '5%';
    } else if (status.stage === 'extracting') {
      progress.hidden = false;
      progressMessage.textContent = 'Reading PDF pages…';
    }
  }
  function startPolling() {
    pollTimer = window.setInterval(() => apiStatus().catch(() => {}), 450);
  }
  function stopPolling() {
    if (pollTimer) window.clearInterval(pollTimer);
    pollTimer = null;
  }

  fileInput.addEventListener('change', async () => {
    const file = fileInput.files?.[0];
    if (!file) return;
    clearError();
    if (!file.name.toLowerCase().endsWith('.pdf') || (file.type && file.type !== 'application/pdf')) {
      showError('Please select a PDF file.');
      fileInput.value = '';
      return;
    }
    if (file.size > 25 * 1024 * 1024) {
      showError('This PDF is larger than the 25 MB demo limit.');
      fileInput.value = '';
      return;
    }
    uploadText.textContent = 'Processing…';
    progress.hidden = false;
    progressMessage.textContent = 'Starting document processing…';
    progressCount.textContent = '';
    progressBar.style.width = '5%';
    startPolling();
    try {
      const response = await fetch('/api/upload', {
        method: 'POST',
        headers: { 'Content-Type': 'application/pdf', 'X-File-Name': encodeURIComponent(file.name) },
        body: file,
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'JARVIS could not process this PDF.');
      setReady(data.document);
      messages.replaceChildren();
      welcome.hidden = false;
      progress.hidden = true;
      toast.textContent = 'Document ready · you can start asking questions';
      toast.classList.add('visible');
      window.setTimeout(() => toast.classList.remove('visible'), 2600);
    } catch (error) {
      showError(error.message || 'Document processing failed. Please try again.');
      try {
        const response = await fetch('/api/status', { cache: 'no-store' });
        const status = await response.json();
        if (status.document) {
          setReady(status.document);
          uploadText.textContent = 'Analyze another PDF';
        }
      } catch (_) {
        // The original processing error is already visible in the interface.
      }
    } finally {
      stopPolling();
      progress.hidden = true;
      uploadText.textContent = hasDocument ? 'Analyze another PDF' : 'Choose a PDF';
      fileInput.value = '';
    }
  });

  clearButton.addEventListener('click', async () => {
    clearError();
    try {
      const response = await fetch('/api/clear', { method: 'POST' });
      if (!response.ok) throw new Error('Could not clear the current document.');
      setReady(null);
      messages.replaceChildren();
      welcome.hidden = false;
      uploadText.textContent = 'Choose a PDF';
      toast.textContent = 'Document cleared';
      toast.classList.add('visible');
      window.setTimeout(() => toast.classList.remove('visible'), 1700);
    } catch (error) {
      showError(error.message);
    }
  });

  async function submitQuestion(value) {
    const clean = value.trim();
    if (!clean || busy || !hasDocument) return;
    clearError();
    appendMessage('user', clean);
    question.value = '';
    busy = true;
    setComposerState();
    addThinking();
    try {
      const response = await fetch('/api/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: clean }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'JARVIS could not answer right now.');
      appendMessage('assistant', data.answer, data.sources || []);
    } catch (error) {
      appendMessage('assistant', error.message || 'JARVIS could not answer right now.');
    } finally {
      window.document.getElementById('thinking')?.remove();
      busy = false;
      setComposerState();
      question.focus();
    }
  }
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    submitQuestion(question.value);
  });
  question.addEventListener('input', () => {
    question.style.height = 'auto';
    question.style.height = `${Math.min(question.scrollHeight, 160)}px`;
    setComposerState();
  });
  question.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      form.requestSubmit();
    }
  });
  window.document.querySelectorAll('.suggestion').forEach((button) => {
    button.addEventListener('click', () => {
      if (!hasDocument) {
        showError('Upload a document first, then try a suggested question.');
        return;
      }
      submitQuestion(button.dataset.question || '');
    });
  });

  fetch('/api/status', { cache: 'no-store' }).then((response) => response.json()).then((status) => {
    if (status.document) {
      setReady(status.document);
      uploadText.textContent = 'Analyze another PDF';
    }
  }).catch(() => showError('Could not connect to the local JARVIS service. Refresh the page or restart JARVIS.'));
  setComposerState();
})();
