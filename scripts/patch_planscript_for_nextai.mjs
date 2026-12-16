#!/usr/bin/env node
/**
 * Apply narrow, reproducible NextAI improvements to the pinned MIT PlanScript
 * solver. The patch keeps strict reachability enabled and makes solver variants
 * materially different instead of repeating the same greedy placement.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const sourceRoot = path.join(root, "research/vendor/planscript/src/solver");

function replaceOnce(file, before, after, label) {
  const source = fs.readFileSync(file, "utf8");
  // An empty replacement is intentional for removal patches. Since every
  // string includes "", testing includes(after) would incorrectly skip them.
  if ((after.length > 0 && source.includes(after)) ||
      (after.length === 0 && !source.includes(before))) {
    console.log("NEXTAI_PLANSCRIPT_PATCH=" + label + ":ALREADY_APPLIED");
    return;
  }
  const count = source.split(before).length - 1;
  if (count !== 1) {
    throw new Error(label + ": expected exactly one source match, found " + count);
  }
  fs.writeFileSync(file, source.replace(before, after), "utf8");
  console.log("NEXTAI_PLANSCRIPT_PATCH=" + label + ":APPLIED");
}

for (const relative of ["index.ts", "layout/placer.ts", "layout/candidates.ts", "constraints/hard.ts"]) {
  const target = path.join(sourceRoot, relative);
  if (!fs.existsSync(target)) throw new Error("Pinned PlanScript source is missing: " + target);
}

const placer = path.join(sourceRoot, "layout/placer.ts");
replaceOnce(
  placer,
  `  touchesExterior,
} from '../types.js';
`,
  `  touchesExterior,
  rectsAdjacent,
  sharedEdgeLength,
} from '../types.js';
`,
  "CONNECTED_GRAPH_GEOMETRY_IMPORT"
);

replaceOnce(
  placer,
  `import type { LayoutIntent, RoomSpec } from '../intent/types.js';
`,
  `import { checkArchitecturalRules } from '../access/rules.js';
import type { LayoutIntent, RoomSpec } from '../intent/types.js';
`,
  "ARCHITECTURAL_DOOR_RULE_IMPORT"
);

replaceOnce(
  placer,
  `  /** Max candidates to evaluate per room */
  maxCandidatesPerRoom?: number;
`,
  `  /** Max candidates to evaluate per room */
  maxCandidatesPerRoom?: number;
  /** Deterministic candidate offset used to create distinct solver variants */
  candidateOffset?: number;
  /** Rotate non-circulation room groups during solver variant search */
  roomOrderOffset?: number;
`,
  "CANDIDATE_OFFSET_OPTION"
);
replaceOnce(
  placer,
  `  const { maxCandidatesPerRoom = 15 } = options;
`,
  `  const { maxCandidatesPerRoom = 15, candidateOffset = 0 } = options;
`,
  "CANDIDATE_OFFSET_READ"
);
replaceOnce(
  placer,
  `  const { maxCandidatesPerRoom = 15, candidateOffset = 0 } = options;
`,
  `  const { maxCandidatesPerRoom = 15, candidateOffset = 0, roomOrderOffset = 0 } = options;
  const roomSpecs = new Map<string, RoomSpec>(intent.rooms.map(spec => [spec.id, spec] as const));
`,
  "ROOM_ORDER_OFFSET_READ"
);

replaceOnce(
  placer,
  `  // Order rooms by placement priority and identify attached rooms
  const { orderedRooms, attachedRoomsMap } = orderRoomsWithAttached(intent.rooms);
