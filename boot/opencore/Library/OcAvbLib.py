"""Android Verified Boot's footer (AVB 2.0) on a boot image, as avbtool's add_hash_footer writes it, and the one on
the phone's own boot partition, read back.

A bootloader that has stopped reading the boot image header's os_version takes it from the image's AVB properties
instead (com.android.build.boot.os_version, .security_patch: source.android.com, "Version information in AVB
properties"). A Pixel's refuses an image with neither ("boot.img missing cmdline or OS version"), and its own boot
image has the header's fields empty: they are in its footer. The footer made here carries the stock footer's
properties and kernel command lines and a hash of the new image; it is not signed (an unlocked bootloader boots it,
as it boots a Magisk-patched image whose signature no longer matches).

Layout (avbtool): the image, padded to 4 KiB; the vbmeta struct (a 256-byte header, an empty authentication block,
an auxiliary block with the descriptors); zeros; the 64-byte footer in the last bytes of the partition.
"""
from __future__ import annotations

import hashlib
import struct

FOOTER = struct.Struct('>4sIIQQQ28x')                       # magic, version 1.0, original size, vbmeta offset, size
HEADER = struct.Struct('>4sIIQQIQQQQQQQQQQQII47sx80x')       # avbtool's AvbVBMetaHeader, 256 bytes
DESCRIPTOR = struct.Struct('>QQ')                            # tag, bytes following
HASH = struct.Struct('>Q32sIIII60x')                         # image size, algorithm, name, salt, digest lengths, flags
BLOCK = 4096

PROPERTY, HASHTREE, HASH_TAG, KERNEL_CMDLINE, CHAIN = range(5)


class AvbError(RuntimeError):
    pass


def _pad(data: bytes, to: int) -> bytes:
    return data + b'\0' * (-len(data) % to)


def descriptors(vbmeta: bytes) -> list[tuple[int, bytes]]:
    """A vbmeta struct's descriptors: (tag, the whole descriptor, header included)."""
    if len(vbmeta) < HEADER.size or vbmeta[:4] != b'AVB0':
        raise AvbError('not a vbmeta struct')
    h = HEADER.unpack_from(vbmeta)
    auth_size, desc_offset, desc_size = h[3], h[14], h[15]
    at = HEADER.size + auth_size + desc_offset
    end = at + desc_size
    if end > len(vbmeta):
        raise AvbError('vbmeta descriptors run past its end')
    out = []
    while at + DESCRIPTOR.size <= end:
        tag, following = DESCRIPTOR.unpack_from(vbmeta, at)
        whole = DESCRIPTOR.size + following
        out.append((tag, vbmeta[at:at + whole]))
        at += whole
    return out


def read_footer(partition: bytes) -> dict | None:
    """What the phone's own boot partition (all of it) carries in its AVB footer: its size, properties and kernel
    command lines. None when it has no footer."""
    if len(partition) < FOOTER.size:
        return None
    return footer_of(partition[-FOOTER.size:], len(partition), lambda at, size: partition[at:at + size])


def footer_of(last: bytes, partition_size: int, read) -> dict | None:
    """The same from the partition's last 64 bytes (LAST) and a way to read the vbmeta struct: READ(offset, size)."""
    if last[:4] != b'AVBf':
        return None
    _, _, _, original, offset, size = FOOTER.unpack(last)
    vbmeta = read(offset, size)
    found = {'partition_size': partition_size, 'image_size': original, 'properties': {}, 'kernel_cmdline': [],
             'rollback_index': HEADER.unpack_from(vbmeta)[16] if len(vbmeta) >= HEADER.size else 0}
    for tag, body in descriptors(vbmeta):
        if tag == PROPERTY:
            key_len, value_len = struct.unpack_from('>QQ', body, 16)
            key = body[32:32 + key_len].decode(errors='replace')
            value = body[33 + key_len:33 + key_len + value_len].decode(errors='replace')
            found['properties'][key] = value
        elif tag == KERNEL_CMDLINE:
            flags, length = struct.unpack_from('>II', body, 16)
            found['kernel_cmdline'].append(body[24:24 + length].decode(errors='replace'))
    return found


