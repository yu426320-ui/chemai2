import { useState } from 'react'
import { Alert, Button, Descriptions, Empty, Form, Input, Modal, Select, Spin, Tag, Tree } from 'antd'
import { apiFetch } from '../../auth'
import { pointLabel, pointsPath, usePoints, type Point } from '../../knowledge'

function option(point: Point) {
  return { value: point.id, label: pointLabel(point) }
}

export default function Knowledge() {
  const { roots, status, reload } = usePoints()
  const [selected, setSelected] = useState<number>()
  const [dialog, setDialog] = useState<'create' | 'merge'>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const points = roots.flatMap(root => [root, ...root.children])
  const current = points.find(p => p.id === selected) ?? roots[0]
  const parent = roots.find(p => p.id === current?.parent_id)
  const merging = dialog === 'merge'

  function open(mode: 'create' | 'merge') {
    setNotice('')
    setError('')
    setDialog(mode)
  }

  async function submit(values: { name?: string, aliases?: string, parent_id?: number, target_id?: number }) {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      const path = merging ? pointsPath + '/' + current.id + '/merge' : pointsPath
      const response = await apiFetch(path, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(merging ? { target_id: values.target_id } : {
          name: values.name, parent_id: values.parent_id, aliases: values.aliases?.split('\n') ?? [],
        }),
      })
      const result = await response.json()
      if (!response.ok || !result.success) {
        if (response.status === 404) {
          setDialog(undefined)
          reload()
        }
        setError(result.error || '操作失败')
        return
      }
      setSelected(result.data.id)
      setNotice(merging ? '已合并到 ' + pointLabel(result.data) : '已创建 ' + pointLabel(result.data))
      setDialog(undefined)
      reload()
    } catch {
      setError('请求失败，请检查网络后刷新确认')
    } finally {
      setBusy(false)
    }
  }

  return <main className="exam">
    <div className="stack">
      <div className="bar">
        <h1>知识点</h1>
        <Button type="primary" disabled={status !== 'ready'} onClick={() => open('create')}>新建知识点</Button>
      </div>
      {notice && <Alert type="success" showIcon title={notice} />}
      {!dialog && error && <Alert type="error" title={error} />}
      {status === 'loading' ? <Spin /> : status === 'error' ?
        <Alert type="error" title="知识点加载失败" action={<Button onClick={reload}>重试</Button>} /> :
        !current ? <Empty className="sheet" description="还没有知识点，请先新建一个知识点" /> :
        <div className="columns">
          <section className="sheet stack">
            <h2>知识点树</h2>
            <Tree blockNode defaultExpandAll selectedKeys={[current.id]}
              onSelect={(_, info) => setSelected(Number(info.node.key))}
              treeData={roots.map(root => ({
                key: root.id, title: pointLabel(root),
                children: root.children.map(child => ({ key: child.id, title: pointLabel(child) })),
              }))} />
          </section>
          <section className="sheet stack">
            <div className="bar">
              <h2>{pointLabel(current)}</h2>
              <Button disabled={points.length < 2} onClick={() => open('merge')}>合并到其他知识点</Button>
            </div>
            <Descriptions column={1} items={[
              { key: 'questions', label: '关联题目数', children: current.question_count },
              { key: 'parent', label: '上级', children: parent ? pointLabel(parent) : '无（根节点）' },
              { key: 'aliases', label: '别名', children: current.aliases.length ?
                current.aliases.map(name => <Tag key={name}>{name}</Tag>) : '无' },
              { key: 'children', label: '下级', children: current.children.map(pointLabel).join('、') || '无' },
            ]} />
          </section>
        </div>}
    </div>
    {dialog && <Modal open title={merging ? '合并知识点' : '新建知识点'}
      okText={merging ? '确认合并' : '确认创建'} cancelText="取消" confirmLoading={busy}
      okButtonProps={{ form: 'point-editor', htmlType: 'submit', danger: merging }}
      onCancel={() => !busy && setDialog(undefined)}>
      <Form id="point-editor" layout="vertical" onFinish={submit} disabled={busy}>
        {merging ? <>
          <p>将「{pointLabel(current)}」的别名、题目关联和下级移到目标，原节点将消失。此操作影响所有老师及历史统计，无法撤销。</p>
          <Form.Item name="target_id" label="合并到" rules={[{ required: true, message: '请选择目标知识点' }]}>
            <Select placeholder="选择保留的知识点" options={points.map(p => ({
              ...option(p), disabled: p.id === current.id || p.parent_id === current.id ||
                (current.children.length > 0 && p.parent_id !== null),
            }))} />
          </Form.Item>
        </> : <>
          <Form.Item name="name" label="名称" rules={[{ required: true, whitespace: true, message: '请输入名称' }]}>
            <Input placeholder="例如：氧化还原" />
          </Form.Item>
          <Form.Item name="parent_id" label="上级">
            <Select allowClear placeholder="留空创建根节点" options={roots.map(option)} />
          </Form.Item>
          <Form.Item name="aliases" label="别名"><Input.TextArea placeholder="每行一个，可不填" /></Form.Item>
        </>}
        {error && <Alert type="error" title={error} />}
      </Form>
    </Modal>}
  </main>
}
