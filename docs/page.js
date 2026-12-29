// Moves the flag in the contents list to the section being read. Without this script, the page works the same but the flag doesn't show.
(function () {
  var links = Array.prototype.slice.call(document.querySelectorAll('nav a[href^="#"]'));
  var places = links.map(function (a) { return document.getElementById(a.hash.slice(1)); });
  var waiting = false;
  function mark() {
    waiting = false;
    var line = window.innerHeight * 0.3, now = -1;
    places.forEach(function (p, i) { if (p && p.getBoundingClientRect().top <= line) now = i; });
    if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 4) now = links.length - 1;
    links.forEach(function (a, i) {
      if (i === now) a.setAttribute('aria-current', 'location'); else a.removeAttribute('aria-current');
    });
  }
  function ask() { if (!waiting) { waiting = true; requestAnimationFrame(mark); } }
  addEventListener('scroll', ask, { passive: true });
  addEventListener('resize', ask);
  mark();
})();
