/** The diagrams: where each stage sits and what feeds what. The words are in lib/graph-copy.ts. */
export type Stage = { id: string; x: number; y: number };
export type Graph = {
  id: "pipeline" | "leaves" | "asks" | "sight";
  height: number;
  first: string;
  stages: Stage[];
  links: [string, string][];
  border?: number;
};

export const WIDTH = 900;

export const GRAPHS: Graph[] = [
  {
    id: "pipeline",
    height: 340,
    first: "rules",
    stages: [
      { id: "voice", x: 48, y: 170 }, { id: "speech", x: 190, y: 170 }, { id: "words", x: 326, y: 170 },
      { id: "rules", x: 452, y: 52 }, { id: "memory", x: 462, y: 118 }, { id: "local", x: 478, y: 200 },
      { id: "screen", x: 296, y: 296 }, { id: "planner", x: 510, y: 296 }, { id: "line", x: 640, y: 150 },
      { id: "gate", x: 760, y: 150 }, { id: "asks", x: 800, y: 262 }, { id: "app", x: 858, y: 60 },
    ],
    links: [
      ["voice", "speech"], ["speech", "words"], ["words", "rules"], ["words", "memory"], ["words", "local"],
      ["screen", "local"], ["screen", "planner"], ["local", "planner"], ["rules", "line"], ["memory", "line"],
      ["local", "line"], ["planner", "line"], ["line", "gate"], ["gate", "app"], ["gate", "asks"], ["asks", "app"],
    ],
  },
  {
    id: "leaves",
    height: 320,
    first: "pixels",
    border: 668,
    stages: [
      { id: "voice", x: 78, y: 48 }, { id: "pixels", x: 78, y: 122 }, { id: "secret", x: 78, y: 196 }, { id: "private", x: 78, y: 270 },
      { id: "speech", x: 250, y: 48 }, { id: "reader", x: 250, y: 122 }, { id: "vault", x: 250, y: 196 }, { id: "list", x: 250, y: 270 },
      { id: "words", x: 484, y: 48 }, { id: "names", x: 484, y: 122 }, { id: "mask", x: 484, y: 196 }, { id: "stays", x: 484, y: 270 },
      { id: "typed", x: 596, y: 240 }, { id: "planner", x: 790, y: 122 },
    ],
    links: [
      ["voice", "speech"], ["speech", "words"], ["pixels", "reader"], ["reader", "names"], ["secret", "vault"],
      ["vault", "mask"], ["vault", "typed"], ["private", "list"], ["list", "stays"], ["words", "planner"],
      ["names", "planner"], ["mask", "planner"],
    ],
  },
  {
    id: "asks",
    height: 340,
    first: "delete",
    stages: [
      { id: "line", x: 52, y: 140 }, { id: "rules", x: 178, y: 140 },
      { id: "send", x: 330, y: 36 }, { id: "delete", x: 334, y: 88 }, { id: "pay", x: 326, y: 140 },
      { id: "secret", x: 356, y: 192 }, { id: "terminal", x: 344, y: 244 }, { id: "safe", x: 392, y: 306 },
      { id: "asks", x: 530, y: 140 }, { id: "yes", x: 650, y: 84 }, { id: "no", x: 650, y: 196 },
      { id: "runs", x: 800, y: 84 }, { id: "halt", x: 800, y: 196 }, { id: "now", x: 680, y: 306 },
      { id: "escape", x: 60, y: 306 }, { id: "stop", x: 196, y: 306 },
    ],
    links: [
      ["line", "rules"], ["rules", "send"], ["rules", "delete"], ["rules", "pay"], ["rules", "secret"], ["rules", "terminal"],
      ["rules", "safe"], ["send", "asks"], ["delete", "asks"], ["pay", "asks"], ["secret", "asks"], ["terminal", "asks"],
      ["asks", "yes"], ["asks", "no"], ["yes", "runs"], ["no", "halt"], ["safe", "now"], ["escape", "stop"],
    ],
  },
  {
    id: "sight",
    height: 340,
    first: "written",
    stages: [
      { id: "words", x: 56, y: 150 },
      { id: "named", x: 244, y: 50 }, { id: "fast", x: 452, y: 50 }, { id: "press", x: 664, y: 50 },
      { id: "bare", x: 244, y: 250 }, { id: "written", x: 444, y: 170 }, { id: "read", x: 640, y: 170 },
      { id: "picture", x: 440, y: 312 }, { id: "planner", x: 600, y: 312 }, { id: "point", x: 730, y: 312 },
      { id: "gate", x: 842, y: 240 }, { id: "click", x: 842, y: 140 },
    ],
    links: [
      ["words", "named"], ["named", "fast"], ["fast", "press"], ["words", "bare"], ["bare", "written"], ["written", "read"],
      ["read", "gate"], ["bare", "picture"], ["picture", "planner"], ["planner", "point"], ["point", "gate"], ["gate", "click"],
    ],
  },
];

/** Every stage that can be reached from one, with how many links away it is. */
export function reach(graph: Graph, from: string): Map<string, number> {
  const depth = new Map<string, number>([[from, 0]]);
  const queue = [from];
  while (queue.length) {
    const at = queue.shift() as string;
    for (const [source, target] of graph.links) {
      if (source === at && !depth.has(target)) {
        depth.set(target, (depth.get(at) ?? 0) + 1);
        queue.push(target);
      }
    }
  }
  return depth;
}
