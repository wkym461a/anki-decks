// サイト（GitHub Pages）の動き。絞り込みと、問題の「答えを見る」。
(function () {
  // 絞り込み: 一覧の1件とスライドの data-k（名前など）に、入れた文字が含まれるものだけ残す
  var q = document.getElementById("st-q");
  if (q) {
    var items = [].slice.call(document.querySelectorAll("[data-k]"));
    var groups = [].slice.call(document.querySelectorAll(".st-grp"));
    var count = document.getElementById("st-n");
    q.addEventListener("input", function () {
      var t = q.value.trim().toLowerCase(), n = 0;
      items.forEach(function (e) {
        var hit = !t || e.getAttribute("data-k").indexOf(t) >= 0;
        e.hidden = !hit;
        if (hit && e.classList.contains("st-entry")) n++;
      });
      groups.forEach(function (g) { g.hidden = !g.querySelector("[data-k]:not([hidden])"); });
      count.textContent = t ? n + " 件" : "";
    });
  }

  // 問題: 選択肢を押すか「答えを見る」で、表面を裏面（答えと根拠のスライド）に替える。
  // 選んだ選択肢と並びは、カードの表面のスクリプトが残したものを、裏面のスクリプトが読む（Anki と同じ）。
  document.addEventListener("click", function (ev) {
    var el = ev.target.closest && ev.target.closest(".sq-front .x-choices li, .sq-show");
    if (!el) return;
    var entry = el.closest(".sq"), card = entry.querySelector(".card"), tpl = entry.querySelector("template");
    if (el.className.indexOf("sq-show") >= 0) {
      // 選ばずに見るとき: 表面の並びだけ引き継ぐ
      try {
        var order = [].map.call(entry.querySelectorAll(".x-choices li"), function (li) { return +li.getAttribute("data-i"); });
        sessionStorage.setItem("wh-exam", JSON.stringify({ id: entry.id, order: order, pick: -1 }));
      } catch (e) {}
    }
    card.innerHTML = "";
    card.appendChild(tpl.content.cloneNode(true));
    entry.classList.add("shown");
  });
})();
