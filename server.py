#!/usr/bin/env python3
"""Server aplikasi + API panel admin Sertifikat Magang Halcom.

Menjalankan situs verifikasi statis (folder public/) sekaligus API untuk:
  - konfigurasi 3 cabang (Padang, Jakarta, Batam)
  - penomoran sertifikat otomatis per cabang
  - tambah sertifikat satuan & import CSV/XLSX
  - generate gambar sertifikat (PNG + ZIP)

Cara pakai:
    pip install -r requirements.txt
    python server.py
Lalu buka http://127.0.0.1:8000/ (verifikasi) dan /admin.html (panel admin).
"""

from __future__ import annotations

import argparse
import base64
import csv
import hmac
import io
import json
import os
import re
import sys
import threading
import traceback
import unicodedata
import zipfile
from datetime import date, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

try:
    import qrcode
    from qrcode.constants import ERROR_CORRECT_H
    from PIL import Image, ImageDraw, ImageFont
except ImportError as exc:  # pragma: no cover
    raise SystemExit("Dependensi belum terpasang. Jalankan: pip install -r requirements.txt") from exc


# ---------------------------------------------------------------------------
# KONFIGURASI CABANG
# ---------------------------------------------------------------------------
# Ubah nilai di sini bila kode cabang / entitas PT berubah. Penomoran urut
# dihitung terpisah untuk setiap key cabang di bawah ini.
BRANCH_CONFIG = {
    "padang": {
        "nama_cabang": "Halcom Padang",
        "entitas": "PT Halcom Inovasi Teknologi",
        "kode": "HC-PDG",  # bisa juga "HIT-PDG" sesuai kebijakan penomoran
        "kota": "Padang",
        "penandatangan_default": "Manajemen Halcom Padang",
        "alamat": "Auditorium Universitas Negeri Padang, Jl. Prof. Dr. Hamka, Air Tawar Bar., Kec. Padang Utara, Kota Padang, Sumatera Barat 25173",
        "location_include_entity": False,
    },
    "jakarta": {
        "nama_cabang": "Halcom Jakarta",
        "entitas": "PT Halcom Inovasi Teknologi",
        "kode": "HIT-JKT",
        "kota": "Jakarta",
        "penandatangan_default": "Manajemen Halcom Jakarta",
        "alamat": "Palma Tower, 20th Floor, Unit 2005, Jl. R.A. Kartini II-S Kav. 6, Pondok Pinang, Kebayoran Lama, Jakarta Selatan 12310",
        "location_include_entity": False,
    },
    "batam": {
        "nama_cabang": "Halcom Batam",
        "entitas": "PT Halcom Integrated Solution",
        "kode": "HIS-BTM",
        "kota": "Batam",
        "penandatangan_default": "Manajemen Halcom Batam",
        "alamat": "The Central Business Sukajadi, Blok B2 No. 03A, Sukajadi, Batam Kota, Batam, Kepulauan Riau 29444",
        "location_include_entity": False,
    },
}
BRANCH_ORDER = tuple(BRANCH_CONFIG.keys())

# ---------------------------------------------------------------------------
# TIPE SERTIFIKAT
# ---------------------------------------------------------------------------
# Tiga tipe resmi dengan kode penomoran masing-masing. Counter dihitung
# terpisah per (cabang, certificate_type). Template WebP disimpan lossless
# di folder assets/; PNG sumber tetap dipertahankan sebagai fallback.
CERT_TYPES = {
    "internship": {
        "kode": "INT",
        "label": "Internship",
        "nama": "Sertifikat Magang",
        "default_jenis": "Internship Program",
        "template": "template_sertifikat.webp",
        "template_fallbacks": ("template_sertifikat.webp", "template_sertifikat.png"),
        "english_title": "Certificate of Internship",
    },
    "employment": {
        "kode": "EMP",
        "label": "Employment",
        "nama": "Sertifikat Kerja",
        "default_jenis": "Employment",
        "template": "template_employment.webp",
        "template_fallbacks": ("template_employment.webp", "template_employment.png"),
        "english_title": "Certificate of Employment",
    },
    "training": {
        "kode": "TRN",
        "label": "Training",
        "nama": "Sertifikat Pelatihan",
        "default_jenis": "Training Program",
        "template": "template_training.webp",
        "template_fallbacks": ("template_training.webp", "template_training.png"),
        "english_title": "Certificate of Completion",
    },
}
CERT_TYPE_ORDER = tuple(CERT_TYPES.keys())
DEFAULT_CERT_TYPE = "internship"
CERT_TYPE_ALIASES = {
    "internship": "internship", "intern": "internship", "magang": "internship",
    "int": "internship", "pkl": "internship", "program_magang": "internship",
    "employment": "employment", "employee": "employment", "kerja": "employment",
    "emp": "employment", "work": "employment", "work_experience": "employment",
    "pengalaman_kerja": "employment",
    "training": "training", "pelatihan": "training", "trn": "training",
    "course": "training", "kursus": "training", "program_pelatihan": "training",
}
DEFAULT_JENIS_BY_TYPE = {key: cfg["default_jenis"] for key, cfg in CERT_TYPES.items()}

# ---------------------------------------------------------------------------
# KONSTANTA & PATH
# ---------------------------------------------------------------------------
ROOT_DIR = Path(__file__).resolve().parent
PUBLIC_DIR = ROOT_DIR / "public"
DATA_FILE = ROOT_DIR / "data" / "certificates.json"
PUBLIC_DATA_FILE = PUBLIC_DIR / "data" / "certificates.json"
SETTINGS_FILE = ROOT_DIR / "data" / "settings.json"
CERT_OUTPUT_DIR = ROOT_DIR / "output_sertifikat"

# URL verifikasi yang ditanam di QR Code gambar sertifikat.
# Samakan dengan BASE_URL di scripts/generate_qr.py sebelum dicetak.
BASE_URL = "https://teamhydtech.github.io/halcom-sertifikat/?id="

DEFAULT_JENIS = "Internship Program"
DEFAULT_QR_CAPTION = "SCAN TO VERIFY"
MAX_POSISI_LEN = 100
MAX_DIVISI_LEN = 100
MAX_DURASI_LEN = 60
MAX_JAM = 9999
MAX_QR_CAPTION_LEN = 60
STATUS_OPTIONS = ("VALID", "DICABUT", "KEDALUWARSA")
MAX_BODY_BYTES = 6 * 1024 * 1024  # 6 MB (file import)
MAX_IMPORT_ROWS = 500
MAX_SEQUENCE = 999

# ---------------------------------------------------------------------------
# TEMPLATE & LAYOUT GAMBAR SERTIFIKAT
# ---------------------------------------------------------------------------
# Template Canva "kosongan" (2336 x 1752 px). Semua elemen statis (bingkai,
# logo, judul, kalimat isi, label detail, garis tanggal, dan blok tanda
# tangan lama) berasal dari gambar template; server hanya menempelkan elemen
# dinamis pada koordinat di LAYOUT_CONFIG. Blok tanda tangan lama (logo +
# garis + AUTHORIZED SIGNATORY) ditutup putih lalu diganti blok QR Code.
# Template utama berformat WebP lossless (piksel identik dengan PNG sumber).
ASSETS_DIR = ROOT_DIR / "assets"
TEMPLATE_FILE = ASSETS_DIR / "template_sertifikat.webp"
TEMPLATE_SEARCH_PATHS = (
    TEMPLATE_FILE,
    ASSETS_DIR / "template_sertifikat.png",
    ROOT_DIR / "template_sertifikat.png",
    ROOT_DIR / "tempalte_Sertifikat.png",
)
TEMPLATE_PATHS = {
    "internship": TEMPLATE_SEARCH_PATHS,
    "employment": (
        ASSETS_DIR / "template_employment.webp",
        ASSETS_DIR / "template_employment.png",
        ROOT_DIR / "template_employment.webp",
        ROOT_DIR / "template_employment.png",
    ),
    "training": (
        ASSETS_DIR / "template_training.webp",
        ASSETS_DIR / "template_training.png",
        ROOT_DIR / "template_training.webp",
        ROOT_DIR / "template_training.png",
    ),
}

# Semua koordinat, ukuran font, dan warna elemen dinamis (satuan px pada
# ukuran asli template 2336 x 1752). Ubah nilai di sini untuk menyesuaikan.
LAYOUT_CONFIG = {
    "template_size": (2336, 1752),
    "colors": {
        "navy": "#0B2E59",
        "ink": "#0E2239",
        "muted": "#4A5568",
        "note": "#6B7280",
        "template_text": "#242423",  # warna teks bawaan template
        "white": "#FFFFFF",
    },
    # Baris "REG: {nomor_sertifikat}" di bawah judul, rata kiri sejajar judul.
    "reg": {
        "left_x": 362,  # tinta kiri judul "CERTIFICATE OF INTERNSHIP" = 362
        "top": 548,  # judul berakhir di y 518, beri jarak ~30 px
        "prefix": "REG: ",
        "font": "sans_semibold",
        "font_size": 31,
        "min_font_size": 20,
        "max_width": 1460,
        "color": "#4A5568",
    },
    # Kalibrasi vertikal -46 px: seluruh blok konten di bawah REG (kalimat
    # "This is to certify that", nama, garis pemisah, kalimat selesai, label
    # detail, apresiasi, garis/label DATE) diambil dari piksel template lalu
    # ditempel ulang lebih ke atas. File template tidak diubah; logo, judul,
    # dan bingkai tetap di posisi aslinya. `bands` = area sumber di template
    # yang ditutup putih lalu disalin ke y + offset_y. Label detail dan
    # apresiasi hanya disalin untuk layout 4 baris; layout 5 baris (`posisi`
    # terisi) menggambar ulang keduanya secara dinamis.
    "static_shift": {
        "offset_y": -46,
        "bands": {
            "this_is": (350, 676, 650, 727),
            "name_line": (350, 846, 1800, 862),
            "completed": (350, 879, 1210, 929),
            "detail_labels": (345, 960, 595, 1210),
            "appreciation": (345, 1278, 1610, 1340),
            "date_line": (350, 1494, 908, 1509),
            "date_label": (350, 1520, 445, 1554),
        },
    },
    # Nama penerima: rata kiri di atas garis pemisah (garis baru y 807-809).
    "nama": {
        "left_x": 362,
        "zone_top": 692,  # di bawah "This is to certify that" (bawah 671)
        "zone_bottom": 786,  # tinta bawah nama, ~21 px di atas garis (807)
        "max_width": 1360,  # garis pemisah x 360..1794 (lebar 1434)
        "font": "sans_bold",
        "font_size": 62,
        "single_line_min_size": 44,  # di bawah ini lebih rapi dipecah 2 baris
        "multiline_min_size": 28,
        "max_lines": 2,
        "line_gap_ratio": 0.12,
        "color": "#0B2E59",
    },
    # Nilai di sebelah kanan titik dua (:): Program, Period, Location, Address.
    "detail": {
        "left_x": 602,  # titik dua berakhir di x ~577, beri jarak 25 px
        "max_width": 1560,  # batas kanan 2162 (bingkai dalam x ~2230)
        "font": "sans_semibold",
        "font_size": 29,
        "min_font_size": 19,
        "color": "#0B2E59",
        "row_program_center_y": 942,  # label Program y 928-958
        "row_period_center_y": 1005,  # label Period y 993-1017
        "row_location_center_y": 1070,  # label Location y 1058-1081
        "row_address_center_y": 1131,  # label Address y 1119-1143
        "period_format": "{mulai} – {selesai}",
        "location_max_width": 1080,  # word-wrap maksimal 2 baris
        "location_max_lines": 2,
        "location_gap": 8,  # jarak antar baris Location (px)
        "address_max_width": 1080,  # word-wrap maksimal 2 baris
        "address_max_lines": 2,
        "address_gap": 8,  # jarak antar baris alamat (px)
    },
    # Khusus saat field opsional `posisi` terisi: blok detail menjadi 5 baris
    # (Program, Position, Period, Location, Address). Label statis keempat
    # baris + kalimat apresiasi ditutup putih lalu digambar ulang lebih rapat
    # agar tidak menabrak garis nama, area DATE, maupun blok QR.
    "posisi": {
        "label_x": 365,  # sama dengan label statis template
        # Satu-satunya koordinat X titik dua: pusat tinta di x 575 sehingga
        # kelima baris (termasuk Address) selalu jatuh di piksel x 574..576.
        "colon_x": 575,
        "label_font": "sans",
        "label_font_size": 30,
        "label_color": "#0A0A0A",
        "label_cover": (345, 960, 595, 1210),  # area label+colon statis yang ditutup
        "value_min_font_size": 12,  # teks posisi sangat panjang tetap muat 1 baris (maks. 100 karakter)
        "rows": {  # titik tengah tinta tiap baris (px)
            "program": 934,
            "position": 990,
            "period": 1046,
            "location": 1102,
            "address": 1160,  # blok alamat 2 baris: ~1129..1191
        },
        "appreciation": {
            "text": "We appreciate your dedication, enthusiasm, and valuable contributions during the program.",
            "left_x": 363,
            "top": 1290,  # tinta 1290..1320 (area DATE mulai 1409)
            "cover": (345, 1278, 1610, 1340),  # menutup kalimat apresiasi statis (asli 1295..1326)
            "font": "sans",
            "font_size": 30,
            "color": "#0A0A0A",
            "max_width": 1400,
        },
    },
    # Kiri bawah: tanggal terbit di atas garis DATE, cabang & entitas di bawah label DATE.
    "tanggal": {
        "left_x": 362,  # garis DATE x 360..897, label DATE x 365..428
        "top": 1409,  # tinta atas tanggal; tinta bawah ~1436 (garis di y 1454)
        "font": "sans_semibold",
        "font_size": 31,
        "min_font_size": 20,
        "max_width": 535,
        "color": "#0B2E59",
        "cabang_top": 1516,  # label DATE berakhir di y 1501
        "cabang_font": "sans_bold",
        "cabang_font_size": 31,
        "cabang_min_font_size": 20,
        "cabang_max_width": 780,
        "cabang_color": "#0B2E59",
        "entitas_top": 1552,
        "entitas_font": "sans",
        "entitas_font_size": 24,
        "entitas_min_font_size": 16,
        "entitas_max_width": 780,
        "entitas_color": "#4A5568",
    },
    # Kanan bawah (pengganti tanda tangan): QR Code polos + caption opsional.
    # QR dibuat dengan quiet zone putih 4 modul (tanpa bingkai kartu abu).
    "qr": {
        "center_x": 1880,
        "top": 1202,
        "max_bottom": 1566,  # bingkai bawah template (sisi dalam) mulai y ~1638
        "box_size": 6,  # modul QR 6 px, tetap tajam tanpa resize
        "border_modules": 4,  # quiet zone putih 4 modul (standar QR)
        # Tetap di koordinat lama: menutup logo+garis+AUTHORIZED SIGNATORY asli
        # (tidak ikut digeser bersama blok konten/QR).
        "signature_cover": (1360, 1330, 2000, 1615),
        "caption_gap": 14,
        "caption_font": "sans_semibold",
        "caption_font_size": 22,
        "caption_min_font_size": 12,
        "caption_color": "#0B2E59",
    },
}

