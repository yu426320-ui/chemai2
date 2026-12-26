import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { Alert, Button, Empty, Pagination, Input, Modal, Select, Space, Spin, Tag } from 'antd'
import { labels, letter, request, useList, type Question } from '../../exams'

interface Paper {
  id: number
  name: string
  status: 'draft' | 'published'
  question_count: number
}
type Detail = Omit<Paper, 'question_count'> & { questions: Question[] }
type Summary = Pick<Paper, 'id' | 'name' | 'status'>

function Pool({ selected, busy, add }: {
  selected: Question[]
  busy: boolean
  add: (id: number) => void
}) {
  const [keyword, setKeyword] = useState('')
  const [difficulty, setDifficulty] = useState<number>()
  const pool = useList<Question & { difficulty: number }>('/questions?review_status=approved')
  const visible = pool.items.filter(q => (!difficulty || q.difficulty === difficulty) && q.content.includes(keyword.trim()))
  const used = new Set(selected.map(q => q.id))

  return (
    <section className="sheet stack">
      <h2>题目池 <span className="muted">仅已通过</span></h2>
      <div className="bar">
        <Input className="copy" placeholder="搜索题干" allowClear value={keyword} onChange={e => setKeyword(e.target.value)} />
        <Select aria-label="难度" placeholder="全部难度" style={{ width: 118 }} allowClear
          value={difficulty} onChange={setDifficulty}
          options={[1, 2, 3].map(n => ({ value: n, label: '难度 ' + n }))} />
      </div>
      {pool.error ? <Alert type="error" title="题目池加载失败" action={<Button onClick={pool.reload}>重试</Button>} /> : pool.loading ? <Spin /> :
        <div>
          {!visible.length && <Empty description="没有符合条件的题目">
            {keyword || difficulty ? <Button onClick={() => { setKeyword(''); setDifficulty(undefined) }}>清除筛选</Button>
              : <Link to="/teacher/questions">去题库审核</Link>}
          </Empty>}
          {visible.map(q => (
            <div className="row bar" key={q.id}>
              <div className="copy">
                <div className="muted">{labels[q.type]} · 难度 {q.difficulty}</div>
                {q.content}
              </div>
              <Button disabled={busy || used.has(q.id)} onClick={() => add(q.id)}>
                {used.has(q.id) ? '已加入' : '加入试卷'}
              </Button>
            </div>
          ))}
        </div>}
    </section>
  )
}

