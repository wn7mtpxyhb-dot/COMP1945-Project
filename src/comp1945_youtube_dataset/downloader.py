from __future__ import annotations

import argparse
import importlib.util
import json
import re
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Sequence

DEFAULT_SUBTITLE_LANGS = ["yue", "zh-HK", "zh-Hant", "zh-TW", "zh", "en"]
DEFAULT_MIN_SEGMENT_DURATION_SECONDS = 1.0


@dataclass(frozen=True)
class CaptionSegment:
    start: float
    end: float
    text: str


def load_urls(path: Path | str) -> List[str]:
    """Load YouTube sources from a file, ignoring blank lines and comments."""
    url_path = Path(path)
    urls: List[str] = []
    for raw_line in url_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        urls.append(line)
    return urls


def is_collection_source(source: str) -> bool:
    """Return True for YouTube channel, handle, playlist, or videos tab URLs."""
    source = source.strip()
    if "youtube.com/playlist" in source or "list=" in source:
        return True
    collection_markers = (
        "youtube.com/@",
        "youtube.com/channel/",
        "youtube.com/c/",
        "youtube.com/user/",
    )
    if any(marker in source for marker in collection_markers):
        return "watch?v=" not in source
    return False


def expand_collection_source(source: str, max_videos: Optional[int] = None) -> List[str]:
    """Expand a YouTube channel or playlist URL into video URLs using yt-dlp."""
    command = [
        *resolve_command("yt-dlp"),
        "--flat-playlist",
        "--print",
        "webpage_url",
    ]
    if max_videos is not None:
        command.extend(["--playlist-end", str(max_videos)])
    command.append(source)
    completed = subprocess.run(command, check=True, capture_output=True, text=True)
    return [line.strip() for line in completed.stdout.splitlines() if line.strip()]


def expand_sources(sources: Iterable[str], max_videos: Optional[int] = None) -> List[str]:
    """Expand video/channel/playlist sources into a de-duplicated video URL list."""
    expanded_urls: List[str] = []
    seen = set()
    for source in sources:
        candidates = (
            expand_collection_source(source, max_videos=max_videos)
            if is_collection_source(source)
            else [source]
        )
        for candidate in candidates:
            if candidate in seen:
                continue
            seen.add(candidate)
            expanded_urls.append(candidate)
    return expanded_urls


def write_review_urls(path: Path | str, urls: Sequence[str]) -> None:
    """Write candidate URLs for manual review before downloading audio."""
    review_path = Path(path)
    review_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Review these candidate videos before downloading.",
        "# Delete irrelevant lines, then rerun without --dry-run using this file.",
        *urls,
    ]
    review_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_timestamp(value: str) -> float:
    """Parse a WebVTT timestamp into seconds."""
    parts = value.strip().split(":")
    if len(parts) == 3:
        hours = int(parts[0])
        minutes = int(parts[1])
        seconds = float(parts[2])
    elif len(parts) == 2:
        hours = 0
        minutes = int(parts[0])
        seconds = float(parts[1])
    else:
        raise ValueError(f"Invalid timestamp: {value}")
    return hours * 3600 + minutes * 60 + seconds


