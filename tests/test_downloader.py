import subprocess
from pathlib import Path

from comp1945_youtube_dataset.downloader import (
    CaptionSegment,
    download_subtitles,
    expand_sources,
    is_collection_source,
    load_urls,
    parse_vtt,
    resolve_command,
    write_manifest,
    write_review_urls,
)


def test_load_urls_ignores_blank_lines_and_comments(tmp_path):
    url_file = tmp_path / "urls.txt"
    url_file.write_text(
        "\n"
        "# Hong Kong elderly interview playlist notes\n"
        "https://www.youtube.com/watch?v=abc12345678\n"
        "  https://youtu.be/def12345678  \n",
        encoding="utf-8",
    )

    assert load_urls(url_file) == [
        "https://www.youtube.com/watch?v=abc12345678",
        "https://youtu.be/def12345678",
    ]


def test_parse_vtt_extracts_clean_caption_segments():
    raw_vtt = """WEBVTT
Kind: captions
Language: zh-Hant

00:00:01.000 --> 00:00:03.500 align:start position:0%
<v Speaker 1>我今日想講吓香港生活。</v>

00:00:04.000 --> 00:00:06.000
長者申請福利，有時會唔清楚程序。
"""

    segments = parse_vtt(raw_vtt)

    assert segments == [
        CaptionSegment(start=1.0, end=3.5, text="我今日想講吓香港生活。"),
        CaptionSegment(start=4.0, end=6.0, text="長者申請福利，有時會唔清楚程序。"),
    ]


def test_write_manifest_creates_jsonl_rows(tmp_path):
    audio_path = tmp_path / "audio" / "video.wav"
    caption_path = tmp_path / "captions" / "video.zh-Hant.vtt"
    audio_path.parent.mkdir()
    caption_path.parent.mkdir()
    audio_path.write_bytes(b"fake wav")
    caption_path.write_text("WEBVTT", encoding="utf-8")

    manifest_path = tmp_path / "manifest.jsonl"
    rows = write_manifest(
        manifest_path=manifest_path,
        video_id="video",
        source_url="https://youtu.be/video",
        title="香港生活訪問",
        audio_path=audio_path,
        caption_path=caption_path,
        segments=[CaptionSegment(start=0.0, end=2.0, text="你好，早晨。")],
    )

    assert rows == 1
    assert manifest_path.read_text(encoding="utf-8") == (
        '{"audio_filepath": "audio/video.wav", "caption_filepath": '
        '"captions/video.zh-Hant.vtt", "duration": 2.0, "end": 2.0, '
        '"source_url": "https://youtu.be/video", "start": 0.0, '
        '"text": "你好，早晨。", "title": "香港生活訪問", "video_id": "video"}\n'
    )


def test_write_manifest_skips_rows_that_already_exist(tmp_path):
    audio_path = tmp_path / "audio" / "video.wav"
    caption_path = tmp_path / "captions" / "video.zh-Hant.vtt"
    audio_path.parent.mkdir()
    caption_path.parent.mkdir()
    audio_path.write_bytes(b"fake wav")
    caption_path.write_text("WEBVTT", encoding="utf-8")
    manifest_path = tmp_path / "manifest.jsonl"
    segments = [CaptionSegment(start=0.0, end=2.0, text="你好，早晨。")]

    first_rows = write_manifest(
        manifest_path=manifest_path,
        video_id="video",
        source_url="https://youtu.be/video",
        title="香港生活訪問",
        audio_path=audio_path,
        caption_path=caption_path,
        segments=segments,
    )
    second_rows = write_manifest(
        manifest_path=manifest_path,
        video_id="video",
        source_url="https://youtu.be/video",
        title="香港生活訪問",
        audio_path=audio_path,
        caption_path=caption_path,
        segments=segments,
    )

    assert first_rows == 1
    assert second_rows == 0
    assert len(manifest_path.read_text(encoding="utf-8").splitlines()) == 1


