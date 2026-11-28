/* Article kit script. Pairs with article.css; works on any page that wraps its content in <div class="ar">.
   Every feature is optional and wrapped in try/catch, so a missing piece never breaks the page.
     - claim table filter:   #ar-filters (buttons with data-f), #ar-ledger (rows with data-k), #ar-count
     - reveal animations:    [data-once] gets .is-in when seen; [data-live] gets .is-live while on screen
     - reading progress bar: .progress > i
     - chapter list:         built from every <section>/<footer> that has an id and a data-toc label (wide screens only)
*/
(function () {
  var root = document.querySelector('.ar');
  if (!root) return;

  // ---- filter the table of every claim ----
  try {
    var box = document.getElementById('ar-filters'), tbl = document.getElementById('ar-ledger'), cnt = document.getElementById('ar-count');
    if (box && tbl && cnt) {
      var rows = [].slice.call(tbl.querySelectorAll('tbody tr')), btns = [].slice.call(box.querySelectorAll('button'));
      var tally = { all: rows.length };
      rows.forEach(function (r) { var k = r.getAttribute('data-k'); tally[k] = (tally[k] || 0) + 1; });
      btns.forEach(function (b) { b.textContent = b.textContent + ' (' + (tally[b.getAttribute('data-f')] || 0) + ')'; });
      var show = function (f) {
        var shown = 0;
        rows.forEach(function (r) { var on = f === 'all' || r.getAttribute('data-k') === f; r.hidden = !on; if (on) shown++; });
        btns.forEach(function (b) { b.setAttribute('aria-pressed', String(b.getAttribute('data-f') === f)); });
        cnt.textContent = 'Showing ' + shown + ' of ' + rows.length + ' claims';
      };
      box.addEventListener('click', function (e) { var b = e.target.closest('button'); if (b) show(b.getAttribute('data-f')); });
      box.hidden = false; cnt.hidden = false; show('all');
    }
  } catch (e) {}

  // ---- reveal animations ----
  try {
    var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    var once = [].slice.call(root.querySelectorAll('[data-once]')), live = [].slice.call(root.querySelectorAll('[data-live]'));
    if (reduce || !('IntersectionObserver' in window)) {
      once.forEach(function (el) { el.classList.add('is-in'); });
      live.forEach(function (el) { el.classList.add('is-live'); });
    } else {
      root.classList.add('anim');
      var po = new IntersectionObserver(function (es) {
        es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add('is-in'); po.unobserve(e.target); } });
      }, { threshold: 0.1 });
      once.forEach(function (el) { po.observe(el); });
      var pl = new IntersectionObserver(function (es) {
        es.forEach(function (e) { e.target.classList.toggle('is-live', e.isIntersecting); });
      }, { threshold: 0 });
      live.forEach(function (el) { pl.observe(el); });
    }
  } catch (e) { root.classList.remove('anim'); }

  // ---- progress bar and chapter list ----
  try {
    var bar = root.querySelector('.progress i');
    var secs = [].slice.call(root.querySelectorAll('section[id][data-toc], footer[id][data-toc]'));
    var nav = null, links = [], cur = -2;
    if (secs.length > 2) {
      nav = document.createElement('nav');
      nav.className = 'toc';
      nav.setAttribute('aria-label', 'In this article');
      nav.innerHTML = '<p class="toc-t">In this article</p><ol></ol>';
      var ol = nav.querySelector('ol');
      secs.forEach(function (s) {
        var li = document.createElement('li'), a = document.createElement('a');
        a.href = '#' + s.id;
        a.textContent = s.getAttribute('data-toc');
        li.appendChild(a);
        ol.appendChild(li);
        links.push(a);
      });
      root.appendChild(nav);
    }
    var ticking = false;
    var update = function () {
      ticking = false;
      var d = document.documentElement, max = d.scrollHeight - d.clientHeight;
      if (bar) bar.style.transform = 'scaleX(' + (max > 0 ? Math.min(1, Math.max(0, d.scrollTop / max)) : 0).toFixed(4) + ')';
      if (nav) {
        var line = window.innerHeight * 0.35, idx = -1;
        for (var k = 0; k < secs.length; k++) { if (secs[k].getBoundingClientRect().top <= line) idx = k; }
        if (idx !== cur) {
          cur = idx;
          links.forEach(function (a, i) {
            a.classList.toggle('is-cur', i === idx);
            if (i === idx) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current');
          });
          nav.classList.toggle('is-on', idx >= 0);
          if (idx >= 0 && links[idx].scrollIntoView && nav.scrollHeight > nav.clientHeight) {
            var top = links[idx].offsetTop, h = nav.clientHeight;
            if (top < nav.scrollTop || top > nav.scrollTop + h - 40) nav.scrollTop = Math.max(0, top - h / 2);
          }
        }
      }
    };
    if (bar || nav) {
      window.addEventListener('scroll', function () { if (!ticking) { ticking = true; requestAnimationFrame(update); } }, { passive: true });
      window.addEventListener('resize', update);
      update();
    }
  } catch (e) {}
})();
