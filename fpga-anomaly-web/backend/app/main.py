"""FastAPI app: REST endpoints, WebSocket fan-out, and the existing Dashboard served as static files."""
from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .service import Service, Settings

DEFAULT_FRONTEND = Path(__file__).resolve().parents[2] / "fpga-anomaly-dashboard"
from . import VERSION  # noqa: E402


class RecordSettings(BaseModel):
    enabled: bool | None = None
    pre_s: float | None = None
    post_s: float | None = None
    max_s: float | None = None
    max_total_mb: float | None = None


class ModeRequest(BaseModel):
    mode: str
    port: str | None = None
    replay: str | None = None
    baud: int | None = None
    clock_mhz: float | None = None
    esp_port: str | None = None
    esp_baud: int | None = None


def create_app(settings: Settings | None = None, frontend_dir: Path | None = DEFAULT_FRONTEND,
               status_interval: float = 1.0) -> FastAPI:
    svc = Service(settings or Settings())

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        svc.attach_loop(asyncio.get_running_loop())
        try:
            svc.start()
        except ValueError as e:                  # e.g. LIVE without a port: keep serving, report the error
            svc.uart = {"state": "error", "last_error": str(e)}

        async def ticker():
            while True:
                await asyncio.sleep(status_interval)
                svc.poll()
                svc.hub.publish({"type": "status", "data": svc.status()})

        t = asyncio.create_task(ticker())
        yield
        t.cancel()
        svc.stop()

    app = FastAPI(title="FPGA Video Anomaly Detection – backend", lifespan=lifespan)
    app.state.svc = svc

    @app.middleware("http")
    async def no_stale_files(request, call_next):
        # make the browser re-check every page/script on load, so an updated web is never hidden by its cache
        resp = await call_next(request)
        resp.headers.setdefault("Cache-Control", "no-cache")
        return resp

    @app.get("/api/status")
    def status():
        return dict(svc.status(), version=VERSION)

    @app.get("/api/latest")
    def latest():
        return {"mode": svc.mode, "demo": svc.mode != "live", "record": svc.latest}

    @app.get("/api/history")
    def history(limit: int = Query(300, ge=1, le=20000)):
        return {"mode": svc.mode, "demo": svc.mode != "live", "records": svc.get_history(limit)}

    @app.get("/api/events")
    def events(limit: int = Query(500, ge=1, le=1000)):
        return {"mode": svc.mode, "demo": svc.mode != "live", "events": svc.get_events(limit)}

    @app.get("/api/frame")
    def frame():
        """Latest camera preview frame from the ESP32 (LIVE with an ESP32 port), or null."""
        return {"frame": svc.get_frame()}

    # ---------------------------------------------------------------- alarm video clips
    rec = svc.recorder

    @app.get("/api/recordings")
    def recordings():
        clips = rec.list_clips()
        return {"clips": clips, "usage_bytes": sum(c["bytes"] for c in clips), "status": rec.status()}

    @app.post("/api/record-settings")
    def record_settings(req: RecordSettings):
        try:
            return svc.set_record_cfg(**req.model_dump())
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.get("/api/recordings/{cid}")
    def recording(cid: str):
        m = rec.meta(cid)
        if not m:
            raise HTTPException(404, "clip not found")
        return m

    @app.get("/api/recordings/{cid}/clip.avi")
    def recording_file(cid: str):
        d = rec.clip_dir(cid)
        if not d:
            raise HTTPException(404, "clip not found")
        return FileResponse(d / "clip.avi", media_type="video/x-msvideo", filename=f"bat_thuong_{cid}.avi")

    @app.get("/api/recordings/{cid}/frame/{i}")
    def recording_frame(cid: str, i: int):
        data = rec.frame(cid, i)
        if data is None:
            raise HTTPException(404, "frame not found")
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})

    @app.delete("/api/recordings/{cid}")
    def recording_delete(cid: str):
        if not rec.delete(cid):
            raise HTTPException(409, "clip not found or still recording")
        return {"deleted": cid}

    @app.get("/api/config")
    def config():
        return svc.config()

    @app.post("/api/mode")
    def set_mode(req: ModeRequest):
        try:
            return svc.set_mode(req.mode, req.port, req.replay, req.baud, req.clock_mhz, req.esp_port, req.esp_baud)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.get("/api/ports")
    def ports():
        try:
            from serial.tools import list_ports
        except ImportError:
            return {"ports": [], "error": "pyserial not installed"}
        return {"ports": [{"device": p.device, "description": p.description, "hwid": p.hwid}
                          for p in list_ports.comports()]}

    @app.websocket("/ws")
    async def ws(sock: WebSocket):
        await sock.accept()
        q = svc.hub.add()
        try:
            await sock.send_json({"type": "hello", "status": dict(svc.status(), version=VERSION), "history": svc.get_history(375),
                                 "events": svc.get_events(200), "config": svc.config()})

            async def pump():
                while True:
                    await sock.send_json(await q.get())

            async def drain():                    # detects the client closing the socket
                while True:
                    await sock.receive_text()

            tasks = [asyncio.create_task(pump()), asyncio.create_task(drain())]
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in pending:
                t.cancel()
            for t in done:
                exc = t.exception()
                if exc and not isinstance(exc, WebSocketDisconnect):
                    raise exc
        except WebSocketDisconnect:
            pass
        finally:
            svc.hub.remove(q)

    if frontend_dir is not None and Path(frontend_dir).is_dir():
        app.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="frontend")
    return app
