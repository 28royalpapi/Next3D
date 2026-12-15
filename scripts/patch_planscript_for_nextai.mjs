#!/usr/bin/env node
/**
 * Apply the small, documented NextAI compatibility patch to the pinned
 * upstream PlanScript source. A foyer is an entry room, not proof that a
 * complete corridor network already exists.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const target = path.join(root, "research/vendor/planscript/src/solver/index.ts");
const before = "const hasCirculationRooms = normalized.rooms.some(r => \n        r.isCirculation || ['hall', 'corridor', 'foyer'].includes(r.type)\n      );";
const after = "const hasCirculationRooms = normalized.rooms.some(r => \n        r.isCirculation || ['hall', 'corridor'].includes(r.type)\n      );";
if (!fs.existsSync(target)) throw new Error("Pinned PlanScript solver source is missing: " + target);
const source = fs.readFileSync(target, "utf8");
if (source.includes(after)) {
  console.log("NEXTAI_PLANSCRIPT_PATCH=ALREADY_APPLIED");
} else {
  const count = source.split(before).length - 1;
  if (count !== 1) throw new Error("Expected exactly one foyer corridor-gate source match; found " + count);
  fs.writeFileSync(target, source.replace(before, after), "utf8");
  console.log("NEXTAI_PLANSCRIPT_PATCH=APPLIED");
}
