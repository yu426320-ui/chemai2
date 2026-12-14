import { useState, useSyncExternalStore } from 'react'
import { Link, Navigate, Route, Routes, useLocation } from 'react-router'
import { Alert, Button, Card, Form, Input, Result, Typography } from 'antd'
import { getSession, login, subscribe } from './auth'
import QuestionBank from './pages/teacher/QuestionBank.tsx'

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

function App() {
  const session = useSyncExternalStore(subscribe, getSession)
  const { pathname, state } = useLocation()
  if (pathname === '/login') {
    const target = state?.from === '/about' ? '/about' : bank
    return session ? <Navigate replace to={target} /> : <Login />
  }
  if (!session) return <Navigate replace to="/login" state={{ from: pathname }} />

  return (
    <>
      <header style={{ padding: '16px 24px', borderBottom: '1px solid #eee' }}>
        <Typography.Text strong>ChemAI</Typography.Text>
        <Typography.Text style={{ float: 'right' }}>{session.user.name}</Typography.Text>
      </header>
      <Routes>
        <Route path="/" element={<Navigate replace to={bank} />} />
        <Route path="/about" element={<About />} />
        <Route path={bank} element={<QuestionBank readOnly={session.user.role === 'student'} />} />
        <Route
          path="*"
          element={<Result status="404" title="404" subTitle="页面不存在" />}
        />
      </Routes>
    </>
  )
}

export default App
