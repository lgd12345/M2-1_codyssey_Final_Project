"""Small, private photos. Only sanitized pixels are stored; photos never enter analysis inputs."""
from __future__ import annotations

from io import BytesIO
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from PIL import Image, ImageOps
from starlette.concurrency import run_in_threadpool

from app.auth.deps import require_customer_csrf, require_operator, require_user
from app.auth.service import SessionInfo
from app.service_requests import workflow
from app.service_requests.routes import RequestNotFound, access_company, request_database, request_number

router = APIRouter(prefix='/api/v1/service-requests', tags=['service-request-photos'])
MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 24_000_000
FORMATS = {'image/jpeg': 'JPEG', 'image/png': 'PNG', 'image/webp': 'WEBP'}
Slot = Annotated[int, Path(ge=1, le=3)]


def _size_error() -> HTTPException:
    return HTTPException(413, '사진은 1장당 5MB까지 첨부할 수 있습니다.')


def _encode(image: Image.Image, media_type: str) -> bytes:
    for _ in range(6):
        options = ({'optimize': True},) if media_type == 'image/png' else tuple({'quality': q} for q in (88, 78, 68))
        for config in options:
            output = BytesIO()
            image.save(output, format=FORMATS[media_type], **config)
            if output.tell() <= MAX_BYTES:
                return output.getvalue()
        image = image.resize((max(1, image.width * 4 // 5), max(1, image.height * 4 // 5)), Image.Resampling.LANCZOS)
    raise _size_error()


def sanitize(raw: bytes, media_type: str) -> bytes:
    signatures = {
        'image/jpeg': raw.startswith(b'\xff\xd8\xff'),
        'image/png': raw.startswith(b'\x89PNG\r\n\x1a\n'),
        'image/webp': raw[:4] == b'RIFF' and raw[8:12] == b'WEBP',
    }
    if not signatures.get(media_type):
        raise HTTPException(415, 'JPG, PNG, WebP 사진만 첨부할 수 있습니다. 파일 형식을 확인해 주세요.')
    try:
        with Image.open(BytesIO(raw), formats=[FORMATS[media_type]]) as image:
            if image.width * image.height > MAX_PIXELS or getattr(image, 'n_frames', 1) != 1:
                raise HTTPException(422, '2,400만 픽셀 이하의 정지 사진만 첨부할 수 있습니다.')
            image.load()
            upright = ImageOps.exif_transpose(image)
            # Conversion may retain Image.info. Explicitly discard it before encoding, including all EXIF/XMP/ICC/text.
            alpha = 'A' in upright.getbands() or 'transparency' in upright.info
            clean = upright.convert('RGBA' if alpha and media_type != 'image/jpeg' else 'RGB')
            clean.info.clear()
            return _encode(clean, media_type)
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError, OverflowError) as error:
        raise HTTPException(422, '사진을 읽을 수 없습니다. 정상적인 이미지 파일을 선택해 주세요.') from error


def _scope(connection, session, number, *, upload=False, lock=False):
    company = access_company(connection, session)
    staff = session.user.role == 'admin'
    row = connection.execute(
        'SELECT created_by,status FROM service_request WHERE id=%s AND (%s OR company_id=%s)'
        + (' FOR UPDATE' if lock else ''), (number, staff, company)).fetchone()
    if not row or (upload and row[0] != session.user.id):
        raise RequestNotFound()
    return row[1]


def _can_write(connection, number, slot, session, *, lock=False):
    status = _scope(connection, session, number, upload=True, lock=lock)
    if connection.execute('SELECT 1 FROM service_request_photo WHERE request_id=%s AND slot=%s',
                          (number, slot)).fetchone():
        return False  # a successful upload whose HTTP response was lost can be retried safely
    if status == '종결':
        raise workflow.InvalidState()
    return True


def _check_upload(number, slot, session):
    with request_database() as connection:
        return _can_write(connection, number, slot, session)


def _store(number, slot, session, media_type, raw):
    image = sanitize(raw, media_type)
    with request_database() as connection:
        if _can_write(connection, number, slot, session, lock=True):
            connection.execute('INSERT INTO service_request_photo (request_id,slot,media_type,data) VALUES (%s,%s,%s,%s)',
                               (number, slot, media_type, image))


@router.put('/{identity}/photos/{slot}', status_code=204)
async def upload_photo(identity: str, slot: Slot, request: Request,
                       session: SessionInfo = Depends(require_customer_csrf)):
    number = request_number(identity)
    if not await run_in_threadpool(_check_upload, number, slot, session):
        return Response(status_code=204)
    media_type = request.headers.get('content-type', '').lower()
    if media_type not in FORMATS:
        raise HTTPException(415, 'JPG, PNG, WebP 사진만 첨부할 수 있습니다.')
    length = request.headers.get('content-length')
    if length is not None and (not length.isdecimal() or len(length) > 10 or int(length) > MAX_BYTES):
        raise _size_error()
    body = bytearray()
    async for block in request.stream():
        if len(body) + len(block) > MAX_BYTES:
            raise _size_error()
        body.extend(block)
    await run_in_threadpool(_store, number, slot, session, media_type, bytes(body))
    return Response(status_code=204)


@router.get('/{identity}/photos')
def list_photos(identity: str, session: SessionInfo = Depends(require_operator)):
    number = request_number(identity)
    with request_database() as connection:
        _scope(connection, session, number)
        rows = connection.execute('SELECT slot FROM service_request_photo WHERE request_id=%s ORDER BY slot', (number,))
        return {'photos': [slot for (slot,) in rows]}


@router.get('/{identity}/photos/{slot}')
def read_photo(identity: str, slot: Slot, session: SessionInfo = Depends(require_user)):
    number = request_number(identity)
    with request_database() as connection:
        _scope(connection, session, number)
        row = connection.execute('SELECT media_type,data FROM service_request_photo WHERE request_id=%s AND slot=%s',
                                 (number, slot)).fetchone()
        if not row:
            raise RequestNotFound()
    return Response(content=row[1], media_type=row[0], headers={
        'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff',
        'Cross-Origin-Resource-Policy': 'same-origin',
    })
