import pytest

from test_questions import SINGLE, check_error, data, teacher_client

pytestmark = pytest.mark.anyio

# Found by /qa on 2026-12-19
# Report: .gstack/qa-reports/run-20261219T185320Z/qa-report-localhost-2026-12-19.md


# Regression: ISSUE-001 — 旧确认不能删除替换的新题
async def test_stale_delete(teacher_client):
    url = "/api/questions"
    old = data(await teacher_client.post(url, json=SINGLE), 201)
    path = f"{url}/{old['id']}"
    assert data(await teacher_client.get(path + "/usage")) == {"paper_count": 0}
    data(await teacher_client.delete(path))
    new = data(await teacher_client.post(url, json=SINGLE | {"content": "替换新题"}), 201)
    check_error(await teacher_client.delete(path), 404)
    assert data(await teacher_client.get(url)) == [new]
