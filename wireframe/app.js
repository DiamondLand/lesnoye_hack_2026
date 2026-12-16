const screens = [...document.querySelectorAll(".screen[data-screen]")];
const navItems = [...document.querySelectorAll(".nav-item[data-screen-target]")];
const pageTitle = document.getElementById("page-title");
const pageSubtitle = document.getElementById("page-subtitle");
const searchInput = document.getElementById("global-search");
const mapCanvas = document.getElementById("map-canvas");

/* Регионы, которые «посещены» — раскраска как в макете */
const hotRegions = [
  "RU-KR", "RU-MOW", "RU-MOS", "RU-TVE", "RU-YAR", "RU-VLA", "RU-IVA",
  "RU-NIZ", "RU-TA", "RU-SAM", "RU-VGG", "RU-ROS", "RU-KDA", "UA-43",
  "UA-40", "RU-KGD", "RU-ZAB",
];

const midRegions = [
  "RU-LEN", "RU-PSK", "RU-NGR", "RU-SMO", "RU-KLU", "RU-TUL", "RU-RYA",
  "RU-ORL", "RU-KRS", "RU-BEL", "RU-LIP", "RU-VOR", "RU-TAM", "RU-PNZ",
  "RU-ULY", "RU-CU", "RU-ME", "RU-MO", "RU-UD", "RU-PER", "RU-ORE",
  "RU-SAR", "RU-SVE", "RU-CHE", "RU-TYU", "RU-OMS", "RU-NVS", "RU-AL",
  "RU-ALT", "RU-TY", "RU-KK", "RU-IRK", "RU-BU", "RU-KHA", "RU-PRI",
  "RU-SAK", "RU-STA", "RU-KC", "RU-AD", "RU-AST", "RU-KL", "RU-KOS",
];

let mapScale = 1;

function colorizeMap() {
  hotRegions.forEach((code) => {
    const region = document.getElementById(`region-${code}`);
    if (region) region.classList.add("region--hot");
  });
  midRegions.forEach((code) => {
    const region = document.getElementById(`region-${code}`);
    if (region) region.classList.add("region--mid");
  });
}

async function loadMap() {
  if (!mapCanvas) return;
  try {
    const response = await fetch("assets/russia-map.svg");
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    mapCanvas.innerHTML = await response.text();
    colorizeMap();
  } catch (error) {
    mapCanvas.innerHTML =
      '<p style="color:#9db4ad;font-size:14px">Не удалось загрузить карту</p>';
    console.warn("Не удалось загрузить карту:", error);
  }
}

/* ---------- Экраны ---------- */

function closeOverlays() {
  document.querySelectorAll(".overlay").forEach((overlay) => {
    overlay.hidden = true;
  });
  document.body.style.overflow = "";
  if (location.hash === "#profile" || location.hash === "#settings") {
    const screen = document.body.dataset.screen || "screen-map";
    setHash(screen.replace("screen-", ""));
  }
}

function openOverlay(id) {
  const overlay = document.getElementById(id);
  if (!overlay) return;
  closeOverlays();
  overlay.hidden = false;
  document.body.style.overflow = "hidden";
  setHash(id.replace("-overlay", ""));
}

function setHash(value) {
  if (location.hash === `#${value}`) return;
  history.replaceState(null, "", `#${value}`);
}

function showScreen(id) {
  const current = document.getElementById(id);
  if (!current) return;

  screens.forEach((screen) => {
    screen.hidden = screen.id !== id;
  });

  navItems.forEach((item) => {
    item.classList.toggle("active", item.dataset.screenTarget === id);
  });

  document.body.dataset.screen = id;
  pageTitle.textContent = current.dataset.title || pageTitle.textContent;
  pageSubtitle.textContent = current.dataset.subtitle || pageSubtitle.textContent;

  if (searchInput) {
    searchInput.placeholder =
      current.dataset.searchPlaceholder || "Поиск городов, регионов и мест";
    searchInput.value = "";
  }

  closeOverlays();
  setHash(id.replace("screen-", ""));
  window.scrollTo({ top: 0, behavior: "instant" });
}

/* ---------- Достижения: фильтры ---------- */

function applyAchievementFilter(filterIndex) {
  const cards = [...document.querySelectorAll(".achievement-card")];
  cards.forEach((card) => {
    let visible = true;
    if (filterIndex === 1) visible = card.classList.contains("is-unlocked");
    if (filterIndex === 2) visible = card.classList.contains("is-progress");
    if (filterIndex === 3) visible = card.classList.contains("is-locked");
    card.classList.toggle("is-hidden", !visible);
  });

  document.querySelectorAll(".achievement-group").forEach((group) => {
    const visibleCards = group.querySelectorAll(".achievement-card:not(.is-hidden)");
    group.hidden = visibleCards.length === 0;
  });
}

/* ---------- Обработчики ---------- */

document.addEventListener("click", (event) => {
  const target = event.target;
  if (!(target instanceof Element)) return;

  const screenButton = target.closest("[data-screen-target]");
  if (screenButton) {
    showScreen(screenButton.dataset.screenTarget);
    return;
  }

  if (target.closest("#open-profile")) {
    openOverlay("profile-overlay");
    return;
  }

  if (target.closest("[data-open-settings]")) {
    openOverlay("settings-overlay");
    return;
  }

  if (target.closest("[data-open-profile]")) {
    openOverlay("profile-overlay");
    return;
  }

  if (target.closest("[data-close-overlay]")) {
    closeOverlays();
    return;
  }

  if (target.classList.contains("overlay")) {
    closeOverlays();
    return;
  }

  const mapTab = target.closest(".map-tabs .pill-tab");
  if (mapTab) {
    document.querySelectorAll(".map-tabs .pill-tab").forEach((tab) => {
      tab.classList.toggle("active", tab === mapTab);
    });
    return;
  }

  const filterPill = target.closest(".filter-pill");
  if (filterPill) {
    const pills = [...document.querySelectorAll(".filter-pill")];
    pills.forEach((pill) => pill.classList.toggle("active", pill === filterPill));
    applyAchievementFilter(pills.indexOf(filterPill));
    return;
  }

  const themeOption = target.closest(".theme-option");
  if (themeOption) {
    themeOption
      .closest(".theme-switch")
      .querySelectorAll(".theme-option")
      .forEach((option) => option.classList.toggle("active", option === themeOption));
    return;
  }

  const zoomButton = target.closest(".map-controls button");
  if (zoomButton) {
    const label = zoomButton.getAttribute("aria-label") || "";
    if (label.includes("Приблизить")) mapScale = Math.min(mapScale + 0.15, 1.6);
    else if (label.includes("Отдалить")) mapScale = Math.max(mapScale - 0.15, 0.85);
    else mapScale = 1;
    if (mapCanvas) mapCanvas.style.transform = `scale(${mapScale})`;
  }
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeOverlays();
});

document.querySelectorAll("form").forEach((form) => {
  form.addEventListener("submit", (event) => event.preventDefault());
});

function handleHash() {
  const hash = location.hash.replace("#", "");
  if (hash === "profile") {
    showScreen("screen-map");
    openOverlay("profile-overlay");
    return;
  }
  if (hash === "settings") {
    showScreen("screen-map");
    openOverlay("settings-overlay");
    return;
  }
  showScreen(document.getElementById(`screen-${hash}`) ? `screen-${hash}` : "screen-map");
}

window.addEventListener("hashchange", handleHash);
handleHash();
loadMap();
