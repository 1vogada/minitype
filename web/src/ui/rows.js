// A list of rows to pick from (ui/menu.py's Menu, for the browser): up / down
// or the mouse pick one, its help shows; left / right change its value, enter
// (or a click) uses it; a row's own key jumps straight to it.

//
// On a phone (rows given `ui`, a finger as the pointer) a row shows its help
// under it and its value as something to tap: `chips` to use straight away, a
// `toggle` as a switch, `options` in a sheet to pick from.

import { h, NAV } from "./dom.js";
import { isTouch } from "./softKeys.js";

export class RowList {
  /** items: [{key?, label, value?(), left?(), right?(), enter?(), help?, section?, warn?(),
   *   chips?: {values, get(), show(v), use(v)}, options?: {values, get(), show(v), set(v)}, toggle?()}] */
  constructor(items, { cursor = 0, onChange = null, onSelect = null, labelWidth = null, ui = null } = {}) {
    this.ui = ui && isTouch() ? ui : null;
    this.items = items;
    this.sel = Math.min(cursor, items.length - 1);
    this.onChange = onChange;        // after a value changed
    this.onSelect = onSelect;        // after the selection moved
    this.el = h("div.rows");
    this.labelWidth = labelWidth;
    this.render();
  }

  render() {
    this.el.replaceChildren();
    this.rowEls = [];
    let section = null;
    this.items.forEach((it, i) => {
      if (it.section && it.section !== section) {
        section = it.section;
        this.el.append(h("div.section-title", { "data-section": section }, it.sectionLabel ?? section));
      }
      const row = h("div.row", {
        on: {
          mouseenter: () => this.select(i),
          click: (e) => {
            if (e.target.closest(".arrow")) return;
            this.select(i);
            if (this.ui && (it.options || it.toggle)) return this.tap(row, it);
            this.use(i);
          },
        },
      });
      this.fill(row, it);
      this.rowEls.push(row);
      this.el.append(row);
    });
    this.select(this.sel, false);
  }

  /** A tapped setting: the switch flips, anything else opens its values. */
  async tap(row, it) {
    if (it.toggle) return this.change(row, it, 1);
    const { values, get, show, set } = it.options;
    const v = await this.ui.pick(it.label, values, get(), show);
    if (v === undefined || v === null) return;
    set(v);
    this.fill(row, it);
    this.onChange?.(it);
  }

  /** A row on a phone: label, help under it, the value on the right (chips below). */
  fillTouch(row, it) {
    const parts = [h("span.label", it.label)];
    const warn = it.warn?.();
    if (it.chips) {
      const { values, get, show, use } = it.chips;
      parts.push(h("span.chips", values.map((v) => h(`button.chip${v === get() ? ".on" : ""}`, {
        on: { click: (e) => { e.stopPropagation(); use(v); } },
      }, show(v)))));
    } else if (it.toggle) parts.push(h(`span.switch${it.toggle() ? ".on" : ""}`));
    else if (it.options) parts.push(h("span.value.pick", h("span.v", it.value()), " ▾"));
    else if (it.left || it.right) {
      parts.push(h("span.value",
        h("button.arrow", { "aria-label": "less", on: { click: () => this.change(row, it, -1) } }, "‹"),
        h("span.v", it.value()),
        h("button.arrow", { "aria-label": "more", on: { click: () => this.change(row, it, 1) } }, "›")));
    } else if (it.value) parts.push(h("span.value", h("span.v", it.value())));
    if (it.help || warn) parts.push(h("span.rowhelp", it.help ?? "", warn ? h("span.warn", ` ${warn}`) : null));
    row.replaceChildren(...parts);
  }

  fill(row, it) {
    if (this.ui) return this.fillTouch(row, it);
    const val = it.value ? it.value() : "";
    const value = h("span.value");
    if (it.left || it.right) {
      value.append(
        h("span.arrow", { on: { click: () => this.change(row, it, -1) } }, "‹"),
        h("span.v", val),
        h("span.arrow", { on: { click: () => this.change(row, it, 1) } }, "›"),
      );
    } else if (val) value.append(h("span.v.dim", val));
    const warn = it.warn?.();
    if (warn) value.append(h("span.warn", " ", warn));
    row.replaceChildren(h("span.key", it.key && it.key.length === 1 ? it.key : ""), h("span.label", it.label), value);
    if (this.labelWidth) row.style.gridTemplateColumns = `2.2em ${this.labelWidth} 1fr`;
  }

  change(row, it, step) {
    const fn = step > 0 ? it.right : it.left;
    if (!fn) return;
    fn();
    this.fill(row, it);
    this.onChange?.(it);
  }

  refresh() {
    this.items.forEach((it, i) => this.fill(this.rowEls[i], it));
  }

  select(i, notify = true) {
    if (i < 0 || i >= this.items.length) return;
    this.sel = i;
    this.rowEls.forEach((r, k) => r.classList.toggle("sel", k === i));
    if (notify) this.onSelect?.(this.items[i], i);
  }

  current() { return this.items[this.sel]; }

  use(i = this.sel) {
    return this.items[i]?.enter?.();
  }

  /** A key for the list; returns {handled, result}. */
  key(key) {
    const n = this.items.length;
    if (key === NAV.UP) return this.moved((this.sel - 1 + n) % n);
    if (key === NAV.DOWN) return this.moved((this.sel + 1) % n);
    if (key === NAV.HOME) return this.moved(0);
    if (key === NAV.END) return this.moved(n - 1);
    const it = this.items[this.sel];
    if (key === NAV.LEFT && it?.left) { this.change(this.rowEls[this.sel], it, -1); return { handled: true }; }
    if (key === NAV.RIGHT && it?.right) { this.change(this.rowEls[this.sel], it, 1); return { handled: true }; }
    if (key === "ENTER" || (key === NAV.RIGHT && it?.enter && !it.right)) return { handled: true, result: this.use() };
    const k = this.items.findIndex((x) => x.key && x.key === key);
    if (k >= 0) {
      this.select(k);
      return { handled: true, result: this.use(k) };
    }
    return { handled: false };
  }

  moved(i) {
    this.select(i);
    this.rowEls[i]?.scrollIntoView({ block: "nearest" });
    return { handled: true };
  }
}
