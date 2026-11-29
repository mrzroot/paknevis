// Section motion for paknevis: loose Persian word pieces (مي كنيم) drift apart; they snap together with a half-space (ZWNJ) and fixed letters (می‌کنیم).
// Lives in the before/after section because the top of the page already has its own ink-pen canvas (.ink, fx.js).
(() => {
  const hero = document.querySelector('section[aria-labelledby="ba-h"]');
  if (!hero) return;
  const canvas = document.createElement('canvas');
  canvas.className = 'site-motion';
  canvas.setAttribute('aria-hidden', 'true');
  canvas.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;z-index:-1;pointer-events:none;border-radius:inherit';
  hero.style.position = 'relative';
  hero.style.isolation = 'isolate';
  hero.prepend(canvas);
  const ctx = canvas.getContext('2d');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const pointer = { x: 0.5, y: 0.5, inside: false };
  let w = 0, h = 0, raf = 0, visible = true, t = 0;
  const color = (name, fb) => getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fb;

  function resize() {
    const dpr = Math.min(devicePixelRatio || 1, 2);
    w = hero.clientWidth; h = hero.clientHeight;
    canvas.width = w * dpr; canvas.height = h * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    draw();
  }

  // --- subject-specific state and drawing ---
  // [before right piece, before left piece, fixed right piece, fixed left piece]
  const words = [['مي', 'كنيم', 'می', 'کنیم'], ['كتاب', 'ها', 'کتاب', 'ها'], ['نرم', 'افزار', 'نرم', 'افزار'], ['درباره', 'ي', 'درباره', 'ی'], ['روش', 'هاي', 'روش', 'های']]
    .map((p, i) => ({ p, gap: i < 2 ? 3 : 34, fixed: false, at: 60 + i * 70, flash: 0 }));
  let cycle = 200; // start mid-way so a static (reduced-motion) frame shows both fixed and broken words

  function draw() {
    const text = color('--text', '#0b1230'), err = color('--error', '#b42318'), zwnj = color('--zwnj', '#b8255c');
    const rtl = document.documentElement.dir !== 'ltr';
    ctx.clearRect(0, 0, w, h);
    const size = Math.max(16, Math.min(28, w / 16)), rowH = size * 1.9;
    // heavy shapes on the inline-end side: the left half for this RTL page
    const anchor = rtl ? Math.min(w * 0.42, 420) : w - 24;
    const top = Math.max(size, (h - rowH * words.length) * 0.5);
    ctx.font = `600 ${size}px Vazirmatn, Tahoma, sans-serif`;
    ctx.direction = 'rtl'; ctx.textAlign = 'right'; ctx.textBaseline = 'middle';
    if (++cycle > 60 + words.length * 70 + 240) { cycle = 0; words.forEach((wd, i) => { wd.fixed = false; wd.at = 60 + i * 70; }); }
    words.forEach((wd, i) => {
      const y = top + i * rowH + rowH / 2;
      if (!wd.fixed && cycle >= wd.at) { wd.fixed = true; wd.flash = 30; }
      // the pointer pulls loose pieces closer, like a magnet
      const near = pointer.inside ? Math.max(0, 1 - Math.abs(pointer.y * h - y) / (rowH * 1.5)) : 0;
      const target = wd.fixed ? 3 : 34 - near * 20 + Math.sin(t * 0.03 + i) * 6;
      wd.gap += (target - wd.gap) * (wd.fixed ? 0.25 : 0.06);
      const [r, l] = wd.fixed ? wd.p.slice(2) : wd.p;
      const rw = ctx.measureText(r).width, lx = anchor - rw - wd.gap;
      ctx.fillStyle = wd.fixed ? text : err;
      ctx.globalAlpha = wd.fixed ? 0.2 : 0.16;
      ctx.fillText(r, anchor, y + (wd.fixed ? 0 : Math.sin(t * 0.05 + i) * 2));
      ctx.fillText(l, lx, y - (wd.fixed ? 0 : Math.sin(t * 0.05 + i) * 2));
      // the gap: a wide space while broken, a thin half-space mark once fixed
      ctx.fillStyle = wd.fixed ? zwnj : err;
      ctx.globalAlpha = wd.fixed ? 0.25 + (wd.flash / 30) * 0.4 : 0.12;
      const gx = anchor - rw - wd.gap;
      if (wd.fixed) ctx.fillRect(gx + 0.5, y - size * 0.45, 2, size * 0.9);
      else ctx.fillRect(gx + 2, y + size * 0.55, wd.gap - 4, 2);
      if (wd.flash > 0) wd.flash--;
    });
    ctx.globalAlpha = 1;
  }

  function loop() {
    raf = 0;
    if (!visible || document.hidden || reduced.matches) return;
    t++; draw();
    raf = requestAnimationFrame(loop);
  }
  const start = () => { if (!raf) raf = requestAnimationFrame(loop); };

  hero.addEventListener('pointermove', e => {
    const b = hero.getBoundingClientRect();
    pointer.x = (e.clientX - b.left) / b.width; pointer.y = (e.clientY - b.top) / b.height; pointer.inside = true;
  });
  hero.addEventListener('pointerleave', () => { pointer.inside = false; });
  // a click runs the fixer: every loose piece snaps together at once
  hero.addEventListener('pointerdown', () => { cycle = Math.max(cycle, 60 + words.length * 70); if (reduced.matches) { words.forEach(wd => { wd.gap = 3; }); draw(); } });
  new ResizeObserver(resize).observe(hero);
  new IntersectionObserver(([e]) => { visible = e.isIntersecting; start(); }).observe(hero);
  document.addEventListener('visibilitychange', start);
  reduced.addEventListener('change', () => { draw(); start(); });
  resize(); start();
})();
