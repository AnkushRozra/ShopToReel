// ShopToReel front end: plain JS, hash routing (#posts #reels #gallery #setup), polling for job progress.
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const media = p => p ? "/media/" + p : "";
const inr = usd => "₹" + (usd * (OPT.inr || 88)).toFixed(usd * (OPT.inr || 88) < 10 ? 1 : 0);
let OPT = {}, PRODUCTS = [], ITEMS = [], selPost = new Set(), selReel = null, reelType = "auto", gFilter = "all";
let POSTPLAN = null, REELPLAN = null;

async function api(path, opts = {}) {
  const o = { ...opts };
  if (o.json !== undefined) { o.body = JSON.stringify(o.json); o.headers = { "Content-Type": "application/json" }; delete o.json; }
  const r = await fetch(path, o);
  const t = await r.text();
  let j; try { j = JSON.parse(t); } catch { j = t; }
  if (!r.ok) throw new Error((j && j.detail) ? (typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail)) : t);
  return j;
}
function toast(msg, ms = 3500) {
  const t = $("#toast"); t.textContent = msg; t.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => t.hidden = true, ms);
}

// ---------------- routing
function route() {
  const page = (location.hash.slice(1).split("?")[0]) || "posts";
  $$(".page").forEach(p => p.classList.toggle("on", p.id === "page-" + page));
  $$(".nav a").forEach(a => a.classList.toggle("on", a.dataset.page === page));
  if (page === "setup") loadSetup();
  if (page === "gallery") renderGallery();
  if (page === "products") loadProducts();
  if (page === "models") loadModels();
}
window.addEventListener("hashchange", route);

// ---------------- products page (browser button, links, manual) — Posts and Reels pick from this list
let libSel = new Set();
function setupProductsPage() {
  $("[data-bookmark-btn]").innerHTML = `<a class="bm big" href="${esc(OPT.bookmarklet)}"
    onclick="event.preventDefault();toast('Drag this button onto your bookmarks bar, then click it on a product page', 5000)">🛍 Send to ShopToReel</a>`;
  $("#addLinks").onclick = async () => {
    const links = $("#linkBox").value.split(/\s+/).filter(Boolean);
    if (!links.length) return;
    const btn = $("#addLinks"); btn.disabled = true; btn.textContent = "Reading…";
    try {
      const res = await api("/api/products/links", { method: "POST", json: { links } });
      $("#linkResults").innerHTML = res.map(r => r.ok
        ? `<div class="ok">✓ ${esc(r.product.name)}</div>`
        : `<div class="bad">⚠ ${esc(r.message)} <a href="${esc(r.url)}" target="_blank">Open link ↗</a></div>`).join("");
      if (res.every(r => r.ok)) $("#linkBox").value = "";
      await loadProducts();
    } catch (e) { toast(e.message); }
    btn.disabled = false; btn.textContent = "Add links";
  };
  $("#manualForm").onsubmit = async e => {
    e.preventDefault();
    try {
      await api("/api/products/manual", { method: "POST", body: new FormData(e.target) });
      e.target.reset(); toast("Product added"); loadProducts();
    } catch (err) { toast(err.message); }
  };
  $("#libPost").onclick = () => {
    if (libSel.size > 6) return toast("A post takes at most 6 products");
    selPost = new Set(libSel); openForm("post"); location.hash = "#posts";
  };
  $("#libReel").onclick = () => {
    if (libSel.size !== 1) return toast("Select exactly one product for a reel");
    selReel = [...libSel][0]; openForm("reel"); location.hash = "#reels";
  };
  $("#libClear").onclick = () => { libSel.clear(); renderProducts(); };
}

async function loadProducts() {
  const before = new Set(PRODUCTS.map(p => p.id));
  PRODUCTS = await api("/api/products");
  const ids = new Set(PRODUCTS.map(p => p.id));
  selPost = new Set([...selPost].filter(id => ids.has(id)));
  libSel = new Set([...libSel].filter(id => ids.has(id)));
  if (selReel && !ids.has(selReel)) selReel = null;
  renderProducts();
  clearTimeout(loadProducts.t);
  if (PRODUCTS.some(p => p.analysis_status === "running")) loadProducts.t = setTimeout(loadProducts, 4000);
  return PRODUCTS.filter(p => before.size && !before.has(p.id));
}
// the capture window tells open app tabs a product arrived; also re-check when the tab regains focus
try {
  new BroadcastChannel("autoinsta").onmessage = async e => {
    if (e.data?.type !== "product") return;
    await loadProducts(); toast(`Added: ${e.data.name || "product"}`, 4000);
  };
} catch {}
window.addEventListener("focus", () => loadProducts().then(n => n.forEach(p => toast(`Added: ${p.name}`, 4000))).catch(() => {}));

function openForm(kind) {
  $(`#${kind}Form`).hidden = false; renderProducts();
  api("/api/brain/warm", { method: "POST" }).catch(() => {});
  $(`#${kind}Form`).scrollIntoView({ behavior: "smooth", block: "start" });
}
function productCard(p, selected) {
  const img = p.images[p.hero] || p.images[0];
  return `<div class="pc ${selected ? "sel" : ""}" data-id="${p.id}">
    <span class="tick">✓</span><button class="del" data-del title="Remove">✕</button>
    ${img ? `<img src="${media(img)}" loading="lazy">` : `<div class="noimg">images download when used</div>`}
    <div class="pi"><div class="pn" title="${esc(p.name)}">${esc(p.name)}</div>${anaChip(p)}
      <input data-f="short_name" value="${esc((p.short_name || "").replace(/\n/g, "\\n"))}" title="Name on the tag (\\n = new line)">
      <input data-f="price" value="${p.price ?? ""}" inputmode="decimal" title="Price (₹)">
      ${p.images.length > 1 ? `<input data-f="hero" type="number" min="1" max="${p.images.length}" value="${p.hero + 1}" title="Which photo to use (1-${p.images.length})">` : ""}
    </div></div>`;
}
function renderProducts() {
  const empty = `<div class="empty">No products yet. Go to <a href="#products">Products</a> and use the
    “Send to ShopToReel” button on a product page.</div>`;
  $("#postProducts").innerHTML = PRODUCTS.length ? PRODUCTS.map(p => productCard(p, selPost.has(p.id))).join("") : empty;
  $("#reelProducts").innerHTML = PRODUCTS.length ? PRODUCTS.map(p => productCard(p, selReel === p.id)).join("") : empty;
  $("#libProducts").innerHTML = PRODUCTS.length ? PRODUCTS.map(p => productCard(p, libSel.has(p.id))).join("")
    : `<div class="empty">Nothing saved yet. Use the Send to ShopToReel button above on any product page.</div>`;
  $("#prodCount").textContent = PRODUCTS.length ? `(${PRODUCTS.length})` : "";
  $("#navProdCount").textContent = PRODUCTS.length || "";
  $("#libBar").hidden = !libSel.size;
  $("#libSelCount").textContent = `${libSel.size} selected`;
  updateCosts();
}
function wireProductGrid(grid, onPick) {
  grid.addEventListener("click", async e => {
    const card = e.target.closest(".pc"); if (!card) return;
    if (e.target.closest("[data-del]")) {
      if (!confirm("Remove this product from the list?")) return;
      await api("/api/products/" + card.dataset.id, { method: "DELETE" }); return loadProducts();
    }
    if (e.target.closest("[data-ana]")) return openAnalysis(card.dataset.id);
    if (e.target.tagName === "INPUT") return;
    onPick(card.dataset.id); renderProducts();
  });
  grid.addEventListener("change", async e => {
    const inp = e.target.closest("input[data-f]"); if (!inp) return;
    const id = inp.closest(".pc").dataset.id, f = inp.dataset.f;
    let v = inp.value.trim();
    const body = f === "price" ? { price: parseFloat(v) || 0 } : f === "hero" ? { hero: Math.max(0, (parseInt(v) || 1) - 1) } : { short_name: v };
    await api("/api/products/" + id, { method: "PATCH", json: body });
    loadProducts();
  });
}

