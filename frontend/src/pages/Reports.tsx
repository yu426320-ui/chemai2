import { useEffect, useState, type ReactNode } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router'
import ExamResult from './student/ExamResult'
import { Button, Empty, Modal, Pagination, Result, Skeleton, Tag } from 'antd'
import {
  Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { apiFetch } from '../auth'
import './reports.css'

type Named = { id: number; name: string }
type Point = { knowledge_point_id: number; name: string; error_rate: number; answer_count: number; wrong_count: number }
type StudentReport = {
  name: string
  has_records: boolean
  has_data: boolean
  average_score: number | null
  mastery: number
  weak_points: Point[]
  recent_scores: { score: number; graded_at: string }[]
  due_review_count: number
}
const statuses = {
  pending: { label: '待作答', color: 'default', missing: '未作答' },
  in_progress: { label: '作答中', color: 'blue', missing: '作答中' },
  submitted: { label: '已交卷', color: 'orange', missing: '待判分' },
  graded: { label: '已判分', color: 'green', missing: '—' },
}
type Status = keyof typeof statuses
type ClassReport = {
  average_score: number | null
  student_total: number
  exams: Named[]
  exam_count: number
  paper_id: number | null
  counts: { total: number; submitted: number; in_progress: number; pending: number }
  submissions: (Named & { status: Status; attempt_id: number | null; score: number | null })[]
  questions: { question_id: number; correct_rate: number | null }[]
  points: Point[]
  students: (Named & { status: Status | null; score: number | null; wrong_count: number | null })[]
}

function Load<T>({ path, children }: { path: string; children: (data: T) => ReactNode }) {
  const [data, setData] = useState<T>()
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    async function read() {
      try {
        const response = await apiFetch(path, { signal })
        const result = await response.json()
        if (!signal.aborted) {
          if (response.ok) setData(result.data)
          else setError(response.status === 403 ? '无权访问' : '加载失败')
        }
      } catch {
        if (!signal.aborted) setError('加载失败')
      }
    }
    void read()
    return () => controller.abort()
  }, [path, retry])
  if (error) return <Result title={error} extra={error !== '无权访问' &&
    <Button onClick={() => { setError(''); setRetry(retry + 1) }}>重新加载</Button>} />
  return data === undefined ? <Skeleton active /> : children(data)
}

function Metrics({ items }: { items: [string, string | number][] }) {
  return <dl className="metrics">{items.map(([title, value]) =>
    <div key={title}><dt>{title}</dt><dd>{value}</dd></div>)}</dl>
}

type Datum = { label: string; value: number }
function Chart({ title, rows, trend = false }: { title: string; rows: Datum[]; trend?: boolean }) {
  const Plot = trend ? LineChart : BarChart
  return <section className="sheet">
    <h2>{title}</h2>
    <ResponsiveContainer width="100%" height={220}>
      <Plot data={rows} margin={{ top: 18, right: 22, left: 0 }}>
        <CartesianGrid vertical={false} stroke="#e7edf4" />
        <XAxis dataKey="label" tickLine={false} minTickGap={12} fontSize={12} />
        <YAxis domain={[0, 100]} width={46} unit={trend ? '' : '%'} fontSize={12} axisLine={false} tickLine={false} />
        <Tooltip formatter={value => Number(value).toFixed(1)} />
        {trend ? <Line dataKey="value" name="分数" stroke="#1668dc" strokeWidth={3} dot={{ r: 5 }} isAnimationActive={false} />
          : <Bar dataKey="value" name={title} unit="%" fill="#147c83" radius={[4, 4, 0, 0]} maxBarSize={52} isAnimationActive={false} />}
      </Plot>
    </ResponsiveContainer>
    <div className="values">{rows.map(({ label, value }, i) =>
      <span key={i}>{label} <b>{value.toFixed(1)}{trend ? ' 分' : '%'}</b></span>)}</div>
  </section>
}

function ClassReturn({ children }: { children: ReactNode }) {
  const { state } = useLocation()
  return <Link to="/teacher/class" state={state}>{children}</Link>
}

