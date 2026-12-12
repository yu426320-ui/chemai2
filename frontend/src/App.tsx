import { Link, Route, Routes } from 'react-router'
import { Button, Result, Typography } from 'antd'
import QuestionBank from './pages/teacher/QuestionBank.tsx'

function Home() {
  return (
    <div style={{ padding: 48 }}>
      <Typography.Title level={2}>ChemAI</Typography.Title>
      <Typography.Paragraph>
        Vite + React + antd + react-router 已就绪。
      </Typography.Paragraph>
      <Button type="primary">antd Button</Button>
      <div style={{ marginTop: 16 }}>
        <Link to="/about">去 About →</Link>
      </div>
    </div>
  )
}

function About() {
  return (
    <div style={{ padding: 48 }}>
      <Typography.Title level={2}>About</Typography.Title>
      <Link to="/">返回首页</Link>
    </div>
  )
}

function App() {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/about" element={<About />} />
      <Route path="/teacher/questions" element={<QuestionBank />} />
      <Route
        path="*"
        element={<Result status="404" title="404" subTitle="页面不存在" />}
      />
    </Routes>
  )
}

export default App
