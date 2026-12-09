// ===== MÜŞTERİ HARİTASI & ROTA MODÜLÜ (Berlin - Kassen Keskin) =====

const HARITA_ORIGIN = {
    name: 'Kassen Keskin',
    address: 'Stülpnagelstraße 3, 14059 Berlin, Deutschland',
    shortAddress: 'Stülpnagelstraße 3, 14059 Berlin',
    lat: 52.5105,
    lng: 13.2834
};

const HARITA_STATE = {
    initialized: false,
    customers: [],
    filtered: [],
    geoCache: {},
    routeStops: [], // Array of customer objects in visit order
    routeMode: false,
    map: null,
    clusterLayer: null,
    routeLayer: null,
    hqMarker: null,
    markersByKey: {},
    pollTimer: null,
    lastCacheRefreshCount: 0,
    resizerBound: false
};

function haritaEscapeHtml(str) {
    return String(str ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function haritaNormalizeGeoKey(row) {
    const s = String(row.Strasse || '').trim().toLowerCase().replace(/\s+/g, ' ');
    const p = String(row.PLZ || '').trim().toLowerCase().replace(/\s+/g, '');
    const o = String(row.Ort || '').trim().toLowerCase().replace(/\s+/g, ' ');
    if (!s && !p) return '';
    return `${s}|${p}|${o}`;
}

function haritaFormatAddress(row) {
    const s = String(row.Strasse || '').trim();
    const p = String(row.PLZ || '').trim();
    const o = String(row.Ort || '').trim();
    const po = [p, o].filter(Boolean).join(' ');
    return [s, po].filter(Boolean).join(', ');
}

function haritaCustomerId(row) {
    return String(row.kKunde ?? row.KundenNr ?? `${row.Firma || ''}|${row.Strasse || ''}`);
}

function haritaGetGeo(row) {
    const key = haritaNormalizeGeoKey(row);
    if (!key) return null;
    return HARITA_STATE.geoCache[key] || null;
}

async function initHaritaTab(forceReload = false) {
    haritaBindResizer();
    haritaInitMap();

    if (!HARITA_STATE.initialized || forceReload) {
        await Promise.all([
            haritaLoadCustomers(forceReload),
            haritaLoadGeoCache()
        ]);
        haritaPopulateFilters();
        HARITA_STATE.initialized = true;
    } else {
        await haritaLoadGeoCache();
    }

    haritaApplyFilters();
    setTimeout(() => {
        if (HARITA_STATE.map) HARITA_STATE.map.invalidateSize();
    }, 150);
}

async function haritaLoadCustomers(forceReload = false) {
    try {
        if (!forceReload && typeof datasets !== 'undefined' && Array.isArray(datasets.custom) && datasets.custom.length > 0) {
            HARITA_STATE.customers = datasets.custom;
            return;
        }
        const resp = await fetch('/api/customers_custom');
        if (!resp.ok) throw new Error('Müşteriler yüklenemedi');
        const data = await resp.json();
        HARITA_STATE.customers = Array.isArray(data) ? data : [];
        if (typeof datasets !== 'undefined') {
            datasets.custom = HARITA_STATE.customers;
        }
    } catch (err) {
        console.error('Harita müşteri yükleme hatası:', err);
    }
}

async function haritaLoadGeoCache() {
    try {
        const resp = await fetch('/api/geocode/cache');
        if (!resp.ok) return;
        const data = await resp.json();
        HARITA_STATE.geoCache = data.cache || {};
        if (data.job) {
            haritaUpdateGeoJobUI(data.job);
            if (data.job.running && !HARITA_STATE.pollTimer) {
                haritaStartPolling();
            }
        }
    } catch (err) {
        console.error('Geocode cache yükleme hatası:', err);
    }
}

function haritaInitMap() {
    if (HARITA_STATE.map) return;
    const mapEl = document.getElementById('haritaMap');
    if (!mapEl || typeof L === 'undefined') return;

    const map = L.map('haritaMap', {
        center: [52.5200, 13.4050],
        zoom: 11,
        preferCanvas: true
    });

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '&copy; OpenStreetMap'
    }).addTo(map);

    if (typeof L.markerClusterGroup === 'function') {
        HARITA_STATE.clusterLayer = L.markerClusterGroup({
            chunkedLoading: true,
            maxClusterRadius: 45,
            spiderfyOnMaxZoom: true,
            showCoverageOnHover: false
        });
    } else {
        HARITA_STATE.clusterLayer = L.layerGroup();
    }
    map.addLayer(HARITA_STATE.clusterLayer);

    HARITA_STATE.routeLayer = L.layerGroup().addTo(map);

    // Kassen Keskin HQ Marker — only visible when zoomed in closely (zoom >= 13) so it never covers customer clusters
    const hqIcon = L.divIcon({
        className: 'harita-hq-marker',
        html: 'KK',
        iconSize: [30, 30],
        iconAnchor: [15, 15]
    });
    HARITA_STATE.hqMarker = L.marker([HARITA_ORIGIN.lat, HARITA_ORIGIN.lng], {
        icon: hqIcon,
        zIndexOffset: 0
    });
    HARITA_STATE.hqMarker.bindPopup(
        `<div class="harita-popup-title">${haritaEscapeHtml(HARITA_ORIGIN.name)} (Başlangıç)</div>` +
        `<div class="harita-popup-meta">${haritaEscapeHtml(HARITA_ORIGIN.shortAddress)}</div>`
    );

    const updateHqVisibility = () => {
        if (!HARITA_STATE.hqMarker || !HARITA_STATE.map) return;
        const shouldShow = HARITA_STATE.map.getZoom() >= 13;
        const isShown = HARITA_STATE.map.hasLayer(HARITA_STATE.hqMarker);
        if (shouldShow && !isShown) {
            HARITA_STATE.hqMarker.addTo(HARITA_STATE.map);
        } else if (!shouldShow && isShown) {
            HARITA_STATE.map.removeLayer(HARITA_STATE.hqMarker);
        }
    };
    map.on('zoomend', updateHqVisibility);
    updateHqVisibility();

    // Home Control (below Zoom + / - on top-left) — centers map on Kassen Keskin
    const HomeControl = L.Control.extend({
        options: { position: 'topleft' },
        onAdd: function () {
            const container = L.DomUtil.create('div', 'leaflet-bar leaflet-control harita-home-bar');
            const btn = L.DomUtil.create('a', 'harita-home-btn', container);
            btn.href = '#';
            btn.role = 'button';
            btn.title = 'Kassen Keskin Konumuna Dön';
            btn.setAttribute('aria-label', 'Kassen Keskin Konumuna Dön');
            btn.innerHTML = '🏠';
            L.DomEvent.disableClickPropagation(container);
            L.DomEvent.on(btn, 'click', (e) => {
                L.DomEvent.preventDefault(e);
                haritaGoHome();
            });
            return container;
        }
    });
    map.addControl(new HomeControl());

    // Google Maps-style Fullscreen Control (top-right)
    const FullscreenControl = L.Control.extend({
        options: { position: 'topright' },
        onAdd: function () {
            const btn = L.DomUtil.create('button', 'harita-fs-control');
            btn.type = 'button';
            btn.id = 'haritaFsBtn';
            btn.title = 'Tam Ekran (Aç / Kapat)';
            btn.innerHTML = '⛶';
            L.DomEvent.disableClickPropagation(btn);
            L.DomEvent.on(btn, 'click', (e) => {
                L.DomEvent.preventDefault(e);
                haritaToggleFullscreen();
            });
            return btn;
        }
    });
    map.addControl(new FullscreenControl());

    document.addEventListener('fullscreenchange', haritaSyncFullscreenUI);
    document.addEventListener('webkitfullscreenchange', haritaSyncFullscreenUI);
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            const pane = document.querySelector('.harita-bottom-pane');
            if (pane && pane.classList.contains('harita-is-fullscreen')) {
                pane.classList.remove('harita-is-fullscreen');
                haritaSyncFullscreenUI();
            }
        }
    });

    HARITA_STATE.map = map;
    haritaResolveOriginCoords();
}

