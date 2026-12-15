use std::collections::HashSet;
use std::io::{self, Read};

use newera_core::{
    Discipline, Furniture, FurnitureId, Home, Level, LevelId, Point2, Polyline, PolylineId,
    Room, RoomId, Stair, StairShape, Wall, WallId, floor_shapes, stair_holes,
};
use serde_json::{Value, json};

fn number(value: &Value, field: &str) -> Result<f64, String> {
    value.as_f64().filter(|n| n.is_finite())
        .ok_or_else(|| format!("{field} must be a finite number"))
}

fn text<'a>(value: &'a Value, field: &str) -> Result<&'a str, String> {
    value.as_str().ok_or_else(|| format!("{field} must be a string"))
}

fn level_id(index: usize) -> LevelId {
    LevelId((index + 1) as u64)
}

fn room_kind(room: &Value) -> &str {
    room.get("kind")
        .or_else(|| room.get("type"))
        .and_then(Value::as_str)
        .unwrap_or("room")
}

fn add_room_and_walls(
    home: &mut Home,
    level: LevelId,
    plan: &Value,
    next_room: &mut u64,
    next_wall: &mut u64,
) -> Result<(), String> {
    let envelope = plan.get("envelope").ok_or("floor_plan.envelope is required")?;
    let width_mm = number(&envelope["width_mm"], "floor_plan.envelope.width_mm")?;
    let depth_mm = number(&envelope["depth_mm"], "floor_plan.envelope.depth_mm")?;
    let wall_height = number(&plan["wall_height_mm"], "floor_plan.wall_height_mm")? / 10.0;
    let wall_thickness = number(&plan["wall_thickness_mm"], "floor_plan.wall_thickness_mm")? / 10.0;

    // The building outline is always a closed, editable native wall loop.
    let mut segments: Vec<((f64, f64), (f64, f64))> = vec![
        ((0.0, 0.0), (width_mm, 0.0)),
        ((width_mm, 0.0), (width_mm, depth_mm)),
        ((width_mm, depth_mm), (0.0, depth_mm)),
        ((0.0, depth_mm), (0.0, 0.0)),
    ];
    let rooms = plan["rooms"].as_array().ok_or("floor_plan.rooms must be an array")?;
    let mut seen: HashSet<(i64, i64, i64, i64)> = HashSet::new();

    for room in rooms {
        let rect = room.get("rect").ok_or("room.rect is required")?;
        let x = number(&rect["x_mm"], "room.rect.x_mm")?;
        let y = number(&rect["y_mm"], "room.rect.y_mm")?;
        let w = number(&rect["width_mm"], "room.rect.width_mm")?;
        let d = number(&rect["depth_mm"], "room.rect.depth_mm")?;
        let points = vec![
            Point2::new(x / 10.0, y / 10.0),
            Point2::new((x + w) / 10.0, y / 10.0),
            Point2::new((x + w) / 10.0, (y + d) / 10.0),
            Point2::new(x / 10.0, (y + d) / 10.0),
        ];
        let room_name = text(&room["name"], "room.name")?.to_owned();
        let mut native_room = Room::new(RoomId(*next_room), room_name, points);
        *next_room += 1;
        native_room.level = Some(level);
        native_room.floor_visible = room_kind(room) != "stairwell";
        native_room.ceiling_visible = room_kind(room) != "stairwell";
        native_room.area_visible = room_kind(room) != "stairwell";
        native_room.properties.insert("nextai:room_kind".into(), room_kind(room).to_owned());
        native_room.properties.insert(
            "nextai:dimension_status".into(),
            room.get("dimension_status").and_then(Value::as_str).unwrap_or("proposed").to_owned(),
        );
        home.rooms.push(native_room);

        let edges = [
            ((x, y), (x + w, y)),
            ((x + w, y), (x + w, y + d)),
            ((x + w, y + d), (x, y + d)),
            ((x, y + d), (x, y)),
        ];
        for (a, b) in edges {
            let on_perimeter = (a.1.abs() < 1e-6 && b.1.abs() < 1e-6)
                || ((a.0 - width_mm).abs() < 1e-6 && (b.0 - width_mm).abs() < 1e-6)
                || ((a.1 - depth_mm).abs() < 1e-6 && (b.1 - depth_mm).abs() < 1e-6)
                || (a.0.abs() < 1e-6 && b.0.abs() < 1e-6);
            if on_perimeter {
                continue;
            }
            let mut p = ((a.0 * 1000.0).round() as i64, (a.1 * 1000.0).round() as i64,
                         (b.0 * 1000.0).round() as i64, (b.1 * 1000.0).round() as i64);
            if (p.0, p.1) > (p.2, p.3) {
                p = (p.2, p.3, p.0, p.1);
            }
            if seen.insert(p) {
                segments.push((a, b));
            }
        }
    }

    for (a, b) in segments {
        let mut wall = Wall::new(
            WallId(*next_wall),
            Point2::new(a.0 / 10.0, a.1 / 10.0),
            Point2::new(b.0 / 10.0, b.1 / 10.0),
        );
        *next_wall += 1;
        wall.level = Some(level);
        wall.height = wall_height;
        wall.thickness = wall_thickness;
        wall.properties.insert("nextai:source".into(), "validated_floor_plan".into());
        home.walls.push(wall);
    }
    Ok(())
}

