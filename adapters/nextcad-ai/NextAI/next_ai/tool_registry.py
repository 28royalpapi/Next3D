"""Machine-readable tool catalogue and dispatcher for NextAI."""
from __future__ import annotations

import math
import re

from . import engineering_skills, freecad_tools, knowledge

TOOL_SCHEMA_VERSION = "1.0.0"

_TOOL_TOKEN = re.compile(r"[a-zA-Z][a-zA-Z0-9_+-]{1,}")
_TOOL_STOP = {"create", "native", "tool", "the", "with", "from", "and", "for", "use", "read", "only"}
_TOOL_SYNONYMS = {
    "wall": {"arch", "partition", "wire", "draft", "rectangle", "dimension", "text"},
    "bedroom": {"room", "residential", "wall", "wire", "text", "dimension", "bed", "wardrobe", "furniture", "box", "part", "floor", "arch"},
    "bed": {"bedroom", "furniture", "box", "part"},
    "wardrobe": {"bedroom", "furniture", "box", "part"},
    "furniture": {"bed", "wardrobe", "bedroom", "box", "part"},
    "room": {"space", "wall", "wire", "text", "dimension"},
    "house": {"building", "arch", "wall", "roof", "floor", "room"},
    "bungalow": {"house", "building", "arch", "wall", "room"},
    "water": {"tower", "tank", "cylinder", "structure", "column", "beam"},
    "tower": {"water", "tank", "cylinder", "structure", "column", "beam"},
    "tank": {"water", "tower", "cylinder", "cone", "structure"},
    "column": {"structure", "cylinder", "arch", "box"},
    "beam": {"structure", "arch", "box", "line"},
    "gear": {"mechanical", "shaft", "circle", "sketch", "pattern", "boolean"},
    "shaft": {"cylinder", "circle", "sketch", "pad", "pocket", "transform"},
    "hole": {"circle", "sketch", "pocket", "partdesign"},
    "automotive": {"vehicle", "car", "chassis", "box", "cylinder", "duplicate", "transform"},
    "vehicle": {"car", "chassis", "box", "cylinder", "duplicate", "transform"},
    "car": {"vehicle", "chassis", "box", "cylinder", "duplicate", "transform"},
    "cabinet": {"panel", "electrical", "enclosure", "box", "text", "dimension"},
    "electrical": {"panel", "cabinet", "enclosure", "box", "text", "dimension"},
    "panel": {"cabinet", "electrical", "enclosure", "box", "text", "dimension"},
    "road": {"civil", "line", "wire", "rectangle", "dimension"},
    "drainage": {"pipe", "civil", "line", "wire", "cylinder", "dimension"},
    "pipe": {"drainage", "cylinder", "line", "wire"},
    "schedule": {"spreadsheet", "table", "component", "model", "quantity"},
    "table": {"spreadsheet", "schedule", "component", "quantity"},
    "drawing": {"dimension", "text", "techdraw", "sheet", "view"},
    "fillet": {"edge", "radius", "partdesign"},
    "chamfer": {"edge", "size", "partdesign"},
    "pattern": {"linear", "polar", "occurrence", "array"},
}