async function haritaResolveOriginCoords() {
    const cacheKey = 'haritaOriginCoords_Stuelpnagel3_14059';
    try {
        const saved = localStorage.getItem(cacheKey);
        if (saved) {
            const parsed = JSON.parse(saved);
            if (parsed && typeof parsed.lat === 'number' && typeof parsed.lng === 'number') {
                HARITA_ORIGIN.lat = parsed.lat;
                HARITA_ORIGIN.lng = parsed.lng;
                if (HARITA_STATE.hqMarker) {
                    HARITA_STATE.hqMarker.setLatLng([parsed.lat, parsed.lng]);
                }
                return;
            }
        }
    } catch (_) {}

    try {
        const url = 'https://nominatim.openstreetmap.org/search?format=json&limit=1&street=' +
            encodeURIComponent('Stülpnagelstraße 3') +
            '&postalcode=14059&city=Berlin&countrycodes=de';
        const resp = await fetch(url, { headers: { 'Accept': 'application/json' } });
        if (!resp.ok) return;
        const data = await resp.json();
        if (Array.isArray(data) && data.length > 0) {
            const lat = parseFloat(data[0].lat);
            const lng = parseFloat(data[0].lon);
            if (!isNaN(lat) && !isNaN(lng)) {
                HARITA_ORIGIN.lat = lat;
                HARITA_ORIGIN.lng = lng;
                if (HARITA_STATE.hqMarker) {
                    HARITA_STATE.hqMarker.setLatLng([lat, lng]);
                }
                try {
                    localStorage.setItem(cacheKey, JSON.stringify({ lat, lng }));
                } catch (_) {}
                if (HARITA_STATE.routeStops.length > 0) {
                    haritaRenderRoute();
                }
            }
        }
    } catch (_) {}
}

function haritaGoHome() {
    if (!HARITA_STATE.map) return;
    HARITA_STATE.map.setView([HARITA_ORIGIN.lat, HARITA_ORIGIN.lng], 14, { animate: true });
}

function haritaIsFullscreen() {
    const pane = document.querySelector('.harita-bottom-pane');
    if (!pane) return false;
    return (
        document.fullscreenElement === pane ||
        document.webkitFullscreenElement === pane ||
        pane.classList.contains('harita-is-fullscreen')
    );
}

function haritaToggleFullscreen() {
    const pane = document.querySelector('.harita-bottom-pane');
    if (!pane) return;

    if (haritaIsFullscreen()) {
        pane.classList.remove('harita-is-fullscreen');
        if (document.fullscreenElement) {
            document.exitFullscreen().catch(() => {});
        } else if (document.webkitFullscreenElement) {
            document.webkitExitFullscreen();
        }
        haritaSyncFullscreenUI();
    } else {
        if (pane.requestFullscreen) {
            pane.requestFullscreen().catch(() => {
                pane.classList.add('harita-is-fullscreen');
                haritaSyncFullscreenUI();
            });
        } else if (pane.webkitRequestFullscreen) {
            pane.webkitRequestFullscreen();
        } else {
            pane.classList.add('harita-is-fullscreen');
            haritaSyncFullscreenUI();
        }
    }
}

