# Sistem Verifikasi Sertifikat Digital - Halcom (Padang, Jakarta, Batam)

Situs verifikasi sertifikat berbasis **web statis** (HTML, CSS, JavaScript murni tanpa framework) + **panel admin** dan **server Python** untuk menerbitkan tiga tipe sertifikat (**Internship / Employment / Training**) di tiga cabang, import peserta massal (CSV/Excel), serta membuat gambar sertifikat dan QR Code. Setiap sertifikat mengarah ke halaman verifikasi dengan format:

```
https://teamhydtech.github.io/halcom-sertifikat/?id=024-HC-PDG-XII-2026
https://teamhydtech.github.io/halcom-sertifikat/?id=034-HC-PDG-INT-XII-2026
https://teamhydtech.github.io/halcom-sertifikat/?id=001-HC-PDG-EMP-XII-2026
https://teamhydtech.github.io/halcom-sertifikat/?id=001-HC-PDG-TRN-XII-2026
```

## Tipe Sertifikat

Konfigurasi tipe ada di `CERT_TYPES` pada `server.py`. Counter nomor dihitung **terpisah per (cabang, tipe)**.

| Key          | Kode  | Label      | Jenis default (`default_jenis`) | Template gambar               | Field khusus                                    | Judul template             |
| ------------ | ----- | ---------- | ------------------------------- | ----------------------------- | ----------------------------------------------- | -------------------------- |
| `internship` | `INT` | Internship | `Internship Program`            | `assets/template_sertifikat.webp` | `posisi` (opsional)                          | Certificate of Internship  |
| `employment` | `EMP` | Employment | `Employment`                    | `assets/template_employment.webp` | `posisi` (Position) & `divisi` (Division)    | Certificate of Employment  |
| `training`   | `TRN` | Training   | `Training Program`              | `assets/template_training.webp`   | `durasi` (maks. 60) & `jam` (angka 0..9999)  | Certificate of Completion  |

- Alias tipe yang diterima di API/import/CSV: `intern`, `magang`, `int`, `pkl`, `emp`, `kerja`, `employee`, `work`, `work_experience`, `trn`, `pelatihan`, `course`, `kursus` (tidak peka huruf besar/kecil).
- Data lama tanpa field `certificate_type` otomatis dianggap `internship`. Kode lama `MG` pada nomor/ID tetap dikenali sebagai alias `INT`.
- Pada halaman verifikasi, tipe ditampilkan sebagai badge (`INT · Internship`, `EMP · Employment`, `TRN · Training`).

## Daftar Cabang

Konfigurasi cabang ada di `BRANCH_CONFIG` pada `server.py`:

| Key       | Nama Cabang     | Entitas PT                      | Kode      | Kota    | Penandatangan default     | Alamat (`alamat`) |
| --------- | --------------- | ------------------------------- | --------- | ------- | ------------------------- | ----------------- |
| `padang`  | Halcom Padang   | PT Halcom Inovasi Teknologi     | `HC-PDG`  | Padang  | Manajemen Halcom Padang   | Auditorium Universitas Negeri Padang, Jl. Prof. Dr. Hamka, Air Tawar Bar., Kec. Padang Utara, Kota Padang, Sumatera Barat 25173 |
| `jakarta` | Halcom Jakarta  | PT Halcom Inovasi Teknologi     | `HIT-JKT` | Jakarta | Manajemen Halcom Jakarta  | Palma Tower, 20th Floor, Unit 2005, Jl. R.A. Kartini II-S Kav. 6, Pondok Pinang, Kebayoran Lama, Jakarta Selatan 12310 |
| `batam`   | Halcom Batam    | PT Halcom Integrated Solution   | `HIS-BTM` | Batam   | Manajemen Halcom Batam    | The Central Business Sukajadi, Blok B2 No. 03A, Sukajadi, Batam Kota, Batam, Kepulauan Riau 29444 |

Untuk mengganti kode cabang atau alamat, ubah nilai `kode` / `alamat` di `BRANCH_CONFIG`. Sertifikat lama yang sudah tercetak tetap terbaca karena ID/nomor tersimpan apa adanya di data.

Tampilan baris **Location** diatur oleh pengaturan cabang (`data/settings.json`, bisa diubah dari panel admin):

- Default semua cabang: `location_include_entity = false` -> `Location` berisi `{nama_cabang}`, mis. `Halcom Padang`.
- Bila diaktifkan untuk sebuah cabang: `Location` berisi `{nama_cabang} ({entitas})`, mis. `Halcom Padang (PT Halcom Inovasi Teknologi)` atau `Halcom Batam (PT Halcom Integrated Solution)`.
- Satu sertifikat dapat menimpanya lewat field `location_include_entity` (accordion **Format Location & Status** di form Issue atau kolom import). Urutan prioritas: override eksplisit saat render -> flag record -> default cabang dari pengaturan. Field `cabang` dan `entitas` di JSON tetap disimpan utuh.