fn add_stair_instances(home: &mut Home, model: &Value, next_furniture: &mut u64) -> Result<(), String> {
    let routes = model.get("vertical_circulation").and_then(Value::as_array)
        .ok_or("building_model.vertical_circulation must be an array")?;
    for route in routes {
        if text(&route["kind"], "stair.kind")? != "staircase" {
            continue;
        }
        let lower = text(&route["lower_level_id"], "stair.lower_level_id")?;
        let lower_index = lower.strip_prefix("level-")
            .and_then(|s| s.parse::<usize>().ok())
            .ok_or("stair.lower_level_id is not a NextAI level id")?;
        let level = level_id(lower_index);
        let shape_text = text(&route["shape"], "stair.shape")?;
        let shape = StairShape::parse(shape_text)
            .ok_or_else(|| format!("Unsupported native staircase shape: {shape_text}"))?;
        let geometry = route.get("stair_design").unwrap_or(&Value::Null);
        let footprint = route.get("footprint").ok_or("stair.footprint is required")?;
        let x = number(&footprint["x_mm"], "stair.footprint.x_mm")?;
        let y = number(&footprint["y_mm"], "stair.footprint.y_mm")?;
        let width = number(&footprint["width_mm"], "stair.footprint.width_mm")?;
        let depth = number(&footprint["depth_mm"], "stair.footprint.depth_mm")?;
        let storey_height = number(&geometry["storey_height_mm"], "stair_design.storey_height_mm")?;
        let risers = geometry["riser_count"].as_u64().unwrap_or(0) as u32;
        let flight_mm = number(&route["clear_width_mm"], "stair.clear_width_mm")?;
        let landing_mm = geometry["landing_depth_mm"].as_f64().unwrap_or(1000.0);
        let orientation = route.get("orientation").and_then(Value::as_str).unwrap_or("right");
        let mut stair = Stair::default();
        stair.shape = shape;
        stair.risers = risers;
        stair.flight = flight_mm / 10.0;
        stair.left = orientation == "left";
        stair.landing = landing_mm / 10.0;
        stair.handrail = true;

        let mut furniture = Furniture::default();
        furniture.id = FurnitureId(*next_furniture);
        *next_furniture += 1;
        furniture.catalog = shape.catalog().to_owned();
        furniture.name = format!("NextAI {} Staircase", shape_text.to_uppercase());
        furniture.position = Point2::new((x + width / 2.0) / 10.0, (y + depth / 2.0) / 10.0);
        furniture.width = width / 10.0;
        furniture.depth = depth / 10.0;
        furniture.height = storey_height / 10.0;
        furniture.level = Some(level);
        furniture.stair = Some(stair);
        furniture.properties.insert("nextai:stair_shape".into(), shape_text.to_owned());
        furniture.properties.insert("nextai:upper_level_id".into(), route["upper_level_id"].as_str().unwrap_or("").to_owned());
        furniture.properties.insert("nextai:opening".into(), "derived_from_stair_object".into());
        home.furniture.push(furniture);
    }
    Ok(())
}

fn native_catalog(kind: &str, discipline: &str) -> String {
    match (discipline, kind) {
        ("electrical", "ceiling_light_point") => "light-ceiling",
        ("electrical", "general_socket_point") => "outlet-low",
        ("electrical", "lighting_switch_point") => "switch",
        ("plumbing", "soil_fixture") => "toilet",
        ("plumbing", "basin_fixture") => "basin-cabinet",
        ("plumbing", "shower_fixture") => "shower",
        ("plumbing", "sink_fixture") => "sink",
        ("plumbing", "utility_sink_fixture") => "basin-cabinet",
        ("plumbing", "washing_machine_fixture") => "washing-machine",
        _ => "box",
    }.to_owned()
}

