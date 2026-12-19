const $ = (id) => document.getElementById(id);
let sessionId = null;
let stream = null;
let recorder = null;
let chunks = [];
let currentAudio = null;
let recording = false;
let busy = false;
let pointerHeld = false;
let audioMime = 'audio/webm';
let recordingStartedAt = null;
let currentPlayingTurn = null;

function status(text, kind = '') {
  $('status').textContent = text;
  $('status').className = `status ${kind}`;
}
function addMessage(role, text) {
  $('empty')?.remove();
  const box = document.createElement('div');
  box.className = `message ${role}`;
  const who = document.createElement('div');
  who.className = 'speaker';
  who.textContent = role === 'user' ? 'Tu' : 'Assistent';
  const body = document.createElement('div');
  body.textContent = text;
  box.append(who, body);
  $('messages').append(box);
  $('messages').scrollTop = $('messages').scrollHeight;
}
function setButtonState() {
  const button = $('talk');
  if (recording) {
    button.disabled = false;
    button.classList.remove('interrupt');
    button.classList.add('recording');
    $('talk-label').textContent = 'Escoltant… deixa anar per enviar';
  } else if (currentAudio) {
    button.disabled = false;
    button.classList.remove('recording');
    button.classList.add('interrupt');
    $('talk-label').textContent = 'Interrompre i parlar';
  } else {
    button.disabled = !stream || !sessionId || busy;
    button.classList.remove('recording', 'interrupt');
    $('talk-label').textContent = busy ? 'Preparant resposta…' : 'Mantén premut per parlar';
  }
}
async function createSession() {
  const response = await fetch('/api/sessions', { method: 'POST' });
  if (!response.ok) throw new Error(await response.text());
  const data = await response.json();
  sessionId = data.session_id;
  $('session-label').textContent = `Sessió: ${sessionId}`;
  $('messages').innerHTML = '<div class="empty-state" id="empty">La conversa apareixerà aquí.<br>Prem el micròfon per començar.</div>';
}
async function setup() {
  try {
    const [health] = await Promise.all([
      fetch('/api/health').then(r => r.json()),
      createSession(),
    ]);
    $('diagnostics').textContent = `Ollama: ${health.ollama_model_configured ? health.ollama_model : 'no configurat'}\nWhisper: ${health.whisper_model} (${health.whisper_device})\nTTS: ${health.tts_mode} · ${health.matxa_url}`;
    stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    status('Preparat', 'ready');
    $('hint').textContent = 'Mantén premut per parlar. Si l’assistent parla, el botó també l’interromp.';
    setButtonState();
  } catch (error) {
    status('Error inicialitzant');
    $('hint').textContent = error.message || 'No s’ha pogut accedir al micròfon.';
  }
}
function chooseMime() {
  const options = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/webm', 'audio/mp4'];
  return options.find(type => window.MediaRecorder && MediaRecorder.isTypeSupported(type)) || '';
}
function logEvent(eventType, turnId, audioPosition = null) {
  if (!sessionId || !turnId) return;
  fetch(`/api/sessions/${sessionId}/events`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ event_type: eventType, turn_id: turnId, timestamp: new Date().toISOString(), audio_position_seconds: audioPosition })
  }).catch(() => {});
}
function startRecording() {
  if (recording || !stream || !sessionId || (busy && !currentAudio)) return;
  // Barge-in manual: stop playback synchronously before opening a new recording turn.
  if (currentAudio) {
    const playing = currentAudio;
    const interruptedTurn = currentPlayingTurn;
    currentAudio = null;
    currentPlayingTurn = null;
    if (interruptedTurn) logEvent("assistant_interrupted", interruptedTurn, playing.currentTime);
    playing.pause();
    playing.currentTime = 0;
  }
  busy = false;
  chunks = [];
  recordingStartedAt = new Date().toISOString();
  audioMime = chooseMime() || 'audio/webm';
  try {
    recorder = new MediaRecorder(stream, audioMime ? { mimeType: audioMime } : undefined);
  } catch (error) {
    status(`No es pot enregistrar: ${error.message}`);
    return;
  }
  recorder.ondataavailable = event => { if (event.data && event.data.size) chunks.push(event.data); };
  recorder.onstop = sendRecording;
  recorder.start(250);
  recording = true;
  status('Escoltant', 'busy');
  setButtonState();
}
function stopRecording() {
  if (!recording || !recorder || recorder.state === 'inactive') return;
  recording = false;
  recorder.stop();
  window.recordingEndedAt = new Date().toISOString();
  status('Processant…', 'busy');
  setButtonState();
}
async function sendRecording() {
  const blob = new Blob(chunks, { type: audioMime });
  if (blob.size < 500) {
    status('Àudio massa curt', '');
    setButtonState();
    return;
  }
  busy = true;
  setButtonState();
  const ext = audioMime.includes('ogg') ? 'ogg' : audioMime.includes('mp4') ? 'm4a' : 'webm';
  const form = new FormData();
  form.append('session_id', sessionId);
  form.append('recording_started_at', recordingStartedAt || new Date().toISOString());
  form.append('recording_ended_at', window.recordingEndedAt || new Date().toISOString());
  form.append('audio', blob, `user.${ext}`);
  try {
    const response = await fetch('/api/turn', { method: 'POST', body: form });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Error processant la intervenció.');
    addMessage('user', data.transcript);
    addMessage('assistant', data.answer);
    if (data.tts_error) {
      $('hint').textContent = `Resposta textual disponible, però Matxa ha fallat: ${data.tts_error}`;
      status('Resposta sense veu');
    } else if (data.audio_url) {
      await playAssistant(data.audio_url, data.turn_id);
    }
  } catch (error) {
    addMessage('assistant', `No he pogut processar aquesta intervenció: ${error.message}`);
    status('Error', '');
  } finally {
    busy = false;
    setButtonState();
    if (!currentAudio) status('Preparat', 'ready');
  }
}
function playAssistant(url, turnId) {
  return new Promise(resolve => {
    const audio = new Audio(url);
    currentAudio = audio;
    currentPlayingTurn = turnId;
    let settled = false;
    const finish = () => {
      if (settled) return;
      settled = true;
      if (currentAudio === audio) currentAudio = null;
      if (currentPlayingTurn === turnId) currentPlayingTurn = null;
      setButtonState();
      resolve();
    };
    audio.onplaying = () => logEvent('assistant_playback_started', turnId);
    audio.onended = () => { logEvent('assistant_playback_ended', turnId, audio.duration); finish(); if (!recording) status('Preparat', 'ready'); };
    audio.onpause = finish;
    audio.onerror = () => { if (currentAudio === audio) status('Error reproduint veu'); finish(); };
    status('L’assistent parla', 'busy');
    setButtonState();
    audio.play().catch(() => { if (currentAudio === audio) status('No s’ha pogut reproduir l’àudio'); finish(); });
  });
}
const button = $('talk');
button.addEventListener('pointerdown', event => {
  if (button.disabled) return;
  event.preventDefault();
  pointerHeld = true;
  button.setPointerCapture?.(event.pointerId);
  startRecording();
});
button.addEventListener('pointerup', event => {
  if (!pointerHeld) return;
  pointerHeld = false;
  event.preventDefault();
  stopRecording();
});
button.addEventListener('pointercancel', () => { pointerHeld = false; stopRecording(); });
button.addEventListener('lostpointercapture', () => { if (pointerHeld) { pointerHeld = false; stopRecording(); } });
$('new-session').addEventListener('click', async () => {
  if (recording) stopRecording();
  if (currentAudio) { const playing = currentAudio; if (currentPlayingTurn) logEvent('assistant_playback_stopped_for_new_session', currentPlayingTurn, playing.currentTime); currentAudio = null; currentPlayingTurn = null; playing.pause(); }
  busy = false;
  try { await createSession(); status('Nova sessió preparada', 'ready'); setButtonState(); }
  catch (error) { status(`Error: ${error.message}`); }
});
window.addEventListener('beforeunload', () => {
  if (currentAudio) currentAudio.pause();
  if (stream) stream.getTracks().forEach(track => track.stop());
});
setup();