## Aturan Penomoran (Otomatis, Terpisah per Cabang & Tipe)

Nomor dan ID **tidak diisi manual** - server menghitungnya dari urutan terbesar milik pasangan `(cabang, certificate_type)` yang dipilih:

```
nomor_sertifikat : {urutan 3 digit}/{kode cabang}/{kode tipe}/{bulan romawi}/{tahun}
id               : {urutan 3 digit}-{kode cabang}-{kode tipe}-{bulan romawi}-{tahun}
kode tipe        : INT (internship) | EMP (employment) | TRN (training)
```

Contoh untuk Padang, `18 Desember 2026` (XII/2026) dengan arsip 10 entri `024`-`033` (semua `internship`):

| Tipe         | Nomor berikutnya                | ID berikutnya                  |
| ------------ | ------------------------------- | ------------------------------ |
| `internship` | `034/HC-PDG/INT/XII/2026`       | `034-HC-PDG-INT-XII-2026`      |
| `employment` | `001/HC-PDG/EMP/XII/2026`       | `001-HC-PDG-EMP-XII-2026`      |
| `training`   | `001/HC-PDG/TRN/XII/2026`       | `001-HC-PDG-TRN-XII-2026`      |

- Counter **terpisah per cabang dan per tipe**. Jakarta/Batam mulai dari `001` untuk setiap tipe; `INT` melanjutkan arsip `MG` lama (mis. `033` -> `034`), sedangkan `EMP` dan `TRN` mulai dari `001`.
- Bulan romawi dan tahun mengikuti `tanggal_terbit` sertifikat. Tanggal `18 Desember 2026` -> `XII/2026`; `15 Januari 2027` -> `I/2027`.
- Bulan romawi: `I` Januari, `II` Februari, `III` Maret, `IV` April, `V` Mei, `VI` Juni, `VII` Juli, `VIII` Agustus, `IX` September, `X` Oktober, `XI` November, `XII` Desember.
- Data lama tanpa field `cabang` otomatis dianggap milik cabang `padang` (atau dideteksi dari kode di ID/nomor). Data lama tanpa `certificate_type` dianggap `internship`.
- Nomor lama berformat `MG` (mis. `024/HC-PDG/MG/XII/2026`) tetap tersimpan apa adanya di arsip dan tetap valid; pencarian publik/API menerima alias `MG` <-> `INT`.

## Struktur Folder

```
.
├── server.py                    # Server HTTP: verifikasi + API admin + generate gambar (stdlib + Pillow/openpyxl)
├── assets/
│   ├── template_sertifikat.webp # Template Internship (2336x1752, WebP lossless; piksel identik dengan PNG sumber)
│   ├── template_employment.webp # Template Employment (2336x1752, WebP lossless)
│   ├── template_training.webp   # Template Training   (2336x1752, WebP lossless)
│   ├── template_*.png           # PNG sumber (tidak diubah, dipakai sebagai fallback bila WebP hilang)
├── data/
│   ├── certificates.json        # Sumber data utama (daftar penerima sertifikat)
│   ├── settings.json            # Pengaturan cabang (Location) & teks QR, dibuat otomatis bila belum ada
├── public/
│   ├── index.html               # Halaman verifikasi (single page, mobile-first)
│   ├── style.css                # Tampilan halaman verifikasi
│   ├── app.js                   # Logika ?id= (termasuk alias MG<->INT), pencarian, render hasil
│   ├── admin.html               # Panel admin: Issue | Archive | Settings
│   ├── admin.css                # Tampilan panel admin
│   ├── admin.js                 # Logika panel admin (fetch API)
│   ├── data/
│   │   └── certificates.json    # Salinan otomatis dari data/ agar public/ siap deploy
├── scripts/
│   └── generate_qr.py           # Generator QR Code massal (PNG)
├── output_qr/                   # Hasil QR Code: {id}_{nama-slug}.png
├── output_sertifikat/           # Hasil generate gambar sertifikat (muncul setelah dipakai)
├── requirements.txt             # qrcode[pil], openpyxl
├── README.md
```

## 1. Menjalankan Server & Panel Admin

```bash
pip install -r requirements.txt
python server.py
```

Lalu buka:

- Halaman verifikasi: <http://127.0.0.1:8000/>
- Panel admin: <http://127.0.0.1:8000/admin.html>
- Contoh sertifikat valid: <http://127.0.0.1:8000/?id=024-HC-PDG-XII-2026>
- Alias MG -> INT: <http://127.0.0.1:8000/?id=034/HC-PDG/MG/XII/2026> (bila sertifikat `034` sudah ada) atau nomor lama `024/HC-PDG/INT/XII/2026`

Opsi & environment variable:

| Opsi / Env               | Default     | Keterangan                                                        |
| ------------------------ | ----------- | ----------------------------------------------------------------- |
| `--host` / `HALCOM_HOST` | `127.0.0.1` | Alamat bind. Pakai `0.0.0.0` untuk akses jaringan lain (aktifkan password!). |
| `--port` / `HALCOM_PORT` | `8000`      | Port HTTP.                                                        |
| `HALCOM_ADMIN_USER`      | `admin`     | Username Basic Auth untuk admin & API.                            |
| `HALCOM_ADMIN_PASSWORD`  | _(kosong)_  | Bila diisi, panel admin, API, dan `output_sertifikat/` dilindungi Basic Auth. Halaman verifikasi publik tetap terbuka. |

Contoh mengaktifkan autentikasi (PowerShell):

```powershell
$env:HALCOM_ADMIN_USER = "admin"
$env:HALCOM_ADMIN_PASSWORD = "ganti-dengan-password-kuat"
python server.py
```

Contoh di Linux/macOS: `HALCOM_ADMIN_PASSWORD='password-kuat' python server.py`.

### Fitur Panel Admin

Panel admin memakai navigasi tiga tab: **Issue | Archive | Settings** (plus tautan **Verify** ke halaman publik).

- **Issue** - form dua kolom di desktop (stack di mobile) dengan segmented control **INT / EMP / TRN**:
  - Field esensial per tipe: Cabang, Tanggal Terbit, Nama Penerima (otomatis kapital), Program/Jenis (default per tipe; disembunyikan & diisi otomatis untuk Employment), lalu field khusus: **Posisi** (opsional untuk Internship, wajib untuk Employment), **Divisi** (Employment), **Durasi** & **Jam** (Training), serta Periode Mulai/Selesai.
  - Accordion **Format Location & Status** menyimpan override `location_include_entity` (`Default cabang` / `Cabang saja` / `Cabang + PT`) dan status (`VALID`, `DICABUT`, `KEDALUWARSA`).
  - Panel kanan sticky menampilkan **Next Number** (ID & nomor berikutnya sesuai cabang + tipe), mode **Location** aktif, serta hasil terakhir (link verifikasi, PNG, ZIP).
  - Tombol **Bulk CSV/XLSX** membuka panel import massal (cabang, tanggal fallback, tipe default, file `.csv`/`.xlsx`; unduh template per tipe lewat `/api/template?certificate_type=`). Baris valid langsung disimpan; baris bermasalah dilaporkan per nomor baris tanpa membatalkan baris lain.
- **Archive** - tabel 9 kolom (`No, Tipe, ID Sertifikat, Nomor Sertifikat, Nama Penerima, Cabang, Tanggal Terbit, Status, Aksi`) dengan filter **Cabang**, **Tipe**, dan pencarian nama/ID/nomor. Status tampil sebagai badge `VALID` atau `REVOKED` (status non-VALID). Tombol **Generate PNG / ZIP** mengikuti filter aktif; setiap baris punya tombol **Verify**, **PNG**, dan **Generate ZIP**.
- **Settings** - tiga toggle `location_include_entity` per cabang (Padang/Jakarta/Batam) dengan pratinjau teks Location, plus teks di bawah QR Code (default `SCAN TO VERIFY`, boleh diisi teks lain atau dikosongkan). Perubahan disimpan ke `data/settings.json`, langsung disinkronkan ke `data/certificates.json` + `public/data/certificates.json`, dan dipakai saat membuat gambar. API: `GET`/`PUT /api/settings/branches`.
- Gambar sertifikat otomatis memakai data cabang: **Location** mengikuti pengaturan cabang/flag record (default `{nama_cabang}`), **Address** dari `alamat` di `BRANCH_CONFIG`, serta nama cabang & entitas PT di bawah label `DATE`.

### Template & Tata Letak Gambar Sertifikat

