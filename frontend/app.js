const $ = (id) => document.getElementById(id);
const ORB_FALLBACK = { idle: [255, 138, 101], listening: [90, 169, 255], thinking: [255, 184, 77], speaking: [255, 79, 58], error: [139, 90, 90] };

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
let lastSpokenText = '';
let pendingGreeting = null;
let orbState = 'idle';
let voiceCatalog = [];
let engineCatalog = [];
let sessionEngineId = null;
let sessionVoiceId = null;
let vadInstance = null;
let vadEnabled = false;
let vadTurnActive = false;
let vadSilenceMs = 1200;
let vadStarting = false;

/* ---------- Àudio: context, analitzadors i nivell ---------- */
let audioCtx = null;
let micAnalyser = null;
let playAnalyser = null;
let micLevel = 0;
let playLevel = 0;
const levelBuf = new Float32Array(512);

function getCtx() {
  if (!audioCtx) {
    const Ctor = window.AudioContext || window.webkitAudioContext;
    audioCtx = new Ctor();
  }
  return audioCtx;
}
function resumeCtx() {
  try {
    const ctx = getCtx();
    if (ctx.state === 'suspended') ctx.resume().catch(() => {});
  } catch (_) { /* sense WebAudio */ }
}
function setupMicAnalyser(mediaStream) {
  try {
    const ctx = getCtx();
    micAnalyser = ctx.createAnalyser();
    micAnalyser.fftSize = 512;
    ctx.createMediaStreamSource(mediaStream).connect(micAnalyser);
  } catch (_) { micAnalyser = null; }
}
function readLevel(analyser) {
  if (!analyser) return 0;
  try {
    analyser.getFloatTimeDomainData(levelBuf);
    let sum = 0;
    for (let i = 0; i < levelBuf.length; i++) sum += levelBuf[i] * levelBuf[i];
    return Math.min(1, Math.sqrt(sum / levelBuf.length) * 4.5);
  } catch (_) { return 0; }
}

