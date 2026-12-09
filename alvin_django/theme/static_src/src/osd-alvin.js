import OpenSeadragon from "openseadragon";

/* ==============================
Entry
============================== */

document.addEventListener("DOMContentLoaded", init);

async function init() {
  patchIIIFTileSourceBaseUrl();

  const container = document.getElementById("osd-viewer");
  if (!container) return;

  const manifestUrl = container.dataset.manifestUrl;
  if (!manifestUrl) {
    console.error("Missing data-manifest-url attribute.");
    return;
  }

  try {
    const manifest = await loadManifest(manifestUrl);
    const canvases = extractCanvases(manifest);

    if (!canvases.length) return;

    const viewer = createViewer(canvases.map((c) => c.tileSource));
    setupThumbnails(viewer, canvases);

    window.dispatchEvent(
      new CustomEvent("osd-loaded", { detail: { totalPages: canvases.length } })
    );

    viewer.addHandler("page", (event) => {
      window.dispatchEvent(
        new CustomEvent("osd-page-changed", { detail: { page: event.page } })
      );
    });

    viewer.addHandler("open", () => {
      if (viewer.viewport) viewer.viewport.goHome(true);
    });

    const osdWrapper = document.getElementById("osd-wrapper");
    if (osdWrapper) {
      const resizeObserver = new ResizeObserver(() => {
        window.dispatchEvent(new Event("resize"));
      });
      resizeObserver.observe(osdWrapper);
    }
  } catch (error) {
    console.error("Viewer initialization failed:", error);
  }
}

/* ==============================
Data Loading and IIIF
============================== */

async function loadManifest(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return await response.json();
}

function patchIIIFTileSourceBaseUrl() {
  if (!OpenSeadragon?.IIIFTileSource) return;
  const proto = OpenSeadragon.IIIFTileSource.prototype;
  if (proto.__isPatched) return;
  const originalConfigure = proto.configure;
  proto.configure = function (data, url) {
    if (data && url) {
      const publicBaseUrl = url.replace(/\/info\.json$/, "");
      data["@id"] = publicBaseUrl;
      data["id"] = publicBaseUrl;
    }
    return originalConfigure.call(this, data, url);
  };
  proto.__isPatched = true;
}

function extractLabel(labelObj) {
  if (!labelObj) return "";
  if (typeof labelObj === "string") return labelObj.trim();
  if (Array.isArray(labelObj)) return labelObj.filter(Boolean).join(", ").trim();
  if (typeof labelObj === "object") {
    const preferred =
      labelObj.sv || labelObj.en || labelObj.none || Object.values(labelObj)[0];
    if (Array.isArray(preferred)) return preferred.filter(Boolean).join(", ").trim();
    if (typeof preferred === "string") return preferred.trim();
  }
  return "";
}

function extractCanvases(manifest) {
  if (Array.isArray(manifest.items)) {
    return manifest.items.map(extractV3Canvas).filter(Boolean);
  }
  if (manifest.sequences?.[0]?.canvases) {
    return manifest.sequences[0].canvases.map(extractV2Canvas).filter(Boolean);
  }
  return [];
}

function extractV3Canvas(item) {
  try {
    const service = item.items?.[0]?.items?.[0]?.body?.service;
    const target = Array.isArray(service) ? service[0] : service;
    const id = target?.["@id"] || target?.id;
    if (!id) return null;

    return {
      tileSource: `${id.replace(/\/$/, "")}/info.json`,
      label: extractLabel(item.label),
    };
  } catch {
    return null;
  }
}

function extractV2Canvas(canvas) {
  try {
    const service = canvas.images?.[0]?.resource?.service;
    const target = Array.isArray(service) ? service[0] : service;
    const id = target?.["@id"] || target?.id;
    if (!id) return null;

    return {
      tileSource: `${id.replace(/\/$/, "")}/info.json`,
      label: extractLabel(canvas.label),
    };
  } catch {
    return null;
  }
}

/* ==============================
Viewer Setup and Thumbnails
============================== */

function createViewer(tileSources) {
  const viewer = OpenSeadragon({
    id: "osd-viewer",
    prefixUrl: "/static/openseadragon/images/",
    tileSources,
    sequenceMode: true,
    showNavigationControl: false,
    showSequenceControl: false,
    crossOriginPolicy: "Anonymous",
  });

  window.osdViewer = viewer;
  return viewer;
}

