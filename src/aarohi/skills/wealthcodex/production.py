"""Create a local video from an approved WealthCodeX editorial run."""
from __future__ import annotations

import json
import subprocess
import tempfile
import wave
from itertools import pairwise
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from aarohi.identity import load_identity_profile
from aarohi.skills.wealthcodex.models import (
    AssertionReviewStatus,
    CheckSeverity,
    HinglishScript,
    ScriptStatus,
)
from aarohi.skills.wealthcodex.providers import GoogleNewsRSSResearchProvider
from aarohi.skills.wealthcodex.script_generator import OllamaScriptGenerationProvider
from aarohi.skills.wealthcodex.service import WealthCodeXService


def _font(size: int, bold: bool = False):
    name = "segoeuib.ttf" if bold else "segoeui.ttf"
    return ImageFont.truetype(str(Path("C:/Windows/Fonts") / name), size)


def _lines(draw, text, font, width):
    lines = []
    for word in text.split():
        if lines and draw.textlength(f"{lines[-1]} {word}", font=font) <= width:
            lines[-1] += f" {word}"
        else:
            lines.append(word)
    return lines


def _scene(path: Path, text: str, index: int, portrait: Path, *, preview_label: str = "") -> None:
    """Draw a readable original graphic using the approved portrait as a reference."""
    image = Image.new("RGB", (720, 1280), (9, 18, 34))
    draw = ImageDraw.Draw(image)
    for x in range(0, 720, 60):
        draw.line((x, 0, x, 1280), fill=(19, 33, 52))
    for y in range(0, 1280, 60):
        draw.line((0, y, 720, y), fill=(19, 33, 52))
    draw.rounded_rectangle((42, 64, 678, 124), radius=16, fill=(23, 39, 59))
    draw.text((60, 73), "WEALTHCODEX", font=_font(27, True), fill=(55, 222, 195))
    draw.text((595, 76), f"{index + 1}/5", font=_font(24), fill=(165, 188, 209))
    labels = ("HOOK", "CONTEXT", "INSIGHT", "TAKEAWAY", "FOLLOW")
    draw.text((44, 162), labels[index], font=_font(30, True), fill=(255, 191, 92))
    if index in (0, 4):
        with Image.open(portrait) as original:
            face = ImageOps.fit(original.convert("RGB"), (250, 250), centering=(0.5, 0.35))
        mask = Image.new("L", face.size)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, 249, 249), radius=24, fill=255)
        image.paste(face, (46, 230), mask)
        draw.text((320, 270), "AAROHI", font=_font(36, True), fill=(55, 222, 195))
        draw.text((320, 325), "AI presenter", font=_font(27), fill=(220, 231, 240))
    else:
        # Decorative geometry carries no numerical or factual meaning.
        for offset in range(0, 100, 20):
            if index == 2:
                draw.ellipse((180 + offset, 220 + offset // 2, 540 - offset, 490 - offset // 2),
                             outline=(55, 222, 195), width=3)
            else:
                draw.rounded_rectangle((100 + offset, 220 + offset // 2, 620 - offset, 490 - offset // 2),
                                       radius=24, outline=(55, 222, 195), width=3)
    draw.rounded_rectangle((42, 525, 678, 1130), radius=24, fill=(20, 35, 55))
    for size in range(42, 19, -2):
        face_font = _font(size, True)
        lines = _lines(draw, text, face_font, 572)
        if len(lines) * (size + 13) <= 545 and all(
            draw.textlength(line, font=face_font) <= 572 for line in lines
        ):
            break
    else:
        raise ValueError("Script section is too long for a readable video scene")
    for row, line in enumerate(lines):
        draw.text((72, 560 + row * (size + 13)), line, font=face_font, fill=(240, 246, 252))
    footer = preview_label or "Virtual presenter  |  AI-generated"
    draw.text((45, 1180), footer, font=_font(23), fill=(165, 188, 209))
    draw.rectangle((45, 1230, 675, 1237), fill=(42, 62, 85))
    draw.rectangle((45, 1230, 45 + 126 * (index + 1), 1237), fill=(55, 222, 195))
    image.save(path)


def _ffmpeg(args: list[str]) -> None:
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", *args], check=True,
                       capture_output=True, text=True)
    except FileNotFoundError:
        raise RuntimeError("FFmpeg is not available on PATH") from None
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"FFmpeg rendering failed: {exc.stderr[-1000:]}") from None


def _write_captions(script: HinglishScript, duration: float, output: Path) -> None:
    """Write section captions with timings estimated from relative word counts."""
    sections = (script.hook, script.setup, script.core_insight, script.takeaway, script.call_to_action)
    weights = [len(section.split()) for section in sections]
    def stamp(seconds: float) -> str:
        ms = round(seconds * 1000)
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    entries = []
    for i, section in enumerate(sections):
        start = duration * sum(weights[:i]) / sum(weights)
        end = duration * sum(weights[:i + 1]) / sum(weights)
        entries.append(f"{i + 1}\n{stamp(start)} --> {stamp(end)}\n{section}\n")
    output.write_text("\n".join(entries), encoding="utf-8")


