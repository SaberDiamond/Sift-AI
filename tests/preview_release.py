"""Two isolated, fictional cases ready for manual synthesis review after a frontend build."""
import sys

import uvicorn
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import REPOSITORY_ROOT
from app.main import app
from tests.test_release import NAMES, ReleaseJourney


def offline(event, args):
    if event in ("socket.connect", "socket.sendto") or (event == "open" and str(args[0]).endswith(".env")):
        raise PermissionError("Offline preview only")


def main():
    sys.addaudithook(offline)
    journey = ReleaseJourney()
    try:
        journey.setUp()
        for names in (NAMES, ["Willow", "Birch", "Elm"]):
            journey.provider.reset_mock()
            journey.prepare(names)
            print(f"Open http://127.0.0.1:5198/workspace/{journey.case.split('/')[-1]}", flush=True)

        def respond(**kwargs):
            mode = "provider" if "Willow" in kwargs["context_json"] else "success"
            return journey.scripted(mode)(**kwargs)

        journey.reply.side_effect = respond
        dist = REPOSITORY_ROOT / "frontend/dist"
        app.mount("/assets", StaticFiles(directory=dist / "assets"))

        @app.get("/{path:path}")
        def page(path: str):
            return FileResponse(dist / (path if path in ("sift.svg", "office.svg") else "index.html"))

        uvicorn.run(app, host="127.0.0.1", port=5198, access_log=False, log_level="warning")
    finally:
        journey.doCleanups()


if __name__ == "__main__":
    main()
