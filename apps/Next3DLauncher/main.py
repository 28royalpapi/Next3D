#!/usr/bin/env python3
"""Next3D 2027 desktop launcher: architectural splash and native CAD/BIM chooser."""
from __future__ import annotations
import os, subprocess, sys, tkinter as tk
from pathlib import Path
from tkinter import messagebox

APP_ROOT = Path(__file__).resolve().parents[2]
PRODUCT_NAME = "Next3D 2027"
PRODUCT_VERSION = "2027"

def _candidate_paths(kind: str) -> list[Path]:
    if kind == "nextcad":
        override = os.environ.get("NEXTCAD_EXECUTABLE")
        bundled = [APP_ROOT/"upstream"/"FreeCAD"/".pixi"/"envs"/"default"/"Library"/"bin"/"FreeCAD.exe",
                   APP_ROOT/"upstream"/"FreeCAD"/"build"/"relWithDebInfo"/"bin"/"FreeCAD.exe",
                   APP_ROOT/"upstream"/"FreeCAD"/"build"/"relWithDebInfo"/"bin"/"FreeCAD",
                   APP_ROOT/"runtime"/"NextCAD"/"NextCAD.exe", APP_ROOT/"runtime"/"NextCAD"/"bin"/"NextCAD.exe",
                   APP_ROOT/"runtime"/"NextCAD"/"bin"/"FreeCAD", APP_ROOT/"runtime"/"NextCAD.app"/"Contents"/"MacOS"/"NextCAD",
                   APP_ROOT/"runtime"/"NextCAD"/"NextCAD", APP_ROOT/"apps"/"NextCAD"/"build"/"bin"/"NextCAD.exe",
                   APP_ROOT/"apps"/"NextCAD"/"build"/"bin"/"NextCAD"]
        names = ("NextCAD.exe", "NextCAD", "FreeCAD.exe", "FreeCAD", "freecad")
    elif kind == "nextbim":
        override = os.environ.get("NEXTBIM_EXECUTABLE")
        bundled = [APP_ROOT/"upstream"/"BIMCraft"/"target"/"release"/"nextbim.exe",
                   APP_ROOT/"upstream"/"BIMCraft"/"target"/"release"/"bimcraft.exe",
                   APP_ROOT/"upstream"/"BIMCraft"/"target"/"release"/"nextbim",
                   APP_ROOT/"upstream"/"BIMCraft"/"target"/"release"/"bimcraft",
                   APP_ROOT/"runtime"/"NextBIM"/"NextBIM.exe", APP_ROOT/"runtime"/"NextBIM"/"NextBIM",
                   APP_ROOT/"runtime"/"NextBIM.app"/"Contents"/"MacOS"/"NextBIM",
                   APP_ROOT/"apps"/"NextBIM"/"target"/"release"/"nextbim.exe",
                   APP_ROOT/"apps"/"NextBIM"/"target"/"release"/"nextbim"]
        names = ("nextbim.exe", "nextbim", "NextBIM.exe", "NextBIM", "bimcraft.exe", "bimcraft")
    else:
        raise ValueError(f"Unknown application key: {kind}")
    candidates = [Path(override).expanduser()] if override else []
    candidates.extend(bundled)
    from shutil import which
    for name in names:
        found = which(name)
        if found: candidates.append(Path(found))
    return candidates

def build_launch_configuration(kind: str, runtime: Path, app_args: list[str] | None = None) -> tuple[list[str], dict[str, str]]:
    if kind not in ("nextcad", "nextbim"):
        raise ValueError(f"Unknown application key: {kind}")
    command = [str(runtime)]
    environment = os.environ.copy()
    environment["NEXT3D_HOME"] = str(APP_ROOT)
    if os.name == "nt":
        runtime_dirs = [runtime.parent]
        if kind == "nextcad":
            freecad_env = APP_ROOT / "upstream" / "FreeCAD" / ".pixi" / "envs" / "default"
            runtime_dirs.extend([freecad_env/"Library"/"bin", freecad_env/"Scripts",
                                 APP_ROOT/"upstream"/"FreeCAD"/"build"/"relWithDebInfo"/"bin"])
        environment["PATH"] = os.pathsep.join([*(str(p.resolve()) for p in runtime_dirs),
                                                 environment.get("PATH", "")])
    if kind == "nextbim":
        environment["BIMCRAFT_NO_UPDATE_CHECK"] = "1"
    command.extend(app_args if app_args is not None else sys.argv[1:])
    return command, environment