TOOLS = [
    {
        "name": "create_model_schedule",
        "description": "Create a native Spreadsheet schedule from actual model objects. Reports native IDs/types, measured bounding-box spans, shape area/volume/topology and exposed dimension properties; blank fields remain blank when the native model does not expose them.",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "pattern": "^[A-Za-z][A-Za-z0-9_]{0,39}$"},
                "label": {"type": "string", "maxLength": 120},
                "object_names": {
                    "type": "array",
                    "items": {"type": "string", "minLength": 1, "maxLength": 120},
                    "maxItems": 200,
                    "uniqueItems": True
                }
            },
            "additionalProperties": False
        },
        "read_only": False,
    },
    {
        "name": "queue_architectural_floor_plan",
        "description": "Submit one complete, user-approved single-storey architectural floor plan to the active FreeCAD native workbench. Use for a confirmed bungalow or a separately approved single level. Requires a separate measured plot boundary and a building floor plate positioned within it. In room_by_room mode, supply each named room as a direct rect {x_mm,y_mm,width_mm,depth_mm}; grid and grid_ref are optional and must be used only when the user explicitly selects grid-based mode. Never require or invent grid axes or grid-cell allocations for room_by_room mode. Room areas, adjacency and the per-floor hosted door/window schedule are validated before native creation. Each room rectangle defines a space, not an automatic four-sided wall box. The native floor-plan contract creates one exterior loop and only real shared internal boundaries by default; unshared room edges remain open unless requested in room.wall_sides. An explicit empty wall_sides list can leave selected shared connections open; a requested side creates that additional partition. A door or window forces its host wall. Shared wall solids are merged once. FreeCAD creates native Arch walls, Arch Spaces, a BuildingPart, room labels and dimensions. The required approved roof object creates a native flat/gable/hip/shed/mansard solid and attaches it to this bungalow's BuildingPart. This tool queues the native operation and does not claim success until the workbench returns its execution receipt. When a roof is supplied, the native builder also creates one combined TechDraw sheet with the complete building's front, rear, left and right elevations; each view references the full building source set including the roof. Elevation save/reopen acceptance remains a release gate; roof coverings, rafters, gutters, drainage and sections are not generated.",
        "parameters": {
            "type": "object",
            "properties": {
                "floor_plan": {
                    "type": "object", "additionalProperties": False,
                    "required": ["schema_version", "units", "plot", "floor_plate", "envelope", "wall_height_mm", "wall_thickness_mm", "rooms", "roof"],
                    "properties": {
                        "schema_version": {"const": "1.0.0"},
                        "units": {"const": "mm"},
                        "building_name": {"type": "string", "maxLength": 120},
                        "building_type": {"type": "string", "maxLength": 80},
                        "storey_name": {"type": "string", "maxLength": 100},
                        "plot": {
                            "type": "object", "additionalProperties": False,
                            "required": ["width_mm", "depth_mm"],
                            "properties": {
                                "width_mm": {"type": "number", "minimum": 1500, "maximum": 100000},
                                "depth_mm": {"type": "number", "minimum": 1500, "maximum": 100000}
                            }
                        },
                        "floor_plate": {
                            "type": "object", "additionalProperties": False,
                            "required": ["x_mm", "y_mm", "width_mm", "depth_mm"],
                            "properties": {
                                "x_mm": {"type": "number", "minimum": 0, "maximum": 100000},
                                "y_mm": {"type": "number", "minimum": 0, "maximum": 100000},
                                "width_mm": {"type": "number", "exclusiveMinimum": 0, "maximum": 100000},
                                "depth_mm": {"type": "number", "exclusiveMinimum": 0, "maximum": 100000}
                            }
                        },
                        "envelope": {
                            "type": "object", "required": ["width_mm", "depth_mm"],
                            "properties": {
                                "width_mm": {"type": "number", "exclusiveMinimum": 0, "maximum": 100000},
                                "depth_mm": {"type": "number", "exclusiveMinimum": 0, "maximum": 100000}
                            }
                        },
                        "wall_height_mm": {"type": "number", "minimum": 2000, "maximum": 10000},
                        "wall_thickness_mm": {"type": "number", "minimum": 50, "maximum": 1000},
                        "grid": {
                            "type": "object", "additionalProperties": False,
                            "required": ["x_axes", "y_axes"],
                            "properties": {
                                "x_axes": {
                                    "type": "array", "minItems": 2,
                                    "items": {
                                        "type": "object", "additionalProperties": False,
                                        "required": ["id", "coordinate_mm"],
                                        "properties": {
                                            "id": {"type": "string", "minLength": 1, "maxLength": 40},
                                            "coordinate_mm": {"type": "number", "minimum": 0, "maximum": 100000}
                                        }
                                    }
                                },
                                "y_axes": {
                                    "type": "array", "minItems": 2,
                                    "items": {
                                        "type": "object", "additionalProperties": False,
                                        "required": ["id", "coordinate_mm"],
                                        "properties": {
                                            "id": {"type": "string", "minLength": 1, "maxLength": 40},
                                            "coordinate_mm": {"type": "number", "minimum": 0, "maximum": 100000}
                                        }
                                    }
                                }
                            }
                        },
                        "design_status": {"enum": ["proposed", "confirmed"]},

                        "roof": {
                            "type": "object", "additionalProperties": False,
                            "required": ["type"],
                            "properties": {
                                "type": {"enum": ["flat", "gable", "hip", "shed", "mansard"]},
                                "pitch_degrees": {"type": "number", "minimum": 0, "maximum": 60},
                                "thickness_mm": {"type": "number", "minimum": 50, "maximum": 500, "default": 150},
                                "overhang_mm": {"type": "number", "minimum": 0, "maximum": 1500, "default": 300},
                                "ridge_direction": {"enum": ["x", "y"], "default": "x"}
                            }
                        },
                        "openings": {
                            "type": "array", "maxItems": 120,
                            "items": {
                                "type": "object", "additionalProperties": False,
                                "required": ["id", "kind", "preset", "room_id", "wall", "offset_mm", "width_mm", "height_mm", "sill_height_mm"],
                                "properties": {
                                    "id": {"type": "string", "minLength": 1, "maxLength": 100},
                                    "kind": {"enum": ["door", "window"]},
                                        "preset": {"enum": [
                                            "Simple door", "Glass door", "Sliding door",
                                            "Fixed", "Open 1-pane", "Open 2-pane", "Sash 2-pane",
                                            "Sliding 2-pane", "Sliding 4-pane", "Awning", "Opening only"
                                        ]},
                                    "room_id": {"type": "string", "minLength": 1, "maxLength": 100},
                                    "wall": {"enum": ["north", "south", "east", "west"]},
                                    "offset_mm": {"type": "number", "minimum": 0},
                                    "width_mm": {"type": "number", "minimum": 300, "maximum": 4000},
                                    "height_mm": {"type": "number", "minimum": 300, "maximum": 10000},
                                    "sill_height_mm": {"type": "number", "minimum": 0, "maximum": 10000},
                                    "destination_room_id": {"type": "string", "minLength": 1, "maxLength": 100},
                                    "placement_context": {"enum": ["exterior", "internal_door", "internal_glazing"]},
                                    "explicit_user_approval": {"type": "boolean"},
                                    "privacy_strategy": {"enum": ["high_sill", "obscure_glazing", "high_sill_and_obscure_glazing", "external_privacy_screen"]},
                                    "placement_source": {"type": "string", "maxLength": 80},
                                    "dimension_status": {"enum": ["proposed", "confirmed"]}
                                }
                            }
                        },
                        "rooms": {
                            "type": "array", "minItems": 1, "maxItems": 500,
                            "items": {
                                "type": "object", "additionalProperties": True,
                                "required": ["id", "name"],
                                "properties": {
                                    "id": {"type": "string", "minLength": 1, "maxLength": 100},
                                    "name": {"type": "string", "minLength": 1, "maxLength": 100},
                                    "space_type": {"type": "string", "maxLength": 40},
                                    "target_area_m2": {"type": "number", "minimum": 0.01},
                                    "min_area_m2": {"type": "number", "minimum": 0.01},
                                    "max_area_m2": {"type": "number", "minimum": 0.01},
                                    "adjacent_to": {"type": "array", "items": {"type": "string", "minLength": 1}},
                                    "wall_sides": {
                                        "type": "array", "uniqueItems": True,
                                        "description": "Physical wall sides for this room: north/south/east/west. Omit wall_sides to use shared partitions by default. If supplied, only listed sides are built as additional walls; omit a shared side on at least one adjoining room to leave that connection open. A scheduled door/window forces its host wall.",
                                        "items": {"enum": ["north", "south", "east", "west"]}
                                    },
                                    "is_entry": {"type": "boolean"},
                                    "dimension_status": {"enum": ["proposed", "confirmed"]},
                                    "grid_ref": {
                                        "type": "object", "additionalProperties": False,
                                        "required": ["x_start", "x_end", "y_start", "y_end"],
                                        "properties": {
                                            "x_start": {"type": "string", "minLength": 1},
                                            "x_end": {"type": "string", "minLength": 1},
                                            "y_start": {"type": "string", "minLength": 1},
                                            "y_end": {"type": "string", "minLength": 1}
                                        }
                                    },
                                    "rect": {
                                        "type": "object", "required": ["x_mm", "y_mm", "width_mm", "depth_mm"],
                                        "properties": {
                                            "x_mm": {"type": "number", "minimum": 0},
                                            "y_mm": {"type": "number", "minimum": 0},
                                            "width_mm": {"type": "number", "minimum": 900},
                                            "depth_mm": {"type": "number", "minimum": 900}
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            },
            "required": ["floor_plan"],
            "additionalProperties": False
        },
        "read_only": False
    },
    {
        "name": "queue_multistorey_building",
        "description": "Submit a complete, user-approved multi-storey architectural building to the active FreeCAD native workbench. Use only after the user has confirmed the plot, a separate floor plate and room schedule for every level, floor-to-floor and clear ceiling dimensions, voids, and one real staircase transition between every adjacent pair of levels. In room_by_room mode, supply independent direct room rectangles in each level's floor_plan.rooms[].rect; the grid and grid_ref fields are optional and may be used only when the user explicitly selects grid-based mode. Never force room_by_room designs into equal grid cells or repeated room boxes. Room rectangles define spaces, not automatic four-sided wall boxes. Create one exterior envelope and only true shared partitions by default; use each room's optional wall_sides array for additional physical wall sides or to choose open shared connections. A door/window forces its host wall and every shared partition is built once. FreeCAD will create native Arch walls/spaces/building parts, slabs and native stair solids, then validate the objects. Supports straight, Nigerian dog-leg and open-well half-turn stairs. This tool queues the native operation; it does not claim success until the FreeCAD workbench returns its execution receipt. Each level's floor_plan can include native Arch-hosted door/window openings; the multi-storey builder passes them to that level's floor-plan builder. Multi-storey hosted-opening save/reopen acceptance is pending. An optional roof specification creates a native FreeCAD roof solid in flat, gable, hip, shed or mansard form and attaches it to the top-storey BuildingPart; the receipt confirms its geometry. The approved roof is included in one combined native TechDraw page containing front, rear, left and right orthographic elevations of the complete building; every view references all requested storeys, stairs, slabs and the roof rather than a single floor. Elevation save/reopen acceptance remains a release gate. Roof coverings, rafters, gutters, drainage and sections are not generated. Multi-storey MEP remains a separately approved operation.",
        "parameters": {
            "type": "object",
            "properties": {
                "building_spec": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["plot", "levels", "staircases", "roof"],
                    "properties": {
                        "plot": {
                            "type": "object", "additionalProperties": False,
                            "required": ["width_mm", "depth_mm"],
                            "properties": {
                                "width_mm": {"type": "number", "exclusiveMinimum": 0, "maximum": 100000},
                                "depth_mm": {"type": "number", "exclusiveMinimum": 0, "maximum": 100000}
                            }
                        },
                        "levels": {
                            "type": "array", "minItems": 2, "maxItems": 100,
                            "items": {
                                "type": "object", "additionalProperties": False,
                                "required": ["level_id", "level_name", "floor_to_floor_height_mm", "clear_ceiling_height_mm", "slab_thickness_mm", "floor_plate", "floor_plan"],
                                "properties": {
                                    "level_id": {"type": "string", "minLength": 1, "maxLength": 80},
                                    "level_name": {"type": "string", "minLength": 1, "maxLength": 100},
                                    "floor_to_floor_height_mm": {"type": "number", "minimum": 2000, "maximum": 20000},
                                    "clear_ceiling_height_mm": {"type": "number", "minimum": 1800, "maximum": 15000},
                                    "slab_thickness_mm": {"type": "number", "minimum": 0, "maximum": 1500},
                                    "ceiling_service_zone_mm": {"type": "number", "minimum": 0, "maximum": 3000, "default": 0},
                                    "floor_plate": {
                                        "type": "object", "additionalProperties": False,
                                        "required": ["x_mm", "y_mm", "width_mm", "depth_mm"],
                                        "properties": {
                                            "x_mm": {"type": "number", "minimum": 0},
                                            "y_mm": {"type": "number", "minimum": 0},
                                            "width_mm": {"type": "number", "exclusiveMinimum": 0},
                                            "depth_mm": {"type": "number", "exclusiveMinimum": 0}
                                        }
                                    },
                                    "floor_plan": {
                                        "type": "object", "additionalProperties": False,
                                        "required": ["schema_version", "units", "envelope", "wall_height_mm", "wall_thickness_mm", "rooms"],
                                        "properties": {
                                            "building_name": {"type": "string", "maxLength": 120},
                                            "building_type": {"type": "string", "maxLength": 80},
                                            "storey_name": {"type": "string", "maxLength": 100},
                                            "schema_version": {"const": "1.0.0"},
                                            "units": {"const": "mm"},
                                            "envelope": {
                                                "type": "object", "required": ["width_mm", "depth_mm"],
                                                "properties": {
                                                    "width_mm": {"type": "number", "exclusiveMinimum": 0},
                                                    "depth_mm": {"type": "number", "exclusiveMinimum": 0}
                                                }
                                            },
                                            "wall_height_mm": {"type": "number", "minimum": 2000, "maximum": 10000},
                                            "wall_thickness_mm": {"type": "number", "minimum": 50, "maximum": 1000},
                                            "grid": {
                            "type": "object", "additionalProperties": False,
                            "required": ["x_axes", "y_axes"],
                            "properties": {
                                "x_axes": {
                                    "type": "array", "minItems": 2,
                                    "items": {
                                        "type": "object", "additionalProperties": False,
                                        "required": ["id", "coordinate_mm"],
                                        "properties": {
                                            "id": {"type": "string", "minLength": 1, "maxLength": 40},
                                            "coordinate_mm": {"type": "number", "minimum": 0, "maximum": 100000}
                                        }
                                    }
                                },
                                "y_axes": {
                                    "type": "array", "minItems": 2,
                                    "items": {
                                        "type": "object", "additionalProperties": False,
                                        "required": ["id", "coordinate_mm"],
                                        "properties": {
                                            "id": {"type": "string", "minLength": 1, "maxLength": 40},
                                            "coordinate_mm": {"type": "number", "minimum": 0, "maximum": 100000}
                                        }
                                    }
                                }
                            }
                        },
                        "design_status": {"enum": ["proposed", "confirmed"]},
                        "openings": {
                                                "type": "array", "maxItems": 120,
                                                "items": {
                                                    "type": "object", "additionalProperties": False,
                                                    "required": ["id", "kind", "preset", "room_id", "wall", "offset_mm", "width_mm", "height_mm", "sill_height_mm"],
                                                    "properties": {
                                                        "id": {"type": "string", "minLength": 1, "maxLength": 100},
                                                        "kind": {"enum": ["door", "window"]},
                                        "preset": {"enum": [
                                            "Simple door", "Glass door", "Sliding door",
                                            "Fixed", "Open 1-pane", "Open 2-pane", "Sash 2-pane",
                                            "Sliding 2-pane", "Sliding 4-pane", "Awning", "Opening only"
                                        ]},
                                                        "room_id": {"type": "string", "minLength": 1, "maxLength": 100},
                                                        "wall": {"enum": ["north", "south", "east", "west"]},
                                                        "offset_mm": {"type": "number", "minimum": 0},
                                                        "width_mm": {"type": "number", "minimum": 300, "maximum": 4000},
                                                        "height_mm": {"type": "number", "minimum": 300, "maximum": 10000},
                                                        "sill_height_mm": {"type": "number", "minimum": 0, "maximum": 10000},
                                                        "destination_room_id": {"type": "string", "minLength": 1, "maxLength": 100},
                                                        "placement_context": {"enum": ["exterior", "internal_door", "internal_glazing"]},
                                                        "explicit_user_approval": {"type": "boolean"},
                                                        "privacy_strategy": {"enum": ["high_sill", "obscure_glazing", "high_sill_and_obscure_glazing", "external_privacy_screen"]},
                                                        "placement_source": {"type": "string", "maxLength": 80},
                                                        "dimension_status": {"enum": ["proposed", "confirmed"]}
                                                    }
                                                }
                                            },
                                            "rooms": {
                                                "type": "array", "minItems": 1, "maxItems": 500,
                                                "items": {
                                                    "type": "object", "required": ["id", "name"],
                                                    "properties": {
                                                        "id": {"type": "string", "minLength": 1},
                                                        "name": {"type": "string", "minLength": 1, "maxLength": 80},
                                                        "space_type": {"type": "string"},
                                    "target_area_m2": {"type": "number", "minimum": 0.01},
                                    "min_area_m2": {"type": "number", "minimum": 0.01},
                                    "max_area_m2": {"type": "number", "minimum": 0.01},
                                    "adjacent_to": {"type": "array", "items": {"type": "string", "minLength": 1}},
                                    "wall_sides": {
                                        "type": "array", "uniqueItems": True,
                                        "description": "Physical wall sides for this room: north/south/east/west. Omit wall_sides to use shared partitions by default. If supplied, only listed sides are built as additional walls; omit a shared side on at least one adjoining room to leave that connection open. A scheduled door/window forces its host wall.",
                                        "items": {"enum": ["north", "south", "east", "west"]}
                                    },
                                    "is_entry": {"type": "boolean"},
                                    "dimension_status": {"enum": ["proposed", "confirmed"]},
                                    "grid_ref": {
                                        "type": "object", "additionalProperties": False,
                                        "required": ["x_start", "x_end", "y_start", "y_end"],
                                        "properties": {
                                            "x_start": {"type": "string", "minLength": 1},
                                            "x_end": {"type": "string", "minLength": 1},
                                            "y_start": {"type": "string", "minLength": 1},
                                            "y_end": {"type": "string", "minLength": 1}
                                        }
                                    },
                                                        "rect": {
                                                            "type": "object", "required": ["x_mm", "y_mm", "width_mm", "depth_mm"],
                                                            "properties": {
                                                                "x_mm": {"type": "number", "minimum": 0},
                                                                "y_mm": {"type": "number", "minimum": 0},
                                                                "width_mm": {"type": "number", "minimum": 900},
                                                                "depth_mm": {"type": "number", "minimum": 900}
                                                            }
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        },
                        "voids": {
                            "type": "array", "maxItems": 100,
                            "items": {
                                "type": "object", "required": ["id", "source_level_id", "upper_level_id", "rect"],
                                "properties": {
                                    "id": {"type": "string", "minLength": 1},
                                    "source_level_id": {"type": "string", "minLength": 1},
                                    "upper_level_id": {"type": "string", "minLength": 1},
                                    "rect": {
                                        "type": "object", "required": ["x_mm", "y_mm", "width_mm", "depth_mm"],
                                        "properties": {
                                            "x_mm": {"type": "number", "minimum": 0},
                                            "y_mm": {"type": "number", "minimum": 0},
                                            "width_mm": {"type": "number", "exclusiveMinimum": 0},
                                            "depth_mm": {"type": "number", "exclusiveMinimum": 0}
                                        }
                                    }
                                }
                            }
                        },
                        "roof": {
                            "type": "object", "additionalProperties": False,
                            "required": ["type"],
                            "properties": {
                                "type": {"enum": ["flat", "gable", "hip", "shed", "mansard"]},
                                "pitch_degrees": {"type": "number", "minimum": 0, "maximum": 60},
                                "thickness_mm": {"type": "number", "minimum": 50, "maximum": 500, "default": 150},
                                "overhang_mm": {"type": "number", "minimum": 0, "maximum": 1500, "default": 300},
                                "ridge_direction": {"enum": ["x", "y"], "default": "x"}
                            }
                        },
                        "staircases": {
                            "type": "array", "minItems": 1, "maxItems": 99,
                            "items": {
                                "type": "object", "additionalProperties": False,
                                "required": ["type", "source_level_id", "upper_level_id", "clear_width_mm", "tread_depth_mm", "landing_depth_mm", "stairwell_rect"],
                                "properties": {
                                    "type": {"enum": ["straight", "dog_leg", "half_turn"]},
                                    "source_level_id": {"type": "string", "minLength": 1},
                                    "upper_level_id": {"type": "string", "minLength": 1},
                                    "clear_width_mm": {"type": "number", "exclusiveMinimum": 0},
                                    "tread_depth_mm": {"type": "number", "exclusiveMinimum": 0},
                                    "landing_depth_mm": {"type": "number", "exclusiveMinimum": 0},
                                    "dog_leg_newel_gap_mm": {"type": "number", "minimum": 0},
                                    "half_turn_open_well_mm": {"type": "number", "minimum": 0},
                                    "stairwell_rect": {
                                        "type": "object", "required": ["x_mm", "y_mm", "width_mm", "depth_mm"],
                                        "properties": {
                                            "x_mm": {"type": "number", "minimum": 0},
                                            "y_mm": {"type": "number", "minimum": 0},
                                            "width_mm": {"type": "number", "exclusiveMinimum": 0},
                                            "depth_mm": {"type": "number", "exclusiveMinimum": 0}
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            },
            "required": ["building_spec"],
            "additionalProperties": False
        },
        "read_only": False
    },
    {
        "name": "queue_multistorey_mep_sheets",
        "description": "After the approved multi-storey architectural building has been created in the active FreeCAD document, prepare separate electrical, mechanical and plumbing schematic sheets for each existing storey. Ask for the design jurisdiction and discipline design basis; never invent a standard, equipment demand, cable/duct/pipe size or design load. Preserve each storey's independent floor plate, room plan, finished-floor elevation, clear ceiling, slab and ceiling service zone. One native sheet is generated for each requested (storey, discipline) pair. The FreeCAD workbench verifies the actual native architectural levels exist before writing MEP objects. This is a proposed schematic only: riser sizing, loads, cable/duct/pipe sizing, hydraulic gradients, protection/earthing calculations, clash coordination and code compliance are not performed. The user separately approves this MEP operation before native writes.",
        "parameters": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "building_spec",
                "requested_services",
                "architectural_approvals_by_level",
                "briefs_by_level"
            ],
            "properties": {
                "building_spec": {
                    "type": "object",
                    "additionalProperties": True,
                    "required": [
                        "plot",
                        "levels"
                    ],
                    "properties": {
                        "plot": {
                            "type": "object",
                            "required": [
                                "width_mm",
                                "depth_mm"
                            ],
                            "properties": {
                                "width_mm": {
                                    "type": "number",
                                    "exclusiveMinimum": 0
                                },
                                "depth_mm": {
                                    "type": "number",
                                    "exclusiveMinimum": 0
                                }
                            }
                        },
                        "levels": {
                            "type": "array",
                            "minItems": 2,
                            "maxItems": 100,
                            "items": {
                                "type": "object",
                                "additionalProperties": True,
                                "required": [
                                    "level_id",
                                    "level_name",
                                    "floor_to_floor_height_mm",
                                    "clear_ceiling_height_mm",
                                    "slab_thickness_mm",
                                    "floor_plate",
                                    "floor_plan"
                                ],
                                "properties": {
                                    "level_id": {
                                        "type": "string",
                                        "minLength": 1
                                    },
                                    "level_name": {
                                        "type": "string",
                                        "minLength": 1
                                    },
                                    "floor_to_floor_height_mm": {
                                        "type": "number",
                                        "minimum": 2000
                                    },
                                    "clear_ceiling_height_mm": {
                                        "type": "number",
                                        "minimum": 1800
                                    },
                                    "slab_thickness_mm": {
                                        "type": "number",
                                        "minimum": 0
                                    },
                                    "ceiling_service_zone_mm": {
                                        "type": "number",
                                        "minimum": 0
                                    },
                                    "finished_floor_elevation_mm": {
                                        "type": "number"
                                    },
                                    "floor_plate": {
                                        "type": "object",
                                        "required": [
                                            "x_mm",
                                            "y_mm",
                                            "width_mm",
                                            "depth_mm"
                                        ],
                                        "properties": {
                                            "x_mm": {
                                                "type": "number",
                                                "minimum": 0
                                            },
                                            "y_mm": {
                                                "type": "number",
                                                "minimum": 0
                                            },
                                            "width_mm": {
                                                "type": "number",
                                                "exclusiveMinimum": 0
                                            },
                                            "depth_mm": {
                                                "type": "number",
                                                "exclusiveMinimum": 0
                                            }
                                        }
                                    },
                                    "floor_plan": {
                                        "type": "object",
                                        "required": [
                                            "schema_version",
                                            "units",
                                            "envelope",
                                            "wall_height_mm",
                                            "wall_thickness_mm",
                                            "rooms"
                                        ],
                                        "properties": {
                                            "schema_version": {
                                                "const": "1.0.0"
                                            },
                                            "units": {
                                                "const": "mm"
                                            },
                                            "building_name": {
                                                "type": "string"
                                            },
                                            "building_type": {
                                                "type": "string"
                                            },
                                            "storey_name": {
                                                "type": "string"
                                            },
                                            "envelope": {
                                                "type": "object",
                                                "required": [
                                                    "width_mm",
                                                    "depth_mm"
                                                ],
                                                "properties": {
                                                    "width_mm": {
                                                        "type": "number",
                                                        "exclusiveMinimum": 0
                                                    },
                                                    "depth_mm": {
                                                        "type": "number",
                                                        "exclusiveMinimum": 0
                                                    }
                                                }
                                            },
                                            "wall_height_mm": {
                                                "type": "number",
                                                "minimum": 2000
                                            },
                                            "wall_thickness_mm": {
                                                "type": "number",
                                                "minimum": 50
                                            },
                                            "rooms": {
                                                "type": "array",
                                                "minItems": 1,
                                                "maxItems": 500,
                                                "items": {
                                                    "type": "object",
                                                    "required": [
                                                        "id",
                                                        "name",
                                                        "rect"
                                                    ],
                                                    "properties": {
                                                        "id": {
                                                            "type": "string",
                                                            "minLength": 1
                                                        },
                                                        "name": {
                                                            "type": "string",
                                                            "minLength": 1
                                                        },
                                                        "space_type": {
                                                            "type": "string"
                                                        },
                                                        "rect": {
                                                            "type": "object",
                                                            "required": [
                                                                "x_mm",
                                                                "y_mm",
                                                                "width_mm",
                                                                "depth_mm"
                                                            ],
                                                            "properties": {
                                                                "x_mm": {
                                                                    "type": "number",
                                                                    "minimum": 0
                                                                },
                                                                "y_mm": {
                                                                    "type": "number",
                                                                    "minimum": 0
                                                                },
                                                                "width_mm": {
                                                                    "type": "number",
                                                                    "minimum": 900
                                                                },
                                                                "depth_mm": {
                                                                    "type": "number",
                                                                    "minimum": 900
                                                                }
                                                            }
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                },
                "requested_services": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 3,
                    "uniqueItems": True,
                    "items": {
                        "type": "string",
                        "enum": [
                            "electrical",
                            "mechanical",
                            "plumbing"
                        ]
                    }
                },
                "architectural_approvals_by_level": {
                    "type": "object",
                    "minProperties": 2,
                    "additionalProperties": {
                        "type": "boolean"
                    }
                },
                "briefs_by_level": {
                    "type": "object",
                    "minProperties": 2,
                    "additionalProperties": {
                        "type": "object",
                        "required": [
                            "jurisdiction",
                            "standards"
                        ],
                        "properties": {
                            "jurisdiction": {
                                "type": "string",
                                "minLength": 1
                            },
                            "standards": {
                                "type": "object",
                                "properties": {
                                    "electrical": {
                                        "type": "string"
                                    },
                                    "mechanical": {
                                        "type": "string"
                                    },
                                    "plumbing": {
                                        "type": "string"
                                    }
                                }
                            },
                            "electrical": {
                                "type": "object"
                            },
                            "mechanical": {
                                "type": "object"
                            },
                            "plumbing": {
                                "type": "object"
                            }
                        }
                    }
                }
            }
        },
        "read_only": False
    },
    {
        "name": "boolean_operation",
        "description": "Create a native fuse, cut or common between two different objects. Two PartDesign Bodies use a PartDesign Boolean feature inside the first Body; other shape combinations use a native Part Boolean object.",
        "parameters": {
            "type": "object",
            "properties": {
                "operation": {"type": "string", "enum": ["fuse", "cut", "common"]},
                "object1": {"type": "string", "minLength": 1, "maxLength": 120},
                "object2": {"type": "string", "minLength": 1, "maxLength": 120},
                "label": {"type": "string", "maxLength": 120}
            },
            "required": ["operation", "object1", "object2"],
            "additionalProperties": False
        },
        "read_only": False,
    },
    {
        "name": "transform_object",
        "description": "Move and/or rotate an existing native object. Relative mode adds global translation and rotates in place; absolute mode replaces the object's placement. Rotation angles are degrees and translations are millimetres.",
        "parameters": {
            "type": "object",
            "properties": {
                "object_name": {"type": "string", "minLength": 1, "maxLength": 120},
                "translate_x": {"type": "number"},
                "translate_y": {"type": "number"},
                "translate_z": {"type": "number"},
                "rotate_axis_x": {"type": "number"},
                "rotate_axis_y": {"type": "number"},
                "rotate_axis_z": {"type": "number"},
                "rotate_angle": {"type": "number"},
                "relative": {"type": "boolean", "default": True}
            },
            "required": ["object_name"],
            "additionalProperties": False
        },
        "read_only": False,
    },
    {
        "name": "duplicate_object",
        "description": "Create an independent native copy of an object while leaving the original unchanged. It preserves the object's parametric history where FreeCAD copyObject supports it; optional translation and rotation offset the copy.",
        "parameters": {
            "type": "object",
            "properties": {
                "object_name": {"type": "string", "minLength": 1, "maxLength": 120},
                "translate_x": {"type": "number"},
                "translate_y": {"type": "number"},
                "translate_z": {"type": "number"},
                "rotate_axis_x": {"type": "number"},
                "rotate_axis_y": {"type": "number"},
                "rotate_axis_z": {"type": "number"},
                "rotate_angle": {"type": "number"},
                "label": {"type": "string", "maxLength": 120}
            },
            "required": ["object_name"],
            "additionalProperties": False
        },
        "read_only": False,
    },
    {
        "name": "fillet_edges",
        "description": "Add a native fillet to explicit EdgeN references or all edges. Inside a PartDesign Body it creates a parametric PartDesign Fillet on the current Body tip. For non-PartDesign shapes it creates a separate derived Part shape linked to the source object.",
        "parameters": {
            "type": "object",
            "properties": {
                "object_name": {"type": "string", "minLength": 1, "maxLength": 120},
                "edges": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 200},
                "radius": {"type": "number", "exclusiveMinimum": 0},
                "label": {"type": "string", "maxLength": 120}
            },
            "required": ["object_name", "edges", "radius"],
            "additionalProperties": False
        },
        "read_only": False,
    },
    {
        "name": "chamfer_edges",
        "description": "Add a native chamfer to explicit EdgeN references or all edges. Inside a PartDesign Body it creates a parametric PartDesign Chamfer on the current Body tip. For non-PartDesign shapes it creates a separate derived Part shape linked to the source object.",
        "parameters": {
            "type": "object",
            "properties": {
                "object_name": {"type": "string", "minLength": 1, "maxLength": 120},
                "edges": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 200},
                "size": {"type": "number", "exclusiveMinimum": 0},
                "label": {"type": "string", "maxLength": 120}
            },
            "required": ["object_name", "edges", "size"],
            "additionalProperties": False
        },
        "read_only": False,
    },
    {
        "name": "linear_pattern",
        "description": "Create a parametric PartDesign linear pattern of a feature inside a Body, along the Body's X, Y or Z origin axis.",
        "parameters": {
            "type": "object",
            "properties": {
                "feature_name": {"type": "string", "minLength": 1, "maxLength": 120},
                "direction": {"type": "string", "enum": ["X", "Y", "Z"], "default": "X"},
                "length": {"type": "number", "exclusiveMinimum": 0},
                "occurrences": {"type": "integer", "minimum": 2, "maximum": 1000},
                "label": {"type": "string", "maxLength": 120}
            },
            "required": ["feature_name", "length", "occurrences"],
            "additionalProperties": False
        },
        "read_only": False,
    },
    {
        "name": "polar_pattern",
        "description": "Create a parametric PartDesign circular pattern of a feature inside a Body, about the Body's X, Y or Z origin axis.",
        "parameters": {
            "type": "object",
            "properties": {
                "feature_name": {"type": "string", "minLength": 1, "maxLength": 120},
                "axis": {"type": "string", "enum": ["X", "Y", "Z"], "default": "Z"},
                "angle": {"type": "number", "exclusiveMinimum": 0, "maximum": 360, "default": 360},
                "occurrences": {"type": "integer", "minimum": 2, "maximum": 1000},
                "label": {"type": "string", "maxLength": 120}
            },
            "required": ["feature_name", "occurrences"],
            "additionalProperties": False
        },
        "read_only": False,
    },
    {
        "name": "inspect_document",
        "description": "Read the open native document and its objects.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        "read_only": True,
    },
    {
        "name": "discover_capabilities",
        "description": "List the workbenches and native commands available in this NextCAD installation.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        "read_only": True,
    },
    {
        "name": "create_draft_line",
        "description": "Create a native Draft line from start to end coordinates in millimetres.",
        "parameters": {
            "type": "object",
            "properties": {
                "start": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3},
                "end": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3},
                "label": {"type": "string"},
            },
            "required": ["start", "end"],
            "additionalProperties": False,
        },
        "read_only": False,
    },
    {
        "name": "create_draft_line_by_length",
        "description": "Create a native Draft line from a length in millimetres. It starts at the origin and points along +X unless a start point or XY angle is supplied.",
        "parameters": {
            "type": "object",
            "properties": {
                "length": {"type": "number", "exclusiveMinimum": 0},
                "start": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3, "default": [0, 0, 0]},
                "angle_degrees": {"type": "number", "minimum": -360, "maximum": 360, "default": 0},
                "label": {"type": "string", "maxLength": 120}
            },
            "required": ["length"],
            "additionalProperties": False
        },
        "read_only": False,
    },
    {
        "name": "create_draft_rectangle",
        "description": "Create a native 2D Draft rectangle in the XY plane, with dimensions in millimetres.",
        "parameters": {
            "type": "object",
            "properties": {
                "length": {"type": "number", "exclusiveMinimum": 0},
                "width": {"type": "number", "exclusiveMinimum": 0},
                "origin": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3},
                "label": {"type": "string"},
            },
            "required": ["length", "width", "origin"],
            "additionalProperties": False,
        },
        "read_only": False,
    },
    {
        "name": "create_arch_wall",
        "description": "Create a parametric native Arch wall along a point path, with height and width in millimetres.",
        "parameters": {
            "type": "object",
            "properties": {
                "points": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}, "minItems": 2, "maxItems": 200},
                "height": {"type": "number", "default": 3000},
                "width": {"type": "number", "default": 200},
                "label": {"type": "string"},
            },
            "required": ["points"],
            "additionalProperties": False,
        },
        "read_only": False,
    },
    {
        "name": "create_part_box",
        "description": "Create a native parametric Part box with length, width and height in millimetres.",
        "parameters": {
            "type": "object",
            "properties": {
                "length": {"type": "number", "exclusiveMinimum": 0},
                "width": {"type": "number", "exclusiveMinimum": 0},
                "height": {"type": "number", "exclusiveMinimum": 0},
                "origin": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3},
                "label": {"type": "string"},
            },
            "required": ["length", "width", "height"],
            "additionalProperties": False,
        },
        "read_only": False,
    },
    {
        "name": "create_part_cylinder",
        "description": "Create an editable native Part cylinder with a chosen axis, radius and height in millimetres; useful for shafts, pins, columns and wheel-envelope concepts.",
        "parameters": {
            "type": "object",
            "properties": {
                "radius": {"type": "number", "exclusiveMinimum": 0},
                "height": {"type": "number", "exclusiveMinimum": 0},
                "origin": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3},
                "axis": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3},
                "label": {"type": "string"}
            },
            "required": ["radius", "height"],
            "additionalProperties": False
        },
        "read_only": False
    },
    {
        "name": "create_part_sphere",
        "description": "Create an editable native Part sphere centred at a specified point, with radius in millimetres.",
        "parameters": {
            "type": "object",
            "properties": {
                "radius": {"type": "number", "exclusiveMinimum": 0},
                "center": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3},
                "label": {"type": "string"}
            },
            "required": ["radius"],
            "additionalProperties": False
        },
        "read_only": False
    },
    {
        "name": "create_part_cone",
        "description": "Create an editable native Part cone or frustum with two end radii, height and axis in millimetres.",
        "parameters": {
            "type": "object",
            "properties": {
                "radius1": {"type": "number", "minimum": 0},
                "radius2": {"type": "number", "minimum": 0},
                "height": {"type": "number", "exclusiveMinimum": 0},
                "origin": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3},
                "axis": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3},
                "label": {"type": "string"}
            },
            "required": ["radius1", "radius2", "height"],
            "additionalProperties": False
        },
        "read_only": False
    },
    {
        "name": "create_draft_wire",
        "description": "Create a native Draft polyline or closed plan outline from 2D/3D points in millimetres.",
        "parameters": {
            "type": "object",
            "properties": {
                "points": {"type": "array", "items": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3}, "minItems": 2, "maxItems": 200},
                "closed": {"type": "boolean", "default": False},
                "label": {"type": "string"},
            },
            "required": ["points", "closed"],
            "additionalProperties": False,
        },
        "read_only": False,
    },
    {
        "name": "create_draft_dimension",
        "description": "Create a native Draft dimension between two points, placed through a third point.",
        "parameters": {
            "type": "object",
            "properties": {
                "start": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3},
                "end": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3},
                "dimension_line_point": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3},
                "label": {"type": "string"},
            },
            "required": ["start", "end", "dimension_line_point"],
            "additionalProperties": False,
        },
        "read_only": False,
    },
    {
        "name": "create_draft_circle",
        "description": "Create a native 2D Draft circle at a position, with radius in millimetres.",
        "parameters": {
            "type": "object",
            "properties": {
                "radius": {"type": "number", "exclusiveMinimum": 0},
                "center": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3},
                "label": {"type": "string"},
            },
            "required": ["radius"],
            "additionalProperties": False,
        },
        "read_only": False,
    },
    {
        "name": "create_draft_text",
        "description": "Place native Draft annotation text at a 3D position, with text height in millimetres.",
        "parameters": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "minLength": 1, "maxLength": 2000},
                "position": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3},
                "height": {"type": "number", "default": 250},
                "label": {"type": "string"},
            },
            "required": ["text", "position"],
            "additionalProperties": False,
        },
        "read_only": False,
    },
    {
        "name": "create_arch_structure",
        "description": "Create a parametric native Arch structural element from a rectangular cross-section; height determines column/beam proportions.",
        "parameters": {
            "type": "object",
            "properties": {
                "length": {"type": "number", "exclusiveMinimum": 0},
                "width": {"type": "number", "exclusiveMinimum": 0},
                "height": {"type": "number", "exclusiveMinimum": 0},
                "origin": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3},
                "label": {"type": "string"},
            },
            "required": ["length", "width", "height"],
            "additionalProperties": False,
        },
        "read_only": False,
    },
    {
        "name": "activate_workbench",
        "description": "Switch to a workbench registered in this installation.",
        "parameters": {
            "type": "object",
            "properties": {"workbench_id": {"type": "string"}},
            "required": ["workbench_id"],
            "additionalProperties": False,
        },
        "read_only": False,
    },
    {
        "name": "run_native_command",
        "description": "Run only an explicitly reviewed, non-destructive view command. Native model changes must use typed NextAI operations; discovering a GUI command does not authorise executing it.",
        "parameters": {
            "type": "object",
            "properties": {"command_id": {"type": "string", "enum": [
                "Std_ViewFitAll", "Std_ViewIsometric", "Std_ViewAxonometric",
                "Std_ViewTop", "Std_ViewBottom", "Std_ViewFront", "Std_ViewRear",
                "Std_ViewLeft", "Std_ViewRight", "Std_OrthographicCamera", "Std_PerspectiveCamera"
            ]}},
            "required": ["command_id"],
            "additionalProperties": False,
        },
        "read_only": False,
    },
    {
        "name": "create_partdesign_body",
        "description": "Create or retrieve a native parametric PartDesign body. This starts an editable feature-history model, not a static mesh.",
        "parameters": {
            "type": "object",
            "properties": {"name": {"type": "string", "minLength": 1, "maxLength": 80}},
            "required": ["name"],
            "additionalProperties": False,
        },
        "read_only": False,
    },
    {
        "name": "create_partdesign_sketch",
        "description": "Create a native Sketcher sketch attached to the selected body's own XY, XZ or YZ origin plane. Offset is millimetres along the plane normal.",
        "parameters": {
            "type": "object",
            "properties": {
                "body_name": {"type": "string"},
                "name": {"type": "string", "minLength": 1, "maxLength": 80},
                "plane": {"type": "string", "enum": ["XY_Plane", "XZ_Plane", "YZ_Plane"], "default": "XY_Plane"},
                "offset": {"type": "number", "default": 0}
            },
            "required": ["body_name", "name"],
            "additionalProperties": False,
        },
        "read_only": False,
    },
    {
        "name": "create_parametric_variables",
        "description": "Create or extend a native FreeCAD App::VarSet of named project parameters. Numbers default to millimetres; choose Integer, Angle, Float, String or Bool explicitly when needed. Returns the exact expression paths to use.",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "default": "Vars", "minLength": 1, "maxLength": 40},
                "variables": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 80,
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string", "minLength": 1, "maxLength": 40},
                            "value": {"type": ["number", "integer", "string", "boolean"]},
                            "type": {
                                "type": "string",
                                "enum": [
                                    "App::PropertyLength", "App::PropertyFloat",
                                    "App::PropertyInteger", "App::PropertyAngle",
                                    "App::PropertyString", "App::PropertyBool"
                                ],
                                "default": "App::PropertyLength"
                            },
                            "description": {"type": "string", "maxLength": 240}
                        },
                        "required": ["name", "value"],
                        "additionalProperties": False
                    }
                }
            },
            "required": ["variables"],
            "additionalProperties": False
        },
        "read_only": False
    },
    {
        "name": "bind_parametric_expression",
        "description": "Bind a native object property or named Sketcher constraint to a validated FreeCAD expression, such as Vars.OverallLength or Vars.Bore * 2. The expression is checked and the document recomputed.",
        "parameters": {
            "type": "object",
            "properties": {
                "object_name": {"type": "string"},
                "property_name": {"type": "string", "minLength": 1, "maxLength": 100},
                "expression": {"type": "string", "minLength": 1, "maxLength": 240}
            },
            "required": ["object_name", "property_name", "expression"],
            "additionalProperties": False
        },
        "read_only": False
    },
    {
        "name": "add_sketch_line",
        "description": "Add a native line segment to a sketch in millimetres. Both endpoints are fixed by Sketcher constraints; use exact coordinates and don't infer dimensions.",
        "parameters": {
            "type": "object",
            "properties": {
                "sketch_name": {"type": "string"},
                "start": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3},
                "end": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3},
                "label": {"type": "string"},
                "construction": {"type": "boolean", "default": False}
            },
            "required": ["sketch_name", "start", "end"],
            "additionalProperties": False,
        },
        "read_only": False,
    },
    {
        "name": "add_sketch_circle",
        "description": "Add a native, dimension-constrained circle to a sketch. The centre and diameter are constrained; radius is in millimetres.",
        "parameters": {
            "type": "object",
            "properties": {
                "sketch_name": {"type": "string"},
                "radius": {"type": "number", "exclusiveMinimum": 0},
                "center": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3},
                "label": {"type": "string"},
                "construction": {"type": "boolean", "default": False}
            },
            "required": ["sketch_name", "radius"],
            "additionalProperties": False,
        },
        "read_only": False,
    },
    {
        "name": "add_sketch_polygon",
        "description": "Add a closed native polygonal Sketcher profile with connected, fully constrained vertices. The points are XY coordinates in millimetres. Only use for a planar, non-self-intersecting outline.",
        "parameters": {
            "type": "object",
            "properties": {
                "sketch_name": {"type": "string"},
                "points": {"type": "array", "items": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3}, "minItems": 3, "maxItems": 80}
            },
            "required": ["sketch_name", "points"],
            "additionalProperties": False,
        },
        "read_only": False,
    },
    {
        "name": "create_partdesign_pad",
        "description": "Create a native parametric PartDesign Pad from a fully constrained sketch in the same body. The result must be one valid solid and increase volume.",
        "parameters": {
            "type": "object",
            "properties": {
                "body_name": {"type": "string"},
                "sketch_name": {"type": "string"},
                "length": {"type": "number", "exclusiveMinimum": 0},
                "name": {"type": "string", "maxLength": 120},
                "symmetric": {"type": "boolean", "default": False}
            },
            "required": ["body_name", "sketch_name", "length"],
            "additionalProperties": False,
        },
        "read_only": False,
    },
    {
        "name": "create_partdesign_pocket",
        "description": "Create a native parametric PartDesign Pocket from a fully constrained sketch in the same body. The result must remove material from a valid solid or the operation is rolled back.",
        "parameters": {
            "type": "object",
            "properties": {
                "body_name": {"type": "string"},
                "sketch_name": {"type": "string"},
                "length": {"type": "number", "exclusiveMinimum": 0},
                "name": {"type": "string", "maxLength": 120},
                "reversed": {"type": "boolean", "default": True},
                "through_all": {"type": "boolean", "default": False}
            },
            "required": ["body_name", "sketch_name", "length"],
            "additionalProperties": False,
        },
        "read_only": False,
    },
    {
        "name": "edit_native_property",
        "description": "Edit an existing native object dimension or its Label. Use the actual object Name from inspect_document; geometry is recomputed and validated.",
        "parameters": {
            "type": "object",
            "properties": {
                "object_name": {"type": "string", "minLength": 1, "maxLength": 120},
                "property_name": {"type": "string", "enum": ["Length", "Width", "Height", "Radius", "Radius1", "Radius2", "Label"]},
                "value": {"type": ["number", "string"]}
            },
            "required": ["object_name", "property_name", "value"],
            "additionalProperties": False
        },
        "read_only": False
    },
]


