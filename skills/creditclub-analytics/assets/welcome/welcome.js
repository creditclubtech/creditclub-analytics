"use strict";
const byId = (id) => document.getElementById(id);
const pages = [...document.querySelectorAll("article")];
const links = [...document.querySelectorAll(".links a")];
const feedback = byId("feedback");
const field = byId("manual");
const response = byId("copy-response");
let request = 0;
function resetFeedback() {
  request++;
  if (response.parentElement !== byId("content").parentElement)
    byId("content").after(response);
  field.hidden = true;
  field.value = "";
  feedback.textContent = "";
  feedback.classList.remove("blocked");
  document
    .querySelectorAll(".copy")
    .forEach((button) => button.classList.remove("done", "manual-needed"));
}
const starter = byId("starter");
if (starter) {
  const steps = [...starter.querySelectorAll(".steps li")];
  const stepSwitch = byId("step-switch");
  const backStep = byId("step-back");
  const nextStep = byId("step-next");
  const stepArrows = starter.querySelector(".step-arrows");
  let stepIndex = 0;
  function showSteps(index, all = false) {
    if (index < 0 || index >= steps.length) return;
    if (starter.contains(response)) resetFeedback();
    stepIndex = index;
    starter.classList.toggle("single", !all);
    steps.forEach((step, i) => {
      step.hidden = !all && index !== i;
    });
    starter.querySelector(".starter-return").hidden =
      !all && index !== steps.length - 1;
    stepSwitch.textContent = all ? "По одному шагу" : "Показать все шаги";
    stepSwitch.setAttribute("aria-expanded", String(all));
    stepArrows.hidden = all;
    const focused = document.activeElement;
    backStep.disabled = index === 0;
    nextStep.disabled = index === steps.length - 1;
    starter.querySelector(".step-count").textContent =
      index + 1 + " из " + steps.length;
    if (
      !all &&
      (focused === backStep || focused === nextStep) &&
      focused.disabled
    ) {
      (focused === nextStep ? backStep : nextStep).focus({
        preventScroll: true,
      });
    }
  }
  backStep.addEventListener("click", () => showSteps(stepIndex - 1));
  nextStep.addEventListener("click", () => showSteps(stepIndex + 1));
  stepSwitch.addEventListener("click", () =>
    showSteps(stepIndex, !stepArrows.hidden),
  );
  stepArrows.addEventListener("keydown", (event) => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey)
      return;
    const targets = {
      ArrowLeft: stepIndex - 1,
      ArrowRight: stepIndex + 1,
      Home: 0,
      End: steps.length - 1,
    };
    if (Object.hasOwn(targets, event.key)) {
      event.preventDefault();
      showSteps(targets[event.key]);
    }
  });
  showSteps(0);
  starter.querySelector(".step-controls").hidden = false;
}
function openSection(id) {
  resetFeedback();
  const current = pages.find((page) => page.id === id) || pages[0];
  for (const a of links) {
    if (a.hash === "#" + current.id) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  for (const page of pages) page.hidden = page !== current;
  byId("welcome").hidden = false;
  byId("content").hidden = false;
}
function route(id, replace = false) {
  openSection(id);
  const target = id ? "#" + id : location.href.split("#")[0];
  try {
    if (replace) history.replaceState(null, "", target);
    else if (location.hash !== target) history.pushState(null, "", target);
  } catch {
    if (location.hash.slice(1) !== id) location.hash = id;
  }
}
for (const [i, a] of links.entries()) {
  a.addEventListener("click", (event) => {
    if (
      event.ctrlKey ||
      event.metaKey ||
      event.shiftKey ||
      event.altKey ||
      event.button !== 0
    )
      return;
    event.preventDefault();
    route(a.hash.slice(1));
  });
  a.addEventListener("keydown", (event) => {
    const jump = {
      ArrowRight: i + 1,
      ArrowLeft: i - 1,
      Home: 0,
      End: links.length - 1,
    };
    if (event.altKey || event.ctrlKey || event.metaKey || !(event.key in jump))
      return;
    event.preventDefault();
    const next = links[(jump[event.key] + links.length) % links.length];
    next.focus({ preventScroll: true });
    route(next.hash.slice(1));
  });
}
function readLocation() {
  if (location.hash === "#features") route("guide", true);
  else
    openSection(
      location.hash.slice(1) || document.documentElement.dataset.section,
    );
}
window.addEventListener("popstate", readLocation);
window.addEventListener("hashchange", readLocation);
for (const topic of document.querySelectorAll(".guide details")) {
  topic.addEventListener("toggle", () => {
    if (!topic.open && topic.contains(response)) resetFeedback();
  });
}
for (const button of document.querySelectorAll(".copy")) {
  button.addEventListener("click", async () => {
    resetFeedback();
    const example = button.closest(".example");
    if (example) example.append(response);
    const pending = request;
    const phrase = button.querySelector(".phrase").textContent;
    try {
      await navigator.clipboard.writeText(phrase);
      if (pending !== request) return;
      button.classList.add("done");
      feedback.textContent = "Скопировано. Вставьте в чат.";
    } catch {
      if (pending !== request) return;
      button.classList.add("manual-needed");
      feedback.classList.add("blocked");
      feedback.textContent = "Скопируйте выделенный запрос.";
      field.hidden = false;
      field.value = phrase;
      field.focus();
      field.select();
    }
  });
}
readLocation();
document.documentElement.classList.add("js");
