/*
 * TapJury observation script (tapjury/web/snapshot.js).
 *
 * Derived from browser-use/jev-ultrafast (https://github.com/browser-use/jev-ultrafast)
 *   file: jev_ultrafast/snapshot.js
 *   commit: 86e0096bf086cc327dccfc365e6cf06af38ac7e6 (2026-11-30)
 * The visibility check, safe-input filter, accessible-name resolution and
 * role inference are ported from that file. TapJury changes:
 *   * one element per node, with observation-local ids e1..eN in DOM order;
 *   * roles normalized to the TapJury contract set
 *     {button, link, textbox, combobox, checkbox, radio, option, menuitem, tab, other};
 *   * visible text capped at 8000 characters;
 *   * live node references kept in window.__tapjuryObs.nodes so the Python
 *     side only ever acts on a node from the latest real observation;
 *   * upstream agent payload (marker/page_key/guards/scroll actions) removed.
 * Read-only: this script never mutates the page.
 *
 * Upstream license (MIT) — retained as required:
 *
 * MIT License
 *
 * Copyright (c) 2026 Browser Use
 *
 * Permission is hereby granted, free of charge, to any person obtaining a copy
 * of this software and associated documentation files (the "Software"), to deal
 * in the Software without restriction, including without limitation the rights
 * to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
 * copies of the Software, and to permit persons to whom the Software is
 * furnished to do so, subject to the following conditions:
 *
 * The above copyright notice and this permission notice shall be included in all
 * copies or substantial portions of the Software.
 *
 * THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
 * IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
 * FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
 * AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
 * LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
 * OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
 * SOFTWARE.
 */
