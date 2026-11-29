(function () {
  if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  var els = document.querySelectorAll('.stat-info h3, .student-summary-card h3');
  els.forEach(function (el) {
    var raw = el.textContent.trim();
    var m = raw.match(/^(\d+(?:\.\d+)?)(%?)$/);
    if (!m) return;
    var target = parseFloat(m[1]);
    if (!(target > 0)) return;
    var decimals = (m[1].split('.')[1] || '').length;
    var suffix = m[2];
    var start = null;
    var duration = 900;
    function step(ts) {
      if (start === null) start = ts;
      var p = Math.min((ts - start) / duration, 1);
      var eased = 1 - Math.pow(1 - p, 3);
      el.textContent = (target * eased).toFixed(decimals) + suffix;
      if (p < 1) { requestAnimationFrame(step); } else { el.textContent = raw; }
    }
    requestAnimationFrame(step);
  });
})();


(function () {
  var box = document.querySelector('.attendance-summary');
  if (!box || !window.MutationObserver) return;
  function bump(el) {
    el.classList.remove('bump');
    void el.offsetWidth;
    el.classList.add('bump');
  }
  new MutationObserver(function (muts) {
    var done = [];
    muts.forEach(function (m) {
      var n = m.target.nodeType === 3 ? m.target.parentNode : m.target;
      var item = n.closest ? n.closest('.attendance-summary-item') : null;
      var list = item ? [item] : box.querySelectorAll('.attendance-summary-item');
      Array.prototype.forEach.call(list, function (it) {
        if (done.indexOf(it) === -1) { done.push(it); bump(it); }
      });
    });
  }).observe(box, { childList: true, characterData: true, subtree: true });
})();
