"""Tests for the shared Aarohi identity profile and canonical portrait validation."""
import hashlib
import io
import json
import struct
from pathlib import Path

import pytest
from PIL import Image

import aarohi.identity.profile as profile_module
from aarohi.identity.profile import (
    IdentityProfileError,
    compute_file_sha256,
    load_identity_profile,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
CANONICAL_PORTRAIT_REL = "assets/identity/aarohi/aarohi_mix_v2.png"
CANONICAL_PORTRAIT_SHA256 = "a95ee6f3afd855a9c97e0adfff28df270fb76d0976dd32a8ea6251357dcc8df1"


def manifest():
    return {
        "identity_id": "aarohi-shared-v1",
        "display_name": "Aarohi",
        "fictional": True,
        "disclosure_required": True,
        "disclosure_text": "I am a virtual AI assistant.",
        "avatar_asset": None,
        "voice_profile_id": "aarohi-female-hinglish-v1",
        "voice_provider": None,
        "voice_model": None,
        "voice_id": None,
        "language": "hi-IN",
        "voice_description": "Fictional female Hinglish voice.",
        "visual_description": "One consistent fictional avatar.",
        "agent_delivery": "Conversational.",
        "presenter_delivery": "Documentary narration.",
    }


def write_manifest(tmp_path, data):
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def make_genuine_image_bytes(
    image_format: str,
    *,
    width: int = 8,
    height: int = 8,
    mode: str = "RGB",
    **save_kwargs,
) -> bytes:
    """Create a genuine encoded image using Pillow for deterministic tests."""
    buf = io.BytesIO()
    color = (24, 54, 112, 255) if mode == "RGBA" else (24, 54, 112)
    Image.new(mode, (width, height), color).save(buf, format=image_format, **save_kwargs)
    return buf.getvalue()


def make_malformed_jpeg_no_scan_data(width: int = 2, height: int = 2) -> bytes:
    """Build a malformed JPEG containing SOF0 and an empty SOS header without scan data."""
    sof0 = struct.pack(">BHHB", 8, height, width, 1) + b"\x01\x11\x00"
    sof_seg = b"\xff\xc0" + struct.pack(">H", len(sof0) + 2) + sof0
    return b"\xff\xd8" + sof_seg + b"\xff\xda\x00\x04\x01\x00\xff\xd9"


def make_malformed_jpeg_empty_tables_with_arbitrary_scan() -> bytes:
    """Reproduce malformed JPEG: empty DQT/DHT tables, frame/scan headers, arbitrary scan."""
    return (
        b"\xff\xd8"
        b"\xff\xdb\x00\x02"
        b"\xff\xc4\x00\x02"
        b"\xff\xc0\x00\x0b\x08\x00\x02\x00\x02\x01\x01\x11\x00"
        b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00"
        b"\x12\x34\x56\x78"
        b"\xff\xd9"
    )


def make_malformed_webp_zero_vp8x() -> bytes:
    """Build a malformed WebP containing only a zero-length VP8X chunk."""
    return b"RIFF" + struct.pack("<I", 12) + b"WEBP" + b"VP8X" + struct.pack("<I", 0)


def make_malformed_webp_vp8x_without_bitstream() -> bytes:
    """Build a malformed WebP with a 10-byte VP8X chunk but no VP8/VP8L frame chunk."""
    vp8x_payload = b"\x00\x00\x00\x00\x07\x00\x00\x07\x00\x00"
    return (
        b"RIFF"
        + struct.pack("<I", 4 + 8 + len(vp8x_payload))
        + b"WEBP"
        + b"VP8X"
        + struct.pack("<I", len(vp8x_payload))
        + vp8x_payload
    )


def make_malformed_webp_vp8l_no_compressed_data() -> bytes:
    """Reproduce malformed WebP: 5-byte VP8L header with no compressed image data."""
    vp8l_header = b"\x2f" + struct.pack("<I", 7 | (7 << 14))
    return (
        b"RIFF"
        + struct.pack("<I", 4 + 8 + len(vp8l_header))
        + b"WEBP"
        + b"VP8L"
        + struct.pack("<I", len(vp8l_header))
        + vp8l_header
    )


def test_loads_one_shared_identity_for_both_surfaces(tmp_path):
    profile = load_identity_profile(write_manifest(tmp_path, manifest()))
    assert profile.identity_id == "aarohi-shared-v1"
    assert profile.voice_profile_id == "aarohi-female-hinglish-v1"
    assert profile.agent_delivery != profile.presenter_delivery
    assert profile.disclosure_required is True
    assert profile.avatar_asset is None


def test_rejects_real_person_or_missing_ai_disclosure(tmp_path):
    data = manifest()
    data["fictional"] = False
    with pytest.raises(IdentityProfileError, match="fictional"):
        load_identity_profile(write_manifest(tmp_path, data))


def test_rejects_avatar_path_traversal(tmp_path):
    data = manifest()
    data["avatar_asset"] = "../outside.png"
    with pytest.raises(IdentityProfileError, match="relative path"):
        load_identity_profile(write_manifest(tmp_path, data))


def test_resolves_avatar_only_inside_project_root(tmp_path):
    data = manifest()
    data["avatar_asset"] = "assets/identity/aarohi/portrait.png"
    profile = load_identity_profile(write_manifest(tmp_path, data))
    assert profile.resolve_avatar_asset(root=tmp_path) == (tmp_path / data["avatar_asset"]).resolve()


def test_rejects_missing_required_fields(tmp_path):
    with pytest.raises(IdentityProfileError, match="missing required"):
        load_identity_profile(write_manifest(tmp_path, {"identity_id": "broken"}))


def test_loads_and_validates_canonical_profile_and_portrait():
    manifest_path = REPO_ROOT / "assets" / "identity" / "aarohi" / "profile.json"
    profile = load_identity_profile(manifest_path, root=REPO_ROOT, validate_avatar=True)

    assert profile.identity_id == "aarohi-shared-v1"
    assert profile.fictional is True
    assert profile.disclosure_required is True
    assert "AI-generated" in profile.disclosure_text
    assert profile.identity_status == "locked"
    assert profile.identity_approved_on == "2026-11-26"
    assert profile.voice_provider == "google_gemini"
    assert profile.voice_model == "gemini-3.8-flash-tts"
    assert profile.voice_id == "Kore"
    assert "Production integration remains gated" in profile.voice_description
    assert profile.avatar_asset == Path(CANONICAL_PORTRAIT_REL)
    assert profile.avatar_asset_sha256 == CANONICAL_PORTRAIT_SHA256

    resolved = profile.validate_avatar_asset(root=REPO_ROOT, require_checksum=True)
    assert resolved == (REPO_ROOT / CANONICAL_PORTRAIT_REL).resolve()
    assert resolved.is_file()
    assert compute_file_sha256(resolved) == CANONICAL_PORTRAIT_SHA256


def test_rejects_non_string_voice_model(tmp_path):
    data = manifest()
    data["voice_model"] = 123

    with pytest.raises(IdentityProfileError, match="voice_model must be a string or null"):
        load_identity_profile(write_manifest(tmp_path, data), root=tmp_path)


@pytest.mark.parametrize(
    "bad_path",
    [
        "/outside.png",
        "\\outside.png",
        "//server/share/outside.png",
        "\\\\server\\share\\outside.png",
        "C:outside.png",
        "C:\\outside.png",
        "assets/identity/aarohi/portrait.png:stream",
        "assets/./portrait.png",
        "assets//portrait.png",
        ".",
        "assets/identity/aarohi/not_an_image.txt",
        " assets/identity/aarohi/portrait.png ",
    ],
)
def test_rejects_unsafe_or_non_image_avatar_paths(tmp_path, bad_path):
    data = manifest()
    data["avatar_asset"] = bad_path
    with pytest.raises(IdentityProfileError):
        load_identity_profile(write_manifest(tmp_path, data))


def test_rejects_missing_and_null_avatar_asset_when_validation_required(tmp_path):
    data = manifest()
    data["avatar_asset"] = "assets/identity/aarohi/missing.png"
    manifest_path = write_manifest(tmp_path, data)
    with pytest.raises(IdentityProfileError, match="does not exist"):
        load_identity_profile(manifest_path, root=tmp_path, validate_avatar=True)

    null_profile = load_identity_profile(write_manifest(tmp_path, manifest()))
    with pytest.raises(IdentityProfileError, match="not configured"):
        null_profile.validate_avatar_asset(root=tmp_path)


def test_rejects_directory_as_avatar_asset(tmp_path):
    target_dir = tmp_path / "assets" / "identity" / "aarohi" / "folder.png"
    target_dir.mkdir(parents=True)
    data = manifest()
    data["avatar_asset"] = "assets/identity/aarohi/folder.png"
    with pytest.raises(IdentityProfileError, match="regular file"):
        load_identity_profile(write_manifest(tmp_path, data), root=tmp_path, validate_avatar=True)


def test_validates_genuine_png_jpeg_and_webp_fixtures(tmp_path):
    asset_dir = tmp_path / "assets" / "identity" / "aarohi"
    asset_dir.mkdir(parents=True)

    fixtures = [
        ("valid_rgb.png", make_genuine_image_bytes("PNG", mode="RGB")),
        ("valid_rgba.png", make_genuine_image_bytes("PNG", mode="RGBA")),
        ("valid_baseline.jpg", make_genuine_image_bytes("JPEG", mode="RGB")),
        ("valid_progressive.jpeg", make_genuine_image_bytes("JPEG", mode="RGB", progressive=True)),
        ("valid_lossy.webp", make_genuine_image_bytes("WEBP", mode="RGB")),
        ("valid_alpha_vp8x.webp", make_genuine_image_bytes("WEBP", mode="RGBA", lossless=False)),
        ("valid_lossless.webp", make_genuine_image_bytes("WEBP", mode="RGBA", lossless=True)),
    ]

    for filename, content in fixtures:
        (asset_dir / filename).write_bytes(content)
        data = manifest()
        data["avatar_asset"] = f"assets/identity/aarohi/{filename}"
        data["avatar_asset_sha256"] = hashlib.sha256(content).hexdigest()
        profile = load_identity_profile(
            write_manifest(tmp_path, data),
            root=tmp_path,
            validate_avatar=True,
        )
        assert profile.validate_avatar_asset(root=tmp_path, require_checksum=True).is_file()


def test_rejects_invalid_and_corrupted_image_files(tmp_path):
    asset_dir = tmp_path / "assets" / "identity" / "aarohi"
    asset_dir.mkdir(parents=True)

    valid_png = make_genuine_image_bytes("PNG", mode="RGBA")
    valid_jpeg = make_genuine_image_bytes("JPEG", mode="RGB")
    valid_webp = make_genuine_image_bytes("WEBP", mode="RGB")

    corrupted_crc = bytearray(valid_png)
    corrupted_crc[-1] ^= 0xFF

    corrupted_jpeg_scan = valid_jpeg[:-4] + b"\xff\x10\xff\xd9"

    invalid_samples = [
        ("empty.png", b""),
        ("text.png", b"not a real png image"),
        ("truncated.png", valid_png[:24]),
        ("bad_crc.png", bytes(corrupted_crc)),
        ("trailing.png", valid_png + b"extra"),
        ("disguised_jpeg.png", valid_jpeg),
        ("disguised_webp.jpg", valid_webp),
        ("bad_jpeg.jpg", b"\xff\xd8not-jpeg"),
        ("truncated_jpeg.jpg", valid_jpeg[:-4]),
        ("corrupted_jpeg_scan.jpg", corrupted_jpeg_scan),
        ("jpeg_no_scan.jpg", make_malformed_jpeg_no_scan_data()),
        ("jpeg_empty_tables.jpg", make_malformed_jpeg_empty_tables_with_arbitrary_scan()),
        ("webp_zero_vp8x.webp", make_malformed_webp_zero_vp8x()),
        ("webp_vp8x_only.webp", make_malformed_webp_vp8x_without_bitstream()),
        ("webp_vp8l_no_data.webp", make_malformed_webp_vp8l_no_compressed_data()),
    ]

    for filename, content in invalid_samples:
        (asset_dir / filename).write_bytes(content)
        data = manifest()
        data["avatar_asset"] = f"assets/identity/aarohi/{filename}"
        with pytest.raises(IdentityProfileError):
            load_identity_profile(
                write_manifest(tmp_path, data),
                root=tmp_path,
                validate_avatar=True,
            )


def test_fails_closed_for_valid_and_reproduced_malformed_images_without_pillow(
    tmp_path, monkeypatch
):
    """Fail closed when Pillow is unavailable; reject valid and reproduced malformed images."""
    monkeypatch.setattr(profile_module, "_PILImage", None)

    asset_dir = tmp_path / "assets" / "identity" / "aarohi"
    asset_dir.mkdir(parents=True)

    cases = [
        ("valid.png", make_genuine_image_bytes("PNG", mode="RGB")),
        ("jpeg_empty_tables.jpg", make_malformed_jpeg_empty_tables_with_arbitrary_scan()),
        ("webp_vp8l_no_data.webp", make_malformed_webp_vp8l_no_compressed_data()),
    ]

    for filename, content in cases:
        (asset_dir / filename).write_bytes(content)
        data = manifest()
        data["avatar_asset"] = f"assets/identity/aarohi/{filename}"
        with pytest.raises(IdentityProfileError, match="Pillow is required"):
            load_identity_profile(
                write_manifest(tmp_path, data),
                root=tmp_path,
                validate_avatar=True,
            )


def test_enforces_file_size_and_decoded_pixel_limits(tmp_path, monkeypatch):
    asset_dir = tmp_path / "assets" / "identity" / "aarohi"
    asset_dir.mkdir(parents=True)

    png_bytes = make_genuine_image_bytes("PNG", width=16, height=16, mode="RGB")
    (asset_dir / "oversized_file.png").write_bytes(png_bytes)
    data = manifest()
    data["avatar_asset"] = "assets/identity/aarohi/oversized_file.png"

    monkeypatch.setattr(profile_module, "MAX_AVATAR_BYTES", len(png_bytes) - 1)
    with pytest.raises(IdentityProfileError, match="size limit"):
        load_identity_profile(write_manifest(tmp_path, data), root=tmp_path, validate_avatar=True)
    monkeypatch.undo()

    monkeypatch.setattr(profile_module, "MAX_AVATAR_PIXELS", 100)
    with pytest.raises(IdentityProfileError, match="pixel count"):
        load_identity_profile(write_manifest(tmp_path, data), root=tmp_path, validate_avatar=True)
    monkeypatch.undo()

    monkeypatch.setattr(profile_module, "MAX_DECODED_IMAGE_BYTES", 500)
    with pytest.raises(IdentityProfileError, match="pixel budget"):
        load_identity_profile(write_manifest(tmp_path, data), root=tmp_path, validate_avatar=True)


def test_rejects_checksum_mismatch_and_invalid_checksum_metadata(tmp_path):
    asset_dir = tmp_path / "assets" / "identity" / "aarohi"
    asset_dir.mkdir(parents=True)
    png_bytes = make_genuine_image_bytes("PNG", mode="RGB")
    (asset_dir / "valid.png").write_bytes(png_bytes)

    mismatch_data = manifest()
    mismatch_data["avatar_asset"] = "assets/identity/aarohi/valid.png"
    mismatch_data["avatar_asset_sha256"] = "0" * 64
    with pytest.raises(IdentityProfileError, match="checksum mismatch"):
        load_identity_profile(
            write_manifest(tmp_path, mismatch_data),
            root=tmp_path,
            validate_avatar=True,
        )

    for bad_sha in ("abc123", "z" * 64, f" {'0' * 64}", 123):
        bad_meta = manifest()
        bad_meta["avatar_asset"] = "assets/identity/aarohi/valid.png"
        bad_meta["avatar_asset_sha256"] = bad_sha
        with pytest.raises(IdentityProfileError, match="SHA-256"):
            load_identity_profile(write_manifest(tmp_path, bad_meta))

    orphan_sha = manifest()
    orphan_sha["avatar_asset_sha256"] = "0" * 64
    with pytest.raises(IdentityProfileError, match="requires avatar_asset"):
        load_identity_profile(write_manifest(tmp_path, orphan_sha))


def test_rejects_symlink_and_resolved_root_escape(tmp_path, monkeypatch):
    asset_dir = tmp_path / "assets" / "identity" / "aarohi"
    asset_dir.mkdir(parents=True)
    target = asset_dir / "valid.png"
    target.write_bytes(make_genuine_image_bytes("PNG", mode="RGB"))

    data = manifest()
    data["avatar_asset"] = "assets/identity/aarohi/valid.png"
    profile = load_identity_profile(write_manifest(tmp_path, data))

    real_is_symlink = Path.is_symlink

    def fake_is_symlink(path_obj: Path) -> bool:
        if path_obj.name == "valid.png":
            return True
        return real_is_symlink(path_obj)

    monkeypatch.setattr(Path, "is_symlink", fake_is_symlink)
    with pytest.raises(IdentityProfileError, match="symbolic links"):
        profile.resolve_avatar_asset(root=tmp_path)

    monkeypatch.undo()
    outside = tmp_path.parent / "escaped.png"
    real_resolve = Path.resolve

    def fake_resolve(path_obj: Path, strict: bool = False) -> Path:
        if path_obj.name == "valid.png":
            return outside
        return real_resolve(path_obj, strict=strict)

    monkeypatch.setattr(Path, "resolve", fake_resolve)
    with pytest.raises(IdentityProfileError, match="inside the project root"):
        profile.resolve_avatar_asset(root=tmp_path)
