(() => {
  const root = document.querySelector('.workflow-demo');
  if (!root) return;
  const choices = Array.from(root.querySelectorAll('[data-workflow]'));
  const toggle = root.querySelector('.workflow-toggle');
  const next = root.querySelector('.workflow-next');
  const title = root.querySelector('.workflow-title');
  const detail = root.querySelector('.workflow-detail');
  const progress = root.querySelector('.workflow-progress');
  const fill = root.querySelector('.workflow-fill');
  const percent = root.querySelector('.workflow-percent');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const flows = {
    install: [
      ['İmaj önizlemesi', 'Windows imajı bilgileri görüntüleniyor.'],
      ['Hedef özeti', 'Seçilen disk için örnek kurulum özeti hazırlanıyor.'],
      ['Kurulum sürüyor', 'Örnek imaj uygulama ilerlemesi gösteriliyor.'],
      ['Kurulum tamamlandı', 'Simülasyonun sonuç özeti hazır.']
    ],
    iso: [
      ['ISO önizlemesi', 'Örnek ISO içeriği listeleniyor.'],
      ['Profil seçimi', 'Düzenleme tercihleri önizleniyor.'],
      ['Yeni ISO hazırlanıyor', 'Örnek çıktı oluşturma ilerlemesi gösteriliyor.'],
      ['ISO hazır', 'Simülasyonun çıktı özeti hazır.']
    ],
    maintenance: [
      ['Sistem özeti', 'Örnek Windows bakım bilgileri görüntüleniyor.'],
      ['Kontrol hazırlanıyor', 'Bakım önizlemesi hazırlanıyor.'],
      ['Bakım sürüyor', 'Örnek işlem ilerlemesi gösteriliyor.'],
      ['Bakım tamamlandı', 'Simülasyonun sonuç özeti hazır.']
    ]
  };
  let flow = 'install', elapsed = 0, playing = !reduced.matches;
  let visible = true, last = 0, frame = 0, shown = -1;
  const duration = 10000;
  function render() {
    const value = Math.min(100, Math.floor(elapsed / duration * 100));
    const step = Math.min(3, Math.floor(value / 25));
    if (step !== shown) {
      shown = step;
      [title.textContent, detail.textContent] = flows[flow][step];
      root.dataset.step = String(step);
      root.querySelectorAll('.workflow-steps li').forEach((item, index) => {
        item.dataset.state = index < step ? 'done' : index === step ? 'current' : 'next';
        if (index === step) item.setAttribute('aria-current', 'step');
        else item.removeAttribute('aria-current');
      });
    }
    fill.style.width = value + '%';
    percent.textContent = value + '%';
    progress.setAttribute('aria-valuenow', String(value));
  }
  function tick(now) {
    frame = 0;
    if (!playing || !visible || document.hidden) { last = 0; return; }
    if (!last) last = now;
    elapsed += Math.min(now - last, 100);
    last = now;
    if (elapsed >= duration) {
      elapsed = 0;
      shown = -1;
    }
    render();
    frame = requestAnimationFrame(tick);
  }
  function sync() {
    cancelAnimationFrame(frame);
    frame = 0;
    last = 0;
    toggle.textContent = playing ? 'Demoyu durdur' : 'Demoyu oynat';
    toggle.setAttribute('aria-pressed', String(!playing));
    if (playing && visible && !document.hidden) frame = requestAnimationFrame(tick);
  }
  function select(name) {
    if (!flows[name]) return;
    flow = name;
    elapsed = 0;
    shown = -1;
    root.dataset.flow = flow;
    choices.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.workflow === flow)));
    render();
    sync();
  }
  choices.forEach(button => button.addEventListener('click', () => select(button.dataset.workflow)));
  toggle.addEventListener('click', () => { playing = !playing; sync(); });
  next.addEventListener('click', () => {
    playing = false;
    const step = Math.min(3, Math.floor(elapsed / (duration / 4)));
    elapsed = ((step + 1) % 4) * duration / 4;
    render();
    sync();
  });
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(entries => {
      visible = entries[0].isIntersecting;
      sync();
    }, { threshold: .1 }).observe(root);
  }
  document.addEventListener('visibilitychange', sync);
  reduced.addEventListener('change', () => { playing = !reduced.matches; sync(); });
  root.querySelector('.workflow-controls').hidden = false;
  select(flow);
})();
