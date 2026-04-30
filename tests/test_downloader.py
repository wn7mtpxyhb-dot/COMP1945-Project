from pathlib import Path

from comp1945_youtube_dataset.downloader import (
    CaptionSegment,
    load_urls,
    parse_vtt,
    write_manifest,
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
