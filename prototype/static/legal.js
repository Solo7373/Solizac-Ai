/* Solizac legal pages: language switch, saved theme and nothing else. */
"use strict";

(function () {
  const saved = localStorage.getItem("solizac.lang");
  let lang = saved === "fr" ? "fr" : "en";

  function paint() {
    document.documentElement.lang = lang;
    document.querySelectorAll("[data-lang-block]").forEach((block) => {
      block.classList.toggle("active", block.dataset.langBlock === lang);
    });
    document.querySelectorAll("[data-legal-lang]").forEach((button) => {
      button.classList.toggle("active", button.dataset.legalLang === lang);
    });
    const back = document.querySelector("[data-legal-back]");
    if (back) {
      back.textContent = lang === "fr" ? "← Retour à Solizac" : "← Back to Solizac";
    }
    localStorage.setItem("solizac.lang", lang);
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("[data-legal-lang]").forEach((button) => {
      button.addEventListener("click", () => {
        lang = button.dataset.legalLang === "fr" ? "fr" : "en";
        paint();
      });
    });
    paint();
  });
})();
