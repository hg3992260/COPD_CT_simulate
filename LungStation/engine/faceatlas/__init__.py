"""Face-Atlas microCT viewer engine.

A headless VTK engine that serves volume rendering (VR) and multiplanar
reconstruction (MPR) frames over a small local HTTP API.  The Electron/Xel
front-end in ``../renderer`` is the only client.
"""

__version__ = "1.1.3"
APP_NAME = "Face-Atlas Viewer"