def test_write_manifest_skips_tiny_caption_fragments_by_default(tmp_path):
    audio_path = tmp_path / "audio" / "video.wav"
    caption_path = tmp_path / "captions" / "video.yue.vtt"
    audio_path.parent.mkdir()
    caption_path.parent.mkdir()
    audio_path.write_bytes(b"fake wav")
    caption_path.write_text("WEBVTT", encoding="utf-8")
    manifest_path = tmp_path / "manifest.jsonl"

    rows = write_manifest(
        manifest_path=manifest_path,
        video_id="video",
        source_url="https://youtu.be/video",
        title="香港生活訪問",
        audio_path=audio_path,
        caption_path=caption_path,
        segments=[
            CaptionSegment(start=5.91, end=5.92, text="太短 fragment"),
            CaptionSegment(start=5.92, end=10.95, text="呢個係正常長度字幕"),
        ],
    )

    lines = manifest_path.read_text(encoding="utf-8").splitlines()
    assert rows == 1
    assert len(lines) == 1
    assert "太短 fragment" not in lines[0]
    assert "呢個係正常長度字幕" in lines[0]


def test_write_manifest_cleans_tiny_fragments_from_existing_manifest(tmp_path):
    audio_path = tmp_path / "audio" / "video.wav"
    caption_path = tmp_path / "captions" / "video.yue.vtt"
    audio_path.parent.mkdir()
    caption_path.parent.mkdir()
    audio_path.write_bytes(b"fake wav")
    caption_path.write_text("WEBVTT", encoding="utf-8")
    manifest_path = tmp_path / "manifest.jsonl"
    manifest_path.write_text(
        '{"audio_filepath": "audio/video.wav", "caption_filepath": "captions/video.yue.vtt", '
        '"duration": 0.01, "end": 5.92, "source_url": "https://youtu.be/video", '
        '"start": 5.91, "text": "太短 fragment", "title": "香港生活訪問", "video_id": "video"}\n'
        '{"audio_filepath": "audio/video.wav", "caption_filepath": "captions/video.yue.vtt", '
        '"duration": 5.03, "end": 10.95, "source_url": "https://youtu.be/video", '
        '"start": 5.92, "text": "呢個係正常長度字幕", "title": "香港生活訪問", "video_id": "video"}\n',
        encoding="utf-8",
    )

    rows = write_manifest(
        manifest_path=manifest_path,
        video_id="video",
        source_url="https://youtu.be/video",
        title="香港生活訪問",
        audio_path=audio_path,
        caption_path=caption_path,
        segments=[],
    )

    lines = manifest_path.read_text(encoding="utf-8").splitlines()
    assert rows == 0
    assert len(lines) == 1
    assert "太短 fragment" not in lines[0]
    assert "呢個係正常長度字幕" in lines[0]


def test_download_subtitles_keeps_successful_language_when_later_language_fails(tmp_path, monkeypatch):
    calls = []

    def fake_run_command(command):
        calls.append(command)
        lang = command[command.index("--sub-langs") + 1]
        if lang.startswith("yue"):
            (tmp_path / "zZYLGE4rBQ8.yue.vtt").write_text("WEBVTT", encoding="utf-8")
        if lang.startswith("zh-Hant"):
            raise subprocess.CalledProcessError(returncode=1, cmd=command)

    monkeypatch.setattr("comp1945_youtube_dataset.downloader.run_command", fake_run_command)

    caption_file = download_subtitles(
        url="https://www.youtube.com/watch?v=zZYLGE4rBQ8",
        caption_dir=tmp_path,
        video_id="zZYLGE4rBQ8",
        subtitle_langs=["yue", "zh-Hant", "en"],
        allow_auto_captions=True,
    )

    assert caption_file == tmp_path / "zZYLGE4rBQ8.yue.vtt"
    assert [command[command.index("--sub-langs") + 1] for command in calls] == ["yue.*"]


def test_resolve_command_falls_back_to_installed_python_module(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: None)

    assert resolve_command("yt-dlp")[:2] == [__import__("sys").executable, "-m"]
    assert resolve_command("yt-dlp")[2] == "yt_dlp"


