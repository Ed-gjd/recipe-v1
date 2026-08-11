import React, { useState, useEffect } from 'react'

const api = async (path, method = 'GET', body) => {
  const res = await fetch(path, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined,
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export default function App() {
  const [recipes, setRecipes] = useState([])
  const [categories, setCategories] = useState([])
  const [q, setQ] = useState('')
  const [cat, setCat] = useState('')
  const [detail, setDetail] = useState(null)
  const [toast, setToast] = useState('')
  const notify = (m) => { setToast(m); setTimeout(() => setToast(''), 2500) }

  const load = async () => {
    try {
      if (q) {
        const d = await api(`/api/search?q=${encodeURIComponent(q)}${cat ? `&category=${cat}` : ''}`)
        setRecipes(d.recipes)
      } else {
        const d = await api(`/api/recipes${cat ? `?category=${cat}` : ''}`)
        setRecipes(d.recipes)
        setCategories(d.categories)
      }
    } catch (e) { notify(e.message) }
  }
  useEffect(() => { load() }, [q, cat])

  return (
    <div className="min-h-screen bg-slate-100">
      {toast && (
        <div className="fixed top-4 right-4 z-50 bg-slate-900 text-white px-4 py-3 rounded-lg shadow-lg text-sm">{toast}</div>
      )}
      <header className="bg-white border-b border-slate-200 sticky top-0 z-40">
        <div className="max-w-5xl mx-auto px-4 py-4">
          <div className="flex items-center justify-between mb-3">
            <h1 className="text-xl font-bold text-slate-800">菜谱大全</h1>
            <button onClick={() => setDetail({ new: true })} className="btn-primary">+ 新菜谱</button>
          </div>
          <div className="flex gap-2">
            <input value={q} onChange={e => setQ(e.target.value)}
              placeholder="搜索菜名或食材…（FTS5 全文搜索）" className="inp flex-1" />
            <select value={cat} onChange={e => setCat(e.target.value)} className="inp">
              <option value="">全部分类</option>
              {categories.map(c => <option key={c} value={c}>{c}</option>)}
            </select>
          </div>
        </div>
      </header>

      <main className="max-w-5xl mx-auto px-4 py-6">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {recipes.map(r => (
            <button key={r.id} onClick={() => setDetail(r)}
              className="bg-white rounded-xl shadow-sm overflow-hidden border border-slate-100 text-left hover:shadow-md transition-all">
              {r.cover
                ? <img src={r.cover} className="w-full h-36 object-cover" alt={r.title} />
                : <div className="w-full h-36 bg-gradient-to-br from-indigo-100 to-purple-100 flex items-center justify-center text-4xl">🍳</div>}
              <div className="p-3">
                <p className="font-semibold text-slate-700">{r.title}</p>
                <p className="text-xs text-slate-400 mt-1 truncate">{r.desc_text}</p>
                <p className="text-xs text-slate-400 mt-2 flex gap-3">
                  <span>⏱ {r.prep_min + r.cook_min}分</span>
                  <span>❤ {r.favs}</span>
                  <span>⭐ {r.rating || '—'}</span>
                </p>
              </div>
            </button>
          ))}
        </div>
        {recipes.length === 0 && <p className="text-center text-slate-400 py-12">没有找到菜谱</p>}
      </main>

      {detail && <RecipeModal recipe={detail} onClose={() => setDetail(null)} notify={notify} onSaved={() => { setDetail(null); load() }} />}
    </div>
  )
}

/* ================= 详情/新建弹窗 ================= */
function RecipeModal({ recipe, onClose, notify, onSaved }) {
  const isNew = recipe.new
  const [form, setForm] = useState(isNew ? {
    title: '', desc_text: '', category: '热菜', prep_min: 10, cook_min: 10,
    ingredients: [{ name: '', qty: '' }], steps: [''],
  } : { ...recipe })
  const [uploading, setUploading] = useState(false)

  const save = async () => {
    try {
      if (isNew) {
        await api('/api/recipes', 'POST', form)
      } else {
        await api(`/api/recipes/${recipe.id}`, 'PUT', form)
      }
      notify('✅ 已保存')
      onSaved()
    } catch (e) { notify('❌ ' + e.message) }
  }

  const uploadCover = async (e) => {
    const f = e.target.files[0]
    if (!f) return
    setUploading(true)
    try {
      const fd = new FormData()
      fd.append('file', f)
      const res = await fetch('/api/upload', { method: 'POST', body: fd })
      const d = await res.json()
      if (!res.ok) throw new Error(d.detail)
      setForm({ ...form, cover: d.url })
      notify('✅ 图片已上传')
    } catch (err) { notify('❌ ' + err.message) }
    finally { setUploading(false) }
  }

  const fav = async () => {
    await api(`/api/recipes/${recipe.id}/fav`).catch(e => notify(e.message))
    notify('❤ 已收藏')
    onClose()
  }

  return (
    <div className="fixed inset-0 bg-black/40 flex items-center justify-center z-50" onClick={onClose}>
      <div className="bg-white rounded-xl p-6 w-full max-w-lg max-h-[85vh] overflow-y-auto" onClick={e => e.stopPropagation()}>
        {isNew ? (
          <div className="space-y-3">
            <h2 className="font-bold text-lg">新建菜谱</h2>
            <input value={form.title} onChange={e => setForm({ ...form, title: e.target.value })} placeholder="菜名" className="inp w-full" />
            <input value={form.desc_text} onChange={e => setForm({ ...form, desc_text: e.target.value })} placeholder="简介" className="inp w-full" />
            <div className="grid grid-cols-3 gap-2">
              <input type="number" value={form.prep_min} onChange={e => setForm({ ...form, prep_min: +e.target.value })} className="inp" />
              <input type="number" value={form.cook_min} onChange={e => setForm({ ...form, cook_min: +e.target.value })} className="inp" />
              <select value={form.category} onChange={e => setForm({ ...form, category: e.target.value })} className="inp">
                {['热菜', '粥', '甜点', '素菜'].map(c => <option key={c}>{c}</option>)}
              </select>
            </div>
            <p className="text-xs text-slate-400 font-medium">食材</p>
            {form.ingredients.map((ing, i) => (
              <div key={i} className="grid grid-cols-2 gap-2">
                <input value={ing.name} onChange={e => {
                  const arr = [...form.ingredients]; arr[i] = { ...arr[i], name: e.target.value };
                  setForm({ ...form, ingredients: arr });
                }} placeholder="食材名" className="inp" />
                <input value={ing.qty} onChange={e => {
                  const arr = [...form.ingredients]; arr[i] = { ...arr[i], qty: e.target.value };
                  setForm({ ...form, ingredients: arr });
                }} placeholder="用量" className="inp" />
              </div>
            ))}
            <button onClick={() => setForm({ ...form, ingredients: [...form.ingredients, { name: '', qty: '' }] })} className="text-xs text-indigo-600">+ 食材</button>
            <p className="text-xs text-slate-400 font-medium mt-2">步骤</p>
            {form.steps.map((s, i) => (
              <div key={i} className="flex gap-2 items-center">
                <span className="text-xs text-slate-400 w-4">{i + 1}.</span>
                <input value={s} onChange={e => {
                  const arr = [...form.steps]; arr[i] = e.target.value;
                  setForm({ ...form, steps: arr });
                }} className="inp flex-1" />
              </div>
            ))}
            <button onClick={() => setForm({ ...form, steps: [...form.steps, ''] })} className="text-xs text-indigo-600">+ 步骤</button>
          </div>
        ) : (
          <div className="space-y-4">
            <div className="flex items-start gap-4">
              {form.cover
                ? <img src={form.cover} className="w-28 h-28 rounded-lg object-cover" alt={form.title} />
                : <div className="w-28 h-28 bg-slate-100 rounded-lg flex items-center justify-center text-4xl">🍳</div>}
              <div className="flex-1">
                <h2 className="font-bold text-lg">{form.title}</h2>
                <p className="text-sm text-slate-500">{form.desc_text}</p>
                <p className="text-xs text-slate-400 mt-1">⏱ 准备{form.prep_min}分 + 烹饪{form.cook_min}分 · {form.category} · ⭐{form.rating || '—'} · ❤{form.favs}</p>
              </div>
            </div>
            <div className="flex gap-2 items-center">
              <input value={form.title} onChange={e => setForm({ ...form, title: e.target.value })} className="inp flex-1" />
              <label className="btn-primary text-xs cursor-pointer">
                {uploading ? '上传中…' : '📷 换封面'}
                <input type="file" accept="image/*" className="hidden" onChange={uploadCover} />
              </label>
            </div>
            <p className="text-xs text-slate-400 font-medium">食材</p>
            <div className="flex flex-wrap gap-2">
              {form.ingredients.map((ing, i) => (
                <span key={i} className="bg-slate-100 rounded-full px-3 py-1 text-sm">{ing.name} {ing.qty}</span>
              ))}
            </div>
            <p className="text-xs text-slate-400 font-medium">步骤</p>
            <ol className="space-y-1">
              {form.steps.map((s, i) => <li key={i} className="text-sm text-slate-600 flex gap-2"><span className="text-indigo-500">{i + 1}.</span>{s}</li>)}
            </ol>
          </div>
        )}

        <div className="flex justify-between mt-5">
          {!isNew && <button onClick={fav} className="btn-primary !bg-pink-500 hover:!bg-pink-600">❤ 收藏</button>}
          <div className="flex gap-2 ml-auto">
            <button onClick={onClose} className="px-4 py-2 text-sm text-slate-500 hover:bg-slate-100 rounded-lg">关闭</button>
            <button onClick={save} className="btn-primary">保存</button>
          </div>
        </div>
      </div>
    </div>
  )
}