// ---------------- posts
function updateCosts() {
  const n = +$("#postCands").value;
  $("#postCost").textContent = `${selPost.size} selected · about ${inr(n * 0.025)} of Modal credit, 1–3 min`;
  const rt = REELPLAN ? { shots: REELPLAN.shots.length } : OPT.reel_types?.[reelType];
  if (rt) {
    const high = $("#reelQuality").value === "high";
    const per = ($("#reelRes").value === "720" ? 0.12 : 0.06) * (high ? 1.9 : 1);
    $("#reelCost").textContent = `${rt.shots} shots, about ${(rt.shots * 5 - (rt.shots - 1) * 0.5).toFixed(1)} s · about ${inr(rt.shots * per)} of Modal credit, ${high ? "8–12" : "4–8"} min`;
  }
}
function postBody() {
  return { product_ids: [...selPost], theme: $("#postTheme").value, title: $("#postTitle").value.trim(),
    notes: $("#postNotes").value.trim(), candidates: +$("#postCands").value, look: $("#postLook").value };
}
function checkPost() {
  if (!selPost.size) { toast("Pick at least one product"); return false; }
  if (selPost.size > 6) { toast("Pick at most 6 products"); return false; }
  return true;
}
async function createPost(plan = null) {
  if (!checkPost()) return;
  const btn = $("#postGo"); btn.disabled = true;
  try {
    const body = postBody();
    if (plan) { body.plan = plan; body.title = plan.title || body.title; }
    await api("/api/posts", { method: "POST", json: body });
    toast("Post started: it's the first tile below"); $("#postForm").hidden = true; $("#postPlanBox").hidden = true;
    POSTPLAN = null; selPost.clear(); loadItems();
    window.scrollTo({ top: 0, behavior: "smooth" });
  } catch (e) { toast(e.message); }
  btn.disabled = false;
}
const BRAIN_WAIT = `<p class="hint planning"><span class="spin"></span> The AI brain is looking at the product photos and
  planning the scene. The first call of a session starts the GPU, so it can take 2–3 minutes; later ones take under a minute.</p>`;
async function planPost() {
  if (!checkPost()) return;
  const box = $("#postPlanBox"), btn = $("#postPlan");
  box.hidden = false; box.innerHTML = BRAIN_WAIT; btn.disabled = true;
  box.scrollIntoView({ behavior: "smooth", block: "nearest" });
  try { POSTPLAN = await api("/api/plan/post", { method: "POST", json: postBody() }); renderPostPlan(); }
  catch (e) { box.innerHTML = `<p class="bad-t">Planning failed: ${esc(e.message)}</p>`; }
  btn.disabled = false;
}
function planSource(pl) {
  return pl.source === "ai" ? "" : `<div class="banner warn">The AI brain couldn't plan this, so a template was used.
    <small>${esc(pl.source)}</small></div>`;
}
function renderPostPlan() {
  const pl = POSTPLAN, prods = [...selPost].map(id => PRODUCTS.find(p => p.id === id)).filter(Boolean);
  $("#postPlanBox").innerHTML = `<h2>The AI's plan <small>edit anything, then create</small></h2>${planSource(pl)}
    ${pl.concept ? `<p class="concept">${esc(pl.concept)}</p>` : ""}
    ${pl.split_advice ? `<div class="banner warn">💡 ${esc(pl.split_advice)}</div>` : ""}
    <div class="row"><label>Title on the post<input id="ppTitle" value="${esc(pl.title || "")}"></label>
      ${pl.view ? `<label>View<input value="${esc(pl.view)}" disabled></label>` : ""}</div>
    ${pl.person ? `<p class="hint"><b>Person:</b> ${esc(pl.person)}</p>` : ""}
    <div class="plan-prods">${prods.map((p, k) => `<div class="plan-prod">
      <img src="${media(p.images[p.hero] || p.images[0])}">
      <div><label>Name on the tag<input data-pn="${k}" value="${esc(pl.short_names?.[k] || p.short_name.replace(/\n/g, " "))}"></label>
      <p class="hint">${esc(pl.placements?.[k] || "")}</p></div></div>`).join("")}</div>
    <details class="sub"><summary>Image prompt the AI wrote</summary><textarea id="ppPrompt" rows="8">${esc(pl.prompt)}</textarea></details>
    <div class="actions"><button class="primary" id="ppGo">Create post</button><button id="ppAgain">Plan again</button>
      <button id="ppClose">Close</button><span class="hint">${esc($("#postCost").textContent)}</span></div>`;
}
function postPlanClick(e) {
  const id = e.target.id;
  if (id === "ppGo") {
    const pl = { ...POSTPLAN, reviewed: true, title: $("#ppTitle").value.trim(), prompt: $("#ppPrompt").value.trim(),
      short_names: $$("[data-pn]").map(i => i.value.trim()) };
    createPost(pl);
  } else if (id === "ppAgain") planPost();
  else if (id === "ppClose") { $("#postPlanBox").hidden = true; POSTPLAN = null; }
}

// ---------------- reels
function renderReelTypes() {
  $("#reelTypes").innerHTML = Object.entries(OPT.reel_types).map(([k, t]) =>
    `<button data-k="${k}" class="${k === reelType ? "on" : ""}">${esc(t.label)}<small>${t.shots} shots</small></button>`).join("");
  $("#reelSetting").placeholder = OPT.reel_types[reelType].setting;
  updateCosts();
}
function reelBody() {
  return { product_id: selReel, reel_type: reelType, setting: $("#reelSetting").value.trim(), notes: $("#reelNotes").value.trim(),
    res: $("#reelRes").value, quality: $("#reelQuality").value, look: $("#reelLook").value,
    hook: $("#reelHook").value.trim(), card_sub: $("#reelSub").value.trim() };
}
async function createReel(plan = null) {
  if (!selReel) return toast("Pick a product");
  const btn = $("#reelGo"); btn.disabled = true;
  try {
    const body = reelBody();
    if (plan) { body.plan = plan; body.hook = plan.hook ?? body.hook; }
    await api("/api/reels", { method: "POST", json: body });
    toast("Reel started: it's the first tile below"); $("#reelForm").hidden = true; $("#reelPlanBox").hidden = true;
    REELPLAN = null; selReel = null; loadItems();
    window.scrollTo({ top: 0, behavior: "smooth" });
  } catch (e) { toast(e.message); }
  btn.disabled = false;
}
async function planReel() {
  if (!selReel) return toast("Pick a product");
  const box = $("#reelPlanBox"), btn = $("#reelPlan");
  box.hidden = false; box.innerHTML = BRAIN_WAIT; btn.disabled = true;
  box.scrollIntoView({ behavior: "smooth", block: "nearest" });
  try { REELPLAN = await api("/api/plan/reel", { method: "POST", json: reelBody() }); renderReelPlan(); updateCosts(); }
  catch (e) { box.innerHTML = `<p class="bad-t">Planning failed: ${esc(e.message)}</p>`; }
  btn.disabled = false;
}
function renderReelPlan() {
  const pl = REELPLAN;
  $("#reelPlanBox").innerHTML = `<h2>The AI's shot plan <small>edit anything, then create</small></h2>${planSource(pl)}
    ${pl.concept ? `<p class="concept">${esc(pl.concept)}</p>` : ""}
    <div class="row"><label>Title<input id="rpTitle" value="${esc(pl.title || "")}"></label>
      <label>Opening text <small>(empty = none)</small><input id="rpHook" value="${esc($("#reelHook").value.trim() || pl.hook || "")}"></label></div>
    <div class="kv plan-kv">${pl.story ? `<span class="k">Story</span><span>${esc(pl.story)}</span>` : ""}
      ${pl.setting ? `<span class="k">Where</span><span>${esc(pl.setting)}</span>` : ""}
      <span class="k">Person</span><span>${esc(pl.person || "nobody")}</span></div>
    <div class="shots">${pl.shots.map((sh, k) => `<div class="shot">
      <div class="shot-h"><b>Shot ${k + 1}</b> <span class="hint">${esc([sh.purpose, sh.framing].filter(x => x && !/^shot\s*\d+$/i.test(x.trim())).join(" · "))}</span>
        <label class="inline"><input type="checkbox" data-sp="${k}" ${sh.people ? "checked" : ""}> a person is in it</label></div>
      <label>Opening frame (image prompt)<textarea data-sf="${k}" rows="4">${esc(sh.scene || sh.frame)}</textarea></label>
      <label>What happens in 5 seconds (video prompt)<textarea data-sm="${k}" rows="3">${esc(sh.action || sh.motion)}</textarea></label>
    </div>`).join("")}</div>
    <p class="hint">The ${$("#reelLook").value === "real" ? "Real (phone video)" : "Polished"} look wording is added to every prompt when you create.</p>
    <div class="actions"><button class="primary" id="rpGo">Create reel</button><button id="rpAgain">Plan again</button>
      <button id="rpClose">Close</button><span class="hint">${esc($("#reelCost").textContent)}</span></div>`;
}
function reelPlanClick(e) {
  const id = e.target.id;
  if (id === "rpGo") {
    const shots = REELPLAN.shots.map((sh, k) => {
      const scene = $(`[data-sf="${k}"]`).value.trim(), action = $(`[data-sm="${k}"]`).value.trim();
      const people = $(`[data-sp="${k}"]`).checked;
      return { ...sh, scene, action, people, frame: scene, motion: action };
    });
    createReel({ ...REELPLAN, reviewed: true, title: $("#rpTitle").value.trim(), hook: $("#rpHook").value.trim(), shots });
  } else if (id === "rpAgain") planReel();
  else if (id === "rpClose") { $("#reelPlanBox").hidden = true; REELPLAN = null; updateCosts(); }
}

