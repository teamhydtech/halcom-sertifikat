/* ==========================================================================
   Halcom — Panel Admin Sertifikat Digital (multi-cabang, multi-tipe)
   Berkomunikasi dengan API di server.py. Tanpa framework/dependensi.
   ========================================================================== */
(() => {
  'use strict';

  const API = {
    branches: '/api/branches',
    certificates: '/api/certificates',
    nextNumber: '/api/next-number',
    importUrl: '/api/import',
    generate: '/api/certificates/generate',
    settings: '/api/settings/branches',
    template: '/api/template',
  };
  const DEFAULT_QR_CAPTION = 'SCAN TO VERIFY';
  const SETTING_BRANCHES = ['padang', 'jakarta', 'batam'];
  const MAX_UPLOAD_BYTES = 6 * 1024 * 1024;
  const TYPE_FALLBACK = {
    internship: { key: 'internship', kode: 'INT', label: 'Internship', default_jenis: 'Internship Program' },
    employment: { key: 'employment', kode: 'EMP', label: 'Employment', default_jenis: 'Employment' },
    training: { key: 'training', kode: 'TRN', label: 'Training', default_jenis: 'Training Program' },
  };
  const VIEWS = ['issue', 'archive', 'settings'];

  /* ------------------------------------------------------------------------
   * Helper umum
   * ---------------------------------------------------------------------- */
  const $ = (id) => document.getElementById(id);

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function todayIso() {
    const now = new Date();
    const month = String(now.getMonth() + 1).padStart(2, '0');
    const day = String(now.getDate()).padStart(2, '0');
    return `${now.getFullYear()}-${month}-${day}`;
  }

  function prefersReducedMotion() {
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  }

  function setBusy(button, busy, busyText) {
    if (!button) return;
    if (busy) {
      if (!button.dataset.idleHtml) button.dataset.idleHtml = button.innerHTML;
      button.disabled = true;
      button.textContent = busyText;
      button.setAttribute('aria-busy', 'true');
    } else {
      button.disabled = false;
      if (button.dataset.idleHtml) button.innerHTML = button.dataset.idleHtml;
      delete button.dataset.idleHtml;
      button.removeAttribute('aria-busy');
    }
  }

  async function fetchJson(url, options = {}) {
    let response;
    try {
      response = await fetch(url, { credentials: 'same-origin', cache: 'no-store', ...options });
    } catch (error) {
      throw new Error('Tidak dapat terhubung ke server. Pastikan server.py sedang berjalan.');
    }
    let data = null;
    try {
      data = await response.json();
    } catch (error) {
      data = null;
    }
    if (!response.ok) {
      let message = data && data.error ? data.error : `Permintaan gagal (HTTP ${response.status}).`;
      if (response.status === 401) message = 'Autentikasi diperlukan. Muat ulang halaman lalu masukkan username/password admin.';
      const failure = new Error(message);
      failure.status = response.status;
      throw failure;
    }
    return data;
  }

  /* ------------------------------------------------------------------------
   * Referensi DOM & state
   * ---------------------------------------------------------------------- */
  const dom = {
    navItems: Array.from(document.querySelectorAll('.admin-nav-item')),
    views: {
      issue: $('view-issue'),
      archive: $('view-archive'),
      settings: $('view-settings'),
    },
    typeInputs: Array.from(document.querySelectorAll('input[name="certificate_type"]')),
    typeOptions: Array.from(document.querySelectorAll('[data-type-option]')),
    typeFields: Array.from(document.querySelectorAll('[data-type-field]')),
    single: {
      form: $('single-form'),
      cabang: $('single-cabang'),
      tanggal: $('single-tanggal'),
      nama: $('single-nama'),
      jenis: $('single-jenis'),
      jenisLabel: $('single-jenis-label'),
      posisi: $('single-posisi'),
      posisiLabel: $('single-posisi-label'),
      posisiHint: $('single-posisi-hint'),
      divisi: $('single-divisi'),
      durasi: $('single-durasi'),
      jam: $('single-jam'),
      mulai: $('single-mulai'),
      selesai: $('single-selesai'),
      mulaiLabel: $('single-mulai-label'),
      selesaiLabel: $('single-selesai-label'),
      locationFormat: $('single-location-format'),
      locationHint: $('single-location-hint'),
      status: $('single-status'),
      submit: $('single-submit'),
      feedback: $('single-feedback'),
      preview: {
        card: document.querySelector('#view-issue .preview-card'),
        id: $('single-preview-id'),
        nomor: $('single-preview-nomor'),
        type: $('single-preview-type'),
        cabang: $('single-preview-cabang'),
        kota: $('single-preview-kota'),
        entitas: $('single-preview-entitas'),
        location: $('single-preview-location'),
        locationMode: $('single-preview-location-mode'),
        hint: $('single-preview-hint'),
      },
    },
    bulk: {
      toggle: $('btn-bulk'),
      panel: $('bulk-panel'),
      form: $('mass-form'),
      cabang: $('mass-cabang'),
      tanggal: $('mass-tanggal'),
      jenis: $('mass-jenis'),
      file: $('mass-file'),
      templateLink: $('template-link'),
      submit: $('mass-submit'),
      feedback: $('mass-feedback'),
      result: $('mass-result'),
    },
    settings: {
      form: $('settings-form'),
      caption: $('setting-qr-caption'),
      submit: $('settings-submit'),
      feedback: $('settings-feedback'),
      toggles: {
        padang: $('setting-padang-entity'),
        jakarta: $('setting-jakarta-entity'),
        batam: $('setting-batam-entity'),
      },
      previews: {
        padang: $('setting-padang-preview'),
        jakarta: $('setting-jakarta-preview'),
        batam: $('setting-batam-preview'),
      },
    },
    filterCabang: $('filter-cabang'),
    filterType: $('filter-type'),
    filterSearch: $('filter-search'),
    listCount: $('list-count'),
    tbody: $('cert-tbody'),
    btnGenerate: $('btn-generate'),
    generateResult: $('generate-result'),
    listFeedback: $('list-feedback'),
  };

  const state = {
    branches: [],
    branchMap: {},
    certTypes: { ...TYPE_FALLBACK },
    certificates: [],
    settings: null,
    filterBranch: 'semua',
    filterType: 'semua',
    search: '',
    activeView: 'issue',
    activeType: 'internship',
    previewToken: 0,
  };

  /* ------------------------------------------------------------------------
   * Kotak pesan & tombol
   * ---------------------------------------------------------------------- */
  function hideFeedback(node) {
    if (!node) return;
    node.hidden = true;
    node.className = 'feedback';
    clear(node);
  }

  function showFeedback(node, tone, title, lines = []) {
    node.hidden = false;
    node.className = `feedback is-${tone}`;
    clear(node);
    if (title) node.appendChild(el('strong', 'feedback-title', title));
    lines.forEach((line) => {
      node.appendChild(typeof line === 'string' ? el('p', null, line) : line);
    });
  }

  function showListError(message) {
    dom.listFeedback.hidden = false;
    dom.listFeedback.className = 'feedback is-error';
    dom.listFeedback.textContent = message;
  }

  function hideListError() {
    dom.listFeedback.hidden = true;
    dom.listFeedback.className = 'feedback';
    dom.listFeedback.textContent = '';
  }

  /* ------------------------------------------------------------------------
   * Navigasi view (Issue | Archive | Settings)
   * ---------------------------------------------------------------------- */
  function setView(view, options = {}) {
    const next = VIEWS.includes(view) ? view : 'issue';
    state.activeView = next;
    dom.navItems.forEach((item) => {
      const active = item.dataset.view === next;
      item.classList.toggle('is-active', active);
      if (active) item.setAttribute('aria-current', 'page');
      else item.removeAttribute('aria-current');
    });
    VIEWS.forEach((key) => {
      if (dom.views[key]) dom.views[key].hidden = key !== next;
    });
    if (options.updateHash !== false) {
      const base = `${window.location.pathname}${window.location.search}`;
      const hash = next === 'issue' ? '' : `#${next}`;
      window.history.replaceState(null, '', `${base}${hash}`);
    }
  }

  /* ------------------------------------------------------------------------
   * Data cabang, tipe & dropdown
   * ---------------------------------------------------------------------- */
  function typeInfo(key) {
    return state.certTypes[key] || TYPE_FALLBACK[key] || TYPE_FALLBACK.internship;
  }

  function certTypeOf(cert) {
    const raw = String((cert && cert.certificate_type) || '').trim().toLowerCase();
    if (raw && state.certTypes[raw]) return raw;
    if (raw === 'employment' || raw === 'training' || raw === 'internship') return raw;
    const haystack = ` ${(cert && cert.nomor_sertifikat) || ''} ${(cert && cert.id) || ''} `.toUpperCase();
    if (haystack.includes('/EMP/') || haystack.includes('-EMP-')) return 'employment';
    if (haystack.includes('/TRN/') || haystack.includes('-TRN-')) return 'training';
    return 'internship';
  }

  function populateBranchSelect(select, includeAll) {
    const previous = select.value;
    clear(select);
    if (includeAll) {
      const all = el('option', null, 'Semua Cabang');
      all.value = 'semua';
      select.appendChild(all);
    }
    state.branches.forEach((branch) => {
      const option = el('option', null, `${branch.nama_cabang} (${branch.kode})`);
      option.value = branch.key;
      select.appendChild(option);
    });
    const valid = Array.from(select.options).some((option) => option.value === previous);
    if (valid) select.value = previous;
    else if (select.options.length) select.selectedIndex = 0;
  }

  async function loadBranches() {
    const data = await fetchJson(API.branches);
    const branches = Array.isArray(data.branches) ? data.branches : [];
    if (!branches.length) throw new Error('Konfigurasi cabang tidak tersedia di server.');
    state.branches = branches;
    state.branchMap = {};
    branches.forEach((branch) => {
      state.branchMap[branch.key] = branch;
    });
    if (Array.isArray(data.certificate_types)) {
      const map = {};
      data.certificate_types.forEach((item) => {
        if (item && item.key) {
          map[item.key] = {
            key: item.key,
            kode: item.kode || TYPE_FALLBACK[item.key]?.kode || '',
            label: item.label || item.key,
            default_jenis: item.default_jenis || TYPE_FALLBACK[item.key]?.default_jenis || '',
          };
        }
      });
      if (Object.keys(map).length) state.certTypes = { ...TYPE_FALLBACK, ...map };
    }
    populateBranchSelect(dom.single.cabang, false);
    populateBranchSelect(dom.bulk.cabang, false);
    populateBranchSelect(dom.filterCabang, true);
  }

  /* ------------------------------------------------------------------------
   * Tipe sertifikat (segmented INT/EMP/TRN) & field per tipe
   * ---------------------------------------------------------------------- */
  function updateTypeLabels() {
    const type = state.activeType;
    const isEmp = type === 'employment';
    const isTrn = type === 'training';
    dom.single.jenisLabel.textContent = isTrn ? 'Program / Pelatihan' : 'Program / Jenis';
    dom.single.posisiLabel.textContent = isEmp ? 'Jabatan / Posisi' : 'Posisi (opsional)';
    dom.single.posisi.placeholder = isEmp ? 'Contoh: Software Engineer' : 'Contoh: Web Developer Intern';
    dom.single.posisiHint.textContent = isEmp
      ? 'Ditampilkan sebagai baris Position pada sertifikat. Maks. 100 karakter.'
      : 'Kosongkan bila tidak ditampilkan. Jika diisi, baris Position ditambahkan pada sertifikat. Maks. 100 karakter.';
    dom.single.mulaiLabel.textContent = isEmp ? 'Masa Kerja Mulai' : (isTrn ? 'Periode Pelatihan Mulai' : 'Periode Mulai');
    dom.single.selesaiLabel.textContent = isEmp ? 'Masa Kerja Selesai' : (isTrn ? 'Periode Pelatihan Selesai' : 'Periode Selesai');
  }

  function setActiveType(type, options = {}) {
    const next = TYPE_FALLBACK[type] ? type : 'internship';
    const previous = state.activeType;
    state.activeType = next;
    dom.typeInputs.forEach((input) => {
      input.checked = input.value === next;
    });
    dom.typeOptions.forEach((label) => {
      label.classList.toggle('is-active', label.dataset.typeOption === next);
    });
    dom.typeFields.forEach((field) => {
      const allowed = String(field.dataset.typeField || '').split(/\s+/);
      const visible = allowed.includes(next);
      field.hidden = !visible;
      field.querySelectorAll('input, select, textarea').forEach((control) => {
        control.disabled = !visible;
      });
    });
    // Aturan wajib per tipe: INT/Training wajib Program; Employment wajib Posisi; Training wajib Durasi.
    if (dom.single.jenis) dom.single.jenis.required = next !== 'employment';
    if (dom.single.posisi) dom.single.posisi.required = next === 'employment';
    if (dom.single.durasi) dom.single.durasi.required = next === 'training';
    // Jenis default mengikuti tipe bila nilainya masih default tipe sebelumnya / kosong.
    if (previous !== next) {
      const prevDefault = typeInfo(previous).default_jenis;
      if (!dom.single.jenis.value.trim() || dom.single.jenis.value.trim() === prevDefault) {
        dom.single.jenis.value = typeInfo(next).default_jenis;
      }
      if (!dom.bulk.jenis.value.trim() || dom.bulk.jenis.value.trim() === prevDefault) {
        dom.bulk.jenis.value = typeInfo(next).default_jenis;
      }
    }
    const templateHref = `${API.template}?certificate_type=${encodeURIComponent(next)}`;
    dom.bulk.templateLink.href = templateHref;
    updateTypeLabels();
    if (dom.single.tanggal.value) updatePreview();
    refreshLocationHint();
    if (options.focus) {
      const input = next === 'training' ? dom.single.jenis : (next === 'employment' ? dom.single.posisi : dom.single.nama);
      if (input && !input.disabled) input.focus();
    }
  }

  function applySingleDefaults() {
    if (state.branches.length && !state.branchMap[dom.single.cabang.value]) {
      dom.single.cabang.value = state.branches[0].key;
    }
    if (!dom.single.tanggal.value) dom.single.tanggal.value = todayIso();
    dom.single.nama.value = '';
    dom.single.jenis.value = typeInfo(state.activeType).default_jenis;
    dom.single.posisi.value = '';
    dom.single.divisi.value = '';
    dom.single.durasi.value = '';
    dom.single.jam.value = '';
    dom.single.locationFormat.value = '';
    dom.single.mulai.value = '';
    dom.single.selesai.value = '';
    dom.single.status.value = 'VALID';
    hideFeedback(dom.single.feedback);
    refreshLocationHint();
  }

  function applyMassDefaults() {
    if (state.branches.length && !state.branchMap[dom.bulk.cabang.value]) {
      dom.bulk.cabang.value = state.branches[0].key;
    }
    if (!dom.bulk.tanggal.value) dom.bulk.tanggal.value = todayIso();
    if (!dom.bulk.jenis.value.trim()) dom.bulk.jenis.value = typeInfo(state.activeType).default_jenis;
  }

  /* ------------------------------------------------------------------------
   * Location aktif & pengaturan cabang / QR
   * ---------------------------------------------------------------------- */
  function savedIncludeEntity(branchKey) {
    const settings = state.settings;
    const entry = settings && settings.branches ? settings.branches[branchKey] : null;
    return Boolean(entry && entry.location_include_entity);
  }

  function formattedLocation(branchKey, includeEntity) {
    const branch = state.branchMap[branchKey];
    if (!branch) return '—';
    const name = branch.nama_cabang || branchKey;
    const entity = branch.entitas || '';
    return includeEntity && entity ? `${name} (${entity})` : name;
  }

  function effectiveLocation(branchKey) {
    const branch = state.branchMap[branchKey];
    const override = dom.single.locationFormat.value;
    let include = savedIncludeEntity(branchKey);
    let source = 'Pengaturan cabang';
    if (override === 'true') {
      include = true;
      source = 'Override';
    } else if (override === 'false') {
      include = false;
      source = 'Override';
    }
    const mode = include ? 'Cabang + PT' : 'Cabang saja';
    return {
      include,
      mode,
      source,
      text: formattedLocation(branchKey, include),
      defaultText: formattedLocation(branchKey, savedIncludeEntity(branchKey)),
      branchName: branch ? branch.nama_cabang : '',
    };
  }

  function refreshLocationHint() {
    const branchKey = dom.single.cabang.value;
    if (!branchKey || !state.branchMap[branchKey]) {
      dom.single.locationHint.textContent = 'Default mengikuti tab Settings.';
      return;
    }
    const active = effectiveLocation(branchKey);
    const branch = state.branchMap[branchKey];
    const defaultMode = savedIncludeEntity(branchKey) ? 'Cabang + PT' : 'Cabang saja';
    dom.single.locationHint.textContent =
      `Aktif untuk ${branch.nama_cabang}: ${defaultMode} (${active.defaultText}). `
      + `Cabang + PT: ${branch.nama_cabang} (${branch.entitas || 'PT'}). `
      + 'Pilih opsi di atas untuk menimpa khusus sertifikat ini.';
  }

  function settingPreviewText(branchKey, includeEntity) {
    const branch = state.branchMap[branchKey];
    if (!includeEntity) return 'Cabang saja';
    const entity = branch ? branch.entitas : '';
    return entity ? `Cabang + ${entity}` : 'Cabang + PT';
  }

  function syncSettingPreview(branchKey) {
    const toggle = dom.settings.toggles[branchKey];
    const preview = dom.settings.previews[branchKey];
    if (!toggle || !preview) return;
    preview.textContent = settingPreviewText(branchKey, toggle.checked);
  }

  function renderSettings(settings) {
    if (!settings) return;
    state.settings = settings;
    const branches = settings.branches || {};
    SETTING_BRANCHES.forEach((key) => {
      const toggle = dom.settings.toggles[key];
      if (!toggle) return;
      toggle.checked = Boolean(branches[key] && branches[key].location_include_entity);
      syncSettingPreview(key);
    });
    dom.settings.caption.value = typeof settings.qr_caption === 'string'
      ? settings.qr_caption
      : DEFAULT_QR_CAPTION;
    dom.settings.form.dataset.loaded = '1';
    refreshLocationHint();
  }

  async function loadSettings() {
    try {
      const data = await fetchJson(API.settings);
      renderSettings(data.settings);
    } catch (error) {
      showFeedback(dom.settings.feedback, 'error', 'Gagal memuat pengaturan.', [error.message]);
      dom.settings.submit.disabled = true;
    }
  }

  async function handleSettingsSubmit(event) {
    event.preventDefault();
    hideFeedback(dom.settings.feedback);
    const branches = {};
    SETTING_BRANCHES.forEach((key) => {
      const toggle = dom.settings.toggles[key];
      if (toggle) branches[key] = { location_include_entity: toggle.checked };
    });
    const payload = {
      branches,
      qr_caption: dom.settings.caption.value.trim(),
    };

    setBusy(dom.settings.submit, true, 'Menyimpan…');
    try {
      const data = await fetchJson(API.settings, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      renderSettings(data.settings);
      showFeedback(dom.settings.feedback, 'success', 'Pengaturan berhasil disimpan.', [
        'Format Location dan teks QR sudah diperbarui untuk data serta gambar sertifikat.',
      ]);
      await loadBranches();
      await loadCertificates();
      updatePreview();
    } catch (error) {
      showFeedback(dom.settings.feedback, 'error', 'Gagal menyimpan pengaturan.', [error.message]);
    } finally {
      setBusy(dom.settings.submit, false);
    }
  }

  /* ------------------------------------------------------------------------
   * Pratinjau nomor otomatis (Next Number)
   * ---------------------------------------------------------------------- */
  function resetPreview(hint) {
    const preview = dom.single.preview;
    preview.card.classList.remove('is-loading', 'is-error');
    preview.id.textContent = '—';
    preview.nomor.textContent = '—';
    preview.type.textContent = `${typeInfo(state.activeType).kode} · ${typeInfo(state.activeType).label}`;
    preview.cabang.textContent = '—';
    preview.kota.textContent = '—';
    preview.entitas.textContent = '—';
    preview.hint.textContent = hint;
    refreshLocationPreview();
  }

  function refreshLocationPreview() {
    const branchKey = dom.single.cabang.value;
    if (!branchKey || !state.branchMap[branchKey]) {
      dom.single.preview.location.textContent = '—';
      if (dom.single.preview.locationMode) dom.single.preview.locationMode.textContent = '—';
      return;
    }
    const active = effectiveLocation(branchKey);
    dom.single.preview.location.textContent = active.text;
    dom.single.preview.location.dataset.mode = active.include ? 'with-entity' : 'branch-only';
    dom.single.preview.location.title = `Mode aktif: ${active.mode} (${active.source})`;
    if (dom.single.preview.locationMode) {
      dom.single.preview.locationMode.textContent = active.source === 'Override'
        ? `${active.mode} · override`
        : active.mode;
    }
  }

  function renderPreview(data) {
    const preview = dom.single.preview;
    preview.card.classList.remove('is-loading', 'is-error');
    preview.id.textContent = data.id;
    preview.nomor.textContent = data.nomor_sertifikat;
    preview.type.textContent = `${data.type_code || typeInfo(state.activeType).kode} · ${data.type_label || typeInfo(state.activeType).label}`;
    preview.cabang.textContent = `${data.nama_cabang} (${data.config.kode})`;
    preview.kota.textContent = data.kota_tanggal;
    preview.entitas.textContent = data.entitas;
    preview.hint.textContent =
      `Nomor urut berikutnya untuk ${data.nama_cabang} (${data.type_label || ''}): ${data.urutan_formatted}. `
      + `Penandatangan default: ${data.penandatangan}.`;
    refreshLocationPreview();
  }

  async function updatePreview() {
    const preview = dom.single.preview;
    const cabang = dom.single.cabang.value;
    const tanggal = dom.single.tanggal.value;
    const type = state.activeType;
    const token = (state.previewToken += 1);

    refreshLocationHint();
    refreshLocationPreview();
    if (!cabang || !tanggal || !state.branchMap[cabang]) {
      resetPreview('Pilih cabang, tipe, dan tanggal terbit untuk melihat nomor berikutnya.');
      return;
    }

    preview.card.classList.add('is-loading');
    try {
      const params = new URLSearchParams({ cabang, tanggal_terbit: tanggal, certificate_type: type });
      const data = await fetchJson(`${API.nextNumber}?${params.toString()}`);
      if (token !== state.previewToken) return;
      renderPreview(data);
    } catch (error) {
      if (token !== state.previewToken) return;
      resetPreview(error.message || 'Gagal memuat pratinjau nomor.');
      preview.card.classList.add('is-error');
    }
  }

  /* ------------------------------------------------------------------------
   * Arsip / daftar sertifikat
   * ---------------------------------------------------------------------- */
  async function loadCertificates() {
    try {
      const data = await fetchJson(API.certificates);
      state.certificates = Array.isArray(data.certificates) ? data.certificates : [];
      hideListError();
      renderTable();
    } catch (error) {
      state.certificates = [];
      dom.listCount.textContent = 'Gagal memuat data';
      clear(dom.tbody);
      const row = el('tr');
      const cell = el('td', 'table-empty', 'Data sertifikat gagal dimuat.');
      cell.colSpan = 9;
      row.appendChild(cell);
      dom.tbody.appendChild(row);
      showListError(error.message);
    }
  }

  function getFilteredCertificates() {
    const query = state.search.trim().toLowerCase();
    return state.certificates.filter((cert) => {
      if (state.filterBranch !== 'semua' && cert.cabang !== state.filterBranch) return false;
      if (state.filterType !== 'semua' && certTypeOf(cert) !== state.filterType) return false;
      if (!query) return true;
      const type = typeInfo(certTypeOf(cert));
      return [cert.nama, cert.id, cert.nomor_sertifikat, cert.jenis, cert.posisi, cert.divisi,
        type.kode, type.label, certTypeOf(cert)].some((value) =>
        String(value || '').toLowerCase().includes(query)
      );
    });
  }

  function statusBadge(status) {
    const raw = String(status || 'TIDAK DIKETAHUI').toUpperCase();
    const valid = raw === 'VALID';
    const badge = el('span', `badge ${valid ? 'badge-valid' : 'badge-revoked'}`, valid ? 'VALID' : 'REVOKED');
    badge.dataset.status = raw;
    if (!valid) badge.title = `Status arsip: ${raw}`;
    return badge;
  }

  function typeBadge(cert) {
    const key = certTypeOf(cert);
    const info = typeInfo(key);
    const badge = el('span', `badge badge-type badge-type-${key}`, info.kode);
    badge.title = info.label;
    return badge;
  }

  function buildRow(cert) {
    const row = el('tr');
    const branch = state.branchMap[cert.cabang];

    row.appendChild(el('td', 'cell-no tnum', ''));
    const typeCell = el('td', 'cell-type');
    typeCell.appendChild(typeBadge(cert));
    row.appendChild(typeCell);
    row.appendChild(el('td', 'cell-mono tnum', cert.id || '—'));
    row.appendChild(el('td', 'cell-mono tnum', cert.nomor_sertifikat || '—'));
    row.appendChild(el('td', 'cell-name', cert.nama || '—'));

    const branchCell = el('td');
    branchCell.appendChild(el('span', 'badge badge-cabang', cert.nama_cabang || (branch && branch.nama_cabang) || cert.cabang || 'Halcom Padang'));
    row.appendChild(branchCell);

    row.appendChild(el('td', 'cell-date tnum', cert.tanggal_terbit || '—'));

    const statusCell = el('td');
    statusCell.appendChild(statusBadge(cert.status));
    row.appendChild(statusCell);

    const actionCell = el('td');
    const actions = el('div', 'row-actions');
    const verify = el('a', 'row-btn', 'Verify');
    verify.href = `./?id=${encodeURIComponent(cert.id || '')}`;
    verify.target = '_blank';
    verify.rel = 'noopener';
    verify.setAttribute('aria-label', `Buka hasil verifikasi untuk ${cert.nama || cert.id}`);
    const generate = el('button', 'row-btn', 'PNG');
    generate.type = 'button';
    generate.addEventListener('click', () => generateImages({ ids: [cert.id] }, generate, 'Membuat…'));
    actions.append(verify, generate);
    actionCell.appendChild(actions);
    row.appendChild(actionCell);
    return row;
  }

  function renderTable() {
    const filtered = getFilteredCertificates();
    dom.listCount.textContent = `Menampilkan ${filtered.length} dari ${state.certificates.length} sertifikat`;
    clear(dom.tbody);

    if (!filtered.length) {
      const row = el('tr');
      const cell = el('td', 'table-empty', state.certificates.length
        ? 'Tidak ada sertifikat yang cocok dengan filter atau kata kunci.'
        : 'Belum ada sertifikat. Terbitkan lewat tab Issue.');
      cell.colSpan = 9;
      row.appendChild(cell);
      dom.tbody.appendChild(row);
      return;
    }

    const fragment = document.createDocumentFragment();
    filtered.forEach((cert, index) => {
      const row = buildRow(cert);
      row.firstChild.textContent = String(index + 1);
      fragment.appendChild(row);
    });
    dom.tbody.appendChild(fragment);
  }

  /* ------------------------------------------------------------------------
   * Generate gambar sertifikat (PNG / ZIP)
   * ---------------------------------------------------------------------- */
  function renderGenerateResult(result) {
    const box = dom.generateResult;
    clear(box);
    box.hidden = false;
    box.className = 'generate-result';
    const files = Array.isArray(result.files) ? result.files : [];
    const skipped = Array.isArray(result.skipped) ? result.skipped : [];

    if (!files.length) {
      box.classList.add('is-error');
      box.appendChild(el('p', 'result-title', 'Tidak ada sertifikat yang bisa dibuatkan gambar.'));
      if (skipped.length) box.appendChild(el('p', null, skipped.join('; ')));
      return;
    }

    const head = el('div', 'result-head');
    head.appendChild(el('span', 'result-title', `${files.length} gambar sertifikat berhasil dibuat.`));
    if (result.zip && result.zip.url) {
      const zip = el('a', 'zip-link', 'Unduh semua (.zip)');
      zip.href = result.zip.url;
      zip.setAttribute('download', result.zip.filename || 'sertifikat.zip');
      head.appendChild(zip);
    }
    box.appendChild(head);

    const links = el('div', 'result-links');
    files.slice(0, 60).forEach((file) => {
      const link = el('a', 'file-chip', file.filename);
      link.href = file.url;
      link.target = '_blank';
      link.rel = 'noopener';
      link.title = `Buka ${file.filename}`;
      links.appendChild(link);
    });
    box.appendChild(links);
    if (files.length > 60) {
      box.appendChild(el('p', null, `Menampilkan 60 dari ${files.length} file pertama. Gunakan arsip ZIP untuk mengunduh semuanya.`));
    }
    if (skipped.length) box.appendChild(el('p', null, `Dilewati: ${skipped.join('; ')}`));
  }

  function renderSingleResult(result, record) {
    const node = dom.single.feedback;
    const files = Array.isArray(result.files) ? result.files : [];
    const skipped = Array.isArray(result.skipped) ? result.skipped : [];
    node.hidden = false;
    node.className = 'feedback is-success last-result';
    clear(node);
    node.appendChild(el('strong', 'feedback-title', files.length
      ? 'Sertifikat tersimpan & gambar siap.'
      : 'Sertifikat berhasil disimpan.'));

    const info = el('p', 'last-result-info');
    info.appendChild(document.createTextNode('Nomor '));
    info.appendChild(el('code', null, record.nomor_sertifikat || '—'));
    info.appendChild(document.createTextNode(' • ID '));
    info.appendChild(el('code', null, record.id || '—'));
    info.appendChild(document.createTextNode(` • ${record.nama || '—'}`));
    node.appendChild(info);
    node.appendChild(el('p', 'last-result-meta',
      `${record.nama_cabang || ''} — ${record.entitas || ''}, ${record.tanggal_terbit || ''}.`));

    const actions = el('div', 'feedback-actions');
    const verify = el('a', 'inline-link verify-link', 'Buka Halaman Verifikasi');
    verify.href = `./?id=${encodeURIComponent(record.id || '')}`;
    verify.target = '_blank';
    verify.rel = 'noopener';
    actions.appendChild(verify);

    if (files.length) {
      const png = el('a', 'btn btn-secondary', 'Buka PNG');
      png.href = files[0].url;
      png.target = '_blank';
      png.rel = 'noopener';
      actions.appendChild(png);
      if (result.zip && result.zip.url) {
        const zip = el('a', 'btn btn-primary zip-link-inline', 'Unduh ZIP');
        zip.href = result.zip.url;
        zip.setAttribute('download', result.zip.filename || 'sertifikat.zip');
        actions.appendChild(zip);
      }
    } else {
      const generate = el('button', 'btn btn-primary single-generate-btn', 'Generate Gambar PNG / ZIP');
      generate.type = 'button';
      generate.addEventListener('click', () =>
        generateImages({ ids: [record.id] }, generate, 'Membuat gambar…', {
          target: 'single',
          record,
        }));
      actions.appendChild(generate);
    }
    node.appendChild(actions);
    if (skipped.length) node.appendChild(el('p', 'last-result-skipped', `Dilewati: ${skipped.join('; ')}`));
  }

  async function generateImages(payload, button, busyText = 'Memproses…', options = {}) {
    hideListError();
    setBusy(button, true, busyText);
    try {
      const result = await fetchJson(API.generate, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (options.target === 'single' && options.record) {
        renderSingleResult(result, options.record);
      } else {
        renderGenerateResult(result);
        dom.generateResult.scrollIntoView({
          behavior: prefersReducedMotion() ? 'auto' : 'smooth',
          block: 'nearest',
        });
      }
    } catch (error) {
      if (options.target === 'single') {
        showFeedback(dom.single.feedback, 'error', 'Gagal membuat gambar sertifikat.', [error.message]);
      } else {
        showListError(`Gagal membuat gambar sertifikat: ${error.message}`);
      }
    } finally {
      setBusy(button, false);
    }
  }

  /* ------------------------------------------------------------------------
   * Form Issue (satuan): simpan
   * ---------------------------------------------------------------------- */
  function handleSingleSubmit(event) {
    event.preventDefault();
    hideFeedback(dom.single.feedback);

    if (typeof dom.single.form.reportValidity === 'function' && !dom.single.form.reportValidity()) return;

    const cabang = dom.single.cabang.value;
    if (!cabang || !state.branchMap[cabang]) {
      showFeedback(dom.single.feedback, 'error', 'Cabang belum dipilih.', ['Pilih salah satu cabang terlebih dahulu.']);
      dom.single.cabang.focus();
      return;
    }
    const mulai = dom.single.mulai.value;
    const selesai = dom.single.selesai.value;
    if (mulai && selesai && selesai < mulai) {
      showFeedback(dom.single.feedback, 'error', 'Periode tidak valid.', ['Periode selesai tidak boleh lebih awal dari periode mulai.']);
      dom.single.selesai.focus();
      return;
    }

    const type = state.activeType;
    const payload = {
      cabang,
      certificate_type: type,
      nama: dom.single.nama.value.trim(),
      periode_mulai: mulai,
      periode_selesai: selesai,
      tanggal_terbit: dom.single.tanggal.value,
      status: dom.single.status.value,
    };
    if (type === 'internship') {
      payload.jenis = dom.single.jenis.value.trim();
      payload.posisi = dom.single.posisi.value.trim();
    } else if (type === 'employment') {
      payload.posisi = dom.single.posisi.value.trim();
      payload.divisi = dom.single.divisi.value.trim();
    } else if (type === 'training') {
      payload.jenis = dom.single.jenis.value.trim();
      payload.durasi = dom.single.durasi.value.trim();
      const jamRaw = dom.single.jam.value.trim();
      if (jamRaw !== '') payload.jam = jamRaw;
    }
    if (dom.single.locationFormat.value !== '') {
      payload.location_include_entity = dom.single.locationFormat.value === 'true';
    }

    setBusy(dom.single.submit, true, 'Menyimpan…');
    return fetchJson(API.certificates, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }).then(async (data) => {
      const record = data.certificate || {};
      // Siapkan input berikutnya: cabang, tanggal, tipe, dan jenis dipertahankan.
      dom.single.nama.value = '';
      dom.single.posisi.value = '';
      dom.single.divisi.value = '';
      dom.single.durasi.value = '';
      dom.single.jam.value = '';
      dom.single.locationFormat.value = '';
      dom.single.status.value = 'VALID';
      renderSingleResult({ files: [], zip: null, skipped: [] }, record);
      updatePreview();
      await loadCertificates();
      dom.single.nama.focus();
      // Generate PNG + ZIP otomatis agar panel hasil terakhir langsung lengkap.
      try {
        const result = await fetchJson(API.generate, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ ids: [record.id] }),
        });
        renderSingleResult(result, record);
      } catch (genError) {
        renderSingleResult({ files: [], zip: null, skipped: [genError.message] }, record);
      }
    }).catch((error) => {
      showFeedback(dom.single.feedback, 'error', 'Gagal menyimpan sertifikat.', [error.message]);
    }).finally(() => {
      setBusy(dom.single.submit, false);
    });
  }

  /* ------------------------------------------------------------------------
   * Bulk CSV / XLSX
   * ---------------------------------------------------------------------- */
  function setBulkOpen(open) {
    dom.bulk.panel.hidden = !open;
    dom.bulk.toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    dom.bulk.toggle.classList.toggle('is-active', open);
    if (open) {
      if (!dom.bulk.tanggal.value) dom.bulk.tanggal.value = todayIso();
      dom.bulk.cabang.focus();
    }
  }

  function clearMassResult() {
    dom.bulk.result.hidden = true;
    clear(dom.bulk.result);
  }

  function buildImportTable(created) {
    const wrap = el('div', 'table-wrap');
    const table = el('table', 'cert-table compact');
    const caption = el('caption', 'sr-only', 'Sertifikat yang berhasil dibuat dari file');
    table.appendChild(caption);

    const thead = el('thead');
    const headRow = el('tr');
    ['No', 'Tipe', 'Nama Penerima', 'ID Sertifikat', 'Nomor Sertifikat', 'Cabang'].forEach((label) => {
      const th = el('th', null, label);
      th.scope = 'col';
      headRow.appendChild(th);
    });
    thead.appendChild(headRow);
    table.appendChild(thead);

    const tbody = el('tbody');
    const shown = created.slice(0, 100);
    shown.forEach((record, index) => {
      const row = el('tr');
      row.appendChild(el('td', 'cell-no tnum', String(index + 1)));
      const typeCell = el('td', 'cell-type');
      typeCell.appendChild(typeBadge(record));
      row.appendChild(typeCell);
      row.appendChild(el('td', 'cell-name', record.nama || '—'));
      row.appendChild(el('td', 'cell-mono tnum', record.id || '—'));
      row.appendChild(el('td', 'cell-mono tnum', record.nomor_sertifikat || '—'));
      const branchCell = el('td');
      branchCell.appendChild(el('span', 'badge badge-cabang', record.nama_cabang || record.cabang || '—'));
      row.appendChild(branchCell);
      tbody.appendChild(row);
    });
    table.appendChild(tbody);
    wrap.appendChild(table);
    return wrap;
  }

  function renderMassResult(result) {
    const box = dom.bulk.result;
    clear(box);
    box.hidden = false;
    const created = Array.isArray(result.created) ? result.created : [];
    const errors = Array.isArray(result.errors) ? result.errors : [];

    const summary = el('p', 'import-summary');
    summary.appendChild(el('strong', null, `${created.length} sertifikat dibuat untuk ${result.nama_cabang || result.branch || 'cabang terpilih'}.`));
    summary.appendChild(document.createTextNode(` Total baris data: ${result.total_rows || 0}. Baris gagal: ${errors.length}.`));
    box.appendChild(summary);

    if (errors.length) {
      const list = el('ul', 'error-list');
      errors.forEach((item) => {
        list.appendChild(el('li', null, `Baris ${item.row}: ${item.message}`));
      });
      box.appendChild(list);
    }

    if (created.length) {
      box.appendChild(buildImportTable(created));
      if (created.length > 100) {
        box.appendChild(el('p', 'import-summary', `Tabel hanya menampilkan 100 dari ${created.length} sertifikat yang dibuat. Semua data sudah tersimpan.`));
      }
    }
  }

  async function handleMassSubmit(event) {
    event.preventDefault();
    hideFeedback(dom.bulk.feedback);
    clearMassResult();

    if (typeof dom.bulk.form.reportValidity === 'function' && !dom.bulk.form.reportValidity()) return;

    const cabang = dom.bulk.cabang.value;
    if (!cabang || !state.branchMap[cabang]) {
      showFeedback(dom.bulk.feedback, 'error', 'Cabang belum dipilih.', ['Pilih salah satu cabang terlebih dahulu.']);
      dom.bulk.cabang.focus();
      return;
    }
    const file = dom.bulk.file.files && dom.bulk.file.files[0];
    if (!file) {
      showFeedback(dom.bulk.feedback, 'error', 'File belum dipilih.', ['Pilih file CSV atau XLSX yang berisi daftar peserta.']);
      dom.bulk.file.focus();
      return;
    }
    const lowerName = file.name.toLowerCase();
    if (!lowerName.endsWith('.csv') && !lowerName.endsWith('.xlsx')) {
      showFeedback(dom.bulk.feedback, 'error', 'Format file tidak didukung.', ['Gunakan file .csv atau .xlsx (file .xls harap disimpan ulang sebagai .xlsx).']);
      dom.bulk.file.focus();
      return;
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      showFeedback(dom.bulk.feedback, 'error', 'Ukuran file terlalu besar.', ['Maksimal 6 MB per upload.']);
      return;
    }

    const params = new URLSearchParams({
      cabang,
      tanggal_terbit: dom.bulk.tanggal.value,
      jenis: dom.bulk.jenis.value.trim(),
      certificate_type: state.activeType,
    });

    setBusy(dom.bulk.submit, true, 'Memproses…');
    try {
      const buffer = await file.arrayBuffer();
      const result = await fetchJson(`${API.importUrl}?${params.toString()}`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/octet-stream',
          'X-File-Name': encodeURIComponent(file.name),
        },
        body: buffer,
      });

      renderMassResult(result);
      const created = Array.isArray(result.created) ? result.created : [];
      const errors = Array.isArray(result.errors) ? result.errors : [];
      if (created.length) {
        showFeedback(
          dom.bulk.feedback,
          errors.length ? 'info' : 'success',
          `${created.length} sertifikat berhasil dibuat${errors.length ? `, ${errors.length} baris dilewati` : ''}.`,
          ['Nomor urut dan ID sudah tersimpan otomatis. Lihat rincian di bawah.']
        );
        dom.bulk.file.value = '';
        await loadCertificates();
      } else {
        showFeedback(dom.bulk.feedback, 'error', 'Tidak ada sertifikat yang dibuat.', ['Periksa daftar kesalahan di bawah, perbaiki file, lalu upload ulang.']);
      }
      updatePreview();
    } catch (error) {
      showFeedback(dom.bulk.feedback, 'error', 'Import gagal.', [error.message]);
    } finally {
      setBusy(dom.bulk.submit, false);
    }
  }

  /* ------------------------------------------------------------------------
   * Event & inisialisasi
   * ---------------------------------------------------------------------- */
  function bindEvents() {
    dom.navItems.forEach((item) => {
      item.addEventListener('click', () => setView(item.dataset.view));
    });

    dom.typeInputs.forEach((input) => {
      input.addEventListener('change', () => {
        if (input.checked) setActiveType(input.value);
      });
    });

    dom.bulk.toggle.addEventListener('click', () => setBulkOpen(dom.bulk.panel.hidden));

    // Form Issue: pratinjau & submit
    [dom.single.cabang, dom.single.tanggal].forEach((field) => {
      field.addEventListener('change', () => updatePreview());
      field.addEventListener('input', () => updatePreview());
    });
    dom.single.locationFormat.addEventListener('change', () => {
      refreshLocationHint();
      refreshLocationPreview();
    });
    dom.single.form.addEventListener('submit', handleSingleSubmit);
    dom.single.form.addEventListener('reset', () => {
      window.setTimeout(() => {
        applySingleDefaults();
        updatePreview();
      }, 0);
    });

    // Bulk
    [dom.bulk.cabang, dom.bulk.tanggal].forEach((field) => {
      field.addEventListener('change', applyMassDefaults);
    });
    dom.bulk.form.addEventListener('submit', handleMassSubmit);

    // Settings
    SETTING_BRANCHES.forEach((key) => {
      const toggle = dom.settings.toggles[key];
      if (toggle) toggle.addEventListener('change', () => syncSettingPreview(key));
    });
    dom.settings.form.addEventListener('submit', handleSettingsSubmit);

    // Archive: filter & pencarian
    dom.filterCabang.addEventListener('change', () => {
      state.filterBranch = dom.filterCabang.value;
      renderTable();
    });
    dom.filterType.addEventListener('change', () => {
      state.filterType = dom.filterType.value;
      renderTable();
    });
    dom.filterSearch.addEventListener('input', () => {
      state.search = dom.filterSearch.value;
      renderTable();
    });

    dom.btnGenerate.title = 'Membuat gambar PNG (+ ZIP) untuk arsip yang sedang difilter.';
    dom.btnGenerate.addEventListener('click', () => {
      const payload = state.filterBranch === 'semua' ? { cabang: 'semua' } : { cabang: state.filterBranch };
      if (state.filterType !== 'semua') payload.certificate_type = state.filterType;
      generateImages(payload, dom.btnGenerate, 'Membuat gambar…');
    });

    window.addEventListener('hashchange', () => {
      const view = window.location.hash.replace('#', '');
      if (VIEWS.includes(view) && view !== state.activeView) setView(view, { updateHash: false });
    });
  }

  function disableAll(message) {
    [dom.single.submit, dom.bulk.submit, dom.btnGenerate, dom.settings.submit].forEach((button) => {
      if (button) button.disabled = true;
    });
    resetPreview(message);
  }

  async function init() {
    bindEvents();
    const initialView = window.location.hash.replace('#', '');
    setView(VIEWS.includes(initialView) ? initialView : 'issue', { updateHash: false });

    try {
      await loadBranches();
    } catch (error) {
      dom.listCount.textContent = 'Gagal memuat konfigurasi';
      showListError(error.message);
      disableAll(error.message);
      clear(dom.tbody);
      const row = el('tr');
      const cell = el('td', 'table-empty', 'Panel admin tidak dapat terhubung ke server.');
      cell.colSpan = 9;
      row.appendChild(cell);
      dom.tbody.appendChild(row);
      return;
    }

    setActiveType(state.activeType);
    applySingleDefaults();
    applyMassDefaults();
    await loadSettings();
    await loadCertificates();
    updatePreview();
  }

  init();
})();
