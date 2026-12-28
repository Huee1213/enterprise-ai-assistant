"""User administration, batch import, and per-user data/memory management routes."""

from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.core.database import get_db
from app.core.exceptions import BadRequestError, NotFoundError
from app.core.permissions import (
    PERM_USER_CREATE,
    PERM_USER_DELETE,
    PERM_USER_EDIT,
    PERM_USER_IMPORT,
    PERM_USER_VIEW,
    PERM_USER_VIEW_DATA,
)
from app.models.chat import Conversation, ConversationSummary, MemoryFact, Message
from app.schemas import (
    BatchDeleteUsersRequest,
    BatchImportUsersRequest,
    BulkDeleteConvsRequest,
    BulkDeleteIdsRequest,
    BulkDeleteMsgsRequest,
    CheckEmployeeIdsRequest,
    RegisterUserRequest,
    UpdateUserRequest,
    UserPublic,
)
from app.services import audit_service, auth_service, user_service

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("", response_model=list[UserPublic])
async def list_users(
    _admin: dict[str, Any] = Depends(require_permission(PERM_USER_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await user_service.list_users(db)


@router.post("", response_model=UserPublic, status_code=201)
async def create_user(
    body: RegisterUserRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_USER_CREATE)),
    db: AsyncSession = Depends(get_db),
):
    role = body.role if (body.role == "admin" and admin_user.get("is_super_admin")) else "employee"
    pub = await auth_service.create_user_account(
        db,
        username=body.username,
        password=body.password,
        role=role,
        display_name=body.display_name,
        employee_id=body.employee_id,
        phone=body.phone,
        department=body.department,
    )
    await audit_service.record_audit(
        db,
        action="user.create",
        user=admin_user,
        resource_type="user",
        resource_id=pub["id"],
        detail={"username": pub["username"], "role": role},
        request=request,
    )
    return pub


@router.post("/check-employee-ids")
async def check_employee_ids(
    body: CheckEmployeeIdsRequest,
    _admin: dict[str, Any] = Depends(require_permission(PERM_USER_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await user_service.check_employee_ids(db, body.employee_ids)


@router.post("/batch-import")
async def batch_import(
    body: BatchImportUsersRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_USER_IMPORT)),
    db: AsyncSession = Depends(get_db),
):
    res = await user_service.batch_import_users(db, body.users, body.default_password)
    await audit_service.record_audit(
        db,
        action="user.batch_import",
        user=admin_user,
        resource_type="user",
        detail={"total": res["total"], "created": res["created"], "failed": res["failed"]},
        request=request,
    )
    return res


@router.post("/batch-import-file")
async def batch_import_file(
    file: UploadFile = File(...),
    default_password: str = Query("Emp@123456"),
    request: Request = None,  # type: ignore[assignment]
    admin_user: dict[str, Any] = Depends(require_permission(PERM_USER_IMPORT)),
    db: AsyncSession = Depends(get_db),
):
    name = (file.filename or "").lower()
    raw = await file.read()
    rows: list[dict[str, Any]] = []
    if name.endswith(".csv"):
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig", errors="replace")))
        rows = [dict(r) for r in reader]
    elif name.endswith(".xlsx"):
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True)
        ws = wb.active
        data = list(ws.iter_rows(values_only=True))
        if data:
            headers = [str(h or "").strip() for h in data[0]]
            for row in data[1:]:
                rows.append({headers[i]: (row[i] if i < len(row) else "") for i in range(len(headers))})
    else:
        raise BadRequestError("仅支持 .csv 或 .xlsx 文件导入")
    res = await user_service.batch_import_users(db, rows, default_password)
    await audit_service.record_audit(
        db,
        action="user.batch_import_file",
        user=admin_user,
        resource_type="user",
        detail={"filename": file.filename, "created": res["created"], "failed": res["failed"]},
        request=request,
    )
    return res


@router.post("/batch-delete")
async def batch_delete(
    body: BatchDeleteUsersRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_USER_DELETE)),
    db: AsyncSession = Depends(get_db),
):
    count = await user_service.batch_delete_users(
        db, body.user_ids, is_super_admin=bool(admin_user.get("is_super_admin"))
    )
    await audit_service.record_audit(
        db,
        action="user.batch_delete",
        user=admin_user,
        resource_type="user",
        detail={"requested": len(body.user_ids), "deleted": count},
        request=request,
    )
    return {"deleted": count}


@router.put("/{user_id}", response_model=UserPublic)
async def update_user(
    user_id: str,
    body: UpdateUserRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_USER_EDIT)),
    db: AsyncSession = Depends(get_db),
):
    pub = await user_service.update_user(
        db,
        user_id,
        display_name=body.display_name,
        password=body.password,
        employee_id=body.employee_id,
        avatar_url=body.avatar_url,
        phone=body.phone,
        department=body.department,
        role=body.role if admin_user.get("is_super_admin") else None,
        is_active=body.is_active,
    )
    await audit_service.record_audit(
        db,
        action="user.update",
        user=admin_user,
        resource_type="user",
        resource_id=user_id,
        request=request,
    )
    return pub