// ---------------- items, jobs, gallery
async function loadItems() {
  ITEMS = await api("/api/items");
  renderJobs(); renderGallery();
  const busy = ITEMS.some(i => i.status === "running" || i.status === "queued" || i.ig_status === "publishing");
  clearTimeout(loadItems.t); loadItems.t = setTimeout(loadItems, busy ? 2500 : 15000);
  if (!$("#viewer").hidden && VIEW) { const fresh = ITEMS.find(i => i.id === VIEW.id); if (fresh && fresh.updated_at !== VIEW.updated_at) openItem(VIEW.id, true); }
}
function statusBadge(i) {
  if (i.ig_status) return `<span class="badge ${i.ig_status}">${i.ig_status === "scheduled" ? "scheduled " + new Date(i.ig_scheduled_at).toLocaleString([], { dateStyle: "short", timeStyle: "short" }) : i.ig_status}</span>`;
  return `<span class="badge ${i.status}">${i.status}</span>`;
}
function tile(i, withInfo = false) {
  const busy = i.status === "running" || i.status === "queued";
  return `<div class="gi" data-open="${i.id}">
    ${i.thumb ? `<img src="${media(i.thumb)}?v=${encodeURIComponent(i.updated_at)}" loading="lazy">` :
      `<div class="wait">${i.status === "failed" ? "⚠ Failed<br><small>" + esc(i.error).slice(0, 120) + "</small>" : esc(i.step)}</div>`}
    ${i.kind === "reel" ? `<span class="ic">▶</span>` : ""}
    ${i.ig_status || i.status !== "ready" ? `<span class="st">${statusBadge(i)}</span>` : ""}
    ${busy ? `<div class="bar tilebar"><i style="width:${i.progress}%"></i></div>` : ""}
    ${i.status === "failed" ? `<button class="tile-retry" data-retry="${i.id}">Retry</button>` : ""}
    ${withInfo ? `<div class="cap">${esc(i.title)}</div>` : ""}
  </div>`;
}
function renderJobs() {
  for (const [kind, el, label] of [["post", "#postList", "post"], ["reel", "#reelList", "reel"]]) {
    const list = ITEMS.filter(i => i.kind === kind);
    $(el).innerHTML = list.length ? list.map(i => tile(i, true)).join("")
      : `<div class="empty">No ${label}s yet. Click <b>+ New ${label}</b> to make your first one.</div>`;
  }
}
function renderGallery() {
  const list = ITEMS.filter(i => gFilter === "all" || i.kind === gFilter || i.ig_status === gFilter);
  $("#gGrid").innerHTML = list.length ? list.map(i => tile(i)).join("") : `<div class="empty">Nothing here yet.</div>`;
  $("#gStats").innerHTML = `<span><b>${ITEMS.filter(i => i.kind === "post").length}</b> posts</span>
    <span><b>${ITEMS.filter(i => i.kind === "reel").length}</b> reels</span>
    <span><b>${ITEMS.filter(i => i.ig_status === "scheduled").length}</b> scheduled</span>
    <span><b>${ITEMS.filter(i => i.ig_status === "posted").length}</b> posted</span>`;
}

// ---------------- viewer
let VIEW = null, PIN = null;
async function pinClick(e) {
  if (PIN === null || !VIEW || e.target.tagName !== "IMG") return;
  const r = e.target.getBoundingClientRect();
  const point = { i: PIN, x: (e.clientX - r.left) / r.width, y: (e.clientY - r.top) / r.height };
  PIN = null; $("#vMedia").style.cursor = "";
  try {
    toast("Moving the tag…");
    await api(`/api/items/${VIEW.id}`, { method: "PATCH", json: { point } });
    await loadItems(); openItem(VIEW.id, true); toast("Tag moved");
  } catch (err) { toast(err.message); }
}
async function openItem(id, refresh = false) {
  const i = await api("/api/items/" + id);
  VIEW = i;
  const v = $("#viewer"); v.hidden = false;
  const ver = "?v=" + encodeURIComponent(i.updated_at);
  if (!refresh || !$("#vMedia").dataset.src || $("#vMedia").dataset.src !== i.media + ver) {
    $("#vMedia").dataset.src = i.media + ver;
    $("#vMedia").innerHTML = !i.media ? `<div class="hint" style="color:#aaa;padding:40px">${esc(i.step)} · ${i.progress}%</div>`
      : i.kind === "reel" ? `<video src="${media(i.media)}${ver}" controls autoplay loop playsinline></video>`
      : `<img src="${media(i.media)}${ver}">`;
  }
  const ready = i.status === "ready";
  const local = d => d ? new Date(d).toLocaleString() : "";
  const nowPlus = new Date(Date.now() + 3600e3); nowPlus.setMinutes(0, 0, 0);
  const dtDefault = new Date(nowPlus - nowPlus.getTimezoneOffset() * 60e3).toISOString().slice(0, 16);
  $("#vSide").innerHTML = `
    <h3>${esc(i.title)}</h3>
    <div>${statusBadge(i)} <span class="hint">${i.kind} · ${local(i.created_at)}${i.cost_usd ? " · " + inr(i.cost_usd) + " Modal" : ""}</span></div>
    ${i.status === "failed" ? `<p class="bad-t">${esc(i.error)}</p><button data-retry="${i.id}">Retry</button>` : ""}
    ${!ready && i.status !== "failed" ? `<div class="bar"><i style="width:${i.progress}%"></i></div><p class="hint">${esc(i.step)}</p>` : ""}
    ${i.kind === "post" && i.candidates.length > 1 ? `<div class="sect"><b>Options</b> <span class="hint">pick the best</span>
      <div class="opts">${i.candidates.map(c => `<img src="${media(c.final)}${ver}" data-pick="${esc(c.final)}" class="${c.final === i.media ? "on" : ""}">`).join("")}</div></div>` : ""}
    ${i.kind === "post" && ready ? `<div class="sect"><b>Tags</b> <span class="hint">edit, then Redraw (no GPU)</span>
      <label>Title<input id="vTitle" value="${esc(i.title)}"></label>
      ${i.products.map((p, k) => `<div class="tagedit"><input data-tn="${k}" value="${esc(p.short_name.replace(/\n/g, "\\n"))}"><input data-tp="${k}" value="${p.price ?? ""}"><button data-pin="${k}" title="Arrow points to the wrong spot? Click this, then click the product in the image">📍</button></div>`).join("")}
      <p class="hint" id="pinHint">${PIN !== null ? `Now click the <b>${esc(i.products[PIN].short_name)}</b> in the image` : "📍 = click, then click the product in the image to move its tag and arrow"}</p>
      <button id="vRedraw">Redraw</button></div>` : ""}
    ${ready ? `<div class="sect"><b>Caption</b><textarea id="vCaption">${esc(i.caption)}</textarea>
      <div class="actions"><button id="vSaveCap">Save caption</button><a class="btn" href="${media(i.media)}" download>Download</a></div></div>
    <div class="sect"><b>Instagram</b>
      ${i.ig_status === "posted" ? `<p class="ok-t">Posted ✓ ${i.ig_permalink ? `<a href="${esc(i.ig_permalink)}" target="_blank">View on Instagram ↗</a>` : ""}</p>`
        : i.ig_status === "publishing" ? `<p class="hint">Publishing… Instagram processes reels for a minute or two.</p>`
        : i.ig_status === "scheduled" ? `<p>Scheduled for <b>${local(i.ig_scheduled_at)}</b>. Keep this app running then.</p><button id="vUnsched">Cancel schedule</button>`
        : `${i.ig_status === "failed" ? `<p class="bad-t">${esc(i.ig_error)}</p>` : ""}
           <div class="actions"><button class="primary" id="vPostNow">Post now</button></div>
           <div class="actions"><input type="datetime-local" id="vWhen" value="${dtDefault}" style="width:auto"><button id="vSched">Schedule</button></div>`}
    </div>` : ""}
    ${planSection(i)}
    <div class="sect"><details><summary class="hint">Details & log</summary>
      ${i.products.map(p => `<div class="hint">• <a href="${esc(p.url)}" target="_blank">${esc(p.name)}</a> ₹${p.price ?? "?"}</div>`).join("")}
      <pre class="log small-log">${esc(i.log)}</pre></details></div>
    <div class="actions"><button class="danger" id="vDelete">Delete</button></div>`;
}
function closeViewer() { $("#viewer").hidden = true; VIEW = null; PIN = null; $("#vMedia").innerHTML = ""; $("#vMedia").dataset.src = ""; }