function haritaSyncFullscreenUI() {
    const btn = document.getElementById('haritaFsBtn');
    const isFs = haritaIsFullscreen();
    if (btn) {
        btn.innerHTML = isFs ? '✕' : '⛶';
        btn.title = isFs ? 'Tam Ekrandan Çık (ESC)' : 'Tam Ekran';
    }
    setTimeout(() => {
        if (HARITA_STATE.map) HARITA_STATE.map.invalidateSize();
    }, 120);
}

function haritaToggleRoutePane(forceState) {
    const pane = document.querySelector('.harita-bottom-pane');
    if (!pane) return;
    const collapse = typeof forceState === 'boolean'
        ? forceState
        : !pane.classList.contains('route-collapsed');
    pane.classList.toggle('route-collapsed', collapse);
    setTimeout(() => {
        if (HARITA_STATE.map) HARITA_STATE.map.invalidateSize();
    }, 230);
}

function haritaPopulateFilters() {
    const katSelect = document.getElementById('haritaFilterKategorie');
    const grpSelect = document.getElementById('haritaFilterGruppe');
    if (!katSelect || !grpSelect) return;

    const prevKat = katSelect.value;
    const prevGrp = grpSelect.value;

    const kats = new Set();
    const grps = new Set();
    HARITA_STATE.customers.forEach(c => {
        if (c.KundenKategorie) kats.add(String(c.KundenKategorie).trim());
        if (c.KundenGruppe) grps.add(String(c.KundenGruppe).trim());
    });

    katSelect.innerHTML = '<option value="">Tümü (Kategorie)</option>' +
        Array.from(kats).sort((a, b) => a.localeCompare(b, 'de')).map(v =>
            `<option value="${haritaEscapeHtml(v)}">${haritaEscapeHtml(v)}</option>`
        ).join('');

    grpSelect.innerHTML = '<option value="">Tümü (Gruppe)</option>' +
        Array.from(grps).sort((a, b) => a.localeCompare(b, 'de')).map(v =>
            `<option value="${haritaEscapeHtml(v)}">${haritaEscapeHtml(v)}</option>`
        ).join('');

    katSelect.value = prevKat;
    grpSelect.value = prevGrp;
}

function haritaResetFilters() {
    const ids = ['haritaFilterSearch', 'haritaFilterKategorie', 'haritaFilterGruppe', 'haritaFilterGeoStatus'];
    ids.forEach(id => {
        const el = document.getElementById(id);
        if (el) el.value = '';
    });
    haritaApplyFilters();
}

function haritaApplyFilters(fromUserFilterChange = false) {
    const searchVal = (document.getElementById('haritaFilterSearch')?.value || '').trim().toLowerCase();
    const katVal = document.getElementById('haritaFilterKategorie')?.value || '';
    const grpVal = document.getElementById('haritaFilterGruppe')?.value || '';
    const geoStatusVal = document.getElementById('haritaFilterGeoStatus')?.value || '';

    HARITA_STATE.filtered = HARITA_STATE.customers.filter(row => {
        if (katVal && String(row.KundenKategorie || '').trim() !== katVal) return false;
        if (grpVal && String(row.KundenGruppe || '').trim() !== grpVal) return false;

        if (searchVal) {
            const hay = [
                row.KundenNr,
                row.Firma,
                row.InhabeName,
                row.Strasse,
                row.PLZ,
                row.Ort
            ].map(x => String(x || '').toLowerCase()).join(' ');
            if (!hay.includes(searchVal)) return false;
        }

        if (geoStatusVal) {
            const geo = haritaGetGeo(row);
            const st = geo ? geo.status : 'pending';
            if (geoStatusVal === 'ok' && st !== 'ok') return false;
            if (geoStatusVal === 'pending' && st !== 'pending') return false;
            if (geoStatusVal === 'not_found' && st !== 'not_found') return false;
        }

        return true;
    });

    const shouldFit = fromUserFilterChange && HARITA_STATE.routeStops.length === 0 && !HARITA_STATE.routeMode;
    haritaUpdateStats();
    haritaRenderTable();
    haritaRenderMapMarkers(shouldFit);
    haritaRenderRoute();
}

function haritaUpdateStats() {
    let mapped = 0;
    let pending = 0;
    let notFound = 0;

    HARITA_STATE.filtered.forEach(row => {
        const geo = haritaGetGeo(row);
        if (geo && geo.status === 'ok') mapped++;
        else if (geo && geo.status === 'not_found') notFound++;
        else if (haritaNormalizeGeoKey(row)) pending++;
    });

    const el = document.getElementById('haritaStatsBadge');
    if (el) {
        el.innerHTML = `
            <span>Liste: <strong>${HARITA_STATE.filtered.length}</strong></span>
            <span>Haritada: <strong style="color:#4caf50;">${mapped}</strong></span>
            <span>Taranmamış: <strong style="color:#ffb74d;">${pending}</strong></span>
            ${notFound > 0 ? `<span>Bulunamadı: <strong style="color:#ef5350;">${notFound}</strong></span>` : ''}
        `;
    }
}

function haritaGetRouteIndex(row) {
    const id = haritaCustomerId(row);
    return HARITA_STATE.routeStops.findIndex(s => haritaCustomerId(s) === id);
}