@router.delete("/{user_id}")
async def delete_user(
    user_id: str,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_USER_DELETE)),
    db: AsyncSession = Depends(get_db),
):
    ok = await user_service.delete_user(
        db, user_id, is_super_admin=bool(admin_user.get("is_super_admin"))
    )
    if not ok:
        raise NotFoundError("用户不存在")
    await audit_service.record_audit(
        db,
        action="user.delete",
        user=admin_user,
        resource_type="user",
        resource_id=user_id,
        request=request,
    )
    return {"status": "deleted"}


# ── Per-user Data & Memory Management ─────────────────────────────────────


@router.get("/{user_id}/stats")
async def user_stats(
    user_id: str,
    _admin: dict[str, Any] = Depends(require_permission(PERM_USER_VIEW_DATA)),
    db: AsyncSession = Depends(get_db),
):
    return await user_service.get_user_data_stats(db, user_id)


@router.post("/{user_id}/clear-data")
async def clear_data(
    user_id: str,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_USER_VIEW_DATA)),
    db: AsyncSession = Depends(get_db),
):
    await user_service.clear_user_data(db, user_id)
    await audit_service.record_audit(
        db,
        action="user.data.clear",
        user=admin_user,
        resource_type="user",
        resource_id=user_id,
        request=request,
    )
    return {"status": "cleared"}


@router.get("/{user_id}/messages")
async def list_user_messages(
    user_id: str,
    search: str = Query(""),
    limit: int = Query(100, ge=1, le=500),
    _admin: dict[str, Any] = Depends(require_permission(PERM_USER_VIEW_DATA)),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Message).where(Message.user_id == user_id)
    count_stmt = select(func.count()).select_from(Message).where(Message.user_id == user_id)
    if search:
        stmt = stmt.where(Message.content.ilike(f"%{search}%"))
        count_stmt = count_stmt.where(Message.content.ilike(f"%{search}%"))
    total = (await db.execute(count_stmt)).scalar() or 0
    rows = (await db.execute(stmt.order_by(Message.id.desc()).limit(limit))).scalars().all()
    return {
        "total": int(total),
        "messages": [
            {
                "id": m.id,
                "conversation_id": m.conversation_id,
                "role": m.role,
                "content": m.content,
                "timestamp": m.created_at.isoformat() if m.created_at else "",
            }
            for m in rows
        ]
    }