async function viewerClick(e) {
  const t = e.target, i = VIEW; if (!i) return;
  if (t.dataset.pin !== undefined) {
    PIN = +t.dataset.pin; $("#pinHint").innerHTML = `Now click the <b>${esc(i.products[PIN].short_name)}</b> in the image`;
    $("#vMedia").style.cursor = "crosshair"; return;
  }
  try {
    if (t.dataset.pick) { await api(`/api/items/${i.id}`, { method: "PATCH", json: { media: t.dataset.pick } }); toast("Option chosen"); }
    else if (t.id === "vRedraw") {
      t.disabled = true; t.textContent = "Redrawing…";
      await api(`/api/items/${i.id}`, { method: "PATCH", json: { title: $("#vTitle").value,
        products: i.products.map((p, k) => ({ short_name: $(`[data-tn="${k}"]`).value, price: parseFloat($(`[data-tp="${k}"]`).value) || null })) } });
      toast("Redrawn");
    }
    else if (t.id === "vSaveCap") { await api(`/api/items/${i.id}`, { method: "PATCH", json: { caption: $("#vCaption").value } }); toast("Caption saved"); }
    else if (t.id === "vPostNow") {
      if (!confirm("Post this to Instagram now?")) return;
      await api(`/api/items/${i.id}`, { method: "PATCH", json: { caption: $("#vCaption").value } });
      await api(`/api/items/${i.id}/publish`, { method: "POST", json: {} }); toast("Publishing…");
    }
    else if (t.id === "vSched") {
      const v = $("#vWhen").value; if (!v) return toast("Pick a time");
      await api(`/api/items/${i.id}`, { method: "PATCH", json: { caption: $("#vCaption").value } });
      await api(`/api/items/${i.id}/publish`, { method: "POST", json: { when: new Date(v).toISOString() } }); toast("Scheduled");
    }
    else if (t.id === "vUnsched") { await api(`/api/items/${i.id}/unschedule`, { method: "POST" }); toast("Schedule cancelled"); }
    else if (t.id === "vDelete") {
      if (!confirm("Delete this from the gallery? The files are removed from this computer.")) return;
      await api(`/api/items/${i.id}`, { method: "DELETE" }); closeViewer(); toast("Deleted"); return loadItems();
    }
    else if (t.dataset.retry) { await api(`/api/items/${t.dataset.retry}/retry`, { method: "POST" }); toast("Retrying"); }
    else return;
    await loadItems(); if (VIEW) openItem(i.id, true);
  } catch (err) { toast(err.message, 6000); }
}

// ---------------- setup
const SKEYS = ["gemini_key", "gemini_model", "ai_provider", "brand_pill", "brand_badge", "brand_color1", "brand_color2", "hashtags", "ig_app_id", "ig_app_secret", "ig_config_id", "ig_api_version"];
async function loadSetup() {
  const q = new URLSearchParams(location.hash.split("?")[1] || "");
  if (q.get("ig")) {
    const b = $("#setupBanner"); b.hidden = false;
    b.textContent = q.get("ig").startsWith("connected:") ? `Instagram connected: @${q.get("ig").slice(10)}` : `Instagram: ${q.get("ig")}`;
    history.replaceState(null, "", "#setup");
  }
  const s = await api("/api/setup");
  for (const k of SKEYS) { const el = $("#s_" + k); if (el && document.activeElement !== el) el.value = s.settings[k] || (el.type === "color" || el.tagName === "SELECT" ? (el.tagName === "SELECT" ? el.options[0].value : el.value) : ""); }
  $("#s_ig_ai_label").checked = s.settings.ig_ai_label === "1";
  api("/api/ig/redirect-uri").then(r => $("#igRedirect").textContent = r.uri || r.error);
  // instagram
  $("#igStatus").innerHTML = "Checking…";
  api("/api/ig/account").then(r => {
    $("#igConnectedActions").hidden = !r.ok;
    $("#igSetupBox").open = !r.ok;
    if (r.ok) {
      const a = r.account;
      $("#igStatus").innerHTML = `<span class="k">Status</span><span class="ok-t">Connected</span>
        <span class="k">Account</span><span>@${esc(a.username)} (${esc(a.account_type || "")})</span>
        <span class="k">Followers / posts</span><span>${a.followers_count ?? "?"} / ${a.media_count ?? "?"}</span>
        <span class="k">Token expires</span><span>${s.ig.expires ? new Date(s.ig.expires + "Z").toLocaleDateString() + " (refreshed automatically)" : "unknown — use Refresh token"}</span>`;
      setProfile(a);
    } else {
      $("#igStatus").innerHTML = `<span class="k">Status</span><span class="bad-t">${s.ig.connected ? "Token not working: " + esc(r.error) : "Not connected"}</span>`;
    }
  });
  // modal
  $("#modalStatus").innerHTML = "Checking…";
  api("/api/modal/status").then(m => {
    $("#modalStatus").innerHTML = `
      <span class="k">Account</span><span class="${m.token ? "ok-t" : "bad-t"}">${m.token ? "Connected (" + esc(m.token_source) + ")" : "Not connected: add a token below"}</span>
      <span class="k">Workspace</span><span>${esc(m.workspace || "?")}</span>
      <span class="k">App “auto-insta”</span><span class="${m.deployed ? "ok-t" : "bad-t"}">${m.deployed ? "Deployed" : "Not deployed: click Redeploy"}</span>
      <span class="k">Public endpoint</span><span>${esc(m.web_url || "–")}</span>
      <span class="k">Models</span><span><a href="#models">See what's installed →</a></span>
      ${m.error ? `<span class="k">Note</span><span class="bad-t">${esc(m.error)}</span>` : ""}`;
    $("#modalTokenBox").open = !m.token;
  });
  $("#modalBilling").innerHTML = `<span class="hint">Loading this month's bill…</span>`;
  api("/api/modal/billing").then(b => {
    if (b.error) { $("#modalBilling").innerHTML = `<span class="hint">Billing: ${esc(b.error)}</span>`; return; }
    const metered = +b.metered_cost, credits = -(+b.adjustments?.credits || 0), billed = +b.billed_cost;
    const pct = Math.min(100, metered / s.free_usd * 100);
    $("#modalBilling").innerHTML = `<b>This month</b> <span class="hint">(from Modal)</span>
      <div class="meter"><i style="width:${pct}%"></i></div>
      <div class="kv"><span class="k">Used</span><span>$${metered.toFixed(2)} (${inr(metered)}) of the $${s.free_usd} monthly free credit</span>
      <span class="k">Credits applied</span><span>$${credits.toFixed(2)}</span>
      <span class="k">Billed to card</span><span class="${billed > 0 ? "bad-t" : "ok-t"}">$${billed.toFixed(2)}</span>
      <span class="k">This app's estimate</span><span>$${s.local_month_usd.toFixed(2)} (${inr(s.local_month_usd)}) · ${s.counts.posts} posts, ${s.counts.reels} reels made</span></div>`;
  });
}
function setProfile(a) {
  $("#gName").textContent = "@" + a.username;
  $("#gSub").textContent = "Connected · " + (a.followers_count ?? "?") + " followers on Instagram";
  if (a.profile_picture_url) $("#gAvatar").innerHTML = `<img src="${esc(a.profile_picture_url)}">`;
  $("#navFoot").textContent = "Instagram: @" + a.username;
}
async function saveSettings(keys) {
  const v = {}; for (const k of keys) v[k] = $("#s_" + k).value;
  await api("/api/settings", { method: "POST", json: v }); toast("Saved");
}