function haritaRenderTable() {
    const tbody = document.getElementById('haritaTableBody');
    if (!tbody) return;

    const rows = HARITA_STATE.filtered;
    if (rows.length === 0) {
        tbody.innerHTML = '<tr><td colspan="7" style="text-align:center; padding:24px; color:#888;">Filtreye uygun müşteri bulunamadı.</td></tr>';
        return;
    }

    // Render up to 500 rows directly for smooth DOM speed; show notice if more
    const displayLimit = 600;
    const slice = rows.slice(0, displayLimit);

    let html = '';
    for (let i = 0; i < slice.length; i++) {
        const row = slice[i];
        const id = haritaCustomerId(row);
        const routeIdx = haritaGetRouteIndex(row);
        const inRoute = routeIdx >= 0;
        const geo = haritaGetGeo(row);
        const addr = haritaFormatAddress(row);

        let geoBadge = '<span class="harita-geo-dot pending" title="Henüz taranmadı"></span>Bekliyor';
        if (!haritaNormalizeGeoKey(row)) {
            geoBadge = '<span class="harita-geo-dot not_found"></span>Adres Yok';
        } else if (geo && geo.status === 'ok') {
            geoBadge = '<span class="harita-geo-dot ok" title="Haritada işaretli"></span>Haritada';
        } else if (geo && geo.status === 'not_found') {
            geoBadge = `<button type="button" class="harita-fix-btn" onclick="event.stopPropagation(); haritaOpenManualFix('${haritaEscapeHtml(id)}')" title="Google Maps'ten bulup kaydet">Bulunamadı ✏️</button>`;
        }

        html += `
            <tr class="${inRoute ? 'in-route' : ''}" data-cid="${haritaEscapeHtml(id)}" onclick="haritaOnRowClick('${haritaEscapeHtml(id)}')">
                <td style="text-align:center;" onclick="event.stopPropagation(); haritaToggleStopById('${haritaEscapeHtml(id)}')">
                    <span class="harita-route-pill ${inRoute ? 'selected' : ''}" title="${inRoute ? 'Rotadan çıkar' : 'Rotaya ekle'}">
                        ${inRoute ? (routeIdx + 1) : '+'}
                    </span>
                </td>
                <td>${haritaEscapeHtml(row.KundenNr || '')}</td>
                <td title="${haritaEscapeHtml(row.Firma || '')}"><strong>${haritaEscapeHtml(row.Firma || '')}</strong></td>
                <td title="${haritaEscapeHtml(row.InhabeName || '')}">${haritaEscapeHtml(row.InhabeName || '')}</td>
                <td>${haritaEscapeHtml(row.KundenKategorie || '')}</td>
                <td title="${haritaEscapeHtml(addr)}">${haritaEscapeHtml(addr)}</td>
                <td>${geoBadge}</td>
            </tr>
        `;
    }

    if (rows.length > displayLimit) {
        html += `<tr><td colspan="7" style="text-align:center; padding:10px; color:#ffb74d; background:#241f14;">
            İlk ${displayLimit} kayıt gösteriliyor (Toplam ${rows.length}). Daha spesifik görmek için yukarıdan kategori veya arama filtresi kullanın; haritada tüm koordinatlı kayıtlar görünür.
        </td></tr>`;
    }

    tbody.innerHTML = html;
}

function haritaFindCustomerById(id) {
    return HARITA_STATE.customers.find(c => haritaCustomerId(c) === id) || null;
}

function haritaFocusStop(row, minZoom = 14) {
    if (!row || !HARITA_STATE.map) return;
    const geo = haritaGetGeo(row);
    if (!geo || geo.status !== 'ok' || geo.lat == null || geo.lng == null) return;
    const currentZoom = HARITA_STATE.map.getZoom();
    const targetZoom = Math.max(currentZoom, minZoom);
    HARITA_STATE.map.setView([geo.lat, geo.lng], targetZoom, { animate: true });
}

function haritaOnRowClick(id) {
    const row = haritaFindCustomerById(id);
    if (!row) return;

    if (HARITA_STATE.routeMode) {
        haritaToggleStopById(id);
        return;
    }

    const geo = haritaGetGeo(row);
    if (geo && geo.status === 'ok' && HARITA_STATE.map) {
        haritaFocusStop(row, 15);
        const marker = HARITA_STATE.markersByKey[id];
        if (marker && typeof marker.openPopup === 'function') {
            setTimeout(() => marker.openPopup(), 250);
        }
    }
}

function haritaRenderMapMarkers(shouldFitBounds = false) {
    if (!HARITA_STATE.map || !HARITA_STATE.clusterLayer) return;

    HARITA_STATE.clusterLayer.clearLayers();
    HARITA_STATE.markersByKey = {};

    const pinIcon = L.divIcon({
        className: 'harita-pin-marker',
        html: '',
        iconSize: [14, 14],
        iconAnchor: [7, 7]
    });

    const markers = [];
    const boundsPoints = [];

    HARITA_STATE.filtered.forEach(row => {
        const geo = haritaGetGeo(row);
        if (!geo || geo.status !== 'ok' || geo.lat == null || geo.lng == null) return;

        const id = haritaCustomerId(row);
        const inRoute = haritaGetRouteIndex(row) >= 0;

        // Route stops are drawn separately in routeLayer so they stay visible outside clusters
        if (inRoute) {
            boundsPoints.push([geo.lat, geo.lng]);
            return;
        }

        const marker = L.marker([geo.lat, geo.lng], { icon: pinIcon });
        marker.bindPopup(() => haritaBuildPopupHtml(row));
        marker.on('click', (e) => {
            if (HARITA_STATE.routeMode) {
                L.DomEvent.stopPropagation(e);
                haritaToggleStopById(id);
            }
        });

        HARITA_STATE.markersByKey[id] = marker;
        markers.push(marker);
        boundsPoints.push([geo.lat, geo.lng]);
    });

    if (typeof HARITA_STATE.clusterLayer.addLayers === 'function') {
        HARITA_STATE.clusterLayer.addLayers(markers);
    } else {
        markers.forEach(m => HARITA_STATE.clusterLayer.addLayer(m));
    }

    // Auto-fit map ONLY when user explicitly changed a filter AND no route is active
    if (shouldFitBounds && HARITA_STATE.routeStops.length === 0 && !HARITA_STATE.routeMode) {
        const katVal = document.getElementById('haritaFilterKategorie')?.value || '';
        const searchVal = (document.getElementById('haritaFilterSearch')?.value || '').trim();
        if ((katVal || searchVal) && boundsPoints.length > 0 && boundsPoints.length <= 500) {
            try {
                const bounds = L.latLngBounds(boundsPoints);
                HARITA_STATE.map.fitBounds(bounds, { padding: [35, 35], maxZoom: 14 });
            } catch (_) {}
        }
    }
}