`,
  `  // Keep the entrance/circulation spine fixed while rotating the remaining
  // owner-plus-attached-room groups to explore different spatial topologies.
  const ordering = orderRoomsWithAttached(intent.rooms);
  const { attachedRoomsMap } = ordering;
  const baseOrder = ordering.orderedRooms;
  const attachedIds = new Set<string>();
  for (const attached of attachedRoomsMap.values()) {
    for (const room of attached) attachedIds.add(room.id);
  }
  const entryRoom = baseOrder.find(room =>
    Boolean(room.hasExteriorDoor) || ['entry', 'foyer', 'entrance'].includes(room.type) ||
    Boolean(room.mustTouchEdge)
  );
  const spine = baseOrder.filter(room =>
    room.isCirculation || ['hall', 'corridor', 'foyer', 'stairwell'].includes(room.type) ||
    Boolean(room.hasExteriorDoor) || Boolean(room.mustTouchEdge)
  );
  const spineIds = new Set(spine.map(room => room.id));
  const movable = baseOrder.filter(room => !spineIds.has(room.id) && !attachedIds.has(room.id));
  const spineGroups = spine.filter(room => room.id !== entryRoom?.id)
    .map(room => [room, ...(attachedRoomsMap.get(room.id) ?? [])]);
  const groups = movable.map(room => [room, ...(attachedRoomsMap.get(room.id) ?? [])]);
  const offset = groups.length > 0 ? Math.abs(Math.trunc(roomOrderOffset)) % groups.length : 0;
  const rotated = groups.slice(offset).concat(groups.slice(0, offset));
  const entryGroup = entryRoom ? [entryRoom, ...(attachedRoomsMap.get(entryRoom.id) ?? [])] : [];
  const orderedRooms = [...entryGroup, ...spineGroups.flat(), ...rotated.flat()];
`,
  "ROOM_ORDER_VARIANTS"
);

replaceOnce(
  placer,
  `      // Place best candidate
      const best = candidates[0];
      placeRoom(state, room, best, frame);
`,
  `      // Select a deterministic alternate candidate for this solver variant.
      // All candidates still pass the same hard geometric checks and score ordering.
      const roomIndex = orderedRooms.findIndex(item => item.id === room.id);
      const selectedIndex = Math.abs(Math.trunc(candidateOffset) + roomIndex) % candidates.length;
      const selected = candidates[selectedIndex];
      placeRoom(state, room, selected, frame);
`,
  "DISTINCT_VARIANT_PLACEMENT"
);

replaceOnce(
  placer,
  `      // Select a deterministic alternate candidate for this solver variant.
      // All candidates still pass the same hard geometric checks and score ordering.
      const roomIndex = orderedRooms.findIndex(item => item.id === room.id);
      const selectedIndex = Math.abs(Math.trunc(candidateOffset) + roomIndex) % candidates.length;
      const selected = candidates[selectedIndex];
      placeRoom(state, room, selected, frame);
