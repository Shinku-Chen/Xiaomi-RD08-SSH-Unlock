#!/usr/bin/env python3
"""Decrypt and re-encrypt Xiaomi MiWiFi configuration backup archives.

Tested with Xiaomi BE6500 Pro (RD08, firmware 1.1.123) backups.
The archive contains cfg_backup.des (module list) and cfg_backup.mbu
(encrypted JSON). Decryption needs the first five characters of the router
serial number and the LAN MAC address.

Format reference: karuboniru/miwifi-backup (independent implementation).
"""

from __future__ import annotations

import argparse
import getpass
import io
import json
import os
import re
import secrets
import sys
import tarfile
import time
from pathlib import Path

DESCRIPTION_NAME = "cfg_backup.des"
CONFIG_NAME = "cfg_backup.mbu"
ARCHIVE_NAMES = {DESCRIPTION_NAME, CONFIG_NAME}
DEFAULT_KEYS = "ra,ra_dns,dns_service,dhcpv6,ra_flags"


class BackupError(ValueError):
    pass


def gf_mul(left: int, right: int) -> int:
    result = 0
    while right:
        if right & 1:
            result ^= left
        carry = left & 0x80
        left = (left << 1) & 0xFF
        if carry:
            left ^= 0x1B
        right >>= 1
    return result


def gf_pow(base: int, exponent: int) -> int:
    result = 1
    while exponent:
        if exponent & 1:
            result = gf_mul(result, base)
        base = gf_mul(base, base)
        exponent >>= 1
    return result


def make_sbox() -> tuple[bytes, bytes]:
    sbox = bytearray(256)
    inverse = bytearray(256)
    for value in range(256):
        inv = 0 if value == 0 else gf_pow(value, 254)
        mapped = inv ^ 0x63
        rotated = inv
        for _ in range(4):
            rotated = ((rotated << 1) | (rotated >> 7)) & 0xFF
            mapped ^= rotated
        sbox[value] = mapped
        inverse[mapped] = value
    return bytes(sbox), bytes(inverse)


SBOX, INV_SBOX = make_sbox()
SHIFT_ROWS = tuple(
    row + 4 * ((column + row) % 4)
    for column in range(4)
    for row in range(4)
)
INV_SHIFT_ROWS = tuple(SHIFT_ROWS.index(index) for index in range(16))
DOUBLE = bytes(gf_mul(value, 2) for value in range(256))


def xor16(left: bytes, right: bytes) -> bytes:
    return bytes(a ^ b for a, b in zip(left, right))


def expand_keys(key: bytes) -> list[bytes]:
    current = key
    schedule = [key]
    # The firmware's Lua bit operations zero the eighth round constant and
    # the high byte of the RotWord input. Keep those quirks for compatibility.
    for rcon in (1, 2, 4, 8, 16, 32, 64, 0, 27, 54):
        pre = bytes(
            (
                SBOX[current[13]],
                SBOX[current[14]],
                SBOX[current[15]],
                SBOX[0],
            )
        )
        word = bytearray(pre)
        word[0] ^= rcon
        expanded = bytearray()
        for offset in range(0, 16, 4):
            word = bytearray(word[i] ^ current[offset + i] for i in range(4))
            expanded.extend(word)
        current = bytes(expanded)
        schedule.append(current)
    return schedule


def mix_columns(block: bytes, inverse: bool) -> bytes:
    result = bytearray()
    for offset in range(0, 16, 4):
        a, b, c, d = block[offset:offset + 4]
        if inverse:
            u = DOUBLE[DOUBLE[a ^ c]]
            v = DOUBLE[DOUBLE[b ^ d]]
            a, b, c, d = a ^ u, b ^ v, c ^ u, d ^ v
        parity = a ^ b ^ c ^ d
        result.extend(
            (
                a ^ parity ^ DOUBLE[a ^ b],
                b ^ parity ^ DOUBLE[b ^ c],
                c ^ parity ^ DOUBLE[c ^ d],
                d ^ parity ^ DOUBLE[d ^ a],
            )
        )
    return bytes(result)


def encrypt_block(block: bytes, keys: list[bytes]) -> bytes:
    state = xor16(block, keys[0])
    for round_number in range(1, 11):
        state = bytes(SBOX[value] for value in state)
        state = bytes(state[index] for index in SHIFT_ROWS)
        if round_number != 10:
            state = mix_columns(state, inverse=False)
        state = xor16(state, keys[round_number])
    return state