Generate gambar memakai template Canva kosongan **2336x1752 px** sesuai tipe: `assets/template_sertifikat.webp` (INT), `assets/template_employment.webp` (EMP), dan `assets/template_training.webp` (TRN). Ketiganya disimpan sebagai **WebP lossless** (piksel identik dengan PNG sumber; PNG sumber tidak diubah dan dipakai sebagai fallback bila WebP tidak ada). Semua file dibaca dengan `.convert("RGB")` sehingga output peserta berformat `.png` 2336x1752 RGB. Bingkai, logo, judul, kalimat isi, garis/label, dan garis tanda tangan berasal dari template; server hanya menutup blok tanda tangan lama lalu menggambar elemen dinamis.

Tata letak **Internship** (sama seperti sebelumnya, semua koordinat di `LAYOUT_CONFIG["internship"]`):

- Kalibrasi vertikal `static_shift = -46 px`: elemen statis di bawah `REG` (`This is to certify that`, garis nama, `has successfully completed`, label detail, kalimat apresiasi, garis/label `DATE`) disalin dari piksel template ke posisi `y - 46 px`, area lama ditutup putih. Logo, judul, dan bingkai tidak bergeser. `signature_cover = (1360, 1330, 2000, 1615)` tidak ikut tergeser.
- **REG**: `REG: {nomor_sertifikat}` di bawah judul, rata kiri.
- **Nama penerima**: bold `#0B2E59`, rata kiri di atas garis; font menyusut otomatis, maksimal 2 baris.
- **Blok detail**: layout 4 baris (`Program`, `Period`, `Location`, `Address`) bila `posisi` kosong; layout 5 baris (`Program`, `Position`, `Period`, `Location`, `Address`) bila `posisi` terisi. Semua titik dua memakai satu kolom X (`colon_x = 575`), baris dinamis dirapatkan, dan teks panjang menyusut otomatis. `Location` dan `Address` word-wrap maksimal 2 baris.
- **Tanggal terbit**: format Inggris `December 18, 2026` di atas garis `DATE`; di bawah label `DATE` ditulis `{nama_cabang}` dan `{entitas}`.
- **QR verifikasi**: blok tanda tangan lama ditutup putih; QR Code 294 px (termasuk quiet zone putih 4 modul, tanpa bingkai/kartu abu) ditempatkan di kanan bawah (`top: 1202`, `max_bottom: 1566`) dengan caption default `SCAN TO VERIFY` di bawahnya (dapat diubah/dikosongkan). QR berisi `https://teamhydtech.github.io/halcom-sertifikat/?id={id}`.

Tata letak **Employment** (`EMPLOYMENT_LAYOUT`) dan **Training** (`TRAINING_LAYOUT`) memakai kalibrasi vertikal dan blok QR yang sama, dengan blok detail digambar ulang secara dinamis (label + titik dua + nilai, baris otomatis dirapatkan dalam batas `top_limit 918` .. `bottom_limit 1222`, font minimal 12 px):

| Template   | Label baris detail                                                | Sumber nilai |
| ---------- | ----------------------------------------------------------------- | ------------ |
| Employment | `Position`, `Division`, `Period`, `Location`, `Address`           | `posisi`, `divisi`, periode Inggris, Location mengikuti pengaturan/flag, `alamat` cabang |
| Training   | `Program`, `Duration`, `Period`, `Location`, `Address`            | `jenis` (default `Training Program`), durasi gabungan (mis. `5 Days (40 Hours)` / `40 Hours` / `—`), periode Inggris, Location, `alamat` cabang |

Catatan: logo dan judul adalah bagian statis template; ganti file template bila ingin tampilan berbeda. Font memakai Segoe UI di Windows dan otomatis fallback ke DejaVu/Liberation di Linux/macOS.

### Format File Massal (CSV / XLSX)

Kolom yang dikenali (huruf besar/kecil dan beberapa alias seperti `nama_penerima`, `tgl_terbit`, `position`, `division`, `duration`, `hours`, `type`, `tipe` diterima):

