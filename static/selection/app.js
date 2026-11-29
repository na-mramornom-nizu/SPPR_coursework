document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-flow]").forEach((track) => {
    const value = Number(track.dataset.flow.replace(",", "."));
    if (!Number.isFinite(value)) return;
    const bar = track.querySelector(".flow-bar");
    bar.style.width = `${Math.min(Math.abs(value), 1) * 50}%`;
    if (value < 0) bar.classList.add("negative");
  });
  const previewSource = document.getElementById("premise-preview-data");
  const preview = document.getElementById("premise-preview");
  if (!previewSource || !preview) return;

  const premises = new Map(JSON.parse(previewSource.textContent).map((item) => [String(item.id), item]));
  const number = new Intl.NumberFormat("ru-RU", {maximumFractionDigits: 2});
  const previewLinks = document.querySelectorAll("[data-preview-id]");

  previewLinks.forEach((link) => {
    link.addEventListener("click", (event) => {
      if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      const item = premises.get(link.dataset.previewId);
      if (!item) return;
      event.preventDefault();

      const values = {
        ...item,
        location: [item.city, item.district].filter(Boolean).join(" · "),
      };
      ["area", "rent", "renovation", "footfall", "population", "competitors", "accessibility"].forEach((key) => {
        values[key] = number.format(Number(item[key]));
      });
      preview.querySelectorAll("[data-preview-value]").forEach((element) => {
        element.textContent = values[element.dataset.previewValue];
      });
      preview.querySelectorAll("[data-preview-link]").forEach((element) => {
        element.href = item[element.dataset.previewLink];
      });
      document.querySelectorAll("[data-preview-row]").forEach((row) => {
        row.setAttribute("aria-selected", String(row.dataset.previewRow === String(item.id)));
      });
      previewLinks.forEach((candidate) => {
        if (candidate === link) candidate.setAttribute("aria-current", "true");
        else candidate.removeAttribute("aria-current");
      });
      history.replaceState(null, "", link.href);
      if (window.matchMedia("(max-width: 1000px)").matches) {
        preview.scrollIntoView({block: "start", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth"});
      }
    });
  });
});