const THUMB_PAGE_SIZE = 100;

function setupThumbnails(viewer, canvases) {
  const thumbList = document.getElementById("thumb-list");
  const paginationContainer = document.getElementById("thumb-pagination-top");
  const sidebar = document.getElementById("thumb-sidebar");

  if (!thumbList) return;

  const totalPages = Math.ceil(canvases.length / THUMB_PAGE_SIZE);
  let cardElements = new Array(canvases.length);
  let currentIndex = 0;
  let currentThumbPage = 0;
  let isRendered = false;

  function applyCardState(card, isActive) {
    if (!card) return;
    const badge = card.querySelector("[data-thumb-badge]");

    if (isActive) {
      card.dataset.active = "true";
      card.setAttribute("aria-current", "true");
      card.classList.add("ring-2", "ring-alvin-orange");
      card.classList.remove("hover:ring-2", "hover:ring-gray-400", "dark:hover:ring-gray-500");
      if (badge) {
        badge.classList.remove("bg-black/70");
        badge.classList.add("bg-alvin-orange");
      }
    } else {
      delete card.dataset.active;
      card.removeAttribute("aria-current");
      card.classList.remove("ring-2", "ring-alvin-orange");
      card.classList.add("hover:ring-2", "hover:ring-gray-400", "dark:hover:ring-gray-500");
      if (badge) {
        badge.classList.remove("bg-alvin-orange");
        badge.classList.add("bg-black/70");
      }
    }
  }

  function createThumbnailCard(canvas, index) {
    const pageNumber = index + 1;
    const isActive = index === currentIndex;
    const titleText = canvas.label ? `${pageNumber} – ${canvas.label}` : `Sida ${pageNumber}`;

    const button = document.createElement("button");
    button.type = "button";
    button.title = titleText;
    button.setAttribute("aria-label", titleText);
    button.className =
      "thumb-item group relative aspect-square w-full overflow-hidden rounded-md bg-gray-200 dark:bg-gray-800 transition-all cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-alvin-orange";

    const badge = document.createElement("span");
    badge.dataset.thumbBadge = "true";
    badge.textContent = pageNumber;
    badge.className =
      "absolute bottom-1.5 right-1.5 z-10 rounded px-1.5 py-0.5 text-[11px] font-medium tabular-nums text-white shadow-xs pointer-events-none transition-colors";

    const img = document.createElement("img");
    img.src = canvas.tileSource.replace(/\/info\.json$/, "/full/160,/0/default.jpg");
    img.alt = titleText;
    img.loading = "lazy";
    img.decoding = "async";
    img.className =
      "h-full w-full object-cover transition-transform duration-200";

    img.onerror = () => {
      img.remove();
      button.classList.add(
        "flex",
        "items-center",
        "justify-center",
        "text-xs",
        "font-medium",
        "text-gray-500",
        "dark:text-gray-400"
      );
      const fallback = document.createElement("span");
      fallback.textContent = `#${pageNumber}`;
      button.prepend(fallback);
    };

    button.append(img, badge);
    applyCardState(button, isActive);
    button.addEventListener("click", () => viewer.goToPage(index));

    return button;
  }

  function renderThumbPage(pageIndex, { resetScroll = false } = {}) {
    isRendered = true;
    currentThumbPage = pageIndex;
    cardElements = new Array(canvases.length);
    thumbList.innerHTML = "";

    const fragment = document.createDocumentFragment();
    const startIndex = pageIndex * THUMB_PAGE_SIZE;
    const endIndex = Math.min(startIndex + THUMB_PAGE_SIZE, canvases.length);

    for (let i = startIndex; i < endIndex; i++) {
      const card = createThumbnailCard(canvases[i], i);
      cardElements[i] = card;
      fragment.appendChild(card);
    }

    thumbList.appendChild(fragment);
    if (resetScroll && sidebar) sidebar.scrollTop = 0;

    // Pagination controls
    if (paginationContainer) {
      paginationContainer.innerHTML = "";

      if (totalPages > 1) {
        const navBtnClass =
          "p-1.5 rounded-full text-gray-500 hover:bg-black/5 dark:hover:bg-white/10 hover:text-orange-500 active:bg-black/5 dark:active:bg-white/10 active:text-orange-500 active:scale-[0.98] transition-all disabled:opacity-30 disabled:cursor-not-allowed";

        const prevBtn = document.createElement("button");
        prevBtn.type = "button";
        prevBtn.className = navBtnClass;
        prevBtn.setAttribute("aria-label", "Föregående tumnagelsida");
        prevBtn.innerHTML = `<svg class="w-4 h-4 md:w-5 md:h-5" viewBox="0 0 24 24" stroke-width="2" fill="none" color="currentColor"><path d="M21 12L3 12M3 12L11.5 3.5M3 12L11.5 20.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"></path></svg>`;
        prevBtn.disabled = pageIndex === 0;
        prevBtn.onclick = () => renderThumbPage(pageIndex - 1, { resetScroll: true });

        const pageInfo = document.createElement("span");
        pageInfo.className =
          "text-xs md:text-sm font-semibold px-2 tabular-nums text-gray-600 dark:text-gray-300 select-none";
        pageInfo.textContent = `${pageIndex + 1} / ${totalPages}`;

        const nextBtn = document.createElement("button");
        nextBtn.type = "button";
        nextBtn.className = navBtnClass;
        nextBtn.setAttribute("aria-label", "Nästa tumnagelsida");
        nextBtn.innerHTML = `<svg class="w-4 h-4 md:w-5 md:h-5" viewBox="0 0 24 24" stroke-width="2" fill="none" xmlns="http://www.w3.org/2000/svg" color="currentColor"><path d="M3 12L21 12M21 12L12.5 3.5M21 12L12.5 20.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"></path></svg>`;
        nextBtn.disabled = pageIndex === totalPages - 1;
        nextBtn.onclick = () => renderThumbPage(pageIndex + 1, { resetScroll: true });

        paginationContainer.append(prevBtn, pageInfo, nextBtn);
      }
    }
  }

  function scrollActiveIntoView(smooth = true) {
    if (!sidebar) return;
    const activeCard =
      cardElements[currentIndex] || thumbList.querySelector('[data-active="true"]');
    if (!activeCard) return;

    const headerHeight = sidebar.firstElementChild?.offsetHeight || 0;
    const cardTop = activeCard.offsetTop;
    const cardBottom = cardTop + activeCard.offsetHeight;
    const visibleTop = sidebar.scrollTop + headerHeight;
    const visibleBottom = sidebar.scrollTop + sidebar.clientHeight;

    let targetTop = null;
    if (cardTop < visibleTop) {
      targetTop = Math.max(0, cardTop - headerHeight - 12);
    } else if (cardBottom > visibleBottom) {
      targetTop = cardBottom - sidebar.clientHeight + 12;
    }

    if (targetTop !== null) {
      sidebar.scrollTo({
        top: targetTop,
        behavior: smooth ? "smooth" : "auto",
      });
    }
  }

  function handleSidebarOpened() {
    const expectedThumbPage = Math.floor(currentIndex / THUMB_PAGE_SIZE);
    if (
      !isRendered ||
      currentThumbPage !== expectedThumbPage ||
      !cardElements[currentIndex]?.isConnected
    ) {
      renderThumbPage(expectedThumbPage);
    }
    requestAnimationFrame(() => scrollActiveIntoView(false));
  }

  window.addEventListener("osd-sidebar-opened", handleSidebarOpened);

  // Om användaren hann öppna panelen innan manifestet laddats klart
  if (sidebar && !sidebar.classList.contains("translate-x-full")) {
    handleSidebarOpened();
  }

  viewer.addHandler("page", (event) => {
    const prevIndex = currentIndex;
    currentIndex = event.page;

    if (!isRendered) return;

    const expectedThumbPage = Math.floor(currentIndex / THUMB_PAGE_SIZE);
    if (
      expectedThumbPage !== currentThumbPage ||
      !cardElements[currentIndex]?.isConnected
    ) {
      renderThumbPage(expectedThumbPage);
    } else {
      applyCardState(cardElements[prevIndex], false);
      applyCardState(cardElements[currentIndex], true);
    }

    if (sidebar && !sidebar.classList.contains("translate-x-full")) {
      scrollActiveIntoView(true);
    }
  });
}