fn add_mep(home: &mut Home, input: &Value, levels: &[Value],
           next_furniture: &mut u64, next_polyline: &mut u64) -> Result<(), String> {
    let Some(package) = input.get("mep_package") else { return Ok(()) };
    let source_storey = package.get("source").and_then(|s| s.get("storey")).and_then(Value::as_str).unwrap_or("Ground Floor");
    let storey_index = levels.iter().position(|level| level.get("name").and_then(Value::as_str) == Some(source_storey))
        .ok_or_else(|| format!("MEP source storey '{source_storey}' was not found in the building model"))?;
    let level = level_id(storey_index);
    let sheets = package.get("sheets").and_then(Value::as_object).ok_or("mep_package.sheets must be an object")?;

    for (discipline, sheet) in sheets {
        let native_discipline = match discipline.as_str() {
            "electrical" => Some(Discipline::Electrical),
            "plumbing" => Some(Discipline::Plumbing),
            "mechanical" => None,
            _ => return Err(format!("Unsupported MEP discipline '{discipline}'")),
        };
        let devices = sheet.get("devices").or_else(|| sheet.get("fixtures")).and_then(Value::as_array)
            .ok_or("MEP sheet devices/fixtures must be an array")?;
        for device in devices {
            let kind = text(&device["kind"], "mep.device.kind")?;
            let position = device.get("position_mm").ok_or("mep device position_mm is required")?;
            let x = number(&position["x_mm"], "mep.device.position_mm.x_mm")?;
            let y = number(&position["y_mm"], "mep.device.position_mm.y_mm")?;
            let mut furniture = Furniture::default();
            furniture.id = FurnitureId(*next_furniture);
            *next_furniture += 1;
            furniture.catalog = native_catalog(kind, discipline);
            furniture.name = device.get("room_name").and_then(Value::as_str).unwrap_or(kind).to_owned();
            furniture.position = Point2::new(x / 10.0, y / 10.0);
            furniture.width = 20.0;
            furniture.depth = 20.0;
            furniture.height = 10.0;
            furniture.level = Some(level);
            furniture.discipline = native_discipline;
            furniture.properties.insert("nextai:discipline".into(), discipline.clone());
            furniture.properties.insert("nextai:device_kind".into(), kind.to_owned());
            if let Some(room_id) = device.get("room_id").and_then(Value::as_str) {
                furniture.properties.insert("nextai:room_id".into(), room_id.to_owned());
            }
            home.furniture.push(furniture);
        }

        if let Some(routes) = sheet.get("routes").and_then(Value::as_array) {
            for route in routes {
                let points = route.get("points_mm").and_then(Value::as_array).ok_or("mep route points_mm is required")?;
                if points.len() < 2 { continue; }
                let mut native_points = Vec::with_capacity(points.len());
                for point in points {
                    let x = number(&point["x_mm"], "mep.route.point.x_mm")?;
                    let y = number(&point["y_mm"], "mep.route.point.y_mm")?;
                    native_points.push(Point2::new(x / 10.0, y / 10.0));
                }
                let mut line = Polyline::new(PolylineId(*next_polyline), native_points);
                *next_polyline += 1;
                line.level = Some(level);
                line.discipline = native_discipline;
                line.properties.insert("nextai:discipline".into(), discipline.clone());
                line.properties.insert("nextai:route_kind".into(), route.get("layer").and_then(Value::as_str).unwrap_or("route").to_owned());
                line.properties.insert("nextai:design_status".into(), "proposed".into());
                home.polylines.push(line);
            }
        }
    }
    Ok(())
}

fn validate_stairwell_alignment(model: &Value) -> Result<(), String> {
    let levels = model.get("levels").and_then(Value::as_array)
        .ok_or("building_model.levels must be an array")?;
    let routes = model.get("vertical_circulation").and_then(Value::as_array)
        .ok_or("building_model.vertical_circulation must be an array")?;
    for route in routes {
        if route.get("kind").and_then(Value::as_str) != Some("staircase") {
            continue;
        }
        let upper_id = text(&route["upper_level_id"], "stair.upper_level_id")?;
        let upper_index = upper_id.strip_prefix("level-")
            .and_then(|value| value.parse::<usize>().ok())
            .ok_or("stair.upper_level_id is not a NextAI level id")?;
        let upper = levels.get(upper_index).ok_or("Staircase refers to a missing upper level")?;
        let rooms = upper["floor_plan"]["rooms"].as_array()
            .ok_or("upper floor_plan.rooms must be an array")?;
        let footprint = route.get("footprint").ok_or("stair.footprint is required")?;
        let required = ["x_mm", "y_mm", "width_mm", "depth_mm"];
        let matching = rooms.iter().any(|room| {
            let kind = room.get("kind").and_then(Value::as_str).unwrap_or("");
            if kind != "stairwell" {
                return false;
            }
            required.iter().all(|key| {
                let expected = footprint.get(*key).and_then(Value::as_f64);
                let actual = room.get("rect").and_then(|r| r.get(*key)).and_then(Value::as_f64);
                matches!((expected, actual), (Some(a), Some(b)) if (a - b).abs() <= 1.0)
            })
        });
        if !matching {
            return Err(format!(
                "Upper level '{upper_id}' does not contain a stairwell/floor-opening zone aligned with the lower-level stair footprint."
            ));
        }
    }
    Ok(())
}

