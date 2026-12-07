/*
 * SaaSGuard client-side behavior.
 *
 * - Checks forms in the browser before they are sent, for instant feedback.
 *   The server validates everything again (see validation.py), because browser
 *   checks can be bypassed.
 * - Live search and filtering of the applications table.
 * - Mobile menu, confirm-before-delete, copy-to-clipboard, loading states.
 *
 * This file never calls an outside service. Every request goes to our own Flask server.
 */
(function () {
  "use strict";

  // ---------------------------------------------------------------- mobile menu
  const toggle = document.querySelector("[data-nav-toggle]");
  const nav = document.querySelector("[data-nav]");
  if (toggle && nav) {
    toggle.addEventListener("click", function () {
      const open = nav.classList.toggle("open");
      toggle.setAttribute("aria-expanded", String(open));
    });
  }

  // ---------------------------------------------------------------- dismiss flash messages
  document.querySelectorAll("[data-dismiss]").forEach(function (btn) {
    btn.addEventListener("click", function () { btn.closest(".flash").remove(); });
  });

  // ---------------------------------------------------------------- form validation
  function todayISO() {
    const d = new Date();
    d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
    return d.toISOString().slice(0, 10);
  }

  function labelFor(input) {
    const label = document.querySelector('label[for="' + input.id + '"]');
    return label ? label.textContent.replace("*", "").trim() : input.name;
  }

  function setError(form, input, message) {
    const field = input.closest(".field");
    const slot = form.querySelector('[data-error-for="' + input.name + '"]');
    if (field) field.classList.toggle("has-error", Boolean(message));
    if (slot) slot.textContent = message || "";
  }

  // Returns an error message for one input, or "" if it is valid.
  function checkInput(form, input) {
    const value = input.value.trim();
    const name = labelFor(input);

    // Hidden sections (e.g. SOC 2 date when the box is unchecked) are not checked.
    if (input.closest("[hidden]")) return "";

    const requiredIf = input.dataset.requiredIf;
    const isRequired = input.required ||
      (requiredIf && form.querySelector('[name="' + requiredIf + '"]').checked);
    const requiredWith = input.dataset.requiredWith;
    if (requiredWith && form.querySelector('[name="' + requiredWith + '"]').value && !value) {
      return "Name the certificate so the alert email makes sense.";
    }
    if (isRequired && !value) return name + " is required.";
    if (!value) return "";

    if (input.type === "number") {
      const num = Number(value);
      if (Number.isNaN(num)) return name + " must be a number.";
      if (input.min !== "" && num < Number(input.min)) return name + " must be at least " + input.min + ".";
      if (input.max !== "" && num > Number(input.max)) return name + " must be " + Number(input.max).toLocaleString() + " or less.";
      if (input.step === "1" && !Number.isInteger(num)) return name + " must be a whole number.";
    }
    if (input.type === "date") {
      if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return name + " must be a valid date.";
      if ("notFuture" in input.dataset && value > todayISO()) return name + " cannot be in the future.";
      if ("notPast" in input.dataset && value < todayISO()) return name + " cannot be in the past.";
      const afterName = input.dataset.after;
      if (afterName) {
        const other = form.querySelector('[name="' + afterName + '"]').value;
        if (other && value <= other) return name + " must be after the earliest date.";
      }
    }
    if (input.maxLength > 0 && value.length > input.maxLength) {
      return name + " must be " + input.maxLength + " characters or fewer.";
    }
    return "";
  }

  document.querySelectorAll("form[data-validate]").forEach(function (form) {
    const inputs = form.querySelectorAll("input:not([type=hidden]):not([type=checkbox]), select, textarea");
    const summary = form.querySelector("[data-form-summary]");

    // Re-check a field as soon as the user leaves it.
    inputs.forEach(function (input) {
      input.addEventListener("blur", function () { setError(form, input, checkInput(form, input)); });
    });

    form.addEventListener("submit", function (event) {
      let firstBad = null;
      let count = 0;
      inputs.forEach(function (input) {
        const message = checkInput(form, input);
        setError(form, input, message);
        if (message) { count += 1; if (!firstBad) firstBad = input; }
      });
      if (count > 0) {
        event.preventDefault();              // stop the form from being sent
        if (summary) {
          summary.hidden = false;
          summary.textContent = "Please fix " + count + " field" + (count > 1 ? "s" : "") + " before saving.";
        }
        firstBad.focus();
      }
    });
  });

  // ---------------------------------------------------------------- show SOC 2 date only when checked
  document.querySelectorAll("[data-toggle-target]").forEach(function (box) {
    const target = document.querySelector(box.dataset.toggleTarget);
    function sync() { target.hidden = !box.checked; }
    box.addEventListener("change", sync);
    sync();
  });

  // ---------------------------------------------------------------- character counter
  document.querySelectorAll("[data-counter]").forEach(function (area) {
    const out = document.querySelector('[data-counter-for="' + area.id + '"]');
    function update() { out.textContent = area.value.length + " / " + area.maxLength; }
    area.addEventListener("input", update);
    update();
  });

  // ---------------------------------------------------------------- table search + filter
  document.querySelectorAll("[data-table-search]").forEach(function (search) {
    const table = document.querySelector(search.dataset.tableSearch);
    const filter = document.querySelector('[data-table-filter="' + search.dataset.tableSearch + '"]');
    const empty = document.querySelector("[data-no-results]");
    const rows = table.querySelectorAll("tbody tr[data-search]");

    function apply() {
      const term = search.value.trim().toLowerCase();
      const rating = filter ? filter.value : "";
      let shown = 0;
      rows.forEach(function (row) {
        const match = row.dataset.search.includes(term) && (!rating || row.dataset.rating === rating);
        row.hidden = !match;
        if (match) shown += 1;
      });
      if (empty) empty.hidden = shown !== 0;
    }
    search.addEventListener("input", apply);
    if (filter) filter.addEventListener("change", apply);
  });

  // ---------------------------------------------------------------- confirm before destructive actions
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });

  // ---------------------------------------------------------------- loading state for slow actions (AI, email)
  document.querySelectorAll("form[data-loading]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (event.defaultPrevented) return;
      const button = form.querySelector("button[type=submit]");
      if (!button) return;
      // Wait one tick so the browser still includes the button in the submission.
      setTimeout(function () {
        button.disabled = true;
        button.textContent = button.dataset.loadingText || "Working…";
      }, 0);
    });
  });

  // ---------------------------------------------------------------- copy to clipboard
  document.querySelectorAll("[data-copy-target]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const text = document.querySelector(btn.dataset.copyTarget).textContent;
      navigator.clipboard.writeText(text).then(function () {
        const original = btn.textContent;
        btn.textContent = "Copied!";
        setTimeout(function () { btn.textContent = original; }, 1500);
      });
    });
  });
})();
