import { animate, inView, stagger } from "motion";

const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
const activeAnimations = new Set();
const busyForms = new Map();
const accordions = new Map();
const ease = [0.22, 1, 0.36, 1];

function motion(element, keyframes, options = {}) {
  if (reduceMotion.matches || typeof element.animate !== "function") return null;
  try {
    const controls = animate(element, keyframes, { duration: 0.24, ease, ...options });
    activeAnimations.add(controls);
    Promise.resolve(controls).then(
      () => activeAnimations.delete(controls),
      () => activeAnimations.delete(controls),
    );
    return controls;
  } catch {
    return null;
  }
}

function finishAnimations() {
  activeAnimations.forEach((controls) => controls.complete());
  activeAnimations.clear();
  accordions.forEach(({ finish }) => finish());
  accordions.clear();
}

function entrances() {
  if (reduceMotion.matches || !("IntersectionObserver" in window)) return;
  const candidates = document.querySelectorAll(
    ".page-heading, .page-hero, .auth-aside, .auth-panel, .metric-tiles > *, .journey > *, " +
    ".result-summary > *, .main-content > .card, .main-content > section.card, " +
    ".form-layout > .card, .guide-section, [data-animate]",
  );
  const seen = new WeakSet();
  candidates.forEach((element, index) => {
    inView(element, () => {
      if (seen.has(element)) return;
      seen.add(element);
      // Content stays visible when JavaScript, observation or animation fails.
      motion(element, { opacity: [0, 1], y: [10, 0] }, {
        duration: 0.44,
        delay: stagger(0.035, { startDelay: 0 })(index % 4, 4),
      });
    }, { amount: 0.08 });
  });
}

function disclosures() {
  document.querySelectorAll("details.disclosure, details.help-details").forEach((details) => {
    const summary = details.querySelector(":scope > summary");
    if (!summary) return;
    summary.addEventListener("click", (event) => {
      if (event.defaultPrevented || event.target.closest("a, button, input, select")) return;
      // Enter and Space keep native summary activation and follow the same click path.
      if (reduceMotion.matches || typeof details.animate !== "function") return;
      event.preventDefault();
      const previous = accordions.get(details);
      const opening = previous ? !previous.opening : !details.open;
      const startHeight = details.getBoundingClientRect().height;
      previous?.controls?.stop();
      if (!opening && details.contains(document.activeElement) && document.activeElement !== summary) {
        summary.focus({ preventScroll: true });
      }
      details.open = true;
      const border = parseFloat(getComputedStyle(details).borderTopWidth) + parseFloat(getComputedStyle(details).borderBottomWidth);
      details.style.height = "auto";
      const endHeight = opening ? details.getBoundingClientRect().height : summary.getBoundingClientRect().height + border;
      details.style.height = `${startHeight}px`;
      const entry = {
        opening,
        controls: null,
        finish() {
          if (accordions.get(details) !== entry) return;
          details.open = opening;
          details.style.removeProperty("height");
          accordions.delete(details);
        },
      };
      accordions.set(details, entry);
      entry.controls = motion(details, { height: [startHeight, endHeight] }, { duration: 0.25 });
      if (entry.controls) Promise.resolve(entry.controls).then(entry.finish, entry.finish);
      else entry.finish();
    });
  });
}

function submitLabel(button) {
  if (button.dataset.loadingLabel) return button.dataset.loadingLabel;
  const label = button.textContent.trim();
  if (label.includes("Рассчитать")) return "Рассчитываем…";
  if (label.includes("Войти")) return "Входим…";
  if (label.includes("Выйти")) return "Выходим…";
  if (label.includes("Создать аккаунт") || label.includes("Зарегистрироваться")) return "Создаём аккаунт…";
  if (label.includes("Удалить")) return "Удаляем…";
  return "Отправляем…";
}

function resetForms() {
  busyForms.forEach((saved, form) => {
    form.removeAttribute("aria-busy");
    delete form.dataset.submitting;
    saved.status.remove();
    if (saved.button) {
      saved.button.innerHTML = saved.html;
      saved.button.classList.remove("is-loading");
      if (saved.ariaDisabled === null) saved.button.removeAttribute("aria-disabled");
      else saved.button.setAttribute("aria-disabled", saved.ariaDisabled);
    }
  });
  busyForms.clear();
}