# Layout template Employment (CERTIFICATE OF EMPLOYMENT) dan Training
# (CERTIFICATE OF COMPLETION). Keduanya memakai kalibrasi vertikal yang sama
# (-46 px) dan area QR yang sama dengan template internship; label detail
# digambar ulang secara dinamis karena jumlah/namanya berbeda per tipe.
_SHARED_COLORS = dict(LAYOUT_CONFIG["colors"])
_EMPLOYMENT_BANDS = {
    "this_is": (350, 676, 650, 727),
    "name_line": (350, 846, 1800, 862),
    "completed": (350, 879, 1210, 929),
    "detail_labels": (345, 955, 600, 1235),
    "date_line": (350, 1494, 908, 1509),
    "date_label": (350, 1520, 445, 1554),
}
_TRAINING_BANDS = {
    "this_is": (350, 676, 650, 727),
    "name_line": (350, 846, 1800, 862),
    "completed": (350, 879, 1210, 939),
    "date_line": (350, 1494, 908, 1509),
    "date_label": (350, 1520, 445, 1554),
}
_NEW_TEMPLATE_PASTE = ("this_is", "name_line", "completed", "date_line", "date_label")

EMPLOYMENT_LAYOUT = {
    "template_size": (2336, 1752),
    "colors": dict(_SHARED_COLORS),
    "reg": {**LAYOUT_CONFIG["reg"], "cover": (345, 536, 1600, 584)},
    "static_shift": {"offset_y": -46, "bands": dict(_EMPLOYMENT_BANDS)},
    "paste_bands": _NEW_TEMPLATE_PASTE,
    "nama": dict(LAYOUT_CONFIG["nama"]),
    "detail": {
        "left_x": 602,
        "max_width": 1560,
        "font": "sans_semibold",
        "font_size": 29,
        "min_font_size": 19,
        "color": "#0B2E59",
        "period_format": "{mulai} – {selesai}",
        "location_max_width": 1080,
        "location_max_lines": 2,
        "location_gap": 8,
        "address_max_width": 1080,
        "address_max_lines": 2,
        "address_gap": 8,
    },
    "dynamic_detail": {
        "labels": ["Position", "Division", "Period", "Location", "Address"],
        "row_keys": ["position", "division", "period", "location", "address"],
        "label_x": 365,
        "colon_x": 575,
        "label_font": "sans",
        "label_font_size": 30,
        "label_color": "#0A0A0A",
        "rows": {
            "position": 930,
            "division": 990,
            "period": 1046,
            "location": 1102,
            "address": 1164,
        },
        "wrap_keys": ("location", "address"),
        "top_limit": 918,
        "bottom_limit": 1222,
        "min_font_sizes": {"position": 12, "division": 12},
    },
    "tanggal": dict(LAYOUT_CONFIG["tanggal"]),
    "qr": {
        **LAYOUT_CONFIG["qr"],
        "signature_cover": (1650, 1240, 2130, 1600),
        "cover": (1650, 1240, 2130, 1600),
    },
}

TRAINING_LAYOUT = {
    "template_size": (2336, 1752),
    "colors": dict(_SHARED_COLORS),
    "reg": {**LAYOUT_CONFIG["reg"], "cover": (345, 536, 1600, 584)},
    "static_shift": {"offset_y": -46, "bands": dict(_TRAINING_BANDS)},
    "paste_bands": _NEW_TEMPLATE_PASTE,
    "nama": dict(LAYOUT_CONFIG["nama"]),
    "detail": {
        "left_x": 602,
        "max_width": 1560,
        "font": "sans_semibold",
        "font_size": 29,
        "min_font_size": 19,
        "color": "#0B2E59",
        "period_format": "{mulai} – {selesai}",
        "location_max_width": 1080,
        "location_max_lines": 2,
        "location_gap": 8,
        "address_max_width": 1080,
        "address_max_lines": 2,
        "address_gap": 8,
    },
    "dynamic_detail": {
        "labels": ["Program", "Duration", "Period", "Location", "Address"],
        "row_keys": ["program", "duration", "period", "location", "address"],
        "label_x": 365,
        "colon_x": 575,
        "label_font": "sans",
        "label_font_size": 30,
        "label_color": "#0A0A0A",
        "rows": {
            "program": 934,
            "duration": 990,
            "period": 1046,
            "location": 1102,
            "address": 1160,
        },
        "wrap_keys": ("location", "address"),
        "top_limit": 918,
        "bottom_limit": 1222,
        "min_font_sizes": {"duration": 12},
    },
    "tanggal": dict(LAYOUT_CONFIG["tanggal"]),
    "qr": {
        **LAYOUT_CONFIG["qr"],
        "signature_cover": (1650, 1240, 2130, 1600),
        "cover": (1650, 1240, 2130, 1600),
    },
}

LAYOUT_BY_TYPE = {
    "internship": LAYOUT_CONFIG,
    "employment": EMPLOYMENT_LAYOUT,
    "training": TRAINING_LAYOUT,
}

DATA_LOCK = threading.Lock()