def _terms(value: str) -> set[str]:
    result = {
        token.lower() for token in _TOOL_TOKEN.findall(str(value))
        if token.lower() not in _TOOL_STOP
    }
    for token in list(result):
        result.update(_TOOL_SYNONYMS.get(token, ()))
    return result


def rank_tools(query: str, limit: int = 12) -> list[dict]:
    """Rank the fixed, reviewed native tool schemas for the current request.

    This is deterministic and local. It is a recommendation signal, not an
    access-control decision: every executable tool remains explicitly listed
    in TOOLS and is still checked by execute_approved_plan.
    """
    limit = max(1, min(int(limit), len(TOOLS)))
    query_terms = _terms(query)
    if not query_terms:
        return [
            {"name": item["name"], "read_only": item["read_only"], "score": 0.0}
            for item in TOOLS[:limit]
        ]
    documents = []
    for item in TOOLS:
        schema_text = str(item.get("parameters", {}))
        documents.append(_terms(item["name"] + " " + item["description"] + " " + schema_text))
    frequency = {}
    for terms in documents:
        for term in terms:
            frequency[term] = frequency.get(term, 0) + 1
    ranked = []
    for item, terms in zip(TOOLS, documents):
        overlap = query_terms.intersection(terms)
        score = sum(math.log((len(TOOLS) + 1) / (frequency.get(term, 0) + 1)) + 1 for term in overlap)
        if item["name"] in {"inspect_document", "discover_capabilities"}:
            score += 0.15
        ranked.append((score, item))
    ranked.sort(key=lambda pair: (-pair[0], pair[1]["name"]))
    return [
        {"name": item["name"], "read_only": item["read_only"], "score": round(score, 3)}
        for score, item in ranked[:limit]
    ]


