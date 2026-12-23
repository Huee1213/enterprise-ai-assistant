"""File storage abstraction with strict path-traversal protection."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Protocol

import aiofiles

from app.core.config import settings
from app.core.exceptions import BadRequestError


class StorageBackend(Protocol):
    async def save_bytes(self, key: str, data: bytes) -> str: ...
    async def read_bytes(self, key: str) -> bytes: ...
    async def delete(self, key: str) -> None: ...
    def resolve_path(self, key: str) -> Path: ...
    def exists(self, key: str) -> bool: ...


class LocalStorageBackend:
    def __init__(self, root_dir: str) -> None:
        self.root = Path(root_dir).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def resolve_path(self, key: str) -> Path:
        if not key or "\x00" in key:
            raise BadRequestError("非法文件路径")
        # Strip leading slashes to keep path strictly relative to root
        clean_key = key.lstrip("/\\")
        target = (self.root / clean_key).resolve()
        if not str(target).startswith(str(self.root) + os.sep) and target != self.root:
            raise BadRequestError("非法文件路径访问")
        return target

    async def save_bytes(self, key: str, data: bytes) -> str:
        target = self.resolve_path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        async with aiofiles.open(target, "wb") as f:
            await f.write(data)
        return key.lstrip("/\\")

    async def read_bytes(self, key: str) -> bytes:
        target = self.resolve_path(key)
        async with aiofiles.open(target, "rb") as f:
            return await f.read()

    async def delete(self, key: str) -> None:
        try:
            target = self.resolve_path(key)
            if target.is_file():
                target.unlink()
        except OSError:
            pass

    def exists(self, key: str) -> bool:
        try:
            return self.resolve_path(key).is_file()
        except BadRequestError:
            return False


_doc_storage: LocalStorageBackend | None = None
_avatar_storage: LocalStorageBackend | None = None


def get_doc_storage() -> LocalStorageBackend:
    global _doc_storage
    if _doc_storage is None or str(_doc_storage.root) != str(Path(settings.upload_dir).resolve()):
        _doc_storage = LocalStorageBackend(settings.upload_dir)
    return _doc_storage


def get_avatar_storage() -> LocalStorageBackend:
    global _avatar_storage
    if _avatar_storage is None or str(_avatar_storage.root) != str(
        Path(settings.avatar_dir).resolve()
    ):
        _avatar_storage = LocalStorageBackend(settings.avatar_dir)
    return _avatar_storage