fn build_project(input: Value) -> Result<Value, String> {
    let model = input.get("building_model").ok_or("building_model is required")?;
    let level_values = model.get("levels").and_then(Value::as_array).ok_or("building_model.levels must be an array")?;
    if level_values.is_empty() { return Err("At least one building level is required".into()); }
    validate_stairwell_alignment(model)?;
    let mut home = Home::new(model.get("building").and_then(|b| b.get("name")).and_then(Value::as_str).unwrap_or("NextAI Building"));
    let mut next_room = 1_u64;
    let mut next_wall = 1_u64;
    let mut next_furniture = 1_u64;
    let mut next_polyline = 1_u64;

    for (index, level_value) in level_values.iter().enumerate() {
        let id = level_id(index);
        let mut level = Level::default();
        level.id = id;
        level.name = text(&level_value["name"], "level.name")?.to_owned();
        level.elevation = number(&level_value["elevation_mm"], "level.elevation_mm")? / 10.0;
        level.height = number(&level_value["height_mm"], "level.height_mm")? / 10.0;
        if let Some(plan) = level_value.get("floor_plan") {
            if index == 0 { home.wall_height = number(&plan["wall_height_mm"], "floor_plan.wall_height_mm")? / 10.0; }
            add_room_and_walls(&mut home, id, plan, &mut next_room, &mut next_wall)?;
        }
        home.levels.push(level);
    }
    home.selected_level = Some(level_id(0));
    add_stair_instances(&mut home, model, &mut next_furniture)?;
    add_mep(&mut home, &input, level_values, &mut next_furniture, &mut next_polyline)?;

    let checks: Vec<Value> = level_values.iter().enumerate().map(|(index, level)| {
        let id = level_id(index);
        let holes = stair_holes(&home, Some(id));
        let floors = floor_shapes(&home, Some(id));
        json!({
            "level_id": level["id"],
            "level_name": level["name"],
            "floor_shapes": floors.len(),
            "derived_stair_openings": holes.len(),
            "elevation_mm": level["elevation_mm"],
        })
    }).collect();
    let routes = model.get("vertical_circulation").and_then(Value::as_array).cloned().unwrap_or_default();
    if level_values.len() > 1 {
        for (index, check) in checks.iter().enumerate().skip(1) {
            let upper_id = level_values[index].get("id").and_then(Value::as_str).unwrap_or("");
            let expected = routes.iter().filter(|route| {
                route.get("kind").and_then(Value::as_str) == Some("staircase")
                    && route.get("upper_level_id").and_then(Value::as_str) == Some(upper_id)
            }).count();
            let actual = check["derived_stair_openings"].as_u64().unwrap_or(0) as usize;
            if actual != expected {
                return Err(format!("Level {} derived {} stair openings; expected {} from the lower-level stair objects", index + 1, actual, expected));
            }
        }
    }
    let home_json = serde_json::to_value(&home).map_err(|e| e.to_string())?;
    Ok(json!({
        "schema_version": "1.0.0",
        "engine": "NextAI Building Engine",
        "upstream_engine": "3d-new-era-ai/newera-core",
        "upstream_revision": "3b9bf5909f8050e6b27e9fcf20a055e72b00fecb",
        "units": "centimetres_in_native_core; millimetres_on_wire",
        "native_model": home_json,
        "checks": {
            "levels": checks,
            "wall_count": home.walls.len(),
            "room_count": home.rooms.len(),
            "stair_object_count": home.furniture.iter().filter(|f| f.is_stairs()).count(),
            "mep_symbol_count": home.furniture.iter().filter(|f| f.discipline.is_some() || f.properties.contains_key("nextai:discipline")).count(),
            "mep_route_count": home.polylines.iter().filter(|p| p.properties.contains_key("nextai:discipline")).count(),
            "save_format": "native_3d_new_era_home_json",
        },
        "native_application_execution": "handoff_ready_not_executed",
        "structural_design": "out_of_scope",
    }))
}

