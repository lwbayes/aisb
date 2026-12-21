document.addEventListener("DOMContentLoaded", function () {
  if (window.katex) {
    document.querySelectorAll(".tex").forEach(function (el) {
      katex.render(el.textContent, el, {
        displayMode: el.classList.contains("display"),
        throwOnError: false,
      });
    });
  }
  if (window.mermaid) {
    mermaid.initialize({ startOnLoad: false, securityLevel: "strict", theme: "neutral" });
    mermaid.run({ querySelector: ".mermaid" });
  }
});