def render_video(script: HinglishScript, narration: Path | None, portrait: Path, output: Path,
                 *, preview_label: str = "") -> float:
    """Render five scenes with narration and section timed captions into a new MP4."""
    if narration is None:
        if not preview_label:
            raise ValueError("Silent renders must be labelled as previews")
        duration = min(60.0, max(45.0, script.estimated_duration_sec))
    else:
        with wave.open(str(narration), "rb") as audio:
            duration = audio.getnframes() / audio.getframerate()
    if not 45 <= duration <= 60:
        raise ValueError(f"Narration is {duration:.1f}s; expected 45–60s")
    sections = (script.hook, script.setup, script.core_insight, script.takeaway, script.call_to_action)
    if any(not section.strip() for section in sections):
        raise ValueError("All five script sections are required")
    weights = [len(section.split()) for section in sections]
    total_frames = round(duration * 24)
    boundaries = [round(total_frames * sum(weights[:i]) / sum(weights)) for i in range(6)]
    if any(b <= a for a, b in pairwise(boundaries)):
        raise ValueError("A script section is too short for video timing")
    with tempfile.TemporaryDirectory(prefix="aarohi-render-") as tmp:
        folder = Path(tmp)
        clips = []
        for index, section in enumerate(sections):
            image = folder / f"scene-{index}.png"
            _scene(image, section, index, portrait, preview_label=preview_label)
            clip = folder / f"scene-{index}.mp4"
            frames = boundaries[index + 1] - boundaries[index]
            vf = ("zoompan=z='min(max(zoom,pzoom)+0.00012,1.025)':x='iw/2-iw/zoom/2':"
                  "y='ih/2-ih/zoom/2':d=1:s=720x1280:fps=24,format=yuv420p")
            _ffmpeg(["-loop", "1", "-framerate", "24", "-i", str(image), "-vf", vf,
                     "-frames:v", str(frames), "-c:v", "libx264", "-preset", "veryfast",
                     "-crf", "21", "-threads", "4", str(clip)])
            clips.append(clip)
        listing = folder / "concat.txt"
        listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in clips), encoding="utf-8")
        inputs = ["-f", "concat", "-safe", "0", "-i", str(listing)]
        audio_args = (["-i", str(narration), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac",
                       "-b:a", "160k", "-shortest"] if narration else ["-map", "0:v:0", "-an"])
        _ffmpeg([*inputs, *audio_args, "-c:v", "copy", "-movflags", "+faststart", str(output)])
    return duration


def produce_daily_video(*, service: WealthCodeXService, category, output: Path,
                        profile_path: Path, project_root: Path, ollama_model: str = "qwen3:4b",
                        ollama_url: str = "http://127.0.0.1:11434") -> dict:
    """Run live editorial work and render a labelled silent preview locally."""
    if output.exists():
        raise ValueError("Output directory already exists; choose a new directory")
    research = GoogleNewsRSSResearchProvider()
    generator = OllamaScriptGenerationProvider(model=ollama_model, base_url=ollama_url)
    attempts = []
    seen_scripts = set()
    for _ in range(5):
        editorial = service.run_daily_pipeline(
            category=category, provider=research, script_provider=generator, dry_run=True,
        )
        script_id = editorial.get("script", {}).get("id")
        if editorial.get("production_eligible") and not editorial.get("is_mock"):
            break
        attempts.append({"script_id": script_id, "reasons": editorial.get("quarantine_reasons", []),
                         "error": editorial.get("error")})
        if not script_id or script_id in seen_scripts:
            break
        seen_scripts.add(script_id)
    if not editorial.get("production_eligible") or editorial.get("is_mock"):
        return {"status": "blocked", "reason": "Editorial quality gate did not approve live content",
                "attempts": attempts, "media_rendered": False}
    topic = editorial.get("selected_topic", {})
    script_data = editorial.get("script", {})
    script = service.get_script_by_topic(topic.get("id", ""))
    if (not script or script.id != script_data.get("id") or script.is_mock
            or script.status != ScriptStatus.APPROVED):
        raise ValueError("Approved script could not be resolved")
    checks = service.get_quality_checks_for_script(script.id)
    critical = [c for c in checks if c.severity == CheckSeverity.CRITICAL]
    if (not critical or any(not c.passed for c in critical)
            or not script.assertions or any(a.review_status != AssertionReviewStatus.APPROVED
                                            for a in script.assertions)):
        raise ValueError("Persisted script quality checks or assertions are incomplete")
    sections = (script.hook, script.setup, script.core_insight, script.takeaway, script.call_to_action)
    if " ".join(script.full_text.split()) != " ".join(" ".join(sections).split()):
        raise ValueError("Narration text does not match the approved script sections")
    profile = load_identity_profile(profile_path)
    portrait = profile.validate_avatar_asset(root=project_root, require_checksum=True)
    output.mkdir(parents=True, exist_ok=False)
    duration = render_video(script, None, portrait, output / "video.mp4",
                            preview_label="SILENT PREVIEW • AI presenter")
    _write_captions(script, duration, output / "captions.srt")
    sources = service.get_sources_for_topic(script.topic_id)
    manifest = {"script_id": script.id, "topic_id": script.topic_id, "duration_seconds": duration,
                "sources": [s.to_dict() for s in sources], "voice_status": "pending",
                "published": False, "review_required": ["visual and audio review", "platform policy"]}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"status": "rendered", "output": str(output / "video.mp4"), "manifest": str(output / "manifest.json"),
            "voice": "pending",
            "media_rendered": True, "published": False}