| Kolom                     | Wajib | Keterangan                                                                        |
| ------------------------- | :---: | --------------------------------------------------------------------------------- |
| `nama`                    |  ya   | Nama penerima (otomatis diubah ke huruf besar)                                     |
| `certificate_type`        | tidak | `internship` / `employment` / `training` (atau alias `INT`/`EMP`/`TRN`, `magang`, `kerja`, `pelatihan`); kosong -> tipe default form massal (`internship`) |
| `jenis`                   | tidak | Kosong -> jenis default per tipe (`Internship Program` / `Employment` / `Training Program`), atau `jenis` default dari form massal |
| `posisi`                  | tidak | Position / role (maks. 100 karakter; alias: `position`, `role`, `jabatan`); kosong -> baris Position/`—` |
| `divisi`                  | tidak | Division khusus Employment (maks. 100 karakter; alias: `division`, `department`, `departemen`) |
| `durasi`                  | tidak | Durasi khusus Training, mis. `5 Days` (maks. 60 karakter; alias: `duration`)        |
| `jam`                     | tidak | Jumlah jam khusus Training, angka 0..9999 (alias: `hours`, `hour`, `total_jam`)     |
| `location_include_entity` | tidak | `true/false/1/0/yes/no/ya/tidak` (alias: `include_entity`, `tampilkan_entitas`); kosong -> ikut default cabang di pengaturan |
| `periode_mulai`           | tidak | Tanggal mulai magang/kerja/pelatihan                                              |
| `periode_selesai`         | tidak | Tanggal selesai magang/kerja/pelatihan                                            |
| `tanggal_terbit`          | tidak | Kosong -> pakai tanggal fallback dari form massal                                  |
| `penandatangan`           | tidak | Kosong -> default cabang                                                           |
| `instansi`                | tidak | Kosong -> nama cabang                                                              |
| `status`                  | tidak | `VALID` (default), `DICABUT`, atau `KEDALUWARSA`                                   |

- CSV boleh memakai pemisah `;` atau `,`; encoding UTF-8 (BOM dari Excel aman). Baris yang sel pertamanya diawali `#` dianggap komentar dan dilewati (template memakai baris contoh `#`).
- Format tanggal yang diterima: `2026-12-18`, `18/12/2026`, `18-12-2026`, `18.12.2026`, `18 Desember 2026`, `18 December 2026` (termasuk singkatan bulan seperti `Des`/`Dec`, `Agu`/`Aug`).
- File `.xlsx` dibaca dengan `openpyxl` (sel tanggal asli Excel dikonversi otomatis). File `.xls` lama harap disimpan ulang sebagai `.xlsx`.
- Nomor urut, ID, cabang, kota, dan entitas PT diisi otomatis oleh server. Satu file boleh mencampur beberapa tipe lewat kolom `certificate_type`; counter masing-masing tipe tetap terpisah.
- Template CSV (`/api/template?certificate_type=internship|employment|training`) memuat seluruh kolom di atas beserta baris contoh berawalan `#` yang diabaikan saat import.

## 2. Skema Data (`data/certificates.json`)

Berupa array of objects. Field utama:

| Field              | Wajib | Keterangan                                                              |
| ------------------ | :---: | ----------------------------------------------------------------------- |
| `id`               |  ya   | ID unik untuk URL & QR (contoh: `034-HC-PDG-INT-XII-2026`, `001-HC-PDG-EMP-XII-2026`) |
| `nomor_sertifikat` |  ya   | Nomor tercetak (contoh: `034/HC-PDG/INT/XII/2026`; arsip lama: `024/HC-PDG/MG/XII/2026`) |
| `certificate_type` | tidak | `internship` (default bila kosong), `employment`, atau `training`        |
| `nama`             |  ya   | Nama penerima (huruf besar)                                             |
| `jenis`            |  ya   | Program / jenis sertifikat (default `Internship Program` / `Employment` / `Training Program` sesuai tipe) |
| `posisi`           | tidak | Posisi / role (opsional; default kosong; maks. 100 karakter)            |
| `divisi`           | tidak | Khusus `employment`: divisi/department (maks. 100 karakter)             |
| `durasi`           | tidak | Khusus `training`: durasi pelatihan (maks. 60 karakter, mis. `5 Days`)  |
| `jam`              | tidak | Khusus `training`: jumlah jam, angka 0..9999                            |
| `periode_mulai`    |  ya   | Tanggal mulai (`05 Agustus 2026`)                                       |
| `periode_selesai`  |  ya   | Tanggal selesai                                                         |
| `tanggal_terbit`   |  ya   | Tanggal sertifikat diterbitkan                                          |
| `penandatangan`    |  ya   | Nama/jabatan penandatangan                                              |
| `instansi`         |  ya   | Nama instansi penerbit                                                  |
| `status`           |  ya   | `VALID` untuk berlaku; nilai lain ditandai **REVOKED / TIDAK VALID**    |
| `cabang`           | tidak | `padang`, `jakarta`, atau `batam` (data lama tanpa ini = `padang`)      |
| `nama_cabang`      | tidak | Diisi server, mis. `Halcom Batam`                                       |
| `kota`             | tidak | Diisi server, mis. `Batam`                                              |
| `entitas`          | tidak | Diisi server, mis. `PT Halcom Integrated Solution`                      |
| `alamat`           | tidak | Diisi server dari `alamat` cabang di `BRANCH_CONFIG`                    |
| `location_include_entity` | tidak | Override tampilan `Location` untuk record ini (`true`/`false`); bila tidak ada -> ikut default cabang di `data/settings.json` |
| `location_display` | tidak | Hasil olahan server untuk halaman verifikasi, mis. `Halcom Padang` atau `Halcom Padang (PT Halcom Inovasi Teknologi)`; disinkronkan ulang saat pengaturan cabang berubah |

