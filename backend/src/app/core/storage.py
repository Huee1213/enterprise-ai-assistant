"""File storage abstraction with atomic writes, listing, stats, and path-traversal protection."""

from __future__ import annotations

import os
import shutil
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import aiofiles

from app.core.config import settings
from app.core.exceptions import BadRequestError, NotFoundError


@dataclass(slots=True)
class StorageObjectInfo:
    key: str
    size_bytes: int
    updated_at: str


class StorageBackend(Protocol):
    backend_name: str

    async def save_bytes(self, key: str, data: bytes) -> str: ...
    async def read_bytes(self, key: str) -> bytes: ...
    async def delete(self, key: str) -> None: ...
    async def copy(self, src_key: str, dst_key: str) -> str: ...
    def resolve_path(self, key: str) -> Path: ...
    def exists(self, key: str) -> bool: ...
    def stat(self, key: str) -> StorageObjectInfo | None: ...
    def list_objects(self, prefix: str = "") -> list[StorageObjectInfo]: ...
    def get_storage_stats(self) -> dict[str, Any]: ...


class LocalStorageBackend:
    backend_name: str = "local"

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
        tmp_path = target.parent / f".tmp-{uuid.uuid4().hex}"
        try:
            async with aiofiles.open(tmp_path, "wb") as f:
                await f.write(data)
            os.replace(tmp_path, target)
        except Exception:
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except OSError:
                pass
            raise
        return key.lstrip("/\\").replace("\\", "/")

    async def read_bytes(self, key: str) -> bytes:
        target = self.resolve_path(key)
        async with aiofiles.open(target, "rb") as f:
            return await f.read()

    async def delete(self, key: str) -> None:
        try:
            target = self.resolve_path(key)
            if target.is_file():
                target.unlink()
            parent = target.parent
            while parent != self.root and parent.is_dir():
                try:
                    parent.rmdir()
                    parent = parent.parent
                except OSError:
                    break
        except (OSError, BadRequestError):
            pass

    async def copy(self, src_key: str, dst_key: str) -> str:
        src_path = self.resolve_path(src_key)
        if not src_path.is_file():
            raise NotFoundError("源存储文件不存在")
        data = await self.read_bytes(src_key)
        return await self.save_bytes(dst_key, data)

    def exists(self, key: str) -> bool:
        try:
            return self.resolve_path(key).is_file()
        except BadRequestError:
            return False

    def stat(self, key: str) -> StorageObjectInfo | None:
        try:
            target = self.resolve_path(key)
            if not target.is_file():
                return None
            st = target.stat()
            rel = target.relative_to(self.root).as_posix()
            updated = datetime.fromtimestamp(st.st_mtime, tz=UTC).isoformat()
            return StorageObjectInfo(key=rel, size_bytes=int(st.st_size), updated_at=updated)
        except (OSError, BadRequestError, ValueError):
            return None

    def list_objects(self, prefix: str = "") -> list[StorageObjectInfo]:
        base = self.root
        if prefix:
            try:
                candidate = self.resolve_path(prefix)
            except BadRequestError:
                return []
            if not candidate.exists():
                return []
            if candidate.is_file():
                info = self.stat(prefix)
                return [info] if info else []
            base = candidate

        items: list[StorageObjectInfo] = []
        if not base.is_dir():
            return items

        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            for name in filenames:
                if name.startswith(".") or name.startswith(".tmp-"):
                    continue
                fp = Path(dirpath) / name
                try:
                    resolved = fp.resolve()
                    if not str(resolved).startswith(str(self.root) + os.sep):
                        continue
                    st = resolved.stat()
                    rel = resolved.relative_to(self.root).as_posix()
                    items.append(
                        StorageObjectInfo(
                            key=rel,
                            size_bytes=int(st.st_size),
                            updated_at=datetime.fromtimestamp(st.st_mtime, tz=UTC).isoformat(),
                        )
                    )
                except (OSError, ValueError):
                    continue
        items.sort(key=lambda x: x.key)
        return items

    def get_storage_stats(self) -> dict[str, Any]:
        self.root.mkdir(parents=True, exist_ok=True)
        disk = shutil.disk_usage(self.root)
        objects = self.list_objects()
        total_obj_bytes = sum(o.size_bytes for o in objects)
        return {
            "backend": self.backend_name,
            "root_dir": str(self.root),
            "disk_total_bytes": int(disk.total),
            "disk_used_bytes": int(disk.used),
            "disk_free_bytes": int(disk.free),
            "object_count": len(objects),
            "objects_total_bytes": int(total_obj_bytes),
        }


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
