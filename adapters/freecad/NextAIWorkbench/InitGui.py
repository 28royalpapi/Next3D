"""FreeCAD Workbench registration entry point for the standalone NextAI add-on."""
import os
import subprocess
import socket
import FreeCADGui as Gui

os.environ["NEXTAI_HOST_ID"] = "freecad"


def _ensure_nextai_runtime():
    """Start the hidden per-user model host without asking the FreeCAD user to configure anything."""
    local_app_data = os.environ.get("LOCALAPPDATA", "")
    install_dir = ""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\\Next3D\\NextAI") as key:
            install_dir, _ = winreg.QueryValueEx(key, "InstallDir")
    except (ImportError, OSError):
        pass
    if not install_dir:
        install_dir = os.path.join(local_app_data, "Programs", "NextAI")
    executable = os.path.join(install_dir, "NextAI.exe")
    if not os.path.isfile(executable):
        return
    try:
        with socket.create_connection(("127.0.0.1", 8001), timeout=0.25):
            return
    except OSError:
        pass
    try:
        listing = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq NextAI.exe", "/NH"],
            capture_output=True,
            text=True,
            timeout=2,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if any(line.strip().lower().startswith("nextai.exe") for line in listing.stdout.splitlines()):
            return
    except Exception:
        pass
    try:
        subprocess.Popen(
            [executable, "--runtime-only"],
            cwd=os.path.dirname(executable),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as exc:
        try:
            import FreeCAD
            FreeCAD.Console.PrintWarning("NextAI local runtime could not be started: %s\\n" % exc)
        except Exception:
            pass


_ensure_nextai_runtime()


class NextAIShowWorkspaceCommand:
    """FreeCAD GUI command used by the NextAI menu and toolbar."""

    def GetResources(self):
        return {
            "MenuText": "Open NextAI",
            "ToolTip": "Open the local NextAI engineering workspace",
            "Pixmap": "",
        }

    def Activated(self):
        from nextai_panel import show_panel
        show_panel()

    def IsActive(self):
        return True


Gui.addCommand("NextAI_ShowWorkspace", NextAIShowWorkspaceCommand())


class NextAIWorkbench:
    MenuText = "NextAI"
    ToolTip = "Independent NextAI engineering operator"
    Icon = ""

    def Initialize(self):
        from nextai_panel import show_panel
        self.appendMenu("NextAI", ["NextAI_ShowWorkspace"])
        self.appendToolbar("NextAI", ["NextAI_ShowWorkspace"])

    def GetClassName(self):
        return "Gui::PythonWorkbench"

    def Activated(self):
        from nextai_panel import show_panel
        show_panel()

    def Deactivated(self):
        return None


Gui.addWorkbench(NextAIWorkbench())

def _show_nextai_on_startup():
    """Open the dock after FreeCAD has created its main window and dock areas."""
    try:
        from nextai_panel import show_panel
        show_panel()
    except Exception as exc:
        try:
            import FreeCAD
            FreeCAD.Console.PrintWarning("NextAI startup panel could not open: %s\n" % exc)
        except Exception:
            pass


# FreeCAD executes InitGui.py for enabled GUI workbenches during startup.
# Defer dock creation until its main window and Qt dock areas are ready.
try:
    from PySide import QtCore
except ImportError:
    try:
        from PySide2 import QtCore
    except ImportError:
        from PySide6 import QtCore

QtCore.QTimer.singleShot(0, _show_nextai_on_startup)
