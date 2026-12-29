import hashlib
import io

import pytest
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from inspections.images import InvalidPhoto, clean_photo
from inspections.models import Inspection, Item, Photo
from inspections.services import add_item, add_photo, update_item

HTMX = {"HX-Request": "true"}
SINK = {"room": "Kitchen", "name": "Sink", "condition": "good", "note": ""}


def stored_files():
    try:
        return default_storage.listdir("photos")[1]
    except FileNotFoundError:
        return []


# Items


def test_landlord_sees_what_the_tenant_added(client_for, inspection, tenant, landlord):
    url = reverse("item-create", args=[inspection.pk])
    assert client_for(tenant).post(url, SINK).status_code == 302
    page = client_for(landlord).get(reverse("inspection-detail", args=[inspection.pk]))
    assert "Sink" in page.content.decode()


def test_htmx_gets_a_fragment(client_for, inspection, tenant):
    response = client_for(tenant).post(
        reverse("item-create", args=[inspection.pk]), SINK, headers=HTMX
    )
    html = response.content.decode()
    assert "Sink" in html and "<html" not in html


def test_room_names_match_regardless_of_case(inspection, item, tenant):
    other = add_item(
        inspection=inspection, user=tenant, room="kitchen", name="Hob", condition="worn"
    )
    assert other.room == "Kitchen"


def test_duplicate_item_is_explained(client_for, item, tenant):
    response = client_for(tenant).post(
        reverse("item-create", args=[item.inspection_id]), {**SINK, "name": "SINK"}, headers=HTMX
    )
    assert response.status_code == 422
    assert "already has" in response.content.decode()
    assert Item.objects.count() == 1


def test_item_can_be_updated(client_for, item, landlord):
    response = client_for(landlord).post(
        reverse("item-update", args=[item.pk]),
        {"condition": "damaged", "note": "Chip", "version": 1},
    )
    assert response.status_code == 302
    item.refresh_from_db()
    assert (item.condition, item.note) == ("damaged", "Chip")


def test_edit_from_an_outdated_page_is_refused(client_for, item, tenant, landlord):
    url = reverse("item-update", args=[item.pk])
    first = {"condition": "worn", "note": "", "version": 1}
    second = {"condition": "good", "note": "Looks fine", "version": 1}
    response = client_for(tenant).post(url, first, headers=HTMX)
    assert 'value="2"' in response.content.decode(), "the page needs the new version to go on"
    response = client_for(landlord).post(url, second, headers=HTMX)
    assert response.status_code == 409
    assert "changed by someone else" in response.content.decode()
    item.refresh_from_db()
    assert (item.condition, item.note) == ("worn", "")


@pytest.mark.django_db(transaction=True)
def test_only_one_of_two_simultaneous_edits_wins(run_together, item, tenant, landlord):
    results = run_together(
        lambda: update_item(item=item, user=tenant, version=1, condition="worn", note="A"),
        lambda: update_item(item=item, user=landlord, version=1, condition="damaged", note="B"),
    )
    assert sorted(type(result).__name__ for result in results) == ["Item", "StaleItem"]


def test_unknown_condition_is_refused(client_for, item, tenant):
    response = client_for(tenant).post(
        reverse("item-update", args=[item.pk]), {"condition": "haunted", "note": "", "version": 1}
    )
    assert response.status_code == 422


def test_notes_are_escaped(client_for, item, tenant):
    Item.objects.update(note="<script>alert(1)</script>")
    page = client_for(tenant).get(reverse("inspection-detail", args=[item.inspection_id]))
    assert "<script>alert(1)" not in page.content.decode()


@pytest.mark.parametrize("status", ["submitted", "signed"])
def test_only_drafts_can_change(client_for, item, tenant, make_image, status):
    photo = add_photo(item=item, upload=make_image(), user=tenant)
    Inspection.objects.update(status=status)
    client = client_for(tenant)
    edit = {"condition": "worn", "note": "", "version": 1}
    responses = [
        client.post(url, data, headers=HTMX)
        for url, data in [
            (reverse("item-create", args=[item.inspection_id]), {**SINK, "name": "Hob"}),
            (reverse("item-update", args=[item.pk]), edit),
            (reverse("item-delete", args=[item.pk]), {}),
            (reverse("photo-create", args=[item.pk]), {"photo": make_image()}),
            (reverse("photo-delete", args=[photo.pk]), {}),
        ]
    ]
    assert [response.status_code for response in responses] == [409] * 5
    assert Item.objects.get().condition == "good"
    assert Photo.objects.count() == 1
    assert len(stored_files()) == 1, "a refused upload must not leave a file behind"


# Photos


