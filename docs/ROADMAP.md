# Full de ruta (ROADMAP)

Objectiu: convertir aquest prototip en el **banc de generació de dades de veu
en català** del TFG, aprofitant la mateixa gravació (sessió PTT) i el mateix
format canònic (`recordings/<id>/`) per alimentar tres destinacions:

1. **Moshi** (full-duplex): estèreo 24 kHz, Ch0 = veu de l'agent/Moshi,
   Ch1 = veu de l'usuari, + `alignments` per paraula de Ch0 (`SPEAKER_MAIN`).
2. **LLaMA-Omni / Latxa-Omni**: instrucció parlada → transcripció → resposta
   (text + àudio); caldrà un adaptador al format del repo de tornada.
3. **Podcasts transcrits**: àudio llarg → transcripció amb timestamps de
   paraula amb [`whisper-annotator-ca`](https://github.com/immirete/whisper-annotator-ca),
   reutilitzant el mateix anotador que ja valida el format Moshi.

Principi de disseny: el navegador i el backend només *capturen i coordinen*;
tot el que és format de dataset viu en exportadors purs (`backend/exporter.py`
i futurs adaptadors) proveïts de tests, perquè afegir una destinació no toqui
la resta.

## Fase 0 — Feta (base operativa)

- [x] Pipeline PTT complet: MediaRecorder → FastAPI → faster-whisper (CPU/CUDA)
      → Ollama → TTS.
- [x] Adaptador TTS amb dos protocols (`tts-api`, `matxa-web`) i selecció per
      `MATXA_API_MODE=auto`.
- [x] Persistència per sessió: `metadata.json`, `conversation.json`, àudios
      crus i WAV 16 kHz, events d'interrupció/playback.
- [x] Instal·lador idempotent (`autoconfigurador.sh`) amb `--check`,
      `--test`, `--with-cuda`, `--pull-model`, i arrencada via `start.sh`
      (afegeix automàticament les llibreries CUDA del venv al
      `LD_LIBRARY_PATH`).
- [x] Exportador Moshi v0 (`scripts/export_moshi.py`): WAV estèreo 24 kHz,
      timeline seqüencial, JSON d'alineaments via `whisper-annotator-ca`,
      `train.jsonl`/`val.jsonl`, `manifest.json` i tests.
- [x] Rols configurables (`roles.json`): prompt de sistema, veu TTS i
      salutacions; selector de rol a la UI i persistència a la sessió.
- [x] L'assistent obre la conversa amb una salutació pròpia (àudio TTS generat
      en crear la sessió) i escalfa Whisper (transcrivint la salutació) +
      Ollama en segon pla (event `warmup`).
- [x] Selector de veu (16 veus de Matxa, agrupades per gènere/accent, filtre
      de veus femenines, canvi en calent) i de motor TTS (`voices.json`,
      `/api/voices`, `/api/sessions/{id}/voice`).
- [x] Interfície d'orbe HAL 9000 (canvas 2D + WebAudio) reactiu al nivell de
      veu, amb estats i colors: blau escolta, àmbar pensa, vermell parla.
- [x] Documentació (README, ROADMAP) i llicència MIT.

## Fase 1 — Captura i qualitat de dades (següent)

- [ ] **Timeline real**: registrar a `conversation.json` l'instant de cada
      event amb precisió de mostra (o offset dins la pista) per reconstruir
      solapaments reals (barge-in) en lloc de la timeline seqüencial actual.
- [x] **VAD opcional al navegador** (Silero ONNX/WASM): mode «mans lliures»
      amb llindar de silenci configurable (600 ms-3 s), pre-buffer 400 ms i
      barge-in (interromp l'assistent en detectar veu). Cal mesurar i ajustar
      els llindars amb veu real (especialment pauses llargues de persones
      grans) i el comportament amb altaveus vs auriculars.
- [ ] **VAD en mode sempre-actiu**: eliminar la necessitat del commutador i
      afinar llindars per veu de persones grans (pausa 2-5 s).
- [ ] **Mode "interrupcions"**: generar mostres on l'agent (Ch0) interromp
      l'usuari (Ch1): solapament d'1-3 paraules a l'inici del torn de
      l'agent, més mostres de control sense solapament. Marcar-ho al manifest
      (`overlap_sec`) per poder balancejar.
- [ ] **Separació per llicència** des del primer dia: campo `license_branch`
      (A: CC0/CC-BY-SA; B: BY-NC-SA) a `metadata.json` i exportadors separats.
- [ ] **Auditoria de dataset**: script que comprovi durades, silencis màxims,
      relació de paraules Ch0/durada, WER de control (Whisper) i que cada
      `.wav` tingui `.json` vàlid.
- [ ] **Correcció del desfasament d'`annotate.py`** (1 s de suspensió VAD a la
      primera paraula dels segments >10 s): afegir opció al repo anotador i
      documentar-la; els tests d'export ja validen l'estructura.

## Fase 2 — Pipeline de podcasts

- [ ] `scripts/import_podcast.py`: carpeta de MP3/WAV → normalització (24 kHz
      mono per ASR, o estèreo si cal preservar parlants) → `annotate.py`
      (whisper-annotator-ca) → JSON per fitxer amb timestamps de paraula.
- [ ] Mode *dataset podcast*: JSONL amb `{"path", "duration", "source",
      "url", "license"}` reutilitzant `manifest.json`.
- [ ] `scripts/export_llama_omni.py` (stub documentat): podcast transcrit →
      instruct dataset (speech input + text) segons el format del repo de
      `llama-omni` que tinguis al Docker; validar-lo contra el seu loader.
- [ ] Diarització opcional (pyannote) per etiquetar «SPEAKER_MAIN» de
      l'hoste i mantenir els MP3 originals amb `metadata` de llicència.

## Fase 3 — Adaptació LLaMA-Omni

- [ ] Revisar el format exacte de dades d'entrenament de `llama-omni` /
      `llama-omni2` (JSON amb converses i camins de speech embeddings/unit
      codes) i implementar un exportador germà de `export_moshi.py` que
      consumeixi les mateixes sessions PTT.
- [ ] Reutilitzar l'`audio/user_*.wav` i `assistant_*.wav` per construir
      `(speech_input, text_response, speech_output)` sense passar per estèreo.
- [ ] Pipeline d'avaluació comú (WER de transcripció, latència, MOS) entre
      Moshi LoRA i LLaMA-Omni/Latxa-Omni.

## Fase 4 — Entrenament i avaluació

- [ ] Generador sintètic controlat: guions de català + Matxa TTS per a usuari
      (veus llicenciades) i una llista de frases pròpies per a l'agent; el
      generador reutilitza el mateix ensamblador estèreo i l'anotador.
- [ ] Configs de `moshi-finetune` per a RTX 3090 i 4×A40/H100 del clúster.
- [ ] Ablacions: veu de l'agent (pròpia vs TTS), solapament, pauses llargues,
      durada de mostra, LoRA rank / `ft_embed`.

## Idees descartades o ajornades

- TTS de Matxa com a veu de l'assistent en dades d'entrenament: ajornat per
  dubtes de llicència de les veus; l'agent parla una veu pròpia (drets propis).
- Streaming token a token del LLM cap al TTS: agreujaria la latència d'UI;
  es farà quan hi hagi model full-duplex o si es vol una comparativa cascada.
