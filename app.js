(() => {
  'use strict';

  // 1. Mobile & Tablet Navigation Drawer
  const navToggle = document.querySelector('.nav-toggle');
  const nav = document.getElementById('main-nav');

  if (navToggle && nav) {
    const closeNav = (restoreFocus = false) => {
      if (!nav.classList.contains('open')) return;
      nav.classList.remove('open');
      navToggle.setAttribute('aria-expanded', 'false');
      navToggle.setAttribute('aria-label', 'Menüyü aç');
      if (restoreFocus) navToggle.focus();
    };

    const openNav = () => {
      nav.classList.add('open');
      navToggle.setAttribute('aria-expanded', 'true');
      navToggle.setAttribute('aria-label', 'Menüyü kapat');
    };

    navToggle.addEventListener('click', () => {
      if (nav.classList.contains('open')) closeNav(false);
      else openNav();
    });

    nav.querySelectorAll('a').forEach((link) => {
      link.addEventListener('click', () => closeNav(false));
    });

    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && nav.classList.contains('open')) {
        closeNav(true);
      }
    });

    document.addEventListener('pointerdown', (e) => {
      if (!nav.classList.contains('open')) return;
      if (nav.contains(e.target) || navToggle.contains(e.target)) return;
      closeNav(false);
    });

    const desktopMedia = window.matchMedia('(min-width: 961px)');
    const handleResize = (e) => {
      if (e.matches) closeNav(false);
    };
    if (desktopMedia.addEventListener) desktopMedia.addEventListener('change', handleResize);
    else desktopMedia.addListener(handleResize);

    const normalizePath = (p) => {
      let path = (p || '/').toLowerCase().replace(/index\.html$/, '');
      if (!path.startsWith('/')) path = '/' + path;
      if (!path.endsWith('/')) path += '/';
      return path;
    };
    const currentPage = normalizePath(window.location.pathname);
    nav.querySelectorAll('a[data-page]').forEach((link) => {
      const isCurrent = normalizePath(link.dataset.page) === currentPage;
      link.classList.toggle('active', isCurrent);
      if (isCurrent) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    });
  }

  // 2. Interactive Disk & Storage Workflow Showcase (Zero-Jank)
  const panel = document.getElementById('panel-mock');
  const consoleEl = document.getElementById('panel-console');
  const statusEl = document.getElementById('panel-status');

  if (panel && consoleEl && statusEl) {
    const modules = {
      apply: {
        status: 'Yazıma Hazır',
        log: '> APPLY: install.wim doğrudan hedef HDD/SSD bölümüne uygulanıyor. USB belleğe "bugün dinlenebilirsin" mesajı iletildi.'
      },
      repair: {
        status: 'Tarama Etkin',
        log: '> REPAIR: Çalışan & çevrimdışı DISM + SFC onarım akışları hizalandı. Sistem dosyaları sabırla kontrol ediliyor.'
      },
      build: {
        status: 'ISO Profili',
        log: '> BUILD: Gereksiz yükler temizleniyor, değişiklik önizlemesi hazır. Yeni ISO "diyet" modunda derleniyor.'
      },
      tweak: {
        status: 'İnce Ayar',
        log: '> TWEAK: Windows 11 optimizasyonları ve kullanıcının seçtiği OEM sürücüleri kontrollü biçimde sıraya alındı.'
      },
      storage: {
        status: 'Bölümler Net',
        log: '> STORAGE: Hedef disk bölümleri ve harf atamaları listelendi. Yanlış diski seçmemek için iki kez bakmayı unutma.'
      }
    };

    const rows = Array.from(panel.querySelectorAll('.task-row[data-mod]'));
    const activateModule = (row) => {
      const mod = modules[row.dataset.mod];
      if (!mod) return;
      rows.forEach((item) => {
        const isCurrent = item === row;
        item.classList.toggle('is-active', isCurrent);
        item.setAttribute('aria-pressed', String(isCurrent));
      });
      statusEl.textContent = mod.status;
      consoleEl.textContent = mod.log;
    };

    rows.forEach((row) => {
      row.addEventListener('click', () => activateModule(row));
    });
  }

  // 3. Back-to-Top Visibility
  const toTop = document.querySelector('.to-top');
  if (toTop) {
    const updateToTop = () => {
      toTop.classList.toggle('is-visible', window.scrollY > 280);
    };
    window.addEventListener('scroll', updateToTop, { passive: true });
    updateToTop();
  }

  // 4. Download Toast Feedback
  const toast = document.createElement('div');
  toast.className = 'dl-toast';
  toast.setAttribute('role', 'status');
  toast.setAttribute('aria-live', 'polite');

  const topRow = document.createElement('div');
  topRow.className = 'dl-toast-top';

  const title = document.createElement('strong');
  title.textContent = 'HMZtoHDD indiriliyor — USB belleğe selam!';

  const closeBtn = document.createElement('button');
  closeBtn.type = 'button';
  closeBtn.className = 'dl-toast-close';
  closeBtn.textContent = 'Kapat';

  const body = document.createElement('p');
  body.textContent = 'Disk bölümlerine dalmadan önce önemli verilerini yedeklemeyi unutma; format sonrası "o klasör neredeydi" demek yok.';

  topRow.append(title, closeBtn);
  toast.append(topRow, body);
  document.body.appendChild(toast);

  let toastTimer = 0;
  const hideToast = () => {
    window.clearTimeout(toastTimer);
    toast.classList.remove('show');
  };

  closeBtn.addEventListener('click', hideToast);

  document.addEventListener('click', (e) => {
    const link = e.target.closest(
      'a.dl-pill, a[data-release-download], a.release-quick-download, a[href*="/releases/download/"]'
    );
    if (!link) return;
    window.clearTimeout(toastTimer);
    toast.classList.add('show');
    toastTimer = window.setTimeout(hideToast, 6500);
  });
})();
