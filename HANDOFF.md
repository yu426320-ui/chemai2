# HANDOFF — ChemAI2 交接文档

> 生成时间:2026-12-12 · 分支 `main`(无任何 commit) · 工作区全部为未跟踪文件

## 0. 红线约束

- **所有新建文件必须放在 `D:\Desktop\chemAI2` 下**,不许写到用户目录、系统临时目录或其他盘。用户明确要求过,优先级高于技能默认行为。
- `docs/`、`DESIGN.md` 是设计输入,只读参考,不要"顺手优化"。
- 至今没有任何 git commit;`git status` 全部是 `??`。不要擅自提交,除非用户要求。

## 1. 环境(已实测)

| 工具 | 实际 | 说明 |
|---|---|---|
| Node / npm | v24.21.0 / 11.19.0 | 满足 ≥ 20.19 |
| Git | 2.55.0.windows.3 | — |
| Python(默认) | 3.14.7 @ `D:\python111\python.exe` | **不是 3.12**,不要直接用它建项目环境 |
| Python 3.12 | 3.12.15(uv 管理) | `C:\Users\www20\AppData\Roaming\uv\python\cpython-3.12.15-windows-x86_64-none\python.exe` |
| uv | 0.12.22 | 后端应使用 `uv venv --python 3.12 .venv` |

## 2. 仓库结构(当前)

```
D:\Desktop\chemAI2\
├── AGENTS.md / CLAUDE.md        # 行为准则
├── DESIGN.md                    # 设计参数(① 结构化数据块、② 组件模式、③ 约束、④ 缺口表)
├── .gitignore                   # 已配置:依赖/构建产物/数据库/密钥
├── docs/
│   ├── 设计/                    # 00 总览 ~ 05 页面与选型(本轮主要依据)
│   └── design/4.产品设计/       # 19–41 号详细设计(19~41)
├── frontend/                    # Vite + React + TS 应用(Vite 脚手架)
│   ├── src/main.tsx             # BrowserRouter 入口
│   ├── src/App.tsx              # 路由表
│   ├── src/pages/teacher/QuestionBank.tsx   # 题库页(本轮产出)
│   └── ...
└── openspec/                    # 空壳,尚未使用
```

关键设计文档:
- `docs/设计/05-页面与选型.md` §4.1:九页路由表(题库 = `/teacher/questions`)
- `docs/设计/05-页面与选型.md` §4.2/§4.4:题库页细节、状态标签颜色(灰/橙/绿)
- `docs/设计/02-题库与考试.md` §4.1:题目字段、三种答案写法
- `docs/design/4.产品设计/37-技术选型与工具链.md`:选型(Vite 8 / React 19 / antd 6)
- `docs/design/4.产品设计/38-前端页面设计规格.md`:页面组件清单

## 3. 前端现状

**栈**(与 37 号文档一致):
- Vite 8.4.0、React 19.3.1、TypeScript 7.0.2
- antd 6.7.2(默认主题,未套 DESIGN.md 的自定义色)
- react-router 8.5.3 —— **v8 起只用 `react-router` 包,不要再装 `react-router-dom`**

**路由**(`frontend/src/App.tsx`):

| 路径 | 内容 |
|---|---|
| `/` | 占位首页(antd Button/Typography 证明可用) |
| `/about` | 占位页 |
| `/teacher/questions` | 题库页(本轮产出) |
| `*` | antd Result 404 |

**题库页** `frontend/src/pages/teacher/QuestionBank.tsx`:
- 静态数据,三条,写死在组件内,无接口、无数据库:

| 题干 | 题型 | 难度 | 审核状态 |
|---|---|---|---|
| 下列物质中属于电解质的是 | 单选 | 2 | 已通过 |
| 配平:Fe + O2 → Fe3O4 | 填空 | 2 | 草稿 |
| 关于氧化还原反应,下列说法正确的是 | 多选 | 3 | 待复核 |

- 表格五列:题干 / 题型 / 难度 / 审核状态 / 操作;难度显示数字原值
- 状态 Tag:草稿 = 默认灰、待复核 = orange、已通过 = green(对齐 05 §4.4)
- 右上角"新建题目"→ antd Modal 表单:题干、题型、选项、标准答案、解析、难度
- **表单不保存**:点"提交"只关闭弹窗(保存属于后续"第 04 章")
- "编辑"按钮按五列要求存在,但**没有任何行为**(未接弹窗)
- 未做加载/空/出错态(静态数据,不在本轮范围)

**开发服务器**:当前**未运行**(上次核对时 `localhost:5173` 不可达)。重启命令:
```bash
cd /d/Desktop/chemAI2/frontend && npm run dev
```
地址 http://localhost:5173/teacher/questions

**验证记录**:`npm run build`(tsc -b + vite build)通过;构建有 chunk >500 kB 警告(antd 整包,正常)。

## 4. 本轮决策记录

| 决策 | 结果 | 依据/备注 |
|---|---|---|
| 目录 | `frontend/` 子目录 | 用户选择;根目录留给 docs 与未来后端 |
| 语言 | TypeScript | 用户选择 |
| "① 里的三条" | 用户后来直接贴出三条数据 | 仓库文档中不存在"①"该引用;已按用户贴的数据实现 |
| 表单提交 | 只关闭弹窗 | 用户明确"不做保存,保存是第 04 章" |
| 主题 | antd 默认主题 | 05 §4.7 要求默认主题;与 DESIGN.md 自定义参数存在张力,**接页面主题前需找用户确认** |

## 5. 已知缺口 / 下一步

1. 编辑题目:按 05 §4.2,建题与编辑应复用同一个抽屉,字段相同;当前编辑按钮无行为。
2. 保存题目:等"第 04 章"开始,预计涉及后端接口(FastAPI)与 SQLite。
3. 后端未建:`uv venv --python 3.12 .venv` 起步;05 §4.7 选型为 FastAPI + Pydantic + SQLAlchemy + Alembic。
4. 其余 8 个页面(组卷/知识点/班级报告/考试/复习/练习/报告/对话)按 05 §4.1 的路由做。
5. 页面四种状态(加载/空/正常/出错)在接真实数据时补。
6. `.gitignore` 已覆盖 node_modules、dist、`*.db`/`-wal`/`-shm`、`.env`、`secrets/`、`*.pem`、`*.key`。

## 6. 建议下一任 agent 使用的技能

- `browser-use:web-gui-tester` 或 `browser-use:control-browser`:对 `localhost:5173` 做真实点击/截图验收(本轮只做了 HTTP 200 与构建验证,没做视觉验证)
- `/review`:提交前检查 diff
- `/qa` 或 `/qa-only`:页面行为验收
- `openspec-*` 系列:若用户改用 OpenSpec 流程(`openspec/` 目前为空)
- `graphify`:**暂不适用**,仓库里没有 `graphify-out/graph.json`
- `/ship`:需要提交/部署时

## 7. 敏感信息

本文件与仓库中无 API Key、密码或个人信息;`.env` 尚未创建,若后续创建已被 `.gitignore` 忽略。
