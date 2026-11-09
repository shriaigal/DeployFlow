from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1 import api_router
from app.core.config import get_settings

app = FastAPI(title="DeployFlow API", version="0.1.0")
s = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=[s.frontend_url, "http://192.168.40.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(HTTPException)
async def http_error(_: Request, exc: HTTPException):
    return JSONResponse({"error": {"code": exc.status_code, "message": exc.detail}}, exc.status_code,
                        headers=getattr(exc, "headers", None))


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    details = [{"field": ".".join(str(x) for x in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()]
    return JSONResponse({"error": {"code": 422, "message": "Validation failed", "details": details}}, 422)


@app.get("/healthz", tags=["meta"])
def healthz():
    return {"status": "ok"}


app.include_router(api_router)
