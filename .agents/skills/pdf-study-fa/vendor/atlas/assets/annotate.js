/* Highlights and notes. The reader owns them: they live in this browser, apart from the course, and can be saved to a file.
   A highlight is anchored by its text and the words around it, so it survives a rebuilt guide. */
const Notes = (() => {
  const COLORS = [["yellow", "زرد"], ["green", "سبز"], ["blue", "آبی"], ["pink", "صورتی"]];
  const FORMULA = ".study-math,.study-inline-math";
  /* Text that is a control or changes while reading is not part of the page text. */
  const SKIP = "button,input,output,select,textarea,summary,svg,.wk,.row,.stage-tools,.sim-sliders";
  const CONTEXT = 32;
  let storeKey, items = [], pending = null, open = null, opener = null, onlyHere = false, lastDeleted = null, toastTimer, selectTimer, mouseDown = false;
  let bar, box, panel, toast;

  /* Storage: read again before each change, so that two open tabs do not overwrite each other. */
  const text = (value, max) => typeof value === "string" ? value.slice(0, max) : "";
  function clean(raw) {
    if (!raw || typeof raw !== "object" || !/^[\w-]{1,40}$/.test(raw.id) || !/^(w\d+|intro|map|sheet|coverage)$/.test(raw.page)) return null;
    const item = {id: raw.id, page: raw.page, note: text(raw.note, 20000), made: +raw.made || 0, changed: +raw.changed || 0};
    if (raw.quote) Object.assign(item, {quote: text(raw.quote, 200000), shown: text(raw.shown, 600), before: text(raw.before, CONTEXT), after: text(raw.after, CONTEXT),
      start: Math.max(0, Math.trunc(+raw.start) || 0), color: COLORS.some(c => c[0] === raw.color) ? raw.color : "yellow"});
    return item;
  }
  const filled = item => item && (item.quote || item.note.trim());
  function read() {
    if (read.failed) return;
    try {
      const saved = localStorage.getItem(storeKey);
      items = saved ? JSON.parse(saved).items.map(clean).filter(Boolean) : [];
    } catch (e) { /* keep the copy in memory */ }
  }
  function change(edit) {
    read();
    edit();
    try { localStorage.setItem(storeKey, JSON.stringify({items})); read.failed = false; }
    catch (e) { read.failed = true; say("مرورگر اجازهٔ ذخیره نداد. پیش از بستن صفحه، از پنل یادداشت‌ها نسخهٔ پشتیبان بگیرید."); }
    label();
  }
  const get = id => items.find(item => item.id === id);
  const update = (id, values) => change(() => { const item = get(id); if (item) Object.assign(item, values, {changed: Date.now()}); });
  const newId = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 8);

  /* Pages */
  const view = () => ($(".view:not([hidden])") || {id: "v-intro"}).id.slice(2);
  const page = () => view() === "guide" ? "w" + curWeek : view();
  const root = () => view() === "guide" ? $("#gw") : $(`#v-${view()} .page`);
  const pageName = key => key[0] === "w" ? (WK(+key.slice(1)) ? `درس ${fa(key.slice(1))}. ${WK(+key.slice(1)).title}` : `درس ${fa(key.slice(1))}`) : (VIEWS.find(v => v[0] === key) || ["", key])[1];

  /* Page text and positions in it */
  function textNodes(base) {
    const walker = document.createTreeWalker(base, NodeFilter.SHOW_TEXT), found = [];
    let at = 0;
    for (let node; (node = walker.nextNode());) {
      if (node.parentElement.closest(SKIP)) continue;
      found.push({node, at, end: at + node.length, formula: node.parentElement.closest(FORMULA)});
      at += node.length;
    }
    return found;
  }
  const joined = nodes => nodes.map(n => n.node.data).join("");
  function selected() {
    const selection = getSelection(), base = root();
    if (!base || !selection.rangeCount || selection.isCollapsed) return null;
    const range = selection.getRangeAt(0);
    if (!range.intersectsNode(base)) return null;
    const nodes = textNodes(base);
    let start = -1, end = -1;
    for (const n of nodes) {
      if (!range.intersectsNode(n.node)) continue;
      const from = n.node === range.startContainer ? range.startOffset : 0, to = n.node === range.endContainer ? range.endOffset : n.node.length;
      if (to <= from) continue;
      if (start < 0) start = n.at + from;
      end = n.at + to;
    }
    if (start < 0) return null;
    /* A formula is highlighted whole. */
    for (const n of nodes) if (n.formula) {
      const parts = nodes.filter(m => m.formula === n.formula && m.at < end && m.end > start);
      if (!parts.length) continue;
      const all = nodes.filter(m => m.formula === n.formula);
      start = Math.min(start, all[0].at); end = Math.max(end, all[all.length - 1].end);
    }
    const whole = joined(nodes);
    while (start < end && /\s/.test(whole[start])) start++;
    while (end > start && /\s/.test(whole[end - 1])) end--;
    if (end <= start) return null;
    /* As in Word, a word is highlighted whole. Stay inside the text node: the next one may be another paragraph. */
    const letter = /[\p{L}\p{M}\p{N}\u200c٫]/u, first = nodes.find(n => n.end > start), last = nodes.find(n => n.end >= end);
    while (start > first.at && letter.test(whole[start]) && letter.test(whole[start - 1])) start--;
    while (end < last.end && letter.test(whole[end - 1]) && letter.test(whole[end])) end++;
    return {range: range.cloneRange(), start, quote: whole.slice(start, end), shown: readable(nodes, start, end),
      before: whole.slice(Math.max(0, start - CONTEXT), start), after: whole.slice(end, end + CONTEXT)};
  }
  const BLOCK = "p,li,dd,dt,td,th,h1,h2,h3,h4,figcaption,caption,.study-math,.idea";
  function readable(nodes, start, end) {
    let out = "", block = null, formula = null;
    for (const n of nodes) {
      if (n.end <= start || n.at >= end) continue;
      const here = n.node.parentElement.closest(BLOCK);
      if (here !== block) { out += " "; block = here; }
      if (n.formula) {
        if (n.formula !== formula) out += n.formula.textContent.trim().length < 3 ? n.formula.textContent.trim() : " [فرمول] ";
      } else out += n.node.data.slice(Math.max(0, start - n.at), end - n.at);
      formula = n.formula;
    }
    out = out.replace(/\s+/g, " ").trim();
    return out.length > 400 ? out.slice(0, 400).replace(/\s+\S*$/, "") + "…" : out;
  }
  function locate(whole, item) {
    const {quote, before, after, start} = item;
    const context = at => {
      let left = 0, right = 0;
      while (left < before.length && whole[at - 1 - left] === before[before.length - 1 - left]) left++;
      while (right < after.length && whole[at + quote.length + right] === after[right]) right++;
      return left + right;
    };
    let best = -1, score = -1;
    for (let at = whole.indexOf(quote); at >= 0; at = whole.indexOf(quote, at + 1)) {
      const value = context(at) - Math.abs(at - start) / 1e7;
      if (value > score) { score = value; best = at; }
    }
    return best >= 0 && (quote.length + score >= 12 || best === start) ? best : -1;
  }

  /* Drawing */
  const marks = id => $$(`[data-hl="${id}"]`);
  function unpaint(base) {
    for (const mark of $$("mark.hl", base)) { const parent = mark.parentNode; mark.replaceWith(...mark.childNodes); parent.normalize(); }
    for (const formula of $$("[data-hl]", base)) {
      formula.classList.remove("hl", "hl-note", ...COLORS.map(c => "hl-" + c[0]));
      for (const name of ["data-hl", "tabindex", "title"]) formula.removeAttribute(name);
    }
  }
  function paint() {
    const base = root();
    if (base) {
      unpaint(base);
      const whole = joined(textNodes(base)), here = items.filter(item => item.page === page() && item.quote);
      const placed = here.map(item => [locate(whole, item), item]);
      placed.forEach(([at, item]) => { item.lost = at < 0; });
      /* Longer highlights first: a shorter one inside stays visible and clickable. */
      placed.filter(p => p[0] >= 0).sort((a, b) => b[1].quote.length - a[1].quote.length).forEach(([at, item]) => wrap(base, at, at + item.quote.length, item));
    }
    label();
    if (!panel.hidden) list();
  }
  function wrap(base, start, end, item) {
    const parts = [];
    for (const n of textNodes(base)) {
      if (n.end <= start || n.at >= end) continue;
      if (n.formula) { if (!parts.includes(n.formula)) parts.push(n.formula); continue; }
      if (!n.node.data.trim() && !n.node.parentElement.closest("p,dd,dt,td,th,h1,h2,h3,h4,figcaption,caption,li,.idea")) continue;
      if (/^(UL|OL|DL|TABLE|TBODY|THEAD|TR)$/.test(n.node.parentElement.tagName)) continue;
      let node = n.node;
      if (end < n.end) node.splitText(end - n.at);
      if (start > n.at) node = node.splitText(start - n.at);
      const mark = document.createElement("mark");
      node.replaceWith(mark);
      mark.append(node);
      parts.push(mark);
    }
    parts.forEach((part, i) => {
      part.classList.add("hl", "hl-" + item.color);
      part.dataset.hl = item.id;
      if (item.note) part.title = item.note;
      if (i === 0) part.tabIndex = 0;
      if (i === parts.length - 1 && item.note) part.classList.add("hl-note");
    });
  }

  /* Small surfaces: selection bar, editor, message */
  const swatches = current => COLORS.map(([key, name]) => `<button type="button" class="swatch hl-${key}" data-color="${key}" aria-label="هایلایت ${name}" title="${name}"${current === undefined ? "" : ` aria-pressed="${key === current}"`}></button>`).join("");
  function put(surface, rect, below) {
    const width = surface.offsetWidth, height = surface.offsetHeight, gap = 8, top = $(".bar").getBoundingClientRect().bottom + gap;
    const fitsAbove = rect.top - height - gap >= top, fitsBelow = rect.bottom + height + gap <= innerHeight;
    const y = below ? (fitsBelow || !fitsAbove ? rect.bottom + gap : rect.top - height - gap) : (fitsAbove || !fitsBelow ? rect.top - height - gap : rect.bottom + gap);
    surface.style.left = Math.min(Math.max(gap, rect.left + rect.width / 2 - width / 2), Math.max(gap, innerWidth - width - gap)) + "px";
    surface.style.top = Math.min(Math.max(top, y), Math.max(top, innerHeight - height - gap)) + "px";
  }
  function placeBar() {
    if (bar.hidden || !pending) return;
    const rect = pending.range.getBoundingClientRect();
    /* The phone's own copy menu opens above the selection. */
    put(bar, rect, matchMedia("(pointer:coarse)").matches);
  }
  function offer() {
    if (mouseDown || document.activeElement && document.activeElement.closest(".notes-box")) return;
    pending = selected();
    bar.hidden = !pending;
    placeBar();
  }
  function highlight(color, withNote) {
    const spot = pending || selected();
    if (!spot) return;
    const {range, ...anchor} = spot, here = page(), end = anchor.start + anchor.quote.length, now = Date.now();
    const same = items.find(item => item.page === here && item.quote === anchor.quote && item.start === anchor.start);
    const id = same ? same.id : newId();
    change(() => {
      const old = get(id);
      if (old) { if (color) old.color = color; old.changed = now; return; }
      /* As in Word, a new color replaces plain highlights that it covers. Highlights with a note stay. */
      items = items.filter(item => !(item.page === here && item.quote && !item.note && item.start >= anchor.start && item.start + item.quote.length <= end));
      items.push({id, page: here, ...anchor, color: color || S.pen || "yellow", note: "", made: now, changed: now});
    });
    if (color) { S.pen = color; save(); }
    getSelection().removeAllRanges();
    pending = null; bar.hidden = true;
    paint();
    if (withNote) edit(id, true);
  }
  function edit(id, focus) {
    if (open && open !== id) close();
    const item = get(id);
    if (!item) return;
    if (!open) opener = document.activeElement;
    open = id;
    box.innerHTML = `${item.quote ? `<div class="swatches" role="group" aria-label="رنگ هایلایت">${swatches(item.color)}</div>` : `<div class="notes-where">یادداشت صفحهٔ «${esc(pageName(item.page))}»</div>`}
      <textarea class="field" dir="auto" rows="4" aria-label="متن یادداشت" placeholder="یادداشت خود را بنویسید">${esc(item.note)}</textarea>
      <div class="notes-actions"><button type="button" class="btn primary" data-do="close">تمام</button>${item.quote ? '<button type="button" class="btn" data-do="clear">پاک کردن یادداشت</button>' : ""}<button type="button" class="btn bad" data-do="delete">${item.quote ? "پاک کردن هایلایت" : "پاک کردن یادداشت"}</button></div>`;
    const clear = $('[data-do="clear"]', box);
    if (clear) clear.hidden = !item.note;
    box.hidden = false;
    placeBox();
    if (focus) $("textarea", box).focus({preventScroll: true});
  }
  function placeBox() {
    if (box.hidden) return;
    const near = marks(open).find(m => { const r = m.getBoundingClientRect(); return r.width && r.bottom > 56 && r.top < innerHeight; }) || $(`[data-item="${open}"]`, panel);
    const rects = near ? [...near.getClientRects()] : [];
    put(box, rects[rects.length - 1] || {top: innerHeight / 2, bottom: innerHeight / 2, left: innerWidth / 2, width: 0}, true);
  }
  function close() {
    if (!open) return;
    const id = open, item = get(id), inside = box.contains(document.activeElement);
    open = null; box.hidden = true;
    if (item && !item.quote && !item.note.trim()) change(() => { items = items.filter(other => other.id !== id); });
    paint();
    if (inside) { const target = marks(id)[0] || (opener && opener.isConnected ? opener : null); if (target) target.focus({preventScroll: true}); }
  }
  function remove(id) {
    const item = get(id);
    if (!item) return;
    lastDeleted = {...item};
    open = null; box.hidden = true;
    change(() => { items = items.filter(other => other.id !== id); });
    paint();
    if (item.quote || item.note) say(item.quote ? "هایلایت پاک شد." : "یادداشت پاک شد.", true);
  }
  function clearNote(id) {
    lastDeleted = {...get(id)};
    update(id, {note: ""});
    open = null; box.hidden = true;
    paint();
    say("یادداشت پاک شد و هایلایت ماند.", true);
  }
  function undo() {
    const item = lastDeleted;
    if (!item) return;
    lastDeleted = null; toast.hidden = true;
    change(() => { items = items.filter(other => other.id !== item.id).concat(item); });
    paint();
  }
  function say(message, canUndo) {
    clearTimeout(toastTimer);
    toast.innerHTML = `<span>${esc(message)}</span>${canUndo ? '<button type="button" class="btn">برگرداندن</button>' : ""}`;
    toast.hidden = false;
    toastTimer = setTimeout(() => { toast.hidden = true; }, canUndo ? 10000 : 7000);
  }

  /* Panel: every highlight and note of the guide, in reading order */
  function label() {
    const button = $("#notesBtn"), count = items.length;
    if (button) button.innerHTML = `یادداشت‌ها${count ? ` <span class="count">${fa(count)}</span>` : ""}`;
  }
  const order = key => key[0] === "w" ? 10 + +key.slice(1) : {intro: 0, map: 1e4, sheet: 1e4 + 1, coverage: 1e4 + 2}[key];
  function list() {
    const shown = items.filter(item => !onlyHere || item.page === page());
    shown.sort((a, b) => order(a.page) - order(b.page) || !!a.quote - !!b.quote || (a.start || 0) - (b.start || 0) || a.made - b.made);
    let last = "", html = "";
    for (const item of shown) {
      if (item.page !== last) { html += `${last ? "</ul>" : ""}<h3>${esc(pageName(item.page))}</h3><ul>`; last = item.page; }
      html += `<li data-item="${item.id}">${item.quote ? `<button type="button" class="notes-quote" data-do="show"><span class="hl hl-${item.color}">${esc(item.shown || item.quote.slice(0, 400))}</span></button>` : ""}
        ${item.lost ? '<p class="notes-lost">این متن در نسخهٔ فعلی درس‌نامه پیدا نشد. هایلایت و یادداشت اینجا مانده‌اند.</p>' : ""}
        ${item.note ? `<p class="notes-text" dir="auto">${esc(item.note)}</p>` : ""}
        <div class="notes-tools"><button type="button" class="link" data-do="edit">${item.note ? "ویرایش" : "افزودن یادداشت"}</button><button type="button" class="link" data-do="delete">پاک کردن</button></div></li>`;
    }
    $(".notes-list", panel).innerHTML = html ? html + "</ul>" : `<p class="notes-empty">${onlyHere && items.length ? "در این صفحه هایلایت یا یادداشتی نیست." : "هنوز هایلایت یا یادداشتی ندارید. بخشی از متن را انتخاب کنید و از نوار کوچکی که باز می‌شود رنگ یا «یادداشت» را بزنید."}</p>`;
  }
  function toggle(show = panel.hidden) {
    panel.hidden = !show;
    $("#notesBtn").setAttribute("aria-expanded", show);
    if (view() === "map") fit();
    if (show) { list(); $("h2", panel).focus({preventScroll: true}); } else $("#notesBtn").focus({preventScroll: true});
  }
  function show(id, editing) {
    const item = get(id);
    if (!item) return;
    if (page() !== item.page) item.page[0] === "w" ? WK(+item.page.slice(1)) && openWeek(+item.page.slice(1)) : go(item.page);
    if (innerWidth <= 900 && item.quote && !get(id).lost) { panel.hidden = true; $("#notesBtn").setAttribute("aria-expanded", false); }
    const target = marks(id)[0];
    if (target) {
      for (let parent = target.closest("details"); parent; parent = parent.parentElement.closest("details")) parent.open = true;
      const stages = target.closest(".study-staged");
      if (stages && stages.reveal) stages.reveal(target);
      target.scrollIntoView({block: "center"});
      marks(id).forEach(mark => { mark.classList.remove("hl-flash"); void mark.offsetWidth; mark.classList.add("hl-flash"); });
    }
    if (editing) edit(id, true);
  }
  function addPageNote() {
    const id = newId(), now = Date.now();
    change(() => items.push({id, page: page(), note: "", made: now, changed: now}));
    list();
    edit(id, true);
  }

  /* Backup file */
  function backup() {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([JSON.stringify({type: "pdf-study-notes", guide: KEY, title: META.title || "", items: items.map(clean).filter(filled)}, null, 1)], {type: "application/json"}));
    link.download = `یادداشت‌ها - ${(META.title || "درس‌نامه").replace(/[\\/:*?"<>|]/g, " ")}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
  }
  async function restore(file) {
    let data;
    try { data = JSON.parse(await file.text()); } catch (e) { data = null; }
    if (!data || data.type !== "pdf-study-notes" || !Array.isArray(data.items)) return say("این فایل نسخهٔ پشتیبان یادداشت‌ها نیست.");
    if (data.guide !== KEY) return say("این نسخهٔ پشتیبان مال درس‌نامهٔ دیگری است.");
    const incoming = data.items.map(clean).filter(filled);
    let added = 0;
    change(() => {
      for (const item of incoming) {
        const old = get(item.id);
        if (!old) { items.push(item); added++; }
        else if (item.changed > old.changed) { items[items.indexOf(old)] = item; added++; }
      }
    });
    paint();
    say(added ? `${fa(added)} مورد از نسخهٔ پشتیبان برگشت.` : "همهٔ موردهای این فایل از قبل اینجا بود.");
  }

  function init() {
    storeKey = KEY + "-notes";
    read();
    items = items.filter(filled);
    $("#theme").insertAdjacentHTML("beforebegin", '<button class="iconbtn" id="notesBtn" type="button" aria-expanded="false" aria-controls="notesPanel"></button>');
    document.body.insertAdjacentHTML("beforeend", `<div class="notes-bar" role="toolbar" aria-label="هایلایت و یادداشت" hidden>${swatches()}<button type="button" class="btn" data-do="note">یادداشت</button></div>
      <div class="notes-box" role="dialog" aria-label="ویرایش هایلایت و یادداشت" hidden></div>
      <aside class="notes-panel" id="notesPanel" aria-label="هایلایت‌ها و یادداشت‌ها" hidden><div class="notes-head"><h2 tabindex="-1">هایلایت‌ها و یادداشت‌ها</h2><button type="button" class="iconbtn" data-do="hide">بستن</button></div>
      <button type="button" class="btn" data-do="page">یادداشت تازه برای این صفحه</button>
      <label class="notes-filter"><input type="checkbox"> فقط همین صفحه</label><div class="notes-list"></div>
      <div class="notes-foot"><p>هایلایت‌ها و یادداشت‌ها فقط در همین مرورگر ذخیره می‌شوند. برای رایانهٔ دیگر یا اطمینان بیشتر، نسخهٔ پشتیبان بگیرید.</p><div class="row"><button type="button" class="btn" data-do="backup">گرفتن نسخهٔ پشتیبان</button><button type="button" class="btn" data-do="restore">بازگرداندن از فایل</button></div><input type="file" accept=".json,application/json" hidden></div></aside>
      <div class="notes-toast" role="status" hidden></div>`);
    bar = $(".notes-bar"); box = $(".notes-box"); panel = $(".notes-panel"); toast = $(".notes-toast");
    label();
    $("#notesBtn").onclick = () => toggle();
    /* Keep the text selected while the bar is used. */
    bar.addEventListener("pointerdown", event => event.preventDefault());
    bar.onclick = event => { const button = event.target.closest("button"); if (button) highlight(button.dataset.color, button.dataset.do === "note"); };
    box.onclick = event => {
      const button = event.target.closest("button"), id = open;
      if (!button) return;
      if (button.dataset.color) { update(id, {color: button.dataset.color}); S.pen = button.dataset.color; save(); $$(".swatch", box).forEach(s => s.setAttribute("aria-pressed", s === button)); paint(); }
      else ({close, clear: () => clearNote(id), delete: () => remove(id)})[button.dataset.do]();
    };
    box.addEventListener("input", event => {
      update(open, {note: event.target.value});
      const clear = $('[data-do="clear"]', box);
      if (clear && clear.hidden === !!event.target.value) { clear.hidden = !event.target.value; placeBox(); }
    });
    toast.onclick = event => { if (event.target.closest("button")) undo(); };
    panel.onclick = event => {
      const button = event.target.closest("[data-do]"), row = event.target.closest("[data-item]"), id = row && row.dataset.item;
      if (!button) return;
      ({hide: () => toggle(false), page: addPageNote, backup, restore: () => $('input[type="file"]', panel).click(),
        show: () => show(id), edit: () => show(id, true), delete: () => remove(id)})[button.dataset.do]();
    };
    $(".notes-filter input", panel).onchange = event => { onlyHere = event.target.checked; list(); };
    $('input[type="file"]', panel).onchange = event => { const file = event.target.files[0]; event.target.value = ""; if (file) restore(file); };
    document.addEventListener("selectionchange", () => { clearTimeout(selectTimer); selectTimer = setTimeout(offer, 180); });
    document.addEventListener("pointerdown", event => {
      mouseDown = event.pointerType === "mouse" && !event.target.closest(".notes-bar");
      if (open && !event.target.closest(".notes-box")) close();
    });
    for (const name of ["pointerup", "pointercancel"]) document.addEventListener(name, () => { mouseDown = false; clearTimeout(selectTimer); selectTimer = setTimeout(offer, 30); });
    $("main").addEventListener("click", event => {
      const mark = event.target.closest("[data-hl]");
      if (!mark || event.target.closest("a,button") || !getSelection().isCollapsed || event.target.closest(".cloze .sec b:not(.rev)")) return;
      edit(mark.dataset.hl);
    });
    document.addEventListener("keydown", event => {
      if (event.key === "Escape") {
        if (open) close(); else if (!bar.hidden) { bar.hidden = true; pending = null; } else if (!panel.hidden) toggle(false);
      } else if (event.key === "Enter" && event.target.matches("[data-hl]")) { event.preventDefault(); edit(event.target.dataset.hl, true); }
      /* Same keys as Word. The physical key is used, so they also work with a Persian keyboard. */
      else if (event.ctrlKey && event.altKey && (event.code === "KeyH" || event.code === "KeyM") && !event.target.closest(".notes-box")) {
        pending = selected();
        if (pending) { event.preventDefault(); highlight(event.code === "KeyH" ? S.pen || "yellow" : "", event.code === "KeyM"); }
      }
    });
    document.addEventListener("scroll", () => { placeBar(); placeBox(); }, {capture: true, passive: true});
    addEventListener("resize", () => { placeBar(); placeBox(); });
    addEventListener("storage", event => { if (event.key === storeKey && !open) { read(); paint(); } });
  }
  /* Called after a page is drawn or shown. */
  function refresh() { close(); bar.hidden = true; pending = null; paint(); }
  return {init, refresh};
})();