`,
  `      // The entry foyer seeds the physical room graph.
      const roomIndex = orderedRooms.findIndex(item => item.id === room.id);
      if (placedRooms.length === 0) {
        const selectedIndex = Math.abs(Math.trunc(candidateOffset) + roomIndex) % candidates.length;
        placeRoom(state, room, candidates[selectedIndex], frame);
        continue;
      }

      // Every subsequent room must join the connected room graph.
      // Explicit adjacency targets take priority, then circulation rooms.
      const declared = new Set(room.adjacentTo ?? []);
      const declaredTargets = placedRooms.filter(placed => declared.has(placed.id));
      const attachedOwner = Array.from(attachedRoomsMap.entries())
        .find(([, attached]) => attached.some(item => item.id === room.id));
      const ownerTargets = attachedOwner
        ? placedRooms.filter(placed => placed.id === attachedOwner[0])
        : [];
      const circulationTargets = placedRooms.filter(placed =>
        ['foyer', 'hall', 'corridor', 'stairwell'].includes(placed.type)
      );
      // Try preferred adjacency first, then attached owner, circulation, and
      // finally any connected room. A preference must not fragment the graph.
      const targetGroups = [
        declaredTargets, ownerTargets, circulationTargets, placedRooms
      ].filter(group => group.length > 0);
      const findConnected = (pool: Candidate[]) => {
        for (const targetGroup of targetGroups) {
          const matches = pool.filter(candidate => {
            const proposedRoom: PlacedRoom = {
              id: room.id,
              rect: candidate.rect,
              label: room.label || room.id,
              type: room.type,
            };
            return targetGroup.some(target => {
              if (!rectsAdjacent(candidate.rect, target.rect) ||
                  sharedEdgeLength(candidate.rect, target.rect) < Number(intent.defaults.doorWidth ?? 0.9)) {
                return false;
              }
              const targetSpec = roomSpecs.get(target.id);
              if (room.type === 'bedroom') {
                const targetIsCirculation = Boolean(targetSpec?.isCirculation) ||
                  ['hall', 'corridor', 'foyer', 'stairwell'].includes(targetSpec?.type ?? target.type);
                const targetIsOwnedEnsuiteOrCloset = Boolean(targetSpec &&
                  ['bath', 'ensuite', 'closet'].includes(targetSpec.type) &&
                  (targetSpec.adjacentTo ?? []).includes(room.id));
                if (!targetIsCirculation && !targetIsOwnedEnsuiteOrCloset) return false;
              }
              return checkArchitecturalRules(proposedRoom, target, intent, roomSpecs) === null;
            });
          });
          if (matches.length > 0) return matches;
        }
        return [] as Candidate[];
      };
      let connectedCandidates = findConnected(candidates);
      let placementPool = candidates;

      // Preferred zones can contain geometrically valid but unreachable
      // positions. Actually regenerate the room candidates across the entire
      // footprint before falling back to any disconnected placement.
      if (connectedCandidates.length === 0 && preferredCells.length < validCells.length) {
        // Use a coarser grid only in this recovery pass; the normal
        // preferred-zone placement retains the upstream 0.2 m sampling.
        const expanded = generateAndScoreCandidates(
          room, validCells, frame, placedRooms, intent, attachedRooms, 0.4
        );
        // Filter connectivity before score truncation so an accessible
        // candidate lower in the ranked list can still be selected.
        placementPool = expanded.candidates.slice(0, Math.max(maxCandidatesPerRoom * 8, 320));
        connectedCandidates = findConnected(placementPool);
        if (connectedCandidates.length === 0) {
          placementPool = placementPool.slice(0, maxCandidatesPerRoom);
        }
      }

      // Every connected candidate still passes the same room geometry,
      // exterior, adjacency and door-width checks. If none exists anywhere,
      // retain a geometrically valid candidate so the final graph validator
      // can reject this variant and let the next deterministic variant try.
      const placementCandidates = connectedCandidates.length > 0
        ? connectedCandidates
        : (placementPool.length > 0 ? placementPool : result.candidates);
      if (placementCandidates.length === 0) {
        const failure = analyzeFailure(room, result.rejectionSummary, preferredCells, validCells, placedRooms);
        failureReasons.push(failure);
        continue;
      }
      const selectedIndex = Math.abs(Math.trunc(candidateOffset) + roomIndex) % placementCandidates.length;
      placeRoom(state, room, placementCandidates[selectedIndex], frame);
`,
  "CONNECTED_ROOM_GRAPH_PLACEMENT"
);


replaceOnce(
  placer,
  `function generateAndScoreCandidates(
  room: RoomSpec,
  cells: { bandId: string; depthId: string; rect: Rect; insideFootprint: boolean }[],
  frame: LayoutFrame,
  placedRooms: PlacedRoom[],
  intent: LayoutIntent,
  attachedRooms?: RoomSpec[]
): CandidateGenerationResult {`,
  `function generateAndScoreCandidates(
  room: RoomSpec,
  cells: { bandId: string; depthId: string; rect: Rect; insideFootprint: boolean }[],
  frame: LayoutFrame,
  placedRooms: PlacedRoom[],
  intent: LayoutIntent,
  attachedRooms?: RoomSpec[],
  positionStep?: number
): CandidateGenerationResult {`,
  "RECOVERY_POSITION_STEP_SIGNATURE"
);

replaceOnce(
  placer,
  `    reservedArea,
  });
`,
  `    reservedArea,
    positionStep,
  });
