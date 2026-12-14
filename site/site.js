(function () {
  "use strict";

  const header = document.getElementById("site-header");
  const nav = document.getElementById("site-nav");
  const navToggle = document.getElementById("nav-toggle");
  const tabs = Array.from(document.querySelectorAll(".tour-tab"));
  const image = document.getElementById("tour-image");
  const imageButton = document.getElementById("tour-image-button");
  const kicker = document.getElementById("tour-kicker");
  const title = document.getElementById("tour-title");
  const description = document.getElementById("tour-description");
  const count = document.getElementById("tour-count");
  const prev = document.getElementById("tour-prev");
  const next = document.getElementById("tour-next");
  const lightbox = document.getElementById("lightbox");
  const lightboxImage = document.getElementById("lightbox-image");
  const lightboxClose = document.getElementById("lightbox-close");
  const year = document.getElementById("year");

  let activeIndex = 0;
  const total = tabs.length;

  function syncHeader() {
    if (!header) return;
    header.classList.toggle("is-scrolled", window.scrollY > 14);
  }

  function closeNav() {
    if (!nav || !navToggle) return;
    nav.classList.remove("is-open");
    navToggle.setAttribute("aria-expanded", "false");
    navToggle.setAttribute("aria-label", "Open navigation");
    const use = navToggle.querySelector("use");
    if (use) use.setAttribute("href", "#i-menu");
  }

  if (navToggle && nav) {
    navToggle.addEventListener("click", () => {
      const open = !nav.classList.contains("is-open");
      nav.classList.toggle("is-open", open);
      navToggle.setAttribute("aria-expanded", String(open));
      navToggle.setAttribute("aria-label", open ? "Close navigation" : "Open navigation");
      const use = navToggle.querySelector("use");
      if (use) use.setAttribute("href", open ? "#i-close" : "#i-menu");
    });
    nav.querySelectorAll("a").forEach((link) => link.addEventListener("click", closeNav));
    document.addEventListener("click", (event) => {
      if (!nav.classList.contains("is-open")) return;
      if (nav.contains(event.target) || navToggle.contains(event.target)) return;
      closeNav();
    });
  }

  function show(index, { focus = false } = {}) {
    if (!total) return;
    activeIndex = (index + total) % total;
    const tab = tabs[activeIndex];
    if (!tab) return;
    tabs.forEach((item, itemIndex) => {
      const active = itemIndex === activeIndex;
      item.classList.toggle("is-active", active);
      item.setAttribute("aria-selected", String(active));
      item.tabIndex = active ? 0 : -1;
    });
    const shot = tab.dataset.shot || "overview";
    const src = `assets/screenshots/${shot}.jpg`;
    image.src = src;
    image.alt = `${tab.dataset.title || "LeadForge"} — product screenshot`;
    kicker.textContent = tab.dataset.kicker || "Product tour";
    title.textContent = tab.dataset.title || "";
    description.textContent = tab.dataset.description || "";
    count.textContent = `${String(activeIndex + 1).padStart(2, "0")} / ${String(total).padStart(2, "0")}`;
    if (focus) tab.focus({ preventScroll: true });
    tab.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "nearest" });
  }

  tabs.forEach((tab, index) => {
    tab.tabIndex = index === 0 ? 0 : -1;
    tab.addEventListener("click", () => show(index));
    tab.addEventListener("keydown", (event) => {
      if (event.key === "ArrowDown" || event.key === "ArrowRight") {
        event.preventDefault();
        show(activeIndex + 1, { focus: true });
      } else if (event.key === "ArrowUp" || event.key === "ArrowLeft") {
        event.preventDefault();
        show(activeIndex - 1, { focus: true });
      } else if (event.key === "Home") {
        event.preventDefault();
        show(0, { focus: true });
      } else if (event.key === "End") {
        event.preventDefault();
        show(total - 1, { focus: true });
      }
    });
  });

  if (prev) prev.addEventListener("click", () => show(activeIndex - 1));
  if (next) next.addEventListener("click", () => show(activeIndex + 1));

  function openLightbox() {
    if (!lightbox || !lightboxImage || !image) return;
    lightboxImage.src = image.src;
    lightboxImage.alt = image.alt;
    lightbox.hidden = false;
    document.body.style.overflow = "hidden";
    lightboxClose?.focus({ preventScroll: true });
  }

  function closeLightbox() {
    if (!lightbox) return;
    lightbox.hidden = true;
    document.body.style.overflow = "";
    imageButton?.focus({ preventScroll: true });
  }

  imageButton?.addEventListener("click", openLightbox);
  lightboxClose?.addEventListener("click", closeLightbox);
  lightbox?.addEventListener("click", (event) => {
    if (event.target === lightbox) closeLightbox();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && lightbox && !lightbox.hidden) closeLightbox();
    if (lightbox && !lightbox.hidden) return;
    if (event.target && /INPUT|TEXTAREA|SELECT/.test(event.target.tagName)) return;
    if (event.key === "ArrowRight" && document.activeElement?.classList?.contains("tour-tab")) {
      event.preventDefault();
      show(activeIndex + 1, { focus: true });
    }
    if (event.key === "ArrowLeft" && document.activeElement?.classList?.contains("tour-tab")) {
      event.preventDefault();
      show(activeIndex - 1, { focus: true });
    }
  });

  if (year) year.textContent = String(new Date().getFullYear());
  window.addEventListener("scroll", syncHeader, { passive: true });
  syncHeader();
})();
