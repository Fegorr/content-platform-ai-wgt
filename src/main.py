from fastapi import FastAPI

from src.routers import auth, videos

app = FastAPI()
app.include_router(auth.router)
app.include_router(videos.router)