def test_download_subtitles_uses_youtuber_uploaded_cc_by_default(tmp_path, monkeypatch):
    calls = []

    def fake_run_command(command):
        calls.append(command)
        (tmp_path / "zZYLGE4rBQ8.yue.vtt").write_text("WEBVTT", encoding="utf-8")

    monkeypatch.setattr("comp1945_youtube_dataset.downloader.run_command", fake_run_command)

    caption_file = download_subtitles(
        url="https://www.youtube.com/watch?v=zZYLGE4rBQ8",
        caption_dir=tmp_path,
        video_id="zZYLGE4rBQ8",
        subtitle_langs=["yue"],
    )

    assert caption_file == tmp_path / "zZYLGE4rBQ8.yue.vtt"
    assert "--write-subs" in calls[0]
    assert "--write-auto-subs" not in calls[0]


def test_download_subtitles_can_opt_into_auto_captions(tmp_path, monkeypatch):
    calls = []

    def fake_run_command(command):
        calls.append(command)
        (tmp_path / "zZYLGE4rBQ8.yue.vtt").write_text("WEBVTT", encoding="utf-8")

    monkeypatch.setattr("comp1945_youtube_dataset.downloader.run_command", fake_run_command)

    download_subtitles(
        url="https://www.youtube.com/watch?v=zZYLGE4rBQ8",
        caption_dir=tmp_path,
        video_id="zZYLGE4rBQ8",
        subtitle_langs=["yue"],
        allow_auto_captions=True,
    )

    assert "--write-auto-subs" in calls[0]


def test_is_collection_source_detects_channels_handles_and_playlists():
    assert is_collection_source("https://www.youtube.com/@RTHK")
    assert is_collection_source("https://www.youtube.com/channel/UCabc123")
    assert is_collection_source("https://www.youtube.com/playlist?list=PLabc123")
    assert not is_collection_source("https://www.youtube.com/watch?v=zZYLGE4rBQ8")
    assert not is_collection_source("https://youtu.be/zZYLGE4rBQ8")


def test_expand_sources_keeps_video_urls_and_expands_channel_urls(monkeypatch):
    captured_commands = []

    def fake_run(command, check, capture_output, text):
        captured_commands.append(command)

        class Completed:
            stdout = (
                "https://www.youtube.com/watch?v=first1234567\n"
                "https://youtu.be/second12345\n"
            )

        return Completed()

    monkeypatch.setattr("subprocess.run", fake_run)
    monkeypatch.setattr("comp1945_youtube_dataset.downloader.resolve_command", lambda name: [name])

    urls = expand_sources(
        [
            "https://www.youtube.com/watch?v=direct12345",
            "https://www.youtube.com/@HongKongChannel",
        ],
        max_videos=2,
    )

    assert urls == [
        "https://www.youtube.com/watch?v=direct12345",
        "https://www.youtube.com/watch?v=first1234567",
        "https://youtu.be/second12345",
    ]
    assert "--flat-playlist" in captured_commands[0]
    assert "--playlist-end" in captured_commands[0]
    assert "2" in captured_commands[0]


def test_expand_sources_deduplicates_urls_while_preserving_order(monkeypatch):
    def fake_run(command, check, capture_output, text):
        class Completed:
            stdout = (
                "https://www.youtube.com/watch?v=abc12345678\n"
                "https://www.youtube.com/watch?v=abc12345678\n"
            )

        return Completed()

    monkeypatch.setattr("subprocess.run", fake_run)
    monkeypatch.setattr("comp1945_youtube_dataset.downloader.resolve_command", lambda name: [name])

    urls = expand_sources(
        [
            "https://www.youtube.com/watch?v=abc12345678",
            "https://www.youtube.com/playlist?list=PLabc123",
        ]
    )

    assert urls == ["https://www.youtube.com/watch?v=abc12345678"]


def test_write_review_urls_creates_review_file(tmp_path):
    review_path = tmp_path / "review_urls.txt"

    write_review_urls(
        review_path,
        [
            "https://www.youtube.com/watch?v=abc12345678",
            "https://youtu.be/def12345678",
        ],
    )

    assert review_path.read_text(encoding="utf-8") == (
        "# Review these candidate videos before downloading.\n"
        "# Delete irrelevant lines, then rerun without --dry-run using this file.\n"
        "https://www.youtube.com/watch?v=abc12345678\n"
        "https://youtu.be/def12345678\n"
    )