function Personal({ data, teacher }: { data: StudentReport; teacher: boolean }) {
  const practice = <Link className="report-action" to="/student/practice">先做几道题</Link>
  if (!data.has_records) return <Empty description="还没有学习记录">
    {teacher ? <ClassReturn>查看其他学生</ClassReturn> : practice}
  </Empty>
  // Recharts 用横轴标签定位提示框，同日的多条成绩也要能分别选中。
  const dates = data.recent_scores.map(s => new Date(s.graded_at).toLocaleDateString('zh-CN'))
  const trend = dates.map((date, i) => ({
    label: dates.indexOf(date) === dates.lastIndexOf(date) ? date : `${date} (${i - dates.indexOf(date) + 1})`,
    value: data.recent_scores[i].score,
  }))
  return <>
    <section className="sheet">
      <h2>薄弱知识点 · 前三</h2>
      <div className="weak-points">
        {data.weak_points.map(p => <div key={p.knowledge_point_id}>
          <strong style={{ backgroundColor: 'color-mix(in srgb, #b43c28 ' + (6 + p.error_rate * 32) + '%, white)' }}>
            {p.name}
          </strong>
          <span>错 {p.wrong_count}/{p.answer_count} · 错误率 {(p.error_rate * 100).toFixed(1)}%</span>
        </div>)}
      </div>
      {!data.weak_points.length && <p>暂无符合条件的弱项 {!teacher && practice}</p>}
    </section>
    <Metrics items={[
      ['掌握度', data.has_data ? data.mastery.toFixed(1) + '%' : '样本不足'],
      ['历次平均分', data.average_score?.toFixed(1) ?? '—'],
      ['待复习', data.due_review_count],
    ]} />
    {trend.length ? <Chart title="最近五次考试" trend rows={trend} />
      : <section className="sheet">还没有已判分的考试 {!teacher && <Link to="/student/exams">查看考试</Link>}</section>}
    {!teacher && <Link className="report-action" to="/student/review">去复习</Link>}
  </>
}

function Picker({ title, options, value, change }: {
  title: string; options: Named[]; value: number; change: (id: number) => void
}) {
  return <label>{title} <select value={value} onChange={e => change(Number(e.target.value))}>
    {options.map(item => <option key={item.id} value={item.id}>{item.name || title + item.id}</option>)}
  </select></label>
}

type Selection = { classId: number; paper?: number; studentPage: number; submissionPage: number }