def _explicit_storey_mode(query: str) -> str | None:
    """Return single/multi only when the brief explicitly resolves storey count.

    A request for multiple apartments on a ground floor is deliberately
    ambiguous: it may still be a bungalow. Never infer storeys from unit count.
    """
    text = re.sub(r"[_-]+", " ", str(query).lower())
    multi_patterns = (
        r"\b(?:two|2|three|3|four|4|five|5|six|6|seven|7|eight|8)\s+(?:storey|story|floor)s?\b",
        r"\b(?:multi storey|multi story|duplex|triplex|not (?:a )?bungalow)\b",
        r"\b(?:first|second|third|upper|uppermost)\s+floor\b",
        r"\bground\s+and\s+(?:first|upper)\s+floor\b",
        r"\bg\s*\+\s*[1-9]\b",
        r"\b(?:two|2|three|3|four|4)\s+levels?\b",
    )
    single_patterns = (
        r"\bbungalow\b",
        r"\bsingle storey\b",
        r"\bsingle story\b",
        r"\bone storey\b",
        r"\bone story\b",
        r"\bsingle floor\b",
        r"\bground floor only\b",
        r"\bone level\b",
    )
    if any(re.search(pattern, text) for pattern in multi_patterns):
        return "multi"
    if any(re.search(pattern, text) for pattern in single_patterns):
        return "single"
    return None