def find_runtime(kind: str) -> Path | None:
    for candidate in _candidate_paths(kind):
        if candidate.is_file() and (os.name == "nt" or os.access(candidate, os.X_OK)):
            return candidate.resolve()
    return None

class LauncherButton(tk.Label):
    def __init__(self, parent, text, command, *, bg="#087b9d", fg="#ffffff") -> None:
        super().__init__(parent, text=text, bg=bg, fg=fg, font=("Segoe UI", 10, "bold"),
                         cursor="hand2", padx=14, pady=11, takefocus=1)
        self._command = command
        self.bind("<Button-1>", lambda _event: self.invoke())
        self.bind("<Return>", lambda _event: self.invoke())
        self.bind("<Enter>", lambda _event: self.configure(bg="#075e7a"))
        self.bind("<Leave>", lambda _event: self.configure(bg=bg))
    def invoke(self) -> None:
        self._command()

class Next3DLauncher:
    BG="#f5f9fc"; TEXT="#10243a"; MUTED="#5c7185"; BLUE="#087b9d"
    PALE="#eaf3f8"; BORDER="#d5e1e9"; WHITE="#ffffff"
    def __init__(self, root: tk.Tk) -> None:
        self.root=root; self.buttons: dict[str,LauncherButton]={}; self._splash_started=False
        root.title(PRODUCT_NAME); root.configure(bg=self.BG); root.minsize(900,600)
        root.geometry("1120x700")
        self._center(); self._build_splash()

    def _center(self):
        self.root.update_idletasks()
        sw,sh=self.root.winfo_screenwidth(),self.root.winfo_screenheight()
        w=min(1120,max(900,sw-80)); h=min(700,max(600,sh-100))
        self.root.geometry(f"{w}x{h}+{max(0,(sw-w)//2)}+{max(0,(sh-h)//2)}")

    def _clear_root(self):
        for child in self.root.winfo_children(): child.destroy()

    def _architectural_background(self, canvas: tk.Canvas, w: int, h: int):
        sx,sy=w/1000,h/600
        def xy(points): return [v*(sx if i%2==0 else sy) for i,v in enumerate(points)]
        # Fine architectural drawing grid and pale construction geometry.
        for x in range(0,1001,40):
            canvas.create_line(x*sx,0,x*sx,h,fill="#edf3f7",width=1)
        for y in range(0,601,40):
            canvas.create_line(0,y*sy,w,y*sy,fill="#edf3f7",width=1)
        for points in ([20,510,370,160],[80,600,450,210],[560,0,980,420],[470,560,1000,80],
                       [0,260,300,560],[620,600,1000,230]):
            canvas.create_line(*xy(points),fill="#dce8ef",width=1)
        # Perspective three-storey glass building, drawn as real vector linework.
        c="#5d91b0"; pale="#9bbbd0"; dark="#326b8d"
        def line(points,color=c,width=2): canvas.create_line(*xy(points),fill=color,width=width)
        # base and roof perspective
        line([535,430,760,470,950,365,735,322],dark,3)
        line([535,230,760,275,950,170,735,125],dark,3)
        line([535,230,535,430,760,470,760,275],c,3)
        line([760,275,950,170,950,365,760,470],c,3)
        line([535,230,735,125,950,170],dark,3)
        line([520,218,735,108,970,160],pale,2)
        # floor slabs and façade divisions
        for z in (292,355):
            line([535,z,760,z+43,950,z-63],c,2)
            line([760,z+43,760,z+106,950,z+1],pale,1)
        for x in (580,630,680,725):
            line([x,239+(x-535)*.20,x,438+(x-535)*.20],pale,1)
        for x in (795,845,895):
            line([x,255-(x-760)*.55,x,449-(x-760)*.55],pale,1)
        # windows, mullions and ground-floor entrance
        for y in (255,318,381):
            for x in (548,592,636,680,724):
                line([x,y+(x-535)*.20,x+28,y+5+(x-535)*.20],pale,2)
        for y in (205,268,331):
            for x in (775,823,871,919):
                line([x,y-(x-760)*.55,x+28,y-15-(x-760)*.55],pale,2)
        line([700,392,700,447,744,455,744,401],dark,2)
        line([720,396,720,450],pale,1)
        # subtle blueprint dimensions
        line([515,465,770,510,975,400],pale,1)
        line([520,220,520,470],pale,1)
        canvas.create_text(w*.78,h*.88,text="ARCHITECTURE  /  ENGINEERING  /  DESIGN",
                           fill="#9bb3c3",font=("Segoe UI",8,"bold"))

    def _brand_mark(self, canvas, x, y, scale=1.0, color="#087b9d"):
        p=[(x,y+48*scale),(x,y),(12*scale+x,y),(42*scale+x,y+36*scale),
           (42*scale+x,y),(54*scale+x,y),(54*scale+x,y+48*scale),
           (42*scale+x,y+48*scale),(12*scale+x,y+14*scale),(12*scale+x,y+48*scale)]
        canvas.create_polygon(*[v for pair in p for v in pair],fill=color,outline="")
        canvas.create_polygon(x+39*scale,y+5*scale,x+54*scale,y-3*scale,
                              x+48*scale,y+15*scale,x+36*scale,y+24*scale,
                              fill="#49b7d1",outline="")

    def _build_splash(self):
        self._clear_root()
        shell=tk.Frame(self.root,bg=self.BG); shell.pack(fill="both",expand=True)
        canvas=tk.Canvas(shell,bg=self.BG,highlightthickness=0)
        canvas.pack(fill="both",expand=True)
        self.root.update_idletasks()
        w=max(900,self.root.winfo_width()); h=max(600,self.root.winfo_height())
        self._architectural_background(canvas,w,h)
        # Brand left, building right: the exact composition of the selected Concept C.
        self._brand_mark(canvas,w*.105,h*.285,1.55)
        canvas.create_text(w*.105,h*.405,text="Next3D",anchor="w",fill="#10243a",
                           font=("Segoe UI",42,"bold"))
        canvas.create_text(w*.105+174,h*.405,text="2027",anchor="w",fill="#10243a",
                           font=("Segoe UI",39,"normal"))
        canvas.create_text(w*.125,h*.465,text="B U I L D   A   S M A R T E R   T O M O R R O W",
                           anchor="w",fill="#31485d",font=("Segoe UI",10,"bold"))
        bar_x,bar_y,bar_w=w*.18,h*.78,w*.42
        canvas.create_rectangle(bar_x,bar_y,bar_x+bar_w,bar_y+9,fill="#d8e7ed",outline="")
        progress=canvas.create_rectangle(bar_x,bar_y,bar_x+2,bar_y+9,fill=self.BLUE,outline="")
        status=canvas.create_text(bar_x+bar_w/2,bar_y+35,text="Initializing Next3D 2027...",
                                  fill=self.TEXT,font=("Segoe UI",11))
        self._splash_started=True
        def tick(value=0):
            if not self.root.winfo_exists(): return
            fraction=min(1.0,value/100)
            canvas.coords(progress,bar_x,bar_y,bar_x+bar_w*fraction,bar_y+9)
            if value<100:
                self.root.after(26,lambda:tick(min(100,value+2)))
            else:
                canvas.itemconfigure(status,text="Ready")
                self.root.after(380,self._build)
        self.root.after(160,lambda:tick())

    def _draw_cad_icon(self,canvas,x,y):
        canvas.create_polygon(x,y-34,x+34,y-14,x+34,y+25,x,y+45,x-34,y+25,x-34,y-14,
                              fill="#167fc1",outline="")
        canvas.create_polygon(x,y-15,x+17,y-5,x,y+6,x-17,y-5,fill="#eaf7ff",outline="")
        canvas.create_line(x,y+6,x,y+29,x+18,y+18,fill="#d9f1ff",width=3)
        canvas.create_line(x,y+6,x-18,y+18,fill="#d9f1ff",width=3)

    def _draw_bim_icon(self,canvas,x,y):
        c="#267da5"
        canvas.create_line(x-31,y+30,x-31,y-12,x,y-32,x+31,y-12,x+31,y+30,
                           x,y+47,x-31,y+30,fill=c,width=3)
        canvas.create_line(x-31,y-12,x,y+7,x+31,y-12,fill=c,width=2)
        canvas.create_line(x,y-32,x,y+7,x,y+47,fill=c,width=2)
        canvas.create_line(x-14,y-3,x-14,y+34,x+14,y+34,x+14,y-3,fill="#75a9c1",width=2)

    def _build(self):
        self._clear_root()
        self.root.configure(bg="#f5f8fb")
        shell=tk.Frame(self.root,bg="#f5f8fb"); shell.pack(fill="both",expand=True)
        top=tk.Frame(shell,bg="#ffffff",height=76,highlightthickness=1,highlightbackground=self.BORDER)
        top.pack(fill="x"); top.pack_propagate(False)
        brand=tk.Canvas(top,width=48,height=48,bg="#ffffff",highlightthickness=0)
        brand.pack(side="left",padx=(28,10),pady=12); self._brand_mark(brand,4,7,.72)
        tk.Label(top,text=PRODUCT_NAME,bg="#ffffff",fg=self.TEXT,font=("Segoe UI",16,"bold")).pack(side="left")
        tk.Label(top,text="ENGINEERING SUITE",bg="#ffffff",fg=self.MUTED,
                 font=("Segoe UI",8,"bold")).pack(side="left",padx=14,pady=(8,0))
        content=tk.Frame(shell,bg="#f5f8fb"); content.pack(fill="both",expand=True,padx=58,pady=(34,20))
        tk.Label(content,text="Choose Your Product",bg="#f5f8fb",fg=self.TEXT,
                 font=("Segoe UI",25,"bold")).pack(pady=(4,26))
        cards=tk.Frame(content,bg="#f5f8fb"); cards.pack(fill="both",expand=True)
        cards.grid_columnconfigure(0,weight=1,uniform="products"); cards.grid_columnconfigure(1,weight=1,uniform="products")
        cards.grid_rowconfigure(0,weight=1)
        self._product_card(cards,0,"NextCAD","Design. Innovate.",
            "A full native parametric CAD environment for precision design and engineering.", "nextcad")
        self._product_card(cards,1,"Next BIM","Plan. Build.",
            "A native building information modelling workspace for coordinated projects.", "nextbim")
        footer=tk.Frame(content,bg="#f5f8fb"); footer.pack(fill="x",pady=(18,0))
        tk.Frame(footer,bg=self.BORDER,height=1).pack(fill="x",pady=(0,12))
        tk.Label(footer,text="Next3D 2027  —  Unified Engineering Suite",bg="#f5f8fb",fg=self.MUTED,
                 font=("Segoe UI",9)).pack()

    def _product_card(self,parent,col,name,tagline,description,key):
        card=tk.Frame(parent,bg="#ffffff",highlightthickness=1,highlightbackground="#d8e2e9")
        card.grid(row=0,column=col,sticky="nsew",padx=(0,14) if col==0 else (14,0),pady=4)
        card.pack_propagate(False)
        inner=tk.Frame(card,bg="#ffffff"); inner.pack(fill="both",expand=True,padx=28,pady=22)
        icon=tk.Canvas(inner,width=104,height=100,bg="#ffffff",highlightthickness=0)
        icon.pack(pady=(10,12))
        if key=="nextcad": self._draw_cad_icon(icon,52,48)
        else: self._draw_bim_icon(icon,52,43)
        tk.Label(inner,text=name,bg="#ffffff",fg=self.TEXT,font=("Segoe UI",24,"bold")).pack()
        tk.Label(inner,text=tagline,bg="#ffffff",fg="#253e55",font=("Segoe UI",11)).pack(pady=(10,7))
        tk.Label(inner,text=description,bg="#ffffff",fg=self.MUTED,font=("Segoe UI",10),
                 wraplength=350,justify="center").pack(pady=(0,10))
        runtime=find_runtime(key)
        status=f"Ready  ·  {runtime.name}" if runtime else "Application runtime not installed"
        color="#16815f" if runtime else "#ad7130"
        tk.Label(inner,text=status,bg="#ffffff",fg=color,font=("Segoe UI",9)).pack(pady=(4,8))
        label="Open NextCAD" if key=="nextcad" else "Open Next BIM"
        btn=LauncherButton(inner,label,command=lambda k=key:self.open_app(k),bg=self.BLUE)
        btn.pack(fill="x",pady=(4,0)); self.buttons[key]=btn

    def open_app(self,kind:str):
        runtime=find_runtime(kind); product="NextCAD" if kind=="nextcad" else "Next BIM"
        if runtime is None:
            env_var="NEXTCAD_EXECUTABLE" if kind=="nextcad" else "NEXTBIM_EXECUTABLE"
            messagebox.showwarning(f"{product} runtime not found",
                f"{product} has not been built or installed in this checkout.\n\n"
                f"Expected a packaged runtime beside Next3D, or set {env_var} to its executable.\n\n"
                "This is a real runtime check: no placeholder application has been launched.",parent=self.root)
            return
        try:
            command,environment=build_launch_configuration(kind,runtime)
            subprocess.Popen(command,env=environment)
        except OSError as exc:
            messagebox.showerror(f"Could not start {product}",str(exc),parent=self.root)

def main()->int:
    root=tk.Tk(); Next3DLauncher(root); root.mainloop(); return 0
if __name__=="__main__":
    raise SystemExit(main())