def clean_caption_text(text: str) -> str:
    """Remove common VTT/HTML caption markup while keeping Cantonese text."""
    text = re.sub(r"<\/?v(?:\s+[^>]*)?>", "", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("&nbsp;", " ")
    text = text.replace("&amp;", "&")
    text = text.replace("&lt;", "<")
    text = text.replace("&gt;", ">")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def parse_vtt(content: str) -> List[CaptionSegment]:
    """Parse WebVTT captions into timestamped segments."""
    segments: List[CaptionSegment] = []
    lines = content.replace("\ufeff", "").splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if "-->" not in line:
            i += 1
            continue

        timing = line
        start_raw, end_part = timing.split("-->", 1)
        end_raw = end_part.strip().split()[0]
        start = parse_timestamp(start_raw.strip())
        end = parse_timestamp(end_raw.strip())

        i += 1
        text_lines: List[str] = []
        while i < len(lines) and lines[i].strip():
            text_lines.append(lines[i].strip())
            i += 1

        text = clean_caption_text(" ".join(text_lines))
        if text:
            segments.append(CaptionSegment(start=start, end=end, text=text))
        i += 1
    return segments


def find_caption_file(caption_dir: Path, video_id: str) -> Optional[Path]:
    """Find the first downloaded VTT caption file for a video."""
    candidates = sorted(caption_dir.glob(f"{video_id}*.vtt"))
    return candidates[0] if candidates else None


def relative_to_output(path: Path, output_dir: Path) -> str:
    try:
        return path.relative_to(output_dir).as_posix()
    except ValueError:
        return path.as_posix()


def write_manifest(
    manifest_path: Path | str,
    video_id: str,
    source_url: str,
    title: str,
    audio_path: Path | str,
    caption_path: Path | str,
    segments: Sequence[CaptionSegment],
    min_segment_duration: float = DEFAULT_MIN_SEGMENT_DURATION_SECONDS,
) -> int:
    """Append caption segments as STT-ready JSONL manifest rows.

    The manifest is idempotent: re-running the downloader for the same video skips
    rows that are already present instead of duplicating training examples.
    Extremely short rolling-caption fragments are skipped because they are not
    useful STT training rows.
    """
    manifest = Path(manifest_path)
    manifest.parent.mkdir(parents=True, exist_ok=True)

    audio = Path(audio_path)
    caption = Path(caption_path)
    output_dir = Path(os.path.commonpath([manifest.parent, audio.parent, caption.parent]))

    existing_rows = set()
    existing_row_jsons: List[str] = []
    if manifest.exists():
        for line in manifest.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                existing_row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if float(existing_row.get("duration", 0)) < min_segment_duration:
                continue
            row_json = json.dumps(existing_row, ensure_ascii=False, sort_keys=True)
            if row_json in existing_rows:
                continue
            existing_rows.add(row_json)
            existing_row_jsons.append(row_json)
        manifest.write_text(
            "".join(f"{row_json}\n" for row_json in existing_row_jsons),
            encoding="utf-8",
        )

    rows = 0
    with manifest.open("a", encoding="utf-8") as handle:
        for segment in segments:
            duration = round(segment.end - segment.start, 3)
            if duration < min_segment_duration:
                continue
            row = {
                "audio_filepath": relative_to_output(audio, output_dir),
                "caption_filepath": relative_to_output(caption, output_dir),
                "duration": duration,
                "end": round(segment.end, 3),
                "source_url": source_url,
                "start": round(segment.start, 3),
                "text": segment.text,
                "title": title,
                "video_id": video_id,
            }
            row_json = json.dumps(row, ensure_ascii=False, sort_keys=True)
            if row_json in existing_rows:
                continue
            handle.write(row_json + "\n")
            existing_rows.add(row_json)
            rows += 1
    return rows


def resolve_command(name: str) -> List[str]:
    """Return a command prefix for a CLI tool, with Python-module fallback."""
    executable = shutil.which(name)
    if executable is not None:
        return [executable]
    module_name = name.replace("-", "_")
    if importlib.util.find_spec(module_name) is not None:
        return [sys.executable, "-m", module_name]
    raise RuntimeError(
        f"Required tool '{name}' was not found on PATH or as an installed Python module. "
        f"Install it before running downloads."
    )


def require_tool(name: str) -> None:
    resolve_command(name)


def run_command(command: Sequence[str]) -> None:
    printable = " ".join(str(part) for part in command)
    print(f"$ {printable}")
    subprocess.run(command, check=True)


def download_subtitles(
    url: str,
    caption_dir: Path,
    video_id: str,
    subtitle_langs: Sequence[str] = DEFAULT_SUBTITLE_LANGS,
    allow_auto_captions: bool = False,
) -> Optional[Path]:
    """Download YouTuber-uploaded CC subtitles and return the first usable VTT.

    By default this intentionally uses only manually uploaded YouTube CC captions
    via yt-dlp's --write-subs. Auto-generated captions can be lower quality for
    Cantonese STT labels, so callers must explicitly opt in with
    allow_auto_captions=True.
    """
    caption_template = str(caption_dir / "%(id)s.%(ext)s")
    for lang in subtitle_langs:
        # Use wildcard matching (e.g. yue.*) to catch regional variants like yue-HK
        # while still iterating to prevent one failed/throttled lang from stopping others.
        lang_pattern = f"{lang}.*" if not lang.endswith(".*") else lang
        subtitle_command = [
            *resolve_command("yt-dlp"),
            "--skip-download",
            "--write-subs",
            "--sub-langs",
            lang_pattern,
            "--sub-format",
            "vtt",
            "-o",
            caption_template,
            url,
        ]
        if allow_auto_captions:
            subtitle_command.insert(3, "--write-auto-subs")
        try:
            run_command(subtitle_command)
        except subprocess.CalledProcessError as exc:
            print(f"Subtitle download failed for language {lang}: {exc}")
            continue

        caption_file = find_caption_file(caption_dir, video_id)
        if caption_file is not None:
            return caption_file
    return find_caption_file(caption_dir, video_id)


def extract_metadata(url: str) -> dict:
    """Read YouTube metadata using yt-dlp without downloading media."""
    command = [*resolve_command("yt-dlp"), "--dump-json", "--skip-download", url]
    completed = subprocess.run(command, check=True, capture_output=True, text=True)
    return json.loads(completed.stdout)


def download_one(
    url: str,
    output_dir: Path,
    subtitle_langs: Sequence[str] = DEFAULT_SUBTITLE_LANGS,
    allow_auto_captions: bool = False,
) -> int:
    """Download one video's audio/captions and append rows to manifest."""
    require_tool("yt-dlp")
    require_tool("ffmpeg")

    output_dir = Path(output_dir)
    raw_audio_dir = output_dir / "raw" / "audio"
    caption_dir = output_dir / "raw" / "captions"
    metadata_dir = output_dir / "raw" / "metadata"
    processed_audio_dir = output_dir / "processed" / "audio"
    manifest_path = output_dir / "processed" / "manifests" / "manifest.jsonl"

    for directory in [raw_audio_dir, caption_dir, metadata_dir, processed_audio_dir, manifest_path.parent]:
        directory.mkdir(parents=True, exist_ok=True)

    metadata = extract_metadata(url)
    video_id = metadata.get("id") or "unknown_video"
    title = metadata.get("title") or ""
    source_url = metadata.get("webpage_url") or url

    (metadata_dir / f"{video_id}.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # Download audio directly into the processed directory because yt-dlp's
    # extract-audio postprocessor replaces the downloaded media with WAV.
    audio_template = str(processed_audio_dir / "%(id)s.%(ext)s")

    caption_file = download_subtitles(
        url=url,
        caption_dir=caption_dir,
        video_id=video_id,
        subtitle_langs=subtitle_langs,
        allow_auto_captions=allow_auto_captions,
    )

    wav_path = processed_audio_dir / f"{video_id}.wav"
    audio_command = [
        *resolve_command("yt-dlp"),
        "-f",
        "bestaudio/best",
        "-o",
        audio_template,
        "--extract-audio",
        "--audio-format",
        "wav",
        "--postprocessor-args",
        "ffmpeg:-ac 1 -ar 16000",
        url,
    ]
    # Use ffmpeg postprocessor to create a WAV. yt-dlp names it under processed_audio_dir.
    run_command(audio_command)

    # yt-dlp may produce the file directly in processed_audio_dir using the id.
    produced_wavs = sorted(processed_audio_dir.glob(f"{video_id}*.wav"))
    if produced_wavs:
        produced_wavs[0].replace(wav_path)

    caption_file = caption_file or find_caption_file(caption_dir, video_id)
    if caption_file is None:
        print(f"No caption file found for {video_id}; skipping manifest rows.")
        return 0
    if not wav_path.exists():
        print(f"Warning: expected WAV not found at {wav_path}. Manifest will still reference it.")

    segments = parse_vtt(caption_file.read_text(encoding="utf-8"))
    rows = write_manifest(
        manifest_path=manifest_path,
        video_id=video_id,
        source_url=source_url,
        title=title,
        audio_path=wav_path,
        caption_path=caption_file,
        segments=segments,
    )
    print(f"Wrote {rows} manifest rows for {video_id}")
    return rows


def download_many(
    urls: Iterable[str],
    output_dir: Path,
    subtitle_langs: Sequence[str] = DEFAULT_SUBTITLE_LANGS,
    allow_auto_captions: bool = False,
) -> int:
    total_rows = 0
    for url in urls:
        try:
            total_rows += download_one(
                url=url,
                output_dir=output_dir,
                subtitle_langs=subtitle_langs,
                allow_auto_captions=allow_auto_captions,
            )
        except subprocess.CalledProcessError as exc:
            print(f"Download failed for {url}: {exc}")
        except RuntimeError as exc:
            print(f"Setup error for {url}: {exc}")
            raise
    return total_rows


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Download Cantonese YouTube audio + captions for STT dataset preparation."
    )
    parser.add_argument("source_file", type=Path, help="Text file containing YouTube video, channel, or playlist URLs.")
    parser.add_argument("--output-dir", type=Path, default=Path("data"), help="Dataset output directory.")
    parser.add_argument(
        "--max-videos",
        type=int,
        default=None,
        help="Maximum videos to collect from each channel or playlist source.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Expand sources and write candidate URLs for review without downloading audio or captions.",
    )
    parser.add_argument(
        "--review-output",
        type=Path,
        default=None,
        help="Path for --dry-run candidate URL file. Defaults to <output-dir>/candidate_urls.txt.",
    )
    parser.add_argument(
        "--subtitle-langs",
        default=",".join(DEFAULT_SUBTITLE_LANGS),
        help="Comma-separated subtitle language preference list.",
    )
    parser.add_argument(
        "--allow-auto-captions",
        action="store_true",
        help="Allow YouTube automatic captions as a fallback. By default only YouTuber-uploaded CC captions are used.",
    )
    parser.add_argument(
        "--manual-subs-only",
        action="store_true",
        help="Deprecated compatibility flag; manual YouTuber-uploaded CC captions are already the default.",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    sources = load_urls(args.source_file)
    if not sources:
        parser.error(f"No sources found in {args.source_file}")

    urls = expand_sources(sources, max_videos=args.max_videos)
    if not urls:
        parser.error(f"No video URLs found from sources in {args.source_file}")

    if args.dry_run:
        review_output = args.review_output or args.output_dir / "candidate_urls.txt"
        write_review_urls(review_output, urls)
        print(f"Wrote {len(urls)} candidate video URLs to {review_output}")
        print("Review the file, delete irrelevant videos, then rerun without --dry-run.")
        return 0

    langs = [lang.strip() for lang in args.subtitle_langs.split(",") if lang.strip()]
    total = download_many(
        urls=urls,
        output_dir=args.output_dir,
        subtitle_langs=langs,
        allow_auto_captions=args.allow_auto_captions and not args.manual_subs_only,
    )
    print(f"Done. Total manifest rows: {total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
