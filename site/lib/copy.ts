export type Lang = "en" | "es";

const en = {
  nav: { bench: "benchmarks", sound: "sound", other: "es" },
  lead: [
    "Freefall drives your Mac by ", ["voice"], ". It can act ", ["before you finish"], " the sentence. Microphone audio stays ",
    ["on your Mac"], " unless you start a live conversation. A ", ["local model"], " picks what to press. Cloud planning is optional.",
  ] as (string | [string])[],
  second: ["open safari", "press export", "write a note and save it", "the second one"],
  secondTail: " all work today on macOS. Windows and Linux come after.",
  soon: ["windows", "linux"],
  github: "github",
  download: "run the offline demo from source",
  requires: "macOS 14+ · Apple silicon · signed macOS release pending",
  voice: {
    hint: "hold right ⌥ and say",
    hintTouch: "press and hold ⌥ and say",
    examples: ["make it blue", "dark mode", "delete the benchmarks", "add a note saying hello", "show the cost", "add a cloud", "undo"],
    placeholder: "make it blue",
    typeLabel: "type what you want changed on this page",
    hold: "hold to talk to this page",
    rule: "a rule, no model",
    unknown: "this page only knows a few things · try “make it blue”",
    nothing: "nothing to do there",
    denied: "the microphone is blocked · type it instead",
    back: "everything is back",
    note: "note",
    done: {
      color: "color changed", theme: "lights changed", hide: "gone · say “undo”", show: "it is back", wipe: "all gone · say “undo”",
      note: "noted", cloud: "one more cloud", size: "resized", go: "there it is", tab: "there it is", sound: "sound changed",
      language: "switching", undo: "undone", reset: "everything is back",
    },
    privacy: "your browser may send demo audio to a speech service. The Mac app transcribes audio locally. Cloud planning is optional; with it enabled, an API or gateway planner that accepts images gets a picture of the window in front on every turn by default, and may receive a partial transcript while you speak. A live conversation, off by default, streams audio to its provider.",
  },
  clipsLink: "4 clips",
  bench: {
    title: "benchmarks",
    about: "historical baseline from 18 dec 2026: task counts and median agent duration on real apps.",
    tabs: {
      spoken: "spoken commands", apps: "app tasks", web: "web tasks", sight: "sight tasks",
      clicks: "written clicks", difficult: "difficult interfaces", background: "background",
    },
    stamp: "m3 pro · chrome · 18 dec 2026",
    head: { result: "result", tasks: "tasks", completed: "completed" },
    languages: { es: "spanish", en: "english" },
    rows: {
      spoken: "spanish · 50 spoken commands", spanish: "spanish", english: "english", written: "written sight clicks",
      run1: "run 1", run2: "run 2", run3: "run 3", run4: "run 4",
      finderFirst: "finder tasks before browser tasks (es)", ownOrder: "in their own order (es)",
    },
    timing: { firstAction: "first action", p90: "p90", median: "median agent duration", medians: "agent duration medians", to: "to" },
    own: {
      spoken: "spanish spoken commands completed (50 in total) · first action 191 ms (p90 414 ms)",
      clicks: "written sight clicks completed · 214 ms",
      difficult: "of 28 difficult interface tasks in spanish across four runs of the same code · agent duration medians 3.5 to 3.9 s",
    },
    basis: "Medians are agent duration on successful tasks run as text requests; they do not measure page readiness, voice or full end-to-end time.",
    note: "Test conditions: an M3 Pro with Chrome as the default browser, outside fullscreen, on 18 dec 2026. Sight tasks ran with look enabled. This is a historical baseline, not general release evidence or a promise of speed or accuracy; results vary by task, app and language. Difficult interfaces were mixed: 9, 12, 8 and 12 of 28 in four runs of the same code, with agent duration medians from 3.5 to 3.9 s. Background tasks (es) completed 11/13 with Finder tasks before browser tasks and 9/13 in their own order, agent duration median 0.9 s.",
  },
  works: {
    title: "how it works",
    about: "the whole path from your voice to a key press, and what guards it.",
    tabs: ["the pipeline", "what leaves your mac", "direct actions", "when it looks"],
  },
  clips: {
    title: "learn it in a minute",
    about: "three gestures to try when you start.",
    names: ["hold and speak", "it acts while you talk", "escape twice"],
  },
  foot: "open source · apache 2.0",
};

