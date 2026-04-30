# COMP1945 Cantonese YouTube STT Dataset Technical Plan

## Goal

Prepare a small, clean Cantonese speech dataset for experimenting with speech-to-text fine-tuning. The dataset should pair YouTube audio with captions/transcripts so captions can be used as an initial weak label and manually cross-checked before training.

## Why not 150–200 hours for the first version

For a COMP1945 project, 150–200 hours is too large for initial cleaning, legal review, manual QA, storage, and fine-tuning experiments. A better technical plan is staged:

1. Pilot set: 2–5 hours
   - Prove download, caption extraction, audio conversion, manifest generation, and QA workflow.
2. Small training set: 10–20 hours
   - Enough to test Whisper / wav2vec-style fine-tuning or adapter/LoRA experiments.
3. Expanded set: 30–50 hours only if the pipeline and labels are good.

Quality matters more than raw hours. Bad captions will hurt STT fine-tuning.

## Data sources

Target YouTube content:

- Hong Kong daily living conversations
- Elderly interviews
- Welfare / public service / community support discussions
- Cantonese content with manual subtitles when possible

Prefer:

- Videos with Creative Commons or explicit permission
- Clear speech, low background music
- Natural conversational Cantonese
- Traditional Chinese / Cantonese captions

Avoid:

- Copyright-restricted media without permission
- Heavy music/noise
- Mandarin-only videos
- Auto-captions with obvious large error rates
- Sensitive personal data unless consent and anonymisation are handled

## Pipeline architecture

Input:

- A text file of YouTube URLs, one URL per line.
- Blank lines and `# comments` are ignored.

Processing:

1. Use `yt-dlp` to fetch metadata.
2. Download best audio only.
3. Download manual subtitles first; use automatic subtitles only if explicitly enabled.
4. Convert audio to STT-friendly WAV: 16 kHz, mono PCM.
5. Parse VTT captions into time-aligned segments.
6. Write one JSONL manifest row per caption segment.

Output layout:

```text
data/
  raw/
    audio/          # optional scratch area for raw audio if you choose to keep originals
    captions/       # downloaded .vtt subtitle files
    metadata/       # yt-dlp metadata JSON
  processed/
    audio/          # 16 kHz mono .wav files
    manifests/
      manifest.jsonl
```

Manifest schema:

```json
{
  "video_id": "youtube_id",
  "source_url": "https://youtu.be/...",
  "title": "video title",
  "audio_filepath": "processed/audio/video_id.wav",
  "caption_filepath": "raw/captions/video_id.zh-Hant.vtt",
  "start": 12.3,
  "end": 17.8,
  "duration": 5.5,
  "text": "caption text"
}
```

## Caption cross-check workflow

Use captions as weak labels, not final ground truth.

Recommended QA steps:

1. Automatically filter segments:
   - Drop empty captions.
   - Drop segments shorter than 0.5 seconds.
   - Drop segments longer than 30 seconds.
   - Flag non-Chinese-heavy text for review.
2. Manual spot check:
   - Review 5–10% of segments per source video.
   - Mark videos as keep / fix / reject.
3. Optional forced alignment later:
   - Use Whisper timestamps or Montreal Forced Aligner style tools to improve segment boundaries.
4. Final training split:
   - Split by video/source, not by segment, to avoid data leakage.

## Government form structured labels

The broader system also needs structured welfare-intake fields. Keep that separate from raw speech collection:

- `schemas/forms/*.json`: form schemas and field labels
- `data/structured_examples/*.jsonl`: synthetic or manually created filled-form examples
- Link speech transcripts to structured labels only after consent/privacy review

Example fields:

- applicant_name
- hk_id_last_digits
- age
- address_district
- household_size
- income_range
- benefit_type
- supporting_documents

For privacy, do not collect real HKID numbers or sensitive personal data from YouTube.

## Tooling

Core dependency:

- `yt-dlp` Python package / CLI
- `ffmpeg` installed on system PATH

Development dependency:

- `pytest`

## Legal and ethics notes

YouTube downloading can violate platform terms or copyright if used incorrectly. For a real dataset, use only content with permission, Creative Commons licensing, or content you own. Do not redistribute downloaded audio unless license allows it. Keep raw data local and document source URLs/licenses.

## Next technical milestones

1. Build URL ingestion + caption parser + manifest writer.
2. Add downloader CLI using `yt-dlp`.
3. Run pilot with 3–5 manually selected Cantonese videos.
4. Generate quality report: total hours, number of segments, caption availability, average segment length.
5. Decide whether to continue to 10–20 hours.
