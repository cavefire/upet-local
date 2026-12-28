"""Serves the built interface. The files are read once, so nothing else can ever be requested."""
from __future__ import annotations

import mimetypes
from pathlib import Path

from aiohttp import web

from .web import HttpError


class Static:
    def __init__(self, folder: Path):
        self.files = {f"/{f.relative_to(folder).as_posix()}": f.read_bytes() for f in folder.rglob("*") if f.is_file()}

    async def __call__(self, req: web.Request) -> web.Response:
        path = "/index.html" if req.path == "/" else req.path
        body = self.files.get(path)
        if body is None:
            raise HttpError(404, "Not found.")
        res = web.Response(body=body, content_type=mimetypes.guess_type(path)[0] or "application/octet-stream")
        if path.startswith("/assets/"):   # their names change with their content
            res.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        if len(body) > 1024:
            res.enable_compression()
        return res
