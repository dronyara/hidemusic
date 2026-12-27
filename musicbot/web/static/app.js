"use strict";

function serviceIcon(code){
 const key=({dz:'deezer',yt:'youtube',sc:'soundcloud',bc:'bandcamp',sp:'spotify'})[code]||code;
 const paths={
 youtube:'<rect x="1" y="5" width="22" height="14" rx="4" fill="#ff0033"/><path d="M10 8.5v7l6-3.5Z" fill="white"/>',
 bandcamp:'<path d="M1 18 7 6h16l-6 12Z" fill="#46b7c8"/>',
 yandex:'<path d="M12 0l1 7 5-6-3 8 8-4-7 6 8 1-8 2 6 5-8-3 2 8-4-7-4 7 2-8-9 4 7-7-8-1 8-2-6-5 8 3Z" fill="#ffba00"/>',
 auto:'<path d="M3 19 15 7l3 3L6 22zM6 3v6M3 6h6M19 14v6m-3-3h6M18 1v4m-2-2h4" stroke="currentColor" stroke-width="1.7" fill="none"/>',
 songlink:'<circle cx="12" cy="12" r="9" stroke="currentColor" stroke-width="1.6" fill="none"/><path d="M3 12h18M12 3q-8 9 0 18 8-9 0-18" fill="none" stroke="currentColor" stroke-width="1.5"/>'
 };
 return paths[key]?`<svg class="svc" viewBox="0 0 24 24" aria-hidden="true">${paths[key]}</svg>`:`<img class="svc" src="/static/platforms/${esc(key)}.png" alt="">`;
}
function sourceInfo(s){
 return `<span class="source-copy">${esc(s.name)}<small>${s.available?'Включён':'Отключён'}</small></span>`;
}
function sourceChoice(s,active,attr){
 return `<button class="source-item" ${attr}="${esc(s.code)}" aria-pressed="${active===s.code}" ${s.available===false?'disabled':''}>${serviceIcon(s.code)}${sourceInfo(s)}${active===s.code?ICON.check:''}</button>`;
}
document.addEventListener("click",e=>{
 if(e.target.closest('#channels') && state.me){
 openSheet('<h3>Где искать</h3><div class="service-list">'+state.me.sourceList.map(s=>sourceChoice(s,state.source,"data-source")).join('')+'</div><p class="note">Доступность по настройкам бота.</p>');return}
 if(e.target.closest('#sheet [data-source]')){closeSheet()}
},true);
const tg = window.Telegram?.WebApp;
const $ = (sel) => document.querySelector(sel);

const ICON = {
  play: '<svg viewBox="0 0 24 24"><path d="M8 5.5v13l11-6.5z"/></svg>',
  pause: '<svg viewBox="0 0 24 24"><path d="M7 5h3.5v14H7zM13.5 5H17v14h-3.5z"/></svg>',
  spinner: '<svg viewBox="0 0 24 24"><path d="M12 3a9 9 0 1 0 9 9"/></svg>',
  download: '<svg viewBox="0 0 24 24"><path d="M12 4v11m0 0-4.5-4.5M12 15l4.5-4.5M5 20h14"/></svg>',
  check: '<svg viewBox="0 0 24 24"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>',
  retry: '<svg viewBox="0 0 24 24"><path d="M20 12a8 8 0 1 1-2.3-5.7M20 4v5h-5"/></svg>',
  heart: '<svg viewBox="0 0 24 24"><path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z"/></svg>',
  note: '<svg viewBox="0 0 24 24"><path d="M9 18V6l11-2v12"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="17.5" cy="16" r="2.5"/></svg>',
  search: '<svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
  clock: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/></svg>',
  plug: '<svg viewBox="0 0 24 24"><path d="M9 7V3M15 7V3M6 7h12v4a6 6 0 0 1-12 0zM12 17v4"/></svg>',
  more: '<svg viewBox="0 0 24 24"><circle cx="5" cy="12" r="1.6"/><circle cx="12" cy="12" r="1.6"/><circle cx="19" cy="12" r="1.6"/></svg>',
  plus: '<svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg>',
  link: '<svg viewBox="0 0 24 24"><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/></svg>',
  next: '<svg viewBox="0 0 24 24"><path d="M4 6h12M4 12h12M4 18h8M18 15v6l4-3z"/></svg>',
  queue: '<svg viewBox="0 0 24 24"><path d="M4 6h16M4 12h16M4 18h10"/></svg>',
  list: '<svg viewBox="0 0 24 24"><path d="M4 6h12M4 12h12M4 18h8M19 14v8M15 18h8"/></svg>',
  share: '<svg viewBox="0 0 24 24"><path d="M4 12v7a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-7M12 3v13M7 8l5-5 5 5"/></svg>',
  user: '<svg viewBox="0 0 24 24"><circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/></svg>',
  trash: '<svg viewBox="0 0 24 24"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/></svg>',
  edit: '<svg viewBox="0 0 24 24"><path d="M4 20h4L19 9l-4-4L4 16zM14 6l4 4"/></svg>',
  shuffle: '<svg viewBox="0 0 24 24"><path d="M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5"/></svg>',
  save: '<svg viewBox="0 0 24 24"><path d="M6 3h12v18l-6-4-6 4z"/></svg>',
  wave: '<svg viewBox="0 0 24 24"><path d="M2 12c2-4 4-4 6 0s4 4 6 0 4-4 6 0 2 2 2 2"/></svg>',
  card: '<svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="3"/><circle cx="8.5" cy="10.5" r="2"/><path d="M13 10h5M13 14h5"/></svg>',
  mic: '<svg viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg>',
  cut: '<svg viewBox="0 0 24 24"><circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M20 4 8.1 15.9M14.5 14.5 20 20M8.1 8.1 12 12"/></svg>',
  users: '<svg viewBox="0 0 24 24"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0M16 4.5a3.5 3.5 0 0 1 0 7M18 14a6 6 0 0 1 3.5 6"/></svg>',
  up: '<svg viewBox="0 0 24 24"><path d="M12 19V5M6 11l6-6 6 6"/></svg>',
  down: '<svg viewBox="0 0 24 24"><path d="M12 5v14M6 13l6 6 6-6"/></svg>',
  copy: '<svg viewBox="0 0 24 24"><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/></svg>',
  disc: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2.5"/><path d="M12 3a9 9 0 0 1 9 9"/></svg>',
  back: '<svg viewBox="0 0 24 24"><path d="M15 18l-6-6 6-6"/></svg>',
};
const TRACKS = ["трек", "трека", "треков"];

const state = {
  me: null,
  source: "yt",
  tab: "search",
  libTab: "playlists",
  results: null,          // last /api/search response shown on the search page
  tracks: new Map(),      // key -> track, everything rendered so far
  lists: new Map(),       // list id -> {keys, context, playlistId}
  jobs: new Map(),        // key -> latest download job
  overlay: null,          // the playlist or album open over the page
  searchSeq: 0,
  listSeq: 0,
  // the «Карточки» tab
  statKind: "month", statRange: "month", iconVersion: 0,
};

// ---------- helpers ----------
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (sec) => {
  if (!sec || !isFinite(sec)) return "0:00";
  sec = Math.floor(sec);
  const m = Math.floor(sec / 60), s = String(sec % 60).padStart(2, "0");
  return m >= 60 ? `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}:${s}` : `${m}:${s}`;
};
const plural = (n, [one, few, many]) => {
  const d = n % 10, h = n % 100;
  return d === 1 && h !== 11 ? one : d >= 2 && d <= 4 && (h < 12 || h > 14) ? few : many;
};
const haptic = (type) => {
  try { type === "light" ? tg?.HapticFeedback?.impactOccurred("light") : tg?.HapticFeedback?.notificationOccurred(type); } catch {}
};
const store = {
  get(key, fallback) { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; } },
  set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch {} },
};
const mediaUrl = (path, extra = "") => `${path}?t=${encodeURIComponent(state.me.token)}${extra}`;

let toastTimer;
function toast(text, bad = false) {
  const el = $("#toast");
  el.textContent = text;
  el.classList.toggle("bad", bad);
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 2600);
}