function haritaBuildPopupHtml(row) {
    const id = haritaCustomerId(row);
    const routeIdx = haritaGetRouteIndex(row);
    const inRoute = routeIdx >= 0;
    const addr = haritaFormatAddress(row);

    return `
        <div class="harita-popup-title">${haritaEscapeHtml(row.KundenNr || '')} - ${haritaEscapeHtml(row.Firma || '')}</div>
        <div class="harita-popup-meta">
            ${row.InhabeName ? `👤 ${haritaEscapeHtml(row.InhabeName)}<br>` : ''}
            ${row.KundenKategorie ? `🏷️ ${haritaEscapeHtml(row.KundenKategorie)}<br>` : ''}
            📍 ${haritaEscapeHtml(addr || 'Adres yok')}
        </div>
        <button type="button" class="harita-popup-btn ${inRoute ? 'remove' : ''}" onclick="haritaToggleStopById('${haritaEscapeHtml(id)}')">
            ${inRoute ? `✖ Rotadan Çıkar (Durak #${routeIdx + 1})` : '➕ Rotaya Ekle'}
        </button>
    `;
}

// ===== ROUTE MODE & MANAGEMENT =====

function haritaToggleRouteMode() {
    HARITA_STATE.routeMode = !HARITA_STATE.routeMode;
    const btn = document.getElementById('haritaBtnRouteMode');
    const hint = document.getElementById('haritaRouteModeHint');
    if (btn) {
        btn.classList.toggle('route-active', HARITA_STATE.routeMode);
        btn.innerHTML = HARITA_STATE.routeMode
            ? '🟠 Rota Modu: AÇIK (Haritadan Tıkla)'
            : '🛣️ Rota Oluştur';
    }
    if (hint) {
        hint.classList.toggle('visible', HARITA_STATE.routeMode);
    }
    // If Route Mode is turned on and stops already exist, focus on the last selected stop
    if (HARITA_STATE.routeMode && HARITA_STATE.routeStops.length > 0) {
        const lastStop = HARITA_STATE.routeStops[HARITA_STATE.routeStops.length - 1];
        haritaFocusStop(lastStop, 14);
    }
}

function haritaToggleStopById(id) {
    const existingIdx = HARITA_STATE.routeStops.findIndex(s => haritaCustomerId(s) === id);
    let addedRow = null;
    if (existingIdx >= 0) {
        HARITA_STATE.routeStops.splice(existingIdx, 1);
    } else {
        const row = haritaFindCustomerById(id);
        if (!row) return;
        HARITA_STATE.routeStops.push(row);
        addedRow = row;
    }
    haritaRenderTable();
    haritaRenderMapMarkers(false);
    haritaRenderRoute();

    // Center & zoom onto the newly added stop, preserving closer zoom if already zoomed in
    if (addedRow) {
        haritaFocusStop(addedRow, 14);
    }
}

function haritaMoveStop(idx, delta) {
    const newIdx = idx + delta;
    if (newIdx < 0 || newIdx >= HARITA_STATE.routeStops.length) return;
    const tmp = HARITA_STATE.routeStops[idx];
    HARITA_STATE.routeStops[idx] = HARITA_STATE.routeStops[newIdx];
    HARITA_STATE.routeStops[newIdx] = tmp;
    haritaRenderTable();
    haritaRenderRoute();
}

function haritaRemoveStop(idx) {
    HARITA_STATE.routeStops.splice(idx, 1);
    haritaRenderTable();
    haritaRenderMapMarkers();
    haritaRenderRoute();
}

function haritaClearRoute() {
    HARITA_STATE.routeStops = [];
    haritaRenderTable();
    haritaRenderMapMarkers();
    haritaRenderRoute();
}

function haritaDistanceKm(lat1, lng1, lat2, lng2) {
    const R = 6371;
    const dLat = (lat2 - lat1) * Math.PI / 180;
    const dLng = (lng2 - lng1) * Math.PI / 180;
    const a = Math.sin(dLat / 2) ** 2 +
        Math.cos(lat1 * Math.PI / 180) * Math.cos(lat2 * Math.PI / 180) *
        Math.sin(dLng / 2) ** 2;
    return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

function haritaOptimizeRouteOrder() {
    if (HARITA_STATE.routeStops.length < 2) return;

    const remaining = [...HARITA_STATE.routeStops];
    const ordered = [];
    let curLat = HARITA_ORIGIN.lat;
    let curLng = HARITA_ORIGIN.lng;

    while (remaining.length > 0) {
        let bestIdx = 0;
        let bestDist = Infinity;

        for (let i = 0; i < remaining.length; i++) {
            const g = haritaGetGeo(remaining[i]);
            if (g && g.status === 'ok') {
                const d = haritaDistanceKm(curLat, curLng, g.lat, g.lng);
                if (d < bestDist) {
                    bestDist = d;
                    bestIdx = i;
                }
            }
        }

        const chosen = remaining.splice(bestIdx, 1)[0];
        ordered.push(chosen);
        const cg = haritaGetGeo(chosen);
        if (cg && cg.status === 'ok') {
            curLat = cg.lat;
            curLng = cg.lng;
        }
    }

    HARITA_STATE.routeStops = ordered;
    haritaRenderTable();
    haritaRenderRoute();
}

function haritaRenderRoute() {
    const listEl = document.getElementById('haritaRouteList');
    const countEl = document.getElementById('haritaRouteCount');
    const warnEl = document.getElementById('haritaRouteWarn');
    const btnOpen = document.getElementById('haritaBtnOpenGmaps');
    const btnCopy = document.getElementById('haritaBtnCopyLink');
    const btnWa = document.getElementById('haritaBtnWhatsapp');
    const btnOpt = document.getElementById('haritaBtnOptimize');

    const stops = HARITA_STATE.routeStops;
    if (countEl) countEl.textContent = `(${stops.length})`;
    const tabCountEl = document.getElementById('haritaRouteTabCount');
    if (tabCountEl) tabCountEl.textContent = String(stops.length);

    const disabled = stops.length === 0;
    if (btnOpen) btnOpen.disabled = disabled;
    if (btnCopy) btnCopy.disabled = disabled;
    if (btnWa) btnWa.disabled = disabled;
    if (btnOpt) btnOpt.disabled = stops.length < 2;

    if (warnEl) {
        warnEl.classList.toggle('visible', stops.length > 10);
    }

    if (listEl) {
        if (stops.length === 0) {
            listEl.innerHTML = `
                <div class="harita-route-empty">
                    Henüz durak seçilmedi.<br><br>
                    Listeden <strong>+</strong> butonuna tıklayın veya <strong>Rota Oluştur</strong> modunu açıp haritadaki müşterilere sırayla tıklayın.
                </div>
            `;
        } else {
            listEl.innerHTML = stops.map((s, idx) => {
                const addr = haritaFormatAddress(s);
                return `
                    <div class="harita-stop-item">
                        <div class="harita-stop-num">${idx + 1}</div>
                        <div class="harita-stop-info">
                            <div class="harita-stop-name" title="${haritaEscapeHtml(s.Firma || '')}">
                                ${haritaEscapeHtml(s.KundenNr ? s.KundenNr + ' - ' : '')}${haritaEscapeHtml(s.Firma || '')}
                            </div>
                            <div class="harita-stop-addr" title="${haritaEscapeHtml(addr)}">${haritaEscapeHtml(addr || 'Adres yok')}</div>
                        </div>
                        <div class="harita-stop-actions">
                            <button type="button" class="harita-icon-btn" title="Yukarı" onclick="haritaMoveStop(${idx}, -1)" ${idx === 0 ? 'disabled' : ''}>▲</button>
                            <button type="button" class="harita-icon-btn" title="Aşağı" onclick="haritaMoveStop(${idx}, 1)" ${idx === stops.length - 1 ? 'disabled' : ''}>▼</button>
                            <button type="button" class="harita-icon-btn del" title="Çıkar" onclick="haritaRemoveStop(${idx})">✕</button>
                        </div>
                    </div>
                `;
            }).join('');
        }
    }

    // Draw numbered route markers & preview polyline on Leaflet
    if (HARITA_STATE.routeLayer && HARITA_STATE.map) {
        HARITA_STATE.routeLayer.clearLayers();
        const lineCoords = [[HARITA_ORIGIN.lat, HARITA_ORIGIN.lng]];

        stops.forEach((s, idx) => {
            const geo = haritaGetGeo(s);
            if (!geo || geo.status !== 'ok') return;

            lineCoords.push([geo.lat, geo.lng]);
            const numIcon = L.divIcon({
                className: 'harita-route-marker',
                html: String(idx + 1),
                iconSize: [28, 28],
                iconAnchor: [14, 14]
            });

            const m = L.marker([geo.lat, geo.lng], {
                icon: numIcon,
                zIndexOffset: 900 + idx
            });
            m.bindPopup(() => haritaBuildPopupHtml(s));
            m.on('click', (e) => {
                if (HARITA_STATE.routeMode) {
                    L.DomEvent.stopPropagation(e);
                    haritaToggleStopById(haritaCustomerId(s));
                }
            });
            HARITA_STATE.routeLayer.addLayer(m);
        });

        if (lineCoords.length > 1) {
            const poly = L.polyline(lineCoords, {
                color: '#ff9800',
                weight: 3.5,
                opacity: 0.85,
                dashArray: '8, 6'
            });
            HARITA_STATE.routeLayer.addLayer(poly);
        }
    }
}

function haritaStopToGoogleParam(row) {
    const addr = haritaFormatAddress(row);
    if (addr) {
        return `${addr}, Deutschland`;
    }
    const geo = haritaGetGeo(row);
    if (geo && geo.status === 'ok') {
        return `${geo.lat},${geo.lng}`;
    }
    return String(row.Firma || '').trim();
}

function haritaBuildGoogleMapsUrl() {
    const stops = HARITA_STATE.routeStops;
    if (stops.length === 0) return '';

    const origin = encodeURIComponent(HARITA_ORIGIN.address);
    const destination = encodeURIComponent(haritaStopToGoogleParam(stops[stops.length - 1]));

    let url = `https://www.google.com/maps/dir/?api=1&origin=${origin}&destination=${destination}&travelmode=driving`;

    if (stops.length > 1) {
        const waypoints = stops
            .slice(0, stops.length - 1)
            .map(s => encodeURIComponent(haritaStopToGoogleParam(s)))
            .join('%7C');
        url += `&waypoints=${waypoints}`;
    }
    return url;
}

function haritaOpenGoogleMaps() {
    const url = haritaBuildGoogleMapsUrl();
    if (!url) return;
    window.open(url, '_blank', 'noopener,noreferrer');
}

async function haritaCopyRouteLink() {
    const url = haritaBuildGoogleMapsUrl();
    if (!url) return;
    const btn = document.getElementById('haritaBtnCopyLink');
    try {
        await navigator.clipboard.writeText(url);
        if (btn) {
            const orig = btn.innerHTML;
            btn.innerHTML = '✅ Kopyalandı!';
            setTimeout(() => { btn.innerHTML = orig; }, 1800);
        }
    } catch (_) {
        window.prompt('Google Maps Rota Linki:', url);
    }
}

function haritaShareWhatsApp() {
    const url = haritaBuildGoogleMapsUrl();
    if (!url) return;

    const lines = [
        '🚗 *Günlük Müşteri Ziyaret Rotası*',
        `Başlangıç: ${HARITA_ORIGIN.name} (${HARITA_ORIGIN.shortAddress})`,
        ''
    ];

    HARITA_STATE.routeStops.forEach((s, idx) => {
        const addr = haritaFormatAddress(s);
        const nr = s.KundenNr ? ` (${s.KundenNr})` : '';
        lines.push(`${idx + 1}. *${s.Firma || 'Müşteri'}*${nr}${addr ? ' — ' + addr : ''}`);
    });

    lines.push('');
    lines.push('🗺️ *Google Maps Rota Linki:*');
    lines.push(url);

    const waUrl = 'https://wa.me/?text=' + encodeURIComponent(lines.join('\n'));
    window.open(waUrl, '_blank', 'noopener,noreferrer');
}

// ===== INCREMENTAL GEOCODING (AŞAMALI TARAMA) =====

async function haritaStartBatchScan(retryNotFound = false) {
    const batchLimit = parseInt(document.getElementById('haritaBatchSize')?.value || '50', 10) || 50;

    // Prioritize currently filtered customers!
    const items = [];
    const seen = new Set();

    HARITA_STATE.filtered.forEach(row => {
        const key = haritaNormalizeGeoKey(row);
        if (!key || seen.has(key)) return;
        const existing = HARITA_STATE.geoCache[key];
        if (existing && existing.status === 'ok') return;
        if (retryNotFound) {
            if (!existing || existing.status !== 'not_found') return;
        } else {
            if (existing && existing.status === 'not_found') return;
        }

        seen.add(key);
        items.push({
            key,
            strasse: row.Strasse || '',
            plz: row.PLZ || '',
            ort: row.Ort || '',
            label: `${row.KundenNr || ''} ${row.Firma || ''}`.trim()
        });
    });

    if (items.length === 0) {
        alert(retryNotFound
            ? 'Filtrelenen listede "Bulunamadı" durumunda adres yok.'
            : 'Filtrelenen listede taranacak yeni adres yok.');
        return;
    }

    try {
        const resp = await fetch('/api/geocode/batch', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                items,
                limit: batchLimit,
                retry_not_found: retryNotFound
            })
        });
        const data = await resp.json();
        if (!resp.ok) {
            alert(data.error || 'Tarama başlatılamadı.');
            return;
        }
        if (data.job) {
            haritaUpdateGeoJobUI(data.job);
            if (data.started) {
                HARITA_STATE.lastCacheRefreshCount = 0;
                haritaStartPolling();
            }
        }
    } catch (err) {
        console.error('Geocode batch error:', err);
        alert('Tarama başlatılırken bağlantı hatası oluştu.');
    }
}

