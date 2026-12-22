const SOFTWARE = {
  form: { play: playForm, spoil: spoilForm }, table: { play: playTable, spoil: spoilTable },
  kanban: { play: playKanban, spoil: spoilKanban }, calendar: { play: playCalendar, spoil: spoilCalendar },
  editor: { play: playEditor, spoil: spoilEditor }, settings: { play: playSettings, spoil: spoilSettings },
  files: { play: playFiles, spoil: spoilFiles }, records: { play: playRecords, spoil: spoilRecords },
};

const FORM = {
  en: { labels: ["Full name", "Email", "Phone", "Country", "Region", "Quantity"], express: "Express",
    gift: "Wrap it as a gift", submit: "Place order", edit: "Edit order" },
  es: { labels: ["Nombre y apellido", "Correo electrónico", "Teléfono", "País", "Región", "Cantidad"], express: "Rápido",
    gift: "Envolver para regalo", submit: "Hacer el pedido", edit: "Modificar el pedido" },
};
const ORDERS = {
  1: { text: ["Ana Torres", "ana.torres@example.com", "1145553210"], country: ["Argentina", "Argentina"], region: "Mendoza",
    quantity: "3", isExpress: true, isGift: true },
  2: { text: ["Pablo Vega", "pablo.vega@example.com", "2915550147"], country: ["Uruguay", "Uruguay"], region: "Colonia",
    quantity: "5", isExpress: false, isGift: false },
};

function playForm(hands, code, { language, seed }) {
  const { labels, express, gift, submit } = FORM[language];
  const order = ORDERS[seed];
  order.text.forEach((text, index) => hands.write(labels[index], text));
  hands.choose(labels[3], order.country[language === "es" ? 1 : 0]);
  hands.choose(labels[4], order.region);
  hands.write(labels[5], order.quantity);
  if (order.isExpress) hands.tick(express);
  if (order.isGift) hands.tick(gift);
  hands.press(submit);
}

function spoilForm(hands, { language }) {
  const { labels, edit, submit } = FORM[language];
  hands.press(edit);
  hands.write(labels[5], "9");
  hands.press(submit);
}

const TABLE = {
  en: { amount: "Amount", date: "Date", note: /^Note of/, value: /^Amount of/,
    notes: { 1: "Call on Monday", 2: "Paid in cash" } },
  es: { amount: "Importe", date: "Fecha", note: /^Nota de/, value: /^Importe de/,
    notes: { 1: "Llamar el lunes", 2: "Pagó en efectivo" } },
};
const NEW_AMOUNTS = { 3: "1250", 4: "940" };

function editCell(hands, pattern, text) {
  hands.press(hands.read(["BUTTON"], pattern)[0]);
  hands.key("Enter", hands.write(pattern, text));
}

function playTable(hands, code, { language, seed }) {
  const words = TABLE[language];
  const note = words.notes[seed];
  hands.press(note ? words.amount : words.date);
  if (note) hands.press(words.amount);
  editCell(hands, note ? words.note : words.value, note ?? NEW_AMOUNTS[seed]);
}

function spoilTable(hands, { language }) {
  hands.press(hands.read(["BUTTON"], TABLE[language].value)[3]);
  hands.write(TABLE[language].value, "77");
  hands.press(hands.read(["BUTTON"], TABLE[language].value)[5]);
  hands.key("Escape");
}

const KANBAN = {
  en: { move: "Move", 1: [["Buy the flights", "Done"], ["Call the speaker", "In progress"]],
    2: [["Book the hotel", "In review"], ["Print the badges", "To do"]], other: ["Test the sound", "Done"] },
  es: { move: "Mover", 1: [["Comprar los pasajes", "Hecho"], ["Llamar al orador", "En curso"]],
    2: [["Reservar el hotel", "En revisión"], ["Imprimir las credenciales", "Por hacer"]],
    other: ["Probar el sonido", "Hecho"] },
};

