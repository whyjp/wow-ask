/* 와스크 가이드 페이지 스크립트(한국어 index.html, 영문 en/index.html 공용). 외부 요청 없음.
   테마(다크/라이트) 전환, 진영(얼라이언스/호드) 전환, 목차 현재 위치 표시, 설치 명령 복사 버튼, 이메일 조립. */
(function () {
  var root = document.documentElement;
  var ko = (root.getAttribute('lang') || 'ko').slice(0, 2) !== 'en';
  var T = ko
    ? { light: '라이트', dark: '다크', toMode: ' 모드로 전환', now: '지금 ', mode: ' 모드', press: ' · 누르면 ',
        copy: '명령 복사', okMsg: '복사했습니다.', pickMsg: '자동 복사가 막혀 명령을 선택했습니다. Ctrl+C 로 복사하세요.' }
    : { light: 'light', dark: 'dark', toMode: ' mode', now: 'Currently ', mode: ' mode', press: '. Press to switch to ',
        copy: 'Copy command', okMsg: 'Copied.', pickMsg: 'Automatic copy is blocked, so the command is selected. Press Ctrl+C to copy.' };

  var btn = document.getElementById('theme');
  var SUN = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4.2" fill="currentColor"/><path d="M12 2.5v2.6M12 18.9v2.6M2.5 12h2.6M18.9 12h2.6M5.3 5.3l1.9 1.9M16.8 16.8l1.9 1.9M18.7 5.3l-1.9 1.9M7.2 16.8l-1.9 1.9"/></svg>';
  var MOON = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="currentColor"><path d="M20.2 14.6A8.6 8.6 0 0 1 9.4 3.8a8.7 8.7 0 1 0 10.8 10.8z"/></svg>';
  var mq = matchMedia('(prefers-color-scheme: light)');
  function mode() { return root.getAttribute('data-theme') || (mq.matches ? 'light' : 'dark'); }
  function paintMode() {
    if (!btn) { return; }
    var m = mode(), to = m === 'dark' ? T.light : T.dark;
    btn.innerHTML = m === 'dark' ? MOON : SUN;
    btn.setAttribute('aria-label', ko ? (to + T.toMode) : ('Switch to ' + to + T.toMode));
    btn.title = T.now + (m === 'dark' ? T.dark : T.light) + T.mode + T.press + to + (ko ? T.mode : T.mode);
  }
  try { var t = localStorage.getItem('wask-guide-theme'); if (t === 'dark' || t === 'light') { root.setAttribute('data-theme', t); } } catch (e) {}
  paintMode();
  if (mq.addEventListener) { mq.addEventListener('change', paintMode); }
  if (btn) {
    btn.addEventListener('click', function () {
      var n = mode() === 'dark' ? 'light' : 'dark';
      root.setAttribute('data-theme', n);
      try { localStorage.setItem('wask-guide-theme', n); } catch (e) {}
      paintMode();
    });
  }

  var fb = [].slice.call(document.querySelectorAll('.themebox [data-f]')), logo = document.querySelector('.brand-logo');
  function paintFaction(f) {
    if (f === 'horde') { root.setAttribute('data-faction', 'horde'); } else { root.removeAttribute('data-faction'); }
    fb.forEach(function (b) { b.setAttribute('aria-pressed', b.getAttribute('data-f') === f ? 'true' : 'false'); });
    if (logo) { logo.setAttribute('src', logo.getAttribute('src').replace(/wask-icon(-horde)?\.svg/, f === 'horde' ? 'wask-icon-horde.svg' : 'wask-icon.svg')); }
  }
  var f0 = 'alliance';
  try { if (localStorage.getItem('wask-guide-faction') === 'horde') { f0 = 'horde'; } } catch (e) {}
  paintFaction(f0);
  fb.forEach(function (b) {
    b.addEventListener('click', function () {
      var f = b.getAttribute('data-f');
      paintFaction(f);
      try { localStorage.setItem('wask-guide-faction', f); } catch (e) {}
    });
  });

  // 탭 줄: 넘치면 이전/다음 버튼을 보이고, 좌우 화살표 키로 탭 사이를 옮긴다.
  var views = document.getElementById('views'), vprev = document.querySelector('.views-prev'), vnext = document.querySelector('.views-next');
  var reduce = matchMedia('(prefers-reduced-motion: reduce)');
  function paintViewsBtns() {
    if (!views || !vprev || !vnext) { return; }
    var max = views.scrollWidth - views.clientWidth;
    vprev.hidden = !(max > 1 && views.scrollLeft > 1);
    vnext.hidden = !(max > 1 && views.scrollLeft < max - 1);
  }
  function scrollViews(dir) { views.scrollBy({ left: dir * Math.round(views.clientWidth * 0.6), behavior: reduce.matches ? 'auto' : 'smooth' }); }
  if (views && vprev && vnext) {
    vprev.addEventListener('click', function () { scrollViews(-1); });
    vnext.addEventListener('click', function () { scrollViews(1); });
    views.addEventListener('scroll', paintViewsBtns, { passive: true });
    addEventListener('resize', paintViewsBtns);
    views.addEventListener('keydown', function (ev) {
      if (ev.key !== 'ArrowLeft' && ev.key !== 'ArrowRight') { return; }
      var all = [].slice.call(views.querySelectorAll('.view-link')), i = all.indexOf(document.activeElement);
      if (i < 0) { return; }
      var n = all[ev.key === 'ArrowRight' ? Math.min(i + 1, all.length - 1) : Math.max(i - 1, 0)];
      n.focus();
      ev.preventDefault();
    });
    paintViewsBtns();
  }

  var links = [].slice.call(document.querySelectorAll('.view-link')), secs = links.map(function (a) { return document.querySelector(a.getAttribute('href')); });
  function spy() {
    var cur = 0;
    secs.forEach(function (s, i) { if (s && s.getBoundingClientRect().top < 150) { cur = i; } });
    links.forEach(function (a, i) { if (i === cur) { a.setAttribute('aria-current', 'page'); } else { a.removeAttribute('aria-current'); } });
    var a = links[cur];
    if (a && a.scrollIntoView) { try { var v = document.getElementById('views'); v.scrollLeft = a.offsetLeft - v.clientWidth / 2 + a.clientWidth / 2; paintViewsBtns(); } catch (e) {} }
  }
  if (links.length) { addEventListener('scroll', spy, { passive: true }); spy(); }

  // 설치 명령 복사: 클립보드 API, 실패하면 텍스트를 선택해 execCommand 로 복사, 그것도 안 되면 선택만 해 두고 Ctrl+C 를 안내한다.
  var status = document.getElementById('copy-status');
  function say(msg) { if (status) { status.textContent = msg; } }
  function selectNode(node) {
    var range = document.createRange();
    range.selectNodeContents(node);
    var sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);
  }
  [].slice.call(document.querySelectorAll('button.cmd-copy')).forEach(function (b) {
    var timer = null;
    b.title = T.copy;
    function flash(state, msg) {
      b.setAttribute('data-state', state);
      b.title = msg;
      say(msg);
      clearTimeout(timer);
      timer = setTimeout(function () { b.removeAttribute('data-state'); b.title = T.copy; }, 1500);
    }
    b.addEventListener('click', function () {
      var node = document.getElementById(b.getAttribute('data-for'));
      if (!node) { return; }
      var text = node.textContent;
      function fallback() {
        var done = false;
        try { selectNode(node); done = document.execCommand('copy'); } catch (e) { done = false; }
        if (done) { flash('done', T.okMsg); } else { flash('picked', T.pickMsg); }
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(function () { flash('done', T.okMsg); }, fallback);
      } else {
        fallback();
      }
    });
  });

  // 언어 전환 링크: 고른 언어를 이 브라우저(localStorage)에만 저장한다. 저장이 막혀 있으면 ?lang= 을 붙여 자동 선택이 되돌리지 않게 한다.
  [].slice.call(document.querySelectorAll('a[hreflang]')).forEach(function (a) {
    a.addEventListener('click', function () {
      var lg = a.getAttribute('hreflang');
      try { localStorage.setItem('wask.lang', lg); } catch (e) { a.setAttribute('href', a.getAttribute('href').split('?')[0] + '?lang=' + lg); }
    });
  });

  // 소개 카드 슬라이드: 버튼, 점, 좌우 방향키로 넘기고, 5초마다 자동으로 넘어간다. 마우스를 올리거나 초점이 있으면 멈추고, 한 번 직접 넘기면 자동 넘김을 끈다.
  // 움직임 줄이기 설정이면 자동 넘김을 켜지 않는다. 스크립트가 꺼져 있으면 4장이 세로로 이어진다.
  var slider = document.querySelector('.slider');
  if (slider) {
    var slides = [].slice.call(slider.querySelectorAll('.slide')), ctl = slider.querySelector('.slider-ctl'),
        dotBox = slider.querySelector('.slider-dots'), cur = 0, timer = 0, auto = !matchMedia('(prefers-reduced-motion: reduce)').matches, hold = false;
    var dots = slides.map(function (_, i) {
      var d = document.createElement('button');
      d.type = 'button'; d.className = 'slider-dot'; d.setAttribute('aria-label', (i + 1) + '/' + slides.length);
      d.addEventListener('click', function () { auto = false; show(i); });
      dotBox.appendChild(d);
      return d;
    });
    var show = function (i) {
      cur = (i + slides.length) % slides.length;
      slides.forEach(function (s, k) { s.classList.toggle('cur', k === cur); s.setAttribute('aria-hidden', k === cur ? 'false' : 'true'); });
      dots.forEach(function (d, k) { d.setAttribute('aria-current', k === cur ? 'true' : 'false'); });
    };
    var tick = function () { if (auto && !hold && !document.hidden) { show(cur + 1); } };
    slider.classList.add('on'); ctl.hidden = false; show(0);
    slider.querySelector('.slider-prev').addEventListener('click', function () { auto = false; show(cur - 1); });
    slider.querySelector('.slider-next').addEventListener('click', function () { auto = false; show(cur + 1); });
    slider.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowLeft') { auto = false; show(cur - 1); } else if (e.key === 'ArrowRight') { auto = false; show(cur + 1); }
    });
    ['mouseenter', 'focusin'].forEach(function (n) { slider.addEventListener(n, function () { hold = true; }); });
    ['mouseleave', 'focusout'].forEach(function (n) { slider.addEventListener(n, function () { hold = false; }); });
    timer = setInterval(tick, 5000);
  }

  // 개발자 이메일은 스팸 수집을 피하려고 페이지 원문에 통째로 두지 않고 여기서 조립한다(스크립트가 꺼져 있으면 noscript 의 GitHub Issues 링크).
  var mail = document.getElementById('mail');
  if (mail) {
    var addr = ['whyj', 'park'].join('.') + String.fromCharCode(64) + ['gmail', 'com'].join('.');
    var a = document.createElement('a');
    a.href = 'mailto:' + addr;
    a.textContent = addr;
    while (mail.firstChild) { mail.removeChild(mail.firstChild); }
    mail.appendChild(a);
  }
})();