def test_hash_covers_the_stored_and_served_bytes(client_for, item, tenant, make_image):
    response = client_for(tenant).post(
        reverse("photo-create", args=[item.pk]), {"photo": make_image()}, headers=HTMX
    )
    assert response.status_code == 200
    photo = Photo.objects.get()
    with photo.file.open("rb") as stored:
        content = stored.read()
    assert photo.sha256 == hashlib.sha256(content).hexdigest()
    assert photo.uploaded_by == tenant

    served = client_for(tenant).get(reverse("photo-file", args=[photo.pk]))
    assert b"".join(served.streaming_content) == content
    assert served["Content-Type"] == "image/jpeg"
    assert "private" in served["Cache-Control"]


def test_all_metadata_is_removed(make_image):
    exif = Image.Exif()
    exif[0x010F] = "SecretCameraMaker"
    exif.get_ifd(0x8825)[1] = "N"
    exif.get_ifd(0x8825)[2] = (28.0, 36.0, 50.0)
    upload = make_image(exif=exif, comment=b"SecretComment", xmp=b"SecretXmp")
    original = upload.read()
    assert all(secret in original for secret in (b"SecretCamera", b"SecretComment", b"SecretXmp"))
    upload.seek(0)

    cleaned = clean_photo(upload)
    assert b"Secret" not in cleaned
    with Image.open(io.BytesIO(cleaned)) as image:
        assert not image.getexif()


def test_rotation_is_applied_before_exif_is_dropped(make_image):
    exif = Image.Exif()
    exif[0x0112] = 6
    with Image.open(io.BytesIO(clean_photo(make_image(size=(40, 30), exif=exif)))) as image:
        assert image.size == (30, 40)


@pytest.mark.parametrize(
    ("format", "mode"),
    [("PNG", "RGBA"), ("PNG", "L"), ("WEBP", "RGB"), ("JPEG", "CMYK"), ("MPO", "RGB")],
)
def test_supported_formats_become_jpeg(make_image, format, mode):
    colour = {"L": 90}.get(mode, "red")
    output = io.BytesIO()
    Image.new(mode, (20, 20), colour).save(output, format)
    cleaned = clean_photo(SimpleUploadedFile("photo", output.getvalue()))
    with Image.open(io.BytesIO(cleaned)) as image:
        assert (image.format, image.mode) == ("JPEG", "RGB")


@pytest.mark.parametrize("content", [b"", b"<script>alert(1)</script>", b"\xff\xd8\xff not a jpeg"])
def test_non_images_are_refused_whatever_their_name(content):
    with pytest.raises(InvalidPhoto):
        clean_photo(SimpleUploadedFile("photo.jpg", content, content_type="image/jpeg"))


def test_truncated_and_unsupported_images_are_refused(make_image):
    whole = make_image(size=(400, 400)).read()
    with pytest.raises(InvalidPhoto):
        clean_photo(SimpleUploadedFile("photo.jpg", whole[: len(whole) // 2]))
    with pytest.raises(InvalidPhoto):
        clean_photo(make_image(format="GIF"))


def test_size_limits(settings, make_image):
    settings.PHOTO_MAX_PIXELS = 100
    with pytest.raises(InvalidPhoto, match="pixels"):
        clean_photo(make_image())
    settings.PHOTO_MAX_BYTES = 10
    with pytest.raises(InvalidPhoto, match="smaller"):
        clean_photo(make_image())


def test_refused_upload_is_explained_and_stores_nothing(client_for, item, tenant):
    response = client_for(tenant).post(
        reverse("photo-create", args=[item.pk]),
        {"photo": SimpleUploadedFile("photo.jpg", b"nope")},
        headers=HTMX,
    )
    assert response.status_code == 422
    assert "not a readable" in response.content.decode()
    assert not Photo.objects.exists()
    assert not stored_files()


def test_photo_count_is_limited(settings, item, tenant, make_image):
    settings.PHOTO_MAX_PER_ITEM = 1
    add_photo(item=item, upload=make_image(), user=tenant)
    with pytest.raises(InvalidPhoto):
        add_photo(item=item, upload=make_image(), user=tenant)
    assert len(stored_files()) == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("route", ["photo-delete", "item-delete"])
def test_deleting_removes_the_file(client_for, item, tenant, make_image, route):
    photo = add_photo(item=item, upload=make_image(), user=tenant)
    target = photo if route == "photo-delete" else item
    client_for(tenant).post(reverse(route, args=[target.pk]))
    assert not Photo.objects.exists()
    assert not stored_files()


def test_missing_file_is_a_404(client_for, item, tenant, make_image):
    photo = add_photo(item=item, upload=make_image(), user=tenant)
    photo.file.storage.delete(photo.file.name)
    assert client_for(tenant).get(reverse("photo-file", args=[photo.pk])).status_code == 404
