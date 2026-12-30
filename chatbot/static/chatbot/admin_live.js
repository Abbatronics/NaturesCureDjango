document.addEventListener('DOMContentLoaded', function () {
  var table = document.getElementById('result_list');
  if (!table) return;
  setInterval(function () {
    if (document.hidden) return;
    var active = document.activeElement;
    if (active && (active.tagName === 'INPUT' || active.tagName === 'SELECT')) return;
    fetch(window.location.href, { credentials: 'same-origin' })
      .then(function (r) { return r.text(); })
      .then(function (html) {
        var doc = new DOMParser().parseFromString(html, 'text/html');
        var fresh = doc.getElementById('result_list');
        var current = document.getElementById('result_list');
        if (fresh && current) current.innerHTML = fresh.innerHTML;
      })
      .catch(function () {});
  }, 5000);
});