// ---------------- product analysis ("What the AI sees")
function anaChip(p) {
  const st = p.analysis_status || "", a = p.analysis || {};
  if (st === "running") return `<button class="chip busy" data-ana title="The AI is analysing this product">AI looking…</button>`;
  if (st.startsWith("error")) return `<button class="chip bad" data-ana title="${esc(st)}">AI: failed, open</button>`;
  if (a.category) return `<button class="chip" data-ana title="What the AI sees: click to check or edit">${esc(a.category)}${st === "edited" ? " ✎" : ""} · ${esc(a.what_it_is || "")}</button>`;
  return `<button class="chip dim" data-ana>Not analysed yet</button>`;
}
const ANA_FIELDS = [
  ["category", "Category"], ["what_it_is", "What it is (short)"], ["material_colour", "Material and colour"],
  ["scale", "Size class"], ["size_hint", "Real size"], ["usage", "How it's used"], ["human", "Body part / person needed"],
  ["where_it_belongs", "Where it belongs"], ["key_features", "Features to show"], ["best_shots", "Best shots"],
  ["avoid", "Avoid"], ["audience", "Who buys it"]];
let ANA_ID = null;
function openAnalysis(id) {
  const p = PRODUCTS.find(x => x.id === id); if (!p) return;
  ANA_ID = id;
  const a = p.analysis || {}, st = p.analysis_status || "";
  const known = new Set(ANA_FIELDS.map(f => f[0]));
  const fields = [...ANA_FIELDS, ...Object.keys(a).filter(k => !known.has(k) && typeof a[k] !== "number" && typeof a[k] !== "boolean").map(k => [k, k.replace(/_/g, " ")])];
  $("#anaBody").innerHTML = `<h2>What the AI sees</h2>
    <div class="ana-top"><img src="${media(p.images[p.hero] || p.images[0])}"><div><b>${esc(p.name)}</b>
      <p class="hint">${st === "running" ? "The AI is analysing it now…" : st.startsWith("error") ? `<span class="bad-t">${esc(st)}</span>`
        : st === "edited" ? "Edited by you: the AI uses your version for every post and reel."
        : a.category ? "Fix anything that's wrong: the planner uses this for every post and reel of this product." : "Not analysed yet."}</p></div></div>
    ${a.category ? `<div class="ana-grid">${fields.map(([k, l]) => {
      const v = a[k];
      return Array.isArray(v)
        ? `<label>${esc(l)} <small>(one per line)</small><textarea data-ak="${k}" data-arr rows="${Math.max(2, v.length)}">${esc(v.join("\n"))}</textarea></label>`
        : `<label>${esc(l)}<input data-ak="${k}" value="${esc(v ?? "")}"></label>`;
    }).join("")}</div>` : ""}
    <div class="actions">${a.category ? `<button class="primary" id="anaSave">Save</button>` : ""}
      <button id="anaRedo">${a.category ? "Analyse again" : "Analyse now"}</button><button data-close-ana>Close</button></div>`;
  $("#anaBox").hidden = false;
}
function wireAnalysis() {
  $("#anaBox").onclick = async e => {
    if (e.target.id === "anaBox" || e.target.closest("[data-close-ana]")) { $("#anaBox").hidden = true; return; }
    const p = PRODUCTS.find(x => x.id === ANA_ID); if (!p) return;
    try {
      if (e.target.id === "anaSave") {
        const a = { ...(p.analysis || {}) };
        $$("[data-ak]").forEach(el => { a[el.dataset.ak] = el.dataset.arr !== undefined ? el.value.split("\n").map(x => x.trim()).filter(Boolean) : el.value.trim(); });
        await api("/api/products/" + p.id, { method: "PATCH", json: { analysis: a } });
        toast("Saved: the AI will use your version"); $("#anaBox").hidden = true; loadProducts();
      } else if (e.target.id === "anaRedo") {
        if (p.analysis_status === "edited" && !confirm("Replace your edited version with a fresh AI analysis?")) return;
        await api(`/api/products/${p.id}/analyze`, { method: "POST" });
        toast("Analysing… the chip updates when it's done (up to 3 min if the GPU is asleep)", 5000);
        $("#anaBox").hidden = true; loadProducts();
      }
    } catch (err) { toast(err.message, 6000); }
  };
}

// ---------------- the AI plan in the viewer
function planSection(i) {
  const pl = i.plan; if (!pl || !(pl.concept || pl.shots || pl.prompt)) return "";
  const body = pl.shots ? pl.shots.map((sh, k) => `<div class="hint"><b>Shot ${k + 1}${sh.people ? " · person" : ""}:</b> ${esc(sh.scene || sh.frame)}<br><i>${esc(sh.action || sh.motion)}</i></div>`).join("")
    : `<div class="hint">${esc(pl.prompt)}</div>`;
  return `<div class="sect"><details><summary><b>AI plan</b> <span class="hint">${esc(pl.source === "ai" ? (pl.concept || "") : "template")}</span></summary>
    ${pl.split_advice ? `<p class="hint">💡 ${esc(pl.split_advice)}</p>` : ""}${pl.person ? `<p class="hint">Person: ${esc(pl.person)}</p>` : ""}${body}</details></div>`;
}

