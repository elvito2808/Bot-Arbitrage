"""Match a local export to an independently obtained primitive account key."""

from hmac import compare_digest

from hiero_sdk_python.crypto.private_key import PrivateKey
from hiero_sdk_python.crypto.public_key import PublicKey


def match_account_key(export: str, account_key: PublicKey) -> tuple[str, PrivateKey]:
    """Accept raw or DER hex and require a unique match to the ledger public key."""
    if not isinstance(account_key, PublicKey):
        raise ValueError("expected a primitive account public key")
    try:
        raw = bytes.fromhex(export.strip().removeprefix("0x"))
    except (AttributeError, ValueError):
        raise ValueError("invalid local key export") from None
    parsers = (PrivateKey.from_bytes_ed25519, PrivateKey.from_bytes_ecdsa)
    if len(raw) != 32:
        parsers = (lambda data: PrivateKey.from_string_der(data.hex()),)
    matches = []
    for parser in parsers:
        try:
            candidate = parser(raw)
            public = candidate.public_key()
            if compare_digest(public.to_bytes_der(), account_key.to_bytes_der()):
                kind = "ED25519" if len(public.to_bytes_raw()) == 32 else "ECDSA"
                matches.append((kind, candidate))
        except (ValueError, TypeError):
            continue
    if len(matches) != 1:
        raise ValueError("local key does not uniquely match the account public key")
    return matches[0]
