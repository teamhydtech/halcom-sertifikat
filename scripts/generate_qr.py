#!/usr/bin/env python3
"""Generator QR Code massal untuk sertifikat magang Halcom (Padang, Jakarta, Batam).

Membaca data penerima dari data/certificates.json, lalu membuat satu file PNG
beresolusi tinggi per sertifikat di folder output_qr/ dengan nama:
    {id}_{nama_slug}.png

Cara pakai (dari root folder proyek):
    pip install -r requirements.txt
    python scripts/generate_qr.py
"""

from __future__ import annotations

import json
import re
import shutil
import unicodedata
from pathlib import Path
from urllib.parse import quote

import qrcode
from qrcode.constants import ERROR_CORRECT_H

# ---------------------------------------------------------------------------
# KONFIGURASI
# ---------------------------------------------------------------------------

# Base URL halaman verifikasi.
# GANTI dengan domain final sebelum QR dicetak/dibagikan. ID sertifikat otomatis
# ditambahkan di belakangnya, contoh:
#   https://verify.halcompadang.com/?id=024-HC-PDG-XII-2026
BASE_URL = "https://teamhydtech.github.io/halcom-sertifikat/?id="

# Ukuran & kualitas QR: modul besar (box_size=10) + koreksi error tingkat H
# (tahan hingga ~30% bagian QR tertutup/rusak) + border 2 modul.
BOX_SIZE = 10
BORDER = 2
ERROR_CORRECTION = ERROR_CORRECT_H

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT_DIR / "data" / "certificates.json"
PUBLIC_DATA_FILE = ROOT_DIR / "public" / "data" / "certificates.json"
OUTPUT_DIR = ROOT_DIR / "output_qr"

LINE = "-" * 60


def slugify(text: str) -> str:
    """Ubah nama menjadi slug ramah nama file, mis. 'BELFA JENI FERLI' -> 'belfa-jeni-ferli'."""
    text = unicodedata.normalize("NFKD", str(text or ""))
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-") or "tanpa-nama"


def safe_id(cert_id: str) -> str:
    """Bersihkan ID agar aman dipakai sebagai bagian nama file."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", cert_id).strip("-.")
    return cleaned or "tanpa-id"


def load_certificates(path: Path) -> list[dict]:
    """Baca file JSON sertifikat dan pastikan isinya berupa list."""
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, list):
        raise ValueError("Isi data/certificates.json harus berupa array of objects.")
    return data


def build_verification_url(cert_id: str) -> str:
    """Gabungkan BASE_URL dengan ID sertifikat yang sudah di-encode."""
    return f"{BASE_URL}{quote(cert_id, safe='')}"


def generate_qr_png(url: str, destination: Path) -> None:
    """Buat QR Code hitam-putih beresolusi tinggi lalu simpan sebagai PNG."""
    qr = qrcode.QRCode(
        error_correction=ERROR_CORRECTION,
        box_size=BOX_SIZE,
        border=BORDER,
    )
    qr.add_data(url)
    qr.make(fit=True)

    image = qr.make_image(fill_color="black", back_color="white")
    image.save(destination)


def sync_public_data() -> Path:
    """Salin data/certificates.json ke public/data/ agar folder public/ siap di-deploy."""
    PUBLIC_DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(DATA_FILE, PUBLIC_DATA_FILE)
    return PUBLIC_DATA_FILE


def main() -> int:
    print(LINE)
    print("  QR Code Generator - Sertifikat Magang Halcom")
    print(LINE)

    if not DATA_FILE.is_file():
        print(f"  [GAGAL] File data tidak ditemukan: {DATA_FILE}")
        return 1

    if not BASE_URL.endswith("="):
        print("  [PERINGATAN] BASE_URL biasanya diakhiri '?id=' atau '=' sejenis.")

    try:
        certificates = load_certificates(DATA_FILE)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"  [GAGAL] Tidak bisa membaca data sertifikat: {exc}")
        return 1

    print(f"  Base URL : {BASE_URL}")
    print(f"  Sumber   : {DATA_FILE}")
    print(f"  Output   : {OUTPUT_DIR}")
    print()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    seen_ids: set[str] = set()
    created: list[str] = []
    skipped: list[str] = []
    total = len(certificates)

    for index, cert in enumerate(certificates, start=1):
        if not isinstance(cert, dict):
            skipped.append(f"entri #{index}: bukan object")
            continue

        cert_id = str(cert.get("id") or "").strip()
        if not cert_id:
            skipped.append(f"entri #{index}: field 'id' kosong")
            continue

        key = cert_id.upper()
        if key in seen_ids:
            skipped.append(f"entri #{index}: ID duplikat '{cert_id}'")
            continue
        seen_ids.add(key)

        filename = f"{safe_id(cert_id)}_{slugify(cert.get('nama', ''))}.png"
        destination = OUTPUT_DIR / filename
        url = build_verification_url(cert_id)

        try:
            generate_qr_png(url, destination)
        except Exception as exc:  # noqa: BLE001 - laporkan entri gagal, lanjut ke berikutnya
            skipped.append(f"{cert_id}: gagal membuat QR ({exc})")
            continue

        created.append(filename)
        print(f"  [{len(created)}/{total}] {cert_id}")
        print(f"        -> {filename}")

    print()
    print(LINE)

    if skipped:
        print("  Entri yang dilewati:")
        for reason in skipped:
            print(f"    - {reason}")

    print(f"  Selesai: {len(created)} dari {total} QR Code berhasil dibuat.")
    print(f"  Lokasi : {OUTPUT_DIR}")

    if created:
        try:
            synced_to = sync_public_data()
            print(f"  Sinkron: data publik diperbarui di {synced_to}")
        except OSError as exc:
            print(f"  [PERINGATAN] Gagal menyalin data ke public/data: {exc}")
            print("               Salin manual data/certificates.json ke public/data/ saat deploy.")

    print(LINE)

    if not created:
        print("  [GAGAL] Tidak ada QR Code yang dibuat. Periksa isi data/certificates.json.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
