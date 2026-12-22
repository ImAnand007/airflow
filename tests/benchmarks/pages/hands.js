const PRESSABLE = ["BUTTON", "CANVAS", "LI", "TD"];
const SECONDS_PER_ACTION = 0.25;

function textOf(node) { return node.textContent.replace(/\s+/g, " ").trim(); }

class Hands {
  constructor({ document, clock }) { Object.assign(this, { document, clock, typed: [] }); }

  title() { return this.document.title; }

  state() { return /state=(\w+)/.exec(this.title())[1]; }

  wait(milliseconds) { this.clock.advance(milliseconds); }

  isShown(element) {
    const modal = this.document.app.descendants().find((one) => one.nodeName === "DIALOG" && one.open);
    if (modal && !modal.contains(element)) return false;
    for (let node = element; node; node = node.parentNode) {
      if (node.hidden || (node.nodeName === "DIALOG" && !node.open)) return false;
    }
    return true;
  }

  nameOf(element) {
    const label = element.getAttribute("aria-label");
    if (label) return label;
    if (!["INPUT", "SELECT"].includes(element.nodeName)) return textOf(element);
    const id = element.getAttribute("id");
    const described = this.document.app.descendants().find((one) => one.nodeName === "LABEL"
      && (one.contains(element) || (id && one.getAttribute("for") === id)));
    const words = [...described.childNodes].filter((node) => node !== element).map((node) => node.textContent);
    return textOf({ textContent: words.join("") });
  }

  all(tags) {
    return this.document.app.descendants().filter((one) => tags.includes(one.nodeName) && this.isShown(one));
  }

  read(tags, pattern) { return this.all(tags).map((one) => this.nameOf(one)).filter((name) => pattern.test(name)); }

  find(tags, wanted) {
    const matches = (name) => (wanted instanceof RegExp ? wanted.test(name) : name === wanted);
    const found = this.all(tags).filter((one) => matches(this.nameOf(one)) && !one.disabled);
    if (found.length !== 1) throw new Error(`${found.length} controls named ${wanted}`);
    return found[0];
  }

  press(wanted, fields) { this.click(this.find(PRESSABLE, wanted), fields); }

  click(element, fields = {}) {
    this.wait(SECONDS_PER_ACTION * 1000);
    const { document } = this;
    const { defaultPrevented } = document.send(element, "mousedown", fields);
    if (!defaultPrevented) element.focus();
    if (!element.isConnected) throw new Error("the control was replaced under the pointer");
    const event = document.send(element, "click", fields);
    const form = this.formOf(element);
    if (element.getAttribute("type") === "submit" && form && !event.defaultPrevented) document.send(form, "submit");
  }

  formOf(element) {
    let node = element;
    while (node && node.nodeName !== "FORM") node = node.parentNode;
    return node;
  }

  open(wanted) {
    this.press(wanted);
    this.document.send(this.find(PRESSABLE, wanted), "dblclick");
  }

  write(wanted, text) {
    this.wait(SECONDS_PER_ACTION * 1000);
    const input = this.find(["INPUT"], wanted);
    this.typed.push(text);
    input.focus();
    input.value = text;
    this.document.send(input, "input");
    this.document.send(input, "change");
    return input;
  }

  choose(wanted, label) {
    this.wait(SECONDS_PER_ACTION * 1000);
    const select = this.find(["SELECT"], wanted);
    const matches = (name) => (label instanceof RegExp ? label.test(name) : name === label);
    const option = select.options.find((one) => matches(textOf(one)));
    if (!option || select.disabled) throw new Error(`no option ${label}`);
    select.focus();
    select.value = option.getAttribute("value");
    this.document.send(select, "change");
  }

  tick(wanted) {
    this.wait(SECONDS_PER_ACTION * 1000);
    const box = this.find(["INPUT"], wanted);
    box.checked = box.getAttribute("type") === "radio" || !box.checked;
    this.document.send(box, "click");
    this.document.send(box, "change");
  }

  key(key, target = this.document.activeElement ?? this.document.app) {
    this.wait(SECONDS_PER_ACTION * 1000);
    return this.document.send(target, "keydown", { key });
  }

  drag(element, target) {
    this.wait(SECONDS_PER_ACTION * 1000);
    this.document.send(element, "dragstart", { dataTransfer: { setData: () => {} } });
    this.document.send(target, "dragover");
    this.document.send(target, "drop");
  }
}
