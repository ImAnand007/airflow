const WAIT_BEFORE_THE_FIRST_INPUT = 5000;

const CLUMSY = {
  tictactoe: (hands) => hands.press(hands.read(["BUTTON"], /, (empty|vacía)$/)[0]),
  connect: (hands) => hands.press(hands.read(["BUTTON"], /^Drop/).find((name) => hands.all(["BUTTON"])
    .some((button) => hands.nameOf(button) === name && !button.disabled))),
  mines: (hands) => hands.press(hands.read(["BUTTON"], /hidden$/).at(-1)),
  hangman: (hands, turn) => hands.press("ZXQJVKW"[turn]),
  letters: (hands) => { [..."yyyyy"].forEach((letter) => hands.key(letter)); hands.key("Enter"); },
  tiles: (hands, turn) => hands.key(["ArrowLeft", "ArrowUp", "ArrowRight", "ArrowDown"][turn % 4]),
};

function visit(script, task, exported = []) {
  const page = loadPage(script, task.search, exported);
  page.clock.advance(WAIT_BEFORE_THE_FIRST_INPUT);
  return { page, hands: new Hands(page) };
}

function complete(script, task) {
  const solver = GAMES[task.page] ?? SOFTWARE[task.page];
  const { page, hands } = visit(script, task, solver.exported);
  const before = hands.title();
  solver.play(hands, page.code, { ...task.parameters, language: task.language });
  const after = hands.title();
  const typed = [...hands.typed];
  solver.spoil?.(hands, { ...task.parameters, language: task.language });
  return { id: task.id, language: task.language, before, after, typed, spoiled: solver.spoil ? hands.title() : null };
}

function loseAt(script, name) {
  const { hands } = visit(script, { search: "?seed=1&lang=en&goal=2048" });
  repeatWhilePlaying(hands, (turn) => {
    CLUMSY[name](hands, turn);
    hands.wait(REPLY_WAIT_IN_MILLISECONDS);
  });
  return hands.title();
}

function outlineOf(script, search) {
  const { page } = visit(script, { search });
  return page.document.app.descendants().map((one) => [...one.attributes.values(), one.children.length ? "" : one.textContent,
    JSON.stringify(one.drawn)].join()).join("\n");
}

function report(answer) { (typeof print === "function" ? print : console.log)(JSON.stringify(answer)); }