const es: typeof en = {
  nav: { bench: "benchmarks", sound: "sonido", other: "en" },
  lead: [
    "Freefall maneja tu Mac con la ", ["voz"], ". Puede actuar ", ["antes de que termines"], " la frase. El audio del micrófono se queda ",
    ["en tu Mac"], " salvo que empieces una conversación en vivo. Un ", ["modelo local"], " elige qué apretar. El planificador en la nube es opcional.",
  ],
  second: ["abrí safari", "apretá exportar", "escribí una nota y guardala", "el segundo"],
  secondTail: " ya funcionan en macOS. Windows y Linux vienen después.",
  soon: ["windows", "linux"],
  github: "github",
  download: "corré la demo offline desde el código",
  requires: "macOS 14+ · Apple silicon · versión firmada para macOS pendiente",
  voice: {
    hint: "mantené ⌥ derecho y decí",
    hintTouch: "mantené apretado ⌥ y decí",
    examples: ["ponelo azul", "modo oscuro", "borrá los benchmarks", "agregá una nota que diga hola", "mostrame el costo", "agregá una nube", "deshacé"],
    placeholder: "ponelo azul",
    typeLabel: "escribí qué querés cambiar en esta página",
    hold: "mantené apretado para hablarle a esta página",
    rule: "una regla, sin modelo",
    unknown: "esta página sabe pocas cosas · probá “ponelo azul”",
    nothing: "ahí no había nada que hacer",
    denied: "el micrófono está bloqueado · escribilo",
    back: "todo como estaba",
    note: "nota",
    done: {
      color: "color cambiado", theme: "luz cambiada", hide: "borrado · decí “deshacé”", show: "volvió", wipe: "todo borrado · decí “deshacé”",
      note: "anotado", cloud: "una nube más", size: "tamaño cambiado", go: "ahí está", tab: "ahí está", sound: "sonido cambiado",
      language: "cambiando", undo: "deshecho", reset: "todo como estaba",
    },
    privacy: "tu navegador puede enviar el audio de la demo a un servicio de reconocimiento de voz. La app transcribe el audio en tu Mac. El planificador en la nube es opcional; si lo activás, un planificador de API o gateway que acepta imágenes recibe por defecto una imagen de la ventana de adelante en cada turno, y puede recibir una transcripción parcial mientras hablás. Una conversación en vivo, que viene apagada, transmite el audio a su proveedor.",
  },
  clipsLink: "4 clips",
  bench: {
    title: "benchmarks",
    about: "línea base histórica del 18 dic 2026: tareas completadas y duración mediana del agente en apps reales.",
    tabs: {
      spoken: "órdenes habladas", apps: "tareas de apps", web: "tareas web", sight: "tareas de vista",
      clicks: "clics escritos", difficult: "interfaces difíciles", background: "segundo plano",
    },
    stamp: "m3 pro · chrome · 18 dic 2026",
    head: { result: "resultado", tasks: "tareas", completed: "completadas" },
    languages: { es: "español", en: "inglés" },
    rows: {
      spoken: "español · 50 órdenes habladas", spanish: "español", english: "inglés", written: "clics escritos de vista",
      run1: "corrida 1", run2: "corrida 2", run3: "corrida 3", run4: "corrida 4",
      finderFirst: "tareas de Finder antes que las del navegador (es)", ownOrder: "en su propio orden (es)",
    },
    timing: { firstAction: "primera acción", p90: "p90", median: "duración mediana del agente", medians: "medianas de duración del agente", to: "a" },
    own: {
      spoken: "órdenes habladas en español completadas (50 en total) · primera acción 191 ms (p90 414 ms)",
      clicks: "clics escritos de vista completados · 214 ms",
      difficult: "de 28 tareas de interfaz difícil en español en cuatro corridas del mismo código · medianas de duración del agente de 3.5 a 3.9 s",
    },
    basis: "Las medianas son duración del agente en tareas completadas corridas como solicitudes de texto; no miden cuándo la página queda lista, la voz ni el tiempo de punta a punta.",
    note: "Condiciones de la prueba: una M3 Pro con Chrome como navegador predeterminado, fuera de pantalla completa, el 18 dic 2026. Las tareas de vista se corrieron con la mirada activada. Es una línea base histórica, no evidencia general de lanzamiento ni promesa de velocidad o acierto; varía según la tarea, la app y el idioma. Las interfaces difíciles dieron resultados mezclados: 9, 12, 8 y 12 de 28 en cuatro corridas del mismo código, con medianas de duración del agente de 3.5 a 3.9 s. Las tareas en segundo plano (es) completaron 11/13 con tareas de Finder antes que las del navegador y 9/13 en su propio orden, duración mediana del agente 0.9 s.",
  },
  works: {
    title: "cómo funciona",
    about: "todo el camino de tu voz a una tecla, y lo que lo cuida.",
    tabs: ["la cadena", "qué sale de tu mac", "acciones directas", "cuándo mira"],
  },
  clips: {
    title: "aprendelo en un minuto",
    about: "tres gestos para probar al empezar.",
    names: ["mantené y hablá", "actúa mientras hablás", "escape dos veces"],
  },
  foot: "código abierto · apache 2.0",
};

export type Copy = typeof en;
export const COPY: Record<Lang, Copy> = { en, es };
