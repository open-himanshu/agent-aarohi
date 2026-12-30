"""Shared fictional identity used by the Aarohi agent and WealthCodeX presenter."""

from aarohi.identity.profile import (
    IdentityProfile,
    IdentityProfileError,
    compute_file_sha256,
    load_identity_profile,
)

__all__ = [
    "IdentityProfile",
    "IdentityProfileError",
    "compute_file_sha256",
    "load_identity_profile",
]
