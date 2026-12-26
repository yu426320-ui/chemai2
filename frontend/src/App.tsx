import { lazy, Suspense, useState, useSyncExternalStore } from 'react'
import { Link, NavLink, Navigate, Route, Routes, useLocation } from 'react-router'
import { Alert, Button, Card, Form, Input, Result, Skeleton, Typography } from 'antd'
import { getSession, login, subscribe } from './auth'
import QuestionBank from './pages/teacher/QuestionBank.tsx'
import Knowledge from './pages/teacher/Knowledge'
import Papers from './pages/teacher/Papers'
import Exams from './pages/student/Exams'
import './exams.css'

const Review = lazy(() => import('./pages/student/Review'))
const Practice = lazy(() => import('./pages/student/Practice'))
const Reports = lazy(() => import('./pages/Reports'))
const Chat = lazy(() => import('./pages/Chat'))

function About() {
  return (
    <div style={{ padding: 48 }}>
      <Typography.Title level={2}>About</Typography.Title>
      <Link to="/">返回首页</Link>
    </div>
  )
}

function Login() {
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)

  async function submit(values: { username: string; password: string }) {
    setPending(true)
    setError('')
    try {
      setError(await login(values))
    } catch {
      setError('登录失败，请检查网络后重试')
    } finally {
      setPending(false)
    }
  }

  return (
    <main style={{ minHeight: '100%', display: 'grid', placeItems: 'center', background: '#f5f5f5' }}>
      <Card style={{ width: 'min(380px, 92vw)' }}>
        <Typography.Title level={3} style={{ marginTop: 0 }}>登录 ChemAI</Typography.Title>
        <Form layout="vertical" onFinish={submit} disabled={pending}>
          <Form.Item name="username" label="账号" rules={[{ required: true, message: '请输入账号' }]}>
            <Input autoComplete="username" />
          </Form.Item>
          <Form.Item name="password" label="密码" rules={[{ required: true, message: '请输入密码' }]}>
            <Input.Password autoComplete="current-password" />
          </Form.Item>
          {error && <Alert type="error" title={error} style={{ marginBottom: 16 }} />}
          <Button block type="primary" htmlType="submit" loading={pending}>登录</Button>
        </Form>
      </Card>
    </main>
  )
}

const bank = '/teacher/questions'
const knowledge = '/teacher/knowledge'
const papers = '/teacher/exams'
const review = '/student/review'
const practice = '/student/practice'
const exams = '/student/exams'
const report = '/student/report'
const classReport = '/teacher/class'
const chat = '/student/chat'

function App() {
  const session = useSyncExternalStore(subscribe, getSession)
  const { pathname, search, state } = useLocation()
  if (pathname === '/login') {
    const target = ['/about', papers, knowledge, exams, review, practice, report, classReport, chat].includes(state?.from)
      ? state.from + (state.search ?? '') : bank
    return session ? <Navigate replace to={target} /> : <Login />
  }
  if (!session) return <Navigate replace to="/login" state={{ from: pathname, search }} />
  const student = session.user.role === 'student'
  const canChat = student || session.user.role === 'teacher'
  const forbidden = <Result status="403" title="无权访问" extra={<>{student ? <Link to={exams}>返回我的考试</Link> : <Link to={classReport}>返回班级报告</Link>} · <Link to={bank}>返回题库</Link></>} />

  return (
    <>
      <header className={pathname === review || pathname === practice ? 'site-nav review-nav' : 'site-nav'}>
        <Typography.Text strong>ChemAI</Typography.Text>
        <NavLink to={bank}>题库</NavLink>
        <NavLink to={student ? exams : papers}>{student ? '考试' : '组卷'}</NavLink>
        {!student && <NavLink to={knowledge}>知识点</NavLink>}
        {student && <NavLink to={review}>复习</NavLink>}
        {student && <NavLink to={practice}>练习</NavLink>}
        <NavLink to={student ? report : classReport}>{student ? '报告' : '班级报告'}</NavLink>
        {canChat && <NavLink to={chat}>对话</NavLink>}
        <Typography.Text style={{ marginLeft: 'auto' }}>{session.user.name}</Typography.Text>
      </header>
      <Routes>
        <Route path="/" element={<Navigate replace to={bank} />} />
        <Route path="/about" element={<About />} />
        <Route path={chat} element={canChat
          ? <Suspense fallback={<Skeleton active />}><Chat key={session.user.role + session.user.id} /></Suspense>
          : forbidden} />
        <Route path={bank} element={<QuestionBank readOnly={student} />} />
        <Route path={knowledge} element={student ? forbidden : <Knowledge />} />
        <Route path={papers} element={student ? forbidden : <Papers />} />
        <Route path={review} element={student
          ? <Suspense fallback={<Skeleton active />}><Review /></Suspense>
          : forbidden} />
        <Route path={practice} element={student
          ? <Suspense fallback={<Skeleton active />}><Practice /></Suspense>
          : forbidden} />
        <Route path={exams} element={student ? <Exams /> : forbidden} />
        <Route path={report} element={student || new URLSearchParams(search).has('student_id')
          ? <Suspense fallback={<Skeleton active />}><Reports key={session.user.id} teacher={!student} /></Suspense>
          : forbidden} />
        <Route path={classReport} element={student ?
          <Result status="403" title="无权访问" extra={<Link to={exams}>返回我的考试</Link>} /> :
          <Suspense fallback={<Skeleton active />}><Reports key={session.user.id} classroom teacher /></Suspense>} />
        <Route
          path="*"
          element={<Result status="404" title="404" subTitle="页面不存在" />}
        />
      </Routes>
    </>
  )
}

export default App
