"""Penanda halaman berisi nilai urut baris terakhir, bukan hanya ID-nya.

Baris itu bisa pindah urutan sebelum halaman berikutnya diminta, misalnya karena
percakapannya baru saja dibalas. Tanpa nilai urutnya, baris setelahnya terlewat.
"""

from base64 import urlsafe_b64decode, urlsafe_b64encode
from uuid import UUID

from pydantic import AwareDatetime, TypeAdapter

from .errors import ApiError

BY_TIME = TypeAdapter(tuple[AwareDatetime, UUID])


def encode_cursor[T](kind: TypeAdapter[T], position: T) -> str:
    return urlsafe_b64encode(kind.dump_json(position)).decode()


def decode_cursor[T](kind: TypeAdapter[T], cursor: str) -> T:
    try:
        return kind.validate_json(urlsafe_b64decode(cursor))
    except ValueError as exc:
        raise ApiError(422, "validation_error", "Penanda halaman tidak valid.") from exc
