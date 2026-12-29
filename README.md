# Real-Voice 1.0

A speech-to-text diarization benchmark built on real meetings.

A transcript can get every word right and still get the meeting wrong. In a conversation between several people, knowing who made a commitment, raised an objection, or proposed an idea is just as important as knowing what was said.

Multi-speaker conversations are a defining feature of workplace communication. In 2022, Zoom reported an average of seven participants per meeting.<sup>[1](https://www.zoom.com/en/blog/how-you-used-zoom-2022/)</sup> Doodle's 2023 State of Meetings report found that meetings with six to ten participants alone accounted for 43% of meetings in North America and 42% in Europe.<sup>[2](https://doodle.com/en/state-of-meetings-report-2023/)</sup> A benchmark for real-world meeting transcription should reflect how these conversations actually unfold, with multiple speakers, interruptions, overlapping speech, and uneven participation.

We built Real-Voice to measure how accurately speech-to-text systems capture what was said and who said it. We rank transcription systems by concatenated minimum-permutation word error rate (cpWER), a metric that accounts for both transcription accuracy and speaker attribution.

The benchmark unit is a **15-minute session**. Every call is cut into 900-second windows, each window is sent to a system as its own recording, and a session is scored only when at least three people speak in it.

This repository is the public part of the benchmark:

- **57 sessions, 12.4 hours**: the 15-minute clips cut from 23 calls in English (US), English (India), English (Philippines), Spanish, Hindi, Tagalog and Bengali, exactly as every system received them. Only clips where three or more people speak are in the benchmark
- a **reviewed reference transcript** for every session, with speaker labels and timestamps
- the **scoring code** behind the leaderboard
- **every system's output** on 49 of these sessions, and the scores they produce. The 8 English (US) sessions are new: their outputs and scores are not here yet

The leaderboard uses 128 sessions (26.6 hours) from 42 calls: 49 of these and 79 from 27 real customer meetings that are not released. The 8 English (US) sessions are not in it yet. The write-up is in [`docs/index.html`](docs/index.html).

## Quick start

```bash
git clone https://github.com/bear-ai-dev/real-voice && cd real-voice
pip install -r requirements.txt
scripts/download_audio.sh                 # the 57 session clips, 0.7 GB, into data/public/sessions/ (checked against their checksums)
```

Run your system on each `data/public/sessions/<session>.flac` as a separate recording, write one `<session>.json` per session, then:

```bash
python -m realvoice.score --hyp my_outputs --out my_scores.csv
```

To check your setup, score one of the published outputs. It should print the numbers in `results/public_scores.csv`:

```bash
python -m realvoice.score --hyp systems/elevenlabs_scribe_v3
```

## Output format

```json
{"segments": [
  {"start": 12.31, "end": 14.02, "speaker": "A", "text": "so yeah I have been"},
  {"start": 14.40, "end": 15.10, "speaker": "B", "text": "okay"}
]}
```

- `start`, `end`: seconds from the start of the session. Single words or longer segments both work.
- `speaker`: any label. It has to mean the same person for the whole session; labels are not shared across sessions.
- `text`: what was said. Leave it empty if your system only labels speakers; you then get DER and speaker count.
- No timestamps? Set `start` and `end` to `null` and you get WER and CER only.
- If each segment is a sub-word token, add `"subword_tokens": true` at the top level; a token that starts with a space starts a new word.

Send each session in one go. Do not pass the reference, the call name, the speaker count or earlier sessions to the system.

## What is scored

| Metric | What it is |
|---|---|
| **cpWER** | Concatenated minimum-permutation word error rate, the ranking metric. Each speaker's words are joined, the system's speakers are paired with the real ones in the way that gives the fewest errors, and errors are divided by the reference word count. A word given to the wrong person counts as an error. |
| WER | Word error rate on all words in time order, speakers ignored. |
| CER | The same on characters. |
| Speaker count error | How far the number of speakers found is from the number who speak in the session, averaged over sessions. |
| DER | Diarization error rate, ±250 ms collar, overlapped speech skipped, over the session minus the spans left out. |

Scores for several sessions are pooled: total errors over total reference words.

Before scoring, both sides go through the same normalizer (`realvoice/prep.py`): case, punctuation, numbers, fillers and common spelling variants are evened out. Spans the reviewers marked as inaudible are left out for everyone (`*.unscored.json`).

**Hindi and Bengali are scored script-blind.** The references write English words in Latin script; some systems write them in Devanagari or Bengali script. A word in local script counts as the English word when it sounds the same as an English word in that session's reference (`realvoice/scriptblind.py`). For example, the output «डिफरेंट रिपोर्ट्स हैं, सेल्स रिपोर्ट» is scored as «different reports हैं sales report». Words the reviewers write in local script in the public Hindi or Bengali references, or in that session's reference, are never changed, and the reference itself is never changed. The match is approximate. Pass `--strict` to score without it.

## The calls

| Call | Language | Speakers | Sessions | Minutes | Reference words |
|---|---|---:|---:|---:|---:|
| RVP-BN-01 | Bengali | 3 | 1 | 15 | 2,087 |
| RVP-EN-IN-01 | English (India) | 5 | 2 | 22 | 2,699 |
| RVP-EN-IN-02 | English (India) | 5 | 2 | 28 | 4,003 |
| RVP-EN-IN-03 | English (India) | 5 | 3 | 33 | 3,810 |
| RVP-EN-IN-04 | English (India) | 5 | 3 | 36 | 4,893 |
| RVP-EN-PH-01 | English (Philippines) | 5 | 5 | 61 | 5,377 |
| RVP-EN-US-01 | English (United States) | 6 | 1 | 15 | 2,263 |
| RVP-EN-US-02 | English (United States) | 5 | 1 | 15 | 2,129 |
| RVP-EN-US-03 | English (United States) | 3 | 1 | 15 | 2,501 |
| RVP-EN-US-04 | English (United States) | 4 | 1 | 15 | 2,394 |
| RVP-EN-US-05 | English (United States) | 5 | 1 | 15 | 2,177 |
| RVP-EN-US-06 | English (United States) | 6 | 1 | 15 | 2,839 |
| RVP-EN-US-07 | English (United States) | 5 | 1 | 15 | 2,438 |
| RVP-EN-US-08 | English (United States) | 3 | 1 | 15 | 2,655 |
| RVP-ES-01 | Spanish | 4 | 4 | 55 | 9,675 |
| RVP-ES-02 | Spanish | 4 | 3 | 41 | 6,298 |
| RVP-ES-03 | Spanish | 4 | 5 | 61 | 7,091 |
| RVP-HI-01 | Hindi | 5 | 2 | 26 | 3,797 |
| RVP-HI-02 | Hindi | 5 | 3 | 36 | 5,501 |
| RVP-HI-03 | Hindi | 5 | 3 | 38 | 6,531 |
| RVP-HI-04 | Hindi | 5 | 3 | 33 | 4,142 |
| RVP-TL-01 | Tagalog | 4 | 5 | 67 | 8,279 |
| RVP-TL-02 | Tagalog | 4 | 5 | 72 | 9,171 |

Each session is the stretch from `start` to `end` (seconds into the call) in `data/public/sessions.csv`, cut from the call's mixed recording with nothing else done to the audio. `active_speakers` is the number of people who speak in the session according to the reference. Pieces of these calls where fewer than three people speak are not part of the benchmark and are not included. In the English (US) sessions, names of people, companies and places are muted; each muted span is listed in the session's `*.unscored.json` with the reason `[muted]` and is left out of scoring. The clips come as two archives, [49 sessions](https://pub-b760ad84888a45748069580c8e54b808.r2.dev/real-voice-public-sessions.tar) and [8 English (US) sessions](https://pub-b760ad84888a45748069580c8e54b808.r2.dev/real-voice-public-us-english.tar); `audio_sha256` in `sessions.csv` is each file's checksum.

Session names read `RVP-<language>-<call>_p<part>`: `EN-US`, `EN-IN` and `EN-PH` are English (US, India, Philippines), `ES` Spanish, `HI` Hindi, `BN` Bengali, `TL` Tagalog.

Audio is 16 kHz mono FLAC. The full calls are also available (`scripts/download_audio.sh --calls`, or `--speakers` for everything): each has a mixed recording (`.mix.flac`, the file the sessions were cut from) and one recording per participant (`.speakerNN.flac`). `Speaker N` in a reference is the voice on `speakerNN`; `data/public/speaker_tracks.csv` lists every track with its label. RVP-HI-02 has a sixth track, `speaker01`, for a participant who is not in the transcript. The full calls live in the [`audio-v1.1` release](https://github.com/bear-ai-dev/real-voice/releases/tag/audio-v1.1); `data/public/audio_files.csv` lists every file with its checksum.

## Results on the public sessions

cpWER in %, pooled per language over the public sessions, number of sessions in brackets. Hindi and Bengali are script-blind. The 8 English (US) sessions are not included yet. These are the public sessions only, so they differ from the leaderboard, which pools them with the private calls.

| System | English (15) | Hindi (11) | Spanish (12) | Tagalog (10) | Bengali (1) |
|---|---:|---:|---:|---:|---:|
| Meta Muse Voice Transcribe 1.0 | 7.7 | 15.2 | 14.4 | 21.8 | 24.8 |
| AssemblyAI AssemblyAI-STT-3.7 | 10.8 | 19.5 | 20.2 | – | – |
| AirCaps A5S Async v1 | 11.0 | 87.3 | 17.6 | – | – |
| Microsoft MAI-Transcribe-2.5 | 12.7 | 21.4 | 16.6 | 18.1 | 18.4 |
| AssemblyAI Universal-3.6 Pro Realtime (streaming API) | 14.0 | 42.8 | 23.9 | – | – |
| Sarvam AI Saaras v3 | 15.0 | 24.8 | – | – | 33.5 |
| Google Gemini Transcribe 1 | 15.3 | 49.9 | 28.5 | 21.0 | 27.2 |
| Smallest AI Pulse | 16.4 | 22.9 | 23.7 | – | 36.2 |
| pyannoteAI Precision-3 + Parakeet TDT 0.6B v3 | 17.5 | – | 51.8 | – | – |
| BUT FIT DiCoW v3.3 + DiariZen v2 | 17.7 | – | – | – | – |
| pyannoteAI Precision-3 + Whisper large-v3-turbo | 18.3 | 77.2 | 48.2 | 32.4 | 98.7 |
| ElevenLabs Scribe v3 | 19.4 | 17.5 | 28.2 | 20.2 | 36.4 |
| NVIDIA Multitalker Parakeet + Nemotron 3 Diarization | 23.5 | – | – | – | – |
| Mistral AI Voxtral Mini Transcribe 3 | 23.6 | 242.7 | 22.2 | 126.5 | 28.9 |
| Deepgram Nova-3 | 25.6 | 32.4 | 31.1 | 38.2 | 33.0 |
| OpenMOSS MOSS-Transcribe-Diarize (original BF16 weights, run by us) | 26.7 | 51.5 | 28.4 | 25.9 | 111.5 |
| OpenAI gpt-4o-transcribe-diarize | 33.2 | 54.2 | 46.2 | 37.0 | 100.4 |
| ElevenLabs Scribe v2 | 35.1 | 40.2 | 46.7 | 22.2 | 27.4 |
| Soniox Soniox v5 Async | 64.7 | 74.3 | 77.0 | 39.9 | 37.7 |
| Mistral AI Voxtral Small Transcribe 3 | 127.5 | 33.1 | 27.1 | 30.6 | 29.0 |

A dash means the system does not offer the language or was not run on it.

Systems that return speaker turns and no words, DER in %:

| System | English (15) | Hindi (11) | Spanish (12) | Tagalog (10) | Bengali (1) |
|---|---:|---:|---:|---:|---:|
| pyannoteAI Precision-2 | 18.3 | 14.7 | 39.8 | 26.2 | 16.4 |
| AudioShake Diarization | 18.9 | 14.9 | 28.2 | 24.4 | 27.2 |
| BUT FIT DiariZen v2 | 19.3 | 16.2 | 29.1 | 27.1 | 21.2 |
| NVIDIA Nemotron 3 Diarization | 19.9 | 17.1 | 24.0 | 28.4 | 26.9 |
| pyannote Community-1 | 21.0 | 17.3 | 35.3 | 28.6 | 21.6 |
| pyannoteAI Precision-3 | 23.1 | 18.1 | 37.9 | 27.7 | 14.0 |
| NVIDIA Streaming Sortformer 4spk v2 | 28.6 | 26.7 | 31.0 | 30.4 | 26.0 |

Per-session numbers for every system are in [`results/public_scores.csv`](results/public_scores.csv).

## Layout

```
data/public/calls.csv           the 23 calls the sessions come from
data/public/sessions.csv        the 57 sessions: time window, speakers, audio file and checksum
data/public/references/         scoring references per session (SegLST) and the spans left out of scoring
data/public/sessions.sha256     checksums of the session clips
data/public/audio_files.csv     the full call recordings and their checksums (audio-v1.1 release)
data/public/speaker_tracks.csv  which per-speaker track goes with which reference label
realvoice/prep.py               transcript clean-up and the normalizer
realvoice/score.py              the scorer
realvoice/scriptblind.py        script-blind matching for Hindi and Bengali (with native_words.txt)
scripts/download_audio.sh       downloads the session clips (and, if asked, the full calls)
systems/<name>/                 each system's output per session
results/public_scores.csv       every system's score on every public session
docs/                           the launch write-up
```

## Licence

Code: MIT (`LICENSE`). Audio, transcripts and system outputs: evaluation only, no model training, no redistribution (`DATA_LICENSE.md`).

Questions or corrections: open an issue, or reach Specific Labs at https://withspecific.com
