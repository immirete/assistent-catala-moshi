# Assistent de veu en català (push-to-talk)

Prototip web local per conversar en català amb un assistent de veu i, alhora,
generar material d'entrenament per a models de veu full-duplex (Moshi,
LLaMA-Omni) o datasets transcrits a partir de podcasts.

- **Navegador:** captura el micròfon amb `MediaRecorder` (push-to-talk; el botó
  també interromp la reproducció de l'assistent). La interfície és un orbe
  animat tipus HAL 9000 que canvia de color segons l'estat (escoltant, pensant,
  parlant).
- **Mode mans lliures (VAD opcional):** amb un commutador, el VAD Silero
  (ONNX/WASM al navegador, 100 % local) detecta l'inici i el final de torn sense
  prémer el botó, amb llindar de silenci configurable (600 ms a 3 s), i fa de
  *barge-in*: si l'assistent parla i comences a parlar, atura la reproducció i
  grava. Desactivat per defecte; el push-to-talk continua sent el mode normal.
- **Assistent que obre la conversa:** en crear la sessió tria un **rol**
  (`roles.json`: prompt de sistema, veu TTS i salutacions) i pronuncia una
  salutació inicial; alhora escalfa Whisper i Ollama en segon pla perquè el
  primer torn de l'usuari no pagui la càrrega freda.
- **FastAPI:** coordina cada intervenció, manté l'historial de la sessió i
  desa els àudios i transcripcions a `recordings/`.
- **Faster-Whisper:** transcriu l'àudio de l'usuari en català (CPU o CUDA).
- **Ollama:** genera la resposta amb un model local (p. ex. Salamandra 7B).
- **Matxa TTS:** sintetitza la resposta en català. S'admeten dos protocols:
  `projecte-aina/tts-api` (`/api/tts`, retorna WAV) i `matxa-web` local
  (`/synthesize`, retorna un JSON amb el fitxer i es baixa de `/audio/<fitxer>`).

Tot és 100 % local: cap àudio surt de la màquina.

## Estat

Verificat de punta a punta en local: gravació → Whisper `large-v3` (CUDA,
faster-whisper) → Salamandra 7B instruct (Ollama) → Matxa TTS (matxa-web) →
WAV de resposta, amb exportació posterior al format de `moshi-finetune`.

- Torn en calent ~0,89 s amb Whisper `large-v3` (STT ~0,5-0,7 s + LLM 0,39 s +
  TTS 0,17 s); amb `medium` eren ~0,54 s. Latència mesurable amb
  `scripts/bench_latency.py`.
- Mode mans lliures (VAD Silero al navegador) opcional amb llindar de silenci
  configurable i barge-in; el push-to-talk continua sent el mode per defecte.
- Salutació inicial de l'assistent en crear sessió (0,14 s de TTS en calent) i
  escalfament automàtic de Whisper + Ollama (primer torn d'usuari sense càrrega
  freda).
- Interfície d'orbe HAL 9000 amb anells reactius al nivell de veu i colors per
  estat: blau (escolta), àmbar (pensa), vermell (parla).
- Rols configurables a `roles.json` (per defecte, acompanyament a persones grans).

## Arquitectura

```text
Navegador (frontend/)
   │  POST /api/turn  (webm/ogg/wav)
   ▼
FastAPI (backend/main.py)
   ├─ STT   backend/services.py · faster-whisper  → text + WAV 16 kHz mono
   ├─ LLM   Ollama /api/chat                      → resposta en català
   ├─ TTS   adaptador tts-api | matxa-web         → WAV de l'assistent
   └─ Disc  recordings/<session_id>/               → àudios, conversa i events
        │
        ▼
Exportadors (scripts/export_moshi.py, backend/exporter.py)
   └─ dataset Moshi: estèreo 24 kHz (Ch0=assistent, Ch1=usuari) + JSON
      d'alineaments per paraula + train.jsonl
```

## Requisits