async function haritaStopBatchScan() {
    try {
        await fetch('/api/geocode/stop', { method: 'POST' });
    } catch (err) {
        console.error('Geocode stop error:', err);
    }
}

function haritaStartPolling() {
    if (HARITA_STATE.pollTimer) clearInterval(HARITA_STATE.pollTimer);
    HARITA_STATE.pollTimer = setInterval(async () => {
        try {
            const resp = await fetch('/api/geocode/status');
            if (!resp.ok) return;
            const data = await resp.json();
            const job = data.job;
            if (!job) return;

            haritaUpdateGeoJobUI(job);

            // Refresh map live every 5 processed items or when finished
            if (job.processed - HARITA_STATE.lastCacheRefreshCount >= 5 || !job.running) {
                HARITA_STATE.lastCacheRefreshCount = job.processed;
                await haritaLoadGeoCache();
                haritaApplyFilters();
            }

            if (!job.running) {
                clearInterval(HARITA_STATE.pollTimer);
                HARITA_STATE.pollTimer = null;
            }
        } catch (err) {
            console.error('Geocode poll error:', err);
        }
    }, 2000);
}

function haritaUpdateGeoJobUI(job) {
    const bar = document.getElementById('haritaGeoBar');
    const fill = document.getElementById('haritaGeoFill');
    const text = document.getElementById('haritaGeoText');
    const btnScan = document.getElementById('haritaBtnScan');
    const btnStop = document.getElementById('haritaBtnStop');

    if (!bar) return;

    if (job.running) {
        bar.classList.add('visible');
        const pct = job.total > 0 ? Math.round((job.processed / job.total) * 100) : 0;
        if (fill) fill.style.width = `${pct}%`;
        if (text) {
            text.textContent = `Taranıyor: ${job.processed} / ${job.total} (Bulunan: ${job.found}, Bulunamayan: ${job.not_found}) — ${job.current_label || ''}`;
        }
        if (btnScan) btnScan.disabled = true;
        if (btnStop) btnStop.style.display = 'inline-flex';
    } else {
        if (btnScan) btnScan.disabled = false;
        if (btnStop) btnStop.style.display = 'none';
        if (job.total > 0 && job.processed > 0) {
            bar.classList.add('visible');
            if (fill) fill.style.width = '100%';
            if (text) {
                text.textContent = `Son tarama tamamlandı: ${job.processed}/${job.total} (Bulunan: ${job.found}, Bulunamayan: ${job.not_found}). Devam etmek için tekrar "Konum Tara"ya basabilirsiniz.`;
            }
        } else {
            bar.classList.remove('visible');
        }
    }
}