Contoh entri `employment` cabang Batam:

```json
{
  "id": "001-HIS-BTM-EMP-XII-2026",
  "nomor_sertifikat": "001/HIS-BTM/EMP/XII/2026",
  "certificate_type": "employment",
  "nama": "NAMA LENGKAP KARYAWAN",
  "jenis": "Employment",
  "posisi": "Software Engineer",
  "divisi": "Engineering",
  "periode_mulai": "05 Agustus 2026",
  "periode_selesai": "18 Desember 2026",
  "tanggal_terbit": "18 Desember 2026",
  "penandatangan": "Manajemen Halcom Batam",
  "instansi": "Halcom Batam",
  "status": "VALID",
  "cabang": "batam",
  "nama_cabang": "Halcom Batam",
  "kota": "Batam",
  "entitas": "PT Halcom Integrated Solution",
  "alamat": "The Central Business Sukajadi, Blok B2 No. 03A, Sukajadi, Batam Kota, Batam, Kepulauan Riau 29444",
  "location_display": "Halcom Batam"
}
```

Contoh entri `training`:

```json
{
  "id": "001-HC-PDG-TRN-XII-2026",
  "nomor_sertifikat": "001/HC-PDG/TRN/XII/2026",
  "certificate_type": "training",
  "nama": "NAMA PESERTA PELATIHAN",
  "jenis": "Training Program",
  "posisi": "",
  "durasi": "5 Days",
  "jam": 40,
  "periode_mulai": "13 Desember 2026",
  "periode_selesai": "18 Desember 2026",
  "tanggal_terbit": "18 Desember 2026",
  "penandatangan": "Manajemen Halcom Padang",
  "instansi": "Halcom Padang",
  "status": "VALID",
  "cabang": "padang",
  "nama_cabang": "Halcom Padang",
  "kota": "Padang",
  "entitas": "PT Halcom Inovasi Teknologi",
  "alamat": "Auditorium Universitas Negeri Padang, Jl. Prof. Dr. Hamka, Air Tawar Bar., Kec. Padang Utara, Kota Padang, Sumatera Barat 25173",
  "location_display": "Halcom Padang"
}
```

Catatan:

- Cara termudah menambah data adalah lewat **panel admin** - `data/certificates.json` dan salinan `public/data/certificates.json` ditulis bersamaan secara atomik dan identik.
- Jika mengedit `data/certificates.json` manual (atau memakai data lama tanpa field cabang/tipe), jalankan `python scripts/generate_qr.py` untuk menyalin data ke `public/data/certificates.json`, atau salin manual filenya.
- Data lama tanpa `cabang`/`entitas`/`certificate_type` tetap tampil benar di halaman verifikasi (default Padang / PT Halcom Inovasi Teknologi / internship) dan otomatis dilengkapi saat server menyimpan perubahan berikutnya.
- Pengaturan cabang & QR disimpan di `data/settings.json`. Bila file belum ada, server memakai default (semua `location_include_entity = false`, `qr_caption = "SCAN TO VERIFY"`) dan membuatnya saat pengaturan pertama kali disimpan. Sertakan file ini dalam backup bila ingin mempertahankan pengaturan.

## 3. Cara Kerja Halaman Verifikasi

- `?id=` dicocokkan ke `id` **atau** `nomor_sertifikat` (tidak peka huruf besar/kecil; ID juga cocok tanpa tanda hubung, mis. `024hcpdgxii2026`). Lookup juga menerima alias kode lama `MG` <-> `INT` untuk tipe internship (mis. `034/HC-PDG/MG/XII/2026` atau `034-HC-PDG-MG-XII-2026` menemukan sertifikat `034-HC-PDG-INT-XII-2026`).
- Jika cocok dan `status` = `VALID`: tampil badge hijau **TERVERIFIKASI / VALID**, badge tipe (**INT · Internship** / **EMP · Employment** / **TRN · Training**), ID sertifikat, dan kartu detail: Nomor Sertifikat, Program/Jenis, **Posisi** (hanya jika field `posisi` terisi), **Divisi** (employment, bila terisi), **Durasi** (training, bila terisi; format `5 Days (40 Hours)`), Periode (label `Periode Magang` / `Masa Kerja` / `Periode Pelatihan` sesuai tipe), Tanggal Terbit, Penandatangan, Instansi, **Location** (mengikuti `location_display` aktif), **Cabang**, dan **Entitas Perusahaan (PT)**. Field `Location` tetap tampil walaupun tanpa PT (mis. `Halcom Padang`), dan baris `Cabang`/`Entitas` tetap tersedia. Semua nilai dirender sebagai teks aman (bukan HTML).
- Jika status bukan `VALID`: tampil badge merah **TIDAK VALID** beserta catatan status; field khusus (`Location`, `Cabang`, `Entitas`) tidak ditampilkan.
- Jika tanpa `?id=`: tampil panduan + kotak input. Jika ID tidak ditemukan: tampil pesan **Sertifikat Tidak Ditemukan** + kotak input (terisi ID sebelumnya) untuk coba lagi.
- Pencarian manual menerima ID maupun nomor sertifikat, dan URL ikut diperbarui ke ID kanonik agar hasilnya bisa dibagikan.