function Classroom({ classes }: { classes: Named[] }) {
  const { state, hash } = useLocation()
  const navigate = useNavigate()
  const [expanded, setExpanded] = useState(hash === '#by-exam')
  const [detail, setDetail] = useState<{ id: number; name: string }>()
  if (!classes.length) return <Empty description="还没有任教班级，请联系管理员分配班级">
    <Link className="report-action" to="/teacher/questions">返回题库</Link>
  </Empty>
  // 历史记录只保存选择，返回时仍按最新任教范围重新加载报告。
  const selection: Selection = classes.some(c => c.id === state?.classId)
    ? state : { classId: classes[0].id, studentPage: 1, submissionPage: 1 }
  const { classId, paper, studentPage, submissionPage } = selection
  function select(change: Partial<Selection>) {
    void navigate({ hash }, { replace: true, state: { ...selection, ...change } })
  }
  const path = '/api/reports/class?class_id=' + classId + (paper ? '&paper_id=' + paper : '')
    + (studentPage > 1 ? '&student_page=' + studentPage : '')
    + (submissionPage > 1 ? '&submission_page=' + submissionPage : '')
  return <>
    {detail && <Modal open title={detail.name + '的答卷'} footer={null} onCancel={() => setDetail(undefined)}>
      <ExamResult id={detail.id} teacher back={() => setDetail(undefined)} />
    </Modal>}
    <Picker title="班级" options={classes} value={classId} change={id => {
      select({ classId: id, paper: undefined, studentPage: 1, submissionPage: 1 })
      setExpanded(false)
    }} />
    <Load<ClassReport> key={path} path={path}>{data => {
      const c = data.counts
      return data.paper_id === null ? <Empty description="还没有考试记录"><Link className="report-action" to="/teacher/exams">去组卷</Link></Empty> : <>
        <nav className="report-sections">
          <Link to="#by-exam" state={selection} onClick={() => document.getElementById('by-exam')?.scrollIntoView()}>按考试</Link>
          <Link to="#by-point" state={selection} onClick={() => document.getElementById('by-point')?.scrollIntoView()}>按知识点</Link>
        </nav>
        <div className="bar" id="by-exam">
          <Picker title="考试" options={data.exams} value={data.paper_id} change={id => select({ paper: id, submissionPage: 1 })} />
          <span>本班共 {data.exam_count} 次考试</span>
        </div>
        <Metrics items={[['已交卷', c.submitted + '/' + c.total], ['作答中', c.in_progress], ['还没开始', c.pending]]} />
        <div>本次平均分 <strong>{data.average_score?.toFixed(1) ?? '暂无判分'}</strong></div>
        <details className="sheet" open={expanded} onToggle={event => setExpanded(event.currentTarget.open)}><summary>查看提交名单</summary>
          {data.submissions.map(s => <div className="bar row" key={s.id}>{s.name}
            {s.attempt_id != null && <Button onClick={() => setDetail({ id: s.attempt_id!, name: s.name })}>
              {s.score?.toFixed(1)} 分 · 查看答卷
            </Button>}
            <Tag color={statuses[s.status].color}>{statuses[s.status].label}</Tag>
          </div>)}
          <Pagination hideOnSinglePage showSizeChanger={false} pageSize={20} total={c.total}
            current={submissionPage} onChange={page => select({ submissionPage: page })} />
        </details>
        {data.questions.some(q => q.correct_rate !== null)
          ? <Chart title="逐题正确率" rows={data.questions.map((q, i) => ({
            label: '第' + (i + 1) + '题', value: Number(q.correct_rate) * 100,
          }))} /> : <section className="sheet">暂无判分结果</section>}
        <h2 id="by-point" tabIndex={-1}>全班历次考试</h2>
        <div className="columns">
          {data.points.length ? <Chart title="知识点错误率" rows={data.points.map(p => ({
            label: p.name, value: p.error_rate * 100,
          }))} /> : <section className="sheet">暂无知识点数据</section>}
          <section className="sheet"><h2>学生最近一次已判成绩</h2>
            <table><thead><tr><th>姓名</th><th>分数</th><th>错题数</th></tr></thead>
              <tbody>{data.students.map(s => <tr key={s.id}>
                <td><Link to={'/student/report?student_id=' + s.id} state={selection}>{s.name}</Link></td>
                <td>{s.score?.toFixed(1) ?? (s.status ? statuses[s.status].missing : '未作答')}</td>
                <td>{s.wrong_count ?? '—'}</td>
              </tr>)}</tbody>
            </table>
            <Pagination hideOnSinglePage showSizeChanger={false} pageSize={20} total={data.student_total}
              current={studentPage} onChange={page => select({ studentPage: page })} />
          </section>
        </div>
      </>
    }}</Load>
  </>
}

export default function Reports({ classroom, teacher }: { classroom?: boolean; teacher: boolean }) {
  const [params] = useSearchParams()
  const id = params.get('student_id')
  const path = '/api/reports/student' + (id === null ? '' : '?student_id=' + encodeURIComponent(id))
  return <main className="exam reports"><div className="stack">
    {classroom ? <>
      <h1>班级报告</h1>
      <Load<Named[]> path="/api/classes">{classes => <Classroom classes={classes} />}</Load>
    </> : <>
      {teacher && <ClassReturn>返回班级报告</ClassReturn>}
      <Load<StudentReport> path={path} key={path}>{data => <>
        <h1>{data.name}的学情报告</h1>
        <Personal data={data} teacher={teacher} />
      </>}</Load>
    </>}
  </div></main>
}