// ===== SPLIT RESIZER =====

function haritaBindResizer() {
    if (HARITA_STATE.resizerBound) return;
    const resizer = document.getElementById('haritaResizer');
    const topPane = document.getElementById('haritaTopPane');
    const split = document.getElementById('haritaSplit');
    if (!resizer || !topPane || !split) return;

    let dragging = false;

    resizer.addEventListener('mousedown', (e) => {
        dragging = true;
        document.body.style.cursor = 'row-resize';
        e.preventDefault();
    });

    window.addEventListener('mousemove', (e) => {
        if (!dragging) return;
        const rect = split.getBoundingClientRect();
        const offsetY = e.clientY - rect.top;
        const minH = 120;
        const maxH = rect.height - 200;
        const clamped = Math.max(minH, Math.min(maxH, offsetY));
        topPane.style.flex = `0 0 ${clamped}px`;
        if (HARITA_STATE.map) HARITA_STATE.map.invalidateSize();
    });

    window.addEventListener('mouseup', () => {
        if (!dragging) return;
        dragging = false;
        document.body.style.cursor = '';
        if (HARITA_STATE.map) HARITA_STATE.map.invalidateSize();
    });

    HARITA_STATE.resizerBound = true;
}

// ===== MANUAL GEOCODE FIX MODAL (Google Maps'ten Konum Düzelt) =====