def decrypt_block(block: bytes, keys: list[bytes]) -> bytes:
    state = xor16(block, keys[10])
    for round_number in range(9, -1, -1):
        state = bytes(state[index] for index in INV_SHIFT_ROWS)
        state = bytes(INV_SBOX[value] for value in state)
        state = xor16(state, keys[round_number])
        if round_number:
            state = mix_columns(state, inverse=True)
    return state


def payload_keys(seed: bytes) -> list[bytes]:
    normalized = seed[:16].ljust(16, b"\x00")
    first = expand_keys(normalized)
    derived = encrypt_block(normalized, first)
    return expand_keys(derived)


def device_seed(serial: str, lan_mac: str) -> bytes:
    prefix = serial.strip()[:5]
    if len(prefix) != 5 or not prefix.isascii():
        raise BackupError("serial number must start with five ASCII characters")
    normalized_mac = re.sub(r"[^0-9a-fA-F]", "", lan_mac).lower()
    if not re.fullmatch(r"[0-9a-f]{12}", normalized_mac):
        raise BackupError("LAN MAC must contain 12 hexadecimal digits")
    return (prefix + normalized_mac).encode("ascii")


def unwrap_plaintext(wrapped: bytes) -> bytes:
    if len(wrapped) < 8 or wrapped[:2] != wrapped[2:4]:
        raise BackupError("wrong device information or damaged backup")
    size = int.from_bytes(wrapped[4:8], "big")
    padding = len(wrapped) - 8 - size
    if size < 0 or padding < 0 or padding >= 16:
        raise BackupError("wrong device information or damaged backup")
    return wrapped[8:8 + size]


def encrypt_payload(plaintext: bytes, seed: bytes) -> bytes:
    if len(plaintext) >= 0x100000000:
        raise BackupError("configuration is too large")
    marker = secrets.token_bytes(2)
    wrapped = marker + marker + len(plaintext).to_bytes(4, "big") + plaintext
    padding = (-len(wrapped)) % 16
    wrapped += secrets.token_bytes(padding)
    keys = payload_keys(seed)
    previous = bytes(16)
    output = bytearray()
    for offset in range(0, len(wrapped), 16):
        encrypted = encrypt_block(xor16(wrapped[offset:offset + 16], previous), keys)
        output.extend(encrypted)
        previous = encrypted
    return bytes(output)


def decrypt_payload(ciphertext: bytes, seed: bytes) -> bytes:
    if not ciphertext or len(ciphertext) % 16:
        raise BackupError("encrypted configuration has an invalid length")
    keys = payload_keys(seed)
    previous = bytes(16)
    wrapped = bytearray()
    for offset in range(0, len(ciphertext), 16):
        block = ciphertext[offset:offset + 16]
        wrapped.extend(xor16(decrypt_block(block, keys), previous))
        previous = block
    return unwrap_plaintext(bytes(wrapped))


def parse_json(data: bytes, label: str, expected_type: type):
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BackupError(f"{label} is not valid UTF-8 JSON") from exc
    if not isinstance(value, expected_type):
        raise BackupError(f"{label} has an unexpected JSON type")
    return value


def read_archive(path: Path) -> tuple[bytes, bytes]:
    members: dict[str, bytes] = {}
    try:
        with tarfile.open(path, "r:gz") as archive:
            for member in archive:
                if member.name in members:
                    raise BackupError(f"duplicate archive entry: {member.name}")
                if member.name not in ARCHIVE_NAMES or not member.isreg():
                    raise BackupError(f"unexpected archive entry: {member.name}")
                extracted = archive.extractfile(member)
                if extracted is None:
                    raise BackupError(f"cannot read archive entry: {member.name}")
                members[member.name] = extracted.read()
    except (tarfile.TarError, OSError) as exc:
        raise BackupError(f"cannot read backup archive: {exc}") from exc
    if set(members) != ARCHIVE_NAMES:
        raise BackupError("archive must contain cfg_backup.des and cfg_backup.mbu")
    return members[DESCRIPTION_NAME], members[CONFIG_NAME]


