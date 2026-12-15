import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..models import CameraSource
from ..security import get_current_user, require_role
from ..services.audit import log_audit
from ..services.cameras import capture_rtsp_snapshot, mjpeg_stream_generator

router = APIRouter(prefix="/api/cameras", tags=["Cameras & RTSP"])


class CameraPayload(BaseModel):
    name: str
    location: Optional[str] = ""
    cls: Optional[str] = ""
    source_type: str = "rtsp"  # webcam | rtsp | http
    stream_url: Optional[str] = ""
    is_active: bool = True


def _serialize_cam(c: CameraSource) -> dict:
    return {
        "id": c.id,
        "name": c.name,
        "location": c.location or "",
        "cls": c.cls or "",
        "source_type": c.source_type or "rtsp",
        "stream_url": c.stream_url or "",
        "is_active": bool(c.is_active),
        "created_at": c.created_at,
    }


@router.get("", dependencies=[Depends(get_current_user)])
async def list_cameras(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(CameraSource).order_by(CameraSource.id))).scalars().all()
    return [_serialize_cam(c) for c in rows]


@router.post("")
async def create_camera(
    payload: CameraPayload,
    current_user: dict = Depends(require_role(["admin", "teacher"])),
    db: AsyncSession = Depends(get_db),
):
    cam = CameraSource(
        name=payload.name.strip(),
        location=payload.location or "",
        cls=payload.cls or "",
        source_type=payload.source_type,
        stream_url=payload.stream_url or "",
        is_active=payload.is_active,
        created_at=datetime.datetime.utcnow().isoformat(),
    )
    db.add(cam)
    await db.flush()
    await log_audit(db, current_user, "CREATE_CAMERA", "camera", str(cam.id), f"Added {cam.source_type} camera: {cam.name}")
    await db.commit()
    return {"ok": True, "camera": _serialize_cam(cam)}


@router.delete("/{cam_id}")
async def delete_camera(
    cam_id: int,
    current_user: dict = Depends(require_role(["admin"])),
    db: AsyncSession = Depends(get_db),
):
    cam = await db.get(CameraSource, cam_id)
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")
    await db.delete(cam)
    await log_audit(db, current_user, "DELETE_CAMERA", "camera", str(cam_id), f"Removed camera {cam.name}")
    await db.commit()
    return {"ok": True}


@router.get("/{cam_id}/snapshot", dependencies=[Depends(require_role(["admin", "teacher"]))])
async def camera_snapshot(cam_id: int, db: AsyncSession = Depends(get_db)):
    cam = await db.get(CameraSource, cam_id)
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")
    if cam.source_type == "webcam":
        raise HTTPException(status_code=400, detail="Browser webcams stream directly on the client")
    ok, jpeg_bytes, err = await capture_rtsp_snapshot(cam.stream_url)
    if not ok or not jpeg_bytes:
        raise HTTPException(status_code=502, detail=err)
    return Response(content=jpeg_bytes, media_type="image/jpeg")


@router.get("/{cam_id}/stream", dependencies=[Depends(require_role(["admin", "teacher"]))])
async def camera_stream(cam_id: int, db: AsyncSession = Depends(get_db)):
    cam = await db.get(CameraSource, cam_id)
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")
    if cam.source_type == "webcam" or not cam.stream_url:
        raise HTTPException(status_code=400, detail="No RTSP/HTTP stream URL configured for this camera")
    return StreamingResponse(
        mjpeg_stream_generator(cam.stream_url),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )
