/* Nasiya savdo paneli — tariflar, shartnomalar, grafik va to'lovlar. */
(function () {
  var T = window.Trade;
  var W = !!window.NS_CAN_WRITE;
  var api = function (path, opts) { return Trade.api('/trade/api/nasiya' + path, opts); };
  var esc = Trade.esc, money = Trade.money, dt = Trade.dt;
  var state = { tariffs: [], options: null, contracts: { page: 1, status: '', q: '' },
    tagProducts: { page: 1, q: '', rows: [], total: 0 },
    tagDlg: { productId: null, product: null, page: 1, q: '', doc: '', rows: [], total: 0, pages: 1 } };

  function $(id) { return document.getElementById(id); }
  function todayIso() {
    var d = new Date(), p = function (x) { return String(x).padStart(2, '0'); };
    return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
  }
  function closeDlg(el) { try { el.close(); } catch (e) {} }
  document.querySelectorAll('dialog .tr-ns-x, dialog [data-close]').forEach(function (b) {
    b.addEventListener('click', function () { closeDlg(b.closest('dialog')); });
  });
  function openDlg(el) { try { el.showModal(); } catch (e) { el.setAttribute('open', ''); } }
  function showErr(el, msg) { if (el) el.textContent = msg || ''; }

  // ------------------------------------------------------------ KPI / tariflar
  function paintStats(s) {
    if (!s) return;
    $('nsKpiActive').textContent = s.active_count;
    $('nsKpiPortfolio').textContent = money(s.portfolio_financed) + ' so‘m';
    $('nsKpiOutstanding').textContent = money(s.outstanding) + ' so‘m';
    $('nsKpiOverdue').textContent = money(s.overdue_amount) + ' so‘m · ' + s.overdue_count + ' ta';
  }
  async function loadStats() {
    try { paintStats(await api('/summary')); } catch (e) {}
  }
  async function loadTariffs() {
    try {
      var data = await api('/tariffs');
      state.tariffs = data.tariffs || [];
      paintTariffs();
      paintTariffSelect();
    } catch (e) { $('nsTariffsBody').innerHTML = '<tr><td colspan="6" class="mut">' + esc(e.message) + '</td></tr>'; }
  }
  function paintTariffs() {
    var body = $('nsTariffsBody');
    if (!state.tariffs.length) { body.innerHTML = '<tr><td colspan="6" class="mut">Tarif yo‘q — «Yangi tarif» qo‘shing.</td></tr>'; return; }
    body.innerHTML = state.tariffs.map(function (t) {
      return '<tr>' +
        '<td><b>' + esc(t.name) + '</b></td>' +
        '<td class="mut">' + esc(t.external_id || '—') + '</td>' +
        '<td class="num"><b>' + esc(String(t.percent)) + '%</b></td>' +
        '<td class="num">' + esc(String(t.months)) + ' oy</td>' +
        '<td>' + (t.is_active ? '<span class="tr-badge ok">Faol</span>' : '<span class="tr-badge bad">Nofaol</span>') + '</td>' +
        '<td class="num">' + (W ? '<button class="tr-btn sm" data-edit-tariff="' + t.id + '">Tahrirlash</button> <button class="tr-btn sm ghost" data-del-tariff="' + t.id + '">O‘chirish</button>' : '') + '</td>' +
      '</tr>';
    }).join('');
    body.querySelectorAll('[data-edit-tariff]').forEach(function (b) {
      b.addEventListener('click', function () {
        var t = state.tariffs.find(function (x) { return x.id === Number(b.dataset.editTariff); });
        if (t) openTariff(t);
      });
    });
    body.querySelectorAll('[data-del-tariff]').forEach(function (b) {
      b.addEventListener('click', async function () {
        if (!confirm('Tarifni o‘chirilsinmi? (mavjud shartnomalarga ta’sir qilmaydi)')) return;
        try { await api('/tariffs/' + b.dataset.delTariff, { method: 'DELETE' }); await loadTariffs(); }
        catch (e) { alert(e.message); }
      });
    });
  }
  function paintTariffSelect() {
    var sel = $('nsTariffSel');
    sel.innerHTML = '<option value="">— tarifsiz —</option>' + state.tariffs.filter(function (t) { return t.is_active; })
      .map(function (t) { return '<option value="' + t.id + '" data-percent="' + t.percent + '" data-months="' + t.months + '">' +
        esc(t.name) + ' — ' + t.percent + '% / ' + t.months + ' oy</option>'; }).join('');
  }
  function openTariff(t) {
    $('nsTariffTitle').textContent = t ? 'Tarifni tahrirlash' : 'Yangi tarif';
    $('nsTariffId').value = t ? t.id : '';
    $('nsTariffName').value = t ? t.name : '';
    $('nsTariffPercent').value = t ? t.percent : '';
    $('nsTariffMonths').value = t ? t.months : '';
    $('nsTariffExt').value = t ? (t.external_id || '') : '';
    $('nsTariffActive').checked = t ? !!t.is_active : true;
    showErr($('nsTariffErr'), '');
    openDlg($('nsTariffDlg'));
  }
  $('nsTariffNew') && $('nsTariffNew').addEventListener('click', function () { openTariff(null); });
  $('nsTariffForm').addEventListener('submit', async function (ev) {
    ev.preventDefault();
    var id = $('nsTariffId').value;
    var body = {
      name: $('nsTariffName').value.trim(),
      percent: Number($('nsTariffPercent').value),
      months: Number($('nsTariffMonths').value),
      external_id: $('nsTariffExt').value.trim() || null,
      is_active: $('nsTariffActive').checked,
    };
    try {
      await api('/tariffs' + (id ? '/' + id : ''), { method: id ? 'PUT' : 'POST', body: body });
      closeDlg($('nsTariffDlg'));
      await loadTariffs();
    } catch (e) { showErr($('nsTariffErr'), e.message); }
  });

  // ------------------------------------------------------------ shartnomalar ro'yxati
  async function loadContracts() {
    try {
      var q = state.contracts;
      var path = '/contracts?page=' + q.page + '&status=' + encodeURIComponent(q.status) + '&q=' + encodeURIComponent(q.q);
      var data = await api(path);
      paintContracts(data);
    } catch (e) { $('nsContractsBody').innerHTML = '<tr><td colspan="9" class="mut">' + esc(e.message) + '</td></tr>'; }
  }
  function statusBadge(c) {
    if (c.status === 'ACTIVE') return '<span class="tr-badge ok">Faol</span>';
    if (c.status === 'CLOSED') return '<span class="tr-badge info">Yopilgan</span>';
    return '<span class="tr-badge bad">Bekor</span>';
  }
  function paintContracts(data) {
    var body = $('nsContractsBody');
    if (!data.rows || !data.rows.length) {
      body.innerHTML = '<tr><td colspan="9" class="mut">Shartnoma yo‘q — «Nasiya sotish» bilan boshlang.</td></tr>';
    } else {
      body.innerHTML = data.rows.map(function (c) {
        return '<tr>' +
          '<td><a class="nm" href="#" data-open-contract="' + c.id + '">' + esc(c.external_id || ('#' + c.id)) + '</a>' +
            '<div class="tr-ns-mini">' + (c.source === '1C' ? '1C' : 'Mahalliy') + '</div></td>' +
          '<td><b>' + esc(c.customer_name || ('#' + c.customer_id)) + '</b></td>' +
          '<td class="mut">' + esc(c.tariff_name || '—') + '<div class="tr-ns-mini">' + esc(String(c.percent)) + '% · ' + esc(String(c.months)) + ' oy</div></td>' +
          '<td class="num">' + money(c.total_amount) + '</td>' +
          '<td class="num"><b>' + money(c.remaining_amount || 0) + '</b></td>' +
          '<td class="num">' + money(c.monthly_amount) + '</td>' +
          '<td class="mut">' + esc(c.first_payment_date || '—') + '<div class="tr-ns-mini">→ ' + esc(c.end_date || '—') + '</div></td>' +
          '<td>' + statusBadge(c) + '</td>' +
          '<td class="num"><button class="tr-btn sm" data-open-contract="' + c.id + '">Ko‘rish</button></td>' +
        '</tr>';
      }).join('');
      body.querySelectorAll('[data-open-contract]').forEach(function (b) {
        b.addEventListener('click', function (ev) { ev.preventDefault(); openContract(Number(b.dataset.openContract)); });
      });
    }
    var pager = $('nsPager');
    pager.innerHTML = '<span class="mut">' + data.page + ' / ' + data.pages + ' · jami ' + data.count + ' ta</span><span class="sp"></span>' +
      (data.page > 1 ? '<a href="#" data-page="' + (data.page - 1) + '">‹</a>' : '') +
      (data.page < data.pages ? '<a href="#" data-page="' + (data.page + 1) + '">›</a>' : '');
    pager.querySelectorAll('[data-page]').forEach(function (a) {
      a.addEventListener('click', function (ev) { ev.preventDefault(); state.contracts.page = Number(a.dataset.page); loadContracts(); });
    });
  }
  document.querySelectorAll('#nsStatusSeg a').forEach(function (a) {
    a.addEventListener('click', function (ev) {
      ev.preventDefault();
      document.querySelectorAll('#nsStatusSeg a').forEach(function (x) { x.classList.remove('on'); });
      a.classList.add('on'); state.contracts.status = a.dataset.status || ''; state.contracts.page = 1; loadContracts();
    });
  });
  var searchTimer = null;
  $('nsSearch').addEventListener('input', function () {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(function () { state.contracts.q = $('nsSearch').value.trim(); state.contracts.page = 1; loadContracts(); }, 300);
  });

  // ------------------------------------------------------------ shartnoma detali + to'lov
  async function openContract(id) {
    showErr($('nsDetailBody'), '');
    $('nsDetailBody').innerHTML = '<div class="mut">Yuklanmoqda…</div>';
    $('nsPayBox').innerHTML = '';
    $('nsDetailTitle').textContent = 'Shartnoma #' + id;
    openDlg($('nsDetailDlg'));
    try {
      var d = await api('/contracts/' + id);
      paintDetail(d);
    } catch (e) { $('nsDetailBody').innerHTML = '<div class="tr-ns-err">' + esc(e.message) + '</div>'; }
  }
  function paintDetail(d) {
    var c = d.contract;
    $('nsDetailTitle').textContent = 'Shartnoma ' + (c.external_id || ('#' + c.id));
    var rows = (d.schedule || []).map(function (r) {
      var cls = r.status === 'PAID' ? 'ok' : (r.overdue ? 'bad' : (r.status === 'PARTIAL' ? 'warn' : 'info'));
      var label = r.status === 'PAID' ? 'To‘langan' : (r.overdue ? 'Muddati o‘tgan' : (r.status === 'PARTIAL' ? 'Qismiy' : 'Kutilmoqda'));
      return '<tr><td>' + r.seq + '</td><td>' + esc(r.due_date) + '</td><td class="num">' + money(r.amount) + '</td>' +
        '<td class="num">' + money(r.paid_amount) + '</td><td class="num"><b>' + money(r.remaining_amount) + '</b></td>' +
        '<td><span class="tr-badge ' + cls + '">' + label + '</span></td></tr>';
    }).join('');
    var pays = (d.payments || []).map(function (p) {
      return '<tr><td>' + esc(dt(p.created_at, true)) + '</td><td>' + esc(p.payment_type || '—') + '</td>' +
        '<td class="num">' + money(p.amount) + '</td><td class="mut">' + esc(p.note || '—') + '</td></tr>';
    }).join('');
    var items = (d.sale && d.sale.items || []).map(function (i) {
      return '<tr><td>' + esc(i.product_name || ('#' + i.product_id)) + '</td><td class="num">' + esc(String(i.quantity)) + '</td>' +
        '<td class="num">' + money(i.price) + '</td><td class="num">' + money(i.amount) + '</td></tr>';
    }).join('');
    $('nsDetailBody').innerHTML =
      '<div class="tr-ns-info">' +
        '<div><small>Mijoz</small><b>' + esc(d.customer.name) + '</b></div>' +
        '<div><small>Tarif</small><b>' + esc(c.tariff_name || '—') + ' · ' + esc(String(c.percent)) + '% / ' + esc(String(c.months)) + ' oy</b></div>' +
        '<div><small>Jami</small><b>' + money(c.total_amount) + ' so‘m</b></div>' +
        '<div><small>Boshlang‘ich to‘lov</small><b>' + money(c.paid_amount) + ' so‘m</b></div>' +
        '<div><small>Nasiya summasi</small><b>' + money(c.financed_amount) + ' so‘m</b></div>' +
        '<div><small>Qolgan</small><b>' + money(c.remaining_amount) + ' so‘m</b></div>' +
        '<div><small>Oylik</small><b>' + money(c.monthly_amount) + ' so‘m</b></div>' +
        '<div><small>Muddat</small><b>' + esc(c.first_payment_date || '—') + ' → ' + esc(c.end_date || '—') + '</b></div>' +
      '</div>' +
      (c.comment ? '<div class="tr-ns-note">Izoh: ' + esc(c.comment) + '</div>' : '') +
      (items ? '<div class="tr-ns-sub">Sotuv qatorlari</div><div class="tr-table-wrap"><table class="tr-table"><thead><tr><th>Tovar</th><th class="num">Miqdor</th><th class="num">Narx</th><th class="num">Summa</th></tr></thead><tbody>' + items + '</tbody></table></div>' : '') +
      '<div class="tr-ns-sub">To‘lov grafigi</div>' +
      '<div class="tr-table-wrap"><table class="tr-table"><thead><tr><th>#</th><th>Sana</th><th class="num">Summa</th><th class="num">To‘langan</th><th class="num">Qoldiq</th><th>Holat</th></tr></thead><tbody>' + rows + '</tbody></table></div>' +
      '<div class="tr-ns-sub">Qabul qilingan to‘lovlar</div>' +
      (pays ? '<div class="tr-table-wrap"><table class="tr-table"><thead><tr><th>Vaqt</th><th>Turi</th><th class="num">Summa</th><th>Izoh</th></tr></thead><tbody>' + pays + '</tbody></table></div>' : '<div class="mut tr-ns-mini">Hali to‘lov yo‘q.</div>');

    if (W && c.status === 'ACTIVE' && (c.remaining_amount || 0) > 0) {
      var opts = (state.options && state.options.cashboxes || []).map(function (x) {
        return '<option value="' + x.id + '">' + esc(x.name) + (x.type ? ' (' + esc(x.type) + ')' : '') + '</option>';
      }).join('');
      $('nsPayBox').innerHTML =
        '<div class="tr-ns-sub">To‘lov qabul qilish</div>' +
        '<form id="nsPayForm" class="tr-ns-grid">' +
          '<label class="tr-ns-field"><span>Summa *</span><input class="tr-ns-input" id="nsPayAmount" type="number" step="0.01" min="0.01" value="' + (c.remaining_amount || '') + '" required></label>' +
          '<label class="tr-ns-field"><span>To‘lov turi</span><select class="tr-ns-input" id="nsPayType"><option value="CASH">Naqd</option><option value="CARD">Karta</option><option value="TRANSFER">O‘tkazma</option><option value="OTHER">Boshqa</option></select></label>' +
          '<label class="tr-ns-field"><span>Kassa</span><select class="tr-ns-input" id="nsPayCashbox"><option value="">—</option>' + opts + '</select></label>' +
          '<label class="tr-ns-field tr-ns-wide"><span>Izoh</span><input class="tr-ns-input" id="nsPayNote" maxlength="500"></label>' +
          '<div class="tr-ns-wide"><button class="tr-btn pri" type="submit">To‘lovni qabul qilish</button></div>' +
        '</form><div class="tr-ns-err" id="nsPayErr"></div>';
      $('nsPayForm').addEventListener('submit', async function (ev) {
        ev.preventDefault();
        var body = {
          amount: Number($('nsPayAmount').value),
          payment_type: $('nsPayType').value,
          cashbox_id: $('nsPayCashbox').value ? Number($('nsPayCashbox').value) : null,
          note: $('nsPayNote').value.trim() || null,
        };
        try {
          var res = await api('/contracts/' + c.id + '/pay', { method: 'POST', body: body });
          paintDetail(res);
          loadContracts(); loadStats();
        } catch (e) { showErr($('nsPayErr'), e.message); }
      });
    }
  }

  // ------------------------------------------------------------ yangi nasiya sotish
  async function loadOptions(force) {
    if (state.options && !force) return state.options;
    state.options = await api('/options');
    var branch = $('nsBranch'), wh = $('nsWarehouse'), cb = $('nsCashbox'), cust = $('nsCustomer');
    branch.innerHTML = '<option value="">—</option>' + (state.options.branches || []).map(function (b) {
      return '<option value="' + b.id + '">' + esc(b.name) + '</option>'; }).join('');
    wh.innerHTML = '<option value="">—</option>' + (state.options.warehouses || []).map(function (x) {
      return '<option value="' + x.id + '" data-branch="' + (x.branch_id || '') + '">' + esc(x.name) + (x.is_main ? ' ★' : '') + '</option>'; }).join('');
    cb.innerHTML = '<option value="">—</option>' + (state.options.cashboxes || []).map(function (x) {
      return '<option value="' + x.id + '">' + esc(x.name) + (x.type ? ' (' + esc(x.type) + ')' : '') + '</option>'; }).join('');
    cust.innerHTML = '<option value="">— mijoz tanlang —</option>' + (state.options.customers || []).map(function (c) {
      return '<option value="' + c.id + '">' + esc(c.name) + (c.phone_number ? ' · ' + esc(c.phone_number) : '') +
        (c.balance ? ' · balans ' + money(c.balance) : '') + '</option>'; }).join('');
    syncAllItemTagButtons();
    return state.options;
  }
  function productOptions(selected) {
    return '<option value="">— tovar —</option>' + (state.options.products || []).map(function (p) {
      return '<option value="' + p.id + '" data-price="' + (p.price == null ? '' : p.price) + '"' + (Number(selected) === p.id ? ' selected' : '') + '>' +
        esc(p.name) + (p.price != null ? ' · ' + money(p.price) + ' so‘m' : '') + '</option>';
    }).join('');
  }
  function findOptionProduct(pid) {
    return ((state.options && state.options.products) || []).find(function (p) { return p.id === Number(pid); }) || null;
  }
  function syncItemTagButton(box) {
    if (!box) return;
    var pick = box.querySelector('.ns-pick');
    var btn = box.querySelector('.tr-ns-tag-open');
    var hint = box.querySelector('.ns-tag-hint');
    if (!pick || !btn) return;
    var pid = Number(pick.value || 0);
    var countEl = btn.querySelector('.n');
    if (!pid) {
      btn.disabled = true; btn.classList.remove('has'); btn.dataset.productId = '';
      if (countEl) countEl.textContent = '0';
      if (hint) hint.textContent = 'Tovarni tanlang — tamg‘alarni boshqarish';
      return;
    }
    var p = findOptionProduct(pid);
    var n = p ? Number(p.tag_count || 0) : 0;
    var docs = p ? Number(p.doc_count || 0) : 0;
    btn.disabled = false;
    btn.dataset.productId = String(pid);
    btn.classList.toggle('has', n > 0);
    if (countEl) countEl.textContent = String(n);
    if (hint) hint.textContent = n ? (docs ? ('doc_id: ' + docs + ' ta') : 'Tamg‘alar mavjud') : 'Tamg‘a yo‘q — bosing';
  }
  function syncAllItemTagButtons() {
    document.querySelectorAll('#nsItems .tr-ns-item').forEach(syncItemTagButton);
  }
  function setOptionCounts(pid, counts) {
    var p = findOptionProduct(pid);
    if (p && counts) {
      p.tag_count = Number(counts.all || 0);
      p.doc_count = Number(counts.with_doc || 0);
    }
    syncAllItemTagButtons();
  }
  function addItemRow() {
    var wrap = $('nsItems');
    var box = document.createElement('div');
    box.className = 'tr-ns-item';
    var row = document.createElement('div');
    row.className = 'tr-ns-row';
    row.innerHTML =
      '<select class="tr-ns-input ns-pick">' + productOptions() + '</select>' +
      '<input class="tr-ns-input ns-base" type="number" step="0.01" min="0.01" placeholder="Asosiy narx">' +
      '<input class="tr-ns-input ns-qty" type="number" step="0.001" min="0.001" placeholder="Miqdor" value="1">' +
      '<button class="tr-btn sm ghost ns-rm" type="button">✕</button>';
    row.querySelector('.ns-pick').addEventListener('change', function (e) {
      var opt = e.target.selectedOptions[0];
      var price = opt && opt.dataset.price;
      if (price) row.querySelector('.ns-base').value = price;
      syncItemTagButton(box);
    });
    row.querySelector('.ns-rm').addEventListener('click', function () { box.remove(); });
    var bar = document.createElement('div');
    bar.className = 'tr-ns-tagbar';
    bar.innerHTML = '<button class="tr-ns-tag-open" type="button" disabled><span class="dot"></span>Tamg‘alar <span class="n">0</span></button>' +
      '<span class="tr-ns-mini ns-tag-hint">Tovarni tanlang — tamg‘alarni boshqarish</span>';
    box.appendChild(row);
    box.appendChild(bar);
    wrap.appendChild(box);
    syncItemTagButton(box);
  }
  function addPayRow() {
    var wrap = $('nsPays');
    var row = document.createElement('div');
    row.className = 'tr-ns-row tr-ns-row-pay';
    row.innerHTML =
      '<select class="tr-ns-input ns-ptype"><option value="CASH">Naqd</option><option value="CARD">Karta</option><option value="TRANSFER">O‘tkazma</option><option value="OTHER">Boshqa</option></select>' +
      '<input class="tr-ns-input ns-pamount" type="number" step="0.01" min="0.01" placeholder="Summa">' +
      '<button class="tr-btn sm ghost ns-rm" type="button">✕</button>';
    row.querySelector('.ns-rm').addEventListener('click', function () { row.remove(); });
    wrap.appendChild(row);
  }
  function collectCreate() {
    var items = [];
    document.querySelectorAll('#nsItems .tr-ns-row').forEach(function (row) {
      var pid = row.querySelector('.ns-pick').value;
      if (!pid) return;
      var item = { product_id: Number(pid), quantity: Number(row.querySelector('.ns-qty').value || 0) };
      var base = row.querySelector('.ns-base').value;
      if (base) item.price = Number(base);
      items.push(item);
    });
    var payments = [];
    document.querySelectorAll('#nsPays .tr-ns-row').forEach(function (row) {
      var amt = Number(row.querySelector('.ns-pamount').value || 0);
      if (amt > 0) payments.push({ payment_type: row.querySelector('.ns-ptype').value, amount: amt });
    });
    var body = {
      customer_id: Number($('nsCustomer').value || 0),
      tariff_id: $('nsTariffSel').value ? Number($('nsTariffSel').value) : null,
      percent: $('nsPercent').value === '' ? null : Number($('nsPercent').value),
      months: $('nsMonths').value === '' ? null : Number($('nsMonths').value),
      first_payment_date: $('nsFirstDate').value,
      branch_id: $('nsBranch').value ? Number($('nsBranch').value) : null,
      warehouse_id: $('nsWarehouse').value ? Number($('nsWarehouse').value) : null,
      cashbox_id: $('nsCashbox').value ? Number($('nsCashbox').value) : null,
      comment: $('nsComment').value.trim() || null,
      items: items,
      payments: payments,
    };
    return body;
  }
  function paintPreview(d) {
    var rows = (d.schedule || []).map(function (r) {
      return '<tr><td>' + r.seq + '</td><td>' + esc(r.due_date) + '</td><td class="num">' + money(r.amount) + '</td></tr>';
    }).join('');
    $('nsPreview').innerHTML =
      '<div class="tr-ns-info">' +
        '<div><small>Foiz</small><b>' + esc(String(d.percent)) + '%</b></div>' +
        '<div><small>Jami</small><b>' + money(d.total_amount) + ' so‘m</b></div>' +
        '<div><small>Boshlang‘ich to‘lov</small><b>' + money(d.paid_amount) + ' so‘m</b></div>' +
        '<div><small>Nasiya</small><b>' + money(d.financed_amount) + ' so‘m</b></div>' +
        '<div><small>Oylik</small><b>' + money(d.monthly_amount) + ' so‘m</b></div>' +
        '<div><small>Muddat</small><b>' + esc(d.end_date || '—') + '</b></div>' +
      '</div>' +
      (rows ? '<div class="tr-table-wrap"><table class="tr-table"><thead><tr><th>#</th><th>Sana</th><th class="num">Summa</th></tr></thead><tbody>' + rows + '</tbody></table></div>' : '');
  }
  async function preview() {
    showErr($('nsCreateErr'), '');
    var body = collectCreate();
    if (!body.items.length || !body.customer_id || !body.first_payment_date) {
      showErr($('nsCreateErr'), 'Mijoz, tovar va birinchi to‘lov sanasini kiriting.');
      return;
    }
    try {
      var d = await api('/preview', { method: 'POST', body: body });
      paintPreview(d);
    } catch (e) { showErr($('nsCreateErr'), e.message); }
  }
  $('nsNew') && $('nsNew').addEventListener('click', async function () {
    try {
      await loadOptions();
      $('nsFirstDate').value = todayIso();
      $('nsCustomer').value = ''; $('nsTariffSel').value = ''; $('nsPercent').value = ''; $('nsMonths').value = '';
      $('nsComment').value = ''; $('nsPreview').innerHTML = '';
      $('nsItems').innerHTML = ''; $('nsPays').innerHTML = '';
      addItemRow(); addPayRow();
      showErr($('nsCreateErr'), '');
      openDlg($('nsCreateDlg'));
    } catch (e) { alert(e.message); }
  });
  $('nsAddItem').addEventListener('click', addItemRow);
  $('nsAddPay').addEventListener('click', addPayRow);
  $('nsCalcBtn').addEventListener('click', preview);
  $('nsTariffSel').addEventListener('change', function () {
    var opt = this.selectedOptions[0];
    if (!opt || !opt.value) { $('nsPercent').placeholder = ''; $('nsMonths').placeholder = ''; return; }
    $('nsPercent').placeholder = opt.dataset.percent || '';
    $('nsMonths').placeholder = opt.dataset.months || '';
  });
  $('nsCreateForm').addEventListener('submit', async function (ev) {
    ev.preventDefault();
    showErr($('nsCreateErr'), '');
    var body = collectCreate();
    try {
      var res = await api('/contracts', { method: 'POST', body: body });
      closeDlg($('nsCreateDlg'));
      await Promise.all([loadContracts(), loadStats()]);
      if (res.contract && res.contract.id) openContract(res.contract.id);
    } catch (e) { showErr($('nsCreateErr'), e.message); }
  });

  // ------------------------------------------------------------ tovar tamg'alari
  function fmtTagMsg(text, bad) {
    var el = $('nsTagMsg');
    if (!el) return;
    el.textContent = text || '';
    el.className = 'tr-ns-msg' + (text ? (bad ? ' bad' : ' ok') : '');
  }
  function copyText(text, okMsg) {
    if (!text) return;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () { fmtTagMsg(okMsg || 'Nusxalandi'); },
        function () { fmtTagMsg('Nusxalab bo‘lmadi', true); });
    } else {
      fmtTagMsg(okMsg || text);
    }
  }
  var tagCopyIcon = '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/></svg>';

  async function loadTagProducts(page) {
    var q = state.tagProducts;
    if (page) q.page = page;
    try {
      var d = await api('/tags/products?page=' + q.page + '&per=20&q=' + encodeURIComponent(q.q));
      q.page = d.page || 1; q.total = d.total || 0; q.rows = d.rows || [];
      paintTagProducts(d);
    } catch (e) {
      $('nsTagProductsBody').innerHTML = '<tr><td colspan="5" class="mut">' + esc(e.message) + '</td></tr>';
    }
  }
  function paintTagProducts(d) {
    var body = $('nsTagProductsBody');
    if (!d.rows || !d.rows.length) {
      body.innerHTML = '<tr><td colspan="5" class="mut">' + (state.tagProducts.q ? 'Tovar topilmadi.' : 'Tovar yo‘q.') + '</td></tr>';
    } else {
      body.innerHTML = d.rows.map(function (p) {
        var tone = p.tag_count ? 'ok' : '';
        return '<tr>' +
          '<td><b>' + esc(p.name) + '</b>' + (p.unit ? '<div class="tr-ns-mini">' + esc(p.unit) + '</div>' : '') + '</td>' +
          '<td class="mut">' + esc(p.external_id || '—') + '</td>' +
          '<td class="num"><span class="tr-badge ' + tone + '">' + Number(p.tag_count || 0) + ' ta</span></td>' +
          '<td class="num mut">' + (p.doc_count ? Number(p.doc_count) + ' ta' : '—') + '</td>' +
          '<td class="num"><button class="tr-btn sm" type="button" data-open-tags="' + p.id + '">Tamg‘alar</button></td>' +
        '</tr>';
      }).join('');
    }
    var sum = $('nsTagSummary');
    if (sum) sum.textContent = 'jami ' + Number(state.tagProducts.total || 0) + ' ta tovar';
    var pager = $('nsTagProductsPager');
    pager.innerHTML = '<span class="mut">' + d.page + ' / ' + d.pages + ' · jami ' + d.total + ' ta tovar</span><span class="sp"></span>' +
      (d.page > 1 ? '<a href="#" data-tag-prod-page="' + (d.page - 1) + '">‹</a>' : '') +
      (d.page < d.pages ? '<a href="#" data-tag-prod-page="' + (d.page + 1) + '">›</a>' : '');
  }
  $('nsTagProductsBody').addEventListener('click', function (ev) {
    var b = ev.target.closest('[data-open-tags]');
    if (!b) return;
    var pid = Number(b.dataset.openTags);
    var row = state.tagProducts.rows.find(function (p) { return p.id === pid; });
    openTags(pid, row);
  });
  $('nsTagProductsPager').addEventListener('click', function (ev) {
    var a = ev.target.closest('[data-tag-prod-page]');
    if (!a) return;
    ev.preventDefault();
    loadTagProducts(Number(a.dataset.tagProdPage));
  });
  var tagProdSearchTimer = null;
  $('nsTagProdSearch').addEventListener('input', function () {
    clearTimeout(tagProdSearchTimer);
    tagProdSearchTimer = setTimeout(function () {
      state.tagProducts.q = $('nsTagProdSearch').value.trim();
      state.tagProducts.page = 1;
      loadTagProducts();
    }, 260);
  });

  // ------------------------------------------------------------ tamg'a dialogi
  function openTags(productId, productRow) {
    var pid = Number(productId || 0);
    if (!pid) return;
    var p = productRow || findOptionProduct(pid) || state.tagProducts.rows.find(function (x) { return x.id === pid; });
    var dlg = state.tagDlg;
    dlg.productId = pid;
    dlg.product = p || { id: pid, name: 'Tovar #' + pid, external_id: '' };
    dlg.page = 1; dlg.q = ''; dlg.doc = ''; dlg.rows = []; dlg.total = 0; dlg.pages = 1;
    $('nsTagTitle').textContent = 'Tamg‘alar · ' + (dlg.product.name || ('#' + pid));
    $('nsTagSub').textContent = dlg.product.external_id ? ('1C: ' + dlg.product.external_id) : 'Tovar tanlandi';
    $('nsTagSearch').value = '';
    $('nsTagGenCount').value = '1';
    $('nsTagGenDoc').value = '';
    $('nsTagUploadText').value = '';
    $('nsTagUploadDoc').value = '';
    $('nsTagUploadFile').value = '';
    $('nsTagOps').hidden = !W;
    fmtTagMsg('');
    document.querySelectorAll('#nsTagKpis .tr-ns-tag-kpi').forEach(function (b) {
      b.classList.toggle('on', (b.dataset.doc || '') === '');
    });
    openDlg($('nsTagDlg'));
    loadTags();
  }
  async function loadTags() {
    var d = state.tagDlg;
    if (!d.productId) return;
    try {
      var data = await api('/products/' + d.productId + '/tags?page=' + d.page + '&per=50&q=' +
        encodeURIComponent(d.q) + '&doc=' + encodeURIComponent(d.doc));
      d.page = data.page || 1; d.total = data.total || 0; d.pages = data.pages || 1; d.rows = data.rows || [];
      if (data.product) {
        d.product = data.product;
        $('nsTagTitle').textContent = 'Tamg‘alar · ' + (data.product.name || ('#' + d.productId));
        $('nsTagSub').textContent = data.product.external_id ? ('1C: ' + data.product.external_id) : '';
      }
      paintTags(data);
      setOptionCounts(d.productId, data.counts || {});
    } catch (e) {
      $('nsTagRows').innerHTML = '<tr><td colspan="6" class="mut">' + esc(e.message) + '</td></tr>';
    }
  }
  function paintTags(data) {
    var c = data.counts || {};
    $('nsTagCountAll').textContent = String(c.all || 0);
    $('nsTagCountDoc').textContent = String(c.with_doc || 0);
    $('nsTagCountFree').textContent = String(c.without_doc || 0);
    document.querySelectorAll('#nsTagKpis .tr-ns-tag-kpi').forEach(function (b) {
      b.classList.toggle('on', (b.dataset.doc || '') === state.tagDlg.doc);
    });
    var body = $('nsTagRows');
    if (!data.rows || !data.rows.length) {
      body.innerHTML = '<tr><td colspan="6" class="mut">' +
        (state.tagDlg.q || state.tagDlg.doc ? 'Tamg‘a topilmadi.' : 'Tamg‘a yo‘q — generatsiya qiling yoki yuklang.') + '</td></tr>';
    } else {
      body.innerHTML = data.rows.map(function (t) {
        return '<tr data-tag-id="' + t.id + '">' +
          '<td><span class="tr-ns-tag-code">' + esc(t.code) + '</span> ' +
            '<button class="tr-ns-tag-copy" type="button" data-copy-tag="' + esc(t.code) + '" title="Nusxalash" aria-label="Kodni nusxalash">' + tagCopyIcon + '</button></td>' +
          '<td><div class="tr-ns-tag-row-doc">' +
            '<input class="tr-ns-input" data-tag-doc-input="' + t.id + '" value="' + esc(t.doc_id || '') + '" placeholder="doc_id" maxlength="100"' + (W ? '' : ' disabled') + '>' +
            (W ? '<button class="tr-btn sm ghost" type="button" data-save-tag-doc="' + t.id + '">Saqlash</button>' : '') +
          '</div></td>' +
          '<td><div class="tr-ns-tag-row-doc tr-ns-tag-imei">' +
            '<input class="tr-ns-input" data-tag-imei1-input="' + t.id + '" value="' + esc(t.imei1 || '') + '" placeholder="IMEI 1" maxlength="32"' + (W ? '' : ' disabled') + '>' +
          '</div></td>' +
          '<td><div class="tr-ns-tag-row-doc tr-ns-tag-imei">' +
            '<input class="tr-ns-input" data-tag-imei2-input="' + t.id + '" value="' + esc(t.imei2 || '') + '" placeholder="IMEI 2" maxlength="32"' + (W ? '' : ' disabled') + '>' +
          '</div></td>' +
          '<td class="num mut">' + esc(dt(t.created_at, true) || '—') + '</td>' +
          '<td class="num">' + (W ? '<button class="tr-btn sm ghost" type="button" data-del-tag="' + t.id + '">✕</button>' : '') + '</td>' +
        '</tr>';
      }).join('');
    }
    var pager = $('nsTagPager');
    pager.innerHTML = '<span class="mut">' + data.page + ' / ' + data.pages + ' · jami ' + data.total + ' ta tamg‘a</span><span class="sp"></span>' +
      (data.page > 1 ? '<a href="#" data-tag-page="' + (data.page - 1) + '">‹</a>' : '') +
      (data.page < data.pages ? '<a href="#" data-tag-page="' + (data.page + 1) + '">›</a>' : '');
  }
  function tagDlgProductChanged() {
    if (state.tagDlg.productId) loadTagProducts(1);
  }
  $('nsTagKpis').addEventListener('click', function (ev) {
    var b = ev.target.closest('[data-doc]');
    if (!b) return;
    state.tagDlg.doc = b.dataset.doc || '';
    state.tagDlg.page = 1;
    loadTags();
  });
  var tagSearchTimer = null;
  $('nsTagSearch').addEventListener('input', function () {
    clearTimeout(tagSearchTimer);
    tagSearchTimer = setTimeout(function () {
      state.tagDlg.q = $('nsTagSearch').value.trim();
      state.tagDlg.page = 1;
      loadTags();
    }, 260);
  });
  $('nsTagRefresh').addEventListener('click', function () { loadTags(); });
  $('nsTagPager').addEventListener('click', function (ev) {
    var a = ev.target.closest('[data-tag-page]');
    if (!a) return;
    ev.preventDefault();
    state.tagDlg.page = Number(a.dataset.tagPage);
    loadTags();
  });
  $('nsTagRows').addEventListener('click', async function (ev) {
    var copy = ev.target.closest('[data-copy-tag]');
    if (copy) { copyText(copy.dataset.copyTag, 'Tamg‘a nusxalandi'); return; }
    var save = ev.target.closest('[data-save-tag-doc]');
    if (save) {
      var id = save.dataset.saveTagDoc;
      var inp = document.querySelector('#nsTagRows [data-tag-doc-input="' + id + '"]');
      if (!inp) return;
      var i1 = document.querySelector('#nsTagRows [data-tag-imei1-input="' + id + '"]');
      var i2 = document.querySelector('#nsTagRows [data-tag-imei2-input="' + id + '"]');
      save.disabled = true;
      try {
        var res = await api('/tags/' + id, { method: 'PATCH', body: {
          doc_id: inp.value.trim() || null,
          imei1: i1 ? (i1.value.trim() || null) : null,
          imei2: i2 ? (i2.value.trim() || null) : null
        } });
        fmtTagMsg(res.tag ? ('Saqlandi' + (res.tag.doc_id ? ' · doc_id: ' + res.tag.doc_id : '') +
          (res.tag.imei1 ? ' · IMEI 1: ' + res.tag.imei1 : '') + (res.tag.imei2 ? ' · IMEI 2: ' + res.tag.imei2 : '')) : 'Saqlandi');
        await loadTags();
        tagDlgProductChanged();
      } catch (e) { fmtTagMsg(e.message, true); }
      finally { save.disabled = false; }
      return;
    }
    var del = ev.target.closest('[data-del-tag]');
    if (del) {
      if (!confirm('Tamg‘a o‘chirilsinmi?')) return;
      try {
        await api('/tags/' + del.dataset.delTag, { method: 'DELETE' });
        fmtTagMsg('Tamg‘a o‘chirildi');
        await loadTags();
        tagDlgProductChanged();
      } catch (e) { fmtTagMsg(e.message, true); }
    }
  });
  $('nsTagGenBtn').addEventListener('click', async function () {
    var d = state.tagDlg;
    if (!d.productId) return;
    var count = Number($('nsTagGenCount').value || 0);
    if (!count || count < 1) { fmtTagMsg('Tamg‘alar sonini kiriting', true); return; }
    var docId = $('nsTagGenDoc').value.trim() || null;
    var btn = this;
    btn.disabled = true; fmtTagMsg('Generatsiya qilinmoqda…');
    try {
      var res = await api('/products/' + d.productId + '/tags/generate', {
        method: 'POST', body: { count: count, doc_id: docId }
      });
      fmtTagMsg((res.created || 0) + ' ta tamg‘a yaratildi' + (res.retries ? ' (to‘qnashuv ' + res.retries + ' marta qayta urindi)' : ''));
      $('nsTagGenDoc').value = '';
      d.page = 1;
      await loadTags();
      tagDlgProductChanged();
    } catch (e) { fmtTagMsg(e.message, true); }
    finally { btn.disabled = false; }
  });
  $('nsTagUploadPick').addEventListener('click', function () {
    var inp = $('nsTagUploadFile');
    inp.value = '';
    inp.click();
  });
  $('nsTagUploadFile').addEventListener('change', function () {
    var file = this.files && this.files[0];
    if (!file) return;
    var reader = new FileReader();
    reader.onload = function () {
      var text = String(reader.result || '');
      var ta = $('nsTagUploadText');
      ta.value = ta.value ? (ta.value.replace(/\s*$/, '') + '\n' + text) : text;
      fmtTagMsg('Fayl o‘qildi: ' + file.name + ' — «Yuklash» ni bosing');
    };
    reader.onerror = function () { fmtTagMsg('Faylni o‘qib bo‘lmadi', true); };
    reader.readAsText(file);
  });
  $('nsTagUploadBtn').addEventListener('click', async function () {
    var d = state.tagDlg;
    if (!d.productId) return;
    var text = $('nsTagUploadText').value.trim();
    if (!text) { fmtTagMsg('Kamida bitta tamg‘a kodi kiriting', true); return; }
    var docId = $('nsTagUploadDoc').value.trim() || null;
    var btn = this;
    btn.disabled = true; fmtTagMsg('Yuklanmoqda…');
    try {
      var res = await api('/products/' + d.productId + '/tags/upload', {
        method: 'POST', body: { text: text, doc_id: docId }
      });
      var line = 'Yaratildi: ' + (res.created || 0) + ' · yangilandi: ' + (res.updated || 0) +
        ' · o‘zgarmadi: ' + (res.unchanged || 0) + (res.skipped ? ' · xato: ' + res.skipped : '');
      if (res.errors && res.errors.length) {
        line += ' — ' + res.errors.slice(0, 3).map(function (x) { return (x.code || '') + ': ' + (x.error || ''); }).join('; ');
      }
      fmtTagMsg(line, !!(res.errors && res.errors.length && !res.created && !res.updated));
      $('nsTagUploadText').value = '';
      $('nsTagUploadFile').value = '';
      d.page = 1;
      await loadTags();
      tagDlgProductChanged();
    } catch (e) { fmtTagMsg(e.message, true); }
    finally { btn.disabled = false; }
  });
  $('nsTagCopyPage').addEventListener('click', function () {
    var codes = (state.tagDlg.rows || []).map(function (t) { return t.code; });
    if (!codes.length) { fmtTagMsg('Nusxalash uchun tamg‘a yo‘q', true); return; }
    copyText(codes.join('\n'), codes.length + ' ta tamg‘a nusxalandi');
  });

  // create form ichidagi har tovar qatorining «Tamg‘alar» tugmasi
  $('nsItems').addEventListener('click', function (ev) {
    var b = ev.target.closest('.tr-ns-tag-open');
    if (!b || b.disabled) return;
    var pid = Number(b.dataset.productId || 0);
    if (!pid) return;
    openTags(pid, findOptionProduct(pid));
  });
  async function refreshOptionTagCounts() {
    if (!state.options) return;
    try {
      var d = await api('/options');
      var map = {};
      (d.products || []).forEach(function (p) { map[p.id] = p; });
      (state.options.products || []).forEach(function (p) {
        var fresh = map[p.id];
        if (fresh) { p.tag_count = fresh.tag_count || 0; p.doc_count = fresh.doc_count || 0; }
      });
      syncAllItemTagButtons();
    } catch (e) {}
  }
  var tagLiveTimer = null;
  function scheduleTagLive() {
    clearTimeout(tagLiveTimer);
    tagLiveTimer = setTimeout(function () {
      loadTagProducts(state.tagProducts.page);
      if ($('nsTagDlg').open) loadTags();
      refreshOptionTagCounts();
    }, 280);
  }
  T.onEvent(function (ev) {
    if (!ev || !ev.type) return;
    if (ev.type === 'nasiya.tags' || ev.type === 'nasiya_tags' ||
        (ev.type === 'changed' && ev.nasiya_tags)) scheduleTagLive();
  });
  setInterval(function () {
    if (T.status() !== 'online') {
      loadTagProducts(state.tagProducts.page);
      if ($('nsTagDlg').open) loadTags();
    }
  }, 45000);

  // ------------------------------------------------------------ start
  (async function init() {
    await Promise.all([loadTariffs(), loadContracts(), loadTagProducts(1)]);
    try { await loadOptions(); } catch (e) {}
    loadStats();
  })();
})();
