(() => {
  // 1. Intro
  const intro = document.getElementById('boot-intro');
  const skip = document.getElementById('boot-skip');
  if (intro) {
    if (document.documentElement.classList.contains('intro-skip')) {
      intro.remove();
    } else {
      const dismiss = () => {
        if (intro.classList.contains('done')) return;
        intro.classList.add('done');
        setTimeout(() => intro.remove(), 500);
      };
      if (skip) skip.addEventListener('click', dismiss);
      setTimeout(dismiss, 2300);
    }
  }

  // 2. Mobile Nav & Active Link
  const btn = document.querySelector('.nav-toggle');
  const nav = document.getElementById('main-nav');
  if (btn && nav) {
    const close = () => {
      nav.classList.remove('open');
      btn.setAttribute('aria-expanded', 'false');
    };
    btn.addEventListener('click', () => {
      const open = nav.classList.toggle('open');
      btn.setAttribute('aria-expanded', String(open));
    });
    nav.querySelectorAll('a').forEach((a) => a.addEventListener('click', close));
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') close(); });

    const current = (location.pathname.split('/').pop() || 'index.html').toLowerCase();
    nav.querySelectorAll('a[data-page]').forEach((a) => {
      if (a.dataset.page === current) a.classList.add('active');
    });
  }

  // 3. Interactive Module Panel (incl. Pibby Quarantine Override)
  const panel = document.getElementById('panel-mock');
  const consoleEl = document.getElementById('panel-console');
  const statusEl = document.getElementById('panel-status');
  if (panel && consoleEl && statusEl) {
    const logs = {
      apply: '> APPLY: Windows imajı doğrudan hedef HDD/SSD bölümüne uygulanıyor...',
      repair: '> REPAIR: Çalışan & çevrimdışı DISM / SFC sistem onarım akışları hazır.',
      build: '> BUILD: ISO temizleme profilleri ve yeni ISO üretimi etkin.',
      tweak: '> TWEAK: Windows 11 optimizasyonları ve OEM sürücü seçimi hazır.',
      override: '> ⚠ OVERRIDE: PIBBY VİRÜSÜ SİSTEM ÇEKİRDEĞİNE SIZDI — %100 KAOS AKTİF!',
    };
    panel.querySelectorAll('.task-row[data-mod]').forEach((row) => {
      row.addEventListener('click', () => {
        const mod = row.dataset.mod;
        panel.querySelectorAll('.task-row').forEach((r) => r.classList.remove('is-active'));
        row.classList.add('is-active');
        consoleEl.textContent = logs[mod] || '';
        const isBreach = mod === 'override';
        panel.classList.toggle('is-breached', isBreach);
        statusEl.textContent = isBreach ? 'BREACHED' : 'Hazır';
      });
    });
  }

  // 4. Download Toast
  const toast = document.createElement('div');
  toast.className = 'dl-toast';
  toast.setAttribute('role', 'status');
  toast.setAttribute('aria-live', 'polite');
  toast.innerHTML =
    '<div class="dl-toast-top">' +
      '<strong>Bol şans! HMZtoHDD indiriliyor</strong>' +
      '<button type="button" class="dl-toast-close">Kapat</button>' +
    '</div>' +
    '<p>Kurulum veya disk işlemlerine başlamadan önce önemli verilerini yedeklemeyi unutma. Yolun açık olsun!</p>';
  document.body.appendChild(toast);

  let timer;
  const hideToast = () => toast.classList.remove('show');
  toast.querySelector('.dl-toast-close').addEventListener('click', hideToast);

  document.addEventListener('click', (e) => {
    const link = e.target.closest('a[href*="/releases/download/"], a.dl-pill');
    if (!link) return;
    clearTimeout(timer);
    toast.classList.add('show');
    timer = setTimeout(hideToast, 6500);
  });

  // 5. Live Pibby Static Canvas
  const canvas = document.getElementById('pibby-canvas');
  if (canvas && canvas.getContext) {
    const ctx = canvas.getContext('2d');
    const palette = ['#00f5a0', '#ff1e7a', '#3b82f6', '#0a1216', '#ffffff'];
    let w = 0, h = 0;
    const resize = () => {
      w = canvas.width = window.innerWidth;
      h = canvas.height = window.innerHeight;
    };
    resize();
    window.addEventListener('resize', resize, { passive: true });

    let last = 0;
    const draw = (ts) => {
      requestAnimationFrame(draw);
      if (ts - last < 95) return;
      last = ts;
      ctx.clearRect(0, 0, w, h);
      const blocks = w < 600 ? 22 : 42;
      for (let i = 0; i < blocks; i++) {
        const edge = Math.random() < 0.72;
        const x = edge ? (Math.random() < 0.5 ? Math.random() * w * 0.24 : w - Math.random() * w * 0.24) : Math.random() * w;
        const y = Math.random() * h;
        ctx.fillStyle = palette[(Math.random() * palette.length) | 0];
        ctx.globalAlpha = 0.25 + Math.random() * 0.55;
        ctx.fillRect(x, y, 4 + Math.random() * 26, 2 + Math.random() * 10);
      }
      ctx.globalAlpha = 1;
    };
    requestAnimationFrame(draw);
  }
})();
