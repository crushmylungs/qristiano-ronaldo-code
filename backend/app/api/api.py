from fastapi import APIRouter, Depends, Request

from app.api.endpoints import attendance, groups, health
from app.core.config import GROUP, TEACHER_NAME
from app.core.security import Actor, actor, demo_request
from app.db.database import connect

api_router = APIRouter(prefix="/api")
api_router.include_router(health.router, tags=["Состояние"])
api_router.include_router(attendance.router, tags=["Посещаемость"])
api_router.include_router(groups.router, tags=["Группы"])


@api_router.get("/config")
def public_config(request: Request):
    cfg = request.app.state.settings
    demo_users = []
    if cfg.mode == "demo" and demo_request(request):
        demo_users.append({"id": "teacher", "name": TEACHER_NAME, "role": "teacher", "group": None})
        with connect(cfg) as db:
            students = db.execute(
                """SELECT s.* FROM students s JOIN groups g ON g.code=s.group_code
                   WHERE g.archived=0 ORDER BY s.group_code, s.name"""
            ).fetchall()
        demo_users.extend(
            {"id": str(row["id"]), "name": row["name"], "role": "leader" if row["is_leader"] else "student",
             "group": row["group_code"]} for row in students
        )
    return {"mode": cfg.mode, "group": GROUP, "teacher": TEACHER_NAME, "demo_users": demo_users}


@api_router.get("/me")
def me(user: Actor = Depends(actor)):
    data = {"role": user.role, "name": user.name, "group": user.group}
    if user.alt_role is not None:
        data["alt"] = {"role": user.alt_role, "name": user.alt_name, "group": user.alt_group}
    return data
