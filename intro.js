(() => {
  if (typeof HTMLDialogElement === 'undefined' ||
      !HTMLDialogElement.prototype.showModal ||
      window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

  const config = {"scene":"hdd-intro","name":"HMZtoHDD","kicker":"Disk ve sistem araçları","caption":"Kurulum · ISO · Sistem bakımı","art":"<div class=\"disk-stack\"><div class=\"disk-layer layer-3\"></div><div class=\"disk-layer layer-2\"></div><div class=\"disk-layer layer-1\"><img src=\"assets/hmztohdd-logo.webp\" alt=\"\"></div></div>"};
  const dialog = document.createElement('dialog');
  dialog.className = 'product-intro ' + config.scene;
  dialog.setAttribute('aria-labelledby', 'product-intro-title');
  dialog.innerHTML =
    '<div class="product-stage">' +
      '<div class="product-art" aria-hidden="true">' + config.art + '</div>' +
      '<div class="product-copy">' +
        '<p class="product-kicker">' + config.kicker + '</p>' +
        '<h2 id="product-intro-title">' + config.name + '</h2>' +
        '<p class="product-caption">' + config.caption + '</p>' +
        '<div class="product-progress" aria-hidden="true"><span></span></div>' +
        '<button class="product-skip" type="button">Açılışı geç →</button>' +
      '</div>' +
    '</div>';
  document.body.appendChild(dialog);
  dialog.showModal();
  const timer = window.setTimeout(() => dialog.close(), 6000);
  dialog.querySelector('.product-skip').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => {
    window.clearTimeout(timer);
    dialog.remove();
  }, { once: true });
})();