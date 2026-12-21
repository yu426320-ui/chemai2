from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, literal, select
from sqlalchemy.dialects.sqlite import insert

from . import database
from .auth import get_current_user, require_role
from .database import knowledge_points as points, question_knowledge_points as links
from .schemas import success


def teacher(user=Depends(get_current_user)):
    require_role(user, "teacher")


router = APIRouter(prefix="/api/knowledge-points", dependencies=[Depends(teacher)])


class NewPoint(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(pattern=r"\S")
    aliases: list[str] = Field(default_factory=list)
    parent_id: int | None = None


class Merge(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    target_id: int


def clean_aliases(name, values):
    return list(dict.fromkeys(v.strip() for v in values if v.strip() and v.strip() != name))


def tree(conn):
    rows = conn.execute(
        select(points, func.count(links.c.question_id).label("question_count"))
        .outerjoin(links, links.c.knowledge_point_id == points.c.id)
        .group_by(points.c.id).order_by(points.c.id)
    )
    nodes = {row.id: dict(row._mapping, children=[]) for row in rows}
    for node in nodes.values():
        if node["parent_id"] is not None:
            nodes[node["parent_id"]]["children"].append(node)
    return nodes


@router.get("")
def list_points():
    with database.engine.connect() as conn:
        return success([n for n in tree(conn).values() if n["parent_id"] is None])


@router.post("", status_code=201)
def create_point(body: NewPoint):
    name = body.name.strip()
    with database.engine.begin() as conn:
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        nodes = tree(conn)
        if body.parent_id is not None:
            if body.parent_id not in nodes:
                raise HTTPException(404, "上级知识点不存在")
            if nodes[body.parent_id]["parent_id"] is not None:
                raise HTTPException(409, "知识点最多两层")
        if any(n["name"] == name for n in nodes.values()):
            raise HTTPException(409, "知识点名称已存在")
        row = conn.execute(points.insert().values(
            name=name, aliases=clean_aliases(name, body.aliases), parent_id=body.parent_id,
        ).returning(points)).mappings().one()
        return success(dict(row, question_count=0, children=[]))


@router.post("/{source_id}/merge")
def merge_point(source_id: int, body: Merge):
    target_id = body.target_id
    with database.engine.begin() as conn:
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        nodes = tree(conn)
        if source_id not in nodes or target_id not in nodes:
            raise HTTPException(404, "知识点不存在，请刷新")
        source, target = nodes[source_id], nodes[target_id]
        if source_id == target_id:
            raise HTTPException(409, "不能合并到自己")
        if target["parent_id"] == source_id:
            raise HTTPException(400, "不能合并到自己的下级")
        if source["children"] and target["parent_id"] is not None:
            raise HTTPException(409, "合并后知识点将超过两层")

        aliases = clean_aliases(target["name"], [*target["aliases"], source["name"], *source["aliases"]])
        conn.execute(points.update().where(points.c.id == target_id).values(aliases=aliases))
        source_links = links.c.knowledge_point_id == source_id
        transfer = insert(links).from_select(
            ["question_id", "knowledge_point_id", "weight"],
            select(links.c.question_id, literal(target_id), links.c.weight).where(source_links),
        )
        conn.execute(transfer.on_conflict_do_update(
            index_elements=[links.c.question_id, links.c.knowledge_point_id],
            set_={"weight": func.max(links.c.weight, transfer.excluded.weight)},
        ))
        conn.execute(links.delete().where(source_links))
        conn.execute(points.update().where(points.c.parent_id == source_id).values(parent_id=target_id))
        conn.execute(points.delete().where(points.c.id == source_id))
        return success(tree(conn)[target_id])