- Linux amb Python 3.12 via [`uv`](https://docs.astral.sh/uv/) (l'instal·lador
  l'instal·la si falta) i `ffmpeg`.
- [Ollama](https://ollama.com/) en marxa amb un model en català (recomanat:
  `hdnh2006/salamandra-7b-instruct`, quantització GGUF de
  `BSC-LT/salamandra-7b-instruct`).
- Un servidor TTS compatible: `projecte-aina/tts-api` o el Flask local de
  Matxa (`~/matxa-tts/matxa-web.sh`, port 5001). Aquest projecte **no** instal·la
  Matxa; el reutilitza per no barrejar dependències.
- Opcional: GPU NVIDIA si vols Whisper en CUDA (`uv sync --extra cuda`).

## Instal·lació ràpida

```bash
git clone https://github.com/immirete/assistent-catala-moshi.git
cd assistent-catala-moshi
chmod +x autoconfigurador.sh start.sh
./autoconfigurador.sh
```

L'instal·lador:

1. Instal·la les eines de sistema que falten (`ffmpeg`, `curl`, `git`).
2. Instal·la `uv` i crea el `.venv` amb Python 3.12.
3. Crea el `.env` a partir de `.env.example` i prefetcheja el model de Whisper.
4. Detecta Ollama i el model Salamandra; si no respon o no hi és, ho indica.
5. Detecta el servidor TTS (sondeja `5001/synthesize` i `8001/api/tts`).
6. Si poses `WHISPER_DEVICE=cuda` al `.env` (o passes `--with-cuda`) instal·la
   les llibreries CUDA al venv (`nvidia-cublas-cu12` + `nvidia-cudnn-cu12`,
   ~1,3 GB).
7. Baixa els assets del VAD Silero al navegador a `frontend/vendor/vad/`
   (~14 MB; `scripts/fetch_vad_assets.sh`).

Ordres útils:

```bash
./autoconfigurador.sh --check              # diagnòstic d'eines, serveis i .env
./autoconfigurador.sh --test               # pytest
./autoconfigurador.sh --with-cuda          # força extra CUDA
./autoconfigurador.sh --pull-model         # baixa Salamandra 7B (4,9 GB) i el configura
./autoconfigurador.sh --pull-model NOM     # baixa un altre model d'Ollama
```

Abans d'arrencar, assegura't que els serveis externs estan en marxa:

```bash
ollama serve                               # o el servei que tinguis
ollama list                                # ha d'aparèixer el model configurat
~/matxa-tts/matxa-web.sh 5001              # si uses el Flask local de Matxa
```

## Mode mans lliures (VAD)

- Commutador «Mans lliures (VAD)» a la barra de sessió; queda desat al navegador.
- Vehicle: `@ricky0123/vad-web` + Silero VAD v5 (ONNX) + ONNX Runtime Web, tot
  servit des de `/static/vendor/vad/` (cap petició a Internet en ús normal).
  Els assets (~14 MB, ignorats per git) es baixen amb
  `scripts/fetch_vad_assets.sh`, pas que fa també `autoconfigurador.sh`.
- Llindar «Silenci fi de torn» dins «Veu i motor»: 600 ms, 800 ms, 1,2 s
  (per defecte), 2 s o 3 s. Es pot canviar en calent.
- En mode VAD el botó de push-to-talk es desactiva; per tornar-hi, desactiva el
  commutador.
- Pre-buffer de 400 ms per no tallar l'inici de la frase; àudio enviat com a WAV
  16 kHz mono (mateix `/api/turn`).
- **Advertiment:** amb altaveus oberts el micròfon pot captar la veu de
  l'assistent i autointerrompre'l; per al barge-in fes servir auriculars. Si no,
  desactiva el mode mans lliures.

## Execució

```bash
./start.sh
```

Obre `http://127.0.0.1:8000` i concedeix permís al micròfon. El servidor escolta
només a localhost; per accedir-hi des d'un altre equip, fes un túnel SSH:

```bash
ssh -N -L 8000:127.0.0.1:8000 usuari@IP_SERVIDOR
```

> Nota: els navegadors només permeten `getUserMedia` en orígens segurs
> (`localhost` o HTTPS). Si l'obres per la IP de la xarxa, caldrà un túnel o
> posar-hi HTTPS davant.

## Configuració (`.env`)

| Variable | Per defecte | Descripció |
|---|---|---|
| `OLLAMA_HOST` | `http://127.0.0.1:11434` | URL del servidor Ollama |
| `OLLAMA_MODEL` | — | Model de chat (p. ex. `hdnh2006/salamandra-7b-instruct`) |
| `OLLAMA_KEEP_ALIVE` | `30m` | Temps que Ollama manté el model carregat |
| `ROLES_FILE` | `roles.json` | Catàleg de rols (prompt, veu i salutacions) |
| `VOICES_FILE` | `voices.json` | Catàleg de veus i motors TTS |
| `MATXA_API_URL` | `http://127.0.0.1:5001/synthesize` | Endpoint TTS |
| `MATXA_API_MODE` | `auto` | `auto` dedueix el protocol de la URL; `tts-api` o `matxa-web` per forçar-lo |
| `MATXA_LANGUAGE` / `MATXA_VOICE` | `ca-es` / `elia` | Paràmetres del protocol `tts-api` |
| `MATXA_SPEAKER_ID` | `3` | Veu (0-15) del mode `matxa-web` (3 = Elia, femenina central) |
| `MATXA_N_TIMESTEPS` | `30` | Passos de difusió (qualitat/velocitat) |
| `MATXA_TEMPERATURE` / `MATXA_LENGTH_SCALE` | `0.7` / `1.0` | Expressivitat i velocitat |
| `MATXA_TIMEOUT` | `120` | Temps màxim d'espera del TTS (s) |
| `WHISPER_MODEL` | `base` | `tiny`…`large-v3` (recomanat `large-v3` a GPU; `medium` per a proves ràpides) |
| `WHISPER_DEVICE` / `WHISPER_COMPUTE_TYPE` | `cpu` / `int8` | Per CUDA: `cuda` / `float16` |
| `STT_LANGUAGE` | `ca` | Idioma forçat de Whisper |
| `HOST` / `PORT` | `127.0.0.1` / `8000` | Servidor web |
| `RECORDINGS_DIR` | `recordings` | Directori de gravacions |
| `SYSTEM_PROMPT` | (català proper) | Prompt de sistema de l'assistent |

### Veus i motors (`voices.json`)

- `voices`: 16 veus de Matxa v2 multiaccent amb `speaker_id`, gènere (`F`/`M`/`?`) i
  accent (Olga, Quim, Elia, Grau, Emma, Pere, Gina, Lluc, Arnau, Berta, BM, CF,
  CM, Estel, Laura, Jordi). La UI les agrupa per gènere i té filtre «Només veus
  femenines»; la tria es desa a `localStorage` i es pot canviar en calent
  (afecta la següent resposta, queda a `conversation.json`).
- **Atenció al mapping de veus:** el model card oficial de Matxa-TTS v2 no
  coincideix amb els `speaker_id` reals dels ids 0-7 (estan emparellats al
  revés). Verificat per F0: 0 Quim(M) / 1 Olga(F), 2 Grau(M) / 3 Elia(F),
  4 Pere(M) / 5 Emma(F), 6 Lluc(M) / 7 Gina(F). `voices.json` ja ho té corregit;
  no refiïs del card si regeneres el catàleg.
- `engines`: motors TTS disponibles (mode `matxa-web` o `tts-api`, URL i
  model/vocoder informatius). Per afegir un motor nou n'hi ha prou amb tenir un
  altre servidor TTS en marxa i declarar-lo a `voices.json` (les seves veus
  apunten a l'`engine`); el desplegable «Motor» de la UI crearà una sessió nova
  amb el motor triat.

### Models TTS suportats

- **`tts-api`** (contracte de `projecte-aina/tts-api`):
  `MATXA_API_URL=http://127.0.0.1:8001/api/tts`; s'hi envia `{"language",
  "voice", "type": "text", "text"}` i retorna un WAV.
- **`matxa-web`** (Flask local amb Matxa-TTS v2):
  `MATXA_API_URL=http://127.0.0.1:5001/synthesize`; s'hi envia `text`,
  `speaker_id`, `n_timesteps`, `temperature`, `length_scale` com a
  form-data, retorna `{"filename": ...}` i el WAV es baixa de
  `/audio/<filename>`.

Amb `MATXA_API_MODE=auto`, una URL acabada en `/synthesize` usa `matxa-web` i
qualsevol altra usa `tts-api`.

## API

| Mètode | Ruta | Descripció |
|---|---|---|
| `GET` | `/` | Interfície web |
| `GET` | `/api/health` | Estat i configuració resolta (model, mode TTS, Whisper) |
| `GET` | `/api/roles` | Rols disponibles i rol per defecte |
| `GET` | `/api/voices` | Catàleg de veus i motors TTS; filtre opcional `?gender=F` |
| `POST` | `/api/sessions` | Cos opcional `{"role_id", "voice_id", "engine_id"}`. Crea la sessió, tria salutació i genera el seu àudio; retorna `greeting_text`, `greeting_audio_url`, `voice` i `engine` |
| `POST` | `/api/sessions/{id}/voice` | Canvia la veu de la sessió en calent (`{"voice_id": "gina"}`); s'aplica al següent torn |
| `POST` | `/api/turn` | `multipart`: `session_id`, `audio`, `recording_started_at`, `recording_ended_at` |
| `POST` | `/api/sessions/{id}/events` | Registra events (interrupció, playback… ) |
| `GET` | `/api/sessions/{id}` | `conversation.json` de la sessió |
| `GET` | `/api/audio/{id}/assistant_XXXX.wav` | Àudio sintetitzat |
| `GET` | `/docs` | Documentació OpenAPI |

## Dades generades

Cada sessió es desa a `recordings/<session_id>/`:

```text
metadata.json                   # inclou role {id,label}
transcripts/conversation.json   # role, greeting, torns, textos, timestamps, events
audio/
  assistant_greeting.wav        # salutació inicial (Matxa TTS)
  user_0001.wav                 # 16 kHz mono (canònic per ASR)
  user_0001.webm                # original del navegador
  assistant_0001.wav            # veu de Matxa (22.05 kHz)
```

El primer cop que es crea una sessió, un fil en segon pla transcriu la
salutació amb Whisper i fa una petició mínima a Ollama; el resultat queda com a
event `warmup` dins `conversation.json` (durades i text reconegut).

## Exportació a dataset de Moshi

```bash
.venv/bin/python scripts/export_moshi.py \
  --out ../moshiTraining/data/ptt_dataset \
  --annotator-dir ~/annotator \
  --whisper-model large-v3
```

Genera:

```text
data_stereo/<session_id>.wav   # estèreo 24 kHz: Ch0=assistent, Ch1=usuari
data_stereo/<session_id>.json  # alignments [paraula, [t0, t1], "SPEAKER_MAIN"]
train.jsonl                    # {"path": "data_stereo/x.wav", "duration": s}
manifest.json                  # timeline de torns, durades i errors d'anotació
```

- Els JSON d'alineaments els produeix
  [`whisper-annotator-ca`](https://github.com/immirete/whisper-annotator-ca)
  (derivat d'`annotate.py` de `kyutai-labs/moshi-finetune`). Si no tens
  l'anotador instal·lat, passa `--no-annotate` o `--annotator-dir`.
- `moshi-finetune` només llegeix el text de Ch0 (`keep_main_only=True`), per això
  l'anotador només transcriu el canal esquerre.
- Si la sessió té salutació inicial (`greeting.audio_wav`), l'exportador la
  col·loca a Ch0 al principi (amb silenci a Ch1); serveix per entrenar que
  Moshi prengui la iniciativa. Els torns sense àudio d'assistent s'ometen.
- Abans d'anotar amb GPU, allibera VRAM (`ollama stop <model>`): l'anotador
  carrega Whisper `large-v3` (l'exportador força `WHISPER_FP16=1`).
- Els paths del JSONL són relatius al directori del dataset; executa
  l'entrenament amb aquest directori com a directori de treball.

## Llicències i privadesa

- Les gravacions són veu de l'usuari i de veus TTS; abans d'entrenar o publicar
  cal consentiment explícit i revisar les llicències dels models TTS/veus.
- No barrejar dades de branques de llicència diferents (p. ex. CC0 vs CC BY-NC-SA)
  en un mateix run d'entrenament.
- Aquest codi es publica sota llicència MIT (vegeu `LICENSE`). L'anotador
  extern és una obra derivada de `moshi-finetune` (Apache 2.0).

## Desenvolupament

```bash
./autoconfigurador.sh --test
```

- `backend/` — FastAPI, configuració, serveis (STT/LLM/TTS), gravació, exportador.
- `frontend/` — interfície push-to-talk (HTML/CSS/JS sense build).
- `scripts/` — CLI d'exportació i utilitats.
- `tests/` — pytest (sessions, adaptador TTS, exportador).
- `docs/ROADMAP.md` — full de ruta: interrupcions, podcasts, LLaMA-Omni.

## Limitacions conegudes

- Un usuari i una sessió alhora; l'historial de conversa viu en memòria i es
  perd en reiniciar (els fitxers es conserven).
- Push-to-talk manual per defecte; el VAD (Silero al navegador) és opcional i
  s'activa amb el commutador «Mans lliures (VAD)». No hi ha VAD al servidor ni
  detecció sempre-activa; amb altaveus oberts el barge-in pot autointerrompre's
  per eco (usar auriculars).
- El model de veu Matxa-TTS té llicència `custom-ro-nc-openrail-m` (només
  recerca/no comercial): no barrejar les seves veus amb dades de la branca
  comercial del TFG.
- Sense streaming: Whisper → Ollama → Matxa en sèrie.
- Si Matxa falla, la resposta textual es mostra igualment.
- No hi ha autenticació; mantén el servidor a localhost.
- L'exportador Moshi reconstrueix una timeline seqüencial (torn usuari →
  torn assistent, amb pauses fixes) a partir dels àudios desats; no reprodueix
  el temps real entre torns ni el barge-in.
- `annotate.py` de l'anotador afegeix 1 s de silenci als segments VAD: en àudios
  de >10 s la primera paraula de cada segment pot portar un timestamp fins a
  1 s massa aviat (la resta de paraules són correctes).
