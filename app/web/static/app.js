(() => {
  const csrfToken = window.document.querySelector('meta[name="jarvis-csrf-token"]')?.content || '';
  const fileInput = window.document.getElementById('pdf-file');
  const uploadText = window.document.getElementById('upload-button-text');
  const emptyDocument = window.document.getElementById('document-empty');
  const loadedDocument = window.document.getElementById('document-loaded');
  const progress = window.document.getElementById('progress');
  const progressMessage = window.document.getElementById('progress-message');
  const progressCount = window.document.getElementById('progress-count');
  const progressBar = window.document.getElementById('progress-bar');
  const clearButton = window.document.getElementById('clear-document');
  const question = window.document.getElementById('question');
  const sendButton = window.document.getElementById('send-button');
  const form = window.document.getElementById('ask-form');
  const documentMessages = window.document.getElementById('messages');
  const documentWelcome = window.document.getElementById('welcome');
  const errorBox = window.document.getElementById('inline-error');
  const toast = window.document.getElementById('toast');
  const chatMessages = window.document.getElementById('chat-messages');
  const chatWelcome = window.document.getElementById('chat-welcome');
  const chatInput = window.document.getElementById('chat-input');
  const chatSend = window.document.getElementById('chat-send');
  const actionInput = window.document.getElementById('action-input');
  const actionSend = window.document.getElementById('action-send');
  let busyDocument = false;
  let busyChat = false;
  let busyAction = false;
  let hasDocument = false;
  let pollTimer = null;
  const chatHistory = [];

  function mutationHeaders(contentType, extra = {}) {
    return { 'Content-Type': contentType, 'X-JARVIS-CSRF': csrfToken, ...extra };
  }
  function showError(message) {
    errorBox.textContent = message;
    errorBox.hidden = false;
  }
  function clearError() {
    errorBox.textContent = '';
    errorBox.hidden = true;
  }
  function setComposerState() {
    question.disabled = !hasDocument || busyDocument;
    sendButton.disabled = !hasDocument || busyDocument || !question.value.trim();
    question.placeholder = hasDocument ? 'Ask anything about this document…' : 'Upload a PDF to start asking questions…';
    chatInput.disabled = busyChat;
    chatSend.disabled = busyChat || !chatInput.value.trim();
    actionInput.disabled = busyAction;
    actionSend.disabled = busyAction || !actionInput.value.trim();
  }
  function setMode(mode) {
    const labels = {
      chat: ['LOCAL AI ASSISTANT', 'AI Chat'],
      document: ['YOUR DOCUMENT, UNDERSTOOD', 'Document Q&A'],
      actions: ['CONTROLLED COMPUTER ACTIONS', 'Computer Actions'],
    };
    for (const button of window.document.querySelectorAll('[data-mode-button]')) {
      const selected = button.dataset.modeButton === mode;
      button.classList.toggle('active', selected);
      button.setAttribute('aria-pressed', String(selected));
    }
    for (const section of window.document.querySelectorAll('.mode-view')) {
      section.hidden = section.id !== `mode-${mode}`;
    }
    window.document.getElementById('mode-eyebrow').textContent = labels[mode][0];
    window.document.getElementById('mode-title').textContent = labels[mode][1];
    if (mode === 'chat') chatInput.focus();
    if (mode === 'document' && hasDocument) question.focus();
    if (mode === 'actions') actionInput.focus();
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
  function appendMessage(container, welcome, role, text, sources = []) {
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
    const validSources = sources.filter((page) => Number.isInteger(page) && page > 0);
    if (role === 'assistant' && validSources.length) {
      const sourceArea = window.document.createElement('div');
      sourceArea.className = 'sources';
      const label = window.document.createElement('span');
      label.className = 'sources-label';
      label.textContent = 'Sources';
      sourceArea.append(label);
      [...new Set(validSources)].sort((a, b) => a - b).forEach((page) => {
        const badge = window.document.createElement('span');
        badge.className = 'source-badge';
        badge.textContent = `Page ${page}`;
        sourceArea.append(badge);
      });
      content.append(sourceArea);
    }
    row.append(content);
    container.append(row);
    row.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }
  function addThinking(container, id) {
    const row = window.document.createElement('div');
    row.className = 'thinking';
    row.id = id;
    const avatar = window.document.createElement('div');
    avatar.className = 'avatar';
    avatar.textContent = 'J';
    const copy = window.document.createElement('div');
    copy.className = 'thinking-copy';
    copy.textContent = 'JARVIS is thinking…';
    row.append(avatar, copy);
    container.append(row);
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
  async function responseJson(response, fallback) {
    let data;
    try {
      data = await response.json();
    } catch (_) {
      throw new Error(fallback);
    }
    if (!response.ok) throw new Error(data.error || fallback);
    return data;
  }

  for (const button of window.document.querySelectorAll('[data-mode-button]')) {
    button.addEventListener('click', () => setMode(button.dataset.modeButton));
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
        headers: mutationHeaders('application/pdf', { 'X-File-Name': encodeURIComponent(file.name) }),
        body: file,
      });
      const data = await responseJson(response, 'JARVIS could not process this PDF.');
      setReady(data.document);
      documentMessages.replaceChildren();
      documentWelcome.hidden = false;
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
      const response = await fetch('/api/clear', {
        method: 'POST',
        headers: mutationHeaders('application/json'),
        body: '{}',
      });
      await responseJson(response, 'Could not clear the current document.');
      setReady(null);
      documentMessages.replaceChildren();
      documentWelcome.hidden = false;
      uploadText.textContent = 'Choose a PDF';
      toast.textContent = 'Document cleared';
      toast.classList.add('visible');
      window.setTimeout(() => toast.classList.remove('visible'), 1700);
    } catch (error) {
      showError(error.message || 'Could not clear the current document.');
    }
  });

  async function submitDocumentQuestion(value) {
    const clean = value.trim();
    if (!clean || busyDocument || !hasDocument) return;
    clearError();
    appendMessage(documentMessages, documentWelcome, 'user', clean);
    question.value = '';
    busyDocument = true;
    setComposerState();
    addThinking(documentMessages, 'document-thinking');
    try {
      const response = await fetch('/api/ask', {
        method: 'POST',
        headers: mutationHeaders('application/json'),
        body: JSON.stringify({ question: clean }),
      });
      const data = await responseJson(response, 'JARVIS could not answer right now.');
      appendMessage(documentMessages, documentWelcome, 'assistant', data.answer, data.sources || []);
    } catch (error) {
      appendMessage(documentMessages, documentWelcome, 'assistant', error.message || 'JARVIS could not answer right now.');
    } finally {
      window.document.getElementById('document-thinking')?.remove();
      busyDocument = false;
      setComposerState();
      question.focus();
    }
  }
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    submitDocumentQuestion(question.value);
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
      submitDocumentQuestion(button.dataset.question || '');
    });
  });

  async function submitChat(value) {
    const clean = value.trim();
    if (!clean || busyChat) return;
    appendMessage(chatMessages, chatWelcome, 'user', clean);
    chatInput.value = '';
    busyChat = true;
    setComposerState();
    addThinking(chatMessages, 'chat-thinking');
    const history = chatHistory.slice(-12);
    chatHistory.push({ role: 'user', content: clean });
    try {
      const response = await fetch('/api/chat', {
        method: 'POST',
        headers: mutationHeaders('application/json'),
        body: JSON.stringify({ message: clean, history }),
      });
      const data = await responseJson(response, 'JARVIS chat failed. Try again.');
      appendMessage(chatMessages, chatWelcome, 'assistant', data.answer);
      chatHistory.push({ role: 'assistant', content: data.answer });
    } catch (error) {
      appendMessage(chatMessages, chatWelcome, 'assistant', error.message || 'JARVIS chat failed. Try again.');
    } finally {
      window.document.getElementById('chat-thinking')?.remove();
      busyChat = false;
      setComposerState();
      chatInput.focus();
    }
  }
  window.document.getElementById('chat-form').addEventListener('submit', (event) => {
    event.preventDefault();
    submitChat(chatInput.value);
  });
  window.document.getElementById('clear-chat').addEventListener('click', () => {
    chatHistory.length = 0;
    chatMessages.replaceChildren();
    chatWelcome.hidden = false;
  });
  chatInput.addEventListener('input', () => {
    chatInput.style.height = 'auto';
    chatInput.style.height = `${Math.min(chatInput.scrollHeight, 160)}px`;
    setComposerState();
  });
  chatInput.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      window.document.getElementById('chat-form').requestSubmit();
    }
  });

  function showActionResult(data) {
    const result = window.document.getElementById('action-result');
    result.replaceChildren();
    result.className = `action-result ${data.status || 'failure'}`;
    const heading = window.document.createElement('strong');
    const successful = data.status === 'success';
    heading.textContent = successful ? 'Action completed' : data.status === 'clarification' ? 'Please clarify' : data.status === 'denied' ? 'Action denied' : 'Action unavailable';
    result.append(heading);
    const dataValues = data.data || {};
    if (!successful) {
      const message = window.document.createElement('p');
      message.textContent = data.message || 'JARVIS could not complete that request.';
      result.append(message);
    } else if (data.tool === 'get_local_time') {
      const message = window.document.createElement('p');
      message.textContent = `Current local time: ${dataValues.time} (${dataValues.timezone})`;
      result.append(message);
    } else if (data.tool === 'open_application') {
      const labels = { notepad: 'Notepad', calculator: 'Calculator', vscode: 'VS Code', chrome: 'Chrome' };
      const message = window.document.createElement('p');
      message.textContent = `Launch request sent for ${labels[dataValues.application] || 'the approved application'}.`;
      result.append(message);
    } else if (data.tool === 'create_folder') {
      const message = window.document.createElement('p');
      message.textContent = `Created folder: ${dataValues.name}`;
      result.append(message);
    } else if (data.tool === 'list_downloads') {
      const files = Array.isArray(dataValues.files) ? dataValues.files.filter((name) => typeof name === 'string') : [];
      const message = window.document.createElement('p');
      message.textContent = files.length ? `Found ${files.length} file(s) in the configured Downloads directory:` : 'The configured Downloads directory contains no regular files.';
      result.append(message);
      if (files.length) {
        const list = window.document.createElement('ul');
        files.forEach((name) => {
          const item = window.document.createElement('li');
          item.textContent = name;
          list.append(item);
        });
        result.append(list);
      }
    }
    result.hidden = false;
  }
  window.document.getElementById('action-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const command = actionInput.value.trim();
    if (!command || busyAction) return;
    window.document.getElementById('action-error').hidden = true;
    const result = window.document.getElementById('action-result');
    result.hidden = true;
    actionInput.value = '';
    busyAction = true;
    setComposerState();
    try {
      const response = await fetch('/api/action', {
        method: 'POST',
        headers: mutationHeaders('application/json'),
        body: JSON.stringify({ command }),
      });
      showActionResult(await responseJson(response, 'JARVIS could not process this action.'));
    } catch (error) {
      const message = window.document.getElementById('action-error');
      message.textContent = error.message || 'JARVIS could not process this action.';
      message.hidden = false;
    } finally {
      busyAction = false;
      setComposerState();
      actionInput.focus();
    }
  });
  actionInput.addEventListener('input', setComposerState);
  actionInput.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      window.document.getElementById('action-form').requestSubmit();
    }
  });

  fetch('/api/status', { cache: 'no-store' }).then((response) => response.json()).then((status) => {
    if (status.document) {
      setReady(status.document);
      uploadText.textContent = 'Analyze another PDF';
    }
  }).catch(() => showError('Could not connect to the local JARVIS service. Refresh the page or restart JARVIS.'));
  setComposerState();
})();
