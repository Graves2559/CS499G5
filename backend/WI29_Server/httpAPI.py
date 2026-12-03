'''
httpAPI.py


The backend router file.

Builds the FastAPI application: it asks the composition root (Container.py) for the services, mounts the
routers of the interface layer, and serves the frontend. The routes themselves are in interface/.
'''

import asyncio
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Response
from fastapi.staticfiles import StaticFiles
from starlette.types import Scope

from AI.interface.AIRoutes import buildAIRouter
from WI29_Server.Container import Container, buildContainer
from WI29_Server.interface.AccountRoutes import buildAccountRouter
from WI29_Server.interface.AuthRoutes import buildAuthRouter
from WI29_Server.interface.ErrorHandlers import registerErrorHandlers
from WI29_Server.interface.FileRoutes import buildFileRouter
from WI29_Server.interface.KeyRoutes import buildKeyRouter


class _CachedStaticFiles(StaticFiles):
    """
    StaticFiles sends no Cache-Control header by default, so browsers fall back to heuristic
    caching and can keep serving a stale index.html (pointing at asset filenames that no longer
    exist after a rebuild). vite's build hashes asset filenames on every change, so those can be
    cached forever; index.html (and anything else without a content hash) must always be
    revalidated so the browser picks up the new asset names.
    """

    def file_response(self, full_path, stat_result, scope: Scope, status_code: int = 200) -> Response:
        response = super().file_response(full_path, stat_result, scope, status_code)
        path = scope["path"]
        if path.startswith("/assets/"):
            response.headers["cache-control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["cache-control"] = "no-cache"
        return response


class HttpAPI(FastAPI):
    def __init__(self, container: Optional[Container] = None):
        self.container = container or buildContainer()
        seed = self.container.seedAdmin

        @asynccontextmanager
        async def lifespan(app):
            asyncio.get_running_loop().run_in_executor(None, seed)
            yield

        super().__init__(lifespan=lifespan)
        registerErrorHandlers(self)

        """ Testing purposes. If this is executed, it will override the static files bound at the root URL.
        @self.get("/")
        def read_root():
            return {"message": "Hello over HTTPS!"} """

        # Do the lightweight ones first before the static files. If the static files are done first
        # it will make the favicon.ico function done after the static files, potentially causing unnecessary 404s.
        # That is, the browser's automatic 404 requests will be displayed, because said function(s) aren't executed.
        @self.get("/favicon.ico", include_in_schema=False)
        def favicon():
            # avoids noisy 404s from browsers auto-requesting a favicon
            return Response(status_code=204)

        # API routes here
        c = self.container
        self.include_router(buildAuthRouter(c.auth, c.settings.sessionSeconds))
        self.include_router(buildFileRouter(c.auth, c.files))
        self.include_router(buildKeyRouter(c.auth, c.keys, c.files, c.emailSender))
        self.include_router(buildAccountRouter(c.auth))
        self.include_router(buildAIRouter(c.models, c.aiWorkflow, c.auth, c.files))

        # Static files (frontend) binded to the root/public URL (provided by the Tunneling service)
        # CONNECTS "app" folder to the backend
        self.mount("/", _CachedStaticFiles(directory=c.settings.staticDir, html=True), name="static")
