document.addEventListener('alpine:init', () => {
  Alpine.data('searchResults', ({ initialView = 'list' } = {}) => ({
    view: initialView,
    showFilters: false,
    controlsHidden: false,
    lastScrollTop: 0,
    accumulatedDelta: 0,
    lastDirection: 0,
    cooldownUntil: 0,

    emitState(showTopNav) {
      window.dispatchEvent(new CustomEvent('alvin:search-state', {
        detail: {
          controlsHidden: this.controlsHidden,
          showTopNav,
        },
      }));
    },

    onListScroll(el) {
      const now = performance.now();
      const currentTop = Math.max(el.scrollTop, 0);
      const rawDelta = currentTop - this.lastScrollTop;
      this.lastScrollTop = currentTop;

      const atBottom = el.scrollTop + el.clientHeight >= el.scrollHeight - 16;

      if (currentTop <= 16) {
        this.accumulatedDelta = 0;
        this.lastDirection = 0;
        if (this.controlsHidden) {
          this.controlsHidden = false;
          this.cooldownUntil = now + 280;
        }
        this.emitState(true);
        return;
      }

      if (atBottom) {
        this.accumulatedDelta = 0;
        this.lastDirection = 1;
        if (this.controlsHidden) {
          this.controlsHidden = false;
          this.cooldownUntil = now + 300;
        }
        this.emitState(true);
        return;
      }

      if (now < this.cooldownUntil || Math.abs(rawDelta) < 2) return;

      const dir = rawDelta > 0 ? 1 : -1;
      if (dir !== this.lastDirection) {
        this.accumulatedDelta = rawDelta;
        this.lastDirection = dir;
      } else {
        this.accumulatedDelta += rawDelta;
      }

      const threshold = 36;
      if (this.accumulatedDelta >= threshold) {
        this.accumulatedDelta = 0;
        this.cooldownUntil = now + 280;
        this.controlsHidden = true;
        this.emitState(false);
      } else if (this.accumulatedDelta <= -threshold) {
        this.accumulatedDelta = 0;
        this.cooldownUntil = now + 280;
        this.controlsHidden = false;
        this.emitState(true);
      }
    },
  }));
});