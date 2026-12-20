(() => {
  const panel = document.getElementById('panel-mock');
  if (!panel) return;
  const rows = [...panel.querySelectorAll('.task-row')];
  const cursor = panel.querySelector('.module-cursor');
  const toggle = panel.querySelector('.module-tour-toggle');
  const status = panel.querySelector('#panel-status');
  const log = panel.querySelector('#panel-console');
  if (!rows.length || !cursor || !toggle || !status || !log) return;
  const stages = {
    apply: ['Windows imajı önizleniyor.', 'Hedef disk özeti hazırlanıyor.', 'Örnek kurulum ilerliyor.', 'Kurulum özeti hazır.'],
    repair: ['Sistem durumu önizleniyor.', 'Bakım kapsamı hazırlanıyor.', 'Örnek onarım ilerliyor.', 'Bakım özeti hazır.'],
    build: ['ISO içeriği önizleniyor.', 'Düzenleme profili seçiliyor.', 'Örnek ISO çıktısı hazırlanıyor.', 'ISO çıktı özeti hazır.'],
    tweak: ['Windows seçenekleri önizleniyor.', 'OEM sürücü tercihleri gösteriliyor.', 'Örnek profil hazırlanıyor.', 'Profil özeti hazır.'],
    storage: ['Disk görünümü hazırlanıyor.', 'Örnek bölümler listeleniyor.', 'Bölüm özeti hesaplanıyor.', 'Disk özeti hazır.']
  };
  const meter = document.createElement('div');
  meter.className = 'module-meter';
  meter.setAttribute('aria-hidden', 'true');
  meter.innerHTML = '<span class="module-meter-fill"></span>';
  log.after(meter);
  const fill = meter.firstElementChild;
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  let playing = !motion.matches, visible = true, current = 0, timer = 0, frame = 0;
  let generation = 0, positioned = false;
  function cancel() {
    generation++;
    clearTimeout(timer);
    cancelAnimationFrame(frame);
    cursor.classList.remove('clicking');
  }
  function controls() {
    toggle.hidden = motion.matches;
    toggle.textContent = playing ? 'Demoyu durdur' : 'Demoyu oynat';
    toggle.setAttribute('aria-pressed', String(!playing));
    if (!playing || !visible || document.hidden) cursor.classList.remove('visible');
  }
  function preview(index) {
    const id = generation, key = rows[index].dataset.mod;
    const sequence = stages[key];
    if (!sequence) return;
    let start = 0, previous = -1;
    function tick(now) {
      if (id !== generation) return;
      if (!start) start = now;
      const progress = Math.min(1, (now - start) / 6000);
      const step = Math.min(3, Math.floor(progress * 4));
      if (step !== previous) {
        previous = step;
        log.textContent = '> ' + key.toUpperCase() + ': ' + sequence[step];
        status.textContent = step === 3 ? 'Hazır' : 'Önizleme';
      }
      fill.style.width = Math.round(progress * 100) + '%';
      if (progress < 1) frame = requestAnimationFrame(tick);
      else if (playing && visible && !document.hidden) timer = setTimeout(move, 1300);
    }
    frame = requestAnimationFrame(tick);
  }
  function move() {
    if (!playing || !visible || document.hidden) return;
    const next = (current + 1) % rows.length, target = rows[next];
    const box = panel.getBoundingClientRect(), rect = target.getBoundingClientRect();
    const x = rect.left - box.left - panel.clientLeft + rect.width * .76;
    const y = rect.top - box.top - panel.clientTop + rect.height * .60;
    if (!positioned) {
      cursor.style.transition = 'none';
      cursor.style.transform = 'translate(' + (x - 35) + 'px,' + (y + 25) + 'px)';
      cursor.getBoundingClientRect();
      cursor.style.transition = '';
      positioned = true;
    }
    cursor.style.transform = 'translate(' + x + 'px,' + y + 'px)';
    cursor.classList.add('visible');
    timer = setTimeout(() => {
      cursor.classList.add('clicking');
      target.click();
    }, 750);
  }
  rows.forEach((row, index) => row.addEventListener('click', event => {
    cancel();
    current = index;
    if (event.isTrusted) {
      playing = false;
      controls();
    }
    if (motion.matches) {
      log.textContent = '> ' + row.dataset.mod.toUpperCase() + ': ' + stages[row.dataset.mod][0];
      fill.style.width = '0%';
      return;
    }
    preview(index);
  }));
  function resume() {
    cancel();
    controls();
    if (visible && !document.hidden && !motion.matches) preview(current);
  }
  toggle.hidden = false;
  toggle.addEventListener('click', () => { playing = !playing; resume(); });
  if ('IntersectionObserver' in window) new IntersectionObserver(entries => {
    visible = entries[0].isIntersecting;
    if (playing) resume();
  }).observe(panel);
  document.addEventListener('visibilitychange', () => { if (playing) resume(); });
  motion.addEventListener('change', () => { playing = !motion.matches; resume(); });
  controls();
  if (!motion.matches) preview(current);
})();
