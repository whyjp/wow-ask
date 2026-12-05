(function () {
  /* 언어 자동 선택(정적 페이지라 브라우저에서 판정한다). 우선순위: ?lang=ko|en > 전환 버튼으로 고른 저장값(wask.lang) > navigator.languages 의 첫 항목(ko 로 시작하면 한국어, 그 외와 판정 불가는 영어). 서버로 아무것도 보내지 않고 선택은 이 브라우저의 localStorage 에만 저장한다. */
  try {
    var cur = (document.documentElement.getAttribute('lang') || 'ko').slice(0, 2);
    var m = /[?&]lang=(ko|en)(?:&|$)/.exec(location.search);
    var pick = m ? m[1] : null;
    if (!pick) {
      var saved = null;
      try { saved = localStorage.getItem('wask.lang'); } catch (e) {}
      if (saved === 'ko' || saved === 'en') { pick = saved; }
    }
    if (!pick) {
      var list = (navigator.languages && navigator.languages.length) ? navigator.languages : [navigator.language || ''];
      var first = String(list[0] || '').toLowerCase();
      pick = (first === 'ko' || first.indexOf('ko-') === 0) ? 'ko' : 'en';   // 첫 항목이 ko 면 한국어, 그 외 모든 로케일과 판정 불가는 영어
    }
    if (pick === cur) { return; }
    // 두 언어 페이지는 섹션 id 와 단계 id 가 같아서 해시를 그대로 둔다.
    location.replace((pick === 'en' ? 'en/' : '../') + location.search + location.hash);
  } catch (e) {}
})();
