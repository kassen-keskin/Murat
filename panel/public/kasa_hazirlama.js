// Kasa Hazırlama Listesi JS Logic

let khModelsList = [];
let khCurrentModel = null; // { filename, marka_model, updated_at, items: [] }
let khAdminMode = false;
let khAdminOriginalFilename = '';
let khDragSrcEl = null;

async function initKasaHazirlamaTab() {
    await khLoadModelsList();
    if (khAdminMode) {
        khRenderAdminModelSelect();
    } else {
        khRenderMainView();
    }
}

function toggleKasaHazirlamaAdminPanel(forceState) {
    khAdminMode = typeof forceState === 'boolean' ? forceState : !khAdminMode;
    const adminPanel = document.getElementById('khAdminPanel');
    const mainView = document.getElementById('khMainView');
    const toggleBtn = document.getElementById('khAdminToggleBtn');

    if (khAdminMode) {
        if (adminPanel) adminPanel.style.display = 'flex';
        if (mainView) mainView.style.display = 'none';
        if (toggleBtn) toggleBtn.textContent = '📋 Liste & PDF Görünümü';
        khRenderAdminModelSelect();
        if (khCurrentModel) {
            khLoadModelIntoAdmin(khCurrentModel);
        } else {
            khStartNewModelInAdmin();
        }
    } else {
        if (adminPanel) adminPanel.style.display = 'none';
        if (mainView) mainView.style.display = 'block';
        if (toggleBtn) toggleBtn.textContent = '⚙️ Yönetim Paneli';
        khRenderMainView();
    }
}

async function khLoadModelsList(selectFilename = null) {
    try {
        const res = await fetch('/api/kasa-hazirlama');
        if (!res.ok) return;
        const data = await res.json();
        khModelsList = Array.isArray(data.models) ? data.models : [];

        const targetFile = selectFilename || (khCurrentModel ? khCurrentModel.filename : null);
        if (targetFile && khModelsList.some(m => m.filename === targetFile)) {
            await khFetchModelDetail(targetFile);
        } else if (khModelsList.length > 0) {
            await khFetchModelDetail(khModelsList[0].filename);
        } else {
            khCurrentModel = null;
        }
    } catch (err) {
        console.error('Kasa Hazırlama listesi yüklenemedi:', err);
    }
}

async function khFetchModelDetail(filename) {
    if (!filename) {
        khCurrentModel = null;
        return null;
    }
    try {
        const res = await fetch(`/api/kasa-hazirlama/${encodeURIComponent(filename)}`);
        if (!res.ok) return null;
        const data = await res.json();
        khCurrentModel = {
            filename: data.filename || filename,
            marka_model: data.marka_model || '',
            updated_at: data.updated_at || '',
            items: Array.isArray(data.items) ? data.items : []
        };
        return khCurrentModel;
    } catch (err) {
        console.error('Kasa Hazırlama detayı yüklenemedi:', err);
        return null;
    }
}

function khEscapeHtml(str) {
    return String(str || '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

// ===== MAIN VIEW (PREVIEW & PDF) =====
function khRenderMainView() {
    const select = document.getElementById('khModelSelect');
    const previewContainer = document.getElementById('khPreviewContainer');
    const pdfBtn = document.getElementById('khPdfBtn');
    const printBtn = document.getElementById('khPrintBtn');
    const editBtn = document.getElementById('khEditSelectedBtn');

    if (select) {
        select.innerHTML = '';
        if (khModelsList.length === 0) {
            const opt = document.createElement('option');
            opt.value = '';
            opt.textContent = '-- Henüz kayıtlı kasa modeli yok --';
            select.appendChild(opt);
        } else {
            khModelsList.forEach(m => {
                const opt = document.createElement('option');
                opt.value = m.filename;
                const datePart = m.updated_at ? ` — ${m.updated_at}` : '';
                opt.textContent = `${m.marka_model} (${m.item_count} madde${datePart})`;
                if (khCurrentModel && khCurrentModel.filename === m.filename) {
                    opt.selected = true;
                }
                select.appendChild(opt);
            });
        }
    }

    const hasModel = !!(khCurrentModel && khCurrentModel.marka_model);
    if (pdfBtn) pdfBtn.disabled = !hasModel;
    if (printBtn) printBtn.disabled = !hasModel;
    if (editBtn) editBtn.disabled = !hasModel;

    if (!previewContainer) return;

    if (!hasModel) {
        previewContainer.innerHTML = `
            <div class="kh-empty-state">
                <div>Henüz bir Kasa Marka Model hazırlama listesi tanımlanmamış.</div>
                <button class="btn-s teal" onclick="toggleKasaHazirlamaAdminPanel(true)">⚙️ Yönetim Panelinden Oluştur</button>
            </div>
        `;
        return;
    }

    previewContainer.innerHTML = khBuildSheetHtml(
        khCurrentModel.marka_model,
        khCurrentModel.updated_at,
        khCurrentModel.items,
        1,
        1,
        false
    );
}

async function khOnMainModelChange(filename) {
    if (!filename) return;
    await khFetchModelDetail(filename);
    khRenderMainView();
}

function khEditSelectedModel() {
    if (!khCurrentModel) return;
    toggleKasaHazirlamaAdminPanel(true);
}

function khBuildSheetHtml(markaModel, updatedAt, items, pageNum = 1, totalPages = 1, isPdfPage = false, startIndex = 0) {
    const safeTitle = khEscapeHtml(markaModel);
    const safeDate = khEscapeHtml(updatedAt || '-');
    const pageInfo = totalPages > 1 ? `Sayfa ${pageNum} / ${totalPages}` : '';

    let rowsHtml = '';
    if (!items || items.length === 0) {
        rowsHtml = `<div style="padding:20px; text-align:center; color:#777; font-size:11px;">Bu model için henüz madde eklenmemiş.</div>`;
    } else {
        items.forEach((text, idx) => {
            const globalNum = startIndex + idx + 1;
            const isOdd = (globalNum % 2) === 1;
            const rowClass = isOdd ? 'kh-row-odd' : 'kh-row-even';
            rowsHtml += `
                <div class="kh-a4-row ${rowClass}">
                    <div class="kh-a4-row-num">${globalNum}.</div>
                    <div class="kh-a4-row-text">${khEscapeHtml(text)}</div>
                    <div class="kh-a4-row-box-wrap"><span class="kh-a4-checkbox"></span></div>
                </div>
            `;
        });
    }

    const sheetStyle = isPdfPage
        ? 'width:210mm; min-height:297mm; height:297mm; box-shadow:none; border-radius:0; display:flex; flex-direction:column;'
        : 'display:flex; flex-direction:column;';

    return `
        <div class="kh-a4-sheet" style="${sheetStyle}">
            <div class="kh-a4-header">
                <div class="kh-a4-header-left">${pageInfo}</div>
                <div class="kh-a4-header-title">${safeTitle}</div>
                <div class="kh-a4-header-date">
                    <strong>Son Düzenleme</strong>
                    ${safeDate}
                </div>
            </div>
            <div class="kh-a4-rows">
                ${rowsHtml}
            </div>
        </div>
    `;
}

// ===== ADMIN PANEL =====
function khRenderAdminModelSelect() {
    const select = document.getElementById('khAdminModelSelect');
    if (!select) return;
    select.innerHTML = '<option value="">+ Yeni Kasa Marka Model Oluştur</option>';
    khModelsList.forEach(m => {
        const opt = document.createElement('option');
        opt.value = m.filename;
        opt.textContent = `${m.marka_model} (${m.item_count} madde)`;
        if (khAdminOriginalFilename && khAdminOriginalFilename === m.filename) {
            opt.selected = true;
        }
        select.appendChild(opt);
    });
}

async function khOnAdminModelSelectChange(filename) {
    if (!filename) {
        khStartNewModelInAdmin();
        return;
    }
    const detail = await khFetchModelDetail(filename);
    if (detail) {
        khLoadModelIntoAdmin(detail);
    }
}

function khStartNewModelInAdmin() {
    khAdminOriginalFilename = '';
    const select = document.getElementById('khAdminModelSelect');
    if (select) select.value = '';

    const modelInput = document.getElementById('khAdminModelInput');
    if (modelInput) {
        modelInput.value = '';
        setTimeout(() => modelInput.focus(), 30);
    }

    const delBtn = document.getElementById('khAdminDeleteModelBtn');
    if (delBtn) delBtn.style.display = 'none';

    const metaEl = document.getElementById('khAdminMetaInfo');
    if (metaEl) metaEl.innerHTML = '<span>Yeni kayıt — Kasa Marka Model yazdığınızda 1. satır otomatik oluşur.</span>';

    const container = document.getElementById('khAdminRowsContainer');
    if (container) container.innerHTML = '';
}

function khLoadModelIntoAdmin(model) {
    khAdminOriginalFilename = model.filename || '';
    const select = document.getElementById('khAdminModelSelect');
    if (select) select.value = khAdminOriginalFilename;

    const modelInput = document.getElementById('khAdminModelInput');
    if (modelInput) modelInput.value = model.marka_model || '';

    const delBtn = document.getElementById('khAdminDeleteModelBtn');
    if (delBtn) delBtn.style.display = khAdminOriginalFilename ? 'inline-flex' : 'none';

    const metaEl = document.getElementById('khAdminMetaInfo');
    if (metaEl) {
        metaEl.innerHTML = `
            <span>📁 Dosya: <strong>${khEscapeHtml(model.filename || '-')}</strong></span>
            <span>🕒 Son Düzenleme: <strong>${khEscapeHtml(model.updated_at || '-')}</strong></span>
        `;
    }

    const container = document.getElementById('khAdminRowsContainer');
    if (!container) return;
    container.innerHTML = '';

    if (model.items && model.items.length > 0) {
        model.items.forEach(item => {
            container.appendChild(khCreateAdminRowElement(item));
        });
    } else if ((model.marka_model || '').trim() !== '') {
        container.appendChild(khCreateAdminRowElement(''));
    }
    khRenumberAdminRows();
}

function khOnModelNameInput(val) {
    const container = document.getElementById('khAdminRowsContainer');
    if (!container) return;
    // Requirement: "1 kasa marka modeli yazildiktan sonra asagiya 1. satir olusacak"
    if (val.trim().length > 0 && container.querySelectorAll('.kh-admin-row-item').length === 0) {
        container.appendChild(khCreateAdminRowElement(''));
        khRenumberAdminRows();
    }
}

function khCreateAdminRowElement(text = '') {
    const row = document.createElement('div');
    row.className = 'kh-admin-row-item';
    row.draggable = true;

    row.addEventListener('dragstart', khHandleDragStart);
    row.addEventListener('dragover', khHandleDragOver);
    row.addEventListener('dragenter', khHandleDragEnter);
    row.addEventListener('dragleave', khHandleDragLeave);
    row.addEventListener('drop', khHandleDrop);
    row.addEventListener('dragend', khHandleDragEnd);

    const drag = document.createElement('span');
    drag.className = 'kh-admin-drag';
    drag.innerHTML = '☰';
    drag.title = 'Sürükleyerek sırayı değiştir';

    const num = document.createElement('span');
    num.className = 'kh-admin-row-num';
    num.textContent = '1.';

    const input = document.createElement('input');
    input.type = 'text';
    input.className = 'kh-admin-row-input';
    input.placeholder = 'Kasa kurulum / yazılım ayar maddesini yazınız...';
    input.value = text;
    input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            const newRow = khCreateAdminRowElement('');
            row.parentNode.insertBefore(newRow, row.nextSibling);
            khRenumberAdminRows();
            const newInput = newRow.querySelector('.kh-admin-row-input');
            if (newInput) newInput.focus();
        }
    });

    const tickPreview = document.createElement('span');
    tickPreview.className = 'kh-admin-tick-preview';
    tickPreview.title = 'PDF çıktısında sağdaki tik kutusu';

    const btns = document.createElement('div');
    btns.className = 'kh-admin-row-btns';

    const insertBtn = document.createElement('button');
    insertBtn.type = 'button';
    insertBtn.className = 'btn-s secondary';
    insertBtn.textContent = '+';
    insertBtn.title = 'Altına yeni satır ekle';
    insertBtn.onclick = () => {
        const newRow = khCreateAdminRowElement('');
        row.parentNode.insertBefore(newRow, row.nextSibling);
        khRenumberAdminRows();
        const newInput = newRow.querySelector('.kh-admin-row-input');
        if (newInput) newInput.focus();
    };

    const delBtn = document.createElement('button');
    delBtn.type = 'button';
    delBtn.className = 'btn-s btn-danger';
    delBtn.textContent = '🗑️';
    delBtn.title = 'Satırı sil';
    delBtn.onclick = () => {
        row.remove();
        khRenumberAdminRows();
    };

    btns.appendChild(insertBtn);
    btns.appendChild(delBtn);

    row.appendChild(drag);
    row.appendChild(num);
    row.appendChild(input);
    row.appendChild(tickPreview);
    row.appendChild(btns);

    return row;
}

function khAddAdminRow(focusNew = true) {
    const container = document.getElementById('khAdminRowsContainer');
    if (!container) return;
    const newRow = khCreateAdminRowElement('');
    container.appendChild(newRow);
    khRenumberAdminRows();
    if (focusNew) {
        const input = newRow.querySelector('.kh-admin-row-input');
        if (input) input.focus();
    }
}

function khRenumberAdminRows() {
    const rows = document.querySelectorAll('#khAdminRowsContainer .kh-admin-row-item');
    rows.forEach((row, idx) => {
        const numEl = row.querySelector('.kh-admin-row-num');
        if (numEl) numEl.textContent = `${idx + 1}.`;
        row.classList.toggle('kh-admin-row-even', (idx + 1) % 2 === 0);
    });
}

// Drag & Drop handlers for admin rows
function khHandleDragStart(e) {
    e.stopPropagation();
    khDragSrcEl = this;
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('text/plain', 'kh-row');
    this.classList.add('dragging');
}

function khHandleDragOver(e) {
    e.preventDefault();
    e.stopPropagation();
    e.dataTransfer.dropEffect = 'move';
    return false;
}

function khHandleDragEnter(e) {
    e.stopPropagation();
    if (this !== khDragSrcEl) this.classList.add('drag-over');
}

function khHandleDragLeave(e) {
    e.stopPropagation();
    this.classList.remove('drag-over');
}

function khHandleDrop(e) {
    e.stopPropagation();
    e.preventDefault();
    if (khDragSrcEl && khDragSrcEl !== this && khDragSrcEl.parentNode === this.parentNode) {
        const container = this.parentNode;
        const allItems = Array.from(container.querySelectorAll('.kh-admin-row-item'));
        const srcIdx = allItems.indexOf(khDragSrcEl);
        const targetIdx = allItems.indexOf(this);
        if (srcIdx < targetIdx) {
            container.insertBefore(khDragSrcEl, this.nextSibling);
        } else {
            container.insertBefore(khDragSrcEl, this);
        }
        khRenumberAdminRows();
    }
    this.classList.remove('drag-over');
    return false;
}

function khHandleDragEnd(e) {
    e.stopPropagation();
    this.classList.remove('dragging');
    document.querySelectorAll('#khAdminRowsContainer .drag-over').forEach(el => el.classList.remove('drag-over'));
    khDragSrcEl = null;
}

async function khSaveModel(alsoExportPdf = false) {
    const modelInput = document.getElementById('khAdminModelInput');
    const markaModel = (modelInput ? modelInput.value : '').trim();

    if (!markaModel) {
        alert('Lütfen Kasa Marka Model giriniz.');
        if (modelInput) modelInput.focus();
        return false;
    }

    const inputs = document.querySelectorAll('#khAdminRowsContainer .kh-admin-row-input');
    const items = [];
    inputs.forEach(inp => {
        const val = inp.value.trim();
        if (val !== '') items.push(val);
    });

    if (items.length === 0) {
        alert('Lütfen en az 1 madde satırı giriniz.');
        return false;
    }

    try {
        const res = await fetch('/api/kasa-hazirlama', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                marka_model: markaModel,
                items: items,
                original_filename: khAdminOriginalFilename
            })
        });

        const result = await res.json();
        if (!res.ok) {
            alert(result.error || 'Kaydetme sırasında hata oluştu.');
            return false;
        }

        khAdminOriginalFilename = result.filename;
        await khLoadModelsList(result.filename);
        khRenderAdminModelSelect();
        if (khCurrentModel) khLoadModelIntoAdmin(khCurrentModel);

        if (alsoExportPdf) {
            await khPdfOlustur();
        } else {
            alert(`"${markaModel}" listesi (${result.filename}) başarıyla kaydedildi!`);
            toggleKasaHazirlamaAdminPanel(false);
        }
        return true;
    } catch (err) {
        console.error('Kasa Hazırlama kaydetme hatası:', err);
        alert('Kaydetme başarısız oldu.');
        return false;
    }
}

async function khDeleteCurrentAdminModel() {
    if (!khAdminOriginalFilename) return;
    const name = document.getElementById('khAdminModelInput')?.value || khAdminOriginalFilename;
    if (!confirm(`"${name}" hazırlama listesini kalıcı olarak silmek istediğinize emin misiniz?`)) {
        return;
    }

    try {
        const res = await fetch(`/api/kasa-hazirlama/${encodeURIComponent(khAdminOriginalFilename)}`, {
            method: 'DELETE'
        });
        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            alert(err.error || 'Silme işlemi başarısız oldu.');
            return;
        }
        khAdminOriginalFilename = '';
        khCurrentModel = null;
        await khLoadModelsList();
        khRenderAdminModelSelect();
        khStartNewModelInAdmin();
        alert('Liste silindi.');
    } catch (err) {
        console.error('Silme hatası:', err);
        alert('Silme işlemi başarısız oldu.');
    }
}

// ===== PDF GENERATION (CRISP MULTI-PAGE A4 WITHOUT CUTTING ROWS) =====
async function khPdfOlustur() {
    if (!khCurrentModel || !khCurrentModel.marka_model) {
        alert('PDF oluşturmak için önce bir Kasa Marka Model seçiniz.');
        return;
    }

    const { jsPDF } = window.jspdf;
    const printArea = document.getElementById('printArea');
    if (!printArea) {
        alert('Yazdırma alanı bulunamadı.');
        return;
    }

    const pdfBtn = document.getElementById('khPdfBtn');
    const origBtnText = pdfBtn ? pdfBtn.textContent : '';
    if (pdfBtn) {
        pdfBtn.disabled = true;
        pdfBtn.textContent = '⏳ PDF Hazırlanıyor...';
    }

    try {
        // 1. Measure rows in an exact 210mm container so no row is ever cut across pages
        printArea.innerHTML = '';
        printArea.style.display = 'block';
        printArea.style.position = 'absolute';
        printArea.style.left = '-9999px';
        printArea.style.top = '0';
        printArea.style.width = '210mm';
        printArea.style.padding = '0';
        printArea.style.margin = '0';
        printArea.style.backgroundColor = '#ffffff';
        printArea.style.color = '#000000';

        printArea.innerHTML = khBuildSheetHtml(
            khCurrentModel.marka_model,
            khCurrentModel.updated_at,
            khCurrentModel.items,
            1,
            1,
            false
        );

        const measureSheet = printArea.querySelector('.kh-a4-sheet');
        const measureHeader = measureSheet.querySelector('.kh-a4-header');
        const measureRows = Array.from(measureSheet.querySelectorAll('.kh-a4-row'));

        // Exact pixel height of 297mm based on measured 210mm width
        const sheetWidthPx = measureSheet.offsetWidth || 794;
        const a4HeightPx = sheetWidthPx * (297 / 210);
        const computedStyle = window.getComputedStyle(measureSheet);
        const padTop = parseFloat(computedStyle.paddingTop) || 38;
        const padBottom = parseFloat(computedStyle.paddingBottom) || 38;
        const headerH = (measureHeader ? measureHeader.offsetHeight : 40) + 12;
        const maxRowsHeightPerPage = a4HeightPx - padTop - padBottom - headerH - 6;

        // Partition items cleanly into pages
        const pages = [];
        let currentPageItems = [];
        let currentPageStartIdx = 0;
        let currentHeight = 0;

        khCurrentModel.items.forEach((item, idx) => {
            const rowH = measureRows[idx] ? measureRows[idx].offsetHeight : 24;
            if (currentPageItems.length > 0 && currentHeight + rowH > maxRowsHeightPerPage) {
                pages.push({ startIndex: currentPageStartIdx, items: currentPageItems });
                currentPageItems = [item];
                currentPageStartIdx = idx;
                currentHeight = rowH;
            } else {
                currentPageItems.push(item);
                currentHeight += rowH;
            }
        });

        if (currentPageItems.length > 0 || pages.length === 0) {
            pages.push({ startIndex: currentPageStartIdx, items: currentPageItems });
        }

        // 2. Render each A4 page cleanly and add to single jsPDF
        const pdf = new jsPDF({
            orientation: 'portrait',
            unit: 'mm',
            format: 'a4'
        });

        const totalPages = pages.length;
        for (let p = 0; p < totalPages; p++) {
            if (p > 0) pdf.addPage();

            printArea.innerHTML = khBuildSheetHtml(
                khCurrentModel.marka_model,
                khCurrentModel.updated_at,
                pages[p].items,
                p + 1,
                totalPages,
                true,
                pages[p].startIndex
            );

            const pageEl = printArea.querySelector('.kh-a4-sheet');
            const canvas = await html2canvas(pageEl, {
                scale: 2.5,
                useCORS: true,
                backgroundColor: '#ffffff'
            });

            pdf.addImage(canvas.toDataURL('image/jpeg', 0.96), 'JPEG', 0, 0, 210, 297);
        }

        const safeName = khCurrentModel.marka_model
            .replace(/[çÇ]/g, 'c').replace(/[ğĞ]/g, 'g').replace(/[ıİ]/g, 'i')
            .replace(/[öÖ]/g, 'o').replace(/[şŞ]/g, 's').replace(/[üÜ]/g, 'u')
            .replace(/[^a-zA-Z0-9._-]+/g, '_')
            .replace(/^_+|_+$/g, '') || 'kasa_hazirlama';

        pdf.save(`${safeName}.pdf`);
    } catch (err) {
        console.error('PDF oluşturma hatası:', err);
        alert('PDF oluşturulurken bir hata meydana geldi.');
    } finally {
        printArea.innerHTML = '';
        printArea.style.display = 'none';
        if (pdfBtn) {
            pdfBtn.disabled = false;
            pdfBtn.textContent = origBtnText || '📄 PDF Oluştur / İndir';
        }
    }
}

// Direct Print Option
function khYazdir() {
    if (!khCurrentModel || !khCurrentModel.marka_model) {
        alert('Yazdırmak için önce bir Kasa Marka Model seçiniz.');
        return;
    }

    const sheetHtml = khBuildSheetHtml(
        khCurrentModel.marka_model,
        khCurrentModel.updated_at,
        khCurrentModel.items,
        1,
        1,
        false
    );

    const win = window.open('', '_blank', 'width=900,height=1000');
    if (!win) {
        alert('Yazdırma penceresi açılamadı. Lütfen tarayıcı açılır pencere engelleyicisini kontrol edin.');
        return;
    }

    win.document.write(`<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="UTF-8">
<title>${khEscapeHtml(khCurrentModel.marka_model)}</title>
<style>
@page { size: A4 portrait; margin: 10mm 12mm; }
body { margin: 0; padding: 0; background: #fff; color: #000; font-family: Arial, Helvetica, sans-serif; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
.kh-a4-sheet { width: 100%; padding: 0; box-shadow: none; min-height: auto; }
.kh-a4-header { display: grid; grid-template-columns: 155px 1fr 155px; align-items: center; gap: 8px; padding-bottom: 6px; margin-bottom: 8px; border-bottom: 1.5px solid #000; }
.kh-a4-header-left { font-size: 8.5px; color: #666; }
.kh-a4-header-title { text-align: center; font-size: 15px; font-weight: 700; color: #000; }
.kh-a4-header-date { text-align: right; font-size: 8.5px; color: #333; line-height: 1.3; white-space: nowrap; }
.kh-a4-header-date strong { display: block; font-size: 7.5px; text-transform: uppercase; color: #555; }
.kh-a4-rows { display: flex; flex-direction: column; width: 100%; }
.kh-a4-row { display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; padding: 4px 6px; font-size: 11px; line-height: 1.35; border-bottom: 0.5px solid #e2e2e2; page-break-inside: avoid; break-inside: avoid; }
.kh-a4-row.kh-row-odd { color: #000000; font-weight: 600; background-color: #ffffff; }
.kh-a4-row.kh-row-even { color: #6e6e6e; font-weight: 400; background-color: #f6f6f6; }
.kh-a4-row-num { flex: 0 0 24px; text-align: right; font-variant-numeric: tabular-nums; padding-right: 4px; }
.kh-a4-row-text { flex: 1; min-width: 0; word-wrap: break-word; overflow-wrap: break-word; }
.kh-a4-row-box-wrap { flex: 0 0 18px; display: flex; justify-content: flex-end; align-items: flex-start; padding-top: 1.5px; }
.kh-a4-checkbox { display: inline-block; width: 11px; height: 11px; border: 1.3px solid #000000; border-radius: 1px; background-color: #ffffff; box-sizing: border-box; }
.kh-a4-row.kh-row-even .kh-a4-checkbox { border-color: #6e6e6e; }
</style>
</head>
<body>${sheetHtml}</body>
</html>`);
    win.document.close();
    win.focus();
    setTimeout(() => {
        win.print();
    }, 250);
}
