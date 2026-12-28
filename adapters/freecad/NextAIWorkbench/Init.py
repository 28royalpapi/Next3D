"""Standalone FreeCAD NextAI workbench initialization.

The actual workbench registration lives in InitGui.py. The runtime remains optional;
the CAD application must still open normally when the local model is unavailable.
"""
import os

os.environ["NEXTAI_HOST_ID"] = "freecad"
