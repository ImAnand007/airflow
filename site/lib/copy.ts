export type Lang = "en" | "es";

const en = {
  nav: { bench: "benchmarks", sound: "sound", other: "es" },
  lead: [
    "Airflow drives your Mac by ", ["voice"], ". It can act ", ["before you finish"], " the sentence. Microphone audio stays ",
    ["on your Mac"], " unless you start a live conversation. ", ["Rules on your Mac"], " handle everyday commands, with no model. The small local model that picks controls is not published yet. Cloud planning is optional.",
  ] as (string | [string])[],
  second: ["open safari", "press export", "write a note and save it", "the second one"],
  secondTail: " all work today on macOS, from source. Windows and Linux come after.",
  soon: ["windows", "linux"],
  github: "github",
  download: "run it from source",
  requires: "macOS 14+ · Apple silicon · no signed app to download yet",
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
  clipsLink: "3 clips",
  bench: {
    title: "benchmarks",
    about: "live tasks and everyday commands of 22 dec 2026, all four full runs and not only the best one. the other tabs are an older baseline, from 18 dec 2026.",
    tabs: {
      live: "live tasks", rules: "no model", spoken: "spoken commands", apps: "app tasks", web: "web tasks", sight: "sight tasks",
      clicks: "written clicks", difficult: "difficult interfaces", background: "background",
    },
    stamp: { launch: "m3 pro · 22 dec 2026", baseline: "m3 pro · chrome · 18 dec 2026" },
    head: { result: "result", tasks: "tasks", completed: "completed" },
    languages: { es: "spanish", en: "english" },
    rows: {
      spoken: "spanish · 50 spoken commands", spanish: "spanish", english: "english", written: "written sight clicks",
      run1: "run 1", run2: "run 2", run3: "run 3", run4: "run 4",
      finderFirst: "finder tasks before browser tasks (es)", ownOrder: "in their own order (es)",
    },
    told: {
      live: "8 of 15 on average · the ten web tasks of a run cost about US$16 with the strongest model · a game won cost about US$0.01",
      rules: "everyday commands the rules were not written for · decided on your mac in about a millisecond · made-up screens, not a real one",
    },
    timing: { firstAction: "first action", p90: "p90", median: "median agent duration", medians: "agent duration medians", to: "to" },
    own: {
      live: "of 15 live tasks of a public benchmark, in four full runs · the web pages ran on the strongest model, not the default",
      rules: "everyday commands right with no model, in spanish and in english, over made-up screens",
      difficult: "of 28 difficult interface tasks in spanish across four runs of the same code · agent duration medians 3.5 to 3.9 s",
    },
    launch: "Live tasks: 10 web pages and 5 games that go on while the agent thinks, one try each, on an M3 Pro. Measured by us, not an entry on the benchmark's site. The web pages ran on the strongest model, which is not the default: one run of those ten on the balanced model solved 3. The code changed between runs, some of it was built while working on these tasks, and two games of run 3 were not run and count as lost. The time, the cost and the runs that went worse are in documentation/BENCHMARKS.md, in the repository.",
    basis: "Baseline of 18 dec 2026. Medians are agent duration on successful tasks run as text requests; they do not measure page readiness, voice or full end-to-end time.",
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
    "Airflow maneja tu Mac con la ", ["voz"], ". Puede actuar ", ["antes de que termines"], " la frase. El audio del micrófono se queda ",
    ["en tu Mac"], " salvo que empieces una conversación en vivo. Unas ", ["reglas en tu Mac"], " resuelven las órdenes de todos los días, sin modelo. El modelo local chico que elige controles todavía no está publicado. El planificador en la nube es opcional.",
  ],
  second: ["abrí safari", "apretá exportar", "escribí una nota y guardala", "el segundo"],
  secondTail: " ya funcionan en macOS, desde el código. Windows y Linux vienen después.",
  soon: ["windows", "linux"],
  github: "github",
  download: "correlo desde el código",
  requires: "macOS 14+ · Apple silicon · todavía no hay una app firmada para descargar",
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
  clipsLink: "3 clips",
  bench: {
    title: "benchmarks",
    about: "tareas en vivo y órdenes de todos los días del 22 dic 2026, las cuatro corridas completas y no solo la mejor. las otras pestañas son una línea base anterior, del 18 dic 2026.",
    tabs: {
      live: "tareas en vivo", rules: "sin modelo", spoken: "órdenes habladas", apps: "tareas de apps", web: "tareas web", sight: "tareas de vista",
      clicks: "clics escritos", difficult: "interfaces difíciles", background: "segundo plano",
    },
    stamp: { launch: "m3 pro · 22 dic 2026", baseline: "m3 pro · chrome · 18 dic 2026" },
    head: { result: "resultado", tasks: "tareas", completed: "completadas" },
    languages: { es: "español", en: "inglés" },
    rows: {
      spoken: "español · 50 órdenes habladas", spanish: "español", english: "inglés", written: "clics escritos de vista",
      run1: "corrida 1", run2: "corrida 2", run3: "corrida 3", run4: "corrida 4",
      finderFirst: "tareas de Finder antes que las del navegador (es)", ownOrder: "en su propio orden (es)",
    },
    told: {
      live: "8 de 15 en promedio · las diez tareas web de una corrida costaron unos US$16 con el modelo más fuerte · un juego ganado costó cerca de US$0,01",
      rules: "órdenes de todos los días para las que no se escribieron las reglas · se deciden en tu mac en cerca de un milisegundo · pantallas inventadas, no una real",
    },
    timing: { firstAction: "primera acción", p90: "p90", median: "duración mediana del agente", medians: "medianas de duración del agente", to: "a" },
    own: {
      live: "de 15 tareas en vivo de un benchmark público, en cuatro corridas completas · las páginas web se corrieron con el modelo más fuerte, que no es el predeterminado",
      rules: "órdenes de todos los días acertadas sin modelo, en español y en inglés, en pantallas inventadas",
      difficult: "de 28 tareas de interfaz difícil en español en cuatro corridas del mismo código · medianas de duración del agente de 3.5 a 3.9 s",
    },
    launch: "Tareas en vivo: 10 páginas web y 5 juegos que siguen mientras el agente piensa, un intento cada una, en una M3 Pro. Lo medimos nosotros y no está en el sitio del benchmark. Las páginas web se corrieron con el modelo más fuerte, que no es el predeterminado: una corrida de esas diez con el modelo equilibrado resolvió 3. El código cambió entre corridas, una parte se hizo trabajando sobre estas mismas tareas, y dos juegos de la corrida 3 no se corrieron y cuentan como perdidos. El tiempo, el costo y las corridas que salieron peor están en documentation/BENCHMARKS.md, en el repositorio.",
    basis: "Línea base del 18 dic 2026. Las medianas son duración del agente en tareas completadas corridas como solicitudes de texto; no miden cuándo la página queda lista, la voz ni el tiempo de punta a punta.",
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
