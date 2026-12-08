#!/usr/bin/env python3
"""Brand BIMCraft's native Assistant as Next AI and add the Next3D designer credit."""
from __future__ import annotations

from pathlib import Path
import sys

CREDIT = "Designed by Yakub Muhammed Olajuwon"


def replace_once(path: Path, old: str, new: str, description: str) -> None:
    source = path.read_text(encoding="utf-8")
    if new in source:
        return
    count = source.count(old)
    if count != 1:
        raise SystemExit(
            f"{description}: expected one source match, found {count}; "
            f"refusing to patch {path}"
        )
    path.write_text(source.replace(old, new, 1), encoding="utf-8")


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply-nextbim-assistant-workspace.py <BIMCraft source root>")
    root = Path(sys.argv[1]).resolve()
    dock = root / "crates/ui-egui/src/dock.rs"
    assistant = root / "crates/ui-egui/src/assistant.rs"

    replace_once(
        dock,
        '            Palette::Assistant => msg!("Assistant"),',
        '            Palette::Assistant => msg!("Next AI"),',
        "Next AI palette label",
    )
    replace_once(
        dock,
        '        Palette::ALL.into_iter().find(|p| p.name() == name)',
        '        if name == "Assistant" {\\n'
        '            return Some(Palette::Assistant);\\n'
        '        }\\n'
        '        Palette::ALL.into_iter().find(|p| p.name() == name)',
        "Legacy palette-name compatibility",
    )

    early_return = '''            });
            return;
        }
        let ctx = ui.ctx().clone();'''
    early_return_credit = '''            });
            ui.add_space(4.0);
            ui.label(RichText::new("Designed by Yakub Muhammed Olajuwon").small().color(pal().muted));
            return;
        }
        let ctx = ui.ctx().clone();'''
    replace_once(assistant, early_return, early_return_credit,
                 "NextBIM credit when local assistant transport is unavailable")

    palette_end = '''            });
        });
    }

    /// File > Settings > Assistant:'''
    palette_end_credit = '''            });
        });
        ui.add_space(4.0);
        ui.label(RichText::new("Designed by Yakub Muhammed Olajuwon").small().color(pal().muted));
    }

    /// File > Settings > Assistant:'''
    replace_once(assistant, palette_end, palette_end_credit,
                 "NextBIM Next AI workspace designer credit")

    print(
        "NEXT BIM WORKSPACE PASS: native Assistant is labelled Next AI, "
        "remains on-demand, legacy saved palette names remain readable, and designer credit is visible."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
