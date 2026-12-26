"use strict";

function t(chinese, english) {
  return document.documentElement.lang === "en" ? english : chinese;
}

// Capture only marked template strings, before any filenames or other user
// data reach the DOM. Updating a text node preserves adjacent icons and inputs.
const translatePage = (() => {
  const labels = [];
  for (const el of document.querySelectorAll("[data-en]")) {
    const node = [...el.childNodes].find(n => n.nodeType === Node.TEXT_NODE && n.data.trim());
    const original = node.data;
    labels.push(() => { node.data = t(original, el.dataset.en); });
  }
  for (const name of ["title", "aria-label"]) {
    for (const el of document.querySelectorAll("[data-en-" + name + "]")) {
      const original = el.getAttribute(name);
      const english = el.getAttribute("data-en-" + name);
      labels.push(() => el.setAttribute(name, t(original, english)));
    }
  }
  return language => {
    document.documentElement.lang = language;
    for (const update of labels) update();
  };
})();
