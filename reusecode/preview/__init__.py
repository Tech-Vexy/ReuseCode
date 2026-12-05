"""Fly.io Machines preview connector.

Spins up a temporary Fly Machine for web projects, returns a browser-
accessible URL, and tears the Machine down when the preview is complete.

Typical agent workflow
----------------------
1. Agent calls ``preview_deploy`` after building/scaffolding a web app.
2. The tool creates a Machine, waits for it to reach ``started``, and
   returns the preview URL.
3. The URL is shown to the user (browser-accessible, public HTTPS).
4. When the user is done, the agent calls ``preview_destroy`` with the
   Machine id returned by ``preview_deploy``.

No persistent Fly app is required beyond the app shell created once with
``fly apps create --name <fly_app_name>``.
"""

from .fly_machine import FlyMachinesClient, PreviewError, PreviewInfo

__all__ = ["FlyMachinesClient", "PreviewInfo", "PreviewError"]
