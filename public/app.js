/* ==========================================================================
   Halcom Padang — Sistem Verifikasi Sertifikat Digital
   Logika halaman: membaca ?id= dari URL, mencocokkan ke data/certificates.json,
   lalu merender status verifikasi. Tanpa framework, tanpa dependensi.
   ========================================================================== */
(() => {
  'use strict';

  /* ------------------------------------------------------------------------
   * Konfigurasi
   * ---------------------------------------------------------------------- */

  // Urutan sumber data:
  // 1) "data/certificates.json"    -> saat folder public/ di-deploy sebagai web root
  // 2) "../data/certificates.json" -> saat halaman dibuka dari root proyek
  const DATA_SOURCES = ['data/certificates.json', '../data/certificates.json'];

  const DEFAULT_TITLE = 'Verifikasi Sertifikat — Halcom';
  const TITLE_NOT_FOUND = 'Sertifikat Tidak Ditemukan — Halcom';
  const TITLE_ERROR = 'Gagal Memuat Data — Halcom';
  const TITLE_LOADING = 'Memeriksa Sertifikat — Halcom';
  const MAX_QUERY_LENGTH = 120;

  // Data cabang untuk halaman verifikasi statis. Dipakai untuk menampilkan field
  // Cabang & Entitas dan menjadi fallback bagi data lama yang belum punya `cabang`
  // (otomatis dianggap cabang padang).
  const BRANCH_DEFAULTS = {
    padang: { nama_cabang: 'Halcom Padang', entitas: 'PT Halcom Inovasi Teknologi' },
    jakarta: { nama_cabang: 'Halcom Jakarta', entitas: 'PT Halcom Inovasi Teknologi' },
    batam: { nama_cabang: 'Halcom Batam', entitas: 'PT Halcom Integrated Solution' },
  };
  const DEFAULT_BRANCH_KEY = 'padang';

  // Tipe sertifikat resmi + kode penomoran. Data lama tanpa `certificate_type`
  // dianggap internship (kode lama MG tetap dikenali).
  const CERT_TYPE_INFO = {
    internship: { key: 'internship', kode: 'INT', label: 'Internship' },
    employment: { key: 'employment', kode: 'EMP', label: 'Employment' },
    training: { key: 'training', kode: 'TRN', label: 'Training' },
  };
  const CERT_TYPE_ALIASES = {
    internship: 'internship', intern: 'internship', magang: 'internship', int: 'internship', pkl: 'internship',
    employment: 'employment', employee: 'employment', kerja: 'employment', emp: 'employment', work: 'employment',
    training: 'training', pelatihan: 'training', trn: 'training', course: 'training', kursus: 'training',
  };

  /* ------------------------------------------------------------------------
   * Ikon (markup statis milik sendiri — tidak pernah memuat data pengguna)
   * ---------------------------------------------------------------------- */

  const ICONS = {
    check:
      '<svg viewBox="0 0 24 24" fill="none"><path d="M5 12.6l4.4 4.4L19 7.4" stroke="currentColor" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    cross:
      '<svg viewBox="0 0 24 24" fill="none"><path d="M6.5 6.5l11 11M17.5 6.5l-11 11" stroke="currentColor" stroke-width="3.2" stroke-linecap="round"/></svg>',
    shield:
      '<svg viewBox="0 0 24 24" fill="none"><path d="M12 3l7.5 3v5.4c0 4.6-3 8.3-7.5 9.6-4.5-1.3-7.5-5-7.5-9.6V6L12 3z" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/><path d="M8.7 12.2l2.3 2.3 4.4-4.6" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    searchX:
      '<svg viewBox="0 0 24 24" fill="none"><circle cx="10.5" cy="10.5" r="6.5" stroke="currentColor" stroke-width="1.9"/><path d="M15.4 15.4L21 21" stroke="currentColor" stroke-width="2.1" stroke-linecap="round"/><path d="M8.2 8.2l4.6 4.6M12.8 8.2l-4.6 4.6" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/></svg>',
    alert:
      '<svg viewBox="0 0 24 24" fill="none"><path d="M12 4.2l8.6 14.8H3.4L12 4.2z" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/><path d="M12 9.8v4.3" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><circle cx="12" cy="16.6" r="1.1" fill="currentColor"/></svg>',
    refresh:
      '<svg viewBox="0 0 24 24" fill="none"><path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3M19.5 4.5v4.4h-4.4" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  };

  /* ------------------------------------------------------------------------
   * Referensi DOM & state
   * ---------------------------------------------------------------------- */

  const dom = {
    result: document.getElementById('result'),
    searchPanel: document.getElementById('search-panel'),
    searchTitle: document.getElementById('search-title'),
    howTo: document.getElementById('how-to'),
    form: document.getElementById('search-form'),
    input: document.getElementById('cert-input'),
    formError: document.getElementById('form-error'),
  };

  const state = {
    certificates: null, // array data setelah berhasil dimuat
    loadPromise: null, // promise pemuatan yang sedang berjalan
    renderToken: 0, // penjaga urutan render saat ada beberapa permintaan
  };

  /* ------------------------------------------------------------------------
   * Helper umum
   * ---------------------------------------------------------------------- */

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  /** Ambil nilai teks yang aman dari field data; pakai fallback jika kosong. */
  function field(value, fallback = '—') {
    const result = value === null || value === undefined ? '' : String(value).trim();
    return result || fallback;
  }

  /**
   * Tentukan cabang & entitas PT sebuah sertifikat.
   * Data lama tanpa field `cabang`/`entitas` otomatis memakai cabang padang.
   */
  function resolveBranch(cert) {
    const key = field(cert.cabang, '').toLowerCase();
    const isKnown = Object.prototype.hasOwnProperty.call(BRANCH_DEFAULTS, key);
    const fallback = BRANCH_DEFAULTS[isKnown ? key : DEFAULT_BRANCH_KEY];
    return {
      key: isKnown ? key : DEFAULT_BRANCH_KEY,
      nama: field(cert.nama_cabang, '') || fallback.nama_cabang,
      entitas: field(cert.entitas, '') || fallback.entitas,
    };
  }

  /** Tipe efektif sertifikat: field eksplisit, inferensi kode ID/nomor, default internship. */
  function resolveCertType(cert) {
    const raw = field(cert && cert.certificate_type, '').toLowerCase().replace(/[-\s]+/g, '_');
    if (raw) {
      if (CERT_TYPE_INFO[raw]) return raw;
      if (CERT_TYPE_ALIASES[raw]) return CERT_TYPE_ALIASES[raw];
    }
    const haystack = ` ${field(cert && cert.id, '')} ${field(cert && cert.nomor_sertifikat, '')} `.toUpperCase();
    if (haystack.includes('/EMP/') || haystack.includes('-EMP-')) return 'employment';
    if (haystack.includes('/TRN/') || haystack.includes('-TRN-')) return 'training';
    return 'internship';
  }

  function durationText(cert) {
    const durasi = field(cert.durasi, '');
    const jamRaw = cert.jam === null || cert.jam === undefined ? '' : String(cert.jam).trim();
    if (durasi && jamRaw && !durasi.toLowerCase().includes(jamRaw.toLowerCase())) {
      return `${durasi} (${jamRaw} Hours)`;
    }
    if (durasi) return durasi;
    if (jamRaw) return `${jamRaw} Hours`;
    return '';
  }

  /** Format baris Location: pakai location_display tersimpan, fallback ke data cabang. */
  function locationDisplay(cert, branch) {
    const saved = field(cert.location_display, '');
    if (saved) return saved;
    let includeEntity = false;
    const raw = cert.location_include_entity;
    if (typeof raw === 'boolean') {
      includeEntity = raw;
    } else if (typeof raw === 'string') {
      const normalized = raw.trim().toLowerCase();
      includeEntity = ['true', '1', 'yes', 'ya'].includes(normalized);
    }
    return includeEntity ? `${branch.nama} (${branch.entitas})` : branch.nama;
  }

  /** Ikon dari ICONS (konstanta statis), aman dipasang lewat innerHTML. */
  function icon(name, className) {
    const wrap = el('span', className ? `icon ${className}` : 'icon');
    wrap.setAttribute('aria-hidden', 'true');
    wrap.innerHTML = ICONS[name] || '';
    return wrap;
  }

  function stateIcon(tone, name) {
    const wrap = el('span', `state-icon state-icon-${tone}`);
    wrap.setAttribute('aria-hidden', 'true');
    wrap.innerHTML = ICONS[name] || '';
    return wrap;
  }

  function prefersReducedMotion() {
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  }

  /* ------------------------------------------------------------------------
   * Normalisasi & pencocokan data
   * ---------------------------------------------------------------------- */

  function normalize(value) {
    return String(value ?? '')
      .trim()
      .toUpperCase()
      .replace(/\s+/g, ' ');
  }

  /** Versi tanpa tanda baca: "024-HC-PDG-XII-2026" -> "024HCPDGXII2026". */
  function compact(value) {
    return normalize(value).replace(/[^A-Z0-9]/g, '');
  }

  /** Semua alias lookup (termasuk MG <-> INT) dalam bentuk normal & compact. */
  function lookupVariants(value) {
    const base = normalize(value);
    if (!base) return new Set();
    const forms = new Set([base]);
    const add = (text) => {
      if (text) forms.add(normalize(text));
    };
    if (base.includes('/MG/')) {
      add(base.replace(/\/MG\//g, '/INT/'));
      add(base.replace(/\/MG\//g, '/'));
    } else if (base.includes('/INT/')) {
      add(base.replace(/\/INT\//g, '/MG/'));
      add(base.replace(/\/INT\//g, '/'));
    }
    if (base.includes('-MG-')) {
      add(base.replace(/-MG-/g, '-INT-'));
      add(base.replace(/-MG-/g, '-'));
    } else if (base.includes('-INT-')) {
      add(base.replace(/-INT-/g, '-MG-'));
      add(base.replace(/-INT-/g, '-'));
    }
    const keys = new Set();
    forms.forEach((form) => {
      keys.add(form);
      const packed = form.replace(/[^A-Z0-9]/g, '');
      if (packed) keys.add(packed);
    });
    return keys;
  }

  function certLookupKeys(cert) {
    const keys = new Set();
    [cert.id, cert.nomor_sertifikat].forEach((value) => {
      lookupVariants(value).forEach((key) => keys.add(key));
    });
    return keys;
  }

  function findCertificate(certificates, query) {
    const wanted = normalize(query);
    if (!wanted) return null;

    const wantedCompact = compact(query);
    // 1) Cocokkan persis dengan ID/nomor tersimpan lebih dulu.
    const exact = certificates.find((cert) => {
      if (!cert || typeof cert !== 'object') return false;
      if (normalize(cert.id) === wanted) return true;
      if (normalize(cert.nomor_sertifikat) === wanted) return true;
      return Boolean(wantedCompact) && compact(cert.id) === wantedCompact;
    });
    if (exact) return exact;

    // 2) Alias kompatibilitas: nomor/ID format MG (lama) <-> INT (baru).
    const queryKeys = lookupVariants(query);
    return (
      certificates.find((cert) => {
        if (!cert || typeof cert !== 'object') return false;
        const keys = certLookupKeys(cert);
        for (const key of queryKeys) {
          if (keys.has(key)) return true;
        }
        return false;
      }) || null
    );
  }

  /* ------------------------------------------------------------------------
   * URL
   * ---------------------------------------------------------------------- */

  function readQueryFromUrl() {
    const raw = new URLSearchParams(window.location.search).get('id');
    if (!raw) return '';
    return raw.replace(/\s+/g, ' ').trim().slice(0, MAX_QUERY_LENGTH);
  }

  function writeQueryToUrl(query) {
    const url = new URL(window.location.href);
    if (query) {
      url.searchParams.set('id', query);
    } else {
      url.searchParams.delete('id');
    }
    window.history.replaceState(null, '', url);
  }

  /* ------------------------------------------------------------------------
   * Pemuatan data
   * ---------------------------------------------------------------------- */

  async function fetchCertificates() {
    for (const source of DATA_SOURCES) {
      try {
        const response = await fetch(source, { cache: 'no-cache' });
        if (!response.ok) continue;
        const data = await response.json();
        if (Array.isArray(data)) return data;
      } catch (error) {
        // Sumber ini tidak tersedia / bukan JSON valid -> coba sumber berikutnya.
      }
    }
    throw new Error('DATA_UNAVAILABLE');
  }

  function loadCertificates() {
    if (state.certificates) return Promise.resolve(state.certificates);
    if (!state.loadPromise) {
      state.loadPromise = fetchCertificates()
        .then((data) => {
          state.certificates = data;
          return data;
        })
        .catch((error) => {
          state.loadPromise = null; // izinkan tombol "Coba Lagi" memuat ulang
          throw error;
        });
    }
    return state.loadPromise;
  }

  /* ------------------------------------------------------------------------
   * Render: komponen bersama
   * ---------------------------------------------------------------------- */

  function buildStatusBadge(kind, label) {
    const badge = el('span', `status-badge status-${kind}`);
    badge.appendChild(icon(kind === 'valid' ? 'check' : 'cross'));
    badge.appendChild(document.createTextNode(label));
    return badge;
  }

  function buildDetail(label, value, options = {}) {
    const item = el('div', 'detail');
    item.appendChild(el('dt', null, label));
    item.appendChild(el('dd', options.mono ? 'mono' : null, value));
    return item;
  }

  function periodText(cert) {
    const start = field(cert.periode_mulai, '');
    const end = field(cert.periode_selesai, '');
    if (start && end) return `${start} – ${end}`;
    return start || end || '—';
  }

  /* ------------------------------------------------------------------------
   * Render: sertifikat ditemukan (VALID / tidak valid)
   * ---------------------------------------------------------------------- */

  function renderCertificate(cert) {
    const status = field(cert.status, 'TIDAK DIKETAHUI').toUpperCase();
    const isValid = status === 'VALID';
    const branch = resolveBranch(cert);
    const institution = field(cert.instansi, branch.nama);
    const typeKey = resolveCertType(cert);
    const typeInfo = CERT_TYPE_INFO[typeKey];

    const card = el('article', `cert-card enter${isValid ? '' : ' is-invalid'}`);
    card.dataset.certType = typeKey;

    // Baris atas: badge status + badge tipe + ID sertifikat
    const head = el('header', 'cert-head');
    head.appendChild(
      buildStatusBadge(isValid ? 'valid' : 'invalid', isValid ? 'TERVERIFIKASI / VALID' : 'TIDAK VALID')
    );
    const typeBadge = el('span', `cert-type-badge cert-type-${typeKey}`, `${typeInfo.kode} · ${typeInfo.label}`);
    typeBadge.dataset.type = typeKey;
    head.appendChild(typeBadge);
    if (field(cert.id, '')) {
      head.appendChild(el('span', 'cert-id', `ID: ${field(cert.id)}`));
    }
    card.appendChild(head);

    // Nama penerima
    const recipient = el('div', 'cert-recipient');
    recipient.appendChild(el('p', 'field-label', 'Nama Penerima'));
    const name = el('h1', 'cert-name', field(cert.nama));
    name.id = 'cert-name';
    recipient.appendChild(name);
    recipient.appendChild(el('span', 'cert-rule'));
    card.appendChild(recipient);

    // Peringatan bila status bukan VALID
    if (!isValid) {
      const note = el('p', 'cert-note');
      note.appendChild(document.createTextNode('Sertifikat ini tercatat di arsip dengan status '));
      note.appendChild(el('strong', null, status));
      note.appendChild(document.createTextNode(' sehingga tidak berlaku sebagai bukti resmi.'));
      card.appendChild(note);
    }

    // Detail sertifikat
    const details = el('dl', 'cert-details');
    details.appendChild(buildDetail('Nomor Sertifikat', field(cert.nomor_sertifikat), { mono: true }));
    details.appendChild(buildDetail('Program / Jenis', field(cert.jenis)));
    if (field(cert.posisi, '')) {
      details.appendChild(buildDetail('Posisi', field(cert.posisi)));
    }
    if (typeKey === 'employment' && field(cert.divisi, '')) {
      details.appendChild(buildDetail('Divisi', field(cert.divisi)));
    }
    if (typeKey === 'training') {
      const durasi = durationText(cert);
      if (durasi) details.appendChild(buildDetail('Durasi', durasi));
    }
    const periodLabel = typeKey === 'employment'
      ? 'Masa Kerja'
      : (typeKey === 'training' ? 'Periode Pelatihan' : 'Periode Magang');
    details.appendChild(buildDetail(periodLabel, periodText(cert)));
    details.appendChild(buildDetail('Tanggal Terbit', field(cert.tanggal_terbit)));
    details.appendChild(buildDetail('Penandatangan', field(cert.penandatangan)));
    details.appendChild(buildDetail('Instansi', institution));
    if (isValid) {
      // Field khusus sertifikat valid; data lama tanpa `cabang` memakai default padang.
      details.appendChild(buildDetail('Location', locationDisplay(cert, branch)));
      details.appendChild(buildDetail('Cabang', branch.nama));
      details.appendChild(buildDetail('Entitas Perusahaan (PT)', branch.entitas));
    }
    card.appendChild(details);

    // Catatan kaki kartu
    const foot = el('footer', 'cert-foot');
    foot.appendChild(icon('shield'));
    const footText = el('p', 'cert-foot-text');
    if (isValid) {
      footText.appendChild(document.createTextNode('Data penerima telah dicocokkan dengan arsip resmi '));
      footText.appendChild(el('strong', null, institution));
      footText.appendChild(document.createTextNode('.'));
    } else {
      footText.textContent =
        `Hubungi ${branch.nama} untuk informasi lebih lanjut mengenai status sertifikat ini.`;
    }
    foot.appendChild(footText);
    card.appendChild(foot);

    return card;
  }

  /* ------------------------------------------------------------------------
   * Render: idle, tidak ditemukan, gagal memuat, loading
   * ---------------------------------------------------------------------- */

  function renderIntro() {
    const intro = el('section', 'intro enter');

    const eyebrow = el('p', 'eyebrow');
    eyebrow.appendChild(icon('shield'));
    eyebrow.appendChild(document.createTextNode('Verifikasi Sertifikat Digital'));
    intro.appendChild(eyebrow);

    // NBSP antara "Nomor" dan "/" agar garis miring tidak menjadi awal baris di layar sempit.
    intro.appendChild(el('h1', 'intro-title', 'Masukkan Nomor\u00A0/ ID Sertifikat'));
    intro.appendChild(
      el(
        'p',
        'intro-lead',
        'Pindai QR Code pada sertifikat Anda, atau ketik ID dan nomor sertifikat di bawah untuk memeriksa keaslian sertifikat magang, kerja, dan pelatihan yang diterbitkan Halcom.'
      )
    );

    return intro;
  }

  function renderNotFound(query) {
    const card = el('article', 'state-card enter');
    card.appendChild(stateIcon('amber', 'searchX'));
    card.appendChild(el('p', 'eyebrow', 'Hasil Pencarian'));

    const title = el('h1', 'state-title', 'Sertifikat Tidak Ditemukan');
    title.id = 'state-title';
    card.appendChild(title);

    const body = el('p', 'state-text');
    body.appendChild(document.createTextNode('Kami tidak menemukan data sertifikat dengan ID '));
    body.appendChild(el('strong', 'query-chip', query));
    body.appendChild(
      document.createTextNode('. Periksa kembali penulisan ID atau nomor sertifikat, lalu coba lagi.')
    );
    card.appendChild(body);

    card.appendChild(
      el(
        'p',
        'state-note',
        'Pastikan Anda memindai QR Code asli yang diterbitkan Halcom. Jika sertifikat tetap tidak ditemukan, hubungi manajemen cabang penerbit.'
      )
    );

    return card;
  }

  function renderError() {
    const card = el('article', 'state-card enter');
    card.appendChild(stateIcon('red', 'alert'));

    const title = el('h1', 'state-title', 'Gagal Memuat Data Sertifikat');
    title.id = 'state-title';
    card.appendChild(title);

    card.appendChild(
      el(
        'p',
        'state-text',
        'Data sertifikat tidak dapat dimuat saat ini. Periksa koneksi internet Anda, lalu coba lagi.'
      )
    );

    if (window.location.protocol === 'file:') {
      card.appendChild(
        el(
          'p',
          'state-note',
          'Halaman tampaknya dibuka langsung dari file (file://). Jalankan server lokal, misalnya "python -m http.server", lalu buka melalui http://localhost:8000/public/.'
        )
      );
    }

    const retry = el('button', 'btn btn-primary');
    retry.type = 'button';
    retry.appendChild(icon('refresh'));
    retry.appendChild(el('span', null, 'Coba Lagi'));
    retry.addEventListener('click', () => {
      handleRoute();
    });
    card.appendChild(retry);

    return card;
  }

  function renderLoading() {
    const fragment = document.createDocumentFragment();

    const card = el('div', 'cert-card skeleton-card');
    card.setAttribute('aria-hidden', 'true');
    card.appendChild(el('div', 'sk sk-pill'));
    card.appendChild(el('div', 'sk sk-label'));
    card.appendChild(el('div', 'sk sk-title'));

    const grid = el('div', 'sk-grid');
    for (let i = 0; i < 8; i += 1) grid.appendChild(el('div', 'sk sk-row'));
    card.appendChild(grid);
    fragment.appendChild(card);

    const live = el('p', 'sr-only', 'Memuat data sertifikat…');
    live.setAttribute('role', 'status');
    fragment.appendChild(live);

    return fragment;
  }

  /* ------------------------------------------------------------------------
   * Pengaturan tampilan hasil & panel pencarian
   * ---------------------------------------------------------------------- */

  /**
   * mode pencarian:
   *  - 'hidden' : sembunyikan panel (saat memuat / gagal memuat)
   *  - 'idle'   : tanpa judul (intro sudah mengarahkan pengguna ke kotak input)
   *  - 'retry'  : tanpa judul (judul "tidak ditemukan" sudah tampil di atas)
   *  - 'other'  : tampilkan judul "Verifikasi Sertifikat Lain"
   */
  function setSearchMode(mode) {
    // Panduan "Cara Verifikasi" hanya tampil di mode idle.
    dom.howTo.hidden = mode !== 'idle';

    if (mode === 'hidden') {
      dom.searchPanel.hidden = true;
      return;
    }
    dom.searchPanel.hidden = false;
    if (mode === 'other') {
      dom.searchTitle.hidden = false;
      dom.searchTitle.textContent = 'Verifikasi Sertifikat Lain';
    } else {
      dom.searchTitle.hidden = true;
    }
  }

  function showLoading(title) {
    document.title = title;
    dom.result.replaceChildren(renderLoading());
    dom.result.setAttribute('aria-busy', 'true');
    setSearchMode('hidden');
  }

  function showResult(node, title, searchMode) {
    document.title = title;
    dom.result.replaceChildren(node);
    dom.result.setAttribute('aria-busy', 'false');
    setSearchMode(searchMode);
  }

  function focusResultHeading() {
    const heading = dom.result.querySelector('h1');
    if (heading) {
      heading.setAttribute('tabindex', '-1');
      heading.focus({ preventScroll: true });
    }
    dom.result.scrollIntoView({
      behavior: prefersReducedMotion() ? 'auto' : 'smooth',
      block: 'start',
    });
  }

  function clearFormError() {
    dom.formError.hidden = true;
    dom.formError.textContent = '';
    dom.input.removeAttribute('aria-invalid');
  }

  function showFormError(message) {
    dom.formError.textContent = message;
    dom.formError.hidden = false;
    dom.input.setAttribute('aria-invalid', 'true');
    dom.input.focus();
  }

  /* ------------------------------------------------------------------------
   * Alur utama: baca URL -> muat data -> tampilkan hasil
   * ---------------------------------------------------------------------- */

  async function handleRoute(options = {}) {
    const { focusResult = false } = options;
    const token = (state.renderToken += 1);
    const query = readQueryFromUrl();

    // Tidak ada ?id= di URL
    if (!query) {
      if (state.certificates) {
        dom.input.value = '';
        clearFormError();
        showResult(renderIntro(), DEFAULT_TITLE, 'idle');
        return;
      }

      showLoading(TITLE_LOADING);
      try {
        await loadCertificates();
      } catch (error) {
        if (token !== state.renderToken) return;
        showResult(renderError(), TITLE_ERROR, 'hidden');
        return;
      }
      if (token !== state.renderToken) return;

      dom.input.value = '';
      clearFormError();
      showResult(renderIntro(), DEFAULT_TITLE, 'idle');
      return;
    }

    // Ada ?id= di URL -> periksa sertifikat
    showLoading(TITLE_LOADING);

    let certificates;
    try {
      certificates = await loadCertificates();
    } catch (error) {
      if (token !== state.renderToken) return;
      showResult(renderError(), TITLE_ERROR, 'hidden');
      return;
    }
    if (token !== state.renderToken) return;

    const cert = findCertificate(certificates, query);

    if (!cert) {
      dom.input.value = query; // biarkan pengguna memperbaiki ketikan/ID-nya
      clearFormError();
      showResult(renderNotFound(query), TITLE_NOT_FOUND, 'retry');
      if (focusResult) focusResultHeading();
      return;
    }

    // Samakan URL dengan ID kanonik dari data (mis. saat pengguna mengetik nomor sertifikat)
    const canonicalId = field(cert.id, query);
    if (canonicalId !== query) writeQueryToUrl(canonicalId);

    const isValid = field(cert.status, '').toUpperCase() === 'VALID';
    const branch = resolveBranch(cert);
    const title = isValid
      ? `Sertifikat Valid — ${field(cert.nama)} | ${branch.nama}`
      : `Sertifikat Tidak Berlaku — ${branch.nama}`;

    dom.input.value = '';
    clearFormError();
    showResult(renderCertificate(cert), title, 'other');
    if (focusResult) focusResultHeading();
  }

  /* ------------------------------------------------------------------------
   * Event form & inisialisasi
   * ---------------------------------------------------------------------- */

  function handleSubmit(event) {
    event.preventDefault();

    const raw = dom.input.value.replace(/\s+/g, ' ').trim();
    if (!raw) {
      showFormError('Masukkan ID atau nomor sertifikat terlebih dahulu.');
      return;
    }
    if (raw.length > MAX_QUERY_LENGTH) {
      showFormError(`ID atau nomor sertifikat terlalu panjang (maksimal ${MAX_QUERY_LENGTH} karakter).`);
      return;
    }

    clearFormError();
    writeQueryToUrl(raw);
    handleRoute({ focusResult: true });
  }

  function init() {
    dom.form.addEventListener('submit', handleSubmit);
    dom.input.addEventListener('input', () => {
      if (!dom.formError.hidden) clearFormError();
    });
    window.addEventListener('popstate', () => {
      handleRoute();
    });
    handleRoute();
  }

  init();
})();
