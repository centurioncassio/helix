"""Demo video with narration: screen take + synthetic narration + burned-in subtitles.

Run docs/video/take_guia.py first, then (ffmpeg with libass on PATH):
    uv run --with google-genai --with python-dotenv python docs/video/montar_video.py --tts gemini
    uv run --with edge-tts python docs/video/montar_video.py --tts edge
Writes take_dir/video_guia.mp4 (default take_dir: dist/video).
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
import wave
from pathlib import Path

HERE = Path(__file__).parent
EDGE_VOICE = "pt-BR-AntonioNeural"
EDGE_VOICE_RATE = "+8%"
GEMINI_MODEL = "gemini-3.8-flash-tts"
GEMINI_VOICE = "Charon"
GEMINI_STYLE = (
    "Narrador brasileiro de vídeo de tecnologia, tom confiante e caloroso, "
    "ritmo calmo, pronúncia clara."
)
LEAD_S = 0.3  # each line starts just after its segment cut


def run(*args: str) -> str:
    return subprocess.run(  # noqa: S603 - fixed local ffprobe/ffmpeg commands, no shell
        args, check=True, capture_output=True, text=True
    ).stdout


def duration(path: Path) -> float:
    out = run(
        "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)
    )
    return float(out)


def srt_time(seconds: float) -> str:
    ms = round(seconds * 1000)
    return f"{ms // 3_600_000:02}:{ms // 60_000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def _write_wav(path: Path, raw: bytes, mime_type: str) -> None:
    if raw[:4] == b"RIFF":
        path.write_bytes(raw)
        return
    rate = 24000
    for part in mime_type.split(";"):
        part = part.strip()
        if part.startswith("rate="):
            rate = int(part.split("=", 1)[1])
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(raw)


def _synthesize_edge(text: str, out_path: Path, voice: str) -> None:
    run(
        sys.executable,
        "-m",
        "edge_tts",
        "--voice",
        voice,
        f"--rate={EDGE_VOICE_RATE}",
        "--text",
        text,
        "--write-media",
        str(out_path.resolve()),
    )


def _synthesize_gemini(text: str, out_path: Path, voice: str) -> tuple[int, int]:
    from dotenv import load_dotenv
    from google import genai
    from google.genai import errors, types

    load_dotenv()
    client = genai.Client(http_options={"api_version": "v1beta"})
    response = None
    for attempt in range(4):
        try:
            response = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=[
                    types.Content(
                        role="user",
                        parts=[
                            types.Part(
                                text=text,
                                speech_metadata=types.SpeechMetadata(style=GEMINI_STYLE),
                            )
                        ],
                    )
                ],
                config=types.GenerateContentConfig(
                    response_modalities=["AUDIO"],
                    speech_config=types.SpeechConfig(
                        language_code="pt-BR",
                        voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)
                        ),
                    ),
                ),
            )
            break
        except errors.ClientError as exc:
            if exc.code != 429 or attempt == 3:
                raise
            match = re.search(r"retry in (\d+(?:\.\d+)?)s", str(exc))
            wait_s = (float(match.group(1)) if match else 60.0) + 2.0
            print(f"rate limit (429) on {out_path.stem}; waiting {wait_s:.0f}s...", flush=True)
            time.sleep(wait_s)

    audio_bytes = b""
    mime_type = ""
    if response and response.candidates and response.candidates[0].content:
        for part in response.candidates[0].content.parts or []:
            if part.inline_data and part.inline_data.data:
                audio_bytes = part.inline_data.data
                mime_type = part.inline_data.mime_type or ""
                break
    if not audio_bytes:
        raise RuntimeError(f"Gemini TTS returned no audio for {out_path.name}")

    _write_wav(out_path, audio_bytes, mime_type)
    usage = response.usage_metadata if response else None
    return (
        int(getattr(usage, "prompt_token_count", 0) or 0),
        int(getattr(usage, "candidates_token_count", 0) or 0),
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Assemble demo video with narration and subtitles."
    )
    parser.add_argument(
        "take_dir",
        nargs="?",
        default="dist/video",
        help="Directory with the screen take .webm and take_offset.txt (default: dist/video).",
    )
    parser.add_argument(
        "--tts",
        choices=("gemini", "edge"),
        default="gemini",
        help="TTS engine to synthesize narration (default: gemini).",
    )
    parser.add_argument(
        "--voice",
        default=None,
        help="Voice name override (default: Charon for gemini, pt-BR-AntonioNeural for edge).",
    )
    parser.add_argument(
        "--reuse-audio",
        action="store_true",
        help="Reuse existing segment audio files in take_dir/voz without calling the TTS engine.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    take_dir = Path(args.take_dir)
    voice = args.voice or (GEMINI_VOICE if args.tts == "gemini" else EDGE_VOICE)
    segments = json.loads((HERE / "narracao.json").read_text(encoding="utf-8"))["segments"]
    voice_dir = take_dir / "voz"
    voice_dir.mkdir(parents=True, exist_ok=True)

    starts: list[tuple[Path, float, float]] = []
    lines: list[tuple[float, float, str]] = []
    previous_end = 0.0
    total_in_tokens = 0
    total_out_tokens = 0
    for seg in segments:
        ext = "wav" if args.tts == "gemini" else "mp3"
        audio = voice_dir / f"{seg['id']}.{ext}"
        if not (args.reuse_audio and audio.exists()):
            if args.tts == "gemini":
                in_tok, out_tok = _synthesize_gemini(seg["text"], audio, voice)
                total_in_tokens += in_tok
                total_out_tokens += out_tok
            else:
                _synthesize_edge(seg["text"], audio, voice)
        start = previous_end + LEAD_S
        window = float(seg["end"]) - start
        spoken = duration(audio)
        tempo = 1.0
        if spoken > window:
            tempo = min(2.0, spoken / max(window - 0.05, 0.5))
            effective = spoken / tempo
            status = f"FIT via atempo={tempo:.2f}x -> {effective:.2f}s"
        else:
            effective = spoken
            status = "OK"
        print(f"{seg['id']:12s} spoken={spoken:5.2f}s  window={window:5.2f}s  [{status}]")
        starts.append((audio, start, tempo))
        lines.append((start, min(start + effective, seg["end"]), seg["text"]))
        previous_end = float(seg["end"])
    total = previous_end
    if args.tts == "gemini" and (total_in_tokens or total_out_tokens):
        print(f"Gemini TTS tokens: prompt={total_in_tokens}, output={total_out_tokens}")

    srt = take_dir / "legendas.srt"
    srt.write_text(
        "\n".join(
            f"{i}\n{srt_time(a)} --> {srt_time(b)}\n{t}\n" for i, (a, b, t) in enumerate(lines, 1)
        ),
        encoding="utf-8",
    )

    take = max(take_dir.glob("*.webm"), key=lambda p: p.stat().st_mtime)
    offset = float((take_dir / "take_offset.txt").read_text(encoding="utf-8"))
    inputs = [arg for audio, _, _ in starts for arg in ("-i", str(audio.resolve()))]
    delays = "".join(
        f"[{i + 1}:a]{f'atempo={t:.4f},' if t > 1.0 else ''}adelay={round(s * 1000)}:all=1[a{i}];"
        for i, (_, s, t) in enumerate(starts)
    )
    mix = "".join(f"[a{i}]" for i in range(len(starts)))
    style = (
        "FontName=Segoe UI,FontSize=13,PrimaryColour=&H00FFFFFF,BackColour=&H99000000,"
        "BorderStyle=4,Outline=0,Shadow=0,MarginV=14"
    )
    graph = (
        f"{delays}{mix}amix=inputs={len(starts)}:normalize=0[voice];"
        f"[0:v]subtitles=legendas.srt:force_style='{style}'[v]"
    )
    out = take_dir / "video_guia.mp4"
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    subprocess.run(  # noqa: S603 - fixed local ffmpeg invocation with known paths
        [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-ss",
            f"{offset:.3f}",
            "-t",
            f"{total:.3f}",
            "-i",
            take.name,
            *inputs,
            "-filter_complex",
            graph,
            "-map",
            "[v]",
            "-map",
            "[voice]",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "20",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-movflags",
            "+faststart",
            "-t",
            f"{total:.3f}",
            out.name,
        ],
        check=True,
        cwd=take_dir,
    )
    print(f"Draft saved to {out.resolve()} ({duration(out):.1f}s)")


if __name__ == "__main__":
    main()