@router.delete("/{user_id}/messages/{msg_id}")
async def delete_user_message(
    user_id: str,
    msg_id: int,
    _admin: dict[str, Any] = Depends(require_permission(PERM_USER_VIEW_DATA)),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(delete(Message).where(Message.user_id == user_id, Message.id == msg_id))
    await db.commit()
    return {"status": "deleted"}


@router.post("/{user_id}/messages/bulk-delete")
async def bulk_delete_user_messages(
    user_id: str,
    body: BulkDeleteMsgsRequest,
    _admin: dict[str, Any] = Depends(require_permission(PERM_USER_VIEW_DATA)),
    db: AsyncSession = Depends(get_db),
):
    if body.message_ids:
        await db.execute(
            delete(Message).where(Message.user_id == user_id, Message.id.in_(body.message_ids))
        )
        await db.commit()
    return {"status": "deleted"}


@router.delete("/{user_id}/conversations/{conv_id}")
async def delete_user_conversation(
    user_id: str,
    conv_id: str,
    _admin: dict[str, Any] = Depends(require_permission(PERM_USER_VIEW_DATA)),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(
        delete(Conversation).where(Conversation.user_id == user_id, Conversation.id == conv_id)
    )
    await db.commit()
    return {"status": "deleted"}


@router.post("/{user_id}/conversations/bulk-delete")
async def bulk_delete_user_conversations(
    user_id: str,
    body: BulkDeleteConvsRequest,
    _admin: dict[str, Any] = Depends(require_permission(PERM_USER_VIEW_DATA)),
    db: AsyncSession = Depends(get_db),
):
    if body.conversation_ids:
        await db.execute(
            delete(Conversation).where(
                Conversation.user_id == user_id, Conversation.id.in_(body.conversation_ids)
            )
        )
        await db.commit()
    return {"status": "deleted"}


@router.get("/{user_id}/facts")
async def list_user_facts(
    user_id: str,
    search: str = Query(""),
    limit: int = Query(50, ge=1, le=200),
    _admin: dict[str, Any] = Depends(require_permission(PERM_USER_VIEW_DATA)),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(MemoryFact).where(MemoryFact.user_id == user_id)
    count_stmt = select(func.count()).select_from(MemoryFact).where(MemoryFact.user_id == user_id)
    if search:
        stmt = stmt.where(MemoryFact.content.ilike(f"%{search}%"))
        count_stmt = count_stmt.where(MemoryFact.content.ilike(f"%{search}%"))
    total = (await db.execute(count_stmt)).scalar() or 0
    rows = (await db.execute(stmt.order_by(MemoryFact.id.desc()).limit(limit))).scalars().all()
    return {
        "total": int(total),
        "facts": [
            {
                "id": f.id,
                "content": f.content,
                "updated_at": f.updated_at.isoformat() if f.updated_at else "",
            }
            for f in rows
        ]
    }


@router.put("/{user_id}/facts/{fact_id}")
async def update_user_fact(
    user_id: str,
    fact_id: int,
    body: dict[str, Any],
    _admin: dict[str, Any] = Depends(require_permission(PERM_USER_VIEW_DATA)),
    db: AsyncSession = Depends(get_db),
):
    row = (
        await db.execute(
            select(MemoryFact).where(MemoryFact.user_id == user_id, MemoryFact.id == fact_id)
        )
    ).scalar_one_or_none()
    if not row:
        raise NotFoundError("记忆事实不存在")
    row.content = str(body.get("content") or "").strip()[:500]
    await db.commit()
    return {"id": row.id, "content": row.content}


@router.delete("/{user_id}/facts/{fact_id}")
async def delete_user_fact(
    user_id: str,
    fact_id: int,
    _admin: dict[str, Any] = Depends(require_permission(PERM_USER_VIEW_DATA)),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(
        delete(MemoryFact).where(MemoryFact.user_id == user_id, MemoryFact.id == fact_id)
    )
    await db.commit()
    return {"status": "deleted"}


@router.post("/{user_id}/facts/bulk-delete")
async def bulk_delete_user_facts(
    user_id: str,
    body: BulkDeleteIdsRequest,
    _admin: dict[str, Any] = Depends(require_permission(PERM_USER_VIEW_DATA)),
    db: AsyncSession = Depends(get_db),
):
    if body.ids:
        await db.execute(
            delete(MemoryFact).where(MemoryFact.user_id == user_id, MemoryFact.id.in_(body.ids))
        )
    else:
        await db.execute(delete(MemoryFact).where(MemoryFact.user_id == user_id))
    await db.commit()
    return {"status": "deleted"}


@router.get("/{user_id}/summaries")
async def list_user_summaries(
    user_id: str,
    search: str = Query(""),
    limit: int = Query(100, ge=1, le=500),
    _admin: dict[str, Any] = Depends(require_permission(PERM_USER_VIEW_DATA)),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(ConversationSummary).where(ConversationSummary.user_id == user_id)
    count_stmt = (
        select(func.count())
        .select_from(ConversationSummary)
        .where(ConversationSummary.user_id == user_id)
    )
    if search:
        cond = or_(
            ConversationSummary.summary.ilike(f"%{search}%"),
            ConversationSummary.conversation_id.ilike(f"%{search}%"),
        )
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)
    total = (await db.execute(count_stmt)).scalar() or 0
    rows = (
        await db.execute(stmt.order_by(ConversationSummary.id.desc()).limit(limit))
    ).scalars().all()
    return {
        "total": int(total),
        "summaries": [
            {
                "id": s.id,
                "conversation_id": s.conversation_id,
                "summary": s.summary,
                "updated_at": s.updated_at.isoformat() if s.updated_at else "",
            }
            for s in rows
        ]
    }


@router.put("/{user_id}/summaries/{summary_id}")
async def update_user_summary(
    user_id: str,
    summary_id: int,
    body: dict[str, Any],
    _admin: dict[str, Any] = Depends(require_permission(PERM_USER_VIEW_DATA)),
    db: AsyncSession = Depends(get_db),
):
    row = (
        await db.execute(
            select(ConversationSummary).where(
                ConversationSummary.user_id == user_id, ConversationSummary.id == summary_id
            )
        )
    ).scalar_one_or_none()
    if not row:
        raise NotFoundError("对话摘要不存在")
    row.summary = str(body.get("summary") or "").strip()
    await db.commit()
    return {"id": row.id, "summary": row.summary}


@router.delete("/{user_id}/summaries/{summary_id}")
async def delete_user_summary(
    user_id: str,
    summary_id: int,
    _admin: dict[str, Any] = Depends(require_permission(PERM_USER_VIEW_DATA)),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(
        delete(ConversationSummary).where(
            ConversationSummary.user_id == user_id, ConversationSummary.id == summary_id
        )
    )
    await db.commit()
    return {"status": "deleted"}


@router.post("/{user_id}/summaries/bulk-delete")
async def bulk_delete_user_summaries(
    user_id: str,
    body: BulkDeleteIdsRequest,
    _admin: dict[str, Any] = Depends(require_permission(PERM_USER_VIEW_DATA)),
    db: AsyncSession = Depends(get_db),
):
    if body.ids:
        await db.execute(
            delete(ConversationSummary).where(
                ConversationSummary.user_id == user_id, ConversationSummary.id.in_(body.ids)
            )
        )
    else:
        await db.execute(delete(ConversationSummary).where(ConversationSummary.user_id == user_id))
    await db.commit()
    return {"status": "deleted"}
