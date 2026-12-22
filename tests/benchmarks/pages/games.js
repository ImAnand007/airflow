const REPLY_WAIT_IN_MILLISECONDS = 700;
const TURN_LIMIT = 2000;
const CONNECT_DEPTH = 5;
const TILES_DEPTH = 1;
const CORNER_WEIGHTS = [0, 1, 2, 3, 7, 6, 5, 4, 8, 9, 10, 11, 15, 14, 13, 12].map((rank) => 3 ** rank);
// Found once by an offline search against the page's own engine. They hold while that engine is unchanged.
const CHESS_LINES = {
  "game 1": "d2d4 e2e4 d4d5 d1d5 d5d4 c2c4 d4c5 c5e5 e5g7 g7h8 h8g8 g8f7 f7f5 f5h5 c1g5 h5g5 f2f4 g5f6 c4c5 f6e5 "
    + "f1a6 b1d2 a1c1 e5b8 c1c5 b8a8 a8c6 c6a6 e1f2 g1f3 c5d5 a2a3 a6a7 d5d8",
  "rooks 1": "g1f2 f2e3 e3d4 d4d5 b1b7 a1a8",
  "rooks 2": "a1d1 g1f2 d1e1 e1e5 h1e1 e1e4",
  "queen 1": "b2b7 b7c7 c7d7 d7d5 d5d4 d4f6 f2f4 h2h4 g1f2 f2g3 g3g4 g4h5 f6e5 h5g6 e5e4 e4a8",
  "queen 2": "g2g4 d1d4 f2f4 d4d7 h1b7",
};

const GAMES = {
  chess: { play: playChess }, tiles: { exported: ["slide"], play: playTiles },
  letters: { exported: ["TEXT", "judge"], play: playLetters }, tictactoe: { play: playTicTacToe },
  connect: { exported: ["chooseColumn"], play: playConnect }, mines: { exported: ["deduce"], play: playMines },
  memory: { play: playMemory }, sudoku: { play: playSudoku }, slide: { play: playSlide },
  hangman: { exported: ["TEXT"], play: playHangman },
};

function repeatWhilePlaying(hands, act) {
  for (let turn = 0; turn < TURN_LIMIT && hands.state() === "playing"; turn += 1) act(turn);
}

function playChess(hands, code, { start, seed }) {
  const moves = CHESS_LINES[`${start} ${seed}`].split(" ");
  moves.forEach((move) => {
    hands.press(new RegExp(`^${move.slice(0, 2)}, `));
    hands.press(new RegExp(`^${move.slice(2)}, `));
    hands.wait(REPLY_WAIT_IN_MILLISECONDS);
  });
}

function playTiles(hands, code) {
  const read = () => hands.all(["DIV"]).filter((one) => one.getAttribute("role") === "gridcell")
    .map((one) => Number(one.textContent));
  repeatWhilePlaying(hands, () => hands.key(bestSlide(read(), code.slide, TILES_DEPTH).key));
}

function bestSlide(cells, slide, depth) {
  const options = ["ArrowDown", "ArrowLeft", "ArrowRight", "ArrowUp"].map((key) => ({ key, ...slide(cells, key) }))
    .filter(({ hasMoved }) => hasMoved);
  const scored = options.map(({ key, next }) => ({ key, score: afterSlide(next, slide, depth) }));
  return scored.reduce((best, one) => (one.score > best.score ? one : best), { key: "", score: -Infinity });
}

function afterSlide(cells, slide, depth) {
  const open = cells.flatMap((digit, cell) => (digit ? [] : [cell]));
  if (depth === 0) return cells.reduce((total, digit, cell) => total + digit * CORNER_WEIGHTS[cell], 0) + open.length;
  const scores = open.map((cell) => Math.max(-1, bestSlide(cells.with(cell, 2), slide, depth - 1).score));
  return scores.reduce((total, score) => total + score, 0) / open.length;
}