/* ---------- Orbe HAL 9000 ---------- */
const canvas = $('orb');
const ctx2d = canvas.getContext('2d');
let orbSize = 320;
const reducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const PALETTES = {
  idle:      { halo: 'rgba(255,120,80,.22)', rim: 'rgba(255,138,101,.35)', ring: 'rgba(255,138,101,.13)', glow: 'rgba(255,90,60,.65)',   iris: ['#ffc3a8', '#ff6b4f', '#7a2418'], core: '#1c0a06' },
  listening: { halo: 'rgba(90,169,255,.30)', rim: 'rgba(130,190,255,.75)', ring: 'rgba(110,175,255,.20)', glow: 'rgba(90,169,255,.80)',  iris: ['#d6ebff', '#5aa9ff', '#163f78'], core: '#07111f' },
  thinking:  { halo: 'rgba(255,184,77,.28)', rim: 'rgba(255,200,120,.75)', ring: 'rgba(255,190,90,.18)',  glow: 'rgba(255,184,77,.80)',  iris: ['#ffe6bd', '#ffb84d', '#7a4a0e'], core: '#1a1003' },
  speaking:  { halo: 'rgba(255,79,58,.32)',  rim: 'rgba(255,130,105,.85)', ring: 'rgba(255,110,80,.20)',  glow: 'rgba(255,79,58,.90)',   iris: ['#ffd2c4', '#ff5a3c', '#7d1509'], core: '#1c0503' },
  error:     { halo: 'rgba(139,90,90,.20)',  rim: 'rgba(160,110,110,.50)', ring: 'rgba(160,110,110,.14)', glow: 'rgba(139,90,90,.65)',   iris: ['#cfa3a3', '#8b5a5a', '#3c2222'], core: '#150909' },
};
function resizeOrb() {
  const rect = canvas.getBoundingClientRect();
  const size = Math.max(180, Math.round(rect.width || 320));
  const dpr = window.devicePixelRatio || 1;
  orbSize = size;
  canvas.width = Math.round(size * dpr);
  canvas.height = Math.round(size * dpr);
  ctx2d.setTransform(dpr, 0, 0, dpr, 0, 0);
}
function drawOrb(ts) {
  requestAnimationFrame(drawOrb);
  const t = ts / 1000;
  const pal = PALETTES[orbState] || PALETTES.idle;
  const w = orbSize, h = orbSize, cx = w / 2, cy = h / 2, R = w * 0.40;
  const motion = reducedMotion ? 0.35 : 1;
  ctx2d.clearRect(0, 0, w, h);

  const targetMic = orbState === 'listening' ? readLevel(micAnalyser) : 0;
  const targetPlay = orbState === 'speaking' ? readLevel(playAnalyser) : 0;
  micLevel += (targetMic - micLevel) * 0.25;
  playLevel += (targetPlay - playLevel) * 0.35;
  const lvl = Math.max(micLevel, playLevel);

  const breathe = 0.5 + 0.5 * Math.sin(t * (orbState === 'idle' ? 1.1 : 2.0) * motion);
  const pulse = 1 + lvl * 0.10 + breathe * 0.012 + (orbState === 'thinking' ? 0.02 * Math.sin(t * 6 * motion) : 0);

  // halo
  const halo = ctx2d.createRadialGradient(cx, cy, R * 0.1, cx, cy, R * 1.5);
  halo.addColorStop(0, pal.halo);
  halo.addColorStop(1, 'rgba(0,0,0,0)');
  ctx2d.fillStyle = halo;
  ctx2d.beginPath(); ctx2d.arc(cx, cy, R * 1.5, 0, Math.PI * 2); ctx2d.fill();

  // anells concèntrics
  for (let i = 0; i < 4; i++) {
    const rr = R * pulse * (0.64 + i * 0.115) + Math.sin(t * 1.6 * motion + i * 1.3) * R * 0.010;
    ctx2d.beginPath();
    ctx2d.strokeStyle = i === 0 ? pal.rim : pal.ring;
    ctx2d.lineWidth = i === 0 ? 2.2 : 1.3;
    ctx2d.arc(cx, cy, rr, 0, Math.PI * 2);
    ctx2d.stroke();
  }

  // arcs giratoris quan pensa
  if (orbState === 'thinking') {
    ctx2d.lineCap = 'round';
    for (let k = 0; k < 3; k++) {
      const a0 = t * 2.6 * motion + k * (Math.PI * 2 / 3);
      ctx2d.beginPath();
      ctx2d.strokeStyle = pal.rim;
      ctx2d.lineWidth = 3;
      ctx2d.arc(cx, cy, R * pulse * 0.64, a0, a0 + 0.85);
      ctx2d.stroke();
    }
  }

  // iris (LED)
  const irisR = R * 0.42 * pulse;
  ctx2d.save();
  ctx2d.shadowColor = pal.glow;
  ctx2d.shadowBlur = 34 + lvl * 42;
  const g = ctx2d.createRadialGradient(cx - irisR * 0.22, cy - irisR * 0.26, irisR * 0.06, cx, cy, irisR);
  g.addColorStop(0, pal.iris[0]);
  g.addColorStop(0.62, pal.iris[1]);
  g.addColorStop(1, pal.iris[2]);
  ctx2d.fillStyle = g;
  ctx2d.beginPath(); ctx2d.arc(cx, cy, irisR, 0, Math.PI * 2); ctx2d.fill();
  ctx2d.restore();

  // pupil
  const coreR = irisR * 0.44;
  const cg = ctx2d.createRadialGradient(cx - coreR * 0.12, cy - coreR * 0.18, coreR * 0.1, cx, cy, coreR);
  cg.addColorStop(0, '#241010');
  cg.addColorStop(0.7, pal.core);
  cg.addColorStop(1, '#040202');
  ctx2d.fillStyle = cg;
  ctx2d.beginPath(); ctx2d.arc(cx, cy, coreR, 0, Math.PI * 2); ctx2d.fill();

  // reflex
  ctx2d.fillStyle = 'rgba(255,255,255,.28)';
  ctx2d.beginPath();
  ctx2d.ellipse(cx - coreR * 0.34, cy - coreR * 0.44, coreR * 0.24, coreR * 0.11, -0.5, 0, Math.PI * 2);
  ctx2d.fill();
}