(() => {
  if (!document.body) return null;

  const TEXT_LIMIT = 8000;
  const ELEMENT_LIMIT = 250;
  const ROLE_NAMES = ['button', 'link', 'checkbox', 'radio', 'switch', 'tab',
    'menuitem', 'menuitemradio', 'menuitemcheckbox', 'option', 'gridcell',
    'combobox', 'textbox', 'searchbox', 'spinbutton'];
  const ROLE_MAP = {
    button: 'button', link: 'link', checkbox: 'checkbox', radio: 'radio',
    switch: 'checkbox', tab: 'tab', menuitem: 'menuitem',
    menuitemradio: 'menuitem', menuitemcheckbox: 'menuitem', option: 'option',
    gridcell: 'other', combobox: 'combobox', textbox: 'textbox',
    searchbox: 'textbox', spinbutton: 'textbox',
  };
  // Same selector family as upstream snapshot.js.
  const selector = 'a[href],button,input,textarea,select,summary,' +
    '[contenteditable]:not([contenteditable="false"]),' +
    ROLE_NAMES.map(role => '[role="' + role + '"]').join(',');

  const clean = value => String(value || '').replace(/\s+/g, ' ').trim().slice(0, 300);
  const safe = e => !['password', 'file', 'hidden'].includes((e.type || '').toLowerCase());
  const visible = e => !e.closest('[aria-hidden="true"],[inert]') &&
    (typeof e.checkVisibility !== 'function' ||
      e.checkVisibility({checkOpacity: true, checkVisibilityCSS: true}));

  // Upstream accessible-name order: aria-labelledby, aria-label, labels,
  // button input value, alt, visible child text, title, placeholder.
  // Inputs and textareas skip child text (their content is a value, not a label).
  const name = (e, seen = new Set()) => {
    if (!e || seen.has(e)) return '';
    seen.add(e);
    const referenced = (e.getAttribute('aria-labelledby') || '').split(/\s+/)
      .map(id => name(document.getElementById(id), seen)).filter(Boolean).join(' ');
    if (clean(referenced)) return clean(referenced);
    const aria = e.getAttribute('aria-label');
    if (clean(aria)) return clean(aria);
    const labels = [...(e.labels || [])].map(l => name(l, seen)).filter(Boolean).join(' ');
    if (clean(labels)) return clean(labels);
    const type = (e.type || '').toLowerCase();
    if (['button', 'submit', 'reset'].includes(type) && clean(e.value)) return clean(e.value);
    const alt = e.getAttribute('alt');
    if (clean(alt)) return clean(alt);
    if (e.tagName !== 'INPUT' && e.tagName !== 'TEXTAREA') {
      const child = [...e.childNodes].map(n => n.nodeType === 3 ? n.textContent :
        n.nodeType === 1 && n.getAttribute('aria-hidden') !== 'true' ? name(n, seen) : '').join(' ');
      if (clean(child)) return clean(child);
    }
    const title = e.getAttribute('title');
    if (clean(title)) return clean(title);
    const placeholder = e.getAttribute('placeholder');
    if (clean(placeholder)) return clean(placeholder);
    return '';
  };

  // Upstream role inference, normalized to the contract's role set.
  const role = e => {
    const explicit = (e.getAttribute('role') || '').trim().toLowerCase();
    if (ROLE_NAMES.includes(explicit)) return ROLE_MAP[explicit];
    if (e.tagName === 'BUTTON' || e.tagName === 'SUMMARY') return 'button';
    if (e.tagName === 'A') return 'link';
    if (e.tagName === 'SELECT') return 'combobox';
    if (e.tagName === 'TEXTAREA' || e.isContentEditable) return 'textbox';
    if (e.tagName === 'INPUT') {
      const type = (e.type || 'text').toLowerCase();
      if (['checkbox', 'radio'].includes(type)) return type;
      if (['button', 'submit', 'reset', 'image'].includes(type)) return 'button';
      if (['text', 'email', 'url', 'tel', 'search', 'number', 'password',
        'date', 'time', 'datetime-local', 'month', 'week'].includes(type)) return 'textbox';
      return 'other';
    }
    return 'other';
  };

  const valueOf = e => {
    if (e.tagName === 'INPUT') {
      const type = (e.type || 'text').toLowerCase();
      if (type === 'checkbox' || type === 'radio') return e.checked ? 'checked' : 'unchecked';
      return e.value === null || e.value === undefined ? '' : String(e.value);
    }
    if (e.tagName === 'TEXTAREA' || e.tagName === 'SELECT') {
      return e.value === null || e.value === undefined ? '' : String(e.value);
    }
    if (e.isContentEditable || e.hasAttribute('contenteditable')) {
      return String(e.innerText || e.textContent || '').trim().slice(0, 2000);
    }
    return '';
  };

  const nodes = [];
  const elements = [];
  for (const e of document.querySelectorAll(selector)) {
    if (nodes.length >= ELEMENT_LIMIT) break;
    if (!safe(e) || !visible(e)) continue;
    if (e.matches(':disabled') || e.closest('[aria-disabled="true"]')) continue;
    const r = e.getBoundingClientRect();
    const x = r.x + r.width / 2, y = r.y + r.height / 2;
    if (r.width <= 0 || r.height <= 0 || x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) continue;
    const explicit = (e.getAttribute('role') || '').trim().toLowerCase();
    // Same gridcell heuristic as upstream: a gridcell wrapping a button is noise.
    if (explicit === 'gridcell' && e.querySelector('button,[role="button"]')) continue;
    const rname = role(e);
    nodes.push(e);
    elements.push({
      id: 'e' + nodes.length,
      role: rname,
      name: name(e) || rname,
      value: valueOf(e),
      // Real CSS-pixel box at observation time (used for live failure geometry;
      // Element in the shared contract keeps only id/role/name/value).
      box: {x: r.x, y: r.y, width: r.width, height: r.height},
    });
  }

  // Visible on-screen text, same TreeWalker + rect intersection idea as upstream.
  const words = [];
  let length = 0;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const range = document.createRange();
  let node;
  while ((node = walker.nextNode()) && length < TEXT_LIMIT) {
    const value = node.textContent.trim();
    const parent = node.parentElement;
    if (!value || !parent || parent.closest('script,style,noscript,template')) continue;
    if (!visible(parent)) continue;
    range.selectNodeContents(node);
    const rect = range.getBoundingClientRect();
    if (rect.width > 0 && rect.height > 0 && rect.bottom > 0 && rect.top < innerHeight &&
        rect.right > 0 && rect.left < innerWidth) {
      words.push(value);
      length += value.length + 1;
    }
  }
  const text = words.join('\n').slice(0, TEXT_LIMIT);

  // Latest observation table; act-time resolution reads only these nodes.
  window.__tapjuryObs = {nodes: nodes};

  return {
    url: location.href,
    title: document.title,
    w: innerWidth,
    h: innerHeight,
    text: text,
    elements: elements,
    scroll: {y: scrollY, height: document.documentElement.scrollHeight},
  };
})()