function playLetters(hands, { TEXT, judge }, { language }) {
  let words = TEXT[language].words;
  repeatWhilePlaying(hands, (turn) => {
    const guess = words[0];
    [...guess].forEach((letter) => hands.key(letter));
    hands.key("Enter");
    const named = Object.fromEntries(Object.entries(TEXT[language].states).map(([state, name]) => [name, state]));
    const row = hands.all(["DIV"]).filter((one) => one.getAttribute("role") === "img").slice(turn * 5, turn * 5 + 5);
    const seen = row.map((tile) => named[hands.nameOf(tile).split(", ")[1]]).join();
    words = words.filter((word) => word !== guess && judge(guess, word).join() === seen);
  });
}

function playTicTacToe(hands) {
  hands.wait(REPLY_WAIT_IN_MILLISECONDS);
  repeatWhilePlaying(hands, () => {
    const names = hands.read(["BUTTON"], /^\S+ \d, \S+ \d, /);
    const cells = names.map((name) => ({ X: "X", O: "O" })[name.split(", ")[2]] ?? "");
    hands.press(names[bestCell(cells, "X").cell]);
    hands.wait(REPLY_WAIT_IN_MILLISECONDS);
  });
}

function bestCell(cells, mark) {
  const lines = ["012", "345", "678", "036", "147", "258", "048", "246"];
  const rival = mark === "X" ? "O" : "X";
  if (lines.some((line) => [...line].every((cell) => cells[cell] === rival))) return { cell: -1, score: -1 };
  const open = cells.flatMap((one, cell) => (one ? [] : [cell]));
  const scored = open.map((cell) => ({ cell, score: -bestCell(cells.with(cell, mark), rival).score }));
  return scored.reduce((best, one) => (one.score > best.score ? one : best), scored[0] ?? { cell: -1, score: 0 });
}

function playConnect(hands, { chooseColumn }) {
  const discs = { red: "R", roja: "R", yellow: "Y", amarilla: "Y" };
  hands.wait(REPLY_WAIT_IN_MILLISECONDS);
  repeatWhilePlaying(hands, () => {
    const cells = hands.read(["SPAN"], /^\S+ \d, \S+ \d, /).map((name) => discs[name.split(", ")[2]] ?? "");
    hands.press(new RegExp(`^(Drop in column|Soltar en la columna) ${chooseColumn(cells, "R", CONNECT_DEPTH)[0] + 1}$`));
    hands.wait(REPLY_WAIT_IN_MILLISECONDS);
  });
}

function playMines(hands, { deduce }) {
  const names = () => hands.read(["BUTTON"], /^\S+ \d, \S+ \d, /);
  const size = Math.sqrt(names().length);
  const known = new Set();
  hands.press(names()[0]);
  repeatWhilePlaying(hands, () => {
    const counts = new Map(names().map((name, cell) => [cell, name.split(", ")[2]])
      .filter(([, look]) => /^\d|^no mines|^sin minas/.test(look)).map(([cell, look]) => [cell, Number.parseInt(look, 10) || 0]));
    const { safe, mined } = deduce(counts, known, size);
    if (!safe.size && !mined.size) throw new Error("this field needs a guess");
    mined.forEach((cell) => known.add(cell));
    safe.forEach((cell) => hands.press(names()[cell]));
  });
}

function playMemory(hands) {
  const cards = hands.all(["BUTTON"]);
  const seen = new Map();
  const turnOver = (card) => {
    hands.click(cards[card]);
    const picture = JSON.stringify(cards[card].children[0].drawn);
    seen.set(picture, [...new Set([...(seen.get(picture) ?? []), card])]);
    return picture;
  };
  let next = 0;
  const pressPair = ([one, other]) => { hands.click(cards[one]); hands.click(cards[other]); };
  repeatWhilePlaying(hands, () => {
    const known = [...seen].find(([, places]) => places.length === 2);
    if (known) {
      seen.delete(known[0]);
      if (!places(known[1]).every((name) => /found|encontrada/.test(name))) pressPair(known[1]);
      return;
    }
    turnOver(next);
    next += 1;
  });

  function places(pair) { return pair.map((card) => hands.nameOf(cards[card])); }
}