// ---------------- models page
function renderModelLine() {
  const m = OPT.models || {};
  const brain = OPT.ai_provider === "gemini" ? "Gemini" : m.brain;
  $$("[data-models]").forEach(el => el.innerHTML = `🧠 ${esc(brain)} plans it · 🖼 ${esc(m.image)} · 🎬 ${esc(m.video)} <a href="#models">Change</a>`);
}
let MODELS_STATE = null;
const fmtGB = g => (g >= 10 ? g.toFixed(0) : g.toFixed(1)) + " GB";
async function loadModels() {
  if (!MODELS_STATE) $("#modelsRoles").innerHTML = `<div class="card"><p class="hint"><span class="spin"></span> Reading your Modal account…</p></div>`;
  let m;
  try { m = await api("/api/models"); } catch (e) { $("#modelsError").hidden = false; $("#modelsError").textContent = e.message; return; }
  MODELS_STATE = m;
  $("#modelsError").hidden = !m.error; $("#modelsError").textContent = m.error ? "Couldn't read your Modal volume: " + m.error : "";
  const usd = (s, gpu) => s * (m.gpu_table[gpu]?.usd_hr || 0) / 3600;
  const pf = m.plan_facts, gib = m.total_gb / 1.0737;
  $("#modelsPlan").innerHTML = `<h2>Storage & plan</h2>
    <div class="kv"><span class="k">Models volume</span><span><b>${fmtGB(m.total_gb)}</b> on your Modal${m.other_gb > 0.05 ? ` (${fmtGB(m.other_gb)} of it isn't from this catalog)` : ""}
      · about $${(gib * pf.volume_usd_per_gib_month).toFixed(2)}/month at $${pf.volume_usd_per_gib_month}/GiB</span>
    <span class="k">This month</span><span id="mBill" class="hint">loading Modal's bill…</span>
    <span class="k">Plans</span><span>${pf.plans.map(p => `<b>${esc(p.name)}</b> ${esc(p.price)}, $${p.credit_usd} credit/month${p.gpu_concurrency ? `, up to ${p.gpu_concurrency} GPUs at once` : ""}`).join(" · ")}</span>
    <span class="k">GPU prices</span><span class="gpu-list">${Object.entries(m.gpu_table).map(([g, v]) => `<span>${g} <small>${v.vram} GB · $${v.usd_hr}/hr</small></span>`).join("")}</span></div>
    <p class="hint">Plan limits and prices are from <a href="${esc(pf.url)}" target="_blank">modal.com/pricing</a>, checked ${esc(pf.checked)}; Modal doesn't report them live. ${esc(pf.volume_note)}</p>`;
  api("/api/modal/billing").then(b => {
    const el = $("#mBill"); if (!el) return;
    if (b.error) { el.textContent = b.error; return; }
    const used = +b.metered_cost, credit = pf.plans[0].credit_usd;
    el.className = ""; el.innerHTML = `$${used.toFixed(2)} used of the $${credit} free credit <div class="meter"><i style="width:${Math.min(100, used / credit * 100)}%"></i></div>`;
  }).catch(() => {});
  const installing = m.models.some(x => x.state === "installing");
  $("#modelsRoles").innerHTML = Object.entries(m.roles).map(([role, label]) => `<div class="card"><h2>${esc(label)}</h2>
    <div class="mgrid">${m.models.filter(x => x.role === role).map(x => {
      const gpu = x.selected ? m.gpu[role] : x.gpu, pr = x.progress || {};
      const pct = pr.total ? Math.min(100, pr.done / pr.total * 100) : 0;
      const state = x.state === "installed" ? `<span class="ok-t">✓ Installed</span>`
        : x.state === "installing" ? `<span class="warn-t">Downloading ${pr.of ? `file ${pr.file + 1 > pr.of ? pr.of : pr.file + 1} of ${pr.of}` : ""}…</span>
            <div class="bar"><i style="width:${pct}%"></i></div><small class="hint">${fmtGB((pr.done || 0) / 1e9)} of ${fmtGB((pr.total || 0) / 1e9)}</small>`
        : x.state === "partial" ? `<span class="warn-t">Needs ${fmtGB(Math.max(0.1, x.gb - x.have_gb))} more</span> <small class="hint">(shares files with an installed model)</small>`
        : `<span class="hint">Not installed · ${fmtGB(x.gb)}</span>`;
      const err = pr.state === "error" && pr.error ? `<p class="bad-t small">Last download failed: ${esc(pr.error)}</p>` : "";
      return `<div class="mcard ${x.selected ? "on" : ""}">
        <div class="mh"><b>${esc(x.name)}</b>${x.selected ? `<span class="badge ready">in use</span>` : ""}${x.default ? `<span class="badge">recommended</span>` : ""}</div>
        <p class="hint">${esc(x.about)}</p>
        <div class="mfacts"><span>${fmtGB(x.gb)}</span><span>${x.vram} GB VRAM</span><span>~${Math.round(x.per_job_s)} s/job on ${esc(gpu)} ≈ ${inr(usd(x.per_job_s, gpu))}</span>
          <span class="${x.commercial ? "" : "bad-t"}">${esc(x.licence)}${x.commercial ? "" : " (not for commercial use)"}</span></div>
        <div class="mstate">${state}</div>${err}
        <div class="actions">
          ${x.selected ? `<label class="inline">GPU <select data-gpu="${role}">${x.gpus.map(g => `<option ${g === gpu ? "selected" : ""} value="${g}">${g} · $${m.gpu_table[g]?.usd_hr}/hr</option>`).join("")}</select></label>`
            : `<button class="primary" data-use="${x.id}" ${x.state === "installed" ? "" : "disabled title='Install it first'"}>Use this</button>`}
          ${x.state === "missing" || x.state === "partial" ? `<button data-install="${x.id}">Install (${fmtGB(x.state === "partial" ? Math.max(0.1, x.gb - x.have_gb) : x.gb)})</button>` : ""}
          ${(x.state === "installed" || x.state === "partial") ? `<button class="danger-l" data-remove="${x.id}" ${x.selected ? "disabled title='Pick another model for this job first'" : ""}>Remove</button>` : ""}
        </div></div>`;
    }).join("")}</div></div>`).join("");
  $("#modelsAddons").innerHTML = m.addons.map(a => `<span class="k">${esc(a.name)}</span><span>${esc(a.about)} <small class="hint">(${esc(a.where)})</small></span>`).join("");
  clearTimeout(loadModels.t);
  if (installing && location.hash.startsWith("#models")) loadModels.t = setTimeout(loadModels, 4000);
}
function wireModels() {
  $("#modelsRefresh").onclick = loadModels;
  $("#modelsRoles").onclick = async e => {
    const b = e.target.closest("button"); if (!b || b.disabled) return;
    const m = MODELS_STATE.models.find(x => x.id === (b.dataset.use || b.dataset.install || b.dataset.remove));
    if (!m) return;
    try {
      if (b.dataset.use) {
        await api("/api/models/select", { method: "POST", json: { role: m.role, model: m.id } });
        toast(`${m.name} is now used for this job`);
      } else if (b.dataset.install) {
        b.disabled = true; b.textContent = "Starting…";
        await api(`/api/models/${m.id}/install`, { method: "POST" });
        toast(`Downloading ${m.name} into your Modal volume. This runs on Modal, you can close this page.`, 6000);
      } else if (b.dataset.remove) {
        if (!confirm(`Delete ${m.name} (${fmtGB(m.have_gb)}) from your Modal volume?\n\nThis can't be undone: using it again means downloading it again. Files that another installed model also uses are kept.`)) return;
        const r = await api(`/api/models/${m.id}`, { method: "DELETE" });
        toast(`Removed ${r.removed.length} file(s)`);
      }
      OPT = await api("/api/options"); renderModelLine(); loadModels();
    } catch (err) { toast(err.message, 6000); loadModels(); }
  };
  $("#modelsRoles").onchange = async e => {
    const s = e.target.closest("[data-gpu]"); if (!s) return;
    try { await api("/api/models/select", { method: "POST", json: { role: s.dataset.gpu, gpu: s.value } }); toast(`Now runs on ${s.value}`); loadModels(); }
    catch (err) { toast(err.message, 6000); }
  };
}

// ---------------- first-run setup wizard
const WIZ = ["Welcome", "Modal account", "GPU & models", "Instagram", "Brand"];
let wizStep = 0;
async function maybeWizard() {
  if (localStorage.getItem("wizardDone")) return;
  try {
    const m = await api("/api/modal/status");
    if (!m.token || !m.deployed) openWizard(m.token ? 2 : 0);
  } catch {}
}
function openWizard(step = 0) { wizStep = step; $("#wizard").hidden = false; renderWizard(); }
function closeWizard() { $("#wizard").hidden = true; clearTimeout(renderWizard.t); }
async function renderWizard() {
  clearTimeout(renderWizard.t);
  $("#wizSteps").innerHTML = WIZ.map((w, k) => `<span class="${k === wizStep ? "on" : k < wizStep ? "done" : ""}">${k < wizStep ? "✓" : k + 1}. ${w}</span>`).join("");
  $("#wizBack").style.visibility = wizStep ? "visible" : "hidden";
  $("#wizNext").textContent = wizStep === WIZ.length - 1 ? "Finish" : "Next";
  const body = $("#wizBody");
  if (wizStep === 0) {
    body.innerHTML = `<h1>Welcome to ShopToReel</h1>
      <p>Paste product links, and ShopToReel makes Instagram posts and reels for you: an AI looks at each product,
        plans the scene (skincare being applied, jewellery being worn, furniture in the right room), writes the prompts,
        makes the images and video on a GPU, checks them, and can post to your Instagram.</p>
      <h3>What you need</h3>
      <ul><li>A free <a href="https://modal.com/signup" target="_blank">Modal</a> account: the GPU that does the work runs there, on your own account.</li>
        <li>Optional: an Instagram professional (business or creator) account, to post straight from the app.</li></ul>
      <h3>What it costs</h3>
      <p class="hint">Modal's Starter plan includes $30 of free credit every month. With the recommended models a post costs
        roughly ₹2–5 and a reel roughly ₹10–25 of that credit, so the free credit covers a lot of content. The one-time
        model download (about 60 GB) takes 15–25 minutes and costs a few cents.</p>`;
  } else if (wizStep === 1) {
    body.innerHTML = `<h1>Connect your Modal account</h1><div id="wzModal" class="kv hint">Checking…</div>
      <ol><li>Sign in at <a href="https://modal.com" target="_blank">modal.com</a> (or sign up, it's free).</li>
        <li>Open <a href="https://modal.com/settings/tokens" target="_blank">Settings → API tokens</a> and click <b>New token</b>.</li>
        <li>Paste the two parts here:</li></ol>
      <div class="row"><label>Token ID<input id="wzTokId" placeholder="ak-…"></label><label>Token secret<input id="wzTokSec" type="password" placeholder="as-…"></label></div>
      <div class="actions"><button class="primary" id="wzTokSave">Test & save</button><span class="hint" id="wzTokMsg"></span></div>`;
    api("/api/modal/status").then(m => {
      const el = $("#wzModal"); if (!el) return;
      el.innerHTML = m.token ? `<span class="k">Status</span><span class="ok-t">Connected (${esc(m.token_source)})${m.workspace ? " · workspace " + esc(m.workspace) : ""}</span>`
        : `<span class="k">Status</span><span class="bad-t">Not connected yet</span>`;
    });
  } else if (wizStep === 2) {
    body.innerHTML = `<h1>Set up the GPU and the models</h1>
      <p class="hint">Step 1 puts the ShopToReel GPU app on your Modal account. Step 2 downloads the AI models into your
        Modal storage (once). You can change models later on the Models page.</p>
      <div class="card"><h2><b>1</b> GPU app <span id="wzDep" class="hint">checking…</span></h2>
        <div class="actions"><button id="wzDeploy">Deploy to my Modal</button></div><pre class="log small-log" id="wzLog" hidden></pre></div>
      <div class="card"><h2><b>2</b> Models <span id="wzModSum" class="hint"></span></h2><div id="wzModels" class="hint">Checking…</div>
        <div class="actions"><button class="primary" id="wzInstall" hidden>Install everything missing</button></div></div>`;
    api("/api/modal/status").then(m => {
      const el = $("#wzDep"); if (!el) return;
      el.innerHTML = m.deployed ? `<span class="ok-t">✓ deployed</span>` : `<span class="bad-t">not deployed yet</span>`;
      $("#wzDeploy").textContent = m.deployed ? "Redeploy" : "Deploy to my Modal";
    });
    wizModels();
  } else if (wizStep === 3) {
    const r = await api("/api/ig/account").catch(() => ({ ok: false }));
    body.innerHTML = `<h1>Connect Instagram <small class="hint">(optional)</small></h1>
      ${r.ok ? `<p class="ok-t">Connected as @${esc(r.account.username)} ✓</p>` : `<p>To post from the app you need an Instagram professional account and a small
        Meta app of your own (you are its admin, so no review by Meta is needed). The Setup page walks you through it step by step.</p>
        <p class="hint">You can skip this: posts and reels can always be downloaded and posted by hand.</p>
        <div class="actions"><button id="wzIg">Open the Instagram steps</button></div>`}`;
  } else {
    const s = await api("/api/setup");
    body.innerHTML = `<h1>Your brand</h1><p class="hint">Shown on posts (the pill and badge) and used in captions.</p>
      <div class="row"><label>Page name / pill text<input id="wzPill" value="${esc(s.settings.brand_pill || "")}" placeholder="Daily Finds"></label>
        <label>Badge letter<input id="wzBadge" maxlength="2" value="${esc(s.settings.brand_badge || "")}" placeholder="D"></label></div>
      <label>Hashtags<input id="wzTags" value="${esc(s.settings.hashtags || "")}" placeholder="#shoppingfinds #budgetfinds"></label>`;
  }
}
async function wizModels() {
  const el = $("#wzModels"); if (!el) return;
  let m; try { m = await api("/api/models"); } catch (e) { el.textContent = e.message; return; }
  if (!$("#wzModels")) return;
  const chosen = m.models.filter(x => x.selected);
  const missing = chosen.filter(x => x.state === "missing" || x.state === "partial");
  const need = missing.reduce((a, x) => a + Math.max(0.1, x.gb - x.have_gb), 0);
  $("#wzModSum").textContent = missing.length ? `${fmtGB(need)} to download` : chosen.every(x => x.state === "installed") ? "✓ all installed" : "";
  el.innerHTML = m.error ? `<span class="bad-t">${esc(m.error)}</span>` : chosen.map(x => {
    const pr = x.progress || {}, pct = pr.total ? Math.min(100, pr.done / pr.total * 100) : 0;
    return `<div class="wz-model"><b>${esc(m.roles[x.role].split(" (")[0])}:</b> ${esc(x.name)} · ${fmtGB(x.gb)} —
      ${x.state === "installed" ? `<span class="ok-t">✓ installed</span>` : x.state === "installing" ? `downloading <div class="bar"><i style="width:${pct}%"></i></div>`
        : `<span class="warn-t">${x.state === "partial" ? "partly there" : "not installed"}</span>`}</div>`;
  }).join("");
  $("#wzInstall").hidden = !missing.length || !!m.error;
  $("#wzInstall").dataset.ids = missing.map(x => x.id).join(",");
  if (chosen.some(x => x.state === "installing")) renderWizard.t = setTimeout(wizModels, 4000);
}
function wireWizard() {
  $("#openWizard").onclick = () => openWizard(0);
  $("#wizSkip").onclick = () => { localStorage.setItem("wizardDone", "1"); closeWizard(); };
  $("#wizBack").onclick = () => { wizStep = Math.max(0, wizStep - 1); renderWizard(); };
  $("#wizNext").onclick = async () => {
    if (wizStep === 4) {
      await api("/api/settings", { method: "POST", json: { brand_pill: $("#wzPill").value, brand_badge: $("#wzBadge").value, hashtags: $("#wzTags").value } });
      localStorage.setItem("wizardDone", "1"); closeWizard(); toast("All set. Add your first product on the Products page.", 5000);
      location.hash = "#products"; return;
    }
    if (wizStep === 1) {
      const m = await api("/api/modal/status").catch(() => ({}));
      if (!m.token) return toast("Connect a Modal account first (or Close to do it later)");
    }
    wizStep++; renderWizard();
  };
  $("#wizBody").onclick = async e => {
    const id = e.target.id;
    try {
      if (id === "wzTokSave") {
        $("#wzTokMsg").textContent = "Checking with Modal…";
        const r = await api("/api/modal/token", { method: "POST", json: { token_id: $("#wzTokId").value.trim(), token_secret: $("#wzTokSec").value.trim() } });
        $("#wzTokMsg").textContent = "Saved ✓ " + (r.message || ""); renderWizard();
      } else if (id === "wzDeploy") {
        e.target.disabled = true; e.target.textContent = "Deploying (1–3 min)…";
        const r = await api("/api/modal/deploy", { method: "POST" });
        $("#wzLog").hidden = false; $("#wzLog").textContent = r.log;
        toast(r.ok ? "Deployed ✓" : "Deploy failed: see the log", 5000); if (r.ok) renderWizard(); else { e.target.disabled = false; e.target.textContent = "Try again"; }
      } else if (id === "wzInstall") {
        e.target.disabled = true;
        for (const mid of e.target.dataset.ids.split(",").filter(Boolean)) await api(`/api/models/${mid}/install`, { method: "POST" });
        toast("Downloading on Modal: this keeps going even if you close the app", 6000); wizModels();
      } else if (id === "wzIg") {
        closeWizard(); location.hash = "#setup"; setTimeout(() => { $("#igSetupBox").open = true; $("#igSetupBox").scrollIntoView({ behavior: "smooth" }); }, 400);
      }
    } catch (err) { toast(err.message, 7000); if (id === "wzTokSave") $("#wzTokMsg").textContent = err.message; }
  };
}


// ---------------- boot
async function boot() {
  OPT = await api("/api/options");
  $("#postTheme").innerHTML = Object.entries(OPT.themes).map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join("");
  setupProductsPage(); renderReelTypes();
  wireProductGrid($("#postProducts"), id => selPost.has(id) ? selPost.delete(id) : selPost.add(id));
  wireProductGrid($("#reelProducts"), id => selReel = selReel === id ? null : id);
  wireProductGrid($("#libProducts"), id => libSel.has(id) ? libSel.delete(id) : libSel.add(id));
  $("#postGo").onclick = () => createPost(); $("#reelGo").onclick = () => createReel();
  $("#postPlan").onclick = planPost; $("#reelPlan").onclick = planReel;
  $("#postPlanBox").onclick = postPlanClick; $("#reelPlanBox").onclick = reelPlanClick;
  renderModelLine();
  wireModels(); wireAnalysis(); wireWizard();
  $("#postNew").onclick = () => openForm("post");
  $("#reelNew").onclick = () => openForm("reel");
  $$("[data-cancel]").forEach(b => b.onclick = () => { $("#" + b.dataset.cancel).hidden = true; });
  $("#postCands").onchange = updateCosts; $("#reelRes").onchange = updateCosts; $("#reelQuality").onchange = updateCosts;
  $("#reelTypes").onclick = e => { const b = e.target.closest("button"); if (b) { reelType = b.dataset.k; REELPLAN = null; $("#reelPlanBox").hidden = true; renderReelTypes(); } };
  document.addEventListener("click", e => {
    if (e.target.closest(".modal")) return;
    const r = e.target.closest(".gi [data-retry]");
    if (r) { api(`/api/items/${r.dataset.retry}/retry`, { method: "POST" }).then(() => { toast("Retrying"); loadItems(); }).catch(x => toast(x.message)); return; }
    const o = e.target.closest("[data-open]"); if (o) openItem(o.dataset.open);
  });
  $("#vClose").onclick = closeViewer;
  $("#viewer").onclick = e => { if (e.target.id === "viewer") closeViewer(); };
  $("#vSide").onclick = viewerClick;
  $("#vMedia").onclick = pinClick;
  document.addEventListener("keydown", e => { if (e.key === "Escape") closeViewer(); });
  $("#gTabs").onclick = e => { const b = e.target.closest("button"); if (!b) return; gFilter = b.dataset.f; $$("#gTabs button").forEach(x => x.classList.toggle("on", x === b)); renderGallery(); };
  // setup buttons
  $("#gemSave").onclick = () => saveSettings(["gemini_key", "gemini_model"]).then(async () => OPT = await api("/api/options"));
  $("#gemTest").onclick = async () => { $("#gemResult").textContent = "Testing…"; const r = await api("/api/gemini/test", { method: "POST" }); $("#gemResult").textContent = r.ok ? "Works ✓" : r.error; };
  $("#brandSave").onclick = () => saveSettings(["brand_pill", "brand_badge", "brand_color1", "brand_color2", "hashtags"]);
  $("#igSaveApp").onclick = () => saveSettings(["ig_app_id", "ig_app_secret", "ig_config_id"]);
  $("#s_ig_ai_label").onchange = e => api("/api/settings", { method: "POST", json: { ig_ai_label: e.target.checked ? "1" : "0" } }).then(() => toast("Saved"));
  $("#s_ig_api_version").onchange = () => saveSettings(["ig_api_version"]);
  $("#igCopy").onclick = () => navigator.clipboard.writeText($("#igRedirect").textContent).then(() => toast("Copied"));
  $("#igSaveToken").onclick = async () => {
    const r = await api("/api/ig/token", { method: "POST", json: { token: $("#igToken").value } });
    $("#igToken").value = ""; toast(r.ok ? "Connected @" + r.account.username : r.error, 6000); loadSetup();
  };
  $("#igRefresh").onclick = async () => { const r = await api("/api/ig/refresh", { method: "POST" }); toast(r.ok ? "Token refreshed" : r.error, 6000); loadSetup(); };
  $("#igDisconnect").onclick = async () => { if (!confirm("Disconnect Instagram?")) return; await api("/api/ig/disconnect", { method: "POST" }); location.reload(); };
  $("#modalRefresh").onclick = loadSetup;
  $("#mTokSave").onclick = async () => {
    $("#mTokMsg").textContent = "Checking with Modal…";
    try {
      const r = await api("/api/modal/token", { method: "POST", json: { token_id: $("#mTokId").value.trim(), token_secret: $("#mTokSec").value.trim() } });
      $("#mTokMsg").textContent = "Saved ✓ " + (r.message || ""); $("#mTokId").value = $("#mTokSec").value = ""; loadSetup();
    } catch (e) { $("#mTokMsg").textContent = e.message; }
  };
  $("#mTokClear").onclick = async () => {
    if (!confirm("Forget the saved Modal token and use this PC's own Modal login (if any)?")) return;
    await api("/api/modal/token/clear", { method: "POST" }); toast("Using this PC's Modal login"); loadSetup();
  };
  $("#s_ai_provider").onchange = async () => {
    await saveSettings(["ai_provider"]); OPT = await api("/api/options"); renderModelLine();
  };
  $("#brainTest").onclick = async () => {
    const out = $("#brainResult"); out.textContent = "Asking the brain… (up to 3 min if its GPU is asleep)";
    const r = await api("/api/brain/test", { method: "POST" });
    out.textContent = r.ok ? `Works ✓ (${r.provider === "gemini" ? "Gemini" : "Modal GPU"})` : r.error;
  };
  $("#modalDeploy").onclick = async () => {
    const b = $("#modalDeploy"); b.disabled = true; b.textContent = "Deploying…";
    const r = await api("/api/modal/deploy", { method: "POST" }); $("#modalLog").hidden = false; $("#modalLog").textContent = r.log;
    b.disabled = false; b.textContent = "Redeploy Modal app"; loadSetup();
  };
  api("/api/ig/account").then(r => { if (r.ok) setProfile(r.account); });
  await loadProducts(); await loadItems(); route();
  maybeWizard();
}
boot();