Halaman verifikasi juga bisa dijalankan tanpa `server.py` (mode statis murni) lewat `python -m http.server 8000`:

- Root proyek: <http://localhost:8000/public/> (atau `/public/?id=...`)
- Dari dalam folder `public/`: <http://localhost:8000/?id=024-HC-PDG-XII-2026>

Jangan membuka `index.html` langsung lewat double-click (`file://`), karena browser memblokir pembacaan `certificates.json` melalui `fetch`.

## 4. Generate QR Code Massal

```bash
python scripts/generate_qr.py
```

> Butuh Python 3.10+ (versi terbaru library `qrcode`). Jika memakai Python lebih lama, install versi `qrcode==7.4.2`.

Sebelum mencetak, ganti `BASE_URL` di bagian atas `scripts/generate_qr.py` bila domain final berbeda:

```python
BASE_URL = "https://teamhydtech.github.io/halcom-sertifikat/?id="
```

Yang dilakukan script:

- Membaca semua entri dari `data/certificates.json` (semua cabang & tipe).
- Membuat QR Code dengan `error_correction=ERROR_CORRECT_H`, `box_size=10`, `border=2`, warna hitam di atas latar putih.
- Menyimpan file ke `output_qr/{id}_{nama_slug}.png`, contoh: `output_qr/024-HC-PDG-XII-2026_belfa-jeni-ferli.png`.
- Menyalin `data/certificates.json` ke `public/data/certificates.json`.
- Mencetak ringkasan jumlah QR yang berhasil dibuat dan lokasi folder output.

Script bisa dijalankan dari folder mana pun. Entri tanpa `id` atau dengan `id` duplikat akan dilewati dan dilaporkan di terminal.

## 5. API Ringkas (server.py)

Semua respons JSON, same-origin. Jika `HALCOM_ADMIN_PASSWORD` diset, seluruh endpoint di bawah memerlukan Basic Auth.

