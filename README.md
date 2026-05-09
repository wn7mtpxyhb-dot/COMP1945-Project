# COMP1945 Project

Cantonese YouTube audio + caption collection toolkit for preparing a clean speech-to-text fine-tuning dataset.

This repository is designed for a COMP1945 project around a Voice-Activated Narrative Welfare Intake System. The first milestone is a small, auditable Cantonese speech dataset where YouTube audio is paired with captions for manual cross-checking before any STT fine-tuning.

## Important scope note

Do not start with 150–200 hours. For this project, start with:

- Pilot: 2–5 hours
- Small training set: 10–20 hours
- Expanded set only after QA: 30–50 hours

Caption quality and legal permission matter more than raw hours.

## What the script does

Given a text file of YouTube sources, it can:

1. Accept individual video URLs, playlist URLs, and channel URLs / handles.
2. Expand channel and playlist sources into candidate video URLs using `yt-dlp`.
3. Optionally run in `--dry-run` mode to write a review file before downloading.
4. Download best available audio using `yt-dlp`.
5. Download YouTuber-uploaded CC captions where available.
6. Convert audio to 16 kHz mono WAV using ffmpeg.
7. Parse VTT captions into timestamped text segments.
8. Write a JSONL manifest for STT training / review.

## Repository layout

```text
src/comp1945_youtube_dataset/downloader.py   # main library + CLI
scripts/download_cantonese_youtube.py        # convenience wrapper
docs/technical_plan.md                       # technical dataset plan
tests/test_downloader.py                     # unit tests
sample_urls.txt                              # example input format
```

Generated data is ignored by Git:

```text
data/raw/captions/
data/raw/metadata/
data/processed/audio/
data/processed/manifests/
```

## Setup

```bash
cd /Users/roy/repos/COMP1945-Project
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

You also need ffmpeg installed:

```bash
ffmpeg -version
```

On macOS, if missing:

```bash
brew install ffmpeg
```

## Usage

Create a source file. It can contain individual video URLs, channel URLs / handles, and playlist URLs:

```text
# sample_urls.txt
https://www.youtube.com/watch?v=VIDEO_ID
https://youtu.be/ANOTHER_ID
https://www.youtube.com/@CHANNEL_HANDLE
https://www.youtube.com/playlist?list=PLAYLIST_ID
```

Recommended channel workflow: first run a dry run to collect candidate videos without downloading audio:

```bash
python scripts/download_cantonese_youtube.py sample_urls.txt \
  --output-dir data \
  --max-videos 20 \
  --dry-run
```

This writes:

```text
data/candidate_urls.txt
```

Review that file, delete irrelevant videos, then download from the reviewed file:

```bash
python scripts/download_cantonese_youtube.py data/candidate_urls.txt --output-dir data
```

For a small manually curated URL file, you can still run the downloader directly:

```bash
python scripts/download_cantonese_youtube.py sample_urls.txt --output-dir data
```

Or use the package module:

```bash
python -m comp1945_youtube_dataset.downloader sample_urls.txt --output-dir data
```

Default subtitle language preference for manually uploaded YouTube CC captions:

```text
yue, zh-HK, zh-Hant, zh-TW, zh, en
```

You can override it:

```bash
python scripts/download_cantonese_youtube.py sample_urls.txt \
  --subtitle-langs yue,zh-HK,zh-Hant,zh
```

By default, the downloader uses only YouTuber-uploaded CC captions via `yt-dlp --write-subs`. This is better for STT labels than YouTube auto captions. If a video has no uploaded CC and you only want a rough weak label, explicitly opt into automatic captions:

```bash
python scripts/download_cantonese_youtube.py sample_urls.txt \
  --output-dir data \
  --allow-auto-captions
```

## Output manifest

The script writes:

```text
data/processed/manifests/manifest.jsonl
```

Each row looks like:

```json
{
  "audio_filepath": "processed/audio/video_id.wav",
  "caption_filepath": "raw/captions/video_id.zh-Hant.vtt",
  "duration": 5.5,
  "end": 17.8,
  "source_url": "https://youtu.be/...",
  "start": 12.3,
  "text": "caption text",
  "title": "video title",
  "video_id": "video_id"
}
```

## Testing

```bash
source .venv/bin/activate
pytest -q
```

## Legal / ethics warning

Use only videos you own, videos with permission, or videos with suitable licenses. Do not redistribute downloaded audio unless the license allows it. Captions from YouTube should be treated as weak labels and manually checked before training.
