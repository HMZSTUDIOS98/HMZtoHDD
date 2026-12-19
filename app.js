(() => {
  // Intro runs on the home page on every load.
  const intro = document.querySelector('.product-intro');
  if (intro && typeof intro.showModal === 'function' &&
      !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    intro.showModal();
    const timer = window.setTimeout(() => intro.close(), 5500);
    intro.querySelector('.product-skip').addEventListener('click', () => intro.close());
    intro.addEventListener('close', () => window.clearTimeout(timer), { once: true });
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

  // 3. Interactive Module Panel
  const panel = document.getElementById('panel-mock');
  const consoleEl = document.getElementById('panel-console');
  const statusEl = document.getElementById('panel-status');
  if (panel && consoleEl && statusEl) {
    const logs = {
      apply: '> APPLY: Windows imajı doğrudan hedef HDD/SSD bölümüne uygulanıyor...',
      repair: '> REPAIR: Çalışan & çevrimdışı DISM / SFC sistem onarım akışları hazır.',
      build: '> BUILD: ISO temizleme profilleri ve yeni ISO üretimi etkin.',
      tweak: '> TWEAK: Windows 11 optimizasyonları ve OEM sürücü seçimi hazır.',
      storage: '> STORAGE: Hedef diskin bölüm bilgileri görüntüleniyor.',
    };
    panel.querySelectorAll('.task-row[data-mod]').forEach((row) => {
      row.addEventListener('click', () => {
        const mod = row.dataset.mod;
        panel.querySelectorAll('.task-row').forEach((r) => r.classList.remove('is-active'));
        row.classList.add('is-active');
        consoleEl.textContent = logs[mod] || '';
        statusEl.textContent = 'Hazır';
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
})();