/* ---------- Estats d'interfície ---------- */
function status(text, kind = '') {
  $('status').textContent = text;
  $('status').className = `status ${kind}`;
}
function setOrbState(state) {
  orbState = state;
  $('stage').dataset.state = state;
  canvas.setAttribute('aria-label', `Orbe de l'assistent: ${state}`);
}
function setCaption(text) {
  $('caption').textContent = text || '';
}
function addMessage(role, text) {
  $('empty')?.remove();
  const box = document.createElement('div');
  box.className = `message ${role}`;
  const who = document.createElement('div');
  who.className = 'speaker';
  who.textContent = role === 'user' ? 'Tu' : 'Assistent';
  const bubble = document.createElement('div');
  bubble.className = 'bubble';
  bubble.textContent = text;
  box.append(who, bubble);
  $('messages').append(box);
  $('messages').scrollTop = $('messages').scrollHeight;
}
function setButtonState() {
  const button = $('talk');
  if (recording) {
    button.disabled = vadEnabled;
    button.classList.remove('interrupt');
    button.classList.add('recording');
    $('talk-label').textContent = vadEnabled ? 'Escoltant…' : 'Escoltant… deixa anar per enviar';
    setOrbState('listening');
  } else if (currentAudio) {
    button.disabled = false;
    button.classList.remove('recording');
    button.classList.add('interrupt');
    $('talk-label').textContent = 'Interrompre i parlar';
    setOrbState('speaking');
  } else if (busy) {
    button.disabled = true;
    button.classList.remove('recording', 'interrupt');
    $('talk-label').textContent = 'Pensant…';
    setOrbState('thinking');
  } else if (vadEnabled) {
    button.disabled = true;
    button.classList.remove('recording', 'interrupt');
    $('talk-label').textContent = 'Mans lliures: parla quan vulguis';
    setOrbState('idle');
  } else {
    button.disabled = !stream || !sessionId;
    button.classList.remove('recording', 'interrupt');
    $('talk-label').textContent = stream ? 'Mantén premut per parlar' : 'Preparant micròfon…';
    setOrbState('idle');
  }
}

