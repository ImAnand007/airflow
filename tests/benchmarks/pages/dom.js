"use strict";
const REFLECTED = ["disabled", "hidden", "selected", "open"];
const NOT_BUBBLING = ["focus", "blur"];

class FakeEvent {
  constructor(type, fields = {}) {
    Object.assign(this, { type, target: null, defaultPrevented: false, isStopped: false }, fields);
  }

  preventDefault() { this.defaultPrevented = true; }

  stopPropagation() { this.isStopped = true; }
}

class FakeText {
  constructor(text) { Object.assign(this, { nodeType: 3, nodeName: "#text", parentNode: null, textContent: String(text) }); }
}

class FakeListeners {
  constructor() { this.listeners = []; }

  addEventListener(type, react, isCapture = false) { this.listeners.push({ type, react, isCapture }); }

  tell(event, isCapture) {
    this.listeners.filter((listener) => listener.type === event.type && listener.isCapture === isCapture)
      .forEach(({ react }) => react(event));
  }
}

class FakeElement extends FakeListeners {
  constructor(document, tag) {
    super();
    Object.assign(this, { document, nodeType: 1, nodeName: tag.toUpperCase(), parentNode: null, childNodes: [],
      attributes: new Map(), style: {}, typed: null, ticked: null, drawn: [] });
  }

  get children() { return this.childNodes.filter((child) => child.nodeType === 1); }

  get textContent() { return this.childNodes.map((child) => child.textContent).join(""); }

  set textContent(text) { this.replaceChildren(...(text === "" ? [] : [text])); }

  get className() { return this.getAttribute("class") ?? ""; }

  set className(names) { this.setAttribute("class", names); }

  get classList() {
    const names = new Set(this.className.split(" ").filter(Boolean));
    const keep = () => { this.className = [...names].join(" "); };
    return { add: (name) => { names.add(name); keep(); }, remove: (name) => { names.delete(name); keep(); } };
  }

  append(...children) {
    children.map((child) => (child.nodeType ? child : new FakeText(child))).forEach((child) => {
      child.parentNode?.childNodes.splice(child.parentNode.childNodes.indexOf(child), 1);
      child.parentNode = this;
      this.childNodes.push(child);
    });
  }

  replaceChildren(...children) {
    this.childNodes.forEach((child) => { child.parentNode = null; });
    this.childNodes = [];
    this.append(...children);
  }

  setAttribute(name, value) { this.attributes.set(name, String(value)); }

  getAttribute(name) { return this.attributes.get(name) ?? null; }

  removeAttribute(name) { this.attributes.delete(name); }

  contains(node) { return node === this || (Boolean(node) && this.contains(node.parentNode)); }

  closest(selector) {
    if (this.className.split(" ").includes(selector.slice(1))) return this;
    return this.parentNode?.closest?.(selector) ?? null;
  }

  descendants() { return this.children.flatMap((child) => [child, ...child.descendants()]); }

  get options() { return this.descendants().filter((child) => child.nodeName === "OPTION"); }

  get value() {
    if (this.nodeName !== "SELECT") return this.typed ?? this.getAttribute("value") ?? "";
    const chosen = this.options.includes(this.typed) ? this.typed : this.options.find((option) => option.selected);
    return (chosen ?? this.options[0])?.getAttribute("value") ?? "";
  }

  set value(value) {
    this.typed = this.nodeName === "SELECT" ? this.options.find((option) => option.getAttribute("value") === value)
      : String(value);
  }

  get checked() { return this.ticked ?? this.attributes.has("checked"); }

  set checked(isTicked) { this.ticked = isTicked; }

  get isConnected() { return this.document.app.contains(this); }

  reset() {
    this.descendants().forEach((child) => Object.assign(child, { typed: null, ticked: null }));
  }

  showModal() { this.open = true; }

  close() { this.open = false; }

  select() { this.isSelected = true; }

  focus() {
    const previous = this.document.activeElement;
    if (previous === this) return;
    this.document.activeElement = this;
    if (previous?.isConnected) this.document.send(previous, "blur");
    this.document.send(this, "focus");
  }

  getBoundingClientRect() {
    return { left: 100, top: 100, width: Number(this.getAttribute("width")), height: Number(this.getAttribute("height")) };
  }

  getContext() {
    const draw = (name) => (...values) => { this.drawn.push([name, ...values]); };
    return { drawn: this.drawn, clearRect: () => { this.drawn.length = 0; }, setTransform: draw("setTransform"),
      scale: draw("scale"), beginPath: draw("beginPath"), roundRect: draw("roundRect"), fillText: draw("fillText"),
      fillRect: (...box) => { this.drawn.length = 0; draw("fillRect")(...box); },
      fill: (path) => draw("fill")(path?.outline ?? "") };
  }
}

for (const name of REFLECTED) {
  Object.defineProperty(FakeElement.prototype, name, {
    get() { return this.attributes.has(name); },
    set(isOn) { if (isOn) this.setAttribute(name, ""); else this.removeAttribute(name); },
  });
}

class FakeDocument extends FakeListeners {
  constructor() {
    super();
    this.app = new FakeElement(this, "main");
    Object.assign(this, { title: "", activeElement: null, documentElement: {}, selection: {} });
  }

  createElement(tag) { return new FakeElement(this, tag); }

  createElementNS(_, tag) { return new FakeElement(this, tag); }

  getElementById(id) { return id === "app" ? this.app : this.app.descendants().find((one) => one.getAttribute("id") === id); }

  getSelection() { return this.selection; }

  execCommand() { return false; }

  queryCommandState() { return false; }

  send(target, type, fields = {}) {
    const event = new FakeEvent(type, { ...fields, target });
    const path = [];
    for (let node = target; node; node = node.parentNode) path.push(node);
    this.tell(event, true);
    for (const node of NOT_BUBBLING.includes(type) ? [target] : [...path, this]) {
      if (!event.isStopped) node.tell(event, false);
    }
    return event;
  }
}

class FakeSearch {
  constructor(search) {
    this.values = new Map(search.replace(/^\?/, "").split("&").filter(Boolean).map((part) => part.split("=")));
  }

  get(name) { return this.values.get(name) ?? null; }
}

class FakeClock {
  constructor() { Object.assign(this, { now: 0, waiting: [], last: 0 }); }

  start(react, delay) {
    this.last += 1;
    this.waiting.push({ id: this.last, at: this.now + delay, react });
    return this.last;
  }

  cancel(id) { this.waiting = this.waiting.filter((timer) => timer.id !== id); }

  advance(milliseconds) {
    const end = this.now + milliseconds;
    const next = () => this.waiting.filter(({ at }) => at <= end).sort((one, other) => one.at - other.at)[0];
    for (let timer = next(); timer; timer = next()) {
      this.now = timer.at;
      this.cancel(timer.id);
      timer.react();
    }
    this.now = end;
  }
}

function loadPage(script, search, exported = []) {
  const document = new FakeDocument();
  const clock = new FakeClock();
  const inputs = { document, location: { search }, URLSearchParams: FakeSearch, performance: { now: () => clock.now },
    setTimeout: (react, delay) => clock.start(react, delay), clearTimeout: (id) => clock.cancel(id),
    Path2D: class { constructor(outline) { this.outline = outline; } } };
  const run = new Function(...Object.keys(inputs), `${script}\nreturn { ${exported.join(", ")} };`);
  return { document, clock, code: run(...Object.values(inputs)) };
}