`,
  "RECOVERY_POSITION_STEP_CANDIDATE_OPTION"
);

const candidates = path.join(sourceRoot, "layout/candidates.ts");
replaceOnce(
  candidates,
  "const extendedTolerance = isAdjacentPosition ? 1.0 : cellTolerance;",
  "const extendedTolerance = isAdjacentPosition ? Math.max(width, height) + 0.05 : cellTolerance;",
  "ROOM_ACCESS_CANDIDATE_CELL_EXPANSION"
);

replaceOnce(
  candidates,
  `  const sizes: SizeOption[] = [];
  `,
  `  const sizes: SizeOption[] = [];
  const validSizes = () => sizes.filter(({ width, height }) =>
    // Minimum dimensions are provisional until post-placement gap filling;
    // the evaluator rejects any final room that remains below minimum.
    width <= cellWidth + 0.01 &&
    height <= cellHeight + 0.01 &&
    (room.maxWidth === undefined || width <= room.maxWidth + 0.01) &&
    (room.maxHeight === undefined || height <= room.maxHeight + 0.01) &&
    // PlanScript permits a 95% provisional area because the following
    // iterative gap-fill pass may enlarge it. Final acceptance still enforces
    // the full requested minArea.
    width * height >= room.minArea * 0.95 - 0.01 &&
    (room.maxArea === undefined || width * height <= room.maxArea + 0.01)
  );
  `,
  "STRICT_ROOM_DIMENSION_CANDIDATE_FILTER"
);
replaceOnce(
  candidates,
  `    return sizes;`,
  `    return validSizes();`,
  "STRICT_ROOM_DIMENSION_FILL_CELL_FILTER"
);
replaceOnce(
  candidates,
  `  return sizes;
}

interface PositionOption {
`,
  `  return validSizes();
}

interface PositionOption {
`,
  "STRICT_ROOM_DIMENSION_FINAL_FILTER"
);

replaceOnce(
  candidates,
  `  // Calculate target area, capped by available space if we need to reserve for attached rooms
  let targetArea = room.targetArea ?? room.minArea * 1.1;
`,
  `  // When an externally exposed room must also connect to a circulation room
  // across the opposite side of its band, target-area-only dimensions can be
  // too narrow to satisfy both constraints. Generate edge-to-edge candidates
  // in either axis, while preserving the room's actual min/max dimensions.
  const hasAccessTarget = (room.needsAccessFrom?.length ?? 0) > 0 ||
    (room.adjacentTo?.length ?? 0) > 0;
  if (room.mustTouchExterior && hasAccessTarget) {
    const addSpanCandidate = (width: number, height: number) => {
      const w = snap(width);
      const h = snap(height);
      if (w < (room.minWidth ?? 0) - 0.01 ||
          h < (room.minHeight ?? 0) - 0.01 ||
          w > cellWidth + 0.01 || h > cellHeight + 0.01 ||
          (room.maxWidth !== undefined && w > room.maxWidth + 0.01) ||
          (room.maxHeight !== undefined && h > room.maxHeight + 0.01) ||
          w * h < room.minArea - 0.01) return;
      if (!sizes.some(s => Math.abs(s.width - w) < 0.05 && Math.abs(s.height - h) < 0.05)) {
        sizes.push({ width: w, height: h });
      }
    };

    // Span the complete band width; size the room's depth from its minimum
    // usable depth and area. Also test the target-area depth for better variety.
    if (cellWidth >= (room.minWidth ?? 0)) {
      const minimumHeight = Math.max(room.minHeight ?? 0, room.minArea / cellWidth);
      addSpanCandidate(cellWidth, minimumHeight);
      addSpanCandidate(cellWidth, Math.max(minimumHeight,
        (room.targetArea ?? room.minArea * 1.1) / cellWidth));
    }

    // The same rule rotated, for footprints where circulation lies across
    // the north/south boundary rather than the east/west boundary.
    if (cellHeight >= (room.minHeight ?? 0)) {
      const minimumWidth = Math.max(room.minWidth ?? 0, room.minArea / cellHeight);
      addSpanCandidate(minimumWidth, cellHeight);
      addSpanCandidate(Math.max(minimumWidth,
        (room.targetArea ?? room.minArea * 1.1) / cellHeight), cellHeight);
    }
  }

