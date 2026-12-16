(() => {
  const intro = document.getElementById('boot-intro');
  const skip = document.getElementById('boot-skip');
  if (intro) {
    if (document.documentElement.classList.contains('intro-skip')) {
      intro.remove();
    } else {
      const dismiss = () => {
        if (intro.classList.contains('done')) return;
        intro.classList.add('done');
        setTimeout(() => intro.remove(), 800);
      };
      if (skip) skip.addEventListener('click', dismiss);
      setTimeout(dismiss, 2400);
    }
  }

  const current = (location.pathname.split('/').pop() || 'index.html').toLowerCase();
  document.querySelectorAll('.nav a[data-page]').forEach((a) => {
    if (a.dataset.page === current) a.classList.add('active');
  });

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