def select_tool_schemas(query: str, limit: int = 14) -> list[dict]:
    """Select reviewed tools, gating building mutations on explicit storey intent.

    If a building brief has not established bungalow vs multi-storey, expose
    read-only discovery tools only. This forces the model to ask the user before
    it can submit a floor-plan or multi-storey build operation.
    """
    limit = max(1, min(int(limit), len(TOOLS)))
    ranked = rank_tools(query, limit=len(TOOLS))
    required = ["inspect_document", "discover_capabilities"]
    terms = _terms(query)

    building_terms = {
        "building", "architecture", "architectural", "house", "home", "bungalow",
        "duplex", "apartment", "mansion", "office", "floor", "floorplan", "plan",
        "bedroom", "room", "rooms", "plot", "site", "setback", "storey", "storeys",
        "stairs", "staircase", "roof", "elevation", "door", "doors", "window",
        "windows", "grid", "space", "spaces",
    }
    strong_building_terms = {
        "building", "architecture", "architectural", "house", "home", "bungalow",
        "duplex", "apartment", "mansion", "office", "floorplan", "storey", "storeys",
        "plot", "setback", "elevation", "staircase",
    }
    is_building_brief = bool(terms.intersection(strong_building_terms)) or (
        len(terms.intersection(building_terms)) >= 2
    )

    if is_building_brief:
        storey_mode = _explicit_storey_mode(query)
        if storey_mode is None:
            # In particular, "two apartments on the ground floor" is not proof
            # of a multi-storey building. Ask the bungalow question first.
            return [tool for tool in TOOLS if tool["name"] in required]

        if storey_mode == "single":
            required.append("queue_architectural_floor_plan")
        else:
            required.append("queue_multistorey_building")

        # Keep building briefs on the semantic, coordinated building contracts.
        # Primitive boxes/walls cannot bypass the site/room validation workflow.
        blocked = {
            "create_arch_wall", "create_part_box", "create_draft_rectangle",
            "create_draft_wire",
        }
        selected_names = list(dict.fromkeys(required))
        for item in ranked:
            name = item["name"]
            if name not in blocked and name not in selected_names and len(selected_names) < limit:
                selected_names.append(name)
        selected = [tool for tool in TOOLS if tool["name"] in selected_names]
        order = {name: index for index, name in enumerate(selected_names)}
        selected.sort(key=lambda tool: order.get(tool["name"], len(order)))
        return selected

    if terms.intersection({"schedule", "schedules", "table", "tables", "bom", "bill", "quantities", "quantity", "component"}):
        required.append("create_model_schedule")
    selected_names = list(dict.fromkeys(required))
    for item in ranked:
        name = item["name"]
        if name not in selected_names and len(selected_names) < limit:
            selected_names.append(name)
    selected = [tool for tool in TOOLS if tool["name"] in selected_names]
    order = {name: index for index, name in enumerate(selected_names)}
    selected.sort(key=lambda tool: order.get(tool["name"], len(order)))
    return selected