| Method & Path | Keterangan |
| ------------- | ---------- |
| `GET /api/health` | Status server: `{ok, branches, certificate_types}`. |
| `GET /api/branches` | Daftar 3 cabang beserta konfigurasi (`key`, `nama_cabang`, `entitas`, `kode`, `kota`, `penandatangan_default`, `alamat`, `location_include_entity` aktif dari pengaturan) + `certificate_types`. |
| `GET /api/settings/branches` | Ambil pengaturan aktif (`settings.branches.{padang,jakarta,batam}.location_include_entity`, `settings.qr_caption`, `default_qr_caption`, `branches`, `certificate_types`). |
| `PUT /api/settings/branches` | Ubah pengaturan. Body JSON `{ "branches": { "padang": { "location_include_entity": true }, ... }, "qr_caption": "QR Verification" }`. Validasi boolean & caption maks. 60 karakter (string kosong diperbolehkan). Menyimpan ke `data/settings.json`, menyinkronkan ulang `location_display` di kedua file data (field lain termasuk `certificate_type` & field khusus tetap utuh), dan mengembalikan `settings` + `branches` terbaru. |
| `GET /api/certificates?cabang=&certificate_type=` | Daftar sertifikat (opsional filter cabang & tipe; alias `?tipe=`) + `total`; data lama dilengkapi field cabang, `certificate_type`, `posisi`, `alamat`, dan `location_display`. |
| `GET /api/next-number?cabang=&tanggal_terbit=&certificate_type=` | Pratinjau nomor & ID berikutnya untuk cabang, tanggal terbit, dan tipe terpilih (alias `tipe`). Respons menyertakan `certificate_type`, `type_code`, `type_label`, `nomor_sertifikat`, `id`, `kota_tanggal`, `entitas`, `nama_cabang`, `penandatangan`. |
| `GET /api/template?certificate_type=` | Unduh template CSV (`;`, UTF-8 BOM) untuk tipe terpilih dengan kolom `nama; certificate_type; jenis; posisi; divisi; durasi; jam; location_include_entity; periode_mulai; periode_selesai; tanggal_terbit; penandatangan; instansi; status` dan baris contoh `#`. |
| `POST /api/certificates` | Tambah satu sertifikat (JSON). Wajib: `cabang`, `nama`, `periode_mulai`, `periode_selesai`, `tanggal_terbit`. Opsional: `certificate_type` (default `internship`), `jenis` (default per tipe), `posisi` (maks. 100), `divisi` (employment, maks. 100), `durasi` (training, maks. 60), `jam` (training, 0..9999), `location_include_entity` (boolean), `penandatangan`, `instansi`, `status`. |
| `POST /api/import?cabang=&tanggal_terbit=&jenis=&certificate_type=` | Import CSV/XLSX. Body = isi file biner, header `X-File-Name` (URI-encoded). `certificate_type` menjadi tipe default baris yang tidak mencantumkan kolom tipe. Mendukung kolom `posisi`, `divisi`, `durasi`, `jam`, `location_include_entity`. Mengembalikan `created`, `errors`, `total_rows`, `certificate_type`, `branch`, `nama_cabang`. |
| `POST /api/certificates/generate` | Body JSON `{ "cabang": "semua" \| "padang" \| "jakarta" \| "batam", "ids": ["..."], "certificate_type": "internship" \| "employment" \| "training" (opsional), "location_include_entity": true/false (opsional), "qr_caption": "..." (opsional) }` -> membuat PNG (dan ZIP) di `output_sertifikat/`. `ids` menerima alias `MG` <-> `INT`. Override `location_include_entity` dan `qr_caption` hanya berlaku untuk generate tersebut. Hasil tiap file menyertakan `certificate_type` & `type_code`. |

## 6. Deploy ke Hosting

### A. Hanya halaman verifikasi (statis murni)

1. Pastikan `data/certificates.json` sudah tersalin ke `public/data/certificates.json` (jalankan `python scripts/generate_qr.py` atau salin manual).
2. Deploy folder **`public/`** sebagai root situs ke Netlify / Cloudflare Pages / Vercel / GitHub Pages / cPanel. Bila tidak memakai panel admin di hosting, file `admin.html`, `admin.css`, `admin.js` boleh dihapus dari hasil deploy.
3. Arahkan domain/subdomain, misalnya `verify.halcompadang.com`, lalu aktifkan HTTPS. Pastikan `BASE_URL` di `scripts/generate_qr.py` sama dengan URL final sebelum QR dicetak.

Alternatif: deploy seluruh proyek dari root dan akses lewat `/public/` - `app.js` otomatis mencoba `data/certificates.json` lalu `../data/certificates.json`.

### B. Dengan panel admin

Jalankan `python server.py` di server/VPS (di belakang reverse proxy Nginx/Caddy dengan HTTPS), lalu arahkan domain ke port tersebut. **Wajib** set `HALCOM_ADMIN_PASSWORD` yang kuat bila server dapat diakses dari jaringan lain. Lindungi juga folder `data/` agar tidak ikut tersaji sebagai file statis oleh reverse proxy.

## Catatan Keamanan & Batasan

- Verifikasi bersifat statis: seluruh isi `public/data/certificates.json` dapat dibaca siapa pun yang membuka situs. **Jangan menyimpan data pribadi sensitif** (NIK, nomor HP, email, alamat) di file tersebut - cukup data yang memang tercetak di sertifikat.
- Tanpa `HALCOM_ADMIN_PASSWORD`, panel admin & API terbuka tanpa login. Itu aman hanya untuk pemakaian lokal di `127.0.0.1`; untuk jaringan/produksi selalu aktifkan password.
- Server menolak permintaan POST/PUT lintas origin (header `Origin` tidak cocok dengan `Host`), mewajibkan `Content-Type: application/json` untuk POST/PUT JSON, memvalidasi path file, dan mengirim header keamanan dasar (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Cache-Control: no-store` untuk API). Untuk produksi, tetap gunakan HTTPS/reverse proxy dan backup rutin `data/certificates.json` serta `data/settings.json`.
- Seluruh data di halaman verifikasi dan panel admin dirender sebagai teks (bukan HTML), sehingga nama berisi karakter khusus tidak dieksekusi sebagai skrip.
- File di `output_sertifikat/` tidak dibersihkan otomatis; hapus manual bila sudah tidak diperlukan.