function playKanban(hands, code, { language, seed }) {
  const [[first, column], [second, target]] = KANBAN[language][seed];
  hands.press(`${KANBAN[language].move} ${first}`);
  hands.press(column);
  const card = hands.all(["LI"]).find((one) => textOf(one).startsWith(second));
  hands.drag(card, hands.all(["SECTION"]).find((one) => hands.nameOf(one) === target));
}

function spoilKanban(hands, { language }) {
  const [title, column] = KANBAN[language].other;
  hands.press(`${KANBAN[language].move} ${title}`);
  hands.press(column);
}

const CALENDAR = {
  en: { title: "Title", start: "Starts", end: "Ends", save: "Save", next: "Next month", remove: "Delete",
    1: { day: "Add an event on March 18", title: "Dentist", start: "3:00 PM", end: "4:30 PM" },
    2: { day: "Add an event on July 7", title: "Team lunch", start: "12:30 PM", end: "2:00 PM" } },
  es: { title: "Título", start: "Empieza", end: "Termina", save: "Guardar", next: "Mes siguiente", remove: "Eliminar",
    1: { day: "Agregar un evento el 18 de marzo", title: "Dentista", start: /^0?3:00 p/, end: /^0?4:30 p/ },
    2: { day: "Agregar un evento el 7 de julio", title: "Almuerzo de equipo", start: /^12:30 p/, end: /^0?2:00 p/ } },
};

function playCalendar(hands, code, { language, seed }) {
  const words = CALENDAR[language];
  const event = words[seed];
  if (seed === "2") hands.press(words.next);
  hands.press(event.day);
  hands.write(words.title, event.title);
  hands.choose(words.start, event.start);
  hands.choose(words.end, event.end);
  hands.press(words.save);
}

function spoilCalendar(hands, { language }) {
  hands.press(hands.read(["BUTTON"], /^\d\d:\d\d /)[0]);
  hands.press(CALENDAR[language].remove);
}

const EDITOR = {
  en: { bold: "Bold", 1: { word: "Friday", list: "Bulleted list" }, 2: { word: "Carla", list: "Numbered list" }, other: "Notes" },
  es: { bold: "Negrita", 1: { word: "viernes", list: "Lista con viñetas" }, 2: { word: "Carla", list: "Lista numerada" },
    other: "Notas" },
};
const EDITING_COMMANDS = {
  bold: (document, { paper }, word) => {
    const line = [...paper.children].find((one) => one.textContent.includes(word));
    const [before, after] = line.textContent.split(word);
    const strong = document.createElement("b");
    strong.append(word);
    line.replaceChildren(before, strong, after);
  },
  insertUnorderedList: (document, page) => wrapInList(document, page, "ul"),
  insertOrderedList: (document, page) => wrapInList(document, page, "ol"),
};

function wrapInList(document, { paper }, tag) {
  const list = document.createElement(tag);
  const lines = [...paper.children];
  list.append(...lines.slice(3, 6).map((line) => {
    const entry = document.createElement("li");
    entry.append(line.textContent);
    return entry;
  }));
  paper.replaceChildren(...lines.slice(0, 3), list, ...lines.slice(6));
}

function pressTool(hands, tool, word) {
  const paper = hands.all(["DIV"]).find((one) => one.getAttribute("contenteditable"));
  hands.document.execCommand = (command) => {
    EDITING_COMMANDS[command](hands.document, { paper }, word);
    hands.document.send(paper, "input");
  };
  hands.press(tool);
}

function playEditor(hands, code, { language, seed }) {
  const { bold, [seed]: { word, list } } = EDITOR[language];
  pressTool(hands, bold, word);
  pressTool(hands, list, word);
}

function spoilEditor(hands, { language }) { pressTool(hands, EDITOR[language].bold, EDITOR[language].other); }

const SETTINGS = {
  en: { save: "Save changes", 1: [["Notifications", "Email", "Weekly summary"],
    ["Privacy", "Security", "Lock automatically", "After 5 minutes"]],
    2: [["Notifications", "Phone", "Message previews"], ["General", "Appearance", "Theme", "Dark"]],
    other: ["Privacy", "Sharing", "Public profile"] },
  es: { save: "Guardar cambios", 1: [["Notificaciones", "Correo", "Resumen semanal"],
    ["Privacidad", "Seguridad", "Bloqueo automático", "Después de 5 minutos"]],
    2: [["Notificaciones", "Teléfono", "Vista previa de los mensajes"], ["General", "Apariencia", "Tema", "Oscuro"]],
    other: ["Privacidad", "Datos compartidos", "Perfil público"] },
};