def build_archive(description: bytes, encrypted_config: bytes) -> bytes:
    buffer = io.BytesIO()
    timestamp = int(time.time())
    with tarfile.open(fileobj=buffer, mode="w:gz", format=tarfile.GNU_FORMAT) as archive:
        for name, data in (
            (DESCRIPTION_NAME, description),
            (CONFIG_NAME, encrypted_config),
        ):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mtime = timestamp
            info.mode = 0o644
            info.uname = info.gname = "root"
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def write_new_file(path: Path, data: bytes) -> None:
    if os.path.lexists(path):
        raise BackupError(f"output already exists: {path}")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_BINARY"):
            flags |= os.O_BINARY
        descriptor = os.open(path, flags, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
    except OSError as exc:
        raise BackupError(f"cannot write output: {exc}") from exc


def parse_device(serial: str | None, lan_mac: str | None) -> bytes:
    if not serial:
        serial = getpass.getpass("Router serial number: ")
    if not lan_mac:
        lan_mac = getpass.getpass("Router LAN MAC: ")
    return device_seed(serial, lan_mac)


def decrypt_backup(source: Path, output: Path, seed: bytes) -> None:
    description_bytes, encrypted = read_archive(source)
    description = parse_json(description_bytes, DESCRIPTION_NAME, list)
    plaintext = decrypt_payload(encrypted, seed)
    config = parse_json(plaintext, CONFIG_NAME, dict)
    envelope = {"description": description, "config": config}
    rendered = (json.dumps(envelope, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    write_new_file(output, rendered)
    print(f"decrypted: {source} -> {output}")


def encrypt_backup(source: Path, output: Path, seed: bytes) -> None:
    try:
        envelope = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BackupError(f"cannot read editable JSON: {exc}") from exc
    if not isinstance(envelope, dict) or set(envelope) != {"description", "config"}:
        raise BackupError("editable JSON must contain exactly description and config")
    description = envelope["description"]
    config = envelope["config"]
    if not isinstance(description, list) or not isinstance(config, dict):
        raise BackupError("description must be an array and config must be an object")
    description_bytes = json.dumps(
        description, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    config_bytes = json.dumps(
        config, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    encrypted = encrypt_payload(config_bytes, seed)
    archive = build_archive(description_bytes, encrypted)
    write_new_file(output, archive)
    print(f"encrypted: {source} -> {output}")


def lookup_path(node, dotted_path: str):
    current = node
    for part in dotted_path.split("."):
        if not isinstance(current, dict) or part not in current:
            raise BackupError(f"path not found: {dotted_path}")
        current = current[part]
    return current


def inspect_backup(source: Path, seed: bytes, path: str, keys: str) -> None:
    description_bytes, encrypted = read_archive(source)
    description = parse_json(description_bytes, DESCRIPTION_NAME, list)
    config = parse_json(decrypt_payload(encrypted, seed), CONFIG_NAME, dict)
    node = lookup_path(config, path)
    if keys == "*":
        selected = node
    else:
        if not isinstance(node, dict):
            raise BackupError(f"path is not an object: {path}")
        selected = {}
        for key in (item.strip() for item in keys.split(",")):
            if key:
                selected[key] = node.get(key)
    result = {"description": description, "path": path, "values": selected}
    print(json.dumps(result, ensure_ascii=False, indent=2))


def add_device_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--sn", help="router serial number (first 5 characters are used)")
    parser.add_argument("--lan-mac", help="router LAN MAC (colons optional)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    decrypt_parser = subparsers.add_parser("decrypt", help="decrypt backup to editable JSON")
    decrypt_parser.add_argument("source", type=Path)
    decrypt_parser.add_argument("output", type=Path)
    add_device_arguments(decrypt_parser)

    encrypt_parser = subparsers.add_parser("encrypt", help="encrypt editable JSON to backup")
    encrypt_parser.add_argument("source", type=Path)
    encrypt_parser.add_argument("output", type=Path)
    add_device_arguments(encrypt_parser)

    inspect_parser = subparsers.add_parser("inspect", help="inspect selected values without writing plaintext")
    inspect_parser.add_argument("source", type=Path)
    add_device_arguments(inspect_parser)
    inspect_parser.add_argument("--path", default="mi_lan_info.dhcp")
    inspect_parser.add_argument("--keys", default=DEFAULT_KEYS, help="comma-separated keys, or * for all")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        seed = parse_device(args.sn, args.lan_mac)
        if args.command == "decrypt":
            decrypt_backup(args.source, args.output, seed)
        elif args.command == "encrypt":
            encrypt_backup(args.source, args.output, seed)
        elif args.command == "inspect":
            inspect_backup(args.source, seed, args.path, args.keys)
    except BackupError as exc:
        parser.exit(1, f"miwifi_backup: {exc}\n")
    except (KeyboardInterrupt, EOFError):
        parser.exit(1, "miwifi_backup: canceled\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