def read_context(query: str = ""):
    """Build a local task context with engineering skills and a progressively selected tool set."""
    skill_context = engineering_skills.EngineeringSkillRegistry().retrieve(query)
    selected_tools = select_tool_schemas(query)
    return {
        "context_contract": {
            "engineering_skills": "Explain WHAT the user wants to build, what to ask, domain components and deliverables.",
            "native_capabilities": "Explain HOW this exact installation can build, inspect, edit and validate it.",
            "authority": "Live native capabilities and reviewed typed tool schemas override any skill suggestion.",
            "locality": "Skill files and manuals are read from this laptop; they are not uploaded to a remote knowledge service.",
            "tool_selection": "Only task-relevant typed tools are supplied this turn. Ask for native capability discovery in a later turn if a new operation becomes necessary.",
        },
        "engineering_skills": skill_context,
        "ranked_tools": [
            {"name": tool["name"], "read_only": tool["read_only"]}
            for tool in selected_tools
        ],
        "tool_selection_summary": {
            "total_reviewed_typed_tools": len(TOOLS),
            "selected_for_this_turn": len(selected_tools),
            "selected_names": [tool["name"] for tool in selected_tools],
        },
        "capabilities": freecad_tools.discover_capabilities(query),
        "document": freecad_tools.inspect_document(),
        "available_tools": selected_tools,
        "relevant_native_documentation": knowledge.search(query),
    }


def execute_approved_plan(token, plan, progress_callback=None, allowed_tool_names=None):
    allowed = {tool["name"] for tool in TOOLS if not tool["read_only"]}
    if allowed_tool_names is not None:
        allowed.intersection_update(set(allowed_tool_names))
    for step in plan:
        if not isinstance(step, dict) or step.get("tool") not in allowed:
            raise ValueError("The plan contains a tool that was not supplied for this turn or is not approved by the NextCAD registry.")
    result = freecad_tools.execute_plan(token, plan, progress_callback=progress_callback)
    result["tool_schema_version"] = TOOL_SCHEMA_VERSION
    for operation in result.get("operations", []):
        operation["tool_schema_version"] = TOOL_SCHEMA_VERSION
    return result