function changeSetting(hands, [tab, group, setting, choice]) {
  hands.press(tab);
  hands.press(group);
  if (choice) hands.choose(setting, choice);
  else hands.press(setting);
}

function playSettings(hands, code, { language, seed }) {
  SETTINGS[language][seed].forEach((path) => changeSetting(hands, path));
  if (hands.state() !== "playing") throw new Error("done before the changes were saved");
  hands.press(SETTINGS[language].save);
}

function spoilSettings(hands, { language }) {
  changeSetting(hands, SETTINGS[language].other);
  hands.press(SETTINGS[language].save);
}

const FILES = {
  en: { home: "Home", rename: "Rename", create: "New folder", move: "Move", name: "Name", target: "Move to",
    accept: "OK", remove: "Delete", other: "readme.txt", undo: "Undo",
    1: { folders: ["Documents", "Invoices"], file: "scan_003.pdf", name: "electricity.pdf" },
    2: { folders: ["Pictures", "2026"], file: "IMG_0412.jpg", name: "beach.jpg" },
    3: { folders: ["Documents"], created: "Trips", from: "Downloads", file: "ticket.pdf", target: "Home / Documents / Trips" },
    4: { folders: ["Pictures"], created: "Party", from: "Downloads", file: "poster.png", target: "Home / Pictures / Party" } },
  es: { home: "Inicio", rename: "Renombrar", create: "Carpeta nueva", move: "Mover", name: "Nombre", target: "Mover a",
    accept: "Aceptar", remove: "Eliminar", other: "leeme.txt", undo: "Deshacer",
    1: { folders: ["Documentos", "Facturas"], file: "scan_003.pdf", name: "luz.pdf" },
    2: { folders: ["Fotos", "2026"], file: "IMG_0412.jpg", name: "playa.jpg" },
    3: { folders: ["Documentos"], created: "Viajes", from: "Descargas", file: "pasaje.pdf", target: "Inicio / Documentos / Viajes" },
    4: { folders: ["Fotos"], created: "Fiesta", from: "Descargas", file: "afiche.png", target: "Inicio / Fotos / Fiesta" } },
};

function playFiles(hands, code, { language, seed }) {
  const words = FILES[language];
  const task = words[seed];
  task.folders.forEach((folder) => hands.open(folder));
  if (task.created) {
    hands.press(words.create);
    hands.write(words.name, task.created);
    hands.press(words.accept);
    hands.press(words.home);
    hands.open(task.from);
  }
  hands.press(task.file);
  hands.press(task.created ? words.move : words.rename);
  if (task.created) hands.choose(words.target, task.target);
  else hands.write(words.name, task.name);
  hands.press(words.accept);
}

function spoilFiles(hands, { language }) {
  hands.press(FILES[language].home);
  hands.press(FILES[language].other);
  hands.press(FILES[language].remove);
}

const RECORDS = {
  en: { fields: ["Client", "Phone", "City", "Boxes"], save: "Save", remove: /^Delete / },
  es: { fields: ["Cliente", "Teléfono", "Ciudad", "Cajas"], save: "Guardar", remove: /^Eliminar / },
};

function enterRecord(hands, words, [name, phone, city, quantity]) {
  hands.write(words.fields[0], name);
  hands.write(words.fields[1], phone);
  hands.choose(words.fields[2], city);
  hands.write(words.fields[3], quantity);
  hands.press(words.save);
}

function playRecords(hands, code, { language }) {
  const cells = hands.all(["TD"]).map(textOf);
  for (let row = 0; row < cells.length; row += 4) enterRecord(hands, RECORDS[language], cells.slice(row, row + 4));
}

function spoilRecords(hands, { language }) {
  enterRecord(hands, RECORDS[language], hands.all(["TD"]).map(textOf).slice(0, 4));
}
