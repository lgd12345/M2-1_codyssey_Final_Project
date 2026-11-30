"""Private photo storage and uploads; run with scripts/test_isolated.py."""
from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image

from app.main import app
from app.service_requests.photos import MAX_BYTES
from test_service_analysis_api import Runner, start, use_runner  # noqa: F401
from test_service_requests_api import BASE, body, setup, pytestmark  # noqa: F401


def submit(clients, equipment):
    response = clients['alice'].post(BASE, json=body(equipment[0]))
    assert response.status_code == 201
    return f"{BASE}/{response.json()['id']}"


def image_bytes(format='JPEG', color='red'):
    exif = Image.Exif()
    exif[274] = 6  # rotate by 90 degrees; the encoder must bake orientation in before removing it
    exif[315] = 'PRIVATE-EXIF-ARTIST'
    with BytesIO() as buffer:
        Image.new('RGB', (17, 10), color).save(buffer, format=format, exif=exif)
        return buffer.getvalue()


def send(client, path, content, mime='image/jpeg'):
    return client.put(path, content=content, headers={'Content-Type': mime})


def test_three_formats_are_sanitized_and_stored_for_the_correct_request(setup, use_runner):
    clients, equipment = setup
    runner = use_runner(Runner())
    path = submit(clients, equipment)
    alice, staff = clients['alice'], clients['staff']
    assert staff.get(path + '/photos').json() == {'photos': []}
    for index, (format, kind) in enumerate((('JPEG', 'jpeg'), ('PNG', 'png'), ('WEBP', 'webp')), 1):
        url = f'{path}/photos/{index}'
        raw = image_bytes(format)
        assert b'PRIVATE-EXIF-ARTIST' in raw
        assert send(alice, url, raw, f'image/{kind}').status_code == 204
        with TestClient(app, cookies=staff.cookies) as fresh:
            photo = fresh.get(url)
        assert photo.status_code == 200 and photo.headers['content-type'] == f'image/{kind}'
        assert 'no-store' in photo.headers['cache-control'] and photo.headers['x-content-type-options'] == 'nosniff'
        assert b'PRIVATE-EXIF-ARTIST' not in photo.content
        with Image.open(BytesIO(photo.content)) as decoded:
            assert decoded.format == format and decoded.size == (10, 17) and not decoded.getexif()
    assert staff.get(path + '/photos').json() == {'photos': [1, 2, 3]}
    assert send(alice, path + '/photos/4', image_bytes()).status_code == 422
    assert 'photos' not in alice.get(path).json() and 'photos' not in staff.get(BASE).json()['requests'][0]
    assert start(clients, path.split('/')[-1]).status_code == 202
    assert set(runner.inputs[0]) == {'message', 'reason', 'alarm_numbers', 'machine'}


def test_bad_types_corrupt_files_and_oversize_payloads_do_not_create_photos(setup):
    clients, equipment = setup
    path = submit(clients, equipment)
    alice, slot = clients['alice'], path + '/photos/1'
    assert send(alice, slot, b'<svg></svg>', 'image/svg+xml').status_code == 415
    assert send(alice, slot, image_bytes('PNG')).status_code == 415
    assert send(alice, slot, b'\xff\xd8\xff' + b'garbage').status_code == 422
    assert send(alice, slot, b'x' * (MAX_BYTES + 1)).status_code == 413
    # A streaming request without a Content-Length is stopped at the same cap.
    chunks = (b'x' * (1024 * 1024) for _ in range(6))
    assert send(alice, slot, chunks).status_code == 413
    assert clients['staff'].get(path + '/photos').json() == {'photos': []}
    assert alice.get(path).status_code == 200  # filing is independent of uploads


def test_photo_privacy_csrf_and_retry_only_update_allowed_slots(setup, use_runner):
    clients, equipment = setup
    use_runner(Runner())
    path = submit(clients, equipment)
    alice, staff = clients['alice'], clients['staff']
    slot = path + '/photos/1'
    raw = image_bytes()
    with TestClient(app) as guest:
        assert guest.get(slot).status_code == 401
        assert send(guest, slot, raw).status_code == 401
    with TestClient(app, cookies=alice.cookies) as no_csrf:
        assert send(no_csrf, slot, raw).status_code == 403
    assert send(staff, slot, raw).status_code == 403
    for who in ('colleague', 'bob'):
        assert send(clients[who], slot, raw).status_code == 404
    assert send(alice, slot, raw).status_code == 204
    first = staff.get(slot).content
    assert send(alice, slot, image_bytes(color='blue')).status_code == 204
    assert staff.get(slot).content == first  # a retried upload never overwrites a saved image
    assert clients['colleague'].get(slot).status_code == 200
    assert clients['bob'].get(slot).status_code == 404
    assert alice.get(path + '/photos').status_code == 403  # only the operator UI enumerates photos
    assert clients['unassigned'].get(slot).status_code == 403
    assert start(clients, path.split('/')[-1]).status_code == 202
    assert staff.post(path + '/resolution', json={'note': '완료'}).status_code == 200
    assert send(alice, path + '/photos/2', raw).status_code == 409
    assert send(alice, slot, raw).status_code == 204  # replay remains idempotent after closure