/* ---------- Sessió, rols i salutació ---------- */
async function loadRoles() {
  const response = await fetch('/api/roles');
  if (!response.ok) throw new Error('No s’han pogut carregar els rols');
  const data = await response.json();
  const select = $('role');
  select.innerHTML = '';
  for (const role of data.roles) {
    const option = document.createElement('option');
    option.value = role.id;
    option.textContent = role.label;
    if (role.id === data.default) option.selected = true;
    select.append(option);
  }
}
function populateVoices(selectedId = null) {
  const select = $('voice');
  const onlyFemale = $('only-female').checked;
  const keep = selectedId || select.value || localStorage.getItem('assistant_voice') || null;
  const groups = [
    { key: 'F', label: 'Veus femenines' },
    { key: 'M', label: 'Veus masculines' },
    { key: '?', label: 'Altres veus' },
  ];
  select.innerHTML = '';
  for (const group of groups) {
    if (onlyFemale && group.key !== 'F') continue;
    const voices = voiceCatalog.filter(v => (v.gender || '?') === group.key);
    if (!voices.length) continue;
    const optgroup = document.createElement('optgroup');
    optgroup.label = group.label;
    for (const v of voices) {
      const option = document.createElement('option');
      option.value = v.id;
      option.textContent = v.accent ? `${v.label} · ${v.accent}` : v.label;
      optgroup.append(option);
    }
    select.append(optgroup);
  }
  if (keep && [...select.options].some(o => o.value === keep)) {
    select.value = keep;
  } else {
    const preferred = voiceCatalog.find(v => v.id === 'elia');
    select.value = preferred ? preferred.id : (select.options[0]?.value || '');
  }
}
async function loadVoices() {
  const response = await fetch('/api/voices');
  if (!response.ok) throw new Error('No s’han pogut carregar les veus');
  const data = await response.json();
  voiceCatalog = data.voices || [];
  engineCatalog = data.engines || [];
  const engineSelect = $('engine');
  engineSelect.innerHTML = '';
  for (const engine of engineCatalog) {
    const option = document.createElement('option');
    option.value = engine.id;
    option.textContent = engine.label;
    engineSelect.append(option);
  }
  populateVoices();
}
async function changeVoice() {
  const voiceId = $('voice').value;
  localStorage.setItem('assistant_voice', voiceId);
  if (!sessionId || !voiceId || voiceId === sessionVoiceId) return;
  try {
    const response = await fetch(`/api/sessions/${sessionId}/voice`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ voice_id: voiceId }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'No s’ha pogut canviar la veu');
    sessionVoiceId = data.voice.id;
    const label = $('voice').selectedOptions[0]?.textContent || voiceId;
    $('hint').textContent = `Veu canviada a ${label}. S’aplicarà a la propera resposta de l’assistent.`;
  } catch (error) {
    status(`Error canviant la veu: ${error.message}`);
  }
}
async function createSession() {
  const roleId = $('role').value || null;
  const voiceId = $('voice').value || null;
  const engineId = $('engine').value || null;
  const response = await fetch('/api/sessions', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ role_id: roleId, voice_id: voiceId, engine_id: engineId }),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || 'Error creant la sessió');
  sessionId = data.session_id;
  sessionEngineId = data.engine ? data.engine.id : null;
  sessionVoiceId = data.voice ? data.voice.id : null;
  if (sessionVoiceId) {
    localStorage.setItem('assistant_voice', sessionVoiceId);
    populateVoices(sessionVoiceId);
  }
  const voiceLabel = data.voice ? ` · ${data.voice.label}` : '';
  $('session-label').textContent = `Sessió ${sessionId} · ${data.role ? data.role.label : ''}${voiceLabel}`;
  $('messages').innerHTML = '';
  addMessage('assistant', data.greeting_text);
  setCaption(data.greeting_text);
  if (data.greeting_tts_error) {
    $('hint').textContent = `Salutació sense veu (TTS ha fallat): ${data.greeting_tts_error}`;
  } else if (data.greeting_audio_url) {
    playAudio(data.greeting_audio_url, 'greeting', data.greeting_text);
  }
}