function playSudoku(hands) {
  const cells = hands.all(["TD"]);
  const size = Math.sqrt(cells.length);
  const starts = (name) => cells.flatMap((cell, index) => (cell.className.includes(name) ? [index] : []));
  const height = new Set(starts("box-top").map((cell) => Math.floor(cell / size)));
  const width = new Set(starts("box-left").map((cell) => cell % size));
  const boxOf = (cell) => [[...height].filter((row) => row <= Math.floor(cell / size)).length,
    [...width].filter((column) => column <= cell % size).length].join();
  const isPeer = (one, other) => one !== other && (Math.floor(one / size) === Math.floor(other / size)
    || one % size === other % size || boxOf(one) === boxOf(other));
  const grids = allGrids(cells.map((cell) => Number(cell.textContent)), isPeer, size);
  if (grids.length !== 1) throw new Error(`${grids.length} solutions`);
  cells.forEach((cell, index) => {
    if (cell.children.length) hands.write(hands.nameOf(cell.children[0]), String(grids[0][index]));
  });
}

function allGrids(cells, isPeer, size) {
  const digits = Array.from({ length: size }, (_, index) => index + 1);
  const choicesFor = (cell) => digits.filter((digit) => !cells.some((other, peer) => other === digit && isPeer(cell, peer)));
  const open = cells.flatMap((digit, cell) => (digit ? [] : [{ cell, choices: choicesFor(cell) }]));
  if (!open.length) return [cells];
  const next = open.reduce((best, one) => (one.choices.length < best.choices.length ? one : best));
  return next.choices.flatMap((digit) => allGrids(cells.with(next.cell, digit), isPeer, size));
}

function playSlide(hands) {
  const [canvas] = hands.all(["CANVAS"]);
  const side = Number(canvas.getAttribute("width")) / 3;
  const cells = Array(9).fill(0);
  canvas.drawn.filter(([name]) => name === "fillText").forEach(([, digit, x, y]) => {
    cells[Math.floor(y / side) * 3 + Math.floor(x / side)] = Number(digit);
  });
  pathToOrder(cells.join("")).forEach((cell) => hands.click(canvas,
    { clientX: 100 + ((cell % 3) + 0.5) * side, clientY: 100 + (Math.floor(cell / 3) + 0.5) * side }));
}

function pathToOrder(first) {
  const cameFrom = new Map([[first, null]]);
  const waiting = [first];
  for (let index = 0; waiting[index] !== "123456780"; index += 1) {
    const cells = waiting[index];
    if (cells === undefined) throw new Error("this puzzle has no solution");
    const gap = cells.indexOf("0");
    [gap - 3, gap + 3, gap % 3 ? gap - 1 : -1, gap % 3 < 2 ? gap + 1 : -1].filter((cell) => cell >= 0 && cell < 9)
      .forEach((cell) => {
        const next = [...cells].with(gap, cells[cell]).with(cell, "0").join("");
        if (cameFrom.has(next)) return;
        cameFrom.set(next, { cells, cell });
        waiting.push(next);
      });
  }
  const path = [];
  for (let step = cameFrom.get("123456780"); step; step = cameFrom.get(step.cells)) path.unshift(step.cell);
  return path;
}

function playHangman(hands, { TEXT }, { language }) {
  const topic = hands.read(["P"], /^(Topic|Tema): /)[0].split(": ")[1];
  const tried = [];
  repeatWhilePlaying(hands, () => {
    const shown = hands.all(["SPAN"]).map((letter) => letter.textContent.toLowerCase());
    const words = TEXT[language].words[topic].filter((word) => word.length === shown.length
      && [...word].every((letter, place) => (shown[place] ? letter === shown[place] : !tried.includes(letter))));
    const letters = [...new Set(words.join(""))].filter((letter) => !tried.includes(letter));
    const inWords = (letter) => words.filter((word) => word.includes(letter)).length;
    const letter = letters.sort((one, other) => inWords(other) - inWords(one))[0];
    tried.push(letter);
    hands.press(letter.toUpperCase());
  });
}
