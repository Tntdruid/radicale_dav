<?php
// Shared look of the user and admin page, modelled on the Evolution skin.
?>
<style>
  /* Look of the Evolution skin. The --ui-* values are copied from the panel by
     the script below, so the page follows the colors of every installation. */
  /* The wrapper of the panel shrinks or grows with its content, which would
     widen the whole page as soon as a long text is opened. */
  #iframe-container { width: 100%; min-width: 0; }
  .rd-page { box-sizing: border-box; width: 100%; max-width: 980px; margin: 0 auto; padding: 16px; font-family: var(--rd-font, Montserrat, "Segoe UI", sans-serif); font-size: 12px; line-height: 1.67; color: #34383c; text-align: left;
    --rd-primary: rgb(var(--ui-primary-600, 37 99 235)); --rd-primary-hover: rgb(var(--ui-primary-700, 29 78 216)); --rd-line: #e5e7eb; --rd-zebra: #f9fafb; --rd-muted: #4b5563; --rd-bg: #fff; }
  .rd-page * { box-sizing: border-box; }
  .rd-page h2 { margin: 0 0 12px; padding-bottom: 8px; border-bottom: 1px solid var(--rd-line); font-size: 24px; font-weight: 500; line-height: 1.35; }
  .rd-page h3 { margin: 28px 0 4px; font-size: 16px; font-weight: 500; }
  .rd-page p { margin: 6px 0; }
  /* Running text is larger than table data, on the user and the admin page alike. */
  .rd-page p, .rd-page li { font-size: 14px; }
  .rd-page p code, .rd-page li code { font-size: 13px; }
  .rd-page .rd-hint p { font-size: inherit; }
  .rd-page.rd-admin { padding-bottom: 32px; }
  .rd-page .rd-toolbar { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; justify-content: space-between; margin: 16px 0 12px; }
  .rd-page label { display: block; margin-bottom: 4px; font-weight: 700; color: var(--rd-muted); }
  .rd-page select, .rd-page input { height: 36px; min-width: 360px; max-width: 100%; padding: 0 10px; border: 1px solid var(--rd-line); border-radius: 4px; background: var(--rd-bg); color: inherit; font: inherit; font-size: 14px; }
  .rd-page select:focus, .rd-page input:focus { outline: 2px solid var(--rd-primary); outline-offset: -1px; }
  .rd-page .rd-btn { display: inline-block; padding: 6px 14px; border: 1px solid var(--rd-primary); border-radius: 4px; background: var(--rd-primary); color: #fff; font: inherit; font-weight: 500; text-transform: uppercase; text-decoration: none; cursor: pointer; }
  .rd-page .rd-btn:hover { background: var(--rd-primary-hover); border-color: var(--rd-primary-hover); }
  .rd-page .rd-btn.rd-light { background: transparent; color: var(--rd-primary); text-transform: none; padding: 3px 12px; }
  .rd-page .rd-btn.rd-light:hover { background: var(--rd-primary); color: #fff; }
  .rd-page .rd-muted { color: var(--rd-muted); }
  /* Status pills: white symbol disc on a colored gradient */
  .rd-page .rd-badge { display: inline-flex; align-items: center; gap: 5px; padding: 1px 9px 1px 2px; font-size: 11px; line-height: 16px; border-radius: 999px; color: #fff; font-weight: 700; white-space: nowrap; box-shadow: 0 1px 2px rgba(0, 0, 0, .16); }
  .rd-page .rd-badge::before { content: ""; flex: none; width: 13px; height: 13px; border-radius: 50%; background: #fff center / 9px 9px no-repeat; }
  .rd-page .rd-ok { background: linear-gradient(180deg, #27b45a, #178a40); }
  .rd-page .rd-ok::before { background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12'%3E%3Cpath d='M2 6.4l2.7 2.7L10 3.6' fill='none' stroke='%23178a40' stroke-width='2.2' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E"); }
  .rd-page .rd-fail { background: linear-gradient(180deg, #e0463b, #b3261e); }
  .rd-page .rd-fail::before { background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12'%3E%3Cpath d='M3 3l6 6M9 3l-6 6' fill='none' stroke='%23b3261e' stroke-width='2.2' stroke-linecap='round'/%3E%3C/svg%3E"); }
  .rd-page .rd-warn { background: linear-gradient(180deg, #f0a421, #cf8200); }
  .rd-page .rd-warn::before { background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12'%3E%3Cpath d='M6 2.4v4.4M6 9.4v.2' fill='none' stroke='%23cf8200' stroke-width='2.2' stroke-linecap='round'/%3E%3C/svg%3E"); }
  .rd-page td.rd-state { width: 1%; }
  /* Radicale status: badge on the left, what was checked on the right */
  .rd-page .rd-status { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; justify-content: space-between; padding: 10px 14px; border: 1px solid var(--rd-line); border-radius: 4px; }
  .rd-page .rd-probe { display: inline-flex; align-items: stretch; border: 1px solid var(--rd-line); border-radius: 4px; overflow: hidden; white-space: nowrap; }
  .rd-page .rd-probe span { padding: 3px 10px; background: var(--rd-zebra); border-right: 1px solid var(--rd-line); color: var(--rd-muted); font-weight: 700; }
  .rd-page .rd-probe code { padding: 3px 10px; background: var(--rd-bg); }
  .rd-page a:not(.rd-btn) { color: var(--rd-primary); }
  .rd-page pre { padding: 10px 14px; border: 1px solid var(--rd-line); border-radius: 4px; background: var(--rd-zebra); overflow: auto; }
  .rd-page .rd-actions { display: flex; flex-wrap: wrap; gap: 5px; }
  .rd-page .rd-hint { margin-top: 12px; padding: 34px 20px; border: 1px dashed var(--rd-line); border-radius: 4px; background: var(--rd-zebra); text-align: center; font-size: 17px; font-weight: 500; line-height: 1.5; }
  .rd-page .rd-hint .rd-btn { margin-top: 10px; font-size: 13px; padding: 8px 20px; }
  /* display rules above would otherwise override the hidden attribute */
  .rd-page [hidden] { display: none !important; }
  .rd-page table { width: 100%; border-collapse: separate; border-spacing: 0; border: 1px solid var(--rd-line); border-radius: 4px; }
  .rd-page td { padding: 8px 14px; vertical-align: middle; border-top: 1px solid var(--rd-line); }
  .rd-page tr:first-child td { border-top: 0; }
  .rd-page tr:nth-child(even) td { background: var(--rd-zebra); }
  .rd-page td:first-child { width: 160px; font-weight: 700; color: var(--rd-muted); white-space: nowrap; }
  .rd-page .rd-copy { width: 1%; text-align: right; white-space: nowrap; }
  .rd-page code { font-family: Consolas, Menlo, monospace; font-size: 12px; word-break: break-all; }
  .rd-page details { margin: 8px 0; border: 1px solid var(--rd-line); border-radius: 4px; }
  .rd-page summary { padding: 9px 14px; cursor: pointer; font-weight: 700; color: var(--rd-muted); }
  .rd-page details[open] summary { border-bottom: 1px solid var(--rd-line); }
  .rd-page details > p, .rd-page details > ol { margin: 10px 14px; }
  .rd-page details > ol { padding-left: 18px; }
  :root[data-mode="dark"] body { background: #18181b; }
  :root[data-mode="dark"] .rd-page { color: #e4e4e7; --rd-line: #3f3f46; --rd-zebra: #27272a; --rd-muted: #a1a1aa; --rd-bg: #18181b; }
  @media (max-width: 640px) {
    .rd-page select, .rd-page input { min-width: 0; width: 100%; }
    .rd-page td { display: block; width: auto !important; text-align: left !important; border-top: 0; }
  }
</style>
<script>
  // The page runs in a frame of the panel (same origin): take over its theme.
  (function () {
    try {
      var panel = window.parent.document;
      if (panel === document) {
        return;
      }
      var from = panel.documentElement;
      var to   = document.documentElement;
      for (var i = 0; i < from.style.length; i++) {
        if (from.style[i].indexOf('--ui-') === 0) {
          to.style.setProperty(from.style[i], from.style.getPropertyValue(from.style[i]));
        }
      }
      if (from.getAttribute('data-mode')) {
        to.setAttribute('data-mode', from.getAttribute('data-mode'));
      }
      to.style.setProperty('--rd-font', window.parent.getComputedStyle(panel.body).fontFamily);
      var faces = document.createElement('style');
      Array.prototype.forEach.call(panel.styleSheets, function (sheet) {
        Array.prototype.forEach.call(sheet.cssRules, function (rule) {
          if (rule.type === CSSRule.FONT_FACE_RULE) {
            faces.textContent += rule.cssText;
          }
        });
      });
      document.head.appendChild(faces);
    } catch (e) {
      // No access to the panel: the fallback values above apply.
    }
  }());
</script>