/* ---------- Reproducció (amb analitzador per a l'orbe) ---------- */
function playAudio(url, turnId, text = '') {
  return new Promise(resolve => {
    const audio = new Audio(url);
    currentAudio = audio;
    currentPlayingTurn = turnId;
    lastSpokenText = text;

    // Només connectem l'analitzador si l'AudioContext ja està despert (gest d'usuari).
    // Si està suspès, deixem l'àudio pla perquè pugui sonar igualment.
    try {
      const ctx = getCtx();
      if (ctx.state === 'running') {
        const src = ctx.createMediaElementSource(audio);
        playAnalyser = ctx.createAnalyser();
        playAnalyser.fftSize = 512;
        src.connect(playAnalyser);
        playAnalyser.connect(ctx.destination);
      }
    } catch (_) { playAnalyser = null; }

    let settled = false;
    const finish = () => {
      if (settled) return;
      settled = true;
      if (currentAudio === audio) currentAudio = null;
      if (currentPlayingTurn === turnId) currentPlayingTurn = null;
      playAnalyser = null;
      setButtonState();
      resolve();
    };
    audio.onplaying = () => logEvent('assistant_playback_started', turnId);
    audio.onended = () => {
      logEvent('assistant_playback_ended', turnId, audio.duration);
      finish();
      if (!recording) { status('Preparat', 'ready'); setCaption(''); }
    };
    audio.onpause = finish;
    audio.onerror = () => {
      if (currentAudio === audio) status('Error reproduint veu');
      finish();
    };

    if (text) setCaption(text);
    status('L’assistent parla', 'busy');
    setButtonState();

    audio.play().catch(error => {
      finish();
      if (error && error.name === 'NotAllowedError') {
        // Autoplay bloquejat: deixem l'àudio pendent i el reprodueixem al primer gest.
        pendingGreeting = { url, turnId, text };
        setCaption(text);
        $('hint').textContent = 'Toca la pantalla o prem el botó per activar el so i escoltar la salutació.';
        status('Prem per començar', 'ready');
      } else if (currentAudio === audio) {
        status('No s’ha pogut reproduir l’àudio');
      }
    });
  });
}
function unlockAndFlush() {
  resumeCtx();
  if ($('vad-toggle').checked && !vadEnabled) setVadEnabled(true);
  if (pendingGreeting && !recording && !busy && !currentAudio) {
    const pending = pendingGreeting;
    pendingGreeting = null;
    $('hint').textContent = 'Mantén premut per parlar. Si l’assistent parla, el botó també l’interromp.';
    playAudio(pending.url, pending.turnId, pending.text);
  }
}

/* ---------- Micròfon i enviament de torns ---------- */
function chooseMime() {
  const options = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/webm', 'audio/mp4'];
  return options.find(type => window.MediaRecorder && MediaRecorder.isTypeSupported(type)) || '';
}
function logEvent(eventType, turnId, audioPosition = null) {
  if (!sessionId || !turnId) return;
  fetch(`/api/sessions/${sessionId}/events`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      event_type: eventType, turn_id: turnId,
      timestamp: new Date().toISOString(), audio_position_seconds: audioPosition,
    }),
  }).catch(() => {});
}
function startRecording() {
  if (vadEnabled || recording || !stream || !sessionId || (busy && !currentAudio)) return;
  resumeCtx();
  // Barge-in manual: aturem la reproducció abans d'obrir el torn de gravació.
  if (currentAudio) {
    const playing = currentAudio;
    const interruptedTurn = currentPlayingTurn;
    currentAudio = null;
    currentPlayingTurn = null;
    if (interruptedTurn) logEvent('assistant_interrupted', interruptedTurn, playing.currentTime);
    playing.pause();
    playing.currentTime = 0;
  }
  pendingGreeting = null;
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
  setCaption('Escoltant…');
  setButtonState();
}
function stopRecording() {
  if (!recording || !recorder || recorder.state === 'inactive') return;
  recording = false;
  recorder.stop();
  window.recordingEndedAt = new Date().toISOString();
  status('Pensant…', 'busy');
  setCaption('Pensant…');
  setButtonState();
}
async function sendRecording() {
  const blob = new Blob(chunks, { type: audioMime });
  if (blob.size < 500) {
    status('Àudio massa curt');
    setCaption('');
    setButtonState();
    return;
  }
  const ext = audioMime.includes('ogg') ? 'ogg' : audioMime.includes('mp4') ? 'm4a' : 'webm';
  await sendAudioBlob(blob, ext);
}

async function sendAudioBlob(blob, ext) {
  busy = true;
  setButtonState();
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
      busy = false;
      await playAudio(data.audio_url, data.turn_id, data.answer);
    }
  } catch (error) {
    addMessage('assistant', `No he pogut processar aquesta intervenció: ${error.message}`);
    status('Error');
  } finally {
    busy = false;
    setButtonState();
    if (!currentAudio) status('Preparat', 'ready');
  }
}

