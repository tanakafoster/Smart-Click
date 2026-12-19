// Smart Click Media — site interactions
(function () {
  var WA_NUMBER = "263771269979";
  var EMAIL = "info@smartclick.co.zw";
  var MOBILE = "(max-width: 1100px)";

  function track(name, params) {
    if (typeof window.gtag === "function") window.gtag("event", name, params || {});
  }

  // Some older phone browsers have no NodeList.forEach, so lists are looped this way
  function each(list, fn) {
    Array.prototype.forEach.call(list, fn);
  }

  // Reveal on scroll (the html.js class is added in <head>, so content is visible without JavaScript).
  // This runs first, then adds html.js-ok. If it never gets that far (the file fails to load, or an old
  // browser stops on an error), the script in <head> adds html.js-all, which shows every section.
  var items = document.querySelectorAll(".reveal");
  if ("IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (entries) {
      each(entries, function (en) {
        // intersectionRatio covers early versions of IntersectionObserver that had no isIntersecting
        if (en.isIntersecting || en.intersectionRatio > 0) { en.target.classList.add("in"); io.unobserve(en.target); }
      });
    }, { threshold: 0.08, rootMargin: "0px 0px -40px 0px" });
    each(items, function (el) { io.observe(el); });
  } else {
    each(items, function (el) { el.classList.add("in"); });
  }
  document.documentElement.className += " js-ok";

  // Mobile menu
  var header = document.querySelector(".site-header");
  var toggle = document.querySelector(".menu-toggle");
  if (toggle && header) {
    // Fit the open menu to the screen below the floating nav bar (the top bar can push it down)
    var links = header.querySelector(".nav-links");
    var bar = header.querySelector(".nav");
    var fitMenu = function () {
      if (links && bar && header.classList.contains("nav-open")) links.style.maxHeight = Math.max(200, window.innerHeight - bar.getBoundingClientRect().bottom - 24) + "px";
    };
    toggle.addEventListener("click", function (e) {
      var open = header.classList.toggle("nav-open");
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
      toggle.setAttribute("aria-label", open ? "Close menu" : "Open menu");
      fitMenu();
      // The menu links come before this button in the page, so keyboard users (no mouse click) go to the first one
      if (open && !e.detail && links) links.querySelector("a").focus();
    });
    // Escape closes the menu and puts focus back on the button
    header.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && header.classList.contains("nav-open")) { toggle.click(); toggle.focus(); }
    });
    // Tabbing out of the header closes the menu, so it never covers the next focused item on the page
    header.addEventListener("focusout", function (e) {
      if (header.classList.contains("nav-open") && e.relatedTarget && !header.contains(e.relatedTarget)) toggle.click();
    });
    window.addEventListener("resize", fitMenu);
  }
  // Dropdowns open on first tap on small screens
  each(document.querySelectorAll(".has-mega > a"), function (link) {
    link.addEventListener("click", function (e) {
      if (window.matchMedia(MOBILE).matches) {
        var li = link.parentElement;
        if (!li.classList.contains("open")) {
          e.preventDefault();
          li.classList.add("open");
        }
      }
    });
  });

  // Escape hides an open dropdown on desktop without moving the pointer; it shows again on the next hover or focus
  var megas = document.querySelectorAll(".has-mega");
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Escape" || window.matchMedia(MOBILE).matches) return;
    each(megas, function (li) {
      if (!li.matches(":hover, :focus-within")) return;
      li.classList.add("mega-off");
      if (li.contains(document.activeElement)) li.firstElementChild.focus();
    });
  });
  each(megas, function (li) {
    li.addEventListener("focusout", function (e) { if (!li.contains(e.relatedTarget)) li.classList.remove("mega-off"); });
    li.addEventListener("mouseleave", function () { li.classList.remove("mega-off"); });
  });

  // Footer year
  var y = document.getElementById("year");
  if (y) y.textContent = new Date().getFullYear();

  // Analytics events for contact clicks (only fire if Google Analytics is switched on)
  document.addEventListener("click", function (e) {
    var a = e.target.closest ? e.target.closest("a[href]") : null;
    if (!a) return;
    var href = a.getAttribute("href");
    if (href.indexOf("https://wa.me/") === 0) track("whatsapp_click", { link_url: href });
    else if (href.indexOf("tel:") === 0) track("phone_click", { link_url: href });
    else if (href.indexOf("mailto:") === 0) track("email_click", { link_url: href });
  });

  // Contact form: opens WhatsApp or email with the details filled in (no server needed).
  // Without this script the form still works: the browser checks the required fields itself and
  // its own action opens the visitor's email app with the details in the message.
  each(document.querySelectorAll("form[data-contact-form]"), function (form) {
    var channel = "whatsapp";
    form.noValidate = true; // the checks below replace the browser's own, with clearer messages
    each(form.querySelectorAll('button[type="submit"]'), function (b) {
      b.addEventListener("click", function () { channel = b.value || "whatsapp"; });
    });
    form.addEventListener("submit", function (e) {
      var firstBad = null;
      each(form.querySelectorAll("[required]"), function (f) {
        var bad = !f.value.trim() || (f.type === "email" && f.value && !/^\S+@\S+\.\S+$/.test(f.value));
        f.setAttribute("aria-invalid", bad ? "true" : "false");
        if (bad && !firstBad) firstBad = f;
      });
      var email = form.querySelector('input[type="email"]');
      if (email && email.value && !/^\S+@\S+\.\S+$/.test(email.value)) {
        email.setAttribute("aria-invalid", "true");
        if (!firstBad) firstBad = email;
      }
      if (firstBad) { e.preventDefault(); firstBad.focus(); if (form.reportValidity) form.reportValidity(); return; }

      // Older browsers can't read the form this way, so they send it with the form's own email action
      if (!window.FormData || !FormData.prototype.forEach) return;
      var data = new FormData(form);
      var lines = ["Hi Smart Click Media, I'd like to enquire about your services."];
      data.forEach(function (value, key) {
        if (key === "services" || !String(value).trim()) return;
        var field = form.querySelector('[name="' + key + '"]');
        lines.push((field && field.dataset.label ? field.dataset.label : key) + ": " + value);
      });
      var services = data.getAll("services");
      if (services.length) lines.push("Services: " + services.join(", "));
      var text = lines.join("\n");
      var url = channel === "email"
        ? "mailto:" + EMAIL + "?subject=" + encodeURIComponent("Website enquiry") + "&body=" + encodeURIComponent(text)
        : "https://wa.me/" + WA_NUMBER + "?text=" + encodeURIComponent(text);
      // Only stop the form's own action once the message is ready, so an error above still lets it send
      e.preventDefault();
      track("generate_lead", { method: channel });
      if (channel === "email") window.location.href = url;
      else window.open(url, "_blank", "noopener");
      var ok = form.querySelector(".form-success");
      if (ok) ok.hidden = false;
    });
  });
})();