function PublishDialog({ paper, close, published }: {
  paper: Summary
  close: () => void
  published: (added: number) => void
}) {
  const classes = useList<{ id: number; name: string }>('/classes')
  const [id, setId] = useState<number>()
  const [count, setCount] = useState<number>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!id) return
    const controller = new AbortController()
    const { signal } = controller
    request<{ count: number }>(`/classes/${id}/student-count`, undefined, 'GET', signal)
      .then(r => { if (!signal.aborted) setCount(r.count) })
      .catch(e => { if (!signal.aborted) setError(e.message) })
    return () => controller.abort()
  }, [id])

  async function publish() {
    if (busy || !count) return
    setBusy(true)
    try {
      const result = await request<{ added: number }>(`/papers/${paper.id}/publish`, { class_id: id })
      published(result.added)
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  return (
    <Modal open title={`发布「${paper.name}」`} onCancel={() => !busy && close()} onOk={publish}
      okText="确认发布" cancelText="取消" confirmLoading={busy} okButtonProps={{ disabled: !count }}>
      <p>{paper.status === 'draft' ? '发布后试卷内容将锁定。' : '只补发给尚未收到试卷的学生，保留已有作答。'}</p>
      <Select style={{ width: '100%' }} placeholder="选择班级" loading={classes.loading} disabled={busy}
        options={classes.items.map(c => ({ value: c.id, label: c.name }))}
        onChange={value => { setCount(undefined); setError(''); setId(value) }} />
      {count !== undefined && <p>{count ? `班级共 ${count} 人` : '该班还没有学生'}</p>}
      {(error || classes.error) && <Alert type="error" title={error || classes.error} />}
    </Modal>
  )
}

export default function Papers() {
  const list = useList<Paper>('/papers', true)
  const [results, setResults] = useState<{paper: Paper; classes: {id: number; name: string}[]}>()
  const [paper, setPaper] = useState<Detail>()
  const [creating, setCreating] = useState(false)
  const [name, setName] = useState('')
  const [preview, setPreview] = useState(false)
  const [target, setTarget] = useState<Summary>()
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const editable = paper?.status === 'draft' && !preview

  async function run(action: () => Promise<void>) {
    if (busy) return
    setBusy(true)
    setNotice('')
    setError('')
    try {
      await action()
    } catch (e) {
      setError((e as Error).message)
      if (paper) {
        try {
          setPaper(await request<Detail>('/papers/' + paper.id))
        } catch {
          setPaper(undefined)
          list.reload()
        }
      }
    } finally {
      setBusy(false)
    }
  }

  function create() {
    if (!name.trim()) return
    run(async () => {
      const draft = await request<Summary>('/papers', { name: name.trim() })
      setPaper({ ...draft, questions: [] })
      setCreating(false)
      setName('')
    })
  }

  function change(id: number, remove = false) {
    if (!paper) return
    run(async () => {
      const path = `/papers/${paper.id}/questions`
      const result = remove
        ? await request<Detail>(path + '/' + id, undefined, 'DELETE')
        : await request<Detail>(path, { question_id: id })
      setPaper({ ...paper, questions: result.questions })
    })
  }

  function back() {
    setPaper(undefined)
    setPreview(false)
    setError('')
    list.reload()
  }

  return (
    <main className="exam">
      <div className="stack">
        <div className="bar">
          <h1 className="copy">{paper?.name ?? '我的试卷'}</h1>
          {paper ? <Space wrap>
            <Button disabled={busy} onClick={back}>返回列表</Button>
            {paper.status === 'draft' ? <>
              <Button disabled={busy} onClick={() => setPreview(!preview)}>{preview ? '继续编辑' : '学生视角预览'}</Button>
              <Button type="primary" disabled={busy || !paper.questions.length} onClick={() => setTarget(paper)}>发布试卷</Button>
            </> : <Tag color="blue">已发布 · 只读</Tag>}
          </Space> : <Button type="primary" disabled={busy} onClick={() => { setError(''); setCreating(true) }}>新建试卷</Button>}
        </div>
        {notice && <Alert type="success" title={notice} showIcon />}
        {error && !creating && <Alert type="error" title={error} showIcon />}
        {paper ? <div className={editable ? 'columns' : 'reading stack'} style={{ width: '100%' }}>
          {editable && <Pool selected={paper.questions} busy={busy} add={change} />}
          <section className="sheet stack" aria-label="卷内题目">
            <h2>{editable ? '已选题目' : '试卷内容'} · {paper.questions.length} 题</h2>
            <div>
              {!paper.questions.length && <Empty description="请先从题目池加入题目" />}
              {paper.questions.map((q, i) => (
                <div className="row bar" key={q.id}>
                  <div className="copy">
                    <div className="muted">第 {i + 1} 题 · {labels[q.type]}</div>
                    {q.content}
                    {!editable && q.options.map((opt, j) => <div key={j}>{letter(j)}. {opt}</div>)}
                  </div>
                  {editable && <Button disabled={busy} onClick={() => change(q.id, true)}>移出试卷</Button>}
                </div>
              ))}
            </div>
          </section>
        </div> : list.error ? <Alert type="error" title="试卷加载失败" action={<Button onClick={list.reload}>重试</Button>} /> : list.loading ? <Spin /> :
          <section className="sheet">
            {!list.items.length && <Empty description="还没有试卷" />}
            {list.items.map(p => (
              <div className="row bar" key={p.id}>
                <strong className="copy">{p.name}</strong>
                <span className="muted">{p.question_count} 道题</span>
                {p.status === 'draft' ? <Tag>草稿</Tag> : <Tag color="blue">已发布</Tag>}
                <Button disabled={busy} onClick={() => run(async () => setPaper(await request<Detail>('/papers/' + p.id)))}>
                  {p.status === 'draft' ? '编辑试卷' : '查看试卷'}
                </Button>
                {p.status === 'published' && <Button disabled={busy} onClick={() => run(async () => {
                  const classes = await request<{id: number; name: string}[]>('/papers/' + p.id + '/classes')
                  setResults({ paper: p, classes })
                })}>看结果</Button>}
                {p.status === 'published' && <Button disabled={busy} onClick={() => setTarget(p)}>再发布</Button>}
              </div>
            ))}
            <Pagination {...list.pagination} />
          </section>}
      </div>
      {results && <Modal open title={'查看「' + results.paper.name + '」的成绩'} footer={null} onCancel={() => setResults(undefined)}>
        {!results.classes.length && <Empty description="当前没有可查看的班级" />}
        <Space orientation="vertical">{results.classes.map(c =>
          <Link key={c.id} to="/teacher/class#by-exam" state={{ classId: c.id, paper: results.paper.id, studentPage: 1, submissionPage: 1 }}>
            {c.name}
          </Link>)}</Space>
      </Modal>}
      <Modal open={creating} title="新建试卷" okText="创建试卷" cancelText="取消"
        confirmLoading={busy} okButtonProps={{ disabled: !name.trim() }}
        onOk={create} onCancel={() => !busy && setCreating(false)}>
        <p>创建后不可修改卷名。</p>
        <Input placeholder="试卷名称" value={name} onChange={e => setName(e.target.value)} onPressEnter={create} />
        {error && <Alert type="error" title={error} />}
      </Modal>
      {target && <PublishDialog paper={target} close={() => setTarget(undefined)}
        published={added => { setTarget(undefined); back(); setNotice(`发布成功，新增 ${added} 人`) }} />}
    </main>
  )
}