/* ---------- VAD (mans lliures, Silero al navegador) ---------- */
function encodeWavPcm16(samples, sampleRate = 16000) {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);
  const writeStr = (offset, str) => {
    for (let i = 0; i < str.length; i++) view.setUint8(offset + i, str.charCodeAt(i));
  };
  writeStr(0, 'RIFF');
  view.setUint32(4, 36 + samples.length * 2, true);
  writeStr(8, 'WAVE');
  writeStr(12, 'fmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeStr(36, 'data');
  view.setUint32(40, samples.length * 2, true);
  let offset = 44;
  for (let i = 0; i < samples.length; i++, offset += 2) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return new Blob([buffer], { type: 'audio/wav' });
}

function handleVadSpeechStart() {
  if (!vadEnabled || busy) return;
  resumeCtx();
  if (currentAudio) {
    const playing = currentAudio;
    const interruptedTurn = currentPlayingTurn;
    currentAudio = null;
    currentPlayingTurn = null;
    if (interruptedTurn) logEvent('assistant_interrupted', interruptedTurn, playing.currentTime);
    playing.pause();
    playing.currentTime = 0;
  }
  pendingGreeting = null;
  vadTurnActive = true;
  recording = true;
  recordingStartedAt = new Date().toISOString();
  status('Escoltant', 'busy');
  setCaption('Escoltant…');
  setButtonState();
}

function handleVadMisfire() {
  if (!vadTurnActive) return;
  vadTurnActive = false;
  recording = false;
  status('Preparat', 'ready');
  setCaption('');
  setButtonState();
}

async function handleVadSpeechEnd(audio) {
  if (!vadTurnActive) return;
  vadTurnActive = false;
  recording = false;
  window.recordingEndedAt = new Date().toISOString();
  if (!audio || audio.length < 1600) {
    status('Àudio massa curt');
    setCaption('');
    setButtonState();
    return;
  }
  const blob = encodeWavPcm16(audio, 16000);
  setCaption('Pensant…');
  status('Pensant…', 'busy');
  await sendAudioBlob(blob, 'wav');
}

async function ensureVad() {
  if (vadInstance) return vadInstance;
  if (!window.vad || !window.ort) throw new Error('falten els assets VAD (executa ./scripts/fetch_vad_assets.sh)');
  if (vadStarting) return null;
  vadStarting = true;
  try {
    vadInstance = await window.vad.MicVAD.new({
      model: 'v5',
      baseAssetPath: '/static/vendor/vad/',
      onnxWASMBasePath: '/static/vendor/vad/',
      getStream: async () => stream,
      pauseStream: async () => {},
      resumeStream: async () => stream,
      redemptionMs: vadSilenceMs,
      minSpeechMs: 250,
      preSpeechPadMs: 400,
      positiveSpeechThreshold: 0.4,
      negativeSpeechThreshold: 0.3,
      onSpeechStart: handleVadSpeechStart,
      onSpeechEnd: handleVadSpeechEnd,
      onVADMisfire: handleVadMisfire,
    });
    return vadInstance;
  } finally {
    vadStarting = false;
  }
}

async function setVadEnabled(enabled) {
  const toggle = $('vad-toggle');
  if (enabled) {
    try {
      status('Carregant VAD…', 'busy');
      const instance = await ensureVad();
      if (!instance) return;
      await instance.start();
      vadEnabled = true;
      localStorage.setItem('assistant_vad', '1');
      $('hint').textContent = 'Mans lliures actiu: parla normalment. Si l’assistent parla, començar a parlar l’interromp (millor amb auriculars).';
      status('Preparat', 'ready');
    } catch (error) {
      vadEnabled = false;
      toggle.checked = false;
      $('hint').textContent = `No s’ha pogut iniciar el VAD: ${error.message}`;
      status('VAD no disponible');
    }
  } else {
    vadEnabled = false;
    vadTurnActive = false;
    recording = false;
    localStorage.setItem('assistant_vad', '0');
    if (vadInstance) {
      try { await vadInstance.pause(); } catch (_) {}
    }
    $('hint').textContent = 'Mantén premut per parlar. Si l’assistent parla, el botó també l’interromp.';
    status('Preparat', 'ready');
  }
  setButtonState();
}