function submissions() {
  document.querySelectorAll('form[method="post" i]').forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (event.defaultPrevented || form.target === "_blank") return;
      if (form.dataset.submitting === "true") {
        event.preventDefault();
        return;
      }
      form.dataset.submitting = "true";
      queueMicrotask(() => {
        if (event.defaultPrevented) {
          delete form.dataset.submitting;
          return;
        }
        const button = event.submitter || form.querySelector('button[type="submit"], button:not([type]), input[type="submit"]');
        const status = document.createElement("span");
        status.className = "visually-hidden";
        status.setAttribute("role", "status");
        status.textContent = "Запрос отправляется. Пожалуйста, подождите.";
        busyForms.set(form, { button, html: button?.innerHTML || "", ariaDisabled: button?.getAttribute("aria-disabled") ?? null, status });
        form.setAttribute("aria-busy", "true");
        form.append(status);
        if (button && button.tagName === "BUTTON") {
          // Keep the submitter enabled so its name/value still reaches Django.
          button.setAttribute("aria-disabled", "true");
          button.classList.add("is-loading");
          button.textContent = submitLabel(button);
        }
      });
    });
  });
}

function scoreBars() {
  document.querySelectorAll("[data-flow]").forEach((track) => {
    const value = Number(String(track.dataset.flow).replace(",", "."));
    const bar = track.querySelector(".flow-bar");
    if (!bar || !Number.isFinite(value)) return;
    bar.style.width = `${Math.min(Math.abs(value), 1) * 50}%`;
    bar.classList.toggle("negative", value < 0);
  });
  document.querySelectorAll(".vikor-score-track").forEach((track) => {
    const bar = track.querySelector(".vikor-score-bar");
    if (!bar) return;
    const raw = bar.dataset.vikorScore ?? track.dataset.vikorScore ?? bar.dataset.score ?? track.dataset.score;
    if (raw === undefined || raw.trim() === "") return;
    const value = Number(raw.replace(",", "."));
    if (!Number.isFinite(value)) return;
    bar.style.width = `${Math.max(0, Math.min(1, value)) * 100}%`;
    motion(bar, { scaleX: [0, 1] }, { duration: 0.55 });
  });
}

function formatRawNumber(value) {
  return new Intl.NumberFormat("ru-RU", {
    maximumSignificantDigits: 12,
    notation: value !== 0 && (Math.abs(value) < 0.0001 || Math.abs(value) >= 1e12) ? "scientific" : "standard",
  }).format(value);
}

function weightPreview() {
  document.querySelectorAll("form[data-vikor-editor]").forEach((form) => {
    const inputs = [...form.querySelectorAll('input[name$="_weight"]')];
    const previews = [...form.querySelectorAll("[data-weight-preview]")];
    const vInput = form.querySelector('[name="vikor_v"]');
    const output = form.querySelector("[data-vikor-strategy-output]");
    const update = () => {
      const weights = inputs.map((input) => input.value.trim() ? Number(input.value.replace(",", ".")) : NaN);
      const largest = Math.max(...weights);
      const valid = weights.length > 0 && weights.every((value) => Number.isFinite(value) && value >= 0) && largest > 0;
      const total = valid ? weights.reduce((sum, value) => sum + value / largest, 0) : 0;
      previews.forEach((preview) => {
        const index = inputs.findIndex((input) => input.name === `${preview.dataset.weightPreview}_weight`);
        preview.textContent = valid && index >= 0 ? formatRawNumber(weights[index] / largest / total) : "—";
      });
      const totalOutput = form.querySelector("[data-weight-total]");
      if (totalOutput) {
        const rawTotal = largest * total;
        totalOutput.textContent = valid ? (Number.isFinite(rawTotal) ? formatRawNumber(rawTotal) : "Доли рассчитаны") : "—";
      }
      if (!vInput || !output) return;
      const v = vInput.value.trim() ? Number(vInput.value.replace(",", ".")) : NaN;
      if (!Number.isFinite(v) || v < 0 || v > 1) output.textContent = "Введите значение от 0 до 1.";
      else if (v === 0) output.textContent = "Учитывается только оценка самого большого взвешенного отставания R.";
      else if (v === 1) output.textContent = "Учитывается только суммарное взвешенное отставание S.";
      else if (Math.abs(v - 0.5) < 1e-10) output.textContent = "Общее отставание S и самое большое отставание R учитываются одинаково.";
      else if (v > 0.5) output.textContent = "Больше веса получает общее отставание по критериям S; самое большое отставание R также учитывается.";
      else output.textContent = "Больше веса получает самое большое отставание R; общее отставание S также учитывается.";
    };
    form.addEventListener("input", update);
    update();
  });
}

