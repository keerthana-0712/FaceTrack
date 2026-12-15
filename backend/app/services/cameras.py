import asyncio
import time
from typing import AsyncGenerator, Optional

try:
    import cv2
except ImportError:
    cv2 = None


def _grab_single_jpeg(stream_url: str) -> tuple[bool, Optional[bytes], str]:
    if cv2 is None:
        return False, None, "opencv-python-headless is not installed"
    if not stream_url:
        return False, None, "Stream URL is empty"

    source = int(stream_url) if str(stream_url).isdigit() else stream_url
    cap = cv2.VideoCapture(source)
    if not cap or not cap.isOpened():
        if cap:
            cap.release()
        return False, None, f"Unable to open camera stream: {stream_url}"
    try:
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        ok, frame = cap.read()
        if not ok or frame is None:
            return False, None, "Stream opened but failed to read frame"
        ok_enc, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        if not ok_enc:
            return False, None, "JPEG encoding failed"
        return True, buf.tobytes(), "ok"
    finally:
        cap.release()


async def capture_rtsp_snapshot(stream_url: str) -> tuple[bool, Optional[bytes], str]:
    return await asyncio.to_thread(_grab_single_jpeg, stream_url)


async def mjpeg_stream_generator(stream_url: str) -> AsyncGenerator[bytes, None]:
    if cv2 is None:
        return
    source = int(stream_url) if str(stream_url).isdigit() else stream_url
    cap = await asyncio.to_thread(cv2.VideoCapture, source)
    if not cap or not cap.isOpened():
        if cap:
            cap.release()
        return
    try:
        while True:
            ok, frame = await asyncio.to_thread(cap.read)
            if not ok or frame is None:
                await asyncio.sleep(0.2)
                continue
            ok_enc, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
            if ok_enc:
                frame_bytes = buf.tobytes()
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n" + frame_bytes + b"\r\n"
                )
            await asyncio.sleep(0.08)
    finally:
        cap.release()