/* ---------- Inici ---------- */
async function setup() {
  try {
    resizeOrb();
    window.addEventListener('resize', resizeOrb);
    requestAnimationFrame(drawOrb);
    const [health] = await Promise.all([
      fetch('/api/health').then(r => r.json()),
      loadRoles(),
      loadVoices(),
    ]);
    $('diagnostics').textContent =
      `Ollama: ${health.ollama_model_configured ? health.ollama_model : 'no configurat'}\n` +
      `Whisper: ${health.whisper_model} (${health.whisper_device})\n` +
      `TTS: ${health.tts_mode} · ${health.matxa_url}`;
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    setupMicAnalyser(stream);
    const savedSilence = parseInt(localStorage.getItem('assistant_vad_silence') || '1200', 10);
    if ([...$('vad-silence').options].some(o => Number(o.value) === savedSilence)) $('vad-silence').value = String(savedSilence);
    vadSilenceMs = savedSilence || 1200;
    const vadAvailable = !!(window.vad && window.ort);
    $('vad-toggle').disabled = !vadAvailable;
    if (!vadAvailable) $('vad-toggle').title = 'Falten els assets VAD: executa ./scripts/fetch_vad_assets.sh';
    if (vadAvailable && localStorage.getItem('assistant_vad') === '1') $('vad-toggle').checked = true;
    status('Preparat', 'ready');
    $('hint').textContent = 'Mantén premut per parlar. Si l’assistent parla, el botó també l’interromp.';
    setButtonState();
    await createSession();
  } catch (error) {
    status('Error inicialitzant');
    setOrbState('error');
    $('hint').textContent = error.message || 'No s’ha pogut accedir al micròfon.';
  }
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

document.addEventListener('pointerdown', unlockAndFlush, { once: true });
document.addEventListener('keydown', unlockAndFlush, { once: true });

async function newSessionFlow(message = 'Nova sessió preparada') {
  if (vadEnabled) { vadTurnActive = false; recording = false; }
  else if (recording) stopRecording();
  if (currentAudio) {
    const playing = currentAudio;
    if (currentPlayingTurn) logEvent('assistant_playback_stopped_for_new_session', currentPlayingTurn, playing.currentTime);
    currentAudio = null;
    currentPlayingTurn = null;
    playing.pause();
  }
  pendingGreeting = null;
  busy = false;
  try {
    await createSession();
    status(message, 'ready');
    setButtonState();
  } catch (error) {
    status(`Error: ${error.message}`);
  }
}

$('new-session').addEventListener('click', () => newSessionFlow());

$('voice').addEventListener('change', changeVoice);
$('only-female').addEventListener('change', () => populateVoices($('voice').value));
$('engine').addEventListener('change', async () => {
  const engineId = $('engine').value;
  if (!sessionId || engineId === sessionEngineId) return;
  await newSessionFlow('Motor canviat: nova sessió preparada');
});
$('role').addEventListener('change', () => {
  $('hint').textContent = 'Rol canviat: prem «Nova sessió» per aplicar-lo.';
});
$('vad-toggle').addEventListener('change', () => setVadEnabled($('vad-toggle').checked));
$('vad-silence').addEventListener('change', () => {
  vadSilenceMs = parseInt($('vad-silence').value, 10) || 1200;
  localStorage.setItem('assistant_vad_silence', String(vadSilenceMs));
  if (vadInstance) {
    try { vadInstance.setOptions({ redemptionMs: vadSilenceMs }); }
    catch (error) { $('hint').textContent = `No s’ha pogut aplicar el llindar: ${error.message}`; }
  }
  $('hint').textContent = `Silenci fi de torn: ${(vadSilenceMs / 1000).toFixed(1).replace('.', ',')} s.`;
});

window.addEventListener('beforeunload', () => {
  if (currentAudio) currentAudio.pause();
  if (stream) stream.getTracks().forEach(track => track.stop());
});

setup();