  // Calculate target area, capped by available space if we need to reserve for attached rooms
  let targetArea = room.targetArea ?? room.minArea * 1.1;
`,
  "EXTERIOR_TO_CIRCULATION_BAND_SPAN_CANDIDATES"
);

const hard = path.join(sourceRoot, "constraints/hard.ts");
replaceOnce(
  hard,
  `  rectsAdjacent,
  footprintToRect,`,
  `  rectsAdjacent,
  sharedEdgeLength,
  footprintToRect,`,
  "REQUIRED_ACCESS_GEOMETRY_IMPORT"
);
replaceOnce(
  hard,
  `  // Check strict adjacency for ensuite/closet rooms (must be physically adjacent)
  // These rooms MUST be next to their owner - no exceptions
  if (room.isEnsuite || room.type === 'ensuite' || room.type === 'closet') {
    if (room.adjacentTo && room.adjacentTo.length > 0) {
      const ownerRoom = placedRooms.find(p => room.adjacentTo!.includes(p.id));
      if (ownerRoom && !rectsAdjacent(candidateRect, ownerRoom.rect)) {
        return {
          type: 'disconnected',
          roomId: room.id,
          otherRoomId: ownerRoom.id,
          message: \`Room \${room.id} must be adjacent to \${ownerRoom.id}\`,
        };
      }
    }
  }

  return null;`,
  `  // Check strict adjacency for ensuite/closet rooms (must be physically adjacent)
  // These rooms MUST be next to their owner - no exceptions
  if (room.isEnsuite || room.type === 'ensuite' || room.type === 'closet') {
    if (room.adjacentTo && room.adjacentTo.length > 0) {
      const ownerRoom = placedRooms.find(p => room.adjacentTo!.includes(p.id));
      if (ownerRoom && !rectsAdjacent(candidateRect, ownerRoom.rect)) {
        return {
          type: 'disconnected',
          roomId: room.id,
          otherRoomId: ownerRoom.id,
          message: \`Room \${room.id} must be adjacent to \${ownerRoom.id}\`,
        };
      }
    }
  }

  // NextAI required access links are physical architectural constraints, not
  // just preferences. Every declared target must have a usable shared edge.
  const minimumAccessEdge = intent.defaults.doorWidth ?? 0.9;
  const accessTargets = room.needsAccessFrom ?? [];
  const placedAccessTargets = placedRooms.filter(target => accessTargets.includes(target.id));
  // The listed rooms are acceptable access providers. At least one must
  // connect; requiring every alternative creates avoidable over-constraint.
  if (accessTargets.length > 0 && placedAccessTargets.length > 0 &&
      !placedAccessTargets.some(target => rectsAdjacent(candidateRect, target.rect) &&
        sharedEdgeLength(candidateRect, target.rect) >= minimumAccessEdge)) {
    return {
      type: 'disconnected',
      roomId: room.id,
      otherRoomId: accessTargets.join(', '),
      message: 'Room ' + room.id + ' needs a door-capable connection to at least one of: ' + accessTargets.join(', '),
    };
  }

  // A newly placed room may provide access to an earlier-placed dependent.
  // Only require this edge when no other acceptable provider already connects.
  for (const dependent of placedRooms) {
    const dependentSpec = intent.rooms.find(spec => spec.id === dependent.id);
    const targets = dependentSpec?.needsAccessFrom ?? [];
    if (!targets.includes(room.id)) continue;
    const otherProviderAlreadyConnects = targets.some(targetId => {
      if (targetId === room.id) return false;
      const provider = placedRooms.find(placed => placed.id === targetId);
      return provider && rectsAdjacent(dependent.rect, provider.rect) &&
        sharedEdgeLength(dependent.rect, provider.rect) >= minimumAccessEdge;
    });
    if (!otherProviderAlreadyConnects &&
        (!rectsAdjacent(candidateRect, dependent.rect) ||
         sharedEdgeLength(candidateRect, dependent.rect) < minimumAccessEdge)) {
      return {
        type: 'disconnected',
        roomId: room.id,
        otherRoomId: dependent.id,
        message: 'Room ' + room.id + ' must provide a door-capable access edge to ' + dependent.id,
      };
    }
  }

  return null;`,
  "REQUIRED_ACCESS_CANDIDATE_HARD_CONSTRAINT"
);
replaceOnce(
  hard,
  `  // Check overlaps (pairwise)
  if (intent.hard.noOverlap) {`,
  `  // Enforce every explicit needsAccessFrom link in the completed geometry.
  // This is separate from the final door-graph reachability check.
  const minimumAccessEdge = intent.defaults.doorWidth ?? 0.9;
  for (const room of rooms) {
    const spec = roomSpecMap.get(room.id);
    if (!spec) continue;
    const accessTargets = spec.needsAccessFrom ?? [];
    if (accessTargets.length > 0) {
      const hasDoorAccess = accessTargets.some(targetId => {
        const target = rooms.find(candidate => candidate.id === targetId);
        return target && rectsAdjacent(room.rect, target.rect) &&
          sharedEdgeLength(room.rect, target.rect) >= minimumAccessEdge;
      });
      if (!hasDoorAccess) {
        violations.push({
          type: 'disconnected',
          roomId: room.id,
          otherRoomId: accessTargets.join(', '),
          message: 'Room ' + room.id + ' requires a door-capable connection to at least one of: ' + accessTargets.join(', '),
        });
      }
    }
  }

  // Check overlaps (pairwise)
  if (intent.hard.noOverlap) {`,
  "REQUIRED_ACCESS_FINAL_HARD_CONSTRAINT"
);

replaceOnce(
  placer,
  `  const adjacentRoomIds = new Set(room.adjacentTo ?? []);`,
  `  const adjacentRoomIds = new Set([
    ...(room.adjacentTo ?? []),
    ...(room.needsAccessFrom ?? []),
  ]);`,
  "REQUIRED_ACCESS_ADJACENCY_TARGETS"
);
replaceOnce(
  placer,
  `      if (!placedSpec?.adjacentTo) continue;
      
      // Check if they share any adjacentTo targets
      const sharedTargets = room.adjacentTo.filter(t => placedSpec.adjacentTo!.includes(t));`,
  `      if (!placedSpec) continue;

      // If an already-placed room explicitly needs the current room as its
      // access provider, reserve a connected candidate for that dependent.
      if (placedSpec.needsAccessFrom?.includes(room.id)) {
        adjacentRoomIds.add(placedRoom.id);
      }

      // Check if they share any adjacentTo targets
      const sharedTargets = (room.adjacentTo ?? []).filter(t =>
        (placedSpec.adjacentTo ?? []).includes(t)
      );`,
  "REQUIRED_ACCESS_REVERSE_DEPENDENCIES"
);

const solver = path.join(sourceRoot, "index.ts");
replaceOnce(
  solver,
  `    let bestState: PlanState | null = null;
    let bestScore: ScoreBreakdown | null = null;

    for (let v = 0; v < variants; v++) {
      // Place rooms
      const state = placeRooms(normalized, frame, options.placer);
`,
  `    let bestState: PlanState | null = null;
    let bestScore: ScoreBreakdown | null = null;
    let lastReachabilityError: string | null = null;
    let lastReachabilityState: PlanState | null = null;

    for (let v = 0; v < variants; v++) {
      // Each variant explores a different deterministic candidate rank.
      const state = placeRooms(normalized, frame, {
        ...options.placer,
        candidateOffset: v,
        roomOrderOffset: v,
        maxCandidatesPerRoom: Math.max(options.placer?.maxCandidatesPerRoom ?? 15, 40),
      });
`,
  "VARIANT_SEARCH"
);

replaceOnce(
  solver,
  `      // Generate corridor if needed and enabled
      // Skip if intent already has circulation rooms defined
      const hasCirculationRooms = normalized.rooms.some(r => 
        r.isCirculation || ['hall', 'corridor', 'foyer'].includes(r.type)
      );
      
      if (enableCorridor && !hasCirculationRooms) {
        const corridor = generateCorridor(state, normalized, frame);
        if (corridor && validateCorridor(corridor, state, normalized)) {
          // Add corridor as a room
          const corridorRoom: PlacedRoom = {
            id: 'corridor',
            rect: corridor.rect ?? {
              x1: Math.min(...corridor.polygon.map(p => p.x)),
              y1: Math.min(...corridor.polygon.map(p => p.y)),
              x2: Math.max(...corridor.polygon.map(p => p.x)),
              y2: Math.max(...corridor.polygon.map(p => p.y)),
            },
            label: 'Hallway',
            type: 'hall',
          };
          state.placed.set('corridor', corridorRoom);
          state.corridorPolygon = corridor.polygon;

          if (debug) {
            console.log(\`Variant \${v + 1}: Generated corridor with \${corridor.segments.length} segment(s)\`);
          }
        }
      } else if (debug && hasCirculationRooms) {
        console.log(\`Variant \${v + 1}: Skipping auto-corridor (intent has circulation rooms)\`);
      }

      // Note: Reachability is validated after door placement

      // Score
`,
  `      // Corridor generation itself checks whether geometric room groups are
      // disconnected. Try it even when a foyer/hall already exists; one
      // circulation room does not prove that every room group is connected.
      if (enableCorridor) {
        const corridor = generateCorridor(state, normalized, frame);
        if (corridor && validateCorridor(corridor, state, normalized)) {
          const corridorRoom: PlacedRoom = {
            id: 'corridor',
            rect: corridor.rect ?? {
              x1: Math.min(...corridor.polygon.map(p => p.x)),
              y1: Math.min(...corridor.polygon.map(p => p.y)),
              x2: Math.max(...corridor.polygon.map(p => p.x)),
              y2: Math.max(...corridor.polygon.map(p => p.y)),
            },
            label: 'Hallway',
            type: 'hall',
          };
          state.placed.set('corridor', corridorRoom);
          state.corridorPolygon = corridor.polygon;
          if (debug) {
            console.log(\`Variant \${v + 1}: Generated corridor with \${corridor.segments.length} segment(s)\`);
          }
        }
      }

      // Place openings for this candidate before selecting it. A candidate
      // with unreachable rooms is not eligible to become the winning layout.
      resetOpeningCounter();
      placeOpenings(state, normalized, frame);
      const reachabilityError = validateReachability(normalized, state);
      if (reachabilityError && normalized.hard.allRoomsReachable !== false) {
        lastReachabilityError = reachabilityError;
        lastReachabilityState = state;
        if (debug) {
          console.log(\`Variant \${v + 1}: rejected by reachability: \${reachabilityError}\`);
        }
        continue;
      }

      // Score
`,
  "CONNECTIVITY_GATED_VARIANTS"
);

replaceOnce(
  solver,
  `    if (!bestState) {
      // Build a helpful error message from failure reasons
`,
  `    if (!bestState && lastReachabilityError) {
      return {
        success: false,
        error: 'No candidate layout satisfied the all-rooms-reachable requirement',
        partialState: lastReachabilityState ?? undefined,
        violations: [lastReachabilityError],
        inspectTrace: trace ?? undefined,
      };
    }

    if (!bestState) {
      // Build a helpful error message from failure reasons
`,
  "REACHABILITY_FAILURE_RECEIPT"
);

replaceOnce(
  solver,
  `    // Place openings (doors, windows) - respecting access rules
    resetOpeningCounter();
    placeOpenings(bestState, normalized, frame);

`,
  "",
  "NO_DUPLICATE_OPENING_PASS"
);

console.log("NEXTAI_PLANSCRIPT_PATCH=COMPLETE");
