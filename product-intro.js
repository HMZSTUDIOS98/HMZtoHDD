(() => {
  'use strict';

  const root = document.documentElement;
  const name = root.dataset.studio || 'HMZtoHDD';
  const clearPending = () => root.classList.remove('intro-pending');

  if (!['PyVoyager', 'HMZtoHDD'].includes(name)) {
    clearPending();
    return;
  }

  if (
    !window.HTMLDialogElement ||
    !HTMLDialogElement.prototype.showModal ||
    window.matchMedia('(prefers-reduced-motion: reduce)').matches
  ) {
    clearPending();
    return;
  }

  const nav = performance.getEntriesByType('navigation')[0];
  const tabMark = 'hmz-intro:' + name;
  // window.name belongs to the tab and survives same-site navigation.
  if (nav?.type === 'back_forward') {
    clearPending();
    return;
  }
  if (nav?.type !== 'reload' && window.name === tabMark) {
    clearPending();
    return;
  }

  window.name = tabMark;

  const diskSvg = `<svg class="pi-art" viewBox="0 0 360 210" aria-hidden="true">
    <g fill="none" stroke="currentColor">
      <circle class="pi-orbit" cx="180" cy="106" r="90" stroke-dasharray="3 8" stroke-opacity="0.72"/>
      <circle cx="180" cy="106" r="74" stroke="#3b82f6" stroke-opacity="0.35"/>
      <path class="pi-sector-arc" d="M116 62 A80 80 0 0 1 244 62" stroke="#10b981" stroke-width="2.5" stroke-linecap="round"/>
    </g>
    <g class="pi-disk" stroke="currentColor" stroke-width="2" fill="#0a161b">
      <path d="M112 74v66c0 28 136 28 136 0V74Z"/>
      <ellipse cx="180" cy="74" rx="68" ry="23" fill="#0d1c22"/>
      <ellipse cx="180" cy="74" rx="14" ry="5.5" fill="none" stroke="#3b82f6"/>
      <path d="M112 98c0 28 136 28 136 0M112 119c0 28 136 28 136 0" fill="none" stroke-opacity="0.82"/>
    </g>
    <circle class="pi-beacon" cx="229" cy="74" r="3.5" fill="#00f5a0"/>
    <path class="pi-scan" d="M104 58h152" stroke="#00f5a0" stroke-width="3" stroke-linecap="round"/>
  </svg>`;

  const base = new URL('.', document.currentScript.src);
  const sound = new Audio(new URL('assets/product-intro.mp3', base).href);
  sound.volume = 0.55;
  sound.preload = 'auto';

  const dialog = document.createElement('dialog');
  dialog.className = 'product-intro pi-storage';
  dialog.setAttribute('aria-label', name + ' açılışı');
  dialog.innerHTML = `<img class="pi-spawn" src="/HMZtoHDD/assets/forsaken-spawn.webp?v=hd" alt="" aria-hidden="true">
    <div class="pi-stage">
      <div class="pi-brand-chip">
        <img src="/HMZtoHDD/assets/hmztohdd-logo.webp" alt="" width="28" height="28">
        <span>HMZSTUDIOS · DISK ENGINE</span>
      </div>
      <div class="pi-visual">${diskSvg}</div>
      <div class="pi-kicker">DOĞRUDAN KURULUM &amp; ISO</div>
      <h2>${name}</h2>
      <p class="pi-subtitle">Doğrudan Disk &amp; ISO Kontrolü · USB'yi Rahat Bırak</p>
      <div class="pi-telemetry">&gt; APPLY · REPAIR · BUILD · TWEAK · STORAGE</div>
      <div class="pi-progress" aria-hidden="true"><i></i></div>
      <button type="button" class="pi-skip">Açılışı geç →</button>
    </div>`;

  document.body.append(dialog);

  let played = false;
  let pending = false;
  let closed = false;
  const gestures = ['click', 'pointerup', 'touchend', 'keyup'];

  function detachGestures() {
    gestures.forEach((type) => document.removeEventListener(type, onGesture, true));
  }

  function playSound() {
    if (closed || !dialog.open || played || pending) return;
    pending = true;
    sound
      .play()
      .then(() => {
        if (closed) {
          sound.pause();
          return;
        }
        played = true;
        detachGestures();
      })
      .catch(() => {})
      .finally(() => {
        pending = false;
      });
  }

  function onGesture(event) {
    if (!event.isTrusted || event.repeat) return;
    playSound();
  }

  function finishReveal() {
    clearPending();
    root.classList.add('intro-revealed');
  }

  dialog.showModal();
  gestures.forEach((type) => document.addEventListener(type, onGesture, true));
  playSound();

  const timer = window.setTimeout(() => {
    if (dialog.open) dialog.close();
  }, 4000);

  dialog.querySelector('.pi-skip').addEventListener('click', () => {
    if (dialog.open) dialog.close();
  });

  dialog.addEventListener(
    'close',
    () => {
      window.clearTimeout(timer);
      closed = true;
      detachGestures();
      sound.pause();
      sound.currentTime = 0;
      dialog.remove();
      finishReveal();
    },
    { once: true }
  );

  window.addEventListener(
    'pageshow',
    (event) => {
      if (event.persisted && dialog.open) {
        dialog.close();
      } else if (event.persisted) {
        clearPending();
      }
    },
    { once: true }
  );
})();
