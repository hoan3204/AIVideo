import { useCallback, useEffect, useState } from 'react'
import { FolderOpen, Link2, Server, X } from 'lucide-react'
import Sidebar, { ALL_MENU } from './components/Sidebar'
import PromptForm, { MODELS } from './components/PromptForm'
import ConsoleLog from './components/ConsoleLog'
import SceneGrid from './components/SceneGrid'
import ScriptPanel from './components/ScriptPanel'
import VoicePanel from './components/VoicePanel'
import RenderPanel from './components/RenderPanel'
import HistoryPanel from './components/HistoryPanel'
import AccountPanel from './components/AccountPanel'
import AdminPanel from './components/AdminPanel'
import LoginPage from './components/LoginPage'
import { useAuth } from './auth'
import { STATUS, parsePrompts, useJobRunner } from './hooks/useJobRunner'
import { usePersistentState } from './hooks/useTask'
import { fetchProject, useProjects } from './hooks/useProjects'

function BackendStatus({ state }) {
  const map = {
    online: ['bg-emerald-400', 'Backend: Đã kết nối'],
    offline: ['bg-amber-400', 'Backend: Offline (mô phỏng cục bộ)'],
    checking: ['bg-zinc-500 animate-pulse', 'Backend: Đang kiểm tra...'],
  }
  const [dot, label] = map[state]
  return (
    <span className="flex items-center gap-2 text-xs text-zinc-400 px-2.5 py-1 rounded-md bg-zinc-900 border border-zinc-800">
      <Server className="size-3.5" />
      <span className={`size-1.5 rounded-full ${dot}`} />
      {label}
    </span>
  )
}

export default function App() {
  const { user, ready } = useAuth()
  if (!ready)
    return <div className="h-full grid place-items-center text-sm text-zinc-500">Đang tải...</div>
  if (!user) return <LoginPage />
  return <Studio isAdmin={user.role === 'admin'} />
}

function Studio({ isAdmin }) {
  const [tab, setTab] = useState('batch')
  const [config, setConfig] = usePersistentState('avs.batch.config', {
    text: '',
    mediaType: 'image',
    model: MODELS.image[0].id,
    aspectRatio: '16:9',
    concurrency: 3,
  })
  const { scenes, logs, running, backend, jobId, finishedAt, start, stop, clearLogs, loadScenes } = useJobRunner()
  const projectsApi = useProjects()
  const refreshProjects = projectsApi.refresh
  const current = ALL_MENU.find((m) => m.id === tab) || ALL_MENU[1]

  // ---- Dữ liệu dùng chung giữa các bước (lưu localStorage để tải lại trang không mất) ----
  const [scriptForm, setScriptForm] = usePersistentState('avs.script.form', {
    topic: '',
    numScenes: 5,
    language: 'vi',
    style: 'storytelling',
  })
  const [script, setScript] = usePersistentState('avs.script', null)
  // kịch bản đã "chuyển sang" tab Tạo Ảnh/Video -> gửi kèm lô để lưu lời thoại theo từng cảnh vào SQLite
  const [scriptLink, setScriptLink] = usePersistentState('avs.scriptLink', null)
  // Dự án đang làm việc (= job_id của lô Ảnh/Video) — dùng chung cho Voice, Ghép Video, Lịch sử
  const [activeProjectId, setActiveProjectId] = usePersistentState('avs.projectId', null)

  // Lô vừa được tạo -> trở thành dự án hiện tại ngay lập tức; xong lô -> làm mới danh sách
  useEffect(() => {
    if (jobId) {
      setActiveProjectId(jobId)
      refreshProjects()
    }
  }, [jobId, setActiveProjectId, refreshProjects])
  useEffect(() => {
    if (finishedAt) refreshProjects()
  }, [finishedAt, refreshProjects])
  // mở tab nào cũng lấy danh sách dự án mới nhất
  useEffect(() => {
    refreshProjects()
  }, [tab, refreshProjects])

  const prompts = parsePrompts(config.text)
  const linkMatches = scriptLink && scriptLink.narrations.length === prompts.length

  const transferScript = (s) => {
    setConfig((c) => ({
      ...c,
      text: s.scenes.map((x) => x.image_prompt.replace(/\s*\n\s*/g, ' ').trim()).join('\n\n'),
    }))
    setScriptLink({
      title: s.title,
      topic: scriptForm.topic,
      language: s.language,
      style: scriptForm.style,
      source: s.source,
      character_sheet: s.character_sheet?.trim() || null,
      narrations: s.scenes.map((x) => x.narration.trim()),
      // kịch bản nhập JSON đã lưu nháp -> lô ảnh sẽ thay thế dự án nháp đó (không tạo bản trùng trong Lịch sử)
      draft_project_id: s.source === 'import' ? s.project_id || null : null,
    })
    setTab('batch')
  }

  const handleStart = () =>
    start({
      prompts,
      model: config.model,
      mediaType: config.mediaType,
      aspectRatio: config.aspectRatio,
      concurrency: config.concurrency,
      script: scriptLink
        ? { ...scriptLink, narrations: linkMatches ? scriptLink.narrations : null }
        : null,
    })

  /* Mở lại dự án cũ (từ Lịch sử) vào các tab làm việc */
  const openProject = useCallback(
    async (p) => {
      const d = await fetchProject(p.project_id)
      if (!d) return refreshProjects()
      setActiveProjectId(d.project_id)
      const withPrompt = d.scenes.filter((s) => s.image_prompt)
      if (withPrompt.length) {
        setScript({
          title: d.title,
          source: ['gemini', 'groq', 'cloudflare', 'import'].includes(d.script_source) ? d.script_source : 'mock',
          // dự án nháp (nhập JSON, chưa chạy lô ảnh) -> lô kế tiếp sẽ thay thế nó
          project_id: d.script_source === 'import' && !d.media_type ? d.project_id : null,
          language: d.language || 'vi',
          character_sheet: d.character_sheet || '',
          warning: null,
          scenes: withPrompt.map((s) => ({
            scene_number: s.index,
            narration: s.narration || '',
            image_prompt: s.image_prompt,
          })),
        })
        if (!running) {
          setConfig((c) => ({
            ...c,
            text: withPrompt.map((s) => s.image_prompt).join('\n\n'),
            aspectRatio: d.aspect_ratio || c.aspectRatio,
          }))
          setScriptLink(null) // dự án đã có sẵn lời thoại trong DB
          loadScenes(
            d.scenes.map((s) => ({
              index: s.index,
              prompt: s.image_prompt || '',
              status: s.media_url ? STATUS.done : s.media_status === 'error' ? STATUS.error : STATUS.pending,
              progress: s.media_url ? 100 : 0,
              media_url: s.media_url,
              media_type: s.media_type,
              error: s.media_error,
            })),
          )
        }
      }
      // chuyển tới bước tiếp theo còn dang dở
      setTab(d.media_count === 0 ? 'batch' : d.audio_count === 0 ? 'voice' : 'edit')
    },
    [running, loadScenes, refreshProjects, setActiveProjectId, setConfig, setScript, setScriptLink],
  )

  const onDeleted = (id) => {
    if (id === activeProjectId) setActiveProjectId(null)
  }

  const activeProject = projectsApi.projects.find((p) => p.project_id === activeProjectId)
  const show = (id) => (tab === id ? 'flex-1 min-h-0 flex flex-col' : 'hidden')

  return (
    <div className="h-full flex">
      <Sidebar active={tab} onChange={setTab} />

      <main className="flex-1 min-w-0 flex flex-col">
        <header className="h-14 shrink-0 flex items-center justify-between px-5 border-b border-zinc-800">
          <div className="flex items-center gap-2.5">
            <current.icon className="size-4 text-violet-400" />
            <h1 className="font-semibold text-zinc-100">{current.label}</h1>
          </div>
          <div className="flex items-center gap-2 min-w-0">
            {activeProjectId && (
              <span
                className="flex items-center gap-1.5 text-xs text-zinc-400 px-2.5 py-1 rounded-md bg-zinc-900 border border-zinc-800 min-w-0"
                title="Dự án đang làm việc (Voice & Ghép Video dùng dự án này)"
              >
                <FolderOpen className="size-3.5 shrink-0" />
                <span className="truncate max-w-64 text-zinc-300">{activeProject?.title || 'Dự án'}</span>
                <span className="font-mono text-zinc-500">{activeProjectId}</span>
              </span>
            )}
            <BackendStatus state={backend} />
          </div>
        </header>

        <div className={show('script')}>
          <ScriptPanel
            form={scriptForm}
            setForm={setScriptForm}
            script={script}
            setScript={setScript}
            onTransfer={transferScript}
            onImported={(d) => {
              setActiveProjectId(d.project_id)
              refreshProjects()
            }}
          />
        </div>

        <div className={show('batch')}>
          {scriptLink && (
            <div
              className={`mx-3 mt-3 -mb-1 flex items-center gap-2 px-3 py-1.5 rounded-md text-xs ring-1 ring-inset ${
                linkMatches
                  ? 'bg-violet-500/10 text-violet-200 ring-violet-500/30'
                  : 'bg-amber-500/10 text-amber-300 ring-amber-500/30'
              }`}
            >
              <Link2 className="size-3.5 shrink-0" />
              <span className="flex-1 truncate">
                Gắn kịch bản "{scriptLink.title}" —{' '}
                {linkMatches
                  ? `${scriptLink.narrations.length} lời thoại sẽ được lưu cùng lô cho bước Tạo Voice.`
                  : `số prompt (${prompts.length}) khác số lời thoại (${scriptLink.narrations.length}) → lời thoại sẽ không được gắn.`}
              </span>
              <button
                onClick={() => setScriptLink(null)}
                disabled={running}
                className="opacity-70 hover:opacity-100"
                aria-label="Bỏ gắn kịch bản"
                title="Bỏ gắn kịch bản"
              >
                <X className="size-3.5" />
              </button>
            </div>
          )}
          <div className="flex-1 min-h-0 p-3 grid gap-3 grid-cols-[340px_minmax(0,1fr)] grid-rows-[minmax(0,1fr)_220px]">
            {/* Cột giữa: form cấu hình */}
            <div className="row-span-2 min-h-0 flex flex-col">
              <PromptForm
                config={config}
                setConfig={setConfig}
                running={running}
                onStart={handleStart}
                onStop={stop}
              />
            </div>
            {/* Bên phải: lưới phân cảnh */}
            <SceneGrid scenes={scenes} aspect={config.aspectRatio} />
            {/* Khung dưới: console log */}
            <ConsoleLog logs={logs} onClear={clearLogs} running={running} />
          </div>
        </div>

        <div className={show('voice')}>
          <VoicePanel
            projectId={activeProjectId}
            setProjectId={setActiveProjectId}
            projectsApi={projectsApi}
            scriptNarrations={script?.scenes?.map((x) => x.narration) ?? []}
            active={tab === 'voice'}
            onChanged={refreshProjects}
          />
        </div>

        <div className={show('edit')}>
          <RenderPanel
            projectId={activeProjectId}
            setProjectId={setActiveProjectId}
            projectsApi={projectsApi}
            active={tab === 'edit'}
            onChanged={refreshProjects}
          />
        </div>

        <div className={show('history')}>
          <HistoryPanel
            projectsApi={projectsApi}
            activeProjectId={activeProjectId}
            onOpen={openProject}
            onDeleted={onDeleted}
          />
        </div>

        <div className={show('account')}>
          <AccountPanel active={tab === 'account'} />
        </div>

        {isAdmin && (
          <div className={show('admin')}>
            <AdminPanel active={tab === 'admin'} />
          </div>
        )}
      </main>
    </div>
  )
}
