"""Load and validate the shared Aarohi avatar and voice identity manifest."""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import re
import struct
import warnings
import zlib
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Any

try:
    from PIL import Image as _PILImage
except ImportError:
    _PILImage = None

MAX_AVATAR_BYTES = 32 * 1024 * 1024
MAX_AVATAR_PIXELS = 40_000_000
MAX_DECODED_IMAGE_BYTES = 256 * 1024 * 1024
SUPPORTED_IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp"})
_EXTENSION_TO_PIL_FORMAT = {
    ".png": "PNG",
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".webp": "WEBP",
}
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_SHA256_PATTERN = re.compile(r"^[0-9a-fA-F]{64}$")


class IdentityProfileError(ValueError):
    """Raised when the shared identity manifest or avatar asset is invalid."""


def compute_file_sha256(path: Path) -> str:
    """Compute lowercase hexadecimal SHA-256 digest for a file."""
    try:
        with path.open("rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()
    except OSError as exc:
        raise IdentityProfileError("Unable to read avatar asset for checksum verification") from exc


def _validate_relative_asset_path(raw_value: object) -> Path | None:
    """Validate that avatar_asset is null or a safe workspace-relative image path."""
    if raw_value is None:
        return None
    if (
        not isinstance(raw_value, str)
        or not raw_value.strip()
        or len(raw_value) > 1024
        or "\x00" in raw_value
    ):
        raise IdentityProfileError("avatar_asset must be null or a relative path")
    if raw_value != raw_value.strip():
        raise IdentityProfileError("avatar_asset must be a safe relative path")

    windows_path = PureWindowsPath(raw_value)
    posix_path = Path(raw_value)
    if (
        posix_path.is_absolute()
        or windows_path.is_absolute()
        or windows_path.root
        or windows_path.drive
        or raw_value.startswith(("\\\\", "//", "/", "\\"))
    ):
        raise IdentityProfileError("avatar_asset must be a safe relative path")

    parts = re.split(r"[\\/]", raw_value)
    if any(part in ("..", ".", "") for part in parts):
        raise IdentityProfileError("avatar_asset must be a safe relative path")
    if any(":" in part for part in parts):
        raise IdentityProfileError("avatar_asset must be a safe relative path")

    candidate = Path(*parts)
    if candidate.suffix.lower() not in SUPPORTED_IMAGE_EXTENSIONS:
        raise IdentityProfileError("avatar_asset must reference a supported image (.png/.jpg/.webp)")
    return candidate


def _check_no_links(root_resolved: Path, relative: Path) -> None:
    """Reject symbolic links and Windows junctions along an avatar path."""
    current = root_resolved
    for part in relative.parts:
        current = current / part
        if current.is_symlink() or (hasattr(current, "is_junction") and current.is_junction()):
            raise IdentityProfileError("Avatar asset path must not traverse symbolic links")


def _enforce_pixel_budget(width: int, height: int, channels: int) -> None:
    """Ensure image dimensions and decoded pixel buffer fit within safe limits."""
    if width <= 0 or height <= 0 or channels <= 0:
        raise IdentityProfileError("Image has invalid dimensions")
    pixel_count = width * height
    if pixel_count > MAX_AVATAR_PIXELS:
        raise IdentityProfileError("Image exceeds maximum allowed pixel count")
    if pixel_count * channels > MAX_DECODED_IMAGE_BYTES:
        raise IdentityProfileError("Image exceeds maximum decoded pixel budget")


def _validate_png_container(data: bytes) -> None:
    """Verify strict PNG chunk CRCs and exact IEND termination with no trailing bytes."""
    if not data.startswith(_PNG_SIGNATURE) or len(data) < 33:
        raise IdentityProfileError("Invalid PNG image header")
    pos = len(_PNG_SIGNATURE)
    saw_iend = False
    while pos < len(data):
        if pos + 12 > len(data):
            raise IdentityProfileError("Truncated PNG chunk")
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        chunk_type = data[pos + 4 : pos + 8]
        payload_start = pos + 8
        payload_end = payload_start + length
        crc_end = payload_end + 4
        if crc_end > len(data):
            raise IdentityProfileError("Truncated PNG chunk payload")
        chunk_data = data[payload_start:payload_end]
        expected_crc = struct.unpack(">I", data[payload_end:crc_end])[0]
        if (zlib.crc32(chunk_type + chunk_data) & 0xFFFFFFFF) != expected_crc:
            raise IdentityProfileError("Corrupted PNG chunk checksum")
        if chunk_type == b"IEND":
            if length != 0:
                raise IdentityProfileError("Invalid PNG IEND chunk")
            saw_iend = True
            pos = crc_end
            break
        pos = crc_end
    if not saw_iend or pos != len(data):
        raise IdentityProfileError("Incomplete or trailing data in PNG image")


def _validate_with_pillow(data: bytes, expected_format: str) -> None:
    """Verify and fully decode image pixels using Pillow under strict resource limits."""
    if _PILImage is None:
        raise IdentityProfileError("Pillow is required for avatar image validation")

    with warnings.catch_warnings():
        warnings.simplefilter("error", _PILImage.DecompressionBombWarning)
        try:
            with _PILImage.open(io.BytesIO(data)) as image:
                if image.format != expected_format:
                    raise IdentityProfileError("Avatar image content does not match file extension")
                width, height = image.size
                _enforce_pixel_budget(width, height, max(len(image.getbands()), 1))
                image.verify()

            with _PILImage.open(io.BytesIO(data)) as image:
                if image.format != expected_format:
                    raise IdentityProfileError("Avatar image content does not match file extension")
                width, height = image.size
                _enforce_pixel_budget(width, height, max(len(image.getbands()), 1))
                image.load()
        except IdentityProfileError:
            raise
        except (
            OSError,
            SyntaxError,
            ValueError,
            EOFError,
            _PILImage.DecompressionBombError,
            _PILImage.DecompressionBombWarning,
        ) as exc:
            raise IdentityProfileError("Avatar image failed decoding integrity check") from exc


def _validate_image_bytes(data: bytes, suffix: str) -> None:
    """Fail-closed image decoding and integrity validation using Pillow."""
    if not data:
        raise IdentityProfileError("Avatar image file is empty")
    if len(data) > MAX_AVATAR_BYTES:
        raise IdentityProfileError("Avatar image file exceeds size limit")

    expected_format = _EXTENSION_TO_PIL_FORMAT.get(suffix.lower())
    if expected_format is None:
        raise IdentityProfileError("Unsupported avatar image format")

    _validate_with_pillow(data, expected_format)
    if expected_format == "PNG":
        _validate_png_container(data)


def _validate_image_file(path: Path) -> None:
    """Read and validate an image file safely inside resource limits."""
    try:
        with path.open("rb") as handle:
            data = handle.read(MAX_AVATAR_BYTES + 1)
    except OSError as exc:
        raise IdentityProfileError("Unable to read avatar image file") from exc
    _validate_image_bytes(data, path.suffix)


@dataclass(frozen=True, slots=True)
class IdentityProfile:
    identity_id: str
    display_name: str
    fictional: bool
    disclosure_required: bool
    disclosure_text: str
    avatar_asset: Path | None
    voice_profile_id: str
    voice_provider: str | None
    voice_model: str | None
    voice_id: str | None
    language: str
    voice_description: str
    visual_description: str
    agent_delivery: str
    presenter_delivery: str
    avatar_asset_sha256: str | None = None
    identity_status: str | None = None
    identity_approved_on: str | None = None

    def resolve_avatar_asset(
        self,
        *,
        root: Path,
        must_exist: bool = False,
        validate_image: bool = False,
        verify_checksum: bool = False,
    ) -> Path | None:
        """Resolve the portrait path safely inside root, with optional file/image checks."""
        if self.avatar_asset is None:
            if must_exist or validate_image:
                raise IdentityProfileError("Avatar asset is not configured")
            return None

        relative = _validate_relative_asset_path(self.avatar_asset.as_posix())
        assert relative is not None
        root_resolved = root.resolve()
        _check_no_links(root_resolved, relative)

        require_file = must_exist or validate_image or verify_checksum
        try:
            candidate = (root_resolved / relative).resolve(strict=require_file)
        except OSError as exc:
            raise IdentityProfileError("Avatar asset file does not exist") from exc

        try:
            candidate.relative_to(root_resolved)
        except ValueError as exc:
            raise IdentityProfileError("Avatar asset must remain inside the project root") from exc

        if require_file:
            if not candidate.is_file():
                raise IdentityProfileError("Avatar asset must be a regular file")
            if validate_image:
                _validate_image_file(candidate)
            if verify_checksum and self.avatar_asset_sha256 is not None:
                actual_sha256 = compute_file_sha256(candidate)
                if not hmac.compare_digest(actual_sha256, self.avatar_asset_sha256):
                    raise IdentityProfileError("Avatar asset SHA-256 checksum mismatch")
        return candidate

    def validate_avatar_asset(self, *, root: Path, require_checksum: bool = False) -> Path:
        """Verify the configured portrait exists inside root, is a valid image, and matches SHA-256."""
        if require_checksum and self.avatar_asset_sha256 is None:
            raise IdentityProfileError("Avatar asset SHA-256 checksum is missing from manifest")
        resolved = self.resolve_avatar_asset(
            root=root,
            must_exist=True,
            validate_image=True,
            verify_checksum=True,
        )
        assert resolved is not None
        return resolved


def load_identity_profile(
    path: Path,
    *,
    root: Path | None = None,
    validate_avatar: bool = False,
) -> IdentityProfile:
    """Load a JSON identity manifest; optionally validate the referenced local portrait asset."""
    try:
        raw: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise IdentityProfileError("Unable to read the Aarohi identity manifest") from exc
    if not isinstance(raw, dict):
        raise IdentityProfileError("Identity manifest must be a JSON object")

    required = (
        "identity_id",
        "display_name",
        "fictional",
        "disclosure_required",
        "disclosure_text",
        "voice_profile_id",
        "language",
        "voice_description",
        "visual_description",
        "agent_delivery",
        "presenter_delivery",
    )
    if any(key not in raw for key in required):
        raise IdentityProfileError("Identity manifest is missing required fields")
    text_fields = (
        "identity_id",
        "display_name",
        "disclosure_text",
        "voice_profile_id",
        "language",
        "voice_description",
        "visual_description",
        "agent_delivery",
        "presenter_delivery",
    )
    if any(not isinstance(raw[key], str) or not raw[key].strip() for key in text_fields):
        raise IdentityProfileError("Identity text fields must be non-empty strings")
    if raw["fictional"] is not True or raw["disclosure_required"] is not True:
        raise IdentityProfileError("Aarohi must remain fictional and disclosed as AI-generated")

    asset_path = _validate_relative_asset_path(raw.get("avatar_asset"))

    sha_value = raw.get("avatar_asset_sha256")
    normalized_sha: str | None = None
    if sha_value is not None:
        if not isinstance(sha_value, str) or not _SHA256_PATTERN.fullmatch(sha_value):
            raise IdentityProfileError(
                "avatar_asset_sha256 must be null or a 64-character hexadecimal SHA-256 digest"
            )
        if asset_path is None:
            raise IdentityProfileError("avatar_asset_sha256 requires avatar_asset to be configured")
        normalized_sha = sha_value.lower()

    identity_status = raw.get("identity_status")
    if identity_status is not None and (
        not isinstance(identity_status, str) or not identity_status.strip()
    ):
        raise IdentityProfileError("identity_status must be null or a non-empty string")

    identity_approved_on = raw.get("identity_approved_on")
    if identity_approved_on is not None and (
        not isinstance(identity_approved_on, str) or not identity_approved_on.strip()
    ):
        raise IdentityProfileError("identity_approved_on must be null or a non-empty string")

    voice_provider = raw.get("voice_provider")
    voice_model = raw.get("voice_model")
    voice_id = raw.get("voice_id")
    if voice_provider is not None and not isinstance(voice_provider, str):
        raise IdentityProfileError("voice_provider must be a string or null")
    if voice_model is not None and not isinstance(voice_model, str):
        raise IdentityProfileError("voice_model must be a string or null")
    if voice_id is not None and not isinstance(voice_id, str):
        raise IdentityProfileError("voice_id must be a string or null")

    profile = IdentityProfile(
        raw["identity_id"],
        raw["display_name"],
        True,
        True,
        raw["disclosure_text"],
        asset_path,
        raw["voice_profile_id"],
        voice_provider,
        voice_model,
        voice_id,
        raw["language"],
        raw["voice_description"],
        raw["visual_description"],
        raw["agent_delivery"],
        raw["presenter_delivery"],
        avatar_asset_sha256=normalized_sha,
        identity_status=identity_status,
        identity_approved_on=identity_approved_on,
    )
    if validate_avatar:
        if root is None:
            raise IdentityProfileError("Project root is required when validate_avatar=True")
        profile.validate_avatar_asset(root=root)
    return profile