fn main() {
    let mut input = String::new();
    if let Err(error) = io::stdin().read_to_string(&mut input) {
        eprintln!("Could not read building model input: {error}");
        std::process::exit(2);
    }
    let result = serde_json::from_str::<Value>(&input)
        .map_err(|e| e.to_string())
        .and_then(build_project);
    match result {
        Ok(value) => println!("{}", value),
        Err(error) => {
            eprintln!("NextAI building engine failed: {error}");
            std::process::exit(1);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_input() -> Value {
        json!({
            "building_model": {
                "building": {"name": "Two-storey house"},
                "levels": [
                    {
                        "id": "level-0", "name": "Ground Floor",
                        "elevation_mm": 0, "height_mm": 3000,
                        "floor_plan": {
                            "envelope": {"width_mm": 12000, "depth_mm": 18000},
                            "wall_height_mm": 3000, "wall_thickness_mm": 200,
                            "rooms": [
                                {"id":"living","name":"Living Room","kind":"living","rect":{"x_mm":0,"y_mm":0,"width_mm":5000,"depth_mm":5000}},
                                {"id":"stairwell","name":"Stairwell / floor opening","kind":"stairwell","rect":{"x_mm":8000,"y_mm":5000,"width_mm":2000,"depth_mm":3000}}
                            ]
                        }
                    },
                    {
                        "id": "level-1", "name": "First Floor",
                        "elevation_mm": 3000, "height_mm": 3000,
                        "floor_plan": {
                            "envelope": {"width_mm": 12000, "depth_mm": 18000},
                            "wall_height_mm": 3000, "wall_thickness_mm": 200,
                            "rooms": [
                                {"id":"living-1","name":"Living Room","kind":"living","rect":{"x_mm":0,"y_mm":0,"width_mm":5000,"depth_mm":5000}},
                                {"id":"stairwell-1","name":"Stairwell / floor opening","kind":"stairwell","rect":{"x_mm":8000,"y_mm":5000,"width_mm":2000,"depth_mm":3000}}
                            ]
                        }
                    }
                ],
                "vertical_circulation": [{
                    "id":"stair-0-to-1","kind":"staircase","shape":"u","orientation":"right",
                    "lower_level_id":"level-0","upper_level_id":"level-1",
                    "footprint":{"x_mm":8000,"y_mm":5000,"width_mm":2000,"depth_mm":3000},
                    "clear_width_mm":900,
                    "stair_design":{"storey_height_mm":3000,"riser_count":18,"landing_depth_mm":1000}
                }]
            }
        })
    }

    #[test]
    fn produces_real_native_stair_and_a_derived_hole_in_the_upper_floor() {
        let output = build_project(sample_input()).expect("native building model should build");
        assert_eq!(output["checks"]["stair_object_count"], 1);
        assert_eq!(output["checks"]["levels"][0]["derived_stair_openings"], 0);
        assert_eq!(output["checks"]["levels"][1]["derived_stair_openings"], 1);
        assert_eq!(output["native_application_execution"], "handoff_ready_not_executed");
    }

    #[test]
    fn rejects_a_stair_route_without_a_matching_upper_floor_opening_zone() {
        let mut input = sample_input();
        input["building_model"]["levels"][1]["floor_plan"]["rooms"][1]["rect"]["x_mm"] = 7000.into();
        assert!(build_project(input).is_err());
    }

    #[test]
    fn attaches_electrical_and_mechanical_mep_to_native_floor_entities() {
        let mut input = sample_input();
        input["mep_package"] = json!({
            "source":{"storey":"Ground Floor"},
            "sheets":{
                "electrical":{
                    "devices":[{"kind":"ceiling_light_point","room_name":"Living Room","room_id":"living","position_mm":{"x_mm":2500,"y_mm":2500}}],
                    "routes":[{"layer":"E-CONDUIT","points_mm":[{"x_mm":100,"y_mm":100},{"x_mm":2500,"y_mm":2500}]}]
                },
                "mechanical":{
                    "devices":[{"kind":"split_ac_indoor_unit","room_name":"Living Room","room_id":"living","position_mm":{"x_mm":3000,"y_mm":2500}}],
                    "routes":[{"layer":"M-DUCT","points_mm":[{"x_mm":3000,"y_mm":2500},{"x_mm":9000,"y_mm":9000}]}]
                }
            }
        });
        let output = build_project(input).expect("MEP entities should be added");
        assert!(output["checks"]["mep_symbol_count"].as_u64().unwrap() >= 2);
        assert!(output["checks"]["mep_route_count"].as_u64().unwrap() >= 2);
    }
}