def sealed(image: bytes, partition: bytes, name: str = 'boot') -> bytes:
    """IMAGE made to look like what PARTITION (the phone's own boot partition, all of it) holds: with the AVB footer a
    bootloader that looks for one wants (without it "fastboot boot" answers "Not Found" and does not start the image).
    The footer is made again for the image when the partition's own can be read, else the partition's last bytes are
    kept as they are (a footer left by an older image still counts). Without a footer there, IMAGE as it is."""
    if len(partition) < FOOTER.size or partition[-FOOTER.size:][:4] != b'AVBf' or len(image) >= len(partition):
        return image
    try:
        found = read_footer(partition)
    except (AvbError, struct.error):
        found = None
    if found:
        return hash_footer(image, found['partition_size'], found['properties'], found['kernel_cmdline'], name,
                           rollback_index=found.get('rollback_index', 0))
    return image + partition[len(image):]


def _descriptor(tag: int, body: bytes) -> bytes:
    body = _pad(body, 8) if (len(body) + DESCRIPTOR.size) % 8 else body
    return DESCRIPTOR.pack(tag, len(body)) + body


def property_descriptor(key: str, value: str) -> bytes:
    k, v = key.encode(), value.encode()
    return _descriptor(PROPERTY, struct.pack('>QQ', len(k), len(v)) + k + b'\0' + v + b'\0')


def cmdline_descriptor(cmdline: str) -> bytes:
    c = cmdline.encode()
    return _descriptor(KERNEL_CMDLINE, struct.pack('>II', 0, len(c)) + c)


def hash_descriptor(image: bytes, name: str, salt: bytes) -> bytes:
    digest = hashlib.sha256(salt + image).digest()
    n = name.encode()
    return _descriptor(HASH_TAG, HASH.pack(len(image), b'sha256', len(n), len(salt), len(digest), 0) + n + salt + digest)


def vbmeta(descriptor_blobs: list[bytes], rollback_index: int = 0) -> bytes:
    """An unsigned vbmeta struct (algorithm NONE) holding DESCRIPTOR_BLOBS."""
    blob = b''.join(descriptor_blobs)
    aux = _pad(blob, 64)
    header = HEADER.pack(b'AVB0', 1, 0, 0, len(aux), 0,     # libavb 1.0; no authentication block; NONE
                         0, 0, 0, 0,                        # hash, signature
                         len(blob), 0, len(blob), 0,        # public key, its metadata: none (after the descriptors)
                         0, len(blob),                      # the descriptors
                         rollback_index, 0, 0, b'opencore')  # rollback index (the stock footer's: chenfeng flashed dual 2026-12-20
                         # looped to fastboot with vbmeta verification disabled -- ours said 0 where stock
                         # said 1769904000, and anti-rollback is checked even where verification is off on
                         # some ABL; never lower it), flags, location, release
    return header + aux


def hash_footer(image: bytes, partition_size: int = 0, properties: dict[str, str] | None = None,
                kernel_cmdline: list[str] | None = None, name: str = 'boot', rollback_index: int = 0) -> bytes:
    """IMAGE with an AVB hash footer, as avbtool add_hash_footer --partition_name NAME --partition_size
    PARTITION_SIZE --prop KEY:VALUE ... makes it (unsigned). PARTITION_SIZE 0: as small as it can be."""
    image = _pad(image, BLOCK)
    salt = hashlib.sha256(b'opencore' + image[:BLOCK]).digest()
    blobs = [property_descriptor(k, v) for k, v in (properties or {}).items()]
    blobs += [cmdline_descriptor(c) for c in (kernel_cmdline or []) if c]
    blobs.append(hash_descriptor(image, name, salt))
    meta = vbmeta(blobs, rollback_index)
    if len(meta) > 64 << 10:
        raise AvbError('the vbmeta struct is over 64 KiB')
    body = image + _pad(meta, BLOCK)
    size = partition_size or len(body) + BLOCK
    if len(body) + FOOTER.size > size:
        raise AvbError(f'the image and its AVB metadata are {len(body)} bytes; the partition is {size}. '
                       'Booter > Fastboot > Avb > PartitionSize 0 makes the footer follow the image, whatever its size')
    footer = FOOTER.pack(b'AVBf', 1, 0, len(image), len(image), len(meta))
    return body + b'\0' * (size - len(body) - FOOTER.size) + footer