async function api(path, body) {
  const res = await fetch(path, {
    method: body ? "POST" : "GET",
    headers: { Authorization: `tma ${tg?.initData || ""}`, "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || (res.status === 401 ? "Открой приложение заново из бота" : "Нет связи с ботом"));
  return data;
}

function remember(tracks) { tracks.forEach((t) => state.tracks.set(t.key, t)); return tracks; }

// ---------- rendering: tracks ----------
function empty(icon, title, text) {
  return `<div class="empty"><div class="icon">${ICON[icon]}</div><h3>${esc(title)}</h3><p>${esc(text)}</p></div>`;
}

function skeleton(n = 8) {
  return '<div class="list">' + '<div class="skeleton"><div class="a"></div><div class="b"><i></i><i></i></div></div>'.repeat(n) + "</div>";
}

function dlButton(key) {
  const job = state.jobs.get(key);
  const st = job?.state ?? "idle";
  const indeterminate = st === "running" && !(job.stage === "download" && job.percent > 0);
  const p = job?.stage === "download" ? job.percent : ["convert", "upload"].includes(job?.stage) ? 1 : 0;
  const icon = st === "done" ? ICON.check : st === "error" ? ICON.retry : ICON.download;
  return `<button data-state="${st}" class="dl${indeterminate ? " indeterminate" : ""}" style="--p:${p}" data-action="download" aria-label="В чат"><span class="ring"></span>${icon}</button>`;
}

function trackRow(t, i = 0) {
  state.tracks.set(t.key, t);
  const sub = `<span class="artist">${esc(t.artist)}</span><time>${t.duration?"· "+fmt(t.duration):""}</time>`;
  return `
    <div class="track" data-key="${esc(t.key)}" style="--i:${Math.min(i, 20)}">
      <button class="cover" data-action="track-menu" aria-label="Действия">
        ${ICON.note}${t.cover ? `<img src="${esc(t.cover)}" loading="lazy" alt="" onerror="this.remove()">` : ""}
      </button>
      <div class="meta" data-action="track-menu">
        <div class="t">${esc(t.title)}</div>
        <div class="s"><span class="dot ${t.source}"></span>${sub}</div>
      </div>
      <button class="fav${t.favorite ? " on" : ""}" data-action="fav" aria-label="В избранное">${ICON.heart}</button>
      ${dlButton(t.key)}
      <button class="more" data-action="track-menu" aria-label="Ещё">${ICON.more}</button>
    </div>`;
}

function trackList(tracks, context = "", playlistId = null) {
  const id = `l${++state.listSeq}`;
  state.lists.set(id, { keys: tracks.map((t) => t.key), context, playlistId });
  return `<div class="list" data-list="${id}">${tracks.map(trackRow).join("")}</div>`;
}

function refreshTrack(key) {
  const t = state.tracks.get(key);
  document.querySelectorAll(`.track[data-key="${CSS.escape(key)}"]`).forEach((row) => {
    const tmp = document.createElement("div");
    tmp.innerHTML = dlButton(key);
    row.querySelector(".dl").replaceWith(tmp.firstChild);
    row.querySelector(".fav").classList.toggle("on", !!t?.favorite);
  });
}

function collage(covers, extraClass = "") {
  covers = (covers || []).filter(Boolean);
  if (!covers.length) return `<div class="collage one ${extraClass}"><span class="note">${ICON.note}</span></div>`;
  if (covers.length < 4) return `<div class="collage one ${extraClass}"><img src="${esc(covers[0])}" alt=""></div>`;
  return `<div class="collage ${extraClass}">${covers.slice(0, 4).map((c) => `<img src="${esc(c)}" alt="">`).join("")}</div>`;
}

// ---------- search ----------
function renderSources() {
  const sources = state.me?.sources ?? [];
  const current=sources.find(s=>s.code===state.source);
  $("#channels").setAttribute("aria-label","Источник поиска · "+(current?.name||"Все"));
  $("#channels").innerHTML = (current?serviceIcon(current.code):"")+"<span>"+esc(current?.name||"Все")+"</span>" + '<svg viewBox="0 0 24 24"><path d="M6 9l6 6 6-6"/></svg>';
  $("#sources").innerHTML = sources.length > 1 ? sources.map((s) => `
    <button class="pill${s.code === state.source ? " active" : ""}" data-source="${s.code}">
      <span class="dot ${s.code}"></span>${esc(s.name)}
    </button>`).join("") : "";
}

document.addEventListener("change", (e) => {
  if (e.target.id === "gift-market") $("#gift-address").hidden = !e.target.checked;
});

function snowScene(canvas){
 const p=canvas.getContext("2d");canvas.width=1120;canvas.height=500;
 let seed=9991,rand=()=>((seed=seed*16807%2147483647)/2147483647);
 function shape(c,...a){p.fillStyle=c;p.beginPath();for(let i=0;i<a.length;i+=2)p.lineTo(a[i],a[i+1]);p.closePath();p.fill()}
 function rect(c,x,y,w,h){p.fillStyle=c;p.fillRect(x,y,w,h)}
 function circle(c,x,y,r){p.beginPath();p.arc(x,y,r,0,Math.PI*2);p.fillStyle=c;p.fill()}
 function hill(c,y,a,phase){p.fillStyle=c;p.beginPath();p.moveTo(0,500);for(let x=0;x<=1120;x+=2)p.lineTo(x,y+a*Math.cos(x/212+phase));p.lineTo(1120,500);p.fill()}
 function fir(x,y,h,c){rect(c,x-h*.012,y-h,h*.024,h);for(let i=2;i<34;i++){let b=y-h+i*h/34,w=h*(.022+.0048*i)*(.59+rand()*.5);shape(c,x,b-h*.118,x+w,b,x,b-w*.18,x-w,b+rand()*5);if(rand()>.74)shape('#b4ccda88',x-w,b,x-w*.28,b-h*.081,x-w*.43,b-h*.034)}}
 let sky=p.createLinearGradient(0,0,0,440);sky.addColorStop(0,'#0e203d');sky.addColorStop(.58,'#325c82');sky.addColorStop(1,'#e6aea3');rect(sky,0,0,1120,500);
 circle('#ffedbf',872,112,49);for(let i=0;i<320;i++)circle('#fffbe5a0',rand()*1120,rand()*326,rand()*1.9);
 hill('#577995',304,54,1);
 for(let i=0;i<100;i++){let x=rand()*1120;fir(x,370+30*Math.cos(x/144),40+rand()*96,'#274c6a')}
 hill('#92b2cd',367,19,3);
 for(let i=0;i<32;i++){let x=rand()*1120;fir(x,411,70+rand()*153,'#193955')}
 hill('#d4dfeb',398,19,6);
 for(let i=0;i<15;i++){let x=15+rand()*312;fir(x,435,90+rand()*184,'#0b2741')}
 rect('#76382d',753,279,188,119);shape('#a44932',696,307,763,236,837,308,837,407,696,407);
 rect('#633633',892,228,21,55);rect('#d6e5e9',887,222,31,9);
 shape('#48627a',760,237,884,237,967,306,829,306);
 shape('#ecf3f6',678,311,755,224,887,224,965,297,954,302,882,241,775,241,849,307,834,314,762,245,692,317);
 for(let x of [712,790,854,904]){rect('#4f282a',x-4,328,31,39);rect('#ffd17c',x,331,23,30);rect('#9b512e',x+10,331,3,30);rect('#9b512e',x,344,23,3);rect('#fff4e6',x-4,362,31,5)}
 rect('#3a292c',748,335,32,70);circle('#ffd98b',772,371,2);circle('#ffe3a2',762,292,12);
 for(let x=690;x<840;x+=10)circle(x%20?'#ffcd68':'#ff9671',316-Math.abs(73-Math.abs(x-762))*.84,3);
 fir(977,423,216,'#122e48');fir(1060,454,309,'#0a2238');fir(643,424,184,'#0b3046');
 for(let i=0;i<32;i++)circle('#ffe09a',643+(rand()-.5)*i*1.14,255+i*5,2.7);
 hill('#d3e2ed',422,21,1);hill('#f8f5ec',471,29,2.3);
 for(let i=0;i<230;i++)circle('#ffffffc7',rand()*1120,rand()*472,rand()*2.9);
 let a=p.getImageData(0,0,1120,500);for(let i=0;i<a.data.length;i+=4){let n=(rand()-.5)*17;for(let j=0;j<3;j++)a.data[i+j]+=n}p.putImageData(a,0,0)
}
function giftBanner(){return "<div class=\"winter\"><button class=\"event-open\" data-action=\"gifts\">\n<svg class=\"landscape\" viewBox=\"0 0 640 164\" preserveAspectRatio=\"xMaxYMid slice\" aria-hidden=\"true\">\n<defs>\n<linearGradient id=\"sky\" x2=\"0\" y2=\"1\"><stop stop-color=\"#132345\"/><stop offset=\"1\" stop-color=\"#6188ae\"/></linearGradient>\n<linearGradient id=\"night\"><stop stop-color=\"#111f3a\"/><stop offset=\".54\" stop-color=\"#13213c\" stop-opacity=\".85\"/><stop offset=\".8\" stop-color=\"#162544\" stop-opacity=\"0\"/></linearGradient>\n<path id=\"pine\" d=\"M0 0 -7 22 -4 20 -12 36 -7 34 -15 53 -10 49 -20 67 -13 65 -24 84 24 84 13 65 20 67 10 49 15 53 7 34 12 36 4 20 7 22Z\"/>\n<pattern id=\"stars\" width=\"75\" height=\"49\" patternUnits=\"userSpaceOnUse\"><g fill=\"#e0eafa\"><circle cx=\"7\" cy=\"5\" r=\".9\"/><circle cx=\"38\" cy=\"40\" r=\".7\"/><circle cx=\"27\" cy=\"27\" r=\"1.3\"/><circle cx=\"62\" cy=\"12\" r=\"1\"/></g></pattern>\n<pattern id=\"stripe\" width=\"15\" height=\"15\" patternTransform=\"rotate(35)\" patternUnits=\"userSpaceOnUse\"><rect width=\"15\" height=\"15\" fill=\"#f3e7d3\"/><path stroke=\"#b84237\" stroke-width=\"5\" d=\"M3 0V15\"/><path stroke=\"#365376\" stroke-width=\"5\" d=\"M11 0V15\"/></pattern>\n</defs>\n<rect width=\"640\" height=\"164\" fill=\"url(#sky)\"/>\n<circle cx=\"601\" cy=\"32\" r=\"15\" fill=\"#ffe5ab\"/>\n<path fill=\"#557193\" d=\"M315 127L392 82 440 104 525 50 565 77 620 60 640 76V164H0Z\"/>\n<g fill=\"#243f5c\"><use href=\"#pine\" x=\"431\" y=\"46\"/><use href=\"#pine\" x=\"453\" y=\"61\"/><use href=\"#pine\" x=\"582\" y=\"55\"/><use href=\"#pine\" x=\"607\" y=\"74\"/><use href=\"#pine\" x=\"397\" y=\"81\"/><use href=\"#pine\" x=\"490\" y=\"43\"/></g>\n<path fill=\"#acbfd4\" d=\"M290 160Q350 90 500 122T650 95V170H290Z\"/>\n<g fill=\"#101f38\"><use href=\"#pine\" x=\"412\" y=\"82\"/><use href=\"#pine\" x=\"382\" y=\"60\"/><use href=\"#pine\" x=\"625\" y=\"45\"/><use href=\"#pine\" x=\"602\" y=\"98\"/><use href=\"#pine\" x=\"430\" y=\"108\"/></g>\n<path fill=\"#e1e9ee\" d=\"M320 168Q452 168 544 140T652 138V166Z\"/>\n<rect width=\"640\" height=\"164\" fill=\"url(#night)\"/><rect width=\"640\" height=\"164\" fill=\"url(#stars)\" opacity=\".74\"/>\n<g transform=\"translate(455 58) rotate(-10)\">\n<rect x=\"1\" y=\"5\" width=\"123\" height=\"78\" rx=\"4\" fill=\"#0003\"/>\n<rect width=\"123\" height=\"78\" rx=\"3\" fill=\"url(#stripe)\"/>\n<path fill=\"#eddac0\" d=\"M4 4H119V74H4Z\"/>\n<path fill=\"#fff1d8\" stroke=\"#cfb698\" d=\"M4 74L61 29 119 74Z\"/>\n<path fill=\"#fff6e3\" stroke=\"#ceb699\" d=\"M4 4H119L65 45Q61 48 57 45Z\"/>\n<circle cx=\"61\" cy=\"43\" r=\"12\" fill=\"#962c30\"/><circle cx=\"61\" cy=\"42\" r=\"10\" fill=\"#c74436\" stroke=\"#e6805f\"/>\n<path stroke=\"#ffecc6\" stroke-width=\"1.3\" d=\"M61 35V49M55 39L67 45M55 45L67 39\"/>\n</g></svg>\n<div class=\"postal\"><b>Зимняя почта</b><span>Подарки от Дрона Мороза</span></div></button></div>\n<button class=\"draw\" data-action=\"gifts\"><svg viewBox=\"0 0 24 24\"><path d=\"M3 9h18v4H3zM5 13v8h14v-8M12 9v12M12 9C-1 8 9-4 12 9C15-4 25 8 12 9Z\"/></svg>Новогодний розыгрыш <span>Загадать желание ›</span></button>"}
async function openGifts(body) {
  const panel = state.overlay?.type === "gifts" ? state.overlay : { type: "gifts" };
  if (panel.busy) return;
  panel.busy = true;
  try {
    const g = await api("/api/gifts", body);
    if (body && state.overlay !== panel) return;
    state.overlay = panel;
    $("#overlay").hidden = false;
    updateBack();
    renderGifts(g);
    if (!body) $("#overlay").scrollTop = 0;
    if (body) {
      haptic("success");
      toast({ wish: "Желание сохранено", withdraw: "Заявка отозвана", goal: "Порог сохранён", draw: g.noticeFailures ? ("Не получили уведомление: " + g.noticeFailures) : "Победители выбраны, уведомления отправлены" }[body.action]);
    }
  } catch (e) { toast(e.message, true); }
  finally { panel.busy = false; }
}

async function giftEntries(page) {
  const box = $("#gift-entries");
  if (!box || !state.me.isAdmin) return;
  try {
    const d = await api("/api/gifts", { action: "entries", page });
    const button = (n, label) => `<button class="btn small" data-action="gift-page" data-page="${n}">${label}</button>`;
    box.innerHTML = `<div class="section-title">Все заявки · ${d.total}</div>
      ${d.items.map(w => `<div class="card gift-entry">
        <b>${w.winner ? "🏆 " : w.banned ? "🚫 " : ""}${esc(w.name || "Участник")}</b>
        <p class="note">${w.username ? "@" + esc(w.username) + " · " : ""}ID ${w.id}</p>
        <p>${esc(w.wish)}</p></div>`).join("") || '<p class="note">Заявок пока нет</p>'}
      <div class="btn-row">${d.page ? button(d.page-1, "←") : ""}
        ${button(d.page, "Обновить · " + (d.page+1) + "/" + d.pages)}
        ${d.page+1 < d.pages ? button(d.page+1, "→") : ""}</div>`;
    box.scrollIntoView({ block: "start" });
  } catch (e) { toast(e.message, true); }
}

function renderGifts(g) {
  if (g.done) return renderClosedEvent(g);
  const ready = g.count >= g.goal;
  const result = !g.published ? (g.wish ? "Твоё письмо готовится. Оно придёт в личный чат с ботом." : "Приём желаний закрыт.") : g.won ? "Ты в семёрке победителей! Дрон Мороз свяжется с тобой в Telegram."
    : g.wish ? "Твоё личное письмо уже в чате с ботом." : "Семь победителей выбраны!";
  const admin = g.done ? (g.winners || []).map(w => `
    <div class="card gift-entry"><b>${esc(w.name || "Участник")}</b>
      <p class="note">${w.username ? "@" + esc(w.username) + " · " : ""}ID ${w.id}</p>
      <p>${esc(w.wish)}</p>
      ${w.pickup ? `<p><b>ПВЗ</b> · ${esc(w.pickup)}</p>` : ""}
      <a class="btn small" href="${w.username ? "https://t.me/" + encodeURIComponent(w.username) : "tg://user?id=" + w.id}">Открыть профиль</a></div>`).join("")
    : `<div class="card gifts-form">
      <label for="gift-goal">Минимум участников</label>
      <div class="btn-row"><input id="gift-goal" type="number" inputmode="numeric" min="7" max="1000000" value="${g.goal}">
      <button class="btn" data-action="gift-goal">Сохранить</button></div>
      <button class="btn primary wide" data-action="gift-draw" ${ready ? "" : "disabled"}>Выбрать 7 победителей</button>
      <small>Выбор случайный. Повторный розыгрыш недоступен. Письма отправляются отдельно через /letters в боте.</small></div>`;
  $("#overlay-body").innerHTML = `
    <div class="gift-head"><button class="icon-btn" aria-label="Назад" data-action="close-overlay">${ICON.back}</button>
      <b>Зимняя почта</b><button class="icon-btn" aria-label="Обновить" data-action="gifts">${ICON.retry}</button></div>
    <div class="postcard"><div class="winter-view">
      <canvas id="village" aria-hidden="true"></canvas>
      <h1>${g.done?"Итоги зимней почты":"Дрону Морозу"}</h1>
    </div>
    <div class="letter-count"><span>${g.count} из ${g.goal} участников</span><span>7 подарков</span></div>
    <progress max="${g.goal}" value="${Math.min(g.goal,g.count)}"></progress>
    <p class="terms">${g.done?result:"Когда соберётся "+g.goal+" "+plural(g.goal,["участник","участника","участников"])+", Дрон Мороз случайно выберет семерых. Загадай подарок до <b>1 000 ₽</b>."}</p>
    ${g.done ? (g.wish ? `<div class="card gift-entry"><b>Твоё желание</b><p>${esc(g.wish)}</p>${g.pickup ? `<p>ПВЗ · ${esc(g.pickup)}</p>` : ""}</div>` : "") :
    `<section class="card gifts-form">
      <label for="gift-wish">${g.wish ? "Твоё желание" : "Дорогой Дрон Мороз,"}</label>
      <textarea id="gift-wish" maxlength="300" rows="3" placeholder="На Новый год мне хочется…">${esc(g.wish)}</textarea>
      <label class="gift-market"><input type="checkbox" id="gift-market" ${g.pickup ? "checked" : ""}> Подарок с маркетплейса</label>
      <div id="gift-address" ${g.pickup ? "" : "hidden"}>
        <label for="gift-pickup">Маркетплейс, город и адрес ПВЗ</label>
        <textarea id="gift-pickup" rows="2" maxlength="180" placeholder="Например, Ozon, Омск, ул. Ленина, 10">${esc(g.pickup)}</textarea>
      </div>
      <small>Не указывай домашний адрес или телефон. Организатор увидит желание сразу, а адрес ПВЗ — только в случае выигрыша.</small>
      <button class="btn primary wide" data-action="gift-wish">${g.wish ? "Сохранить изменения" : "Загадать желание"}</button>
      <small>Одна заявка на аккаунт. До розыгрыша её можно изменить или отозвать. Итоги появятся здесь.</small>
      ${g.wish ? '<button class="btn wide" data-action="gift-withdraw">Отозвать заявку</button>' : ""}
    </section>`}
    </div>
    ${state.me.isAdmin ? `<div class="section-title">${g.done ? "Победители" : "Управление розыгрышем"}</div>${admin}
      <div id="gift-entries"><button class="btn wide" data-action="gift-page" data-page="0">Смотреть заявки</button></div>` : ""}`;
  snowScene($("#village"));
}

async function renderHome() {
  $("#q").placeholder = "Трек, артист, ссылка";
  const recent = store.get("recentQueries", []);
  let html = "";
  if (recent.length) {
    html += `<div class="section-title">Вы искали</div><div class="chips">${
      recent.map((q) => `<button class="chip" data-query="${esc(q)}">${esc(q)}</button>`).join("")}</div>`;
  }
  try {
    const { tracks } = await api("/api/library?kind=history");
    if (tracks.length) {
      remember(tracks);
      const [t,...rest]=tracks;
      const fallbackArt='/static/record.svg';
      const shelf=`<button class="record" data-record="${esc(t.key)}">
        <span class="sleeve"><span class="disc"><img alt="" src="${esc(t.cover||fallbackArt)}"></span><img alt="" src="${esc(t.cover||fallbackArt)}"></span>
        <span class="credits"><b>${esc(t.title)}</b><small>${esc(t.artist)}</small></span>
        <span class="options" aria-hidden="true">${ICON.more}</span></button>`;
      const rows=rest.filter(r=>r.key!==t.key);
      html=`<div class="section-title shelf-title">Последний трек<button class="btn small" data-tab="library" id="toHistory">История <svg viewBox="0 0 24 24"><path d="m9 6 6 6-6 6"/></svg></button></div><div class="shelf">${shelf}</div>`
        +(rows.length?`<div class="section-title">Слушали раньше</div>${trackList(rows.slice(0,3),"Слушали раньше")}`:"")+html+(rows.length>3?`<div class="section-title">Ещё из истории</div>${trackList(rows.slice(3,9),"История")}`:"");
    }
  } catch {}
  if (state.tab === "search" && !$("#q").value.trim()) {
    $("#results").innerHTML = giftBanner() + (html || empty("search", "Что послушаем?", "Ищи по названию или вставь ссылку на YouTube, Spotify, Deezer, SoundCloud, Bandcamp или VK"));
  }
}

function collectionHtml(r, { own = false, shared = false } = {}) {
  const n = r.tracks.length;
  const covers = r.covers || (r.cover ? [r.cover] : []);
  let buttons = `<button class="btn small" data-action="download-all"${n ? "" : " disabled"}>${ICON.download}Всё в чат</button>`;
  if (own) {
    buttons += `<button class="btn small ghost" data-action="playlist-menu">${ICON.more}</button>`;
  } else if (shared) {
    buttons += `<button class="btn small ghost" data-action="save-shared">${ICON.save}Сохранить себе</button>`;
  } else {
    buttons += `<button class="btn small ghost" data-action="save-collection"${n ? "" : " disabled"}>${ICON.save}В плейлисты</button>`;
  }
  return `<div class="pl-head">${collage(covers)}<h2>${esc(r.title)}</h2>
      <p>${n} ${plural(n, TRACKS)}</p><div class="btn-row">${buttons}</div></div>
    ${n ? trackList(r.tracks, r.title, own ? r.id : null) : empty("note", "Пусто", "Добавляй треки через ⋯ рядом с треком")}`;
}

function renderResults() {
  const r = state.results;
  if (!r) return renderHome();
  if (r.kind === "collection") {
    $("#results").innerHTML = collectionHtml(r);
    return;
  }
  if (r.kind === "recognized") {
    $("#results").innerHTML = recognizedHtml(r);
    return;
  }
  $("#results").innerHTML = r.tracks.length
    ? trackList(r.tracks, r.kind === "search" ? `Поиск: ${$("#q").value.trim()}` : "")
    : empty("search", "Ничего не нашлось", state.me?.sources.length > 1 ? "Попробуй другой источник сверху" : "Попробуй написать по-другому");
}

let debounce;
async function search(query, { remember: save = true } = {}) {
  query = query.trim();
  const seq = ++state.searchSeq;
  if (!query) { state.results = null; updateBack(); return renderHome(); }
  $("#results").innerHTML = skeleton();
  try {
    const data = await api(`/api/search?q=${encodeURIComponent(query)}&source=${state.source}`);
    if (seq !== state.searchSeq) return;
    remember(data.tracks);
    state.results = data;
    if (save && data.kind === "search" && data.tracks.length) {
      store.set("recentQueries", [query, ...store.get("recentQueries", []).filter((q) => q !== query)].slice(0, 8));
    }
    renderResults();
    updateBack();
  } catch (e) {
    if (seq === state.searchSeq) $("#results").innerHTML = empty("plug", "Упс", e.message);
  }
}

function setQuery(text) {
  $("#q").value = text;
  $("#clear").hidden = !text;
  showTab("search");
  search(text);
}

// ---------- library ----------
let libraryRequest = 0;
const historyTabs = (scrobbles) => `<div class="segmented history-tabs">
  <button data-lib="history" class="${scrobbles ? "" : "active"}">Загрузки</button>
  <button data-lib="scrobbles" class="${scrobbles ? "active" : ""}">Скробблы</button></div>`;

async function renderScrobbles(el, request, page) {
  const {items, more} = await api("/api/scrobbles?page="+page);
  if (request !== libraryRequest) return;
  if (!items.length && page) return renderLibrary(page-1);
  el.innerHTML = historyTabs(true) + (items.length ? `
    <div class="scb-tools"><button class="btn small" id="scb-select">Выбрать страницу</button>
    <button class="btn small" id="scb-delete" disabled>Удалить</button></div>
    <p class="note">Отметь лишние прослушивания. Удаление изменит только историю и статистику HideMusic.</p>
    ${items.map((item,i)=>`<label class="scb-row">
      <input type="checkbox" value="${i}"><span><b>${esc(item.title)}</b>
      <small>${esc(item.artist || "Без исполнителя")}</small>
      <time>${new Date(item.ts*1000).toLocaleString("ru-RU")}</time></span></label>`).join("")}
    <div class="scb-nav">
    ${page ? `<button class="btn small" id="scb-prev">Назад</button>` : ""}
    ${page || more ? `<span>Стр. ${page+1}</span>` : ""}
    ${more ? `<button class="btn small" id="scb-next">Дальше</button>` : ""}</div>`
    : empty("clock","Пока нет скробблов","Здесь появятся треки, отправленные скробблером в HideMusic."));
  if (!items.length) return;
  const boxes = Array.from(el.querySelectorAll(".scb-row input"));
  const remove = $("#scb-delete"), select = $("#scb-select");
  const selected = () => boxes.filter(b=>b.checked).map(b=>items[Number(b.value)]);
  function update() {
    const n=selected().length;
    remove.disabled=!n;
    remove.textContent=n ? "Удалить · "+n : "Удалить";
    select.textContent=n===items.length ? "Снять выбор" : "Выбрать страницу";
  }
  boxes.forEach(b=>b.onchange=update);
  select.onclick=()=>{
    const check=selected().length!==items.length;
    boxes.forEach(b=>b.checked=check);
    update();
  };
  for (const [id,delta] of [["#scb-prev",-1],["#scb-next",1]]) {
    const btn=$(id);
    if(btn) btn.onclick=()=>{ renderLibrary(page+delta); $("#app").scrollTop=0; window.scrollTo(0,0); };
  }
  remove.onclick=async()=>{
    const rows=selected();
    if (!rows.length) return;
    remove.disabled=true;
    try {
      const msg=rows.length===1 ? `Удалить прослушивание «${rows[0].title.slice(0,95)}» от ${new Date(rows[0].ts*1000).toLocaleString("ru-RU")}?`
        : `Удалить выбранные скробблы из HideMusic (${rows.length})?`;
      if (!await confirmDialog(msg+" Отменить удаление нельзя.") || request!==libraryRequest) return;
      const result=await api("/api/scrobbles/delete",{ids:rows.map(r=>r.id)});
      toast(result.removed ? "Удалено записей · "+result.removed : "Записи уже удалены");
      if(request===libraryRequest) await renderLibrary(page);
    } catch(e) { toast(e.message,true); } finally { update(); }
  };
}

async function renderLibrary(page=0) {
  const request = ++libraryRequest;
  const el = $("#library");
  document.querySelectorAll("#library-tabs button").forEach((b) => b.classList.toggle("active", b.dataset.lib === (state.libTab==="scrobbles"?"history":state.libTab)));
  if (!el.dataset.kind || el.dataset.kind !== state.libTab) { el.innerHTML = skeleton(6); el.dataset.kind = state.libTab; }
  try {
    if (state.libTab === "scrobbles") return await renderScrobbles(el,request,page);
    if (state.libTab === "playlists") {
      const { playlists } = await api("/api/playlists");
      if(request!==libraryRequest)return;
      el.innerHTML = `<div class="grid">
        <button class="pl-card" data-action="new-playlist"><div class="add-tile">${ICON.plus}</div><div class="t">Создать</div></button>
        <button class="pl-card" data-action="import-playlist"><div class="add-tile">${ICON.link}</div><div class="t">По ссылке</div><div class="s">Spotify, YouTube, Deezer…</div></button>
        ${playlists.map((p, i) => `<button class="pl-card" data-playlist="${p.id}" style="--i:${i}">
          <div class="crate">${collage(p.covers)}</div><div class="t">${esc(p.title)}</div><div class="s">${p.count} ${plural(p.count, TRACKS)}</div></button>`).join("")}
      </div>`;
      return;
    }
    const { tracks } = await api(`/api/library?kind=${state.libTab}`);
    if(request!==libraryRequest)return;
    remember(tracks);
    el.innerHTML = tracks.length
      ? trackList(tracks, { favorites: "Избранное", cards: "Из карточек", history: "История" }[state.libTab])
      : {
        favorites: empty("heart", "Пока пусто", "Жми ♥ рядом с треком, чтобы сохранить его сюда"),
        cards: empty("card", "Пока пусто", "Здесь будут треки, которые ты отправлял под карточкой «сейчас слушаю»"),
        history: empty("clock", "Пока пусто", "Здесь появятся треки, которые ты скачал"),
      }[state.libTab];
    if(state.libTab==="history")el.insertAdjacentHTML("afterbegin",historyTabs(false));
  } catch (e) {
    if(request!==libraryRequest)return;
    el.innerHTML = empty("plug", "Не загрузилось", e.message);
  }
}

// ---------- overlay: playlist / shared playlist ----------
function showOverlay(data) {
  state.overlay = data;
  remember(data.tracks);
  $("#overlay-body").innerHTML = collectionHtml(data, { own: data.own, shared: !data.own });
  $("#overlay").hidden = false;
  $("#overlay").scrollTop = 0;
  updateBack();
}

function closeOverlay() {
  state.overlay = null;
  $("#overlay").hidden = true;
  updateBack();
  if (state.tab === "library") renderLibrary();
}

async function openPlaylist(id) {
  try { showOverlay(await api(`/api/playlists/${id}`)); } catch (e) { toast(e.message, true); }
}

async function openShared(code) {
  try {
    const data = await api(`/api/shared/${encodeURIComponent(code)}`);
    data.shareCode = code;
    showOverlay(data);
  } catch (e) { toast(e.message, true); }
}

// ---------- settings ----------
const seg = (items, active, attr) => `<div class="segmented">${items.map(([value, label]) =>
  `<button class="${value === active ? "active" : ""}" ${attr}="${value}">${label}</button>`).join("")}</div>`;

let ynTimer, ynBusy = false;
async function updateYnison(action = "status") {
  if (ynBusy || state.tab !== "settings") return;
  if (action === "off" && !await confirmDialog("Отключить Яндекс Музыку и удалить токен? История останется.")) return;
  clearTimeout(ynTimer);
  ynBusy = true;
  const btn = (key, title) => `<button class="btn small" data-action="yn-${key}">${title}</button>`;
  try {
    const data = await api("/api/ynison", {action});
    const box = $("#yn-controls");
    if (!box || state.tab !== "settings") return;
    let controls = "";
    if (data.state === "pending") {
      if (data.code) {
        controls = `<span>Введи код <b style="user-select:all;letter-spacing:2px">${esc(data.code)}</b> в течение 3 минут. Никому его не передавай.</span>
          <button class="btn primary" data-action="yn-open" data-url="${esc(data.url)}">Открыть Яндекс</button>`;
      }
      controls += btn("off", "Отменить вход");
      ynTimer = setTimeout(() => updateYnison(), data.code ? 3000 : 1000);
    } else if (data.state === "connected") {
      controls = `<div class="field">${btn("status","Обновить")}${btn("off","Отключить")}</div>`;
    } else {
      controls = data.state === "unavailable" ? btn("status","Проверить") : btn("connect","Подключить");
    }
    const html = `<small style="white-space:pre-line;overflow-wrap:anywhere">${esc(data.text)}</small>${controls}`;
    if (box._rendered !== html) { box.innerHTML = html; box._rendered = html; }
  } catch (err) {
    const box = $("#yn-controls");
    if (box) { box._rendered = null; box.innerHTML = `<small>${esc(err.message)}</small>${btn("status","Повторить")}`; }
  } finally { ynBusy = false; }
}

function renderSettings() {
  queueMicrotask(() => updateYnison());
  const me = state.me, s = me.settings, cards = me.cards || { sent: 0, tracks: 0 };
  const stat = (value, label) => `<div class="tile"><b class="num">${value}</b><span>${label}</span></div>`;
  $("#settings").innerHTML = `
    <header class="owner"><span>${esc(Array.from(me.name||"H")[0])}${face(me.avatar)}</span><div><b>${esc(me.name || "HideMusic")}</b></div>${me.isAdmin?`<button class="btn small admin-entry" data-action="open-admin">Админ-панель</button>`:""}</header>
    <div class="tiles">
      ${stat(me.downloads, plural(me.downloads, ["трек скачан", "трека скачано", "треков скачано"]))}
      ${stat(cards.sent, plural(cards.sent, ["карточка с треком", "карточки с треком", "карточек с треком"]))}
      ${stat(cards.tracks, plural(cards.tracks, ["трек в карточках", "трека в карточках", "треков в карточках"]))}
    </div>

    <h2 class="group-label">Скробблинг</h2>
    <div class="group"><div class="group-row stack">
      <span style="display:flex;align-items:center;gap:8px">${serviceIcon("yandex")} Яндекс Музыка</span>
      <div id="yn-controls" style="display:grid;gap:10px;width:100%;min-width:0" aria-live="polite"><small>Проверяю подключение…</small></div>
    </div></div>
    <h2 class="group-label">Поиск и загрузки</h2>
    <div class="group">
      ${me.sourceList.length > 1 ? `<div class="group-row stack"><span>Источник по умолчанию</span>
        <div class="service-list">${me.sourceList.map(svc=>sourceChoice(svc,s.source,"data-set-source")).join("")}</div>
        <small>В чате бот сначала покажет результаты выбранного источника.</small></div>` : ""}
      <div class="group-row stack"><span>Качество MP3</span>${seg(me.qualities.map((q) => [q, `${q} kbps`]), s.quality, "data-set-quality")}
        <small>Чем выше качество, тем больше файл.</small></div>
    </div>

    <h2 class="group-label">Подборка дня</h2>
    <div class="group">
      <div class="group-row"><div><span>Присылать каждое утро</span><small>5 новых треков по твоему вкусу, время московское</small></div>
        <button class="switch${s.dailyMix ? " on" : ""}" data-action="toggle-daily" aria-label="Подборка дня"></button></div>
      ${s.dailyMix ? `<div class="group-row stack"><span>Во сколько</span><div class="segmented">${[7, 8, 9, 10, 12].map((h) =>
        `<button class="${h === s.dailyHour ? "active" : ""}" data-daily-hour="${h}">${h}:00</button>`).join("")}</div></div>` : ""}
      <div class="group-row stack"><span>Откуда качать</span><div class="segmented">${[["yt", "YouTube"], ["sc", "SoundCloud"]].map(([v, l]) =>
        `<button class="${(s.dailySource || "yt") === v ? "active" : ""}" data-daily-source="${v}">${l}</button>`).join("")}</div>
        <small>${s.dailySource === "sc" ? "Если трека нет на SoundCloud целиком, он придёт с YouTube" : "YouTube находит почти всё"}</small></div>
      <button class="group-row link" data-action="daily-now"><span>Прислать подборку сейчас</span>${ICON.next}</button>
    </div>

    <h2 class="group-label">Внешний вид</h2>
    <div class="group"><div class="group-row stack">${appThemesHtml(s.appTheme)}</div></div>

    <button class="version-row" data-action="whats-new">Что нового<span>HideMusic · ${esc(me.version || "")}</span></button>`;
  if(state.me.isAdmin) controlPanel();
}

const WHATS_NEW = [
  ["Скробблер для ПК и Discord", "Карточки → «Источники музыки» → «Скробблер»: трек с ПК идёт в карточки, статистику и статус Discord. Android подключается по той же ссылке"],
  ["iPhone и Apple Music", "Поделись песней из Apple Music с ботом: он пришлёт трек и покажет его на карточке «сейчас слушаю»"],
  ["Полоса трека с Lane", "Если между треками была пауза, бот всё равно знает, на какой секунде трек"],
  ["Цвет подложки", "Подложка под треком теперь любого цвета, например чёрная, или градиентом из цветов обложки"],
  ["Свободный редактор карточек", "Перетаскивай элементы пальцем, меняй размер и цвет, добавляй свой текст, наклейки и фигуры. Для «сейчас слушаю», статистики и профиля"],
  ["Треки из карточек", "Отправленные через карточку треки видны в недавних в поиске и в отдельном списке «Карточки» в библиотеке"],
  ["Новые настройки", "Счётчики скачанного и отправленного через карточки, всё разложено по группам"],
  ["Карточки быстрее", "Картинки рисуются примерно вдвое быстрее и запоминаются на пять минут"],
  ["Новый вид", "Спокойный графит, один акцент и шрифт как на карточках: цвет теперь у обложек и самих карточек"],
  ["Карточки статистики и профиля", "Пять готовых тем или своя: фон, градиент с направлением, цвета, расположение, свои подписи"],
  ["Где ты слушаешь", "Значок Spotify, Apple Music, YouTube Music, SoundCloud и других на всех карточках, или своё приложение со своей иконкой"],
  ["Профиль по настоящим прослушиваниям", "Если подключён stats.fm или ListenBrainz, профиль считает всё, что ты слушаешь, а не только скачанное"],
  ["Японский, китайский, корейский", "Названия на этих языках больше не превращаются в квадратики"],
];

function whatsNew() {
  rememberVersion();
  const changes=[
    ["Зимняя почта","После розыгрыша бот пришлёт уведомление. Открой личное письмо, дочитай до подписи и получи свой трек."],
    ["Фото друзей","В настройках карточки друзей можно включить маленькие аватарки рядом с именами."],
    ["Подкасты в чате","Напиши @hidemusicbot (подкаст) и название. В выдаче будут только выпуски YouTube Music до четырёх часов. Для длинных выпусков бот снижает битрейт."],
    ["Поиск","Нажми на значок сервиса рядом со строкой поиска, чтобы сменить площадку."],
    ["Карточки","Выбери тип рядом с заголовком. Текст песни и его расположение теперь в настройках карточки трека."],
    ["Друзья","Заявки собраны в одной строке. Раскрой её, чтобы принять или отклонить запрос."],
    ["Зимняя почта","Розыгрыш теперь над последним треком. Напиши Дрону Морозу."]
  ];
  openSheet(`<section class="updates"><h2>Что нового</h2>${changes.map(([name,body])=>`<article><b>${name}</b><p>${body}</p></article>`).join("")}
  <details><summary>Предыдущие обновления</summary>${WHATS_NEW.map(([name,body])=>`<article><b>${esc(name)}</b><p>${esc(body)}</p></article>`).join("")}</details>
  <button class="btn primary wide" data-action="news-ok">Готово</button></section>`);
}

async function saveSettings(patch, { rerender = true } = {}) {
  try {
    state.me = await api("/api/settings", patch);
    state.source = state.me.settings.source;
    if (rerender) state.tab === "cards" ? renderCards() : renderSettings();
    renderSources();
    haptic("light");
    return true;
  } catch (e) {
    toast(e.message, true);
    return false;
  }
}

// ---------- cards ----------
const STAT_KINDS = [["month", "Итоги"], ["artists", "Артисты"], ["tracks", "Треки"], ["recent", "Недавно"]];
const STAT_RANGES = [["week", "Неделя"], ["month", "Месяц"], ["year", "Год"]];

// The tall cards: what their preview shows, how a theme thumbnail of them is drawn.
const POSTERS = {
  friends: { setting: "friendsStyle", title: "Что слушают друзья",
    url: (style, small, page = 1) => mediaUrl("/media/friends.jpg", `&page=${page}${style ? `&style=${b64url(JSON.stringify(style))}` : ""}${small ? "&small=1" : ""}`) },
  stat: { setting: "statStyle", title: "Карточка статистики",
    url: (style, small) => mediaUrl("/media/stat.jpg", `&kind=${state.statKind}&range=${state.statRange}${style ? `&style=${b64url(JSON.stringify(style))}` : ""}${small ? "&small=1" : ""}`) },
  profile: { setting: "profileStyle", title: "Карточка профиля",
    url: (style, small) => mediaUrl("/media/profile.jpg", `${style ? `&style=${b64url(JSON.stringify(style))}` : ""}${small ? "&small=1" : ""}`) },
};

function linked() {
  const s = state.me.settings;
  return !!(s.statsfm || s.listenbrainz || s.lastfm);
}

// A row of ready-made themes for a tall card, the current one marked, and «Своя» opening the editor.
function posterThemes(target) {
  const style = state.me.settings[POSTERS[target].setting];
  const tiles = state.me.posterThemes.map((t) => `
    <button class="theme-tile${style.theme === t.code ? " active" : ""}" data-poster-theme="${t.code}" data-target="${target}">
      <img src="${POSTERS[target].url({ ...style, theme: t.code }, true)}" alt="" loading="lazy"><span>${esc(t.name)}</span></button>`);
  tiles.push(`<button class="theme-tile custom${style.theme === "custom" ? " active" : ""}" data-open-editor="${target}">
    <span class="tile-icon">${ICON.edit}</span><span>Своя</span></button>`);
  return `<div class="theme-strip">${tiles.join("")}</div>`;
}

function platformsHtml() {
  const me = state.me, s = me.settings;
  const chips = me.platforms.map((p) => `
    <button class="platform${s.platform === p.code ? " active" : ""}" data-platform="${p.code}">
      ${p.icon ? `<img class="platform-dot" src="${p.icon}" alt="">` : `<span class="platform-dot letter" style="background:${p.color}">${esc(p.name[0])}</span>`}${esc(p.name)}</button>`).join("");
  const custom = s.platform === "custom";
  return `<div class="platforms">${chips}
      <button class="platform${custom ? " active" : ""}" data-platform="custom"><span class="platform-dot other">${ICON.plus}</span>Другое</button>
      <button class="platform quiet${s.platform ? "" : " active"}" data-platform="">Не показывать</button>
    </div>
    ${custom ? `<div class="custom-app">
      <label class="app-icon" aria-label="Иконка приложения">
        ${me.platformIcon ? `<img src="${mediaUrl("/media/platform.png", `&v=${state.iconVersion}`)}" alt="">` : ICON.plus}
        <input type="file" id="platform-file" accept="image/*"></label>
      <div class="field"><input id="platform-name" aria-label="Название приложения" placeholder="Название приложения" maxlength="24" value="${esc(s.platformName)}" autocomplete="off">
        <button class="btn small" data-action="save-platform-name">Сохранить</button></div>
    </div>` : ""}`;
}

let cardVariant = 1;

function cardSettings() {
  const s = state.me.settings;
  return cardVariant === 2 && s.secondEnabled ? { ...s, ...s.secondCard } : s;
}

function saveCardSettings(patch, options) {
  return saveSettings({ ...patch, variant: cardVariant }, options);
}

let part=0;
function selectPart(i) {
 part=i;
 document.querySelectorAll("[data-xpart]").forEach(b=>b.classList.toggle("active",+b.dataset.xpart===i));
 document.querySelectorAll('#cards .block').forEach((el,k)=>el.hidden=k!==i);
 $("#card-kind").selectedIndex=i;
}
$("#card-kind").addEventListener("change",e=>selectPart(e.target.selectedIndex));
function renderCards() {
  if (!state.me.settings.secondEnabled) cardVariant = 1;
  const me = state.me, s = cardSettings();
  const ranged = ["artists", "tracks"].includes(state.statKind);
  const providers = [["statsfm","stats.fm"],["listenbrainz","ListenBrainz"],["lastfm","Last.fm"]].filter(([key]) => s[key]);
  const activeSource = s.statSource || providers[0]?.[0];
  const nowTheme = me.themes.find((t) => t.code === s.cardTheme)?.name || "";
  const lyricsTag = s.cardLyrics ? `1-${s.cardStyle?.lyricsSide || "left"}-${s.cardStyle?.lyricsLines || 4}-${s.cardStyle?.lyricsSize || "md"}` : "0";
  const linkSources = me.linkSources || [
    { code: "auto", name: "Авто" }, { code: "songlink", name: "Все площадки" }, { code: "spotify", name: "Spotify" },
    { code: "ytmusic", name: "YT Music" }, { code: "apple", name: "Apple Music" }, { code: "yandex", name: "Яндекс" },
    { code: "soundcloud", name: "SoundCloud" }, { code: "bandcamp", name: "Bandcamp" }, { code: "vk", name: "VK" },
  ];
  $("#cards").innerHTML = `
    <section class="block">
      <header class="block-head"><h2>Сейчас слушаю</h2><span class="meta-note">${esc(nowTheme)}</span></header>
      <div class="switch-row"><div>Вторая карточка<small>Дополнительный вариант для чата</small></div>
        <button class="switch${s.secondEnabled ? " on" : ""}" data-action="toggle-second" role="switch" aria-checked="${s.secondEnabled}" aria-label="Вторая карточка"></button></div>
      ${s.secondEnabled ? seg([[1, "Первая"], [2, "Вторая"]], cardVariant, "data-card-variant") : ""}
      <div class="np-preview" ${s.cardTheme?.startsWith("amp") ? 'style="aspect-ratio:auto"' : ""}><img src="${mediaUrl("/media/card.jpg", `&variant=${cardVariant}&theme=${s.cardTheme}&lyrics=${lyricsTag}${s.cardTheme === "custom" ? `&style=${b64url(JSON.stringify(s.cardStyle))}` : ""}`)}" alt="Карточка «сейчас слушаю»"></div>
      <div class="skin-label">Оформление</div><div class="theme-strip wide">${me.themes.filter((t) => t.code !== "custom").map((t) => `
        <button class="theme-tile${t.code === s.cardTheme ? " active" : ""}" data-set-theme="${t.code}">
          <img src="${mediaUrl("/media/card.jpg", `&variant=${cardVariant}&theme=${t.code}&small=1`)}" alt="" loading="lazy"><span>${esc(t.name)}</span></button>`).join("")}
        <button class="theme-tile custom${s.cardTheme === "custom" ? " active" : ""}" data-open-editor="now">
          <span class="tile-icon">${ICON.edit}</span><span>Настройки карточки</span></button></div>
      <div class="group-row stack"><div>Трек под карточкой<small>${Number(s.cardAttach) === 2 ? "Прикрепится в карточку по нажатию кнопки" : Number(s.cardAttach) ? "Его можно слушать прямо в чате" : "Отправляется только картинка"}</small></div>
        ${seg([[1, "Сразу"], [2, "По кнопке"], [0, "Без трека"]], Number(s.cardAttach), "data-set-attach")}</div>
      <div class="switch-row"><div>Ссылка на трек<small>Откроется в выбранном сервисе</small></div>
        <button class="switch${s.cardLink ? " on" : ""}" data-action="toggle-link" aria-label="Кнопка со ссылкой на трек"></button></div>
      ${s.cardLink ? `<div class="group-row stack"><span>Площадка для ссылки</span><div class="platforms">${linkSources.map((x) => `
        <button class="platform${(s.cardLinkSource || "auto") === x.code ? " active" : ""}" data-link-source="${x.code}">${serviceIcon(x.code)}${esc(x.name)}</button>`).join("")}</div></div>` : ""}

      ${linked() || s.lastfm || s.pushUrl ? `<button class="btn primary wide" data-action="share-now">${ICON.share}Отправить карточку</button>`
        : `<p class="note">Подключи источник в разделе «Сервисы», чтобы бот знал, что у тебя играет</p>`}
    </section>

    <section class="block">
      <header class="block-head"><h2>Статистика</h2><span class="meta-note">${providers.find(([k])=>k===activeSource)?.[1] || ""}</span></header>
      ${providers.length > 1 ? `<div class="gap-8" aria-label="Источник статистики">${seg(providers, activeSource, "data-stat-source")}</div>` : ""}
      ${seg(STAT_KINDS, state.statKind, "data-stat-kind")}
      ${ranged ? `<div class="gap-8">${seg(STAT_RANGES, state.statRange, "data-stat-range")}</div>` : ""}
      ${linked() ? `
        <div class="poster-preview" ${me.settings.statStyle?.theme?.startsWith("amp") ? 'style="aspect-ratio:auto"' : ""}><img id="stat-img" alt="" src="${POSTERS.stat.url(null)}"
          onerror="this.replaceWith(Object.assign(document.createElement('p'), {className: 'note', textContent: 'Пока нечего показать: послушай что-нибудь, и статистика появится'}))"></div>
        ${posterThemes("stat")}
        <div class="btn-row">
          <button class="btn primary" data-action="stat-share">${ICON.share}Поделиться</button>
          <button class="btn" data-action="stat-send">${ICON.download}В чат</button></div>`
        : `<p class="note">Итоги месяца, топы и последние треки берутся из stats.fm, Last.fm или ListenBrainz. Подключи один из сервисов ниже</p>`}
    </section>

    <section class="block">
      <header class="block-head"><h2>Что слушают друзья</h2></header>
      <div class="poster-preview" style="aspect-ratio:${me.friendCount + Number(!!me.settings.friendsStyle?.showSelf) > 6 ? 1 : '4/5'}"><img id="friends-img" src="${POSTERS.friends.url(null)}" loading="lazy" alt="Что слушают друзья"></div>
      ${(me.friendCount + Number(!!me.settings.friendsStyle?.showSelf)) > 6 ? `<div class="chip-row">${Array.from({ length: Math.ceil((me.friendCount + Number(!!me.settings.friendsStyle?.showSelf)) / 6) }, (_, i) =>
        `<button class="chip${i ? "" : " selected"}" data-action="friend-page" data-page="${i+1}">${i+1}</button>`).join("")}</div>` : ""}
      <div class="switch-row"><div>Показывать меня на карточке<small>Мой трек займёт первое место из шести</small></div>
        <button class="switch${me.settings.friendsStyle?.showSelf ? " on" : ""}" data-action="friend-self" role="switch" aria-checked="${!!me.settings.friendsStyle?.showSelf}" aria-label="Показывать меня на карточке"></button></div>
      <div class="switch-row"><div>Аватарки друзей<small>Рядом с именем в списке и сетке. Если фото нет, появится буква.</small></div>
        <button class="switch${me.settings.friendsStyle?.showFriendAvatars ? " on" : ""}" data-action="friend-face" role="switch" aria-checked="${!!me.settings.friendsStyle?.showFriendAvatars}" aria-label="Аватарки друзей"></button></div>
      ${posterThemes("friends")}
      <div class="btn-row">
        ${me.friendCount ? `<button class="btn primary" data-action="friend-board">${ICON.share}Поделиться</button>`
          : `<button class="btn primary" data-tab="friends">Добавить друзей</button>`}
      </div>
    </section>

    <section class="block">
      <header class="block-head"><h2>Профиль</h2><span class="meta-note">${linked() ? "по твоим прослушиваниям" : "по скачанным трекам"}</span></header>
      <div class="poster-preview" ${me.settings.profileStyle?.theme?.startsWith("amp") ? 'style="aspect-ratio:auto"' : ""}><img src="${POSTERS.profile.url(null)}" alt="Карточка профиля"></div>
      ${posterThemes("profile")}
      <button class="btn primary wide" data-action="share-profile">${ICON.share}Поделиться профилем</button>
    </section>

    <section class="block">
      <header class="block-head"><h2>Где ты слушаешь</h2></header>
      <p class="note first">Значок приложения появится на всех карточках</p>
      ${platformsHtml()}
    </section>

    <section class="block">
      <header class="block-head"><h2>Источники музыки</h2></header>
      <button class="btn wide" data-action="yn-settings">${serviceIcon("yandex")} Яндекс Музыка · подключение</button>
      <h3>Spotify и Apple Music · stats.fm</h3>
      <div class="field"><input id="statsfm" aria-label="Ник на stats.fm" placeholder="Ник или ссылка на профиль stats.fm" value="${esc(s.statsfm || "")}" autocomplete="off">
        <button class="btn small" data-action="save-statsfm">${s.statsfm ? "Сохранить" : "Подключить"}</button></div>
      <p class="note">${s.statsfm ? "Подключено. " : ""}Установи stats.fm и войди через Spotify или Apple Music, в приватности оставь «Сейчас играет» включённым. Со Spotify бот знает трек и секунду прямо сейчас, с Apple Music — трек, как только он доиграет (так отдаёт сама Apple)</p>
      <h3>Lane, SoundCloud · ListenBrainz</h3>
      <div class="field"><input id="listenbrainz" aria-label="Ник на ListenBrainz" placeholder="Ник на ListenBrainz" value="${esc(s.listenbrainz || "")}" autocomplete="off">
        <button class="btn small" data-action="save-listenbrainz">${s.listenbrainz ? "Сохранить" : "Подключить"}</button></div>
      <p class="note">${s.listenbrainz ? "Подключено. " : ""}Заведи бесплатный аккаунт на listenbrainz.org. На Android поставь Pano Scrobbler, включи в нём ListenBrainz и отметь свой плеер, в браузере то же делает Web Scrobbler. Бот сам посчитает итоги и топы по истории</p>
      <h3>iPhone и Apple Music</h3>
      <ol class="steps">
        <li>В Apple Music нажми <b>«⋯»</b> у песни (или на экране плеера) → <b>«Поделиться»</b> → <b>Telegram</b> → <b>@${esc(me.bot)}</b></li>
        <li>Бот пришлёт трек и запомнит, что ты его слушаешь. Дальше пиши <code>@${esc(me.bot)}</code> в любом чате: там карточка с этой песней</li>
      </ol>
      <details class="more-ways"><summary>Автоматически, через «Команды»</summary>
      ${s.pushUrl ? `
        <div class="field"><input id="push-url" readonly aria-label="Твоя ссылка для Команд" value="${esc(location.origin + s.pushUrl)}">
          <button class="btn small" data-action="copy-push">Скопировать</button></div>
        <ol class="steps">
          <li>Открой «Команды», нажми «+» и добавь действие <b>«Текущая песня»</b></li>
          <li>Добавь <b>«Получить содержимое URL»</b> и вставь туда ссылку выше. Нажми стрелку: метод <b>POST</b>, тело запроса <b>JSON</b></li>
          <li>Добавь в JSON текстовые поля <b>title</b>, <b>artist</b>, <b>album</b>, <b>duration</b>. В каждое вставь переменную «Текущая песня» и выбери Название, Исполнитель, Альбом и Длительность</li>
          <li>Запускай команду с виджета или двойным стуком по задней крышке (Настройки → Универсальный доступ → Касание → Касание задней панели)</li>
        </ol>
        <p class="note">Ссылка личная, не показывай её никому</p>
        <div class="btn-row"><button class="btn small" data-action="push-new">Новая ссылка</button>
          <button class="btn small ghost" data-action="push-off">Отключить</button></div>`
      : `<p class="note">Один раз собрать команду, потом песня уходит боту одним касанием, без «Поделиться»</p>
        <button class="btn small" data-action="push-new">Получить ссылку</button>`}
      </details>
      <h3>Скробблер · ПК, Android и Discord</h3>
      <button class="btn small" data-action="scb-open">Мои скробблы</button>
      ${s.pushToken ? `
        <ol class="steps">
          <li><b>ПК:</b> ${s.scrobblerExe ? `<button class="btn small" data-action="get-scrobbler">Скачать для Windows</button>` : "скачай HideMusic Scrobbler (скоро)"}, запусти и вставь ссылку: <button class="btn small" data-action="copy-push">Скопировать ссылку</button>
            <br>Он берёт трек из любого плеера Windows, шлёт боту и ставит в Discord статус «Слушает». Когда ПК молчит, в Discord видно, что играет на телефоне</li>
          <li><b>Android:</b> <button class="btn small" data-action="get-apk">Скачать APK</button> Вставь ту же ссылку и разреши доступ к уведомлениям для чтения плеера.</li>
          <li>Или в Pano Scrobbler добавь сервис <b>ListenBrainz</b> → свой сервер. Адрес: <code>${esc(location.origin)}/lb/</code>, токен: <code>${esc(s.pushToken)}</code></li>
        </ol>
        <p class="note">Ссылка и токен личные, не показывай их никому</p>`
      : `<p class="note">Свой скробблер: трек с ПК и Android сразу попадает в карточки и статистику, а на ПК ещё и в статус Discord</p>
        <button class="btn small" data-action="push-new">Включить</button>`}
      <h3>Last.fm</h3>
        <p class="note">Для текущего трека и статистики нужны ник и <a href="https://www.last.fm/api/account/create" target="_blank" rel="noopener">API key Last.fm</a>. В итогах Last.fm показываем число скробблов за 30 дней. Ключ хранится на сервере HideMusic. Shared secret сюда не вводи.</p>
        <div class="field"><input id="lastfm-key" type="password" maxlength="32" aria-label="API key Last.fm" autocomplete="off" placeholder="${s.lastfmKeySaved ? "Ключ сохранён" : me.lastfmEnabled ? "Используется ключ бота" : "API key"}"></div>
        <div class="field"><input id="lastfm" aria-label="Ник на Last.fm" placeholder="Ник на Last.fm" value="${esc(s.lastfm || "")}" autocomplete="off">
          <button class="btn small" data-action="save-lastfm">Сохранить</button></div>
        ${s.lastfm ? '<button class="btn small" data-action="off-lastfm">Отключить и удалить ключ</button>' : ""}
    </section>
    ${me.inline ? `<p class="note foot">В любом чате напиши <code>@${esc(me.bot)}</code> и пробел: там карточка «сейчас слушаю» и вся статистика</p>` : ""}`;
  selectPart(part);
}

async function applyPosterTheme(target, code) {
  const values = state.me.posterThemes.find((t) => t.code === code)?.values || {};
  const style = { ...state.me.settings[POSTERS[target].setting], ...values, theme: code };
  haptic("light");
  return saveSettings({ [POSTERS[target].setting]: style });
}

async function uploadPlatformIcon(e) {
  const file = e.target.files?.[0];
  if (!file) return;
  toast("Загружаю иконку…");
  try {
    const body = await shrinkImage(file);
    const res = await fetch("/api/platform/icon", {
      method: "POST", body,
      headers: { Authorization: `tma ${tg?.initData || ""}`, "Content-Type": body.type || "application/octet-stream" },
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || "Не получилось загрузить");
    state.me = data;
    state.iconVersion += 1;
    renderCards();
    toast("Иконка сохранена");
  } catch (err) {
    toast(err.message, true);
  }
}

async function shareStat(action) {
  const body = { kind: state.statKind, range: state.statRange };
  if (action === "send") {
    toast("Отправляю…");
    try { await api("/api/stats/send", body); haptic("success"); toast("Карточка уже в чате с ботом"); }
    catch (e) { toast(e.message, true); }
    return;
  }
  if (!tg?.shareMessage) return toast("Обнови Telegram, чтобы делиться карточками", true);
  toast("Готовлю карточку…");
  try {
    const { id } = await api("/api/stats/share", body);
    tg.shareMessage(id, (sent) => { if (sent) { haptic("success"); toast("Карточка отправлена"); } });
  } catch (e) { toast(e.message, true); }
}

// The share sheet opens over the app: it stays open. `key`: a card for that track, else what's playing.
async function shareCard(key) {
  if (!tg?.shareMessage) return tg?.switchInlineQuery?.(key ? `card:${key}` : "", ["users", "groups", "channels"]);
  toast(Number((key ? state.me.settings : cardSettings()).cardAttach) === 1 ? "Готовлю карточку и трек…" : "Готовлю карточку…");
  try {
    const { id, key: sentKey } = await api("/api/share-card", key ? { key } : { variant: cardVariant });
    tg.shareMessage(id, (sent) => {
      if (!sent) return;
      haptic("success");
      toast("Карточка отправлена");
      if (sentKey) api("/api/card-sent", { key: sentKey }).catch(() => {});
    });
  } catch (e) {
    toast(e.message, true);
  }
}

let friendMode = "telegram";
const friendServices = { telegram: "Telegram", statsfm: "stats.fm", listenbrainz: "ListenBrainz" };
let friendList = [];
let friendSearchId = 0;
const friendApi = (action, params = {}) => api("/api/friends", { action, ...params });

function face(url) {
  return url ? `<img class="profile-face" alt="" loading="lazy" src="${esc(url)}">` : "";
}
document.addEventListener("error", e => {
  if (e.target?.classList?.contains("profile-face")) e.target.remove();
}, true);
function friendHeader(p, control) {
  return `<div class="friend-head"><span class="friend-icon ${p.service}">${esc(Array.from(p.display || p.name)[0]?.toUpperCase())}${face(p.avatar)}</span>
    <div><b>${esc(p.display || p.name)}</b><small>${esc(friendServices[p.service])}${p.service === "statsfm" && p.display ? " · " + esc(p.name) : ""}${p.username ? " · @" + esc(p.username) : ""}</small></div>${control}</div>`;
}

function nicknameField(p, adding) {
  return `<div class="field">
    <input aria-label="Ник для карточек" maxlength="32" autocomplete="off" placeholder="${adding ? "Ник (необязательно)" : esc(p.name)}" value="${esc(p.display || "")}">
    ${adding ? `<button class="btn small primary" data-action="friend-add" data-service="statsfm" data-name="${esc(p.name)}">Добавить</button>`
      : `<button class="btn small primary" data-action="friend-rename" data-id="${p.id}">Сохранить</button>`}
  </div><p class="note">${adding ? "Ник будет виден на карточках друзей." : "Оставь поле пустым, чтобы вернуть имя из stats.fm."}</p>`;
}

async function findFriends(e) {
  e.preventDefault();
  const id = ++friendSearchId;
  const name = $("#friend-name").value.trim();
  const box = $("#friend-matches");
  if (!name) { box.innerHTML = ""; return; }
  box.innerHTML = '<p class="note">Ищу профили…</p>';
  try {
    const service = friendMode === "telegram" ? "telegram" : undefined;
    const { matches, errors } = await friendApi("search", { name, service, discover: !service });
    if (id !== friendSearchId) return;
    box.innerHTML = matches.map(p => {
      if (p.service === "telegram") {
        const label = { accepted: "В друзьях", incoming: "Входящая заявка", outgoing: "Заявка отправлена" }[p.status];
        return friendHeader(p, label ? `<small>${label}</small>` :
          `<button class="btn small" data-action="friend-add" data-service="telegram" data-name="${esc(p.lookup)}">Добавить</button>`);
      }
      const added = friendList.some(x => x.service === p.service && x.name.toLowerCase() === p.name.toLowerCase());
      if (!added && p.service === "statsfm") return friendHeader(p, "") + nicknameField({ ...p, display: (p.display || "").slice(0, 32) }, true);
      return friendHeader(p, added ? '<small>В друзьях</small>' :
        `<button class="btn small" data-action="friend-add" data-service="${p.service}" data-name="${esc(p.name)}">Добавить</button>`);
    }).join("") + (matches.length ? "" : `<p class="note">${errors.map(esc).join("<br>")}</p>`);
  } catch (e) { if (id === friendSearchId) box.innerHTML = `<p class="note">${esc(e.message)}</p>`; }
}

function friendSong(song, index, own = false) {
  const cover = /^https:\/\//i.test(song.cover || "") ? `<img src="${esc(song.cover)}" referrerpolicy="no-referrer" alt="">` : ICON.note;
  return `<div class="friend-song"><span class="friend-art">${cover}</span><div>
    ${!index ? `<small class="${song.playing ? "friend-live" : ""}">${song.playing ? (own ? "Сейчас слушаю" : "Сейчас слушает") : "Последний трек"}</small>` : ""}
    <b>${esc(song.title)}</b><small>${esc(song.artist)}</small></div>
    <button class="icon-btn" data-action="friend-share" data-token="${song.token}" data-loaded="${Date.now()}" aria-label="Отправить через бота">${ICON.share}</button></div>`;
}

function refreshOwnSong() {
  const box = $("#friend-songs-0");
  if (state.tab !== "friends" || document.hidden || state.overlay || !box || box.dataset.busy) return;
  if (box.dataset.history !== "yes") void friendSongs(0, false, true);
}
setInterval(refreshOwnSong, 15000);
document.addEventListener("visibilitychange", refreshOwnSong);
window.addEventListener("pageshow", refreshOwnSong);

async function friendSongs(id, history = false, quiet = false) {
  const box = $("#friend-songs-" + id);
  if (!box) return;
  const marker = String(Number(box.dataset.version || 0) + 1);
  box.dataset.version = marker;
  box.dataset.busy = marker;
  box.dataset.history = history ? "yes" : "no";
  if (!quiet) box.innerHTML = '<p class="note">Загружаю треки…</p>';
  try {
    const { songs } = await friendApi(history ? "history" : "now", { id });
    if (box.dataset.version !== marker) return;
    box.innerHTML = songs.map((song, i) => friendSong(song, i, id === 0)).join("") || (id === 0 ? '<p class="note">Здесь появится твой последний трек</p>' : "") || '<p class="note">Нет открытых прослушиваний</p>';
    if (history && songs.length === 1) box.innerHTML += '<p class="note">Других треков пока нет</p>';
  } catch (e) {
    if (box.dataset.version === marker && !quiet) box.innerHTML = `<p class="note">${esc(e.message)}</p>`;
  } finally {
    if (box.dataset.busy === marker) delete box.dataset.busy;
  }
}

let friendRenderId = 0;
async function renderFriends(data) {
  const id = ++friendRenderId;
  void friendSongs(0);
  const list = $("#friend-list");
  list.innerHTML = skeleton(2);
  try {
    const { profiles, pending: requests = [] } = data || await friendApi("list");
    if (id !== friendRenderId) return;
    friendList = profiles;
    state.me.friendCount = profiles.length;
    $("#friend-board").hidden = !profiles.length;
    $("#friend-board").innerHTML = ICON.share + "Поделиться музыкой друзей";
    $("#friend-requests").innerHTML = requests.length ? `
      <details class="requests"><summary>Заявки в друзья <b>${requests.length}</b></summary>
      <p class="note">Друзья видят треки друг друга, включая скачанные в боте.</p>
      ${requests.map(p => `<section class="card friend-card">
        ${friendHeader(p, "")}
        <small>${p.incoming ? "Хочет добавить тебя в друзья" : "Ждём подтверждения"}</small>
        <div class="btn-row">${p.incoming ? `<button class="btn small primary" data-action="friend-accept" data-id="${p.id}">Принять</button>` : ""}
        <button class="btn small" data-action="${p.incoming ? "friend-decline" : "friend-remove"}" data-request="1" data-id="${p.id}">${p.incoming ? "Отклонить" : "Отменить заявку"}</button></div>
      </section>`).join("")}</details>` : "";
    list.innerHTML = profiles.map(p => `<section class="card friend-card">
      ${friendHeader(p, `${p.service === "statsfm" ? `<button class="icon-btn" aria-label="Изменить ник" data-action="friend-nick" data-id="${p.id}">${ICON.edit}</button>` : ""}<button class="icon-btn" data-action="friend-remove" data-id="${p.id}" aria-label="Убрать из друзей">${ICON.close || "×"}</button>`)}
      ${p.service === "statsfm" ? `<div id="friend-nick-${p.id}" hidden>${nicknameField(p, false)}</div>` : ""}
      <div id="friend-songs-${p.id}"></div>
      <button class="btn small" data-action="friend-history" data-id="${p.id}">Недавние треки</button>
    </section>`).join("") || empty("note", "Здесь появится музыка друзей", "Добавь друга из Telegram или найди его профиль в музыкальном сервисе.");
    const pending = [...profiles];
    async function worker() {
      while (pending.length && friendRenderId === id && state.tab === "friends") await friendSongs(pending.shift().id);
    }
    await Promise.all([worker(), worker(), worker()]);
  } catch (e) { list.innerHTML = `<p class="note">${esc(e.message)}</p>`; }
}

async function friendAction(el) {
  const { action, service, name, token, id } = el.dataset;
  if (action === "friend-self" || action === "friend-face") {
    const style = state.me.settings.friendsStyle || {};
    el.disabled = true;
    try {
      const key = action === "friend-self" ? "showSelf" : "showFriendAvatars";
      return await saveSettings({ friendsStyle: { ...style, [key]: !style[key] } });
    } finally { el.disabled = false; }
  }
  if (action === "friend-mode") {
    friendMode = el.dataset.mode;
    ++friendSearchId;
    $("#friend-matches").innerHTML = "";
    $("#friend-mode").querySelectorAll("button").forEach(b => b.classList.toggle("active", b === el));
    const telegram = friendMode === "telegram";
    $("#friend-help").textContent = telegram
      ? "Ищи по точному нику или ID пользователя HideMusic. Друзья видят текущие и недавние треки друг друга, включая скачанные в боте."
      : "В stats.fm можно искать по части имени. Для точного поиска вставь ссылку или @ник. ListenBrainz ищет по точному нику.";
    $("#friend-name").placeholder = telegram ? "@ник, t.me или ID" : "Имя, @ник или ссылка";
    $("#friend-name").value = "";
    return;
  }
  if (action === "friend-page") {
    $("#friends-img").src = POSTERS.friends.url(null, false, Number(el.dataset.page));
    el.parentElement.querySelectorAll("button").forEach(b => b.classList.toggle("selected", b === el));
    return;
  }
  if (action === "friend-board") {
    if (!tg?.shareMessage) return tg?.switchInlineQuery?.("Что слушают друзья", ["users", "groups", "channels"]);
    el.disabled = true;
    toast("Собираю карточку друзей…");
    try {
      const prepared = await friendApi("board");
      tg.shareMessage(prepared.id, sent => { if (sent) haptic("success"); });
    } catch (e) { toast(e.message, true); }
    finally { el.disabled = false; }
    return;
  }
  if (action === "friend-nick") {
    const box = $("#friend-nick-" + id);
    box.hidden = !box.hidden;
    if (!box.hidden) box.querySelector("input").focus();
    return;
  }
  if (action === "friend-refresh") return renderFriends();
  if (action === "friend-history") return friendSongs(Number(id), true);
  if (action === "friend-share") {
    try {
      if (Date.now() - Number(el.dataset.loaded) > 590000) return toast("Нажми «Обновить», чтобы получить свежие треки", true);
      if (!tg?.switchInlineQuery) throw new Error();
      tg.switchInlineQuery("friend:" + token, ["users", "groups", "channels"]);
    } catch { toast("В чате введи @" + state.me.bot + " друзья и ник", true); }
    return;
  }
  if (action === "friend-remove" && !el.dataset.request && !await confirmDialog(Number(id) < 0 ? "Удалить друга и закрыть взаимный доступ к трекам?" : "Убрать этот профиль из друзей?")) return;
  el.disabled = true;
  try {
    const add = action === "friend-add";
    const params = add ? { service, name } : { id: Number(id) };
    if ((add && service === "statsfm") || action === "friend-rename") {
      params.nickname = el.closest(".field").querySelector("input").value.trim();
    }
    const data = await friendApi(action.slice("friend-".length), params);
    if (action === "friend-rename") toast(params.nickname ? "Ник сохранён" : "Ник сброшен");
    if (add && service === "telegram") toast(data.notified === false
      ? "Заявка сохранена. Уведомление в Telegram не доставлено."
      : data.notified ? "Заявка отправлена" : "Проверь раздел «Заявки»");
    if (action === "friend-accept") toast("Теперь вы друзья");
    ++friendSearchId;
    $("#friend-name").value = "";
    $("#friend-matches").innerHTML = "";
    haptic("success");
    await renderFriends(data);
  } catch (e) { toast(e.message, true); }
  finally { el.disabled = false; }
}

$("#friend-search").addEventListener("submit", findFriends);
$("#friend-name").addEventListener("input", () => { ++friendSearchId; $("#friend-matches").innerHTML = ""; });

// ---------- tabs and back button ----------
function showTab(tab) {
  state.tab = tab;
  document.querySelectorAll(".page").forEach((p) => { p.hidden = p.id !== `page-${tab}`; });
  document.querySelectorAll(".tabbar button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  window.scrollTo(0, 0); $("#app").scrollTop=0;
  if (state.overlay) closeOverlay();
  if (tab === "library") renderLibrary();
  if (tab === "friends") {
    $("#friend-hint").textContent = `В любом чате набери @${state.me.bot} друзья и ник, чтобы отправить карточку друга.`;
    renderFriends();
  }
  if (tab === "cards") renderCards();
  if (tab === "settings") renderSettings();
  if (tab === "search" && !state.results) renderHome();
  updateBack();
}

function updateBack() {
  const need = !$("#sheet").hidden || state.overlay || (state.tab === "search" && state.results?.kind === "collection");
  if (!tg?.BackButton) return;
  need ? tg.BackButton.show() : tg.BackButton.hide();
}

function goBack() {
  if (!$("#sheet").hidden) return closeSheet();
  if (state.overlay) return closeOverlay();
  if (state.results?.kind === "collection") return $("#clear").click();
}

// ---------- bottom sheet and prompt ----------
let sheetResolve = null;
function openSheet(html) {
  $("#sheet").innerHTML = html;
  $("#sheet").hidden = false;
  $("#sheet-backdrop").hidden = false;
  updateBack();
}

function closeSheet(value = null) {
  if (typeof recorder !== "undefined" && recorder && recorder.state !== "inactive") {
    recorder.cancelled = true;
    try { recorder.stop(); } catch {}
  }
  $("#sheet").hidden = true;
  $("#sheet-backdrop").hidden = true;
  if (sheetResolve) { sheetResolve(value); sheetResolve = null; }
  updateBack();
}

function confirmDialog(message) {
  return new Promise((resolve) => {
    if (tg?.showConfirm) tg.showConfirm(message, (ok) => resolve(Boolean(ok)));
    else resolve(window.confirm(message));
  });
}

function promptSheet(title, { placeholder = "", value = "", button = "Готово" } = {}) {
  openSheet(`<h3>${esc(title)}</h3>
    <form class="field" id="prompt-form"><input id="prompt-input" placeholder="${esc(placeholder)}" value="${esc(value)}" autocomplete="off">
    </form><button class="btn" data-action="prompt-ok">${esc(button)}</button>`);
  const input = $("#prompt-input");
  setTimeout(() => input.focus(), 250);
  $("#prompt-form").addEventListener("submit", (e) => { e.preventDefault(); closeSheet(input.value.trim()); });
  return new Promise((resolve) => { sheetResolve = resolve; });
}

function sheetItem(action, icon, label, extra = "", cls = "") {
  return `<button class="sheet-item ${cls}" data-sheet="${action}" ${extra}>${ICON[icon] || icon}<span>${esc(label)}</span></button>`;
}

function trackMenu(key, listId) {
  const t = state.tracks.get(key);
  if (!t) return;
  const list = state.lists.get(listId);
  const items = [
    sheetItem("download", "download", "Отправить в чат"),
    sheetItem("fav", "heart", t.favorite ? "Убрать из избранного" : "В избранное"),
    sheetItem("add-to-playlist", "list", "Добавить в плейлист"),
    state.me.inline ? sheetItem("share-card", "card", "Поделиться карточкой") : "",
    sheetItem("animated", "disc", "Кружок с пластинкой"),
    sheetItem("cut", "cut", "Нарезать: рингтон, голосовое, кружок"),
    t.artist ? sheetItem("artist", "user", `Ещё от ${t.artist.split(",")[0]}`) : "",
    list?.playlistId ? sheetItem("remove-from-playlist", "trash", "Убрать из плейлиста", "", "danger") : "",
  ];
  openSheet(`<div class="sheet-head">${t.cover ? `<img src="${esc(t.cover)}" alt="">` : '<div class="ph"></div>'}
    <div class="meta"><div class="t">${esc(t.title)}</div><div class="s">${esc(t.artist)}</div></div></div>
    <div data-key="${esc(key)}" data-playlist="${list?.playlistId ?? ""}">${items.join("")}</div>`);
}

async function addToPlaylistMenu(keys) {
  let playlists = [];
  try { ({ playlists } = await api("/api/playlists")); } catch (e) { return toast(e.message, true); }
  openSheet(`<h3>Добавить в плейлист</h3>
    ${sheetItem("pl-new", "plus", "Создать")}
    ${playlists.map((p) => `<button class="sheet-item" data-sheet="pl-pick" data-id="${p.id}"><div class="crate">${collage(p.covers)}</div><span>${esc(p.title)}</span></button>`).join("")}`);
  $("#sheet").dataset.keys = JSON.stringify(keys);
}

async function playlistMenu() {
  openSheet(`<h3>${esc(state.overlay.title)}</h3>
    ${sheetItem("pl-rename", "edit", "Переименовать")}
    ${sheetItem("pl-share", "share", "Поделиться ссылкой")}
    ${sheetItem("pl-delete", "trash", "Удалить плейлист", "", "danger")}`);
}
async function onSheetAction(el) {
  const action = el.dataset.sheet;
  const holder = el.closest("[data-key]");
  const key = holder?.dataset.key;
  switch (action) {
    case "add-to-playlist": return addToPlaylistMenu([key]);
    case "fav": closeSheet(); return toggleFavorite(key);
    case "download": closeSheet(); return download([key]);
    case "share-card": closeSheet(); return shareCard(key);
    case "artist": closeSheet(); return setQuery(state.tracks.get(key).artist.split(",")[0]);
    case "remove-from-playlist": {
      const id = holder.dataset.playlist;
      try { showOverlay(await api(`/api/playlists/${id}/remove`, { key })); toast("Убрано из плейлиста"); } catch (e) { toast(e.message, true); }
      break;
    }
    case "pl-new": {
      const keys = JSON.parse($("#sheet").dataset.keys || "[]");
      const title = await promptSheet("Название плейлиста", { placeholder: "Например, «В дорогу»", button: "Создать" });
      if (!title) return;
      try { await api("/api/playlists", { title, keys }); toast(`Плейлист «${title}» создан`); haptic("success"); } catch (e) { toast(e.message, true); }
      return;
    }
    case "pl-pick": {
      const keys = JSON.parse($("#sheet").dataset.keys || "[]");
      try {
        const { added } = await api(`/api/playlists/${el.dataset.id}/add`, { keys });
        toast(added ? `Добавлено: ${added}` : "Уже есть в плейлисте"); haptic("success");
      } catch (e) { toast(e.message, true); }
      break;
    }
    case "pl-rename": {
      const title = await promptSheet("Новое название", { value: state.overlay.title, button: "Сохранить" });
      if (!title) return;
      try { showOverlay(await api(`/api/playlists/${state.overlay.id}/rename`, { title })); } catch (e) { toast(e.message, true); }
      return;
    }
    case "pl-share": {
      closeSheet();
      const link = state.overlay.shareLink;
      tg?.openTelegramLink?.(`https://t.me/share/url?url=${encodeURIComponent(link)}&text=${encodeURIComponent(`🎧 Плейлист «${state.overlay.title}»`)}`);
      return;
    }
    case "pl-delete": {
      closeSheet();
      const ok = await new Promise((resolve) => tg?.showConfirm ? tg.showConfirm(`Удалить «${state.overlay.title}»?`, resolve) : resolve(confirm("Удалить плейлист?")));
      if (!ok) return;
      try { await api(`/api/playlists/${state.overlay.id}/delete`, {}); closeOverlay(); toast("Плейлист удалён"); } catch (e) { toast(e.message, true); }
      return;
    }
    case "cut": return openCutter(key);
    case "animated": {
      closeSheet();
      try {
        const { jobs } = await api("/api/animated", { key });
        jobs.forEach((job) => state.jobs.set(job.key, job));
        toast("Кручу пластинку, пришлю кружок в чат секунд через 20");
        startPolling();
      } catch (e) { toast(e.message, true); }
      return;
    }
  }
  closeSheet();
}
// ---------- downloads (to the chat with the bot) ----------
let polling = null;

async function download(keys) {
  keys = keys.filter((k) => !["queued", "running"].includes(state.jobs.get(k)?.state));
  if (!keys.length) return;
  haptic("light");
  try {
    const { jobs } = await api("/api/download", { keys });
    jobs.forEach((job) => { state.jobs.set(job.key, job); refreshTrack(job.key); });
    if (keys.length > 1) toast(`В очереди ${jobs.length} ${plural(jobs.length, TRACKS)}, отправлю в чат`);
    startPolling();
  } catch (e) {
    toast(e.message, true);
  }
}

function startPolling() {
  if (polling) return;
  polling = setInterval(async () => {
    try {
      const { jobs } = await api("/api/jobs");
      const latest = new Map(jobs.map((job) => [job.key, job]));  // later jobs win
      let active = false;
      for (const job of latest.values()) {
        const prev = state.jobs.get(job.key);
        active ||= ["queued", "running"].includes(job.state);
        if (prev?.id === job.id && prev.state === job.state && prev.stage === job.stage && prev.percent === job.percent) continue;
        state.jobs.set(job.key, job);
        refreshTrack(job.key);
        if (prev?.state === job.state) continue;
        if (job.state === "done") {
          haptic("success");
          toast(job.kind === "cut" ? "Отрывок уже в чате" : job.kind === "anim" ? "Кружок уже в чате" : `«${job.title}» уже в чате`);
        }
        if (job.state === "error") { haptic("error"); toast(job.error || "Не получилось скачать", true); }
      }
      if (!active) { clearInterval(polling); polling = null; }
    } catch {}
  }, 900);
}

// ---------- favorites ----------
async function toggleFavorite(key) {
  const t = state.tracks.get(key);
  if (!t) return;
  t.favorite = !t.favorite;
  refreshTrack(key);
  haptic("light");
  try {
    const { favorite } = await api("/api/favorite", { key });
    t.favorite = favorite;
    refreshTrack(key);
    if (state.tab === "library" && state.libTab === "favorites" && !state.overlay) renderLibrary();
  } catch (e) {
    t.favorite = !t.favorite;
    refreshTrack(key);
    toast(e.message, true);
  }
}

// ---------- events ----------
document.addEventListener("click", async (e) => {
  if (e.target.closest("#sheet-backdrop")) return closeSheet();
  const panelSw = e.target.closest("[data-panel-color]");
  if (panelSw) return setPanelColor(panelSw.dataset.panelColor);
  const add = e.target.closest("[data-add]");
  if (add) return addElement(add.dataset.add);
  const elAct = e.target.closest("[data-el-action]");
  if (elAct) return elAction(elAct.dataset.elAction);
  const elSet = e.target.closest("[data-el-set]");
  if (elSet) {
    const [k, raw] = elSet.dataset.elSet.split(":");
    setEl(k, /^\d+$/.test(raw) ? Number(raw) : raw === "true" ? true : raw === "false" ? false : raw);
    haptic("light");
    return refreshPanel();
  }
  const dest=e.target.closest("[data-chapter]");
  if(dest){document.querySelectorAll("#cards .block")[+dest.dataset.chapter]?.scrollIntoView({block:"start"});return}
  const record=e.target.closest("[data-record]");if(record)return trackMenu(record.dataset.record);
  const sheetEl = e.target.closest("[data-sheet]");
  if (sheetEl) return onSheetAction(sheetEl);

  const el = e.target.closest("[data-action],[data-tab],[data-source],[data-query],[data-set-source],[data-set-quality],[data-card-variant],[data-set-theme],[data-set-attach],[data-link-source],[data-lyrics-side],[data-lyrics-lines],[data-lyrics-size],[data-admin-ban],[data-admin-page],[data-lib],[data-playlist],[data-cut-format],[data-style-set],[data-style-toggle],[data-style-grad],[data-app-theme],[data-daily-hour],[data-daily-source],[data-stat-kind],[data-stat-source],[data-stat-range],[data-poster-theme],[data-open-editor],[data-platform],[data-ed-theme]");
  if (!el) return;
  const row = el.closest(".track");
  const key = row?.dataset.key;
  const listId = el.closest(".list")?.dataset.list;

  if(el.id==="toHistory")state.libTab="history"; if (el.dataset.tab) return showTab(el.dataset.tab);
  if (el.dataset.action?.startsWith("friend-")) return friendAction(el);
  if (el.dataset.action==="scb-open") {state.libTab="scrobbles";return showTab("library");}
  if (el.dataset.lib) { state.libTab = el.dataset.lib; return renderLibrary(); }
  if (el.dataset.playlist && !el.dataset.action) return openPlaylist(el.dataset.playlist);
  if (el.dataset.source) {
    if (el.dataset.source === state.source) return;
    state.source = el.dataset.source;
    renderSources();
    haptic("light");
    saveSettings({ source: state.source }, { rerender: false });
    if ($("#q").value.trim()) search($("#q").value, { remember: false });
    return;
  }
  if (el.dataset.query) return setQuery(el.dataset.query);
  if (el.dataset.setSource) return saveSettings({ source: el.dataset.setSource });
  if (el.dataset.setQuality) return saveSettings({ quality: Number(el.dataset.setQuality) });
  if (el.dataset.setTheme === "custom") return openEditor("now");
  if (el.dataset.openEditor) return openEditor(el.dataset.openEditor);
  if (el.dataset.posterTheme) return applyPosterTheme(el.dataset.target, el.dataset.posterTheme);
  if (el.dataset.edTheme) return applyEditorTheme(el.dataset.edTheme);
  if (el.dataset.platform !== undefined) {
    haptic("light");
    return saveSettings({ platform: el.dataset.platform || null });
  }
  if (el.dataset.cardVariant) {
    cardVariant = Number(el.dataset.cardVariant);
    return renderCards();
  }
  if (el.dataset.setTheme) return saveCardSettings({ cardTheme: el.dataset.setTheme });
  if (el.dataset.setAttach !== undefined) return saveCardSettings({ cardAttach: Number(el.dataset.setAttach) });
  if (el.dataset.linkSource) {
    haptic("light");
    return saveCardSettings({ cardLinkSource: el.dataset.linkSource });
  }
  if (el.dataset.lyricsSide) {
    haptic("light");
    return saveCardSettings({ cardStyle: { ...cardSettings().cardStyle, lyricsSide: el.dataset.lyricsSide } });
  }
  if (el.dataset.lyricsLines) {
    haptic("light");
    return saveCardSettings({ cardStyle: { ...cardSettings().cardStyle, lyricsLines: Number(el.dataset.lyricsLines) } });
  }
  if (el.dataset.lyricsSize) {
    haptic("light");
    return saveCardSettings({ cardStyle: { ...cardSettings().cardStyle, lyricsSize: el.dataset.lyricsSize } });
  }
  if (el.dataset.adminBan) {
    const [uid, val] = el.dataset.adminBan.split(":");
    return adminToggleBan(Number(uid), val === "1");
  }
  if (el.dataset.adminPage !== undefined) {
    return loadAdminUsers(Number(el.dataset.adminPage));
  }
  if (el.dataset.dailyHour) return saveSettings({ dailyHour: Number(el.dataset.dailyHour) });
  if (el.dataset.dailySource) return saveSettings({ dailySource: el.dataset.dailySource });
  if (el.dataset.statSource) return saveSettings({ statSource: el.dataset.statSource });
  if (el.dataset.statKind) { state.statKind = el.dataset.statKind; haptic("light"); return renderCards(); }
  if (el.dataset.statRange) { state.statRange = el.dataset.statRange; haptic("light"); return renderCards(); }
  if (el.dataset.appTheme) {
    applyAppTheme(el.dataset.appTheme);
    haptic("light");
    return saveSettings({ appTheme: el.dataset.appTheme }).then(ok=>{if(!ok)applyAppTheme(state.me.settings.appTheme)});
  }
  if (el.dataset.styleSet) {
    const [key, value] = el.dataset.styleSet.split(/:(.*)/s);
    return setStyle(key, value, ["format", "layout", "friendLayout", "bg", "text", "accent", "align", "header", "order", "shape", "panelColor", "lyricsSide", "lyricsLines", "lyricsSize"].includes(key) || key === "color1");
  }
  if (el.dataset.styleToggle) return setStyle(el.dataset.styleToggle, !editor.style[el.dataset.styleToggle], true);
  if (el.dataset.styleGrad) {
    const [a, b] = el.dataset.styleGrad.split(",");
    setStyle("color1", a);
    return setStyle("color2", b, true);
  }
  if (el.dataset.cutFormat) {
    cut.format = el.dataset.cutFormat;
    const { max } = cutLimits();
    cut.end = Math.min(cut.end, cut.start + max);
    return renderCutter();
  }

  const view = state.overlay || state.results;
  switch (el.dataset.action) {
    case "fav": return toggleFavorite(key);
    case "download": return download([key]);
    case "track-menu": return trackMenu(key, listId);
    case "download-all": return view && download(view.tracks.map((t) => t.key));
    case "save-collection": {
      try {
        const data = await api("/api/playlists", { title: view.title, keys: view.tracks.map((t) => t.key) });
        haptic("success"); toast("Сохранено в плейлисты");
        return showOverlay(data);
      } catch (err) { return toast(err.message, true); }
    }
    case "save-shared": {
      try {
        const data = await api(`/api/shared/${encodeURIComponent(state.overlay.shareCode)}/save`, {});
        haptic("success"); toast("Плейлист сохранён к тебе"); return showOverlay(data);
      } catch (err) { return toast(err.message, true); }
    }
    case "playlist-menu": return playlistMenu();
    case "new-playlist": {
      const title = await promptSheet("Название плейлиста", { placeholder: "Например, «В дорогу»", button: "Создать" });
      if (!title) return;
      try { showOverlay(await api("/api/playlists", { title })); } catch (err) { toast(err.message, true); }
      return;
    }
    case "import-playlist": {
      const url = await promptSheet("Ссылка на плейлист или альбом", { placeholder: "Spotify, YouTube, Deezer, SoundCloud, Bandcamp", button: "Импортировать" });
      if (!url) return;
      toast("Импортирую…");
      try { const data = await api("/api/playlists/import", { url }); haptic("success"); showOverlay(data); }
      catch (err) { toast(err.message, true); }
      return;
    }
    case "ed-reset": return resetEditor();
    case "ed-mode": return setEditorMode(el.dataset.mode);
    case "el-add": return addSheet();
    case "el-reset":
      editor.style[elKey()] = JSON.parse(JSON.stringify(free.data.defaults));
      free.selected = null;
      haptic("light");
      renderStage();
      return refreshPanel();
    case "ed-save": return saveEditor();
    case "save-platform-name": return saveSettings({ platform: "custom", platformName: $("#platform-name").value.trim() })
      .then((ok) => ok && toast("Сохранено"));
    case "yn-settings": return showTab("settings");
    case "yn-connect": return updateYnison("connect");
    case "yn-status": return updateYnison();
    case "yn-off": return updateYnison("off");
    case "yn-open": return tg?.openLink ? tg.openLink(el.dataset.url) : window.open(el.dataset.url, "_blank", "noopener");
    case "save-statsfm": return saveSettings({ statsfm: $("#statsfm").value.trim() }).then((ok) => ok && toast(state.me.settings.statsfm ? "stats.fm подключён" : "stats.fm отключён"));
    case "push-new": return saveSettings({ pushLink: "new" }).then((ok) => ok && toast("Ссылка готова: настрой команду по шагам"));
    case "push-off": return saveSettings({ pushLink: "off" }).then((ok) => ok && toast("Отключено"));
    case "get-apk":
    case "get-scrobbler": {
      const url = `${location.origin}/download/HideMusicScrobbler.${el.dataset.action === "get-apk" ? "apk" : "exe"}`;
      return window.Telegram?.WebApp?.openLink ? Telegram.WebApp.openLink(url) : window.open(url, "_blank");
    }
    case "copy-push": {
      const url = $("#push-url")?.value || (state.me?.settings?.pushUrl ? `${location.origin}${state.me.settings.pushUrl}` : "");
      if (!url) return;
      try {
        await navigator.clipboard.writeText(url);
      } catch {
        const ta = document.createElement("textarea");
        ta.value = url;
        ta.style.cssText = "position:fixed;left:-9999px";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        ta.remove();
      }
      haptic("success");
      return toast("Ссылка скопирована");
    }
    case "save-listenbrainz": return saveSettings({ listenbrainz: $("#listenbrainz").value.trim() }).then((ok) => ok && toast(state.me.settings.listenbrainz ? "ListenBrainz подключён" : "ListenBrainz отключён"));
    case "off-lastfm": return saveSettings({ lastfm: "" });
    case "save-lastfm":
      if (!$("#lastfm").value.trim()) return toast("Введи ник Last.fm", true);
      return saveSettings({ lastfm: $("#lastfm").value.trim(), lastfmKey: $("#lastfm-key").value.trim() }).then((ok) => ok && toast("Last.fm подключён"));
    case "toggle-second": {
      const enabled = !state.me.settings.secondEnabled;
      return saveSettings({ secondEnabled: enabled }, { rerender: false }).then((ok) => {
        if (!ok) return;
        cardVariant = enabled ? 2 : 1;
        renderCards();
      });
    }
    case "toggle-attach": return saveCardSettings({ cardAttach: !cardSettings().cardAttach });
    case "toggle-link": return saveCardSettings({ cardLink: !cardSettings().cardLink });

    case "toggle-lyrics-ed": return saveCardSettings({ cardLyrics: !cardSettings().cardLyrics }, { rerender: false }).then((ok) => ok && renderEditor());
    case "share-now": return shareCard(null);
    case "stat-share": return shareStat("share");
    case "stat-send": return shareStat("send");
    case "share-profile": return shareProfile();
    case "whats-new": return whatsNew();
    case "news-ok": return closeSheet();
    case "prompt-ok": return closeSheet($("#prompt-input")?.value.trim() || null);
    case "recognize": return recognize();
    case "recognize-cancel": if (recorder) { recorder.cancelled = true; recorder.stop(); } return closeSheet();
    case "cut-send": return sendCut();
    case "toggle-daily": return saveSettings({ dailyMix: !state.me.settings.dailyMix }).then((ok) => ok && toast(state.me.settings.dailyMix ? "Подборка будет приходить каждое утро" : "Подборка выключена"));
    case "open-admin": adminState.view="overview";return openAdmin();
    case "close-overlay": return closeOverlay();
    case "gift-page": return giftEntries(Number(el.dataset.page));
    case "gifts": return openGifts();
    case "gift-wish": return openGifts({ action: "wish", wish: $("#gift-wish").value,
      marketplace: $("#gift-market").checked, pickup: $("#gift-pickup").value });
    case "gift-goal": return openGifts({ action: "goal", goal: Number($("#gift-goal").value) });
    case "gift-withdraw": return confirmDialog("Отозвать заявку и удалить желание?").then(ok => ok && openGifts({ action: "withdraw" }));
    case "gift-draw": return confirmDialog("Закрыть приём желаний и случайно выбрать 7 победителей? Участникам придёт уведомление без результатов. Письма отправишь отдельно. Отменить выбор нельзя.").then(ok => ok && openGifts({ action: "draw" }));
    case "admin-refresh": return openAdmin();
    case "admin-search": return loadAdminUsers(0);
    case "admin-clear-cache": return adminClearCache();
    case "admin-broadcast": return adminBroadcast();
    case "daily-now":
      toast("Собираю подборку…");
      return api("/api/daily-now", {}).then(() => { haptic("success"); toast("Подборка уже в чате"); }).catch((err) => toast(err.message, true));
  }
});

$("#q").addEventListener("input", () => {
  const value = $("#q").value;
  $("#clear").hidden = !value;
  clearTimeout(debounce);
  if (/^https?:\/\//i.test(value.trim())) return search(value);
  debounce = setTimeout(() => search(value), 450);
});
$("#q").addEventListener("keydown", (e) => {
  if (e.key === "Enter") { clearTimeout(debounce); search($("#q").value); e.target.blur(); }
});
$("#clear").addEventListener("click", () => {
  $("#q").value = "";
  $("#clear").hidden = true;
  search("");
  $("#q").focus();
});
tg?.BackButton?.onClick(goBack);

// ---------- recognition (Shazam) ----------
let recorder = null;

async function recognize() {
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    return toast("Здесь микрофон недоступен. Отправь голосовое боту в чат: он узнает песню", true);
  }
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch {
    return toast("Нет доступа к микрофону. Можно отправить голосовое боту в чат", true);
  }
  const type = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg"].find((t) => MediaRecorder.isTypeSupported?.(t)) || "";
  const chunks = [];
  recorder = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
  recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);
  let seconds = 10;
  openSheet(`<div class="listening"><div class="orb">${ICON.mic}</div>
    <h3>Слушаю…</h3><p>Поднеси телефон к музыке · <span id="rec-left">${seconds}</span></p>
    <button class="btn ghost" data-action="recognize-cancel">Отмена</button></div>`);
  const timer = setInterval(() => {
    seconds -= 1;
    const el = $("#rec-left");
    if (el) el.textContent = seconds;
    if (seconds <= 0) clearInterval(timer);
  }, 1000);
  recorder.onstop = async () => {
    clearInterval(timer);
    stream.getTracks().forEach((t) => t.stop());
    if (recorder?.cancelled) { recorder = null; return; }
    recorder = null;
    const blob = new Blob(chunks, { type: type || "audio/webm" });
    openSheet(`<div class="listening"><div class="orb">${ICON.search}</div><h3>Ищу…</h3><p>Сверяюсь с Shazam</p></div>`);
    try {
      const res = await fetch("/api/recognize", {
        method: "POST", body: blob,
        headers: { Authorization: `tma ${tg?.initData || ""}`, "Content-Type": blob.type },
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || "Не получилось распознать");
      closeSheet();
      if (!data.recognized) return toast("Не узнал. Поднеси телефон ближе к звуку и попробуй ещё раз", true);
      haptic("success");
      remember(data.tracks);
      state.results = { kind: "recognized", ...data };
      showTab("search");
      renderResults();
    } catch (e) {
      closeSheet();
      toast(e.message, true);
    }
  };
  recorder.start();
  setTimeout(() => recorder?.state === "recording" && recorder.stop(), seconds * 1000);
}

function recognizedHtml(r) {
  const x = r.recognized;
  return `<div class="recognized">${x.cover ? `<img src="${esc(x.cover)}" alt="">` : '<div class="ph"></div>'}
    <div><small>Это</small><h2>${esc(x.title)}</h2><p>${esc(x.artist)}${x.year ? ` · ${esc(x.year)}` : ""}</p></div></div>
    ${r.tracks.length ? trackList(r.tracks, x.title) : empty("search", "Не нашёл, где послушать", "Попробуй поискать по названию")}`;
}

// ---------- cutter (voice / ringtone / video note) ----------
const CUT_FORMATS = [
  ["voice", "Голосовое", 300, "Придёт голосовым сообщением"],
  ["iphone", "iPhone", 40, "Файл .m4r до 40 секунд: открой в GarageBand → Поделиться → Рингтон"],
  ["mp3", "MP3", 300, "Рингтон для Android: сохрани файл и выбери его в настройках звука"],
  ["circle", "Кружок", 60, "Кружок с обложкой, до 60 секунд"],
];
const cut = { key: null, start: 0, end: 30, format: "voice" };

function cutLimits() {
  return { max: CUT_FORMATS.find((f) => f[0] === cut.format)[2], dur: Math.max(state.tracks.get(cut.key)?.duration || 300, 1) };
}

function openCutter(key) {
  cut.key = key;
  const { max, dur } = cutLimits();
  cut.start = Math.min(30, Math.max(0, dur - 5));
  cut.end = Math.min(cut.start + Math.min(30, max), dur);
  renderCutter();
}

function renderCutter() {
  const { dur } = cutLimits();
  const fmtInfo = CUT_FORMATS.find((f) => f[0] === cut.format);
  openSheet(`<h3>Нарезка · ${esc(state.tracks.get(cut.key)?.title || "")}</h3>
    <div class="cut-times"><span id="cut-a">${fmt(cut.start)}</span> — <span id="cut-b">${fmt(cut.end)}</span>
      <b id="cut-len">${Math.round(cut.end - cut.start)} сек</b></div>
    <label class="cut-range">Начало<input type="range" id="cut-start" min="0" max="${dur}" step="0.5" value="${cut.start}"></label>
    <label class="cut-range">Конец<input type="range" id="cut-end" min="0" max="${dur}" step="0.5" value="${cut.end}"></label>
    <div class="segmented">${CUT_FORMATS.map(([code, label]) =>
      `<button class="${code === cut.format ? "active" : ""}" data-cut-format="${code}">${label}</button>`).join("")}</div>
    <p class="hint">${esc(fmtInfo[3])}</p>
    <button class="btn primary" data-action="cut-send">Отправить в чат</button>`);
  const sync = (changed) => {
    const { max } = cutLimits();
    cut.start = Number($("#cut-start").value);
    cut.end = Number($("#cut-end").value);
    if (changed === "start") cut.end = Math.min(Math.max(cut.end, cut.start + 3), cut.start + max);
    else cut.start = Math.max(Math.min(cut.start, cut.end - 3), cut.end - max, 0);
    $("#cut-start").value = cut.start;
    $("#cut-end").value = cut.end;
    $("#cut-a").textContent = fmt(cut.start);
    $("#cut-b").textContent = fmt(cut.end);
    $("#cut-len").textContent = `${Math.round(cut.end - cut.start)} сек`;
  };
  $("#cut-start").addEventListener("input", () => sync("start"));
  $("#cut-end").addEventListener("input", () => sync("end"));
}

async function sendCut() {
  try {
    const { jobs } = await api("/api/cut", { key: cut.key, start: cut.start, end: cut.end, format: cut.format });
    jobs.forEach((job) => state.jobs.set(job.key, job));
    closeSheet();
    toast("Вырезаю, пришлю в чат");
    haptic("light");
    startPolling();
  } catch (e) {
    toast(e.message, true);
  }
}
// ---------- app themes ----------
// Neutral grounds, one warm accent: the color lives on the covers and the cards.
const APP_THEMES = [
  ["auto", "Как в Telegram", "var(--tg-theme-bg-color, #151515)", "var(--tg-theme-button-color, #ff8954)"],
  ["dark", "Графит", "#151515", "#ff8954"],
  ["amoled", "Чёрная", "#000000", "#ff8954"],
  ["light", "Светлая", "#f6f5f2", "#9a5b0c"],
];

function applyAppTheme(theme) {
  if (theme === "xp" && !state.me?.isAdmin) theme = "auto";
  const known = APP_THEMES.find((t) => t[0] === theme);
  if (!known || theme === "auto") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
  store.set("appTheme", theme);
  try {
    if (!known || theme === "auto") { tg?.setHeaderColor?.("bg_color"); tg?.setBackgroundColor?.("bg_color"); }
    else { tg?.setHeaderColor?.(known[2]); tg?.setBackgroundColor?.(known[2]); tg?.setBottomBarColor?.(known[2]); }
  } catch {}
}

function appThemesHtml(active) {
  return `<div class="app-themes">${APP_THEMES.map(([code, name, bg, accent]) =>
    `<button class="app-theme${code === active ? " active" : ""}" data-app-theme="${code}">
      <span class="swatch" style="background:${bg};--sw-accent:${accent}"></span>${esc(name)}</button>`).join("")}</div>`;
}

// ---------- card editor: «сейчас слушаю», statistics, profile ----------
const editor = { target: "now", style: null, timer: null, version: 0 };
const BG_SWATCHES = ["#0e0e10", "#efebe3", "#1b1530", "#0d3a40", "#e94f2c", "#f0b25a", "#1db954", "#2563eb", "#be185d", "#4b5563"];
const GRADIENTS = [["#1b1530", "#0d3a40"], ["#e94f2c", "#1f1a2e"], ["#0e0e10", "#3b3b44"], ["#f0b25a", "#b4532a"], ["#101820", "#2563eb"], ["#efebe3", "#c9b8a6"]];
const POSTER_VISUAL = ["bg", "color1", "color2", "angle", "blur", "dim", "text", "accent"];
const NOW_DEFAULT = { format: "wide", layout: "left", bg: "cover", color1: "#0e0e10", color2: "#3b3b44", angle: 135, blur: 45, dim: 40,
  panel: true, panelOpacity: 16, accent: "auto", text: "light", radius: 24, showHeader: true, showAlbum: true,
  showProgress: true, showTime: true, showBadge: true, caption: "сейчас слушает",
  lyricsSide: "left", lyricsLines: 4, lyricsSize: "md" };

function b64url(text) {
  return btoa(unescape(encodeURIComponent(text))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function openEditor(target) {
  editor.target = target;
  const source = target === "now" ? cardSettings().cardStyle : state.me.settings[POSTERS[target].setting];
  editor.style = JSON.parse(JSON.stringify(source));
  free.data = null;
  free.selected = null;
  state.overlay = { kind: "editor", title: "Своя карточка", tracks: [] };
  $("#overlay").hidden = false;
  $("#overlay").scrollTop = 0;
  renderEditor();
  updateBack();
}

function editorSeg(key, options) {
  return `<div class="segmented">${options.map(([value, label]) =>
    `<button class="${editor.style[key] === value ? "active" : ""}" data-style-set="${key}:${value}">${label}</button>`).join("")}</div>`;
}

function editorRange(key, label, min, max, unit = "") {
  return `<div class="range-label"><span>${label}</span><span id="ed-${key}-v" class="num">${editor.style[key]}${unit}</span></div>
    <input type="range" min="${min}" max="${max}" value="${editor.style[key]}" data-style-range="${key}" data-unit="${unit}">`;
}

function editorSwitch(key, label) {
  return `<div class="row"><span>${label}</span><button class="switch${editor.style[key] ? " on" : ""}" data-style-toggle="${key}" aria-label="${esc(label)}"></button></div>`;
}

function editorColor(key) {
  return `<input type="color" value="${editor.style[key] === "auto" ? "#d9a441" : editor.style[key]}" data-style-color="${key}">`;
}

function backgroundControls() {
  const st = editor.style;
  return {
    color: `<div class="row"><span>Цвет</span>${editorColor("color1")}</div>
      <div class="swatches">${BG_SWATCHES.map((c) => `<button style="background:${c}" data-style-set="color1:${c}" aria-label="${c}"></button>`).join("")}</div>`,
    gradient: `<div class="row"><span>Цвета</span>${editorColor("color1")}${editorColor("color2")}</div>
      <div class="swatches">${GRADIENTS.map(([a, b]) => `<button style="background:linear-gradient(135deg,${a},${b})" data-style-grad="${a},${b}" aria-label="${a} ${b}"></button>`).join("")}</div>
      ${editorRange("angle", "Направление", 0, 360, "°")}`,
    cover: editorRange("blur", "Размытие", 0, 100) + editorRange("dim", "Затемнение", 0, 90, "%"),
    image: `<label class="btn file-btn">Выбрать картинку<input type="file" id="ed-file" accept="image/*"></label>
      <p class="note">Не открывается выбор файла? Отправь фото боту в чат и нажми «Сделать фоном»</p>`
      + editorRange("blur", "Размытие", 0, 100) + editorRange("dim", "Затемнение", 0, 90, "%"),
  }[st.bg];
}

function colorControls() {
  const st = editor.style;
  return `<div class="ed-group"><h3>Цвета</h3>${editorSeg("text", [["light", "Светлый текст"], ["dark", "Тёмный текст"]])}
    <div class="row"><span>Акцент</span>
      <button class="btn small${st.accent === "auto" ? " selected" : ""}" data-style-set="accent:auto">Из обложки</button>${editorColor("accent")}</div></div>`;
}

const PANEL_SWATCHES = ["#000000", "#0e0e10", "#ffffff", "#1b1530", "#2563eb", "#be185d"];

function panelControls() {
  const st = editor.style, pc = st.panelColor || "auto";
  return `<h3>Цвет подложки</h3>
    <div class="chip-row">
      <button class="chip${pc === "auto" ? " selected" : ""}" data-style-set="panelColor:auto">Светлое стекло</button>
      <button class="chip${pc === "cover" ? " selected" : ""}" data-style-set="panelColor:cover">Градиент из обложки</button></div>
    <div class="swatches">${PANEL_SWATCHES.map((c) => `<button class="${pc === c ? "active" : ""}" style="background:${c}" data-panel-color="${c}" aria-label="${c}"></button>`).join("")}
      <input type="color" value="${/^#/.test(pc) ? pc : "#000000"}" data-panel-pick aria-label="Свой цвет подложки"></div>
    ${editorRange("panelOpacity", "Плотность подложки", 0, 100, "%")}`;
}

// A colored panel is barely seen at the glass's 16 %: make it dense enough, and pick the text that reads on it.
function setPanelColor(color) {
  const st = editor.style;
  st.panelColor = color;
  if (st.panelOpacity < 45) st.panelOpacity = 70;
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16));
  st.text = 0.299 * r + 0.587 * g + 0.114 * b > 150 ? "dark" : "light";
  haptic("light");
  renderEditor();
}

function nowEditorHtml() {
  const st = editor.style;
  return `
    <div class="ed-group"><h3>Формат</h3>${editorSeg("format", [["wide", "Широкая"], ["square", "Квадрат"]])}
      <h3>Обложка</h3>${editorSeg("layout", [["left", "Слева"], ["right", "Справа"], ["center", "Сверху"]])}
      </div>
    <div class="ed-group"><h3>Фон</h3>${editorSeg("bg", [["cover", "Обложка"], ["color", "Цвет"], ["gradient", "Градиент"], ["image", "Картинка"]])}
      ${backgroundControls()}
      ${editorSwitch("panel", "Стеклянная подложка")}
      ${st.panel ? panelControls() : ""}</div>
    ${colorControls()}
    <div class="ed-group"><h3>Что показывать</h3>
      ${editorSwitch("showHeader", "Аватар, имя и подпись")}
      ${st.showHeader ? `<div class="field"><input id="ed-caption" aria-label="Подпись над именем" maxlength="32" placeholder="сейчас слушает" value="${esc(st.caption)}"></div>` : ""}
      ${editorSwitch("showAlbum", "Альбом")}
      ${editorSwitch("showProgress", "Полоса прогресса")}
      ${st.showProgress ? editorSwitch("showTime", "Время") : ""}
      ${editorSwitch("showBadge", "Значок приложения")}</div>
    <div class="ed-group"><h3>Текст песни на карточке</h3>
      <div class="switch-row"><div>Показывать текст<small>Строки песни рядом с обложкой</small></div>
        <button class="switch${cardSettings().cardLyrics ? " on" : ""}" data-action="toggle-lyrics-ed" aria-label="Показывать текст"></button></div>
      ${cardSettings().cardLyrics ? `
        <h3>Расположение текста</h3>${editorSeg("lyricsSide", [["left", "Слева"], ["right", "Справа"]])}
        <h3>Количество строк</h3>${editorSeg("lyricsLines", [[3, "3 строки"], [4, "4 строки"], [5, "5 строк"]])}
        <h3>Размер текста</h3>${editorSeg("lyricsSize", [["sm", "Мелкий"], ["md", "Обычный"], ["lg", "Крупный"]])}` : ""}</div>`;
}

function posterEditorHtml() {
  const st = editor.style, friends = editor.target === "friends", stat = editor.target === "stat" || friends;
  const placeholder = stat ? "Заголовок карточки" : "Имя на карточке";
  return `
    <div class="ed-group"><h3>Тема</h3><div class="chip-row">${state.me.posterThemes.map((t) =>
      `<button class="chip${st.theme === t.code ? " selected" : ""}" data-ed-theme="${t.code}">${esc(t.name)}</button>`).join("")}
      <span class="chip ghost${st.theme === "custom" ? " selected" : ""}">Своя</span></div></div>
    <div class="ed-group"><h3>Фон</h3>${editorSeg("bg", [["cover", "Обложка"], ["color", "Цвет"], ["gradient", "Градиент"], ["image", "Картинка"]])}
      ${backgroundControls()}</div>
    ${colorControls()}
    <div class="ed-group"><h3>Расположение</h3>
      ${editorSeg("align", [["left", "По левому краю"], ["center", "По центру"]])}
      ${stat ? `<h3>Имя и аватар</h3>${editorSeg("header", [["top", "Сверху"], ["bottom", "Снизу"]])}` : ""}
      ${friends ? `<h3>Друзья</h3>${editorSeg("friendLayout", [["list", "Список"], ["grid", "Сетка 2×3"]])}
        ${editorSwitch("showSelf", "Показывать меня первым на карточке")}
        ${editorSwitch("showFriendAvatars", "Аватарки друзей")}
        ${editorSwitch("showServiceIcons", "Иконки вместо названий сервисов")}
        <p class="note">Если иконки нет, останется название.</p>` : `<h3>${stat ? "В итогах месяца первыми" : "Первым блоком"}</h3>${editorSeg("order", stat ? [["artists", "Артисты"], ["tracks", "Треки"]] : [["artists", "Артисты"], ["tracks", "На повторе"]])}`}
      </div>
    <div class="ed-group"><h3>Тексты</h3>
      <div class="field"><input id="ed-title" aria-label="Заголовок карточки" maxlength="40" placeholder="${placeholder}" value="${esc(st.title)}"></div>
      <div class="field"><input id="ed-footer" aria-label="Подпись внизу карточки" maxlength="40" placeholder="Подпись внизу, пусто — без неё" value="${esc(st.footer)}"></div></div>
    <div class="ed-group"><h3>Что показывать</h3>
      ${editorSwitch("showAvatar", "Аватар")}
      ${editorSwitch("showCounts", friends ? "Тайминг и прогресс" : stat ? "Число прослушиваний" : "Цифры за месяц")}
      ${editorSwitch("showBadge", "Значок приложения")}</div>`;
}

function renderEditor() {
  const title = editor.target === "now" ? "Карточка «сейчас слушаю»" : POSTERS[editor.target].title;
  const tall = editor.target !== "now";
  const freeMode = editor.style.theme !== "xp" && !editor.style.theme?.startsWith("amp") && Array.isArray(editor.style[elKey()]);
  if (freeMode && !free.data) {
    $("#overlay-body").innerHTML = `<div class="editor"><p class="note">Готовлю холст…</p></div>`;
    loadFreeData().then(renderEditor, (e) => { toast(e.message, true); editor.style[elKey()] = null; renderEditor(); });
    return;
  }
  const mode = `<div class="segmented ed-mode">${[["simple", "Простой"], ["free", "Свободный"]].map(([v, l]) =>
    `<button class="${(freeMode ? "free" : "simple") === v ? "active" : ""}" data-action="ed-mode" data-mode="${v}">${l}</button>`).join("")}</div>`;
  const kindNote = !tall && cardSettings().cardLyrics
    ? '<p class="note">Текст песни доступен в простом режиме. В свободном режиме используется твоя раскладка.</p>'
    : editor.target === "stat" ? `<p class="note">${state.statKind === "month"
    ? "Раскладка для итогов месяца" : "Раскладка для топов и недавних треков"}: у них разные данные</p>` : "";
  const themes = tall ? `<div class="ed-group"><h3>Тема</h3><div class="chip-row">${state.me.posterThemes.map((t) =>
    `<button class="chip${editor.style.theme === t.code ? " selected" : ""}" data-ed-theme="${t.code}">${esc(t.name)}</button>`).join("")}</div></div>` : "";
  const controls = freeMode
    ? `${freeHtml()}${kindNote}${themes}
       <div class="ed-group"><h3>Фон</h3>${editorSeg("bg", [["cover", "Обложка"], ["color", "Цвет"], ["gradient", "Градиент"], ["image", "Картинка"]])}
         ${backgroundControls()}</div>${colorControls()}`
    : `<div class="ed-preview-wrap${tall ? " tall" : ""}"><img id="ed-preview" class="ed-preview" alt="Превью карточки"></div>
       ${tall ? posterEditorHtml() : nowEditorHtml()}`;
  const scroll = $(".editor-scroll")?.scrollTop || 0;
  $("#overlay-body").innerHTML = `<div class="editor">
    <div class="editor-scroll">
    <h2 class="ed-title"><button class="icon-btn" data-action="close-overlay" aria-label="Назад">${ICON.back}</button>${esc(title)}</h2>
    ${mode}
    ${controls}
    </div>
    <div class="editor-actions">
      <button class="btn" data-action="ed-reset">Сбросить</button>
      <button class="btn primary" data-action="ed-save">Сохранить</button></div>
  </div>`;
  $(".editor-scroll").scrollTop = scroll;
  const text = (id, key) => $(id)?.addEventListener("input", (e) => { editor.style[key] = e.target.value; previewSoon(); });
  text("#ed-caption", "caption");
  text("#ed-title", "title");
  text("#ed-footer", "footer");
  $("#ed-file")?.addEventListener("change", uploadBackground);
  if (freeMode) requestAnimationFrame(renderStage);
  else refreshPreview();
}

function previewSoon() {
  clearTimeout(editor.timer);
  editor.timer = setTimeout(refreshPreview, 350);
}

function refreshPreview() {
  if (editor.style.theme !== "xp" && !editor.style.theme?.startsWith("amp") && Array.isArray(editor.style[elKey()])) {
    // free mode: a new background under the elements, and new colors for them
    const bg = $("#stage-bg");
    if (bg) bg.src = `${freeBgUrl()}&v=${++editor.version}`;
    loadFreeData().then(() => { renderStage(); refreshPanel(); }).catch(() => {});
    return;
  }
  const img = $("#ed-preview");
  if (!img) return;
  img.classList.add("loading");
  img.onload = img.onerror = () => img.classList.remove("loading");
  const v = `&v=${++editor.version}`;
  img.src = editor.target === "now"
    ? mediaUrl("/media/card.jpg", `&variant=${cardVariant}&theme=custom&lyrics=${cardSettings().cardLyrics ? 1 : 0}&style=${b64url(JSON.stringify(editor.style))}${v}`)
    : POSTERS[editor.target].url(editor.style) + v;
}

function setStyle(key, value, rerender = false) {
  editor.style[key] = key === "lyricsLines" ? Number(value) : value;
  // Changing a color or the background by hand turns a ready-made theme into one's own.
  if (editor.target !== "now" && POSTER_VISUAL.includes(key)) editor.style.theme = "custom";
  rerender ? renderEditor() : previewSoon();
}

function applyEditorTheme(code) {
  const values = state.me.posterThemes.find((t) => t.code === code)?.values || {};
  Object.assign(editor.style, values, { theme: code });
  renderEditor();
}

async function saveEditor() {
  const patch = editor.target === "now"
    ? { variant: cardVariant, cardTheme: "custom", cardStyle: editor.style }
    : { [POSTERS[editor.target].setting]: editor.style };
  const ok = await saveSettings(patch, { rerender: false });
  if (!ok) return;
  toast("Карточка сохранена");
  haptic("success");
  closeOverlay();
  renderCards();
}

function resetEditor() {
  editor.style = editor.target === "now"
    ? { ...NOW_DEFAULT }
    : { ...editor.style, ...state.me.posterThemes[0].values, theme: state.me.posterThemes[0].code,
        align: editor.target === "profile" ? "center" : "left", header: "top", order: "artists", shape: "auto",
        title: "", footer: editor.target === "profile" ? `@${state.me.bot}` : "слушай со мной",
        friendLayout: "list", showSelf: false, showServiceIcons: false, showAvatar: true, showCounts: true, showBadge: true, elements: null, listElements: null };
  free.selected = null;
  renderEditor();
}

// ---------- free layout: elements dragged on the card like in a graphics editor ----------
const FIELD_LABELS = {
  title: "Название трека", artist: "Исполнитель", album: "Альбом", name: "Имя", caption: "Подпись",
  username: "Ник", subtitle: "Подзаголовок", heading: "Заголовок", number: "Большое число",
  numberLabel: "Подпись к числу", summary: "Сводка", footer: "Подпись внизу",
};
const LIST_LABELS = { list: "Список", list2: "Второй список" };
const SHAPES = [["rect", "Прямоугольник"], ["circle", "Круг"], ["line", "Линия"]];
const free = { data: null, selected: null, drag: null, seq: 0 };
// Statistics cards keep two layouts: the month recap and the top lists show different data.
const elKey = () => (editor.target === "stat" && state.statKind !== "month" ? "listElements" : "elements");

function elLabel(el) {
  if (el.type === "field") return FIELD_LABELS[el.field] || el.field;
  if (el.type === "image") return el.field === "cover" ? "Обложка" : "Аватар";
  if (el.type === "list") return LIST_LABELS[el.field];
  return { progress: "Полоса прогресса", badge: "Значок приложения", text: "Текст", icon: "Наклейка", shape: "Фигура" }[el.type];
}

function coverGradient(opacity = 100) {
  const p = free.data?.palette || {};
  return `linear-gradient(135deg, ${cssColor(p.cover || "#8b5cf6", opacity)}, ${cssColor(p.cover2 || "#2e1f52", opacity)})`;
}

function cssColor(name, opacity = 100) {
  const base = free.data?.palette[name] || name;
  return opacity >= 100 ? base : `color-mix(in srgb, ${base} ${opacity}%, transparent)`;
}

async function loadFreeData() {
  const style = { ...editor.style, elements: null, listElements: null };
  const q = `target=${editor.target}&variant=${editor.target === "now" ? cardVariant : 1}&kind=${state.statKind}&range=${state.statRange}&style=${b64url(JSON.stringify(style))}`;
  free.data = await api(`/api/card-data?${q}`);
}

function freeBgUrl() {
  const style = { ...editor.style, elements: [], listElements: [] };
  return editor.target === "now"
    ? mediaUrl("/media/card.jpg", `&variant=${cardVariant}&theme=custom&style=${b64url(JSON.stringify(style))}`)
    : POSTERS[editor.target].url(style);
}

function elementHtml(el, i, k) {
  const d = free.data, px = (v) => `${(v * k).toFixed(1)}px`;
  const pos = `left:${px(el.x)};top:${px(el.y)};`;
  const sel = free.selected === i ? " selected" : "";
  const attrs = `class="el el-${el.type}${sel}" data-el="${i}"`;
  const textStyle = (size, weight, color) => `font-size:${px(size)};font-weight:${weight};color:${cssColor(color, el.opacity ?? 100)};`;
  switch (el.type) {
    case "field":
    case "text": {
      const text = el.type === "text" ? el.text : d.fields[el.field] || `[${FIELD_LABELS[el.field]}]`;
      const align = { l: "left", c: "center", r: "right" }[el.align || "l"];
      return `<div ${attrs} style="${pos}width:${px(el.w)};text-align:${align};${textStyle(el.size, el.weight || 700, el.color || "title")}">${esc(text)}</div>`;
    }
    case "image": {
      const src = d.images[el.field];
      const r = el.field === "cover" ? 0 : Math.min(el.radius || 0, el.size / 2);
      // the letter or the note lies under the picture: seen when there is none, as on the server's card
      const under = el.field === "avatar" ? `<span style="font-size:${px(el.size / 2)}">${esc((d.fields.name || "?")[0].toUpperCase())}</span>` : ICON.note;
      const inner = under + (src ? `<img class="over" src="${esc(src)}" alt="" onerror="this.remove()">` : "");
      return `<div ${attrs} style="${pos}width:${px(el.size)};height:${px(el.size)};border-radius:${px(r)};background:${el.field === "avatar" ? cssColor("accent") : `color-mix(in srgb, ${cssColor("accent")} 50%, #000)`}">${inner}</div>`;
    }
    case "progress": {
      const p = d.progress || { value: 0.35, elapsed: "1:12", total: "3:27" };
      const thick = Math.max(4, el.size / 5);
      return `<div ${attrs} style="${pos}width:${px(el.w)}">
        <div class="bar" style="height:${px(thick)};background:${cssColor("muted")}"><i style="width:${p.value * 100}%;background:${cssColor(el.color || "accent")}"></i></div>
        ${el.showTime === false ? "" : `<div class="times" style="font-size:${px(Math.max(12, el.size * 0.6))};color:${cssColor("body")};margin-top:${px(10)}"><span>${esc(p.elapsed)}</span><span>${esc(p.total)}</span></div>`}</div>`;
    }
    case "list": {
      const rows = (d.lists[el.field] || []).slice(0, 6);
      if (el.field === "list2" && rows.length === 5 && el.y === 950 && el.size === 96) el = {...el, size: 68};
      const pictures = el.size >= 70, side = el.size - 16;
      const title = pictures ? Math.max(14, el.size * 0.3) : Math.max(12, el.size * 0.68);
      return `<div ${attrs} style="${pos}width:${px(el.w)}">${rows.map((r, n) => `
        <div class="lrow" style="height:${px(el.size)}">
          ${pictures ? `<span class="pic${editor.target === "stat" && state.statKind === "artists" ? " round" : ""}" style="border-radius:${editor.target === "stat" && state.statKind === "artists" ? "50%" : "0"};width:${px(side)};height:${px(side)};background:${cssColor("accent")}">${r.picture ? `<img src="${esc(r.picture)}" alt="">` : ""}</span>` : ""}
          <b style="font-size:${px(title)};color:${cssColor("accent")}">${n + 1}</b>
          <span class="txt"><span style="font-size:${px(title)};color:${cssColor("title")}">${esc(r.title)}</span>
            ${pictures && r.subtitle ? `<small style="font-size:${px(title * 0.7)};color:${cssColor("body")}">${esc(r.subtitle)}</small>` : ""}</span>
          ${r.value ? `<em style="font-size:${px(title * 0.75)};color:${cssColor("accent")}">${esc(r.value)}</em>` : ""}
        </div>`).join("") || `<div class="lrow empty" style="font-size:${px(28)};color:${cssColor("muted")}">Пусто</div>`}</div>`;
    }
    case "badge": {
      // without a chosen app the badge isn't drawn: shown faded so it can still be moved or removed
      const b = d.badge || { name: "Выбери приложение", color: "#8e8e98" };
      const s = el.size;
      return `<div ${attrs} style="${pos}${d.badge ? "" : "opacity:.45;"}height:${px(s + 12)};padding:0 ${px(22)} 0 ${px(6)};border-radius:${px((s + 12) / 2)};
        background:${d.light ? "rgba(0,0,0,.37)" : "rgba(255,255,255,.67)"};color:${d.light ? "#fff" : "#18181c"};font-size:${px(s * 0.62)}">
        <span class="b-icon" style="width:${px(s)};height:${px(s)};background:${b.color}">${b.icon ? `<img src="${esc(b.icon)}" alt="">` : esc(b.name[0])}</span>${esc(b.name)}</div>`;
    }
    case "icon":
      return `<div ${attrs} style="${pos}width:${px(el.size)};height:${px(el.size)};background:${cssColor(el.color || "title", el.opacity ?? 100)};
        -webkit-mask-image:url(/static/stickers/${el.icon}.png);mask-image:url(/static/stickers/${el.icon}.png)"></div>`;
    case "shape": {
      const radius = el.shape === "circle" ? "50%" : px(Math.min(el.radius || 0, el.w / 2, el.h / 2));
      const h = el.shape === "line" ? Math.max(2, el.h < 20 ? el.h : 4) : el.h;
      const fill = el.color === "cover" && el.shape !== "line" ? coverGradient(el.opacity ?? 100) : cssColor(el.color || "title", el.opacity ?? 100);
      return `<div ${attrs} style="${pos}width:${px(el.w)};height:${px(h)};border-radius:${radius};background:${fill}"></div>`;
    }
  }
  return "";
}

function renderStage() {
  const stage = $("#stage");
  if (!stage || !free.data) return;
  const [w] = free.data.size;
  const k = stage.clientWidth / w;
  stage.querySelector(".els").innerHTML = (editor.style[elKey()] || []).map((el, i) => elementHtml(el, i, k)).join("");
}

function freePanelHtml() {
  const i = free.selected, el = editor.style[elKey()]?.[i];
  if (!el) return `<p class="note">Нажми на элемент, чтобы настроить его, или перетащи его пальцем</p>`;
  const value = (key) => el[key] ?? (key === "opacity" ? 100 : 0);
  const range = (key, label, min, max, step = 1) => `<div class="range-label"><span>${label}</span><span class="num" id="elv-${key}">${Math.round(value(key))}</span></div>
    <input type="range" min="${min}" max="${max}" step="${step}" value="${value(key)}" data-el-range="${key}">`;
  const colors = ["title", "body", "muted", "accent", "cover"].map((c) =>
    `<button class="color-dot${el.color === c ? " active" : ""}" style="background:${c === "cover" ? coverGradient() : cssColor(c)}" data-el-set="color:${c}" aria-label="${c}"></button>`).join("");
  const isText = el.type === "field" || el.type === "text";
  const [cw, ch] = free.data.size;
  return `
    <div class="el-panel-head"><b>${esc(elLabel(el))}</b>
      <div class="el-tools">
        <button class="icon-btn" data-el-action="back" aria-label="Ниже">${ICON.down}</button>
        <button class="icon-btn" data-el-action="front" aria-label="Выше">${ICON.up}</button>
        <button class="icon-btn" data-el-action="copy" aria-label="Копия">${ICON.copy}</button>
        <button class="icon-btn danger" data-el-action="delete" aria-label="Удалить">${ICON.trash}</button></div></div>
    ${el.type === "text" ? `<div class="field"><textarea id="el-text" rows="2" maxlength="80" aria-label="Текст">${esc(el.text)}</textarea></div>` : ""}
    ${el.type === "icon" ? `<div class="sticker-row">${free.data.stickers.map((s) =>
      `<button class="sticker${el.icon === s ? " active" : ""}" data-el-set="icon:${s}" style="--src:url(/static/stickers/${s}.png)" aria-label="${s}"></button>`).join("")}</div>` : ""}
    ${el.type === "shape" ? `<div class="segmented">${SHAPES.map(([v, l]) => `<button class="${el.shape === v ? "active" : ""}" data-el-set="shape:${v}">${l}</button>`).join("")}</div>` : ""}
    ${["field", "text", "image", "badge", "icon", "list", "progress"].includes(el.type) ? range("size", el.type === "list" ? "Высота строки" : "Размер", 8, el.type === "image" ? 700 : 300) : ""}
    ${["field", "text", "list", "progress", "shape"].includes(el.type) ? range("w", "Ширина", 20, cw) : ""}
    ${el.type === "shape" ? range("h", "Высота", 2, ch) : ""}
    ${["image", "shape"].includes(el.type) && el.field !== "cover" ? range("radius", "Скругление", 0, 300) : ""}
    ${["field", "text", "icon", "shape"].includes(el.type) ? range("opacity", "Непрозрачность", 0, 100) : ""}
    ${isText ? `<div class="segmented">${[["l", "Слева"], ["c", "По центру"], ["r", "Справа"]].map(([v, l]) =>
      `<button class="${(el.align || "l") === v ? "active" : ""}" data-el-set="align:${v}">${l}</button>`).join("")}</div>
      <div class="segmented gap-8">${[[500, "Обычный"], [700, "Жирный"], [800, "Очень жирный"]].map(([v, l]) =>
      `<button class="${(el.weight || 700) === v ? "active" : ""}" data-el-set="weight:${v}">${l}</button>`).join("")}</div>` : ""}
    ${["field", "text", "icon", "shape", "progress"].includes(el.type) ? `<div class="row"><span>Цвет</span><div class="color-row">${colors}
      <input type="color" value="${/^#/.test(el.color || "") ? el.color : "#ffffff"}" data-el-color aria-label="Свой цвет"></div></div>` : ""}
    ${el.type === "progress" ? `<div class="row"><span>Время</span><button class="switch${el.showTime === false ? "" : " on"}" data-el-set="showTime:${el.showTime === false}" aria-label="Время"></button></div>` : ""}`;
}

function freeHtml() {
  const [w, h] = free.data.size;
  return `
    <div class="stage-wrap"><div class="stage" id="stage" style="aspect-ratio:${w} / ${h};width:min(100%, calc(52vh * ${(w / h).toFixed(4)}))">
      <img class="stage-bg" id="stage-bg" src="${freeBgUrl()}" alt=""><div class="els"></div></div></div>
    <div class="btn-row stage-tools">
      <button class="btn primary" data-action="el-add">${ICON.plus}Элемент</button>
      <button class="btn" data-action="el-reset">Как было</button></div>
    <div class="ed-group" id="el-panel">${freePanelHtml()}</div>`;
}

function refreshPanel() {
  const panel = $("#el-panel");
  if (panel) panel.innerHTML = freePanelHtml();
}

function newElement(spec) {
  const [w, h] = free.data.size;
  const base = { id: `u${Date.now().toString(36)}${free.seq++}`, x: w * 0.3, y: h * 0.4, opacity: 100 };
  const el = { ...base, ...spec };
  editor.style[elKey()].push(el);
  free.selected = editor.style[elKey()].length - 1;
  renderStage();
  refreshPanel();
}

function addSheet() {
  const d = free.data, els = editor.style[elKey()];
  const has = (type, field) => els.some((e) => e.type === type && (!field || e.field === field));
  const dataItems = [
    ...Object.keys(d.fields).filter((f) => !has("field", f)).map((f) => [`field:${f}`, FIELD_LABELS[f] || f]),
    ...["cover", "avatar"].filter((f) => d.images[f] !== undefined && !has("image", f)).map((f) => [`image:${f}`, f === "cover" ? "Обложка" : "Аватар"]),
    ...Object.keys(d.lists).filter((f) => !has("list", f)).map((f) => [`list:${f}`, LIST_LABELS[f]]),
    ...(d.progress && !has("progress") ? [["progress", "Полоса прогресса"]] : []),
    ...(d.badge && !has("badge") ? [["badge", "Значок приложения"]] : []),
  ];
  openSheet(`<h3>Добавить на карточку</h3>
    <div class="add-grid">
      <button class="add-tile-btn" data-add="text"><b>Аа</b>Текст</button>
      ${SHAPES.map(([v, l]) => `<button class="add-tile-btn" data-add="shape:${v}"><i class="shape-${v}"></i>${l}</button>`).join("")}
    </div>
    <h3>Наклейки</h3>
    <div class="sticker-row big">${d.stickers.map((s) => `<button class="sticker" data-add="icon:${s}" style="--src:url(/static/stickers/${s}.png)" aria-label="${s}"></button>`).join("")}</div>
    ${dataItems.length ? `<h3>Данные карточки</h3>${dataItems.map(([v, l]) => sheetItem("noop", "plus", l, `data-add="${v}"`)).join("")}` : ""}`);
}

function addElement(spec) {
  closeSheet();
  const [kind, value] = spec.split(":");
  const [w] = free.data.size;
  if (kind === "text") return newElement({ type: "text", text: "Свой текст", w: w * 0.5, size: 48, weight: 800, color: "title", align: "l" });
  if (kind === "shape") return newElement({ type: "shape", shape: value, w: value === "line" ? w * 0.4 : 240, h: value === "line" ? 4 : 240, radius: 24, color: "accent", opacity: 60 });
  if (kind === "icon") return newElement({ type: "icon", icon: value, size: 120, color: "accent" });
  if (kind === "field") return newElement({ type: "field", field: value, w: w * 0.6, size: 40, weight: 700, color: "title", align: "l" });
  if (kind === "image") return newElement({ type: "image", field: value, size: value === "cover" ? 300 : 96, radius: value === "cover" ? 24 : 48 });
  if (kind === "list") return newElement({ type: "list", field: value, w: w * 0.8, size: 80, shape: "square" });
  if (kind === "progress") return newElement({ type: "progress", w: w * 0.5, size: 40, color: "accent", showTime: true });
  if (kind === "badge") return newElement({ type: "badge", size: 34 });
}

function elAction(action) {
  const els = editor.style[elKey()], i = free.selected;
  if (i == null || !els[i]) return;
  if (action === "delete") { els.splice(i, 1); free.selected = null; }
  else if (action === "copy") { els.push({ ...els[i], id: `u${Date.now().toString(36)}`, x: els[i].x + 24, y: els[i].y + 24 }); free.selected = els.length - 1; }
  else if (action === "front" && i < els.length - 1) { [els[i], els[i + 1]] = [els[i + 1], els[i]]; free.selected = i + 1; }
  else if (action === "back" && i > 0) { [els[i], els[i - 1]] = [els[i - 1], els[i]]; free.selected = i - 1; }
  haptic("light");
  renderStage();
  refreshPanel();
}

function setEl(key, value) {
  const el = editor.style[elKey()]?.[free.selected];
  if (!el) return;
  el[key] = value;
  renderStage();
}

async function setEditorMode(mode) {
  if (mode === "free" && (editor.style.theme === "xp" || editor.style.theme?.startsWith("amp"))) editor.style.theme = "custom";
  if (mode === "free" && !editor.style[elKey()]) {
    try { await loadFreeData(); } catch (e) { return toast(e.message, true); }
    editor.style[elKey()] = JSON.parse(JSON.stringify(free.data.defaults));
  }
  if (mode === "simple") editor.style[elKey()] = null;
  free.selected = null;
  renderEditor();
}

// Dragging an element: pointer events, so it works with a finger and a mouse alike.
document.addEventListener("pointerdown", (e) => {
  const node = e.target.closest("#stage [data-el]");
  if (!node) {
    if (e.target.closest("#stage")) { free.selected = null; renderStage(); refreshPanel(); }
    return;
  }
  const i = Number(node.dataset.el), el = editor.style[elKey()][i];
  const k = $("#stage").clientWidth / free.data.size[0];
  free.drag = { i, x0: e.clientX, y0: e.clientY, ex: el.x, ey: el.y, k, node, moved: false };
  if (free.selected !== i) { free.selected = i; renderStage(); refreshPanel(); free.drag.node = $(`#stage [data-el="${i}"]`); }
  free.drag.node.setPointerCapture?.(e.pointerId);
  e.preventDefault();
});
document.addEventListener("pointermove", (e) => {
  const d = free.drag;
  if (!d) return;
  const el = editor.style[elKey()][d.i];
  el.x = Math.round(d.ex + (e.clientX - d.x0) / d.k);
  el.y = Math.round(d.ey + (e.clientY - d.y0) / d.k);
  d.moved = true;
  d.node.style.left = `${el.x * d.k}px`;
  d.node.style.top = `${el.y * d.k}px`;
});
document.addEventListener("pointerup", () => { free.drag = null; });
document.addEventListener("pointercancel", () => { free.drag = null; });

document.addEventListener("input", (e) => {
  const range = e.target.closest("[data-el-range]");
  if (range) {
    const key = range.dataset.elRange;
    setEl(key, Number(range.value));
    const label = $(`#elv-${key}`);
    if (label) label.textContent = range.value;
    return;
  }
  if (e.target.id === "el-text") return setEl("text", e.target.value);
  if (e.target.closest("[data-el-color]")) { setEl("color", e.target.value); refreshPanel(); }
});
window.addEventListener("resize", () => renderStage());
document.addEventListener("change", (e) => { if (e.target.closest("[data-panel-pick]")) setPanelColor(e.target.value); });


// Shrinks the photo to 1600 px JPEG in the browser: a small upload, and odd formats become JPEG.
async function shrinkImage(file) {
  try {
    const bitmap = await createImageBitmap(file);
    const scale = Math.min(1, 1600 / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    // PNG keeps an icon's transparency; photos go as JPEG.
    const type = file.type === "image/png" ? "image/png" : "image/jpeg";
    return await new Promise((resolve) => canvas.toBlob((b) => resolve(b || file), type, 0.88));
  } catch {
    return file;  // the browser can't decode it (HEIC on Android…): the server will try
  }
}

async function uploadBackground(e) {
  const file = e.target.files?.[0];
  if (!file) return;
  toast("Загружаю картинку…");
  try {
    const body = await shrinkImage(file);
    const res = await fetch(`/api/card/background?variant=${editor.target === "now" ? cardVariant : 1}`, {
      method: "POST", body,
      headers: { Authorization: `tma ${tg?.initData || ""}`, "Content-Type": body.type || "application/octet-stream" },
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || "Не получилось загрузить");
    setStyle("bg", "image", true);
    toast("Фон обновлён");
  } catch (err) {
    toast(err.message, true);
  }
}

document.addEventListener("input", (e) => {
  const range = e.target.closest("[data-style-range]");
  if (range) {
    const key = range.dataset.styleRange;
    setStyle(key, Number(range.value));
    const label = $(`#ed-${key}-v`);
    if (label) label.textContent = `${range.value}${range.dataset.unit || ""}`;
    return;
  }
  const color = e.target.closest("[data-style-color]");
  if (color) setStyle(color.dataset.styleColor, color.value);
});

document.addEventListener("change", (e) => {
  if (e.target.id === "platform-file") uploadPlatformIcon(e);
});

async function shareProfile() {
  if (!tg?.shareMessage) return toast("Обнови Telegram, чтобы делиться профилем", true);
  toast("Готовлю карточку профиля…");
  try {
    const { id } = await api("/api/share-profile", {});
    tg.shareMessage(id, (sent) => sent && toast("Профиль отправлен"));
  } catch (e) {
    toast(e.message, true);
  }
}

// ---------- start ----------
function versionKey() { return "seenVersion:" + (tg?.initDataUnsafe?.user?.id || "current"); }
function rememberVersion() {
  const version = state.me.version;
  store.set(versionKey(), version);
  if (state.me.seenVersion !== version) {
    state.me.seenVersion = version;
    api("/api/settings", {seenVersion: version}).catch(() => { state.me.seenVersion = null; });
  }
}

function winterSnow() {
  const snow = document.createElement("canvas");
  snow.className = "mail-snow";
  snow.setAttribute("aria-hidden","true");
  snow.width = 780;
  snow.height = 1688;
  const ctx = snow.getContext("2d");
  const flakes = Array.from({length:108}, () => {
    const depth = Math.random() ** 2;
    return {x:Math.random()*840,y:Math.random()*1708,phase:Math.random()*6.28,
      speed:56+depth*118,r:1.55+depth*3.1,alpha:.4+depth*.52};
  });
  let last = -Infinity;
  function draw(now) {
    if (!snow.isConnected) return;
    requestAnimationFrame(draw);
    if (now-last < 32) return;
    last = now;
    const t = now/1000;
    ctx.clearRect(0,0,780,1688);
    ctx.fillStyle = "#fff";
    for (const f of flakes) {
      const x = (f.x+t*12)%840-30+20*Math.sin(t*.84+f.phase);
      const y = (f.y+t*f.speed)%1708-10;
      ctx.globalAlpha = f.alpha;
      ctx.beginPath();
      ctx.arc(x,y,f.r,0,Math.PI*2);
      ctx.fill();
    }
  }
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches) requestAnimationFrame(draw);
  return snow;
}

async function openEnvelope(reader, letter) {
  const scene = document.createElement("div");
  scene.className = "mail-scene";
  const [front, back] = letter.sides.map(data=>"data:image/png;base64,"+data);
  scene.innerHTML = `<canvas width="390" height="844"></canvas>
    <img class="mail-heading" alt="" src="${front}">
    <div class="mail-flip"><img class="mail-front" alt="" src="${front}">
      <img class="mail-back" alt="" src="${back}"></div>
    <canvas class="mail-flap" width="390" height="844"></canvas>
    <img class="mail-sheet" alt="" src="data:image/jpeg;base64,${letter.image}">
    <canvas class="mail-pocket" width="390" height="844"></canvas>
    <button type="button" aria-label="Перевернуть конверт"></button>`;
  const button = scene.querySelector("button");
  const bg = scene.querySelector("canvas").getContext("2d");
  await Promise.all([...scene.querySelectorAll("img")].map(img=>img.decode()));
  bg.drawImage(scene.querySelector(".mail-back"),0,0);
  const flap = scene.querySelector(".mail-flap").getContext("2d");
  const pocket = scene.querySelector(".mail-pocket").getContext("2d");
  for (const ctx of [flap,pocket]) ctx.drawImage(bg.canvas,0,0);
  // Extend the folds under the wax so the seal lifts cleanly.
  flap.drawImage(bg.canvas,158,376,74,20,158,411,74,58);
  pocket.save();
  pocket.clip(new Path2D("M158 423 L232 423 L232 460 L195 435 L158 463 Z"));
  pocket.drawImage(bg.canvas,131,428,20,20,158,423,37,41);
  pocket.drawImage(bg.canvas,240,428,20,20,195,423,37,41);
  pocket.restore();
  pocket.save();
  pocket.clip(new Path2D("M158 463 L195 435 L232 460 L232 480 L158 480 Z"));
  pocket.drawImage(bg.canvas,158,480,74,12,158,435,74,45);
  pocket.restore();
  // Extend the strip of night sky behind the envelope during the half turn.
  bg.save();
  bg.clip(new Path2D("M26 330 L357 318 L365 533 L33 545 Z"));
  bg.drawImage(bg.canvas,26,312,340,6,26,318,340,228);
  bg.restore();
  reader.replaceChildren(scene);
  scene.querySelector(".mail-heading").after(winterSnow());
  const delay = ms => new Promise(resolve=>setTimeout(resolve,matchMedia("(prefers-reduced-motion: reduce)").matches?0:ms));
  const tap = () => new Promise(resolve=>{button.onclick=()=>{button.onclick=null;resolve()};});
  await tap();
  scene.classList.add("turned");
  await delay(710);
  button.setAttribute("aria-label","Открыть письмо");
  await tap();
  scene.classList.add("unsealed");
  await delay(1550);
}

async function readLetter() {
  const preview = new URLSearchParams(location.search).get("preview");
  const request = action => api("/api/gifts", preview ? {action,preview} : {action});
  const reader = document.createElement("main");
  reader.id = "winter-reader";
  document.body.append(reader);
  document.body.style.overflow = "hidden";
  reader.innerHTML = '<p>Открываю письмо…</p>';
  try {
    const letter = await request("read");
    const animated = letter.sides?.length === 2;
    if (animated) await openEnvelope(reader,letter);
    const snow = reader.querySelector(".mail-snow");
    reader.innerHTML = `<article>
      ${letter.image ? `<div class="mail-page"><img alt="Письмо от Дрона Мороза" src="data:image/jpeg;base64,${letter.image}"></div>` : ""}
      <section><h1>${esc(letter.name)}, с Новым годом!</h1>
      <p>${esc(letter.body)}</p><i>Дрон Мороз</i>
      <footer id="letter-end"><b>♫ ${esc(letter.track)}</b><span role="status">Трек придёт в чат с ботом</span></footer>
      <button id="send-track" hidden>Получить трек</button>
      <button id="share-letter">Поделиться письмом</button>
      <small>В письме видны имя и поздравление. Выбрать чат можно перед отправкой.</small>
      <button id="exit-letter">Вернуться в чат</button></section></article>`;
    reader.querySelector(".mail-page")?.append(snow || winterSnow());
    const status = reader.querySelector("[role=status]");
    const retry = $("#send-track");
    $("#exit-letter").onclick = () => tg.close();
    if (letter.preview || preview) {
      status.textContent = "Предпросмотр · трек не отправляется";
      retry.remove();
      $("#share-letter").remove();
      reader.querySelector("small").remove();
      return;
    }
    async function finish() {
      retry.hidden = true;
      try {
        await request("finish");
        status.textContent = "Трек в чате с ботом";
      } catch(e) { status.textContent = e.message; retry.hidden = false; }
    }
    retry.onclick = finish;
    let timer;
    const end = $("#letter-end");
    function checkEnd() {
      clearTimeout(timer);
      const box = end.getBoundingClientRect();
      if (document.visibilityState === "visible" && box.bottom <= reader.clientHeight+1 && box.top >= 0) {
        timer = setTimeout(() => {
          reader.removeEventListener("scroll",checkEnd);
          document.removeEventListener("visibilitychange",checkEnd);
          window.removeEventListener("resize",checkEnd);
          finish();
        }, 850);
      }
    }
    reader.addEventListener("scroll",checkEnd);
    document.addEventListener("visibilitychange",checkEnd);
    window.addEventListener("resize",checkEnd);
    checkEnd();
    $("#share-letter").onclick = async function() {
      this.disabled = true;
      try {
        const {id} = await request("share");
        if (tg.isVersionAtLeast?.("8.0") && tg.shareMessage) tg.shareMessage(id);
        else this.textContent = "Перешли письмо из чата с ботом";
      } catch(e) { this.textContent = "Повторить отправку"; status.textContent = e.message; }
      finally { this.disabled = false; }
    };
  } catch(e) { reader.textContent = e.message; }
}

async function init() {
  applyAppTheme(store.get("appTheme", "auto"));
  if (tg) {
    tg.ready();
    tg.expand();
    try { tg.disableVerticalSwipes?.(); } catch {}
  }
  if (!tg?.initData) {
    document.querySelector(".top").hidden = true;
    $("#results").innerHTML = empty("plug", "Открой через Telegram", "Это приложение работает внутри бота: нажми кнопку «Музыка» в чате с ним");
    return;
  }
  try {
    state.me = await api("/api/me");
  } catch (e) {
    $("#results").innerHTML = empty("plug", "Бот не отвечает", e.message);
    return;
  }
  if (state.me.isAdmin) {
    APP_THEMES.push(["xp","Windows XP","#095de5","#469a29"]);
    if(new URLSearchParams(location.search).get("letter")!=="1") installDesktop();
  }
  state.source = state.me.settings.source;
  applyAppTheme(state.me.settings.appTheme);
  if (new URLSearchParams(location.search).get("letter") === "1") return readLetter();
  renderSources();
  renderHome();
  // Once per version: what changed, for those who used the app before.
  if (state.me.seenVersion !== state.me.version) {
    if (store.get(versionKey(), null) !== state.me.version && store.get("recentQueries", []).length) whatsNew();
    else rememberVersion();
  }

  // A shared playlist: ?pl=<code> from the bot's button, or startapp=pl_<code>.
  const startParam = tg.initDataUnsafe?.start_param || "";
  const params = new URLSearchParams(location.search);
  const code = params.get("pl") || (startParam.startsWith("pl_") ? startParam.slice(3) : "");
  if (params.get("gifts") === "1" || startParam === "gifts") return openGifts();
  if (code) openShared(code);
  if (params.get("tab") === "cards" || startParam === "cards") showTab("cards");
}

// ---------- admin panel ----------
const adminState = { stats: null, users: null, query: "", page: 0 };

function fmtUptime(sec) {
  const s = Math.max(0, Number(sec) || 0);
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  return [d ? `${d}д` : "", (h || d) ? `${h}ч` : "", `${m}м`].filter(Boolean).join(" ");
}

function fmtAgo(ts) {
  if (!ts) return "—";
  const diff = Math.max(0, Math.floor(Date.now() / 1000) - ts);
  if (diff < 60) return "сейчас";
  if (diff < 3600) return `${Math.floor(diff / 60)}м назад`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}ч назад`;
  return `${Math.floor(diff / 86400)}д назад`;
}

async function openAdmin() {
  if (!state.me?.isAdmin) return;
  state.overlay = { type: "admin" };
  $("#overlay").hidden = false;
  tg?.BackButton?.show?.();
  $("#overlay-body").innerHTML = `<div class="overlay-head"><button class="icon-btn" data-action="close-overlay">${ICON.back}</button><h2>Админ-панель</h2></div><p class="note">Загружаю статистику…</p>`;
  try {
    const [stats, users] = await Promise.all([
      api("/api/admin/stats"),
      api(`/api/admin/users?q=${encodeURIComponent(adminState.query)}&page=${adminState.page}`),
    ]);
    adminState.stats = stats;
    adminState.users = users;
    renderAdmin();
  } catch (e) {
    toast(e.message, true);
    closeOverlay();
  }
}

async function loadAdminUsers(page = 0) {
  const input = $("#admin-q");
  if (input) adminState.query = input.value.trim();
  adminState.page = page;
  try {
    adminState.users = await api(`/api/admin/users?q=${encodeURIComponent(adminState.query)}&page=${page}`);
    renderAdmin();
  } catch (e) {
    toast(e.message, true);
  }
}

async function adminToggleBan(uid, banned) {
  try {
    await api("/api/admin/ban", { userId: uid, banned });
    haptic("success");
    toast(banned ? `Забанен: ${uid}` : `Разбанен: ${uid}`);
    await openAdmin();
  } catch (e) {
    toast(e.message, true);
  }
}

async function adminClearCache() {
  if (!await confirmDialog("Очистить кэш Telegram file_id? Треки при следующем запросе скачаются заново.")) return;
  try {
    const res = await api("/api/admin/clear-cache", {});
    haptic("success");
    toast(`Очищено записей: ${res.removed}`);
    await openAdmin();
  } catch (e) {
    toast(e.message, true);
  }
}

async function adminBroadcast() {
  const box = $("#admin-bc");
  const text = box?.value.trim();
  if (!text) return toast("Напиши текст рассылки", true);
  if (!await confirmDialog(`Разослать это сообщение всем активным пользователям (${adminState.stats?.users || 0})?`)) return;
  toast("Запускаю рассылку…");
  try {
    const res = await api("/api/admin/broadcast", { text });
    if (box) box.value = "";
    haptic("success");
    toast(`Рассылка запущена (${res.queued} юзеров) — итог придёт в чат`);
  } catch (e) {
    toast(e.message, true);
  }
}

const adminViews={overview:"Обзор",people:"Люди",system:"Система",send:"Рассылка"};
Object.assign(adminState,{view:"overview",week:false,draft:""});
document.addEventListener("click", e=>{
 const item=e.target.closest("[data-panel],[data-period]");
 if(!item||!state.me?.isAdmin)return;
 if(item.dataset.panel)adminState.view=item.dataset.panel;
 if(item.dataset.period)adminState.week=item.dataset.period==="week";
 renderAdmin();
});
document.addEventListener("input",e=>{if(e.target.id==="admin-bc")adminState.draft=e.target.value});
document.addEventListener("keydown",e=>{if(e.target.id==="admin-q"&&e.key==="Enter")loadAdminUsers(0)});
function renderAdmin(){
 const {stats:s,users:u,week,view}=adminState;
 if(!s||!u||state.overlay?.type!=="admin")return;
 const line=(name,v)=>`<div class="metric"><span>${esc(name)}</span><b>${esc(String(v))}</b></div>`;
 const number=(n,t)=>`<div><b>${Number(n||0).toLocaleString("ru-RU")}</b><small>${t}</small></div>`;
 const top=s.top||[],peak=Math.max(1,...top.map(t=>t.plays));
 const overview=`<div class="period"><h3>Активность</h3><div>${["day","week"].map(k=>`<button data-period="${k}" aria-pressed="${week===(k==="week")}">${k==="day"?"24 часа":"7 дней"}</button>`).join("")}</div></div>
 <div class="numbers">${number(week?s.activeWeek:s.activeDay,"Активные пользователи")}${number(week?s.listensWeek:s.listensDay,"Прослушивания")}</div>
 <h3>За всё время</h3>
 ${line("Пользователи",s.users)}${line("Новые за 24 часа","+"+s.newDay)}${line("Скачивания",s.downloads)}${line("Карточки с треком",s.cardsSent)}
 <button class="event-link" data-action="gifts">Новогодний розыгрыш <span>→</span></button>
 <h3>Треки недели</h3><small>По числу прослушиваний</small>
 ${top.map((t,i)=>`<div class="rank"><span>${i+1}</span>${t.cover?`<img src="${esc(t.cover)}" alt="">`:""}<div>${esc(t.title)}<progress value="${t.plays}" max="${peak}" aria-label="Прослушивания"></progress></div><b>${t.plays}</b></div>`).join("")||"<p>За неделю прослушиваний пока нет</p>"}`;
 const users=`<div class="field"><input id="admin-q" type="search" aria-label="Поиск пользователей" placeholder="Имя, ID, @ник или stats.fm" value="${esc(adminState.query)}"><button class="btn small" data-action="admin-search">Найти</button></div>
 <h3>Пользователи · ${u.total}</h3>
 ${u.users.map(x=>`<div class="person"><div><b>${esc(x.name||x.username||String(x.id))}</b><small>${esc([x.username&&"@"+x.username,"ID "+x.id,x.statsfm&&"stats.fm "+x.statsfm,x.listenbrainz&&"ListenBrainz "+x.listenbrainz,x.scrobbler&&"Скробблер"].filter(Boolean).join(" · "))}</small><small>Скачиваний ${x.downloads} ${x.lastSeen?" · "+fmtAgo(x.lastSeen):""}</small></div><button class="btn small" data-admin-ban="${x.id}:${x.banned?0:1}">${x.banned?"Разблокировать":"Заблокировать"}</button></div>`).join("")||"<p>Никого не нашли</p>"}
 ${u.pages>1?`<div class="btn-row"><button data-admin-page="${u.page-1}" ${!u.page?"disabled":""}>Назад</button>${u.page+1} / ${u.pages}<button data-admin-page="${u.page+1}" ${u.page+1>=u.pages?"disabled":""}>Дальше</button></div>`:""}`;
 const system=`<h3>Бот</h3>${line("Время работы",fmtUptime(s.uptime))}${line("Активные загрузки",s.activeDownloads)}${line("База данных",s.dbBytes==null?"Нет данных":(s.dbBytes/1048576).toFixed(2)+" МБ")}${line("Плейлисты",s.playlists)}${line("Заблокированы",s.banned)}${line("Файлы в кэше",s.files)}
 <button class="btn wide" data-action="admin-clear-cache">Очистить кэш файлов</button>
 <h3>Скробблеры</h3>${line("stats.fm",s.linkedStatsfm)}${line("ListenBrainz",s.linkedLb)}${line("По ссылке",s.linkedPush)}
 <h3>Источники</h3><p>${esc((s.sources||[]).join(" · "))}</p>`;
 const send=`<h3><label for="admin-bc">Сообщение для всех</label></h3><textarea rows="7" id="admin-bc" placeholder="Текст сообщения с поддержкой HTML">${esc(adminState.draft)}</textarea><small>Для фото и видео ответь командой /broadcast на сообщение в чате с ботом.</small><button class="btn primary wide" data-action="admin-broadcast">Отправить всем</button>`;
 $("#overlay-body").innerHTML=`<section class="console"><div class="overlay-head"><button class="icon-btn" aria-label="Назад" data-action="close-overlay">${ICON.back}</button><h2>Админ-панель</h2><button class="icon-btn" aria-label="Обновить" data-action="admin-refresh">${ICON.retry}</button></div>
 <nav>${Object.entries(adminViews).map(([id,name])=>`<button data-panel="${id}" aria-pressed="${view===id}">${name}</button>`).join("")}</nav>
 ${{overview,people:users,system,send}[view]}</section>`;
 $("#overlay").scrollTop=0;
}

// Optional desktop. Use the same tab, search, editor and admin handlers as the native theme.
function installDesktop() {
  if (!state.me?.isAdmin || document.getElementById("desk")) return;
  const root=document.documentElement;
  const names={search:"Поиск музыки",library:"Моя музыка",friends:"MSN Messenger",cards:"Свойства карточки",settings:"Панель управления"};
  const icons={search:"Search",library:"MyMusic",friends:"MSNMessenger",cards:"MyPictures",settings:"ControlPanel"};
  const tabs=Object.keys(names);
  const pic=(name)=>'<img alt="" src="/static/xp62/'+name+'.png">';
  const link=(key,title=names[key])=>'<button data-tab="'+key+'">'+pic(icons[key])+esc(title)+'</button>';
  const action=(icon,act,title)=>'<button data-action="'+act+'">'+pic(icon)+title+'</button>';
  const buttons=tabs.map(k=>link(k)).join("");
  const menu='<div class="xp-programs"><div>'+buttons+'</div><div>'+action("AdministrativeTools","open-admin","Администрирование")+action("Email","gifts","Зимняя почта")+action("HelpandSupport","whats-new","Что нового")+'</div></div>';
  document.body.insertAdjacentHTML("beforeend",`
    <div id="desk" class="xp-only">${buttons}</div>
    <div id="xframe" class="xp-only">
      <div id="xtitle"><span></span><button id="xmin" aria-label="Свернуть"></button><button id="xmax" aria-label="Развернуть"></button><button id="xclose" aria-label="Закрыть окно"></button></div>
      <div id="xcommands"><button data-xmenu="file">Файл</button><button data-xmenu="view">Вид</button><button data-xmenu="tool">Сервис</button><button data-xmenu="help">Справка</button></div>
      <div id="xdrop" hidden></div>
    </div>
    <aside id="xstart" class="xp-only" hidden><header>${pic("UserAccounts")}${esc(state.me.name || "Администратор")}</header>${menu}
      <footer><button id="xexit">${pic("Power")}Закрыть HideMusic</button></footer></aside>
    <footer id="xtask" class="xp-only"><button id="xgo" aria-label="Пуск" aria-expanded="false"></button><button id="xcurrent"></button><time></time></footer>`);
  const drop=$("#xdrop"),start=$("#xstart"),current=$("#xcurrent");
  const regular=()=>root.dataset.theme==="xp" && !$("#winter-reader");
  const hide=()=>{drop.hidden=start.hidden=true;$("#xgo").setAttribute("aria-expanded","false")};
  const restore=()=>{root.classList.remove("minimized");hide()};
  const minimize=()=>{hide();root.classList.toggle("minimized")};
  const clock=()=>{$("#xtask time").textContent=new Date().toLocaleTimeString("ru",{hour:"2-digit",minute:"2-digit"})};
  clock();setInterval(clock,30000);
  function paint() {
    if (!regular()) { restore();root.classList.remove("xfull"); return; }
    let tab=state.tab||"search",name=names[tab],icon=icons[tab];
    const ov=state.overlay;
    if(ov){
      [name,icon]=ov.type==="admin"?["Администрирование","AdministrativeTools"]:ov.type==="gifts"?["Зимняя почта","Email"]:ov.kind==="editor"?["Редактор карточки","Paint"]:[ov.title||"Моя музыка","MyMusic"];
    }
    const caption=pic(icon)+esc(name);
    $("#xtitle span").innerHTML=caption;
    current.innerHTML=caption;
    $("#xmax").ariaLabel=root.classList.contains("xfull")?"Восстановить":"Развернуть";
  }
  const commands={
    file:link("search")+link("library")+link("cards"),
    view:buttons,
    tool:link("settings")+action("AdministrativeTools","open-admin","Администрирование")+action("Email","gifts","Зимняя почта"),
    help:action("HelpandSupport","whats-new","Что нового")
  };
  $("#xgo").onclick=()=>{const show=start.hidden;hide();start.hidden=!show;$("#xgo").setAttribute("aria-expanded",String(show))};
  $("#xexit").onclick=()=>{hide();tg?.close?.()};
  $("#xmin").onclick=current.onclick=minimize;
  $("#xmax").onclick=()=>{root.classList.toggle("xfull");paint()};
  $("#xclose").onclick=()=>{hide();if(state.overlay)goBack();else minimize()};
  $("#xcommands").onclick=e=>{
    const b=e.target.closest("[data-xmenu]");
    if(!b)return;
    const k=b.dataset.xmenu,show=drop.hidden||drop.dataset.kind!==k;
    hide();drop.innerHTML=commands[k];drop.dataset.kind=k;
    drop.style.left=Math.min(b.offsetLeft,$("#xframe").clientWidth-226)+"px";drop.hidden=!show;
  };
  document.addEventListener("click",e=>{
    if(!regular())return;
    if(e.target.closest("#xstart button,#desk button,#xdrop button"))restore();
    if(!e.target.closest("#xgo,#xstart,#xcommands,#xdrop"))hide();
  },true);
  document.addEventListener("keydown",e=>{if(regular() && e.key==="Escape")hide()});
  new MutationObserver(paint).observe(root,{attributes:true,attributeFilter:["data-theme"]});
  new MutationObserver(paint).observe($("#overlay"),{attributes:true,attributeFilter:["hidden"]});
  const pages = new MutationObserver(paint);
  document.querySelectorAll("#app .page").forEach(el=>pages.observe(el,{attributes:true,attributeFilter:["hidden"]}));
  $("#page-search .top").insertAdjacentHTML("beforebegin",'<div class="xp-only xbanner">'+pic("Search")+'<b>Найти музыку</b></div>');
  $("#page-library .content").insertAdjacentHTML("afterbegin",'<div class="xp-only xbanner">'+pic("MyMusic")+'<b>Моя музыка</b></div>');
  $("#page-friends .my-music").insertAdjacentHTML("afterbegin",'<div class="xp-only xbuddy">'+pic("MSNMessenger")+esc(state.me.name)+'</div>');
  $("#page-cards .card-title").insertAdjacentHTML("afterend",'<div id="xparts" class="xp-only">'+Array.from($("#card-kind").options,(o,i)=>'<button data-xpart="'+i+'">'+esc(o.textContent)+'</button>').join("")+'</div>');
  $("#xparts").onclick=e=>{if(e.target.dataset.xpart!=null)selectPart(+e.target.dataset.xpart)};
  $("#settings").addEventListener("click",e=>{
    const target=e.target.closest("[data-xcategory]");
    if(target)xpCategory(target.dataset.xcategory);
  });
  paint();
}
let xpCategoryIndex="";
function xpCategory(key){
  xpCategoryIndex=key;
  $("#settings").dataset.cat=key;
  $("#settings").querySelectorAll(".group-label").forEach((el,i)=>{
    el.classList.toggle("xselected",String(i)===key);
  });
  if(document.documentElement.dataset.theme==="xp") $("#app").scrollTop=0;
}
function controlPanel(){
  if(!state.me.isAdmin)return;
  const icons=["Search","WindowsMediaPlayer9","DisplayProperties"];
  const items=Array.from($("#settings").querySelectorAll(".group-label"),(el,i)=>
    '<button data-xcategory="'+i+'"><img alt="" src="/static/xp62/'+icons[i]+'.png">'+esc(el.textContent)+'</button>').join("");
  $("#settings .tiles").insertAdjacentHTML("afterend",'<div class="xp-only panel-home"><b>Выберите категорию</b>'+items+'</div><button class="xp-only panel-back" data-xcategory=""><img alt="" src="/static/xp62/Back.png">Все категории</button>');
  xpCategory(xpCategoryIndex);
}

init();


function renderClosedEvent(g) {
  const ready = g.count >= g.goal;
  const result = !g.published ? (g.wish ? "Твоё письмо готовится. Оно придёт в личный чат с ботом." : "Приём желаний закрыт.") : g.won ? "Ты в семёрке победителей! Дрон Мороз свяжется с тобой в Telegram."
    : g.wish ? "Твоё личное письмо уже в чате с ботом." : "Семь победителей выбраны!";
  const admin = g.done ? (g.winners || []).map(w => `
    <div class="card gift-entry"><b>${esc(w.name || "Участник")}</b>
      <p class="note">${w.username ? "@" + esc(w.username) + " · " : ""}ID ${w.id}</p>
      <p>${esc(w.wish)}</p>
      ${w.pickup ? `<p><b>ПВЗ</b> · ${esc(w.pickup)}</p>` : ""}
      <a class="btn small" href="${w.username ? "https://t.me/" + encodeURIComponent(w.username) : "tg://user?id=" + w.id}">Открыть профиль</a></div>`).join("")
    : `<div class="card gifts-form">
      <label for="gift-goal">Минимум участников</label>
      <div class="btn-row"><input id="gift-goal" type="number" inputmode="numeric" min="7" max="1000000" value="${g.goal}">
      <button class="btn" data-action="gift-goal">Сохранить</button></div>
      <button class="btn primary wide" data-action="gift-draw" ${ready ? "" : "disabled"}>Выбрать 7 победителей</button>
      <small>Выбор случайный. Повторный розыгрыш недоступен. Письма отправляются отдельно через /letters в боте.</small></div>`;
  $("#overlay-body").innerHTML = `
    <div class="gift-head"><button class="icon-btn" aria-label="Назад" data-action="close-overlay">${ICON.back}</button>
      <b>Новый год · 2027</b><button class="icon-btn" aria-label="Обновить" data-action="gifts">${ICON.retry}</button></div>
    <section class="gift-hero"><div><small>${g.done ? "ЗИМНЯЯ ПОЧТА" : "ОТ ДРОНА МОРОЗА"}</small>
      <strong>${g.done ? (g.published ? "Письмо отправлено" : "Приём заявок закрыт") : "Семь подарков под ёлкой"}</strong>
      <span>${g.done ? result : "Напиши, о чём мечтаешь. Для розыгрыша нужно минимум " + g.goal + " " + plural(g.goal, ["участник", "участника", "участников"]) + ". Семерых победителей я выберу случайно."}</span>
      <progress max="${g.goal}" value="${Math.min(g.goal, g.count)}"></progress>
      <b>Участников — ${g.count}${g.done || ready ? "" : " из " + g.goal}</b></div></section>
    ${g.done ? (g.wish ? `<div class="card gift-entry"><b>Твоё желание</b><p>${esc(g.wish)}</p>${g.pickup ? `<p>ПВЗ · ${esc(g.pickup)}</p>` : ""}</div>` : "") :
    `<section class="card gifts-form">
      <div><b>Подарок до 1 000 ₽ включительно</b>
        <p class="note">Для заказа с маркетплейса укажи товар и оставь адрес пункта выдачи.</p></div>
      <label for="gift-wish">${g.wish ? "Ты участвуешь! Твоё желание" : "Письмо Дрону Морозу"}</label>
      <textarea id="gift-wish" maxlength="300" rows="4" placeholder="На Новый год мне хочется…">${esc(g.wish)}</textarea>
      <label class="gift-market"><input type="checkbox" id="gift-market" ${g.pickup ? "checked" : ""}> Заказ с маркетплейса</label>
      <div id="gift-address" ${g.pickup ? "" : "hidden"}>
        <label for="gift-pickup">Маркетплейс, город и адрес ПВЗ</label>
        <textarea id="gift-pickup" rows="2" maxlength="180" placeholder="Например, Ozon, Омск, ул. Ленина, 10">${esc(g.pickup)}</textarea>
      </div>
      <small>Не пиши домашний адрес и телефон. Администраторы увидят твоё желание сразу, а адрес ПВЗ — только в случае победы.</small>
      <button class="btn primary wide" data-action="gift-wish">${g.wish ? "Сохранить изменения" : "Загадать желание"}</button>
      <small>Одна заявка на аккаунт. До розыгрыша её можно изменить или отозвать. Итоги появятся здесь.</small>
      ${g.wish ? '<button class="btn wide" data-action="gift-withdraw">Отозвать заявку</button>' : ""}
    </section>`}
    ${state.me.isAdmin ? `<div class="section-title">${g.done ? "Победители" : "Управление розыгрышем"}</div>${admin}
      <div id="gift-entries"><button class="btn wide" data-action="gift-page" data-page="0">Смотреть заявки</button></div>` : ""}`;
}

