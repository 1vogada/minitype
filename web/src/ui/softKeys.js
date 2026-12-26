// Typing with a phone's on-screen keyboard. Android doesn't say which key was
// pressed (keydown is "Unidentified"), and no phone shows its keyboard unless
// a text field has the focus. So there is one invisible text field: tapping
// the test focuses it, and what changes in it is turned back into keys.

import { h } from "./dom.js";

const PAD = " ".repeat(12);      // something for backspace to delete at the start
const PLAIN = { "’": "'", "‘": "'", "“": '"', "”": '"' };

/** The keys that turn the field's text `prev` into `next`: characters,
 * "BACKSPACE" and "ENTER". A keyboard's autocorrect (letters swapped for
 * others in one go) is not typing: only the space it came with counts. */
export function keysBetween(prev, next) {
  const a = [...prev], b = [...next];
  let i = 0;
  while (i < a.length && i < b.length && a[i] === b[i]) i++;
  const gone = a.length - i;
  const added = b.slice(i).map((c) => (c === "\n" ? "ENTER" : c === "\u00a0" ? " " : c));
  if (!gone || !added.length) return [...Array(gone).fill("BACKSPACE"), ...added];
  // an accent finishing its letter (´ then é) is typing
  if (gone === 1 && added.length === 1 && /[^\x00-\x7f]/.test(added[0]) && /\p{L}/u.test(added[0])) return ["BACKSPACE", added[0]];
  return added.at(-1) === " " && a.at(-1) !== " " ? [" "] : [];
}

/** A phone or tablet: its main pointer is a finger. */
export const isTouch = () => matchMedia("(pointer: coarse)").matches;

export class SoftKeys {
  /** onKey(key, event) gets every key; expected() is the character due next. */
  constructor(onKey, expected = () => null) {
    this.el = h("textarea", {
      id: "softkeys", rows: "1", tabindex: "-1", "aria-label": "type here",
      autocomplete: "off", autocorrect: "off", autocapitalize: "off", spellcheck: "false",
    });
    this.reset();
    this.el.addEventListener("input", (e) => {
      const next = this.el.value;
      const keys = keysBetween(this.last, next);
      this.last = next;
      for (let k of keys) {
        if (PLAIN[k] && expected() !== k) k = PLAIN[k];     // smart quotes
        onKey(k, e);
      }
      if (!e.isComposing && this.el.value.length < 4) this.reset();
    });
    this.el.addEventListener("compositionend", () => { if (this.el.value.length < 4) this.reset(); });
    document.body.append(this.el);
  }

  get focused() { return document.activeElement === this.el; }

  reset() {
    this.el.value = this.last = PAD;
    this.toEnd();
  }

  toEnd() { this.el.setSelectionRange(this.el.value.length, this.el.value.length); }

  /** Show the keyboard. Phones only allow it straight from a tap. */
  focus({ fresh = false } = {}) {
    if (fresh && this.last !== PAD) this.reset();
    if (!this.focused) this.el.focus({ preventScroll: true });
    this.toEnd();
  }

  blur() { if (this.focused) this.el.blur(); }
}