function previews() {
  const source = document.getElementById("premise-preview-data");
  const preview = document.getElementById("premise-preview");
  if (!source || !preview) return;
  let premises;
  try { premises = new Map(JSON.parse(source.textContent).map((item) => [String(item.id), item])); }
  catch { return; }
  const number = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
  const links = document.querySelectorAll("[data-preview-id]");
  links.forEach((link) => {
    link.addEventListener("click", (event) => {
      if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      const item = premises.get(link.dataset.previewId);
      if (!item) return;
      event.preventDefault();
      const values = { ...item, location: [item.city, item.district].filter(Boolean).join(" · ") };
      ["area", "rent", "renovation", "footfall", "population", "competitors", "accessibility"].forEach((key) => {
        values[key] = number.format(Number(item[key]));
      });
      preview.querySelectorAll("[data-preview-value]").forEach((element) => { element.textContent = values[element.dataset.previewValue]; });
      preview.querySelectorAll("[data-preview-link]").forEach((element) => { element.href = item[element.dataset.previewLink]; });
      document.querySelectorAll("[data-preview-row]").forEach((row) => {
        row.setAttribute("aria-selected", String(row.dataset.previewRow === String(item.id)));
      });
      links.forEach((candidate) => {
        if (candidate === link) candidate.setAttribute("aria-current", "true");
        else candidate.removeAttribute("aria-current");
      });
      if (link.href) history.replaceState(null, "", link.href);
      motion(preview.querySelector(".preview-body") || preview, { opacity: [0.55, 1], y: [4, 0] }, { duration: 0.2 });
      if (window.matchMedia("(max-width: 1000px)").matches) {
        preview.scrollIntoView({ block: "start", behavior: reduceMotion.matches ? "auto" : "smooth" });
      }
    });
  });
}

function revealAnchor(hash, { scroll = true, focus = false } = {}) {
  if (!hash || hash === "#") return false;
  let id;
  try { id = decodeURIComponent(hash.slice(1)); } catch { return false; }
  const target = document.getElementById(id);
  if (!target) return false;
  const parents = [];
  let details = target.closest("details");
  while (details) {
    parents.push(details);
    details = details.parentElement?.closest("details");
  }
  if (!parents.length) return false;
  parents.reverse().forEach((item) => {
    const entry = accordions.get(item);
    if (entry) {
      entry.controls?.stop();
      activeAnimations.delete(entry.controls);
      accordions.delete(item);
      item.style.removeProperty("height");
    }
    item.open = true;
  });
  requestAnimationFrame(() => {
    if (focus) {
      const destination = target.matches("details") ? target.querySelector(":scope > summary") : target;
      if (destination) {
        const temporaryTabindex = !destination.hasAttribute("tabindex") && !destination.matches("a[href], button, input, select, textarea, summary");
        if (temporaryTabindex) {
          destination.setAttribute("tabindex", "-1");
          destination.addEventListener("blur", () => destination.removeAttribute("tabindex"), { once: true });
        }
        destination.focus({ preventScroll: true });
      }
    }
    if (scroll) target.scrollIntoView({ block: "start", behavior: reduceMotion.matches ? "auto" : "smooth" });
  });
  return true;
}

function anchors() {
  document.addEventListener("click", (event) => {
    if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const link = event.target.closest("a[href]");
    if (!link || link.hasAttribute("download") || (link.target && link.target !== "_self")) return;
    const url = new URL(link.href, location.href);
    if (url.origin !== location.origin || url.pathname !== location.pathname || url.search !== location.search) return;
    if (!revealAnchor(url.hash, { focus: true })) return;
    event.preventDefault();
    if (location.hash !== url.hash) history.pushState(null, "", url.hash);
  });
  window.addEventListener("hashchange", () => revealAnchor(location.hash));
  revealAnchor(location.hash, { scroll: true });
}

function initialize() {
  document.documentElement.dataset.uiReady = "initializing";
  scoreBars();
  disclosures();
  submissions();
  weightPreview();
  previews();
  anchors();
  entrances();
  document.addEventListener("focusin", (event) => {
    const element = event.target;
    if (element.matches(".main-nav a:focus-visible, .guide-nav a:focus-visible")) {
      motion(element, { y: [1, 0] }, { duration: 0.14 });
    }
  });
  document.documentElement.dataset.uiReady = "true";
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", initialize, { once: true });
else initialize();
reduceMotion.addEventListener("change", () => { if (reduceMotion.matches) finishAnimations(); });
window.addEventListener("pagehide", finishAnimations);
window.addEventListener("pageshow", () => { resetForms(); finishAnimations(); });
