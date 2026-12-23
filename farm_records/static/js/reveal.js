/* An eye button inside every PIN or password box, so people can check what they typed. */
(function () {
  var EYE = '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>';
  document.querySelectorAll('input[type=password]').forEach(function (input) {
    var box = document.createElement('div'), btn = document.createElement('button');
    box.className = 'pw'; btn.type = 'button'; btn.className = 'pw-eye';
    input.parentNode.insertBefore(box, input); box.appendChild(input); box.appendChild(btn);
    var draw = function () {
      var hidden = input.type === 'password';
      btn.innerHTML = EYE + (hidden ? '' : '<path d="M3 3l18 18"/>') + '</svg><span>' + (hidden ? 'Show' : 'Hide') + '</span>';
      btn.setAttribute('aria-label', hidden ? 'Show what I typed' : 'Hide what I typed');
    };
    btn.addEventListener('click', function () { input.type = input.type === 'password' ? 'text' : 'password'; draw(); });
    if (input.form) input.form.addEventListener('submit', function () { input.type = 'password'; draw(); });
    draw();
  });
})();
