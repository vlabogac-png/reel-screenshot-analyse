from __future__ import annotations

import csv
import io

from PIL import Image, ImageDraw


def _make_image_bytes(fmt: str = "JPEG", text: str | None = "HOOK") -> bytes:
    image = Image.new("RGB", (1080, 1920), color=(245, 245, 245))
    if text:
        drawer = ImageDraw.Draw(image)
        drawer.text((80, 220), text, fill=(0, 0, 0))
    buffer = io.BytesIO()
    image.save(buffer, format=fmt)
    return buffer.getvalue()


def _parse_csv(text: str) -> tuple[list[str], list[dict[str, str]]]:
    sample = text[:2048]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=[",", ";", "\t", "|"])
    except csv.Error:
        dialect = csv.excel

    reader = csv.DictReader(io.StringIO(text, newline=""), dialect=dialect)
    rows = list(reader)
    return list(reader.fieldnames or []), rows


def test_csv_enrich_adds_description_column(client):
    input_csv = "Datei,Titel\nIMG_1.JPG,Clip A\nIMG_2.JPG,Clip B\n"
    response = client.post(
        "/api/v1/csv/enrich",
        data={
            "filename_column": "Datei",
            "description_column": "Beschreibung",
            "language": "de",
            "overwrite": "false",
        },
        files=[
            ("csv_file", ("input.csv", input_csv.encode("utf-8"), "text/csv")),
            ("image_files", ("IMG_1.JPG", _make_image_bytes("JPEG", "A"), "image/jpeg")),
            ("image_files", ("IMG_2.JPG", _make_image_bytes("JPEG", "B"), "image/jpeg")),
        ],
        headers={"x-user-id": "tester-1"},
    )

    assert response.status_code == 200
    assert "attachment; filename=\"input_enriched.csv\"" in response.headers.get("content-disposition", "")
    assert response.headers.get("content-type", "").startswith("text/csv")

    output_text = response.content.decode("utf-8-sig")
    fieldnames, rows = _parse_csv(output_text)
    assert "Beschreibung" in fieldnames
    assert len(rows) == 2
    assert rows[0]["Beschreibung"]
    assert rows[1]["Beschreibung"]


def test_csv_enrich_preserves_existing_description_without_overwrite(client):
    input_csv = "Datei,Beschreibung\nIMG_1.JPG,Bereits vorhanden\n"
    response = client.post(
        "/api/v1/csv/enrich",
        data={
            "filename_column": "Datei",
            "description_column": "Beschreibung",
            "language": "de",
            "overwrite": "false",
        },
        files=[
            ("csv_file", ("input.csv", input_csv.encode("utf-8"), "text/csv")),
            ("image_files", ("IMG_1.JPG", _make_image_bytes("JPEG", "A"), "image/jpeg")),
        ],
        headers={"x-user-id": "tester-1"},
    )

    assert response.status_code == 200
    output_text = response.content.decode("utf-8-sig")
    _, rows = _parse_csv(output_text)
    assert rows[0]["Beschreibung"] == "Bereits vorhanden"


def test_csv_enrich_returns_422_when_filename_column_missing(client):
    input_csv = "File,Title\nIMG_1.JPG,Clip A\n"
    response = client.post(
        "/api/v1/csv/enrich",
        data={
            "filename_column": "Datei",
            "description_column": "Beschreibung",
            "language": "de",
        },
        files=[
            ("csv_file", ("input.csv", input_csv.encode("utf-8"), "text/csv")),
            ("image_files", ("IMG_1.JPG", _make_image_bytes("JPEG", "A"), "image/jpeg")),
        ],
        headers={"x-user-id": "tester-1"},
    )
    assert response.status_code == 422


def test_csv_enrich_preserves_semicolon_delimiter(client):
    input_csv = "Datei;Titel\nIMG_1.JPG;Clip A\n"
    response = client.post(
        "/api/v1/csv/enrich",
        data={
            "filename_column": "Datei",
            "description_column": "Beschreibung",
            "language": "de",
        },
        files=[
            ("csv_file", ("input.csv", input_csv.encode("utf-8"), "text/csv")),
            ("image_files", ("IMG_1.JPG", _make_image_bytes("JPEG", "A"), "image/jpeg")),
        ],
        headers={"x-user-id": "tester-1"},
    )

    assert response.status_code == 200
    output_text = response.content.decode("utf-8-sig")
    # Delimiter should remain semicolon.
    assert "Datei;Titel;Beschreibung" in output_text.splitlines()[0]
