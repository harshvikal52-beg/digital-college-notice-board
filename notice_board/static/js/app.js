// ---------- Theme toggle (dark / light) ----------
const themeBtn = document.getElementById("theme-toggle");
function paintThemeIcon() {
  themeBtn.textContent = document.documentElement.dataset.theme === "light" ? "\u2600\uFE0F" : "\uD83C\uDF19";
}
if (themeBtn) {
  paintThemeIcon();
  themeBtn.onclick = () => {
    const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("theme", next);
    paintThemeIcon();
  };
}

// ---------- Animated number counters ----------
document.querySelectorAll("[data-count]").forEach(el => {
  const target = parseInt(el.dataset.count) || 0;
  let n = 0;
  const step = Math.max(1, Math.ceil(target / 40));
  const t = setInterval(() => {
    n = Math.min(target, n + step);
    el.textContent = n;
    if (n >= target) clearInterval(t);
  }, 30);
});

// ---------- Scroll reveal ----------
const io = new IntersectionObserver(es => es.forEach(e => {
  if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
}), { threshold: .12 });
document.querySelectorAll(".reveal").forEach(el => io.observe(el));

// ---------- Back to top ----------
const toTop = document.getElementById("to-top");
window.addEventListener("scroll", () => toTop.classList.toggle("show", window.scrollY > 400));
toTop.onclick = () => window.scrollTo({ top: 0, behavior: "smooth" });

// ---------- Dashboard table filter ----------
const tf = document.getElementById("tfilter");
if (tf) tf.oninput = () => {
  const q = tf.value.toLowerCase();
  document.querySelectorAll("#ntable tr:not(:first-child)").forEach(r =>
    r.style.display = r.textContent.toLowerCase().includes(q) ? "" : "none");
};

// ---------- Share buttons on notice page ----------
const cp = document.getElementById("copy-link");
if (cp) {
  cp.onclick = () => { navigator.clipboard.writeText(location.href); toast("Link copied!"); };
  document.getElementById("wa-share").href =
    "https://wa.me/?text=" + encodeURIComponent(document.title + " " + location.href);
}

// ---------- Live alerts: in-app toast + browser notification ----------
const toasts = document.getElementById("toasts");
let last = parseInt(localStorage.getItem("lastSeen") || "0");

function toast(text, urgent) {
  const t = document.createElement("div");
  t.className = "toast" + (urgent ? " urgent" : "");
  t.textContent = text;
  toasts.appendChild(t);
  setTimeout(() => t.remove(), 7000);
}

async function poll() {
  try {
    const r = await fetch("/api/latest?since=" + last);
    const d = await r.json();
    if (last === 0) { last = d.latest; }
    else d.notices.forEach(n => {
      toast("New notice: " + n.title, n.priority === "urgent");
      if (window.Notification && Notification.permission === "granted")
        new Notification("College Notice", { body: n.title });
    });
    last = d.latest;
    localStorage.setItem("lastSeen", last);
  } catch (e) {}
}
poll(); setInterval(poll, 20000);

const btn = document.getElementById("enable-push");
if (btn) btn.onclick = async () => {
  const p = await Notification.requestPermission();
  toast(p === "granted" ? "Browser notifications enabled" : "Permission denied");
};

// ================= v3 ADDITIONS =================
// ---------- Image carousel (notice page) ----------
const car = document.getElementById("carousel");
if (car) {
  const slides = car.querySelectorAll(".slide");
  const dots = car.querySelectorAll(".dot-i");
  const now = document.getElementById("c-now");
  let i = 0, timer;
  function show(n) {
    i = (n + slides.length) % slides.length;
    slides.forEach((s, k) => s.classList.toggle("active", k === i));
    dots.forEach((d, k) => d.classList.toggle("active", k === i));
    if (now) now.textContent = i + 1;
  }
  function auto() { clearInterval(timer); if (slides.length > 1) timer = setInterval(() => show(i + 1), 4500); }
  const prev = car.querySelector(".c-prev"), next = car.querySelector(".c-next");
  if (prev) prev.onclick = () => { show(i - 1); auto(); };
  if (next) next.onclick = () => { show(i + 1); auto(); };
  dots.forEach((d, k) => d.onclick = () => { show(k); auto(); });
  auto();
}

// ---------- Lightbox (gallery + carousel images) ----------
const lb = document.createElement("div");
lb.id = "lightbox";
lb.innerHTML = '<button class="lb-x" type="button">&times;</button><img alt=""><div class="lb-cap"></div>';
document.body.appendChild(lb);
function closeLb() { lb.classList.remove("open"); }
document.querySelectorAll("[data-lightbox]").forEach(img => img.addEventListener("click", () => {
  lb.querySelector("img").src = img.src;
  const cap = lb.querySelector(".lb-cap");
  cap.textContent = img.dataset.caption || "";
  if (img.dataset.link) {
    const a = document.createElement("a");
    a.href = img.dataset.link; a.textContent = "Open notice \u2192"; cap.appendChild(a);
  }
  lb.classList.add("open");
}));
lb.addEventListener("click", e => { if (e.target === lb || e.target.classList.contains("lb-x")) closeLb(); });
document.addEventListener("keydown", e => { if (e.key === "Escape") closeLb(); });

// ---------- "+ Add" category on the notice form ----------
const addCat = document.getElementById("add-cat");
if (addCat) addCat.onclick = async () => {
  const name = prompt("New category name:");
  if (!name || !name.trim()) return;
  const body = new URLSearchParams({ name: name.trim() });
  const r = await fetch("/api/category", { method: "POST", body });
  if (!r.ok) { toast("Could not add category"); return; }
  const c = await r.json();
  const sel = document.getElementById("cat-select");
  let opt = [...sel.options].find(o => o.value == c.id);
  if (!opt) { opt = new Option(c.name, c.id); sel.add(opt); }
  sel.value = c.id;
  toast("Category ready: " + c.name);
};