let _haritaManualFixRow = null;

function haritaOpenManualFix(id) {
    const row = haritaFindCustomerById(id);
    if (!row) return;
    _haritaManualFixRow = row;

    const modal = document.getElementById('haritaManualModal');
    const titleEl = document.getElementById('haritaManualTitle');
    const addrEl = document.getElementById('haritaManualCurrentAddr');
    const inputEl = document.getElementById('haritaManualInput');
    const errEl = document.getElementById('haritaManualErr');

    const addr = haritaFormatAddress(row);
    if (titleEl) titleEl.textContent = `📍 Konum Düzelt — ${row.KundenNr ? row.KundenNr + ' - ' : ''}${row.Firma || ''}`;
    if (addrEl) addrEl.textContent = addr || 'Adres bilgisi boş';
    if (inputEl) inputEl.value = '';
    if (errEl) {
        errEl.textContent = '';
        errEl.classList.remove('visible');
    }
    if (modal) modal.classList.add('open');
    setTimeout(() => inputEl && inputEl.focus(), 60);
}

function haritaCloseManualFix() {
    const modal = document.getElementById('haritaManualModal');
    if (modal) modal.classList.remove('open');
    _haritaManualFixRow = null;
}

function haritaOpenManualInGoogleMaps() {
    if (!_haritaManualFixRow) return;
    const addr = haritaFormatAddress(_haritaManualFixRow);
    const q = encodeURIComponent(`${addr}, Deutschland`);
    window.open(`https://www.google.com/maps/search/?api=1&query=${q}`, '_blank', 'noopener,noreferrer');
}

async function haritaSaveManualFix() {
    if (!_haritaManualFixRow) return;
    const key = haritaNormalizeGeoKey(_haritaManualFixRow);
    const inputEl = document.getElementById('haritaManualInput');
    const errEl = document.getElementById('haritaManualErr');
    const saveBtn = document.getElementById('haritaManualSaveBtn');
    const rawVal = (inputEl?.value || '').trim();

    if (!rawVal) {
        if (errEl) {
            errEl.textContent = 'Lütfen Google Maps linki, koordinat (örn: 52.5105, 13.2834) veya düzeltilmiş adresi girin.';
            errEl.classList.add('visible');
        }
        return;
    }

    if (errEl) errEl.classList.remove('visible');
    if (saveBtn) {
        saveBtn.disabled = true;
        saveBtn.textContent = 'Kaydediliyor...';
    }

    try {
        const resp = await fetch('/api/geocode/manual', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ key, input: rawVal })
        });
        const data = await resp.json();
        if (!resp.ok || !data.success) {
            if (errEl) {
                errEl.textContent = data.error || 'Konum kaydedilemedi.';
                errEl.classList.add('visible');
            }
            return;
        }

        HARITA_STATE.geoCache[key] = data.entry;
        const fixedRow = _haritaManualFixRow;
        haritaCloseManualFix();
        haritaApplyFilters(false);
        haritaFocusStop(fixedRow, 15);
    } catch (err) {
        if (errEl) {
            errEl.textContent = 'Sunucuya bağlanılamadı.';
            errEl.classList.add('visible');
        }
    } finally {
        if (saveBtn) {
            saveBtn.disabled = false;
            saveBtn.textContent = '💾 Kaydet ve Haritada Göster';
        }
    }
}