NAMA_BULAN = (
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
)
NAMA_BULAN_INGGRIS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)
ROMAN_MONTHS = ("", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII")

BULAN_ALIASES: dict[str, int] = {}
for _index, _nama in enumerate(NAMA_BULAN, start=1):
    BULAN_ALIASES[_nama.lower()] = _index
    BULAN_ALIASES[_nama[:3].lower()] = _index
BULAN_ALIASES.update({
    "agt": 8, "aug": 8, "august": 8,
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "sep": 9, "sept": 9, "september": 9, "oct": 10, "october": 10,
    "nov": 11, "november": 11, "dec": 12, "december": 12,
})

# Alias header kolom untuk import CSV/Excel (sudah dinormalisasi ke huruf kecil).
HEADER_ALIASES = {
    "nama": "nama", "nama_penerima": "nama", "nama_lengkap": "nama", "name": "nama",
    "certificate_type": "certificate_type", "tipe": "certificate_type",
    "tipe_sertifikat": "certificate_type", "type": "certificate_type",
    "sertifikat_type": "certificate_type", "kategori": "certificate_type",
    "jenis": "jenis", "program": "jenis", "program_jenis": "jenis", "jenis_sertifikat": "jenis",
    "posisi": "posisi", "posisi_magang": "posisi", "position": "posisi", "role": "posisi",
    "jabatan": "posisi",
    "divisi": "divisi", "division": "divisi", "department": "divisi", "departemen": "divisi",
    "durasi": "durasi", "duration": "durasi",
    "jam": "jam", "hours": "jam", "hour": "jam", "total_jam": "jam",
    "periode_mulai": "periode_mulai", "mulai": "periode_mulai", "tanggal_mulai": "periode_mulai",
    "start_date": "periode_mulai", "mulai_kerja": "periode_mulai",
    "periode_selesai": "periode_selesai", "selesai": "periode_selesai",
    "tanggal_selesai": "periode_selesai", "end_date": "periode_selesai",
    "selesai_kerja": "periode_selesai",
    "tanggal_terbit": "tanggal_terbit", "tgl_terbit": "tanggal_terbit",
    "issue_date": "tanggal_terbit", "tanggal": "tanggal_terbit",
    "penandatangan": "penandatangan", "signer": "penandatangan",
    "instansi": "instansi", "institusi": "instansi",
    "status": "status",
    "location_include_entity": "location_include_entity",
    "include_entity": "location_include_entity",
    "tampilkan_entitas": "location_include_entity",
}


# ---------------------------------------------------------------------------
# HELPER TEKS & TANGGAL
# ---------------------------------------------------------------------------

def clean_text(value, label: str, *, required: bool = False, max_len: int = 150,
               uppercase: bool = False) -> str:
    """Rapikan spasi dan validasi panjang teks input."""
    text = re.sub(r"\s+", " ", str(value if value is not None else "")).strip()
    if required and not text:
        raise ValueError(f"{label} wajib diisi.")
    if len(text) > max_len:
        raise ValueError(f"{label} maksimal {max_len} karakter.")
    return text.upper() if (uppercase and text) else text


def slugify(text) -> str:
    """Nama file aman: 'BELFA JENI FERLI' -> 'belfa-jeni-ferli'."""
    text = unicodedata.normalize("NFKD", str(text or ""))
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-") or "tanpa-nama"


def safe_id(cert_id) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", str(cert_id or "")).strip("-.")
    return cleaned or "tanpa-id"


def parse_date(value) -> date:
    """Terima date/datetime, ISO '2026-12-18', '18/12/2026', atau '18 Desember 2026'."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = re.sub(r"\s+", " ", str(value if value is not None else "")).strip()
    if not text:
        raise ValueError("Tanggal wajib diisi.")
    try:
        match = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:[T\s].*)?$", text)
        if match:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        match = re.match(r"^(\d{4})/(\d{1,2})/(\d{1,2})$", text)
        if match:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        match = re.match(r"^(\d{1,2})[./-](\d{1,2})[./-](\d{4})$", text)
        if match:
            return date(int(match.group(3)), int(match.group(2)), int(match.group(1)))
        match = re.match(r"^(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})$", text)
        if match:
            month = BULAN_ALIASES.get(match.group(2).lower())
            if month:
                return date(int(match.group(3)), month, int(match.group(1)))
    except ValueError:
        raise ValueError(f"Tanggal tidak valid: {text!r}.") from None
    raise ValueError(f"Format tanggal tidak dikenali: {text!r}.")


def format_tanggal(value: date) -> str:
    return f"{value.day:02d} {NAMA_BULAN[value.month - 1]} {value.year}"


def format_tanggal_english(value, fallback: str = "") -> str:
    """Ubah tanggal tersimpan ('18 Desember 2026' / '2026-12-18') menjadi 'December 18, 2026'."""
    text = re.sub(r"\s+", " ", str(value if value is not None else "")).strip()
    if not text:
        return fallback
    try:
        parsed = parse_date(text)
    except ValueError:
        return text  # teks bebas yang tidak bisa diurai tetap ditampilkan apa adanya
    return f"{NAMA_BULAN_INGGRIS[parsed.month - 1]} {parsed.day}, {parsed.year}"


def _cell_to_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def normalize_header(value) -> str:
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def normalize_cert_type(value, default: str | None = None) -> str:
    """Normalkan tipe sertifikat (internship/employment/training) + alias umum."""
    text = re.sub(r"\s+", " ", str(value if value is not None else "")).strip().lower()
    if not text:
        if default is not None:
            return default
        raise ValueError("Tipe sertifikat wajib diisi.")
    key = CERT_TYPE_ALIASES.get(text.replace("-", "_").replace(" ", "_"))
    if key is None:
        raise ValueError(
            f"Tipe sertifikat tidak dikenal: {value!r}. Pilihan: {', '.join(CERT_TYPE_ORDER)}."
        )
    return key


def cert_type_key(cert: dict) -> str:
    """Tipe efektif sebuah sertifikat; data lama tanpa field = internship."""
    if not isinstance(cert, dict):
        return DEFAULT_CERT_TYPE
    raw = cert.get("certificate_type")
    if str(raw or "").strip():
        try:
            return normalize_cert_type(raw)
        except ValueError:
            pass
    # Inferensi dari kode pada nomor/ID (mis. 001-HC-PDG-EMP-XII-2026).
    haystack = f" {cert.get('nomor_sertifikat', '')} {cert.get('id', '')} ".upper()
    for key in ("employment", "training"):
        code = CERT_TYPES[key]["kode"]
        if f"/{code}/" in haystack or f"-{code}-" in haystack:
            return key
    return DEFAULT_CERT_TYPE


def cert_type_info(cert_type=None) -> dict:
    key = normalize_cert_type(cert_type, default=DEFAULT_CERT_TYPE)
    return {"key": key, **CERT_TYPES[key]}


def public_cert_type_list() -> list[dict]:
    return [
        {
            "key": key,
            "kode": CERT_TYPES[key]["kode"],
            "label": CERT_TYPES[key]["label"],
            "nama": CERT_TYPES[key]["nama"],
            "default_jenis": CERT_TYPES[key]["default_jenis"],
            "english_title": CERT_TYPES[key]["english_title"],
        }
        for key in CERT_TYPE_ORDER
    ]


def get_layout(cert_type=None) -> dict:
    try:
        key = normalize_cert_type(cert_type) if str(cert_type or "").strip() else DEFAULT_CERT_TYPE
    except ValueError:
        key = DEFAULT_CERT_TYPE
    return LAYOUT_BY_TYPE[key]


def training_duration_text(cert: dict) -> str:
    """Gabungkan durasi & jumlah jam training menjadi satu baris nilai."""
    durasi = str(cert.get("durasi") or "").strip()
    jam = cert.get("jam")
    jam_text = "" if jam in (None, "") else str(jam).strip()
    if durasi and jam_text and jam_text.lower() not in durasi.lower():
        return f"{durasi} ({jam_text} Hours)"
    if durasi:
        return durasi
    if jam_text:
        return f"{jam_text} Hours"
    return "—"


def _looks_like_legacy_number(value: str) -> bool:
    return bool(re.search(r"(?:/MG/|-MG-)", str(value or "").upper()))


def cert_lookup_keys(cert: dict) -> list[str]:
    """Semua alias ID/nomor yang valid untuk lookup (termasuk format MG/INT)."""
    keys: list[str] = []
    cert_id = str(cert.get("id") or "").strip()
    nomor = str(cert.get("nomor_sertifikat") or "").strip()
    for value in (cert_id, nomor):
        if value:
            keys.append(value)
    if cert_type_key(cert) == "internship":
        # Nomor lama (MG) <-> nomor baru (INT) saling dikenali.
        for value in list(keys):
            upper = value.upper()
            if "/MG/" in upper:
                keys.append(re.sub(r"/MG/", "/INT/", value, flags=re.IGNORECASE))
                keys.append(re.sub(r"/MG/", "/", value, flags=re.IGNORECASE))
            elif "/INT/" in upper:
                keys.append(re.sub(r"/INT/", "/MG/", value, flags=re.IGNORECASE))
                keys.append(re.sub(r"/INT/", "/", value, flags=re.IGNORECASE))
            if "-MG-" in upper:
                keys.append(re.sub(r"-MG-", "-INT-", value, flags=re.IGNORECASE))
                keys.append(re.sub(r"-MG-", "-", value, flags=re.IGNORECASE))
            elif "-INT-" in upper:
                keys.append(re.sub(r"-INT-", "-MG-", value, flags=re.IGNORECASE))
                keys.append(re.sub(r"-INT-", "-", value, flags=re.IGNORECASE))
    # dedupe case-insensitive, pertahankan urutan
    seen: set[str] = set()
    out: list[str] = []
    for value in keys:
        marker = value.upper()
        if marker not in seen:
            seen.add(marker)
            out.append(value)
    return out


# ---------------------------------------------------------------------------
# PENGATURAN (data/settings.json)
# ---------------------------------------------------------------------------
SETTINGS_LOCK = threading.Lock()


def parse_bool(value, label: str = "Nilai", *, allow_empty: bool = False) -> bool | None:
    """Ubah true/false/1/0/yes/no/ya/tidak menjadi boolean."""
    if isinstance(value, bool):
        return value
    if value is None:
        if allow_empty:
            return None
        raise ValueError(f"{label} harus bernilai true atau false.")
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value in (0, 1):
        return bool(value)
    text = str(value).strip().lower()
    if not text:
        if allow_empty:
            return None
        raise ValueError(f"{label} harus bernilai true atau false.")
    if text in ("true", "1", "yes", "ya"):
        return True
    if text in ("false", "0", "no", "tidak"):
        return False
    raise ValueError(
        f"{label} tidak valid: {value!r}. Gunakan true/false, 1/0, yes/no, atau ya/tidak."
    )


def default_settings() -> dict:
    """Pengaturan default: mengikuti BRANCH_CONFIG + caption QR bawaan."""
    return {
        "branches": {
            key: {"location_include_entity": bool(BRANCH_CONFIG[key].get("location_include_entity", False))}
            for key in BRANCH_ORDER
        },
        "qr_caption": DEFAULT_QR_CAPTION,
    }


def load_settings() -> dict:
    """Baca data/settings.json; field yang hilang/rusak jatuh ke default."""
    settings = default_settings()
    if not SETTINGS_FILE.is_file():
        return settings
    try:
        raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return settings
    if not isinstance(raw, dict):
        return settings
    branches = raw.get("branches")
    if isinstance(branches, dict):
        for key in BRANCH_ORDER:
            entry = branches.get(key)
            if not isinstance(entry, dict) or "location_include_entity" not in entry:
                continue
            try:
                settings["branches"][key]["location_include_entity"] = bool(
                    parse_bool(entry["location_include_entity"], f"location_include_entity {key}")
                )
            except ValueError:
                continue
    if isinstance(raw.get("qr_caption"), str):
        try:
            settings["qr_caption"] = clean_text(
                raw["qr_caption"], "Teks bawah QR", max_len=MAX_QR_CAPTION_LEN
            )
        except ValueError:
            pass
    return settings


def _write_settings(settings: dict) -> None:
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(settings, ensure_ascii=False, indent=2) + "\n"
    temp = SETTINGS_FILE.with_name(SETTINGS_FILE.name + ".tmp")
    temp.write_text(payload, encoding="utf-8")
    os.replace(temp, SETTINGS_FILE)


def sync_location_display_in_data() -> list[dict]:
    """Perbarui location_display (dan default cabang) di kedua file data."""
    with DATA_LOCK:
        certificates = [with_branch_defaults(cert) for cert in load_certificates()]
        if certificates:
            save_certificates(certificates)
    return certificates


def update_branch_settings(payload: dict) -> dict:
    """Validasi & simpan pengaturan cabang / qr_caption, lalu sinkronkan data."""
    if not isinstance(payload, dict):
        raise ValueError("Body pengaturan harus berupa object.")
    with SETTINGS_LOCK:
        settings = load_settings()
        branches = payload.get("branches")
        if branches is not None:
            if not isinstance(branches, dict):
                raise ValueError("Field 'branches' harus berupa object per cabang.")
            for raw_key, update in branches.items():
                key = str(raw_key or "").strip().lower()
                if key not in BRANCH_CONFIG:
                    raise ValueError(f"Cabang tidak dikenal pada pengaturan: {raw_key!r}.")
                if not isinstance(update, dict):
                    raise ValueError(f"Pengaturan cabang {key!r} harus berupa object.")
                if "location_include_entity" in update:
                    settings["branches"][key]["location_include_entity"] = bool(
                        parse_bool(update["location_include_entity"], f"location_include_entity {key}")
                    )
        if "qr_caption" in payload:
            raw_caption = payload.get("qr_caption")
            if raw_caption is None:
                raw_caption = ""
            if not isinstance(raw_caption, str):
                raise ValueError("Teks bawah QR (qr_caption) harus berupa teks.")
            settings["qr_caption"] = clean_text(
                raw_caption, "Teks bawah QR", max_len=MAX_QR_CAPTION_LEN
            )
        _write_settings(settings)
    sync_location_display_in_data()
    return load_settings()


# ---------------------------------------------------------------------------
# CABANG & PENOMORAN
# ---------------------------------------------------------------------------

def get_branch(branch_key) -> dict:
    """Konfigurasi cabang + pengaturan aktif (mis. location_include_entity)."""
    key = str(branch_key or "").strip().lower()
    if key not in BRANCH_CONFIG:
        pilihan = ", ".join(BRANCH_ORDER)
        raise ValueError(f"Cabang tidak dikenal: {branch_key!r}. Pilihan: {pilihan}.")
    cfg = dict(BRANCH_CONFIG[key])
    settings = load_settings()
    cfg["location_include_entity"] = bool(
        settings["branches"][key]["location_include_entity"]
    )
    return cfg


def format_location_display(branch_cfg: dict, cert_record: dict | None = None,
                            override_include_entity=None) -> str:
    """Format baris Location sesuai prioritas override > record > default cabang."""
    default_include = bool(branch_cfg.get("location_include_entity", False))
    include = default_include
    if override_include_entity is not None:
        include = bool(parse_bool(override_include_entity, "location_include_entity"))
    elif isinstance(cert_record, dict):
        raw = cert_record.get("location_include_entity")
        if isinstance(raw, bool):
            include = raw
        elif raw is not None and str(raw).strip():
            try:
                include = bool(parse_bool(raw, "location_include_entity"))
            except ValueError:
                include = default_include
    nama = str(branch_cfg.get("nama_cabang") or "").strip()
    entitas = str(branch_cfg.get("entitas") or "").strip()
    if include and entitas:
        return f"{nama} ({entitas})"
    return nama


def public_branch_list() -> list[dict]:
    return [{"key": key, **get_branch(key)} for key in BRANCH_ORDER]


def cert_branch_key(cert: dict) -> str:
    """Tentukan key cabang sebuah sertifikat.

    Data lama tanpa field `cabang` dianggap Padang. Bila field kosong, kode
    cabang pada ID / nomor sertifikat dipakai untuk menebak cabang.
    """
    if not isinstance(cert, dict):
        return "padang"
    raw = str(cert.get("cabang") or "").strip().lower()
    if raw in BRANCH_CONFIG:
        return raw
    haystack = f"{cert.get('id', '')} {cert.get('nomor_sertifikat', '')}".upper()
    for key, cfg in BRANCH_CONFIG.items():
        code = cfg["kode"].upper()
        if f"-{code}-" in haystack or f"/{code}/" in haystack:
            return key
    return "padang"


def with_branch_defaults(cert: dict) -> dict:
    """Salinan sertifikat dengan field cabang/entitas/kota/tipe terisi (kompatibel data lama)."""
    key = cert_branch_key(cert)
    cfg = get_branch(key)
    ctype = cert_type_key(cert)
    out = dict(cert)
    out["certificate_type"] = ctype
    out["cabang"] = key
    out["nama_cabang"] = str(cert.get("nama_cabang") or "").strip() or cfg["nama_cabang"]
    out["kota"] = str(cert.get("kota") or "").strip() or cfg["kota"]
    out["entitas"] = str(cert.get("entitas") or "").strip() or cfg["entitas"]
    out["instansi"] = str(cert.get("instansi") or "").strip() or cfg["nama_cabang"]
    out["alamat"] = cfg["alamat"]
    out["posisi"] = str(cert.get("posisi") or "").strip()
    if ctype == "employment":
        out["divisi"] = str(cert.get("divisi") or "").strip()
    elif ctype == "training":
        out["durasi"] = str(cert.get("durasi") or "").strip()
        if cert.get("jam") not in (None, ""):
            out["jam"] = cert.get("jam")
    out["location_display"] = format_location_display(cfg, cert)
    if not str(cert.get("penandatangan") or "").strip():
        out["penandatangan"] = cfg["penandatangan_default"]
    return out


def last_sequence(certificates: list[dict], branch_key: str, cert_type: str = DEFAULT_CERT_TYPE) -> int:
    """Nomor urut terbesar yang sudah dipakai KHUSUS (cabang, tipe) terpilih.

    Data lama tanpa `certificate_type` dihitung sebagai internship sehingga
    penomoran INT melanjutkan arsip MG (mis. 033 -> 034), sedangkan counter
    EMP/TRN mulai terpisah dari 001.
    """
    try:
        wanted_type = normalize_cert_type(cert_type)
    except ValueError:
        wanted_type = DEFAULT_CERT_TYPE
    highest = 0
    for cert in certificates:
        if not isinstance(cert, dict) or cert_branch_key(cert) != branch_key:
            continue
        if cert_type_key(cert) != wanted_type:
            continue
        for candidate in (cert.get("nomor_sertifikat"), cert.get("id")):
            match = re.match(r"^\s*(\d+)", str(candidate or ""))
            if match:
                highest = max(highest, int(match.group(1)))
    return highest


def format_identifiers(branch_key: str, sequence: int, tanggal: date,
                       cert_type: str = DEFAULT_CERT_TYPE) -> tuple[str, str]:
    """Kembalikan (nomor_sertifikat, id) sesuai format resmi cabang + tipe."""
    cfg = BRANCH_CONFIG[branch_key]
    ctype = normalize_cert_type(cert_type)
    code = CERT_TYPES[ctype]["kode"]
    if sequence > MAX_SEQUENCE:
        raise ValueError(f"Nomor urut cabang {cfg['nama_cabang']} sudah mencapai batas {MAX_SEQUENCE}.")
    seq_text = f"{sequence:03d}"
    roman = ROMAN_MONTHS[tanggal.month]
    nomor = f"{seq_text}/{cfg['kode']}/{code}/{roman}/{tanggal.year}"
    cert_id = f"{seq_text}-{cfg['kode']}-{code}-{roman}-{tanggal.year}"
    return nomor, cert_id


def build_preview(certificates: list[dict], branch_key, tanggal_terbit,
                  cert_type: str = DEFAULT_CERT_TYPE) -> dict:
    """Data pratinjau nomor berikutnya untuk (cabang, tipe, tanggal terbit)."""
    cfg = get_branch(branch_key)
    key = str(branch_key).strip().lower()
    ctype = normalize_cert_type(cert_type)
    tanggal = parse_date(tanggal_terbit)
    sequence = last_sequence(certificates, key, ctype) + 1
    nomor, cert_id = format_identifiers(key, sequence, tanggal, ctype)
    return {
        "cabang": key,
        "certificate_type": ctype,
        "type_code": CERT_TYPES[ctype]["kode"],
        "type_label": CERT_TYPES[ctype]["label"],
        "config": {"key": key, **cfg},
        "urutan": sequence,
        "urutan_formatted": f"{sequence:03d}",
        "bulan_romawi": ROMAN_MONTHS[tanggal.month],
        "tahun": tanggal.year,
        "tanggal_terbit": format_tanggal(tanggal),
        "tanggal_terbit_iso": tanggal.isoformat(),
        "kota_tanggal": f"{cfg['kota']}, {format_tanggal(tanggal)}",
        "nomor_sertifikat": nomor,
        "id": cert_id,
        "kota": cfg["kota"],
        "entitas": cfg["entitas"],
        "nama_cabang": cfg["nama_cabang"],
        "penandatangan": cfg["penandatangan_default"],
        "instansi": cfg["nama_cabang"],
    }


def parse_jam(value):
    """Validasi jumlah jam training: kosong -> None, angka 0..MAX_JAM."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("Jumlah jam harus berupa angka.")
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        text = str(value).strip().replace(",", ".")
        if not text:
            return None
        try:
            number = float(text)
        except ValueError:
            raise ValueError("Jumlah jam harus berupa angka.") from None
    if number != number or number in (float("inf"), float("-inf")):
        raise ValueError("Jumlah jam harus berupa angka.")
    if number < 0:
        raise ValueError("Jumlah jam tidak boleh negatif.")
    if number > MAX_JAM:
        raise ValueError(f"Jumlah jam maksimal {MAX_JAM}.")
    if number.is_integer():
        return int(number)
    return round(number, 2)


def build_record(certificates: list[dict], branch_key: str, data: dict,
                 sequence: int | None = None, require_period: bool = False,
                 default_cert_type: str | None = None) -> dict:
    """Bangun object sertifikat baru lengkap dengan nomor & ID otomatis."""
    cfg = get_branch(branch_key)
    key = str(branch_key).strip().lower()

    raw_type = data.get("certificate_type")
    if str(raw_type or "").strip():
        ctype = normalize_cert_type(raw_type)
    elif default_cert_type:
        ctype = normalize_cert_type(default_cert_type)
    else:
        ctype = DEFAULT_CERT_TYPE
    type_cfg = CERT_TYPES[ctype]

    nama = clean_text(data.get("nama"), "Nama penerima", required=True, max_len=100, uppercase=True)
    jenis = (clean_text(data.get("jenis"), "Program / jenis", max_len=120)
             or type_cfg["default_jenis"])
    posisi = clean_text(data.get("posisi"), "Posisi", max_len=MAX_POSISI_LEN)
    raw_location_flag = data.get("location_include_entity")
    if isinstance(raw_location_flag, str) and not raw_location_flag.strip():
        location_flag = None
    elif raw_location_flag is None:
        location_flag = None
    else:
        location_flag = bool(parse_bool(raw_location_flag, "Format Location"))

    tanggal_terbit = parse_date(data.get("tanggal_terbit"))
    raw_mulai = data.get("periode_mulai")
    raw_selesai = data.get("periode_selesai")
    mulai = parse_date(raw_mulai) if str(raw_mulai or "").strip() else None
    selesai = parse_date(raw_selesai) if str(raw_selesai or "").strip() else None
    if require_period and mulai is None:
        raise ValueError("Periode mulai wajib diisi.")
    if require_period and selesai is None:
        raise ValueError("Periode selesai wajib diisi.")
    if mulai and selesai and selesai < mulai:
        raise ValueError("Periode selesai tidak boleh lebih awal dari periode mulai.")

    penandatangan = (clean_text(data.get("penandatangan"), "Penandatangan", max_len=120)
                     or cfg["penandatangan_default"])
    instansi = clean_text(data.get("instansi"), "Instansi", max_len=120) or cfg["nama_cabang"]
    status = (clean_text(data.get("status"), "Status", max_len=20) or "VALID").upper()
    if status not in STATUS_OPTIONS:
        raise ValueError(f"Status tidak dikenal: {status!r}. Pilihan: {', '.join(STATUS_OPTIONS)}.")

    if sequence is None:
        sequence = last_sequence(certificates, key, ctype) + 1
    nomor, cert_id = format_identifiers(key, sequence, tanggal_terbit, ctype)

    record = {
        "id": cert_id,
        "nomor_sertifikat": nomor,
        "certificate_type": ctype,
        "nama": nama,
        "jenis": jenis,
        "posisi": posisi,
        "periode_mulai": format_tanggal(mulai) if mulai else "",
        "periode_selesai": format_tanggal(selesai) if selesai else "",
        "tanggal_terbit": format_tanggal(tanggal_terbit),
        "penandatangan": penandatangan,
        "instansi": instansi,
        "status": status,
        "cabang": key,
        "nama_cabang": cfg["nama_cabang"],
        "kota": cfg["kota"],
        "entitas": cfg["entitas"],
        "alamat": cfg["alamat"],
    }
    if ctype == "employment":
        record["divisi"] = clean_text(data.get("divisi"), "Divisi", max_len=MAX_DIVISI_LEN)
    elif ctype == "training":
        record["durasi"] = clean_text(data.get("durasi"), "Durasi", max_len=MAX_DURASI_LEN)
        jam_value = parse_jam(data.get("jam"))
        if jam_value is not None:
            record["jam"] = jam_value
    if location_flag is not None:
        record["location_include_entity"] = location_flag
    record["location_display"] = format_location_display(cfg, record)
    return record


# ---------------------------------------------------------------------------
# PENYIMPANAN DATA
# ---------------------------------------------------------------------------

def load_certificates() -> list[dict]:
    """Baca data/certificates.json; file belum ada dianggap daftar kosong."""
    if not DATA_FILE.is_file():
        return []
    try:
        data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Data sertifikat tidak dapat dibaca: {exc}") from exc
    if not isinstance(data, list):
        raise ValueError("Isi data/certificates.json harus berupa array of objects.")
    return [item for item in data if isinstance(item, dict)]


def save_certificates(certificates: list[dict]) -> None:
    """Tulis data ke data/ dan salinan publik di public/data/ secara atomik."""
    payload = json.dumps(certificates, ensure_ascii=False, indent=2) + "\n"
    for target in (DATA_FILE, PUBLIC_DATA_FILE):
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name(target.name + ".tmp")
        temp.write_text(payload, encoding="utf-8")
        os.replace(temp, target)


def get_certificates_enriched() -> list[dict]:
    with DATA_LOCK:
        certificates = [with_branch_defaults(cert) for cert in load_certificates()]
    return certificates


def add_certificate(payload: dict) -> dict:
    branch_key = str(payload.get("cabang") or "").strip().lower()
    get_branch(branch_key)
    with DATA_LOCK:
        certificates = [with_branch_defaults(cert) for cert in load_certificates()]
        record = build_record(certificates, branch_key, payload, require_period=True)
        certificates.append(record)
        save_certificates(certificates)
    return record


# ---------------------------------------------------------------------------
# IMPORT CSV / XLSX
# ---------------------------------------------------------------------------

def parse_import_rows(filename: str, blob: bytes) -> list[tuple[int, dict]]:
    """Baca file CSV/XLSX menjadi [(nomor_baris, {kolom: nilai}), ...]."""
    extension = Path(str(filename or "")).suffix.lower()
    raw_rows: list[list[str]] = []

    if extension in (".csv", ".txt"):
        text = None
        for encoding in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                text = blob.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise ValueError("File CSV tidak dapat dibaca.")
        sample = text[:4096]
        delimiter = ","
        try:
            delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
        except csv.Error:
            if sample.count(";") > sample.count(","):
                delimiter = ";"
        raw_rows = [[str(cell) if cell is not None else "" for cell in row]
                    for row in csv.reader(io.StringIO(text), delimiter=delimiter)]
    elif extension == ".xlsx":
        try:
            import openpyxl
        except ImportError as exc:
            raise ValueError("Library openpyxl belum terpasang. Jalankan: pip install -r requirements.txt") from exc
        try:
            workbook = openpyxl.load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
            sheet = workbook.active
            raw_rows = [[_cell_to_text(value) for value in row] for row in sheet.iter_rows(values_only=True)]
            workbook.close()
        except Exception as exc:  # noqa: BLE001 - pesan ramah untuk file rusak
            raise ValueError(f"File Excel tidak dapat dibaca: {exc}") from exc
    else:
        raise ValueError("Format file harus .csv atau .xlsx (untuk .xls simpan ulang sebagai .xlsx).")

    # Lewati baris kosong / komentar (#) sebelum baris header.
    while raw_rows and (
        not any(str(cell).strip() for cell in raw_rows[0])
        or str(raw_rows[0][0]).strip().startswith("#")
    ):
        raw_rows.pop(0)
    if not raw_rows:
        raise ValueError("File kosong atau tidak memiliki header.")

    headers = [normalize_header(cell) for cell in raw_rows[0]]
    mapped = [HEADER_ALIASES.get(header, "") for header in headers]
    if "nama" not in mapped:
        raise ValueError("Kolom 'nama' tidak ditemukan di baris header. Gunakan template yang disediakan.")

    rows: list[tuple[int, dict]] = []
    for row_number, raw in enumerate(raw_rows[1:], start=2):
        if not any(str(cell).strip() for cell in raw):
            continue
        # Lewati baris komentar/penjelasan yang diawali tanda # (mis. dari template).
        if str(raw[0] if raw else "").strip().startswith("#"):
            continue
        item: dict[str, str] = {}
        for index, key in enumerate(mapped):
            if not key or index >= len(raw):
                continue
            value = raw[index]
            if key not in item or not str(item[key]).strip():
                item[key] = value
        rows.append((row_number, item))

    if not rows:
        raise ValueError("Tidak ada baris data di file.")
    if len(rows) > MAX_IMPORT_ROWS:
        raise ValueError(f"Jumlah baris melebihi batas {MAX_IMPORT_ROWS} per upload.")
    return rows


def import_certificates(filename: str, blob: bytes, params: dict) -> dict:
    """Import banyak peserta ke satu cabang; nomor urut berlanjut per baris.

    Tipe default diambil dari parameter `certificate_type`/`tipe` (default
    internship) dan dapat ditimpa per baris lewat kolom `certificate_type`.
    Counter tetap terpisah per (cabang, tipe).
    """
    branch_key = str(params.get("cabang") or "").strip().lower()
    cfg = get_branch(branch_key)
    fallback_date = params.get("tanggal_terbit") or ""
    raw_param_type = params.get("certificate_type") or params.get("tipe") or ""
    default_type = normalize_cert_type(raw_param_type) if str(raw_param_type).strip() else DEFAULT_CERT_TYPE
    param_jenis = clean_text(params.get("jenis"), "Program / jenis", max_len=120)

    rows = parse_import_rows(filename, blob)
    created: list[dict] = []
    errors: list[dict] = []

    with DATA_LOCK:
        certificates = [with_branch_defaults(cert) for cert in load_certificates()]
        for row_number, item in rows:
            try:
                row_type = (normalize_cert_type(item.get("certificate_type"))
                            if str(item.get("certificate_type") or "").strip() else default_type)
                payload = {
                    "nama": item.get("nama", ""),
                    "certificate_type": row_type,
                    "jenis": (item.get("jenis") or param_jenis
                              or CERT_TYPES[row_type]["default_jenis"]),
                    "posisi": item.get("posisi", ""),
                    "divisi": item.get("divisi", ""),
                    "durasi": item.get("durasi", ""),
                    "jam": item.get("jam", ""),
                    "location_include_entity": item.get("location_include_entity", ""),
                    "periode_mulai": item.get("periode_mulai", ""),
                    "periode_selesai": item.get("periode_selesai", ""),
                    "tanggal_terbit": item.get("tanggal_terbit") or fallback_date,
                    "penandatangan": item.get("penandatangan", ""),
                    "instansi": item.get("instansi", ""),
                    "status": item.get("status") or "VALID",
                }
                record = build_record(certificates, branch_key, payload, require_period=False)
                certificates.append(record)
                created.append(record)
            except ValueError as exc:
                errors.append({"row": row_number, "message": str(exc)})
        if created:
            save_certificates(certificates)

    return {
        "branch": branch_key,
        "nama_cabang": cfg["nama_cabang"],
        "certificate_type": default_type,
        "created": created,
        "errors": errors,
        "total_rows": len(rows),
    }


# ---------------------------------------------------------------------------
# GAMBAR SERTIFIKAT (PIL)
# ---------------------------------------------------------------------------
FONT_DIRS = (
    Path("C:/Windows/Fonts"),
    Path("/usr/share/fonts/truetype/dejavu"),
    Path("/usr/share/fonts/truetype/liberation"),
    Path("/usr/share/fonts/truetype/liberation2"),
    Path("/usr/share/fonts"),
    Path("/Library/Fonts"),
)
FONT_FILES = {
    "serif": ("georgia.ttf", "DejaVuSerif.ttf", "LiberationSerif-Regular.ttf", "Times New Roman.ttf"),
    "serif_bold": ("georgiab.ttf", "DejaVuSerif-Bold.ttf", "LiberationSerif-Bold.ttf", "timesbd.ttf"),
    "serif_italic": ("georgiai.ttf", "DejaVuSerif-Italic.ttf", "LiberationSerif-Italic.ttf", "timesi.ttf"),
    "sans": ("segoeui.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf", "arial.ttf"),
    "sans_semibold": ("seguisb.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "arialbd.ttf"),
    "sans_bold": ("segoeuib.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "arialbd.ttf"),
    "mono": ("consola.ttf", "DejaVuSansMono.ttf", "LiberationMono-Regular.ttf", "cour.ttf"),
}
_FONT_CACHE: dict[tuple[str, int], object] = {}


def load_font(kind: str, size: int):
    """Muat font sistem terbaik yang tersedia (fallback ke font bawaan Pillow)."""
    cache_key = (kind, size)
    if cache_key in _FONT_CACHE:
        return _FONT_CACHE[cache_key]
    font = None
    for filename in FONT_FILES.get(kind, FONT_FILES["sans"]):
        for directory in FONT_DIRS:
            candidate = directory / filename
            if not candidate.is_file():
                continue
            try:
                font = ImageFont.truetype(str(candidate), size)
                break
            except OSError:
                continue
        if font is not None:
            break
    if font is None:
        try:
            font = ImageFont.load_default(size=size)
        except TypeError:  # Pillow lama
            font = ImageFont.load_default()
    _FONT_CACHE[cache_key] = font
    return font


def wrap_text(draw, text: str, font, max_width: int) -> list[str]:
    """Pecah teks menjadi beberapa baris sesuai lebar piksel."""
    words = str(text).split()
    if not words:
        return [""]
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        trial = f"{current} {word}"
        if draw.textlength(trial, font=font) <= max_width:
            current = trial
        else:
            lines.append(current)
            current = word
    lines.append(current)

    result: list[str] = []
    for line in lines:
        if draw.textlength(line, font=font) <= max_width:
            result.append(line)
            continue
        chunk = ""
        for char in line:
            if chunk and draw.textlength(chunk + char, font=font) > max_width:
                result.append(chunk)
                chunk = char
            else:
                chunk += char
        if chunk:
            result.append(chunk)
    return result


def fit_font(draw, text: str, kind: str, max_size: int, min_size: int, max_width: int):
    """Cari ukuran font terbesar (langkah 1px) agar teks muat dalam satu baris."""
    for size in range(max_size, min_size - 1, -1):
        font = load_font(kind, size)
        if draw.textlength(text, font=font) <= max_width:
            return font
    return load_font(kind, min_size)


_TEMPLATE_CACHE: dict[str, object] = {}
_TEMPLATE_LOCK = threading.Lock()


def _template_candidates(cert_type: str | None = None) -> tuple[Path, ...]:
    """Daftar kandidat path template untuk tipe sertifikat terpilih.

    Untuk internship, tuple global `TEMPLATE_SEARCH_PATHS` dibaca langsung
    agar patch pada saat pengujian / konfigurasi tetap berlaku.
    """
    try:
        ctype = normalize_cert_type(cert_type) if str(cert_type or "").strip() else DEFAULT_CERT_TYPE
    except ValueError:
        ctype = DEFAULT_CERT_TYPE
    if ctype == "internship":
        return tuple(TEMPLATE_SEARCH_PATHS)
    return tuple(TEMPLATE_PATHS[ctype])


def resolve_template_path(cert_type: str | None = None) -> Path:
    """Cari file template sertifikat sesuai tipe (assets/ lalu root proyek)."""
    try:
        ctype = normalize_cert_type(cert_type) if str(cert_type or "").strip() else DEFAULT_CERT_TYPE
    except ValueError:
        ctype = DEFAULT_CERT_TYPE
    candidates = _template_candidates(ctype)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    lokasi = ", ".join(str(p) for p in candidates)
    raise FileNotFoundError(
        f"Template sertifikat tidak ditemukan untuk tipe {ctype}. Letakkan file template di: {lokasi}"
    )


def load_template_image(cert_type: str | None = None) -> Image.Image:
    """Muat template Canva asli (di-cache, dikembalikan sebagai salinan RGB)."""
    try:
        ctype = normalize_cert_type(cert_type) if str(cert_type or "").strip() else DEFAULT_CERT_TYPE
    except ValueError:
        ctype = DEFAULT_CERT_TYPE
    path = resolve_template_path(ctype)
    cache_key = str(path)
    mtime = path.stat().st_mtime_ns
    with _TEMPLATE_LOCK:
        cached = _TEMPLATE_CACHE.get(cache_key)
        if cached is None or _TEMPLATE_CACHE.get(cache_key + ":mtime") != mtime:
            with Image.open(path) as raw:
                cached = raw.convert("RGB")
            cached.load()
            _TEMPLATE_CACHE[cache_key] = cached
            _TEMPLATE_CACHE[cache_key + ":mtime"] = mtime
    template = cached.copy()
    ref_size = tuple(LAYOUT_BY_TYPE[ctype]["template_size"])
    if template.size != ref_size:
        template = template.resize(ref_size, Image.LANCZOS)
    return template


def make_qr_image(url: str, box_size: int | None = None, border: int | None = None) -> Image.Image:
    """Buat QR Code tajam tanpa resize (ukuran akhir = jumlah modul x box_size)."""
    qr_cfg = LAYOUT_CONFIG["qr"]
    box = int(box_size or qr_cfg["box_size"])
    qr_border = int(qr_cfg["border_modules"] if border is None else border)
    qr = qrcode.QRCode(error_correction=ERROR_CORRECT_H, box_size=box, border=qr_border)
    qr.add_data(url)
    qr.make(fit=True)
    return qr.make_image(fill_color="black", back_color="white").convert("RGB")


def _ink_bbox(draw, text: str, font) -> tuple[int, int, int, int]:
    return draw.textbbox((0, 0), text, font=font)


def _draw_centered(draw, text: str, font, center_x: int, fill: str,
                   top: float | None = None, center_y: float | None = None) -> int:
    """Gambar teks rata tengah berdasarkan kotak tinta; kembalikan tinggi tinta."""
    left, top_rel, right, bottom_rel = _ink_bbox(draw, text, font)
    width = right - left
    x = center_x - (left + right) / 2
    if center_y is not None:
        y = center_y - (top_rel + bottom_rel) / 2
    else:
        y = (top if top is not None else 0) - top_rel
    if width <= 0:
        return 0
    draw.text((x, y), text, font=font, fill=fill)
    return bottom_rel - top_rel


def _draw_right(draw, text: str, font, right_x: int, fill: str,
                top: float | None = None, center_y: float | None = None) -> int:
    """Gambar teks rata kanan berdasarkan kotak tinta; kembalikan tinggi tinta."""
    left, top_rel, right, bottom_rel = _ink_bbox(draw, text, font)
    x = right_x - right
    if center_y is not None:
        y = center_y - (top_rel + bottom_rel) / 2
    else:
        y = (top if top is not None else 0) - top_rel
    draw.text((x, y), text, font=font, fill=fill)
    return bottom_rel - top_rel


def _draw_left(draw, text: str, font, left_x: int, fill: str,
               top: float | None = None, center_y: float | None = None) -> int:
    """Gambar teks rata kiri berdasarkan kotak tinta; kembalikan tinggi tinta."""
    left, top_rel, right, bottom_rel = _ink_bbox(draw, text, font)
    x = left_x - left
    if center_y is not None:
        y = center_y - (top_rel + bottom_rel) / 2
    else:
        y = (top if top is not None else 0) - top_rel
    draw.text((x, y), text, font=font, fill=fill)
    return bottom_rel - top_rel


def _ink_height(draw, text: str, font) -> int:
    _, top_rel, _, bottom_rel = _ink_bbox(draw, text, font)
    return bottom_rel - top_rel


def _fit_text(draw, text: str, kind: str, max_size: int, min_size: int,
              max_width: int) -> tuple[object, int, int]:
    """Pilih font terbesar (satu baris) agar teks muat dalam max_width.

    Mengembalikan (font, size, lebar_tinta).
    """
    for size in range(max_size, min_size - 1, -1):
        font = load_font(kind, size)
        left, _, right, _ = _ink_bbox(draw, text, font)
        if right - left <= max_width:
            return font, size, right - left
    font = load_font(kind, min_size)
    left, _, right, _ = _ink_bbox(draw, text, font)
    return font, min_size, right - left


def _layout_name(draw, text: str, cfg: dict) -> tuple[list[str], object]:
    """Tentukan baris & font nama: 1 baris auto-shrink, atau pecah bila kepanjangan."""
    kind = cfg["font"]
    max_width = int(cfg["max_width"])
    for size in range(cfg["font_size"], cfg["single_line_min_size"] - 1, -1):
        font = load_font(kind, size)
        left, _, right, _ = _ink_bbox(draw, text, font)
        if right - left <= max_width:
            return [text], font
    zone_height = cfg["zone_bottom"] - cfg["zone_top"]
    for size in range(cfg["font_size"], cfg["multiline_min_size"] - 1, -1):
        font = load_font(kind, size)
        lines = wrap_text(draw, text, font, max_width)
        if len(lines) > cfg["max_lines"]:
            continue
        heights = [_ink_height(draw, line, font) for line in lines]
        gap = int(round(size * cfg["line_gap_ratio"]))
        if sum(heights) + gap * (len(lines) - 1) <= zone_height:
            return lines, font
    font = load_font(kind, cfg["multiline_min_size"])
    lines = wrap_text(draw, text, font, max_width)
    if len(lines) > cfg["max_lines"]:
        lines = lines[: cfg["max_lines"] - 1] + [" ".join(lines[cfg["max_lines"] - 1:])]
    return lines, font


def _ellipsize_line(draw, text: str, font, max_width: int) -> str:
    """Potong teks agar muat dalam max_width (dengan elipsis bila perlu)."""
    if draw.textlength(text, font=font) <= max_width:
        return text
    ellipsis = "…"
    trimmed = str(text).rstrip()
    while trimmed and draw.textlength(trimmed + ellipsis, font=font) > max_width:
        trimmed = trimmed[:-1].rstrip()
    return (trimmed + ellipsis) if trimmed else ellipsis


def _layout_wrapped(draw, text: str, kind: str, max_size: int, min_size: int,
                    max_width: int, max_lines: int) -> tuple[list[str], object]:
    """Turunkan ukuran font sampai teks word-wrap muat dalam max_lines baris.

    Bila teks tetap lebih panjang dari kapasitas pada ukuran minimum, baris
    terakhir dipotong dengan elipsis agar tidak pernah melewati max_width /
    menabrak elemen lain.
    """
    for size in range(max_size, min_size - 1, -1):
        font = load_font(kind, size)
        lines = wrap_text(draw, text, font, max_width)
        if len(lines) <= max_lines:
            return lines, font
    font = load_font(kind, min_size)
    lines = wrap_text(draw, text, font, max_width)
    if len(lines) > max_lines:
        kept = lines[: max_lines - 1]
        rest = " ".join(lines[max_lines - 1:])
        kept.append(_ellipsize_line(draw, rest, font, max_width))
        lines = kept
    return lines, font


def _wrapped_block(lines: list[str], font, draw, gap: int) -> tuple[list[int], int]:
    """Tinggi tinta tiap baris & total tinggi blok multi-baris."""
    heights = [_ink_height(draw, line, font) for line in lines]
    total = sum(heights) + gap * (len(lines) - 1)
    return heights, total


def _compute_row_centers(default_centers: list[float], heights: list[int],
                         min_gap: int, top_limit: float, bottom_limit: float) -> list[float]:
    """Hitung titik tengah baris: pertahankan posisi default, dorong ke bawah
    hanya bila baris sebelumnya (multi-baris) menabrak, lalu jaga agar seluruh
    blok tetap di antara top_limit dan bottom_limit.
    """
    count = len(default_centers)
    if count == 0:
        return []
    centers: list[float] = []
    prev_bottom = None
    for idx in range(count):
        height = heights[idx]
        center = float(default_centers[idx])
        if prev_bottom is not None:
            center = max(center, prev_bottom + min_gap + height / 2)
        centers.append(center)
        prev_bottom = center + height / 2

    overflow = prev_bottom - bottom_limit
    if overflow > 0:
        first_top = centers[0] - heights[0] / 2
        shift = min(overflow, max(0.0, first_top - top_limit))
        if shift > 0:
            centers = [center - shift for center in centers]
            overflow -= shift

    if overflow > 1e-6 and count > 1:
        # Teks sangat panjang: rapatkan jarak antar baris secara merata.
        total_height = sum(heights)
        available = max(0.0, bottom_limit - top_limit)
        gap = max(8.0, (available - total_height) / (count - 1))
        cursor_top = top_limit
        centers = []
        for height in heights:
            centers.append(cursor_top + height / 2)
            cursor_top += height + gap
    return centers


def render_certificate_image(cert: dict, override_include_entity=None,
                             qr_caption: str | None = None) -> Image.Image:
    """Render sertifikat sesuai tipe (internship / employment / training)."""
    ctype = cert_type_key(cert)
    if ctype == "internship":
        return _render_internship_image(cert, override_include_entity, qr_caption)
    return _render_typed_certificate(cert, ctype, override_include_entity, qr_caption)


def _render_internship_image(cert: dict, override_include_entity=None,
                             qr_caption: str | None = None) -> Image.Image:
    """Gambar sertifikat di atas template Canva kosongan (2336 x 1752 px).

    Elemen statis (bingkai, logo, judul, kalimat isi, label, garis tanggal)
    sepenuhnya berasal dari template. Fungsi ini hanya menempelkan elemen
    dinamis (REG, nama, Program/Position/Period/Location/Address, tanggal +
    cabang, serta blok QR pengganti tanda tangan) sesuai LAYOUT_CONFIG.
    Field opsional `posisi` mengaktifkan layout detail 5 baris yang lebih
    rapat; bila kosong, layout 4 baris template dipakai apa adanya.
    `override_include_entity` (opsional) memaksa format Location dari
    pemanggil; `qr_caption` None berarti memakai pengaturan tersimpan.
    """
    key = cert_branch_key(cert)
    cfg = get_branch(key)
    enriched = with_branch_defaults(cert)
    layout = LAYOUT_CONFIG

    image = load_template_image()
    source = image.copy()  # piksel template asli untuk menyalin elemen statis
    draw = ImageDraw.Draw(image)
    white = layout["colors"]["white"]

    # 0) Tutup blok tanda tangan lama (logo + garis + AUTHORIZED SIGNATORY)
    #    dengan putih polos paling awal, agar tidak menimpa teks dinamis yang
    #    digambar setelahnya. Koordinat cover sengaja TIDAK ikut digeser agar
    #    seluruh sisa tanda tangan lama tetap tertutup bersih.
    qr_cfg = layout["qr"]
    cover_x0, cover_y0, cover_x1, cover_y1 = (int(v) for v in qr_cfg["signature_cover"])
    draw.rectangle([cover_x0, cover_y0, cover_x1, cover_y1], fill=white)

    # 0b) Kalibrasi vertikal: salin elemen statis template di bawah REG ke
    #     posisi lebih atas (offset negatif kecil). Area lama ditutup putih
    #     lebih dulu, lalu potongan asli template ditempel di y + offset.
    posisi_text = str(enriched.get("posisi") or "").strip()
    static_shift = layout["static_shift"]
    shift_y = int(static_shift["offset_y"])
    shift_bands = {
        key: tuple(int(v) for v in box)
        for key, box in static_shift["bands"].items()
    }
    for box in shift_bands.values():
        draw.rectangle(list(box), fill=white)
    paste_keys = ["this_is", "name_line", "completed", "date_line", "date_label"]
    if not posisi_text:
        paste_keys += ["detail_labels", "appreciation"]
    for key in paste_keys:
        x0, y0, x1, y1 = shift_bands[key]
        image.paste(source.crop((x0, y0, x1, y1)), (x0, y0 + shift_y))
    draw = ImageDraw.Draw(image)

    # 1) REG — di bawah "CERTIFICATE OF INTERNSHIP", rata kiri sejajar judul
    reg_cfg = layout["reg"]
    nomor = str(enriched.get("nomor_sertifikat") or "—").strip()
    reg_text = f"{reg_cfg['prefix']}{nomor}"
    reg_font, _, _ = _fit_text(
        draw, reg_text, reg_cfg["font"],
        reg_cfg["font_size"], reg_cfg["min_font_size"], reg_cfg["max_width"],
    )
    _draw_left(draw, reg_text, reg_font, reg_cfg["left_x"], reg_cfg["color"], top=reg_cfg["top"])

    # 2) NAMA PENERIMA — bold navy, rata kiri di atas garis pemisah
    nama_cfg = layout["nama"]
    nama = str(enriched.get("nama") or "-").strip() or "-"
    name_lines, name_font = _layout_name(draw, nama, nama_cfg)
    heights = [_ink_height(draw, line, name_font) for line in name_lines]
    gap = int(round(getattr(name_font, "size", nama_cfg["multiline_min_size"])
                    * nama_cfg["line_gap_ratio"]))
    cursor_y = nama_cfg["zone_bottom"] - (sum(heights) + gap * (len(name_lines) - 1))
    for line, line_h in zip(name_lines, heights):
        _draw_left(draw, line, name_font, nama_cfg["left_x"], nama_cfg["color"], top=cursor_y)
        cursor_y += line_h + gap

    # 3) DETAIL — nilai di sebelah kanan titik dua (:)
    detail_cfg = layout["detail"]
    left_x = int(detail_cfg["left_x"])
    detail_color = detail_cfg["color"]
    max_width = int(detail_cfg["max_width"])

    program_text = str(enriched.get("jenis") or DEFAULT_JENIS).strip()
    raw_mulai = str(enriched.get("periode_mulai") or "").strip()
    raw_selesai = str(enriched.get("periode_selesai") or "").strip()
    if raw_mulai or raw_selesai:
        period_text = detail_cfg["period_format"].format(
            mulai=format_tanggal_english(raw_mulai, "—"),
            selesai=format_tanggal_english(raw_selesai, "—"),
        )
    else:
        period_text = "—"
    location_text = format_location_display(cfg, cert, override_include_entity)
    address_text = str(cfg["alamat"]).strip() or "—"

    posisi_cfg = layout["posisi"] if posisi_text else None
    base_min_size = int(detail_cfg["min_font_size"])

    # Siapkan semua nilai & font lebih dulu supaya tinggi blok (termasuk
    # Location/Address yang di-wrap maksimal 2 baris) diketahui sebelum
    # menentukan titik tengah baris dan menggambar label.
    single_fonts = {}
    single_heights = {}
    for row_key, row_text in (
        [("program", program_text), ("period", period_text)]
        + ([("position", posisi_text)] if posisi_text else [])
    ):
        row_min_size = base_min_size
        if row_key == "position":
            row_min_size = min(row_min_size, int(posisi_cfg["value_min_font_size"]))
        row_font, _, _ = _fit_text(
            draw, row_text, detail_cfg["font"],
            detail_cfg["font_size"], row_min_size, max_width,
        )
        single_fonts[row_key] = row_font
        single_heights[row_key] = _ink_height(draw, row_text, row_font)

    location_lines, location_font = _layout_wrapped(
        draw, location_text, detail_cfg["font"],
        detail_cfg["font_size"], base_min_size,
        int(detail_cfg["location_max_width"]), int(detail_cfg["location_max_lines"]),
    )
    location_gap = int(detail_cfg["location_gap"])
    location_heights, location_total = _wrapped_block(
        location_lines, location_font, draw, location_gap
    )
    address_lines, address_font = _layout_wrapped(
        draw, address_text, detail_cfg["font"],
        detail_cfg["font_size"], base_min_size,
        int(detail_cfg["address_max_width"]), int(detail_cfg["address_max_lines"]),
    )
    address_gap = int(detail_cfg["address_gap"])
    address_heights, address_total = _wrapped_block(
        address_lines, address_font, draw, address_gap
    )

    if posisi_text:
        # Layout 5 baris: tutup label statis (Program/Period/Location/Address)
        # lalu gambar ulang label + titik dua + nilai dengan jarak lebih rapat.
        # Baris didorong/ dirapatkan otomatis bila Location atau Address
        # menjadi 2 baris agar tidak menabrak kalimat apresiasi/QR.
        draw.rectangle(
            [int(v) for v in posisi_cfg["label_cover"]],
            fill=layout["colors"]["white"],
        )
        row_keys = ["program", "position", "period", "location", "address"]
        default_centers = [
            posisi_cfg["rows"]["program"],
            posisi_cfg["rows"]["position"],
            posisi_cfg["rows"]["period"],
            posisi_cfg["rows"]["location"],
            posisi_cfg["rows"]["address"],
        ]
        heights = [
            single_heights["program"], single_heights["position"],
            single_heights["period"], location_total, address_total,
        ]
        centers = _compute_row_centers(
            default_centers, heights, 14, 964 + shift_y, 1268 + shift_y
        )
        row_centers = dict(zip(row_keys, centers))
        label_font = load_font(posisi_cfg["label_font"], int(posisi_cfg["label_font_size"]))
        colon_x = int(posisi_cfg["colon_x"])
        for label, row_key in (
            ("Program", "program"),
            ("Position", "position"),
            ("Period", "period"),
            ("Location", "location"),
            ("Address", "address"),
        ):
            _draw_left(draw, label, label_font, posisi_cfg["label_x"],
                       posisi_cfg["label_color"], center_y=row_centers[row_key])
            # Semua baris memakai satu kolom X titik dua yang sama.
            _draw_centered(draw, ":", label_font, colon_x,
                           posisi_cfg["label_color"], center_y=row_centers[row_key])
    else:
        # Layout 4 baris: label statis template sudah ikut digeser lewat
        # static_shift; nilai memakai titik tengah baris yang sudah dikalibrasi.
        # Bila Location 2 baris, baris berikutnya didorong turun otomatis.
        row_keys = ["program", "period", "location", "address"]
        default_centers = [
            detail_cfg["row_program_center_y"],
            detail_cfg["row_period_center_y"],
            detail_cfg["row_location_center_y"],
            detail_cfg["row_address_center_y"],
        ]
        heights = [
            single_heights["program"], single_heights["period"],
            location_total, address_total,
        ]
        centers = _compute_row_centers(
            default_centers, heights, 14, 950 + shift_y, 1268 + shift_y
        )
        row_centers = dict(zip(row_keys, centers))

    for row_key, row_text in (
        [("program", program_text), ("period", period_text)]
        + ([("position", posisi_text)] if posisi_text else [])
    ):
        _draw_left(draw, row_text, single_fonts[row_key], left_x, detail_color,
                   center_y=row_centers[row_key])

    cursor_y = row_centers["location"] - location_total / 2
    for line, line_h in zip(location_lines, location_heights):
        _draw_left(draw, line, location_font, left_x, detail_color, top=cursor_y)
        cursor_y += line_h + location_gap

    cursor_y = row_centers["address"] - address_total / 2
    for line, line_h in zip(address_lines, address_heights):
        _draw_left(draw, line, address_font, left_x, detail_color, top=cursor_y)
        cursor_y += line_h + address_gap

    if posisi_text:
        # Geser kalimat "We appreciate ..." sedikit ke bawah agar tidak
        # bertabrakan dengan baris Address yang turun akibat baris Position.
        app_cfg = layout["posisi"]["appreciation"]
        draw.rectangle([int(v) for v in app_cfg["cover"]], fill=layout["colors"]["white"])
        app_font, _, _ = _fit_text(
            draw, app_cfg["text"], app_cfg["font"],
            app_cfg["font_size"], app_cfg["font_size"], int(app_cfg["max_width"]),
        )
        _draw_left(draw, app_cfg["text"], app_font, app_cfg["left_x"],
                   app_cfg["color"], top=app_cfg["top"])

    # 4) KIRI BAWAH — tanggal di atas garis DATE, cabang & entitas di bawah label DATE
    tanggal_cfg = layout["tanggal"]
    tanggal_text = format_tanggal_english(enriched.get("tanggal_terbit"), "—")
    tanggal_font, _, _ = _fit_text(
        draw, tanggal_text, tanggal_cfg["font"],
        tanggal_cfg["font_size"], tanggal_cfg["min_font_size"], tanggal_cfg["max_width"],
    )
    _draw_left(draw, tanggal_text, tanggal_font, tanggal_cfg["left_x"],
               tanggal_cfg["color"], top=tanggal_cfg["top"])

    cabang_text = str(enriched.get("nama_cabang") or cfg["nama_cabang"]).strip()
    cabang_font, _, _ = _fit_text(
        draw, cabang_text, tanggal_cfg["cabang_font"],
        tanggal_cfg["cabang_font_size"], tanggal_cfg["cabang_min_font_size"],
        tanggal_cfg["cabang_max_width"],
    )
    _draw_left(draw, cabang_text, cabang_font, tanggal_cfg["left_x"],
               tanggal_cfg["cabang_color"], top=tanggal_cfg["cabang_top"])

    entitas_text = str(enriched.get("entitas") or cfg["entitas"]).strip()
    entitas_font, _, _ = _fit_text(
        draw, entitas_text, tanggal_cfg["entitas_font"],
        tanggal_cfg["entitas_font_size"], tanggal_cfg["entitas_min_font_size"],
        tanggal_cfg["entitas_max_width"],
    )
    _draw_left(draw, entitas_text, entitas_font, tanggal_cfg["left_x"],
               tanggal_cfg["entitas_color"], top=tanggal_cfg["entitas_top"])

    # 5) KANAN BAWAH — QR Code pengganti tanda tangan (blok lama sudah ditutup di langkah 0).
    #    QR memakai quiet zone putih bawaan (border_modules), tanpa kartu/bingkai abu.
    cert_id = str(enriched.get("id") or "").strip()
    verification_url = f"{BASE_URL}{quote(cert_id, safe='')}"
    qr_image = make_qr_image(verification_url)
    qr_w, qr_h = qr_image.size
    center_x = int(qr_cfg["center_x"])

    if qr_caption is None:
        caption_text = clean_text(
            load_settings().get("qr_caption", DEFAULT_QR_CAPTION),
            "Teks bawah QR", max_len=MAX_QR_CAPTION_LEN,
        )
    else:
        caption_text = clean_text(qr_caption, "Teks bawah QR", max_len=MAX_QR_CAPTION_LEN)

    caption_font = None
    caption_h = 0
    caption_gap = int(qr_cfg["caption_gap"])
    if caption_text:
        caption_font, _, _ = _fit_text(
            draw, caption_text, qr_cfg["caption_font"],
            qr_cfg["caption_font_size"], qr_cfg["caption_min_font_size"], qr_w,
        )
        caption_h = _ink_height(draw, caption_text, caption_font)
    total_h = qr_h + ((caption_gap + caption_h) if caption_text else 0)
    qr_x0 = center_x - qr_w // 2
    qr_y0 = int(min(qr_cfg["top"], qr_cfg["max_bottom"] - total_h))
    image.paste(qr_image, (qr_x0, qr_y0))
    draw = ImageDraw.Draw(image)

    if caption_text:
        _draw_centered(draw, caption_text, caption_font, center_x,
                       qr_cfg["caption_color"], top=qr_y0 + qr_h + caption_gap)

    return image


def _render_dynamic_detail(draw, layout: dict, enriched: dict, cfg: dict,
                           override_include_entity, period_text: str, ctype: str) -> None:
    """Gambar blok detail dinamis (label + titik dua + nilai) untuk EMP/TRN."""
    detail_cfg = layout["detail"]
    dyn = layout["dynamic_detail"]
    left_x = int(detail_cfg["left_x"])
    max_width = int(detail_cfg["max_width"])
    detail_color = detail_cfg["color"]
    base_min_size = int(detail_cfg["min_font_size"])
    location_text = format_location_display(cfg, enriched, override_include_entity)
    address_text = str(cfg["alamat"]).strip() or "—"

    if ctype == "employment":
        values = {
            "position": str(enriched.get("posisi") or "").strip() or "—",
            "division": str(enriched.get("divisi") or "").strip() or "—",
            "period": period_text,
            "location": location_text,
            "address": address_text,
        }
    else:
        values = {
            "program": (str(enriched.get("jenis") or "").strip()
                        or CERT_TYPES["training"]["default_jenis"]),
            "duration": training_duration_text(enriched),
            "period": period_text,
            "location": location_text,
            "address": address_text,
        }

    row_keys = list(dyn["row_keys"])
    wrap_keys = set(dyn.get("wrap_keys", ()))
    min_font_sizes = dyn.get("min_font_sizes", {})
    rendered: dict[str, dict] = {}
    heights: list[int] = []
    for row_key in row_keys:
        text = str(values.get(row_key) or "—").strip() or "—"
        if row_key in wrap_keys:
            if row_key == "location":
                wrap_w = int(detail_cfg["location_max_width"])
                wrap_lines = int(detail_cfg["location_max_lines"])
                wrap_gap = int(detail_cfg["location_gap"])
            else:
                wrap_w = int(detail_cfg["address_max_width"])
                wrap_lines = int(detail_cfg["address_max_lines"])
                wrap_gap = int(detail_cfg["address_gap"])
            lines, font = _layout_wrapped(
                draw, text, detail_cfg["font"], detail_cfg["font_size"],
                base_min_size, wrap_w, wrap_lines,
            )
            line_heights, total = _wrapped_block(lines, font, draw, wrap_gap)
            rendered[row_key] = {
                "kind": "wrap", "lines": lines, "font": font,
                "gap": wrap_gap, "heights": line_heights, "total": total,
            }
            heights.append(total)
        else:
            row_min = min(base_min_size, int(min_font_sizes.get(row_key, base_min_size)))
            font, _, _ = _fit_text(
                draw, text, detail_cfg["font"], detail_cfg["font_size"],
                row_min, max_width,
            )
            height = _ink_height(draw, text, font)
            rendered[row_key] = {"kind": "single", "text": text, "font": font, "total": height}
            heights.append(height)

    default_centers = [float(dyn["rows"][row_key]) for row_key in row_keys]
    centers = _compute_row_centers(
        default_centers, heights, 14, float(dyn["top_limit"]), float(dyn["bottom_limit"])
    )
    label_font = load_font(dyn["label_font"], int(dyn["label_font_size"]))
    colon_x = int(dyn["colon_x"])
    for label, row_key, center in zip(dyn["labels"], row_keys, centers):
        _draw_left(draw, label, label_font, dyn["label_x"], dyn["label_color"], center_y=center)
        _draw_centered(draw, ":", label_font, colon_x, dyn["label_color"], center_y=center)
        item = rendered[row_key]
        if item["kind"] == "single":
            _draw_left(draw, item["text"], item["font"], left_x, detail_color, center_y=center)
        else:
            cursor_y = center - item["total"] / 2
            for line, line_h in zip(item["lines"], item["heights"]):
                _draw_left(draw, line, item["font"], left_x, detail_color, top=cursor_y)
                cursor_y += line_h + item["gap"]


def _render_typed_certificate(cert: dict, ctype: str, override_include_entity=None,
                              qr_caption: str | None = None) -> Image.Image:
    """Render template Employment / Training dengan kalibrasi yang sama."""
    key = cert_branch_key(cert)
    cfg = get_branch(key)
    enriched = with_branch_defaults(cert)
    layout = LAYOUT_BY_TYPE[ctype]

    image = load_template_image(ctype)
    source = image.copy()
    draw = ImageDraw.Draw(image)
    white = layout["colors"]["white"]

    # 0) Bersihkan dekorasi QR/caption statis template (sudut siku + garis).
    qr_cfg = layout["qr"]
    cover = qr_cfg.get("signature_cover") or qr_cfg.get("cover")
    if cover:
        draw.rectangle([int(v) for v in cover], fill=white)

    # 0b) Kalibrasi vertikal -46 px: tutup band lama, tempel potongan asli.
    static_shift = layout["static_shift"]
    shift_y = int(static_shift["offset_y"])
    shift_bands = {
        band: tuple(int(v) for v in box)
        for band, box in static_shift["bands"].items()
    }
    for box in shift_bands.values():
        draw.rectangle(list(box), fill=white)
    for band in layout.get("paste_bands", ()):
        x0, y0, x1, y1 = shift_bands[band]
        image.paste(source.crop((x0, y0, x1, y1)), (x0, y0 + shift_y))
    draw = ImageDraw.Draw(image)

    # 1) REG
    reg_cfg = layout["reg"]
    if reg_cfg.get("cover"):
        draw.rectangle([int(v) for v in reg_cfg["cover"]], fill=white)
    nomor = str(enriched.get("nomor_sertifikat") or "—").strip()
    reg_text = f"{reg_cfg['prefix']}{nomor}"
    reg_font, _, _ = _fit_text(
        draw, reg_text, reg_cfg["font"],
        reg_cfg["font_size"], reg_cfg["min_font_size"], reg_cfg["max_width"],
    )
    _draw_left(draw, reg_text, reg_font, reg_cfg["left_x"], reg_cfg["color"], top=reg_cfg["top"])

    # 2) NAMA
    nama_cfg = layout["nama"]
    nama = str(enriched.get("nama") or "-").strip() or "-"
    name_lines, name_font = _layout_name(draw, nama, nama_cfg)
    heights = [_ink_height(draw, line, name_font) for line in name_lines]
    gap = int(round(getattr(name_font, "size", nama_cfg["multiline_min_size"])
                    * nama_cfg["line_gap_ratio"]))
    cursor_y = nama_cfg["zone_bottom"] - (sum(heights) + gap * (len(name_lines) - 1))
    for line, line_h in zip(name_lines, heights):
        _draw_left(draw, line, name_font, nama_cfg["left_x"], nama_cfg["color"], top=cursor_y)
        cursor_y += line_h + gap

    # 3) DETAIL dinamis
    detail_cfg = layout["detail"]
    raw_mulai = str(enriched.get("periode_mulai") or "").strip()
    raw_selesai = str(enriched.get("periode_selesai") or "").strip()
    if raw_mulai or raw_selesai:
        period_text = detail_cfg["period_format"].format(
            mulai=format_tanggal_english(raw_mulai, "—"),
            selesai=format_tanggal_english(raw_selesai, "—"),
        )
    else:
        period_text = "—"
    _render_dynamic_detail(
        draw, layout, enriched, cfg, override_include_entity, period_text, ctype
    )

    # 4) Tanggal + cabang + entitas
    tanggal_cfg = layout["tanggal"]
    tanggal_text = format_tanggal_english(enriched.get("tanggal_terbit"), "—")
    tanggal_font, _, _ = _fit_text(
        draw, tanggal_text, tanggal_cfg["font"],
        tanggal_cfg["font_size"], tanggal_cfg["min_font_size"], tanggal_cfg["max_width"],
    )
    _draw_left(draw, tanggal_text, tanggal_font, tanggal_cfg["left_x"],
               tanggal_cfg["color"], top=tanggal_cfg["top"])

    cabang_text = str(enriched.get("nama_cabang") or cfg["nama_cabang"]).strip()
    cabang_font, _, _ = _fit_text(
        draw, cabang_text, tanggal_cfg["cabang_font"],
        tanggal_cfg["cabang_font_size"], tanggal_cfg["cabang_min_font_size"],
        tanggal_cfg["cabang_max_width"],
    )
    _draw_left(draw, cabang_text, cabang_font, tanggal_cfg["left_x"],
               tanggal_cfg["cabang_color"], top=tanggal_cfg["cabang_top"])

    entitas_text = str(enriched.get("entitas") or cfg["entitas"]).strip()
    entitas_font, _, _ = _fit_text(
        draw, entitas_text, tanggal_cfg["entitas_font"],
        tanggal_cfg["entitas_font_size"], tanggal_cfg["entitas_min_font_size"],
        tanggal_cfg["entitas_max_width"],
    )
    _draw_left(draw, entitas_text, entitas_font, tanggal_cfg["left_x"],
               tanggal_cfg["entitas_color"], top=tanggal_cfg["entitas_top"])

    # 5) QR Code + caption (quiet zone putih bersih)
    cert_id = str(enriched.get("id") or "").strip()
    verification_url = f"{BASE_URL}{quote(cert_id, safe='')}"
    qr_image = make_qr_image(verification_url)
    qr_w, qr_h = qr_image.size
    center_x = int(qr_cfg["center_x"])

    if qr_caption is None:
        caption_text = clean_text(
            load_settings().get("qr_caption", DEFAULT_QR_CAPTION),
            "Teks bawah QR", max_len=MAX_QR_CAPTION_LEN,
        )
    else:
        caption_text = clean_text(qr_caption, "Teks bawah QR", max_len=MAX_QR_CAPTION_LEN)

    caption_font = None
    caption_h = 0
    caption_gap = int(qr_cfg["caption_gap"])
    if caption_text:
        caption_font, _, _ = _fit_text(
            draw, caption_text, qr_cfg["caption_font"],
            qr_cfg["caption_font_size"], qr_cfg["caption_min_font_size"], qr_w,
        )
        caption_h = _ink_height(draw, caption_text, caption_font)
    total_h = qr_h + ((caption_gap + caption_h) if caption_text else 0)
    qr_x0 = center_x - qr_w // 2
    qr_y0 = int(min(qr_cfg["top"], qr_cfg["max_bottom"] - total_h))
    image.paste(qr_image, (qr_x0, qr_y0))
    draw = ImageDraw.Draw(image)

    if caption_text:
        _draw_centered(draw, caption_text, caption_font, center_x,
                       qr_cfg["caption_color"], top=qr_y0 + qr_h + caption_gap)

    return image


def _unique_path(directory: Path, stem: str, suffix: str) -> Path:
    candidate = directory / f"{stem}{suffix}"
    counter = 2
    while candidate.exists():
        candidate = directory / f"{stem}-{counter}{suffix}"
        counter += 1
    return candidate


def generate_certificate_files(payload: dict) -> dict:
    """Generate PNG sertifikat untuk daftar ID tertentu atau seluruh cabang."""
    scope = str(payload.get("cabang") or "semua").strip().lower()
    ids = payload.get("ids")
    override_location = payload.get("location_include_entity")
    if isinstance(override_location, str) and not override_location.strip():
        override_location = None
    if override_location is not None:
        override_location = bool(parse_bool(override_location, "Format Location"))
    caption_override = payload.get("qr_caption") if "qr_caption" in payload else None
    raw_type_filter = payload.get("certificate_type") or payload.get("tipe") or ""
    type_filter = (normalize_cert_type(raw_type_filter)
                   if str(raw_type_filter).strip() else "")
    certificates = get_certificates_enriched()

    if isinstance(ids, list) and ids:
        wanted = {str(item).strip().upper() for item in ids if str(item).strip()}
        selected = []
        for cert in certificates:
            keys = {alias.upper() for alias in cert_lookup_keys(cert)}
            if keys & wanted:
                selected.append(cert)
        scope = "pilihan"
    elif scope and scope != "semua":
        get_branch(scope)
        selected = [cert for cert in certificates if cert.get("cabang") == scope]
    else:
        scope = "semua"
        selected = certificates

    if type_filter:
        selected = [cert for cert in selected if cert_type_key(cert) == type_filter]

    # Pastikan template untuk setiap tipe yang akan dirender tersedia lebih dulu.
    needed_types = sorted({cert_type_key(cert) for cert in selected}) or [DEFAULT_CERT_TYPE]
    try:
        for ctype in needed_types:
            resolve_template_path(ctype)
    except FileNotFoundError as exc:
        raise ValueError(str(exc)) from exc

    CERT_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    files: list[dict] = []
    skipped: list[str] = []
    paths: list[Path] = []

    for cert in selected:
        cert_id = str(cert.get("id") or "").strip()
        if not cert_id:
            skipped.append("entri tanpa ID dilewati")
            continue
        filename = f"{safe_id(cert_id)}_{slugify(cert.get('nama', ''))}.png"
        destination = CERT_OUTPUT_DIR / filename
        try:
            render_certificate_image(
                cert,
                override_include_entity=override_location,
                qr_caption=caption_override,
            ).save(destination, "PNG", optimize=True)
        except Exception as exc:  # noqa: BLE001 - lanjutkan sertifikat lain
            skipped.append(f"{cert_id}: gagal membuat gambar ({exc})")
            continue
        paths.append(destination)
        files.append({
            "id": cert_id,
            "nama": cert.get("nama", ""),
            "cabang": cert.get("cabang", ""),
            "certificate_type": cert_type_key(cert),
            "type_code": CERT_TYPES[cert_type_key(cert)]["kode"],
            "filename": filename,
            "url": f"/output_sertifikat/{quote(filename)}",
        })

    zip_info = None
    if paths:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        zip_name = _unique_path(CERT_OUTPUT_DIR, f"sertifikat_{safe_id(scope).lower()}_{stamp}", ".zip").name
        zip_path = CERT_OUTPUT_DIR / zip_name
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in paths:
                archive.write(path, arcname=path.name)
        zip_info = {"filename": zip_name, "url": f"/output_sertifikat/{quote(zip_name)}"}

    return {"scope": scope, "total": len(files), "files": files, "zip": zip_info, "skipped": skipped}


# ---------------------------------------------------------------------------
# HTTP SERVER
# ---------------------------------------------------------------------------
STATIC_MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".zip": "application/zip",
    ".csv": "text/csv; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
}
OUTPUT_FILE_RE = re.compile(r"^[A-Za-z0-9._-]+$")
API_PREFIX = "/api/"


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = int(status)
        self.message = message


def admin_credentials() -> tuple[str, str]:
    return os.environ.get("HALCOM_ADMIN_USER", "admin"), os.environ.get("HALCOM_ADMIN_PASSWORD", "")


class HalcomHandler(BaseHTTPRequestHandler):
    server_version = "HalcomCertificate/1.0"
    protocol_version = "HTTP/1.1"

    # ----- util respons ------------------------------------------------------
    def _security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")

    def _send_bytes(self, status: int, body: bytes, content_type: str, headers: dict | None = None) -> None:
        self.send_response(int(status))
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self._security_headers()
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

    def _send_json(self, payload, status: int = 200, headers: dict | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        extra = {"Cache-Control": "no-store"}
        extra.update(headers or {})
        self._send_bytes(status, body, "application/json; charset=utf-8", extra)

    def _send_api_error(self, status: int, message: str, headers: dict | None = None) -> None:
        self._send_json({"error": message}, status, headers)

    def _send_text(self, status: int, message: str) -> None:
        self._send_bytes(status, (message + "\n").encode("utf-8"), "text/plain; charset=utf-8",
                         {"Cache-Control": "no-store"})

    def _send_redirect(self, location: str) -> None:
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self._security_headers()
        self.end_headers()

    def _send_file(self, path: Path, download_name: str | None = None) -> None:
        try:
            body = path.read_bytes()
        except OSError:
            self._send_text(404, "File tidak ditemukan.")
            return
        content_type = STATIC_MIME.get(path.suffix.lower(), "application/octet-stream")
        headers = {"Cache-Control": "no-cache"}
        if download_name:
            headers["Content-Disposition"] = f'attachment; filename="{download_name}"'
        self._send_bytes(200, body, content_type, headers)

    # ----- autentikasi & keamanan -------------------------------------------
    def _is_authorized(self) -> bool:
        expected_user, password = admin_credentials()
        if not password:
            return True
        header = self.headers.get("Authorization", "")
        if not header.startswith("Basic "):
            return False
        try:
            decoded = base64.b64decode(header[6:].strip()).decode("utf-8")
        except Exception:  # noqa: BLE001
            return False
        if ":" not in decoded:
            return False
        user, supplied = decoded.split(":", 1)
        return hmac.compare_digest(user, expected_user) and hmac.compare_digest(supplied, password)

    def _require_admin(self) -> bool:
        if self._is_authorized():
            return True
        challenge = {"WWW-Authenticate": 'Basic realm="Halcom Admin", charset="UTF-8"'}
        path = urlparse(self.path).path
        if path.startswith(API_PREFIX):
            self._send_api_error(401, "Autentikasi diperlukan.", challenge)
        else:
            self._send_bytes(401, b"Autentikasi diperlukan.\n", "text/plain; charset=utf-8",
                             {**challenge, "Cache-Control": "no-store"})
        return False

    def _origin_allowed(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            return True
        host = self.headers.get("Host") or ""
        return origin.rstrip("/") in (f"http://{host}", f"https://{host}")

    def _read_body(self) -> bytes:
        raw_length = self.headers.get("Content-Length")
        try:
            length = int(raw_length or "0")
        except ValueError:
            raise ApiError(400, "Content-Length tidak valid.") from None
        if length < 0:
            raise ApiError(400, "Content-Length tidak valid.")
        if length > MAX_BODY_BYTES:
            raise ApiError(413, f"Ukuran permintaan melebihi batas {MAX_BODY_BYTES // (1024 * 1024)} MB.")
        data = self.rfile.read(length) if length else b""
        if len(data) != length:
            raise ApiError(400, "Data permintaan tidak lengkap.")
        return data

    def _read_json(self) -> dict:
        content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if content_type != "application/json":
            raise ApiError(415, "Content-Type harus application/json.")
        raw = self._read_body()
        if not raw:
            return {}
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError(400, "Body JSON tidak valid.") from None
        if not isinstance(payload, dict):
            raise ApiError(400, "Body JSON harus berupa object.")
        return payload

    # ----- routing GET -------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        try:
            self._handle_get()
        except ApiError as exc:
            self._send_api_error(exc.status, exc.message)
        except ValueError as exc:
            self._send_api_error(400, str(exc))
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            self._send_api_error(500, "Terjadi kesalahan pada server.")

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()

    def _handle_get(self) -> None:
        parsed = urlparse(self.path)
        try:
            path = unquote(parsed.path)
        except Exception:  # noqa: BLE001
            raise ApiError(400, "URL tidak valid.") from None
        query = parse_qs(parsed.query)

        if path.startswith(API_PREFIX):
            if not self._require_admin():
                return
            self._handle_api_get(path, query)
            return

        if path == "/admin":
            if not self._require_admin():
                return
            self._send_redirect("/admin.html")
            return

        if path in ("/admin.html", "/admin.js", "/admin.css"):
            if not self._require_admin():
                return
            self._send_static("admin" + Path(path).suffix)
            return

        if path.startswith("/output_sertifikat/"):
            if not self._require_admin():
                return
            self._serve_output(path[len("/output_sertifikat/"):], query)
            return

        if path == "/":
            self._send_static("index.html")
            return
        if path == "/favicon.ico":
            self._send_text(404, "Tidak ditemukan.")
            return
        self._send_static(path.lstrip("/"))

    def _send_static(self, relative: str) -> None:
        public_root = PUBLIC_DIR.resolve()
        try:
            candidate = (PUBLIC_DIR / relative).resolve()
        except (OSError, ValueError):
            self._send_text(404, "Halaman tidak ditemukan.")
            return
        try:
            candidate.relative_to(public_root)
        except ValueError:
            self._send_text(404, "Halaman tidak ditemukan.")
            return
        if candidate.is_dir():
            candidate = candidate / "index.html"
        if not candidate.is_file():
            self._send_text(404, "Halaman tidak ditemukan.")
            return
        self._send_file(candidate)

    def _serve_output(self, name: str, query: dict) -> None:
        if not name or not OUTPUT_FILE_RE.fullmatch(name):
            self._send_text(404, "File tidak ditemukan.")
            return
        output_root = CERT_OUTPUT_DIR.resolve()
        try:
            candidate = (CERT_OUTPUT_DIR / name).resolve()
            candidate.relative_to(output_root)
        except (OSError, ValueError):
            self._send_text(404, "File tidak ditemukan.")
            return
        if candidate.suffix.lower() not in (".png", ".zip") or not candidate.is_file():
            self._send_text(404, "File tidak ditemukan.")
            return
        force_download = candidate.suffix.lower() == ".zip" or query.get("download") == ["1"]
        self._send_file(candidate, download_name=name if force_download else None)

    def _handle_api_get(self, path: str, query: dict) -> None:
        if path == "/api/health":
            self._send_json({
                "ok": True,
                "branches": list(BRANCH_ORDER),
                "certificate_types": public_cert_type_list(),
            })
            return

        if path == "/api/branches":
            self._send_json({
                "branches": public_branch_list(),
                "certificate_types": public_cert_type_list(),
            })
            return

        if path == "/api/settings/branches":
            self._send_json({
                "settings": load_settings(),
                "branches": public_branch_list(),
                "certificate_types": public_cert_type_list(),
                "default_qr_caption": DEFAULT_QR_CAPTION,
            })
            return

        if path == "/api/certificates":
            certificates = get_certificates_enriched()
            branch = (query.get("cabang") or [""])[0].strip().lower()
            if branch:
                get_branch(branch)
                certificates = [cert for cert in certificates if cert.get("cabang") == branch]
            raw_type = ((query.get("certificate_type") or query.get("tipe") or [""])[0]).strip()
            if raw_type:
                wanted_type = normalize_cert_type(raw_type)
                certificates = [cert for cert in certificates
                                if cert_type_key(cert) == wanted_type]
            self._send_json({"certificates": certificates, "total": len(certificates)})
            return

        if path == "/api/next-number":
            branch = (query.get("cabang") or [""])[0]
            tanggal = (query.get("tanggal_terbit") or [""])[0]
            raw_type = ((query.get("certificate_type") or query.get("tipe") or [""])[0]).strip()
            cert_type = normalize_cert_type(raw_type) if raw_type else DEFAULT_CERT_TYPE
            with DATA_LOCK:
                certificates = [with_branch_defaults(cert) for cert in load_certificates()]
            self._send_json(build_preview(certificates, branch, tanggal, cert_type))
            return

        if path == "/api/template":
            raw_type = ((query.get("certificate_type") or query.get("tipe") or [""])[0]).strip()
            cert_type = normalize_cert_type(raw_type) if raw_type else DEFAULT_CERT_TYPE
            type_cfg = CERT_TYPES[cert_type]
            placeholder = {
                "nama": "Nama Lengkap Peserta",
                "certificate_type": cert_type,
                "jenis": type_cfg["default_jenis"],
                "posisi": "Web Developer Intern" if cert_type == "internship" else (
                    "Software Engineer" if cert_type == "employment" else ""),
                "divisi": "Engineering" if cert_type == "employment" else "",
                "durasi": "5 Days" if cert_type == "training" else "",
                "jam": "40" if cert_type == "training" else "",
                "location_include_entity": "true",
                "periode_mulai": "2026-08-05",
                "periode_selesai": "2026-12-18",
                "tanggal_terbit": "2026-12-18",
                "penandatangan": "",
                "instansi": "",
                "status": "VALID",
            }
            buffer = io.StringIO()
            writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
            headers = ["nama", "certificate_type", "jenis", "posisi", "divisi", "durasi",
                       "jam", "location_include_entity", "periode_mulai", "periode_selesai",
                       "tanggal_terbit", "penandatangan", "instansi", "status"]
            writer.writerow(headers)
            # Baris contoh di bawah dinonaktifkan (komentar) agar tidak ikut terbaca saat upload.
            buffer.write("# Contoh pengisian (hapus tanda # bila ingin memakai format):\r\n")
            buffer.write("# " + ";".join(placeholder[h] for h in headers) + "\r\n")
            body = ("\ufeff" + buffer.getvalue()).encode("utf-8")
            self._send_bytes(200, body, "text/csv; charset=utf-8", {
                "Content-Disposition": f'attachment; filename="template_peserta_{cert_type}.csv"',
                "Cache-Control": "no-store",
            })
            return

        raise ApiError(404, "Endpoint API tidak ditemukan.")

    # ----- routing POST ------------------------------------------------------
    def do_POST(self) -> None:  # noqa: N802
        try:
            self._handle_post()
        except ApiError as exc:
            self._send_api_error(exc.status, exc.message)
        except ValueError as exc:
            self._send_api_error(400, str(exc))
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            self._send_api_error(500, "Terjadi kesalahan pada server.")

    def _handle_post(self) -> None:
        parsed = urlparse(self.path)
        try:
            path = unquote(parsed.path)
        except Exception:  # noqa: BLE001
            raise ApiError(400, "URL tidak valid.") from None
        if not path.startswith(API_PREFIX):
            raise ApiError(404, "Endpoint API tidak ditemukan.")
        if not self._require_admin():
            return
        if not self._origin_allowed():
            raise ApiError(403, "Permintaan lintas situs ditolak.")
        query = parse_qs(parsed.query)

        if path == "/api/certificates":
            payload = self._read_json()
            record = add_certificate(payload)
            self._send_json({"certificate": record}, 201)
            return

        if path == "/api/import":
            filename = unquote(self.headers.get("X-File-Name") or "").strip()
            if not filename:
                raise ApiError(400, "Nama file tidak disertakan.")
            blob = self._read_body()
            if not blob:
                raise ApiError(400, "File kosong.")
            params = {key: values[0] for key, values in query.items() if values}
            result = import_certificates(filename, blob, params)
            self._send_json(result)
            return

        if path == "/api/certificates/generate":
            payload = self._read_json()
            result = generate_certificate_files(payload)
            self._send_json(result)
            return

        raise ApiError(404, "Endpoint API tidak ditemukan.")

    # ----- routing PUT -------------------------------------------------------
    def do_PUT(self) -> None:  # noqa: N802
        try:
            self._handle_put()
        except ApiError as exc:
            self._send_api_error(exc.status, exc.message)
        except ValueError as exc:
            self._send_api_error(400, str(exc))
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            self._send_api_error(500, "Terjadi kesalahan pada server.")

    def _handle_put(self) -> None:
        parsed = urlparse(self.path)
        try:
            path = unquote(parsed.path)
        except Exception:  # noqa: BLE001
            raise ApiError(400, "URL tidak valid.") from None
        if not path.startswith(API_PREFIX):
            raise ApiError(404, "Endpoint API tidak ditemukan.")
        if not self._require_admin():
            return
        if not self._origin_allowed():
            raise ApiError(403, "Permintaan lintas situs ditolak.")

        if path == "/api/settings/branches":
            payload = self._read_json()
            update_branch_settings(payload)
            self._send_json({
                "settings": load_settings(),
                "branches": public_branch_list(),
                "certificate_types": public_cert_type_list(),
                "default_qr_caption": DEFAULT_QR_CAPTION,
            })
            return

        raise ApiError(404, "Endpoint API tidak ditemukan.")


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------

class HalcomHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer yang tidak spam traceback saat browser menutup koneksi."""

    daemon_threads = True

    def handle_error(self, request, client_address) -> None:
        error = sys.exc_info()[1]
        if isinstance(error, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Server sertifikat digital Halcom (verifikasi + panel admin).")
    parser.add_argument("--host", default=os.environ.get("HALCOM_HOST", "127.0.0.1"),
                        help="Alamat bind (default 127.0.0.1; pakai 0.0.0.0 untuk jaringan lokal).")
    parser.add_argument("--port", type=int,
                        default=int(os.environ.get("HALCOM_PORT") or os.environ.get("PORT") or "8000"),
                        help="Port HTTP (default 8000; hormati env HALCOM_PORT atau PORT bila ada).")
    args = parser.parse_args(argv)

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

    try:
        httpd = HalcomHTTPServer((args.host, args.port), HalcomHandler)
    except OSError as exc:
        print(f"[GAGAL] Tidak dapat membuka {args.host}:{args.port} -> {exc}")
        print("        Kemungkinan port sudah dipakai. Coba: python server.py --port 8001")
        return 1

    _, password = admin_credentials()
    display_host = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
    base = f"http://{display_host}:{args.port}"
    line = "=" * 64
    print(line)
    print("  Halcom - Server Sertifikat Digital (Verifikasi + Panel Admin)")
    print(line)
    print(f"  Halaman verifikasi : {base}/")
    print(f"  Panel admin        : {base}/admin.html")
    print(f"  Data sertifikat    : {DATA_FILE}")
    print("  Cabang             : " + ", ".join(f"{k} ({BRANCH_CONFIG[k]['kode']})" for k in BRANCH_ORDER))
    if password:
        print(f"  Autentikasi admin  : AKTIF (Basic Auth, user: {admin_credentials()[0]})")
    else:
        print("  Autentikasi admin  : nonaktif (set env HALCOM_ADMIN_PASSWORD untuk mengaktifkan)")
    if args.host in ("0.0.0.0", "::"):
        print("  PERINGATAN         : server terbuka untuk jaringan lain; aktifkan HALCOM_ADMIN_PASSWORD.")
    print("  Tekan Ctrl+C untuk berhenti.")
    print(line)

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nServer dihentikan.")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
