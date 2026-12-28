import { useCallback, useEffect, useRef, useState } from 'react'
import Sidebar, { ALL_MENU } from './components/Sidebar'
import PromptForm, { MODELS } from './components/PromptForm'
import ProjectPicker from './components/ProjectPicker'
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
import { projectTopic } from './labels'
import { STATUS, parsePrompts, useJobRunner } from './hooks/useJobRunner'
import { usePersistentState } from './hooks/useTask'
import { fetchProject, useProjects } from './hooks/useProjects'

const BACKEND_LABEL = {
  online: 'đã kết nối',
  offline: 'mất kết nối (chạy mô phỏng)',
  checking: 'đang kiểm tra...',
}

export default function App() {
  const { user, ready } = useAuth()
  if (!ready)
    return <div className="h-full grid place-items-center text-neutral-600">Đang tải...</div>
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
  // Dự án đang mở — dùng chung cho mọi trang
  const [activeProjectId, setActiveProjectId] = usePersistentState('avs.projectId', null)
  // Kịch bản (script) và danh sách prompt (batch) hiện tại được nạp từ dự án nào
  const [loaded, setLoaded] = usePersistentState('avs.loaded', {})
  const scenesFor = useRef(null) // danh sách cảnh đang hiển thị thuộc dự án nào (không lưu localStorage)

  // Lô vừa được tạo -> trở thành dự án đang mở; prompt và danh sách cảnh đã đúng sẵn nên không nạp lại
  useEffect(() => {
    if (jobId) {
      scenesFor.current = jobId
      setLoaded((l) => ({ ...l, batch: jobId }))
      setActiveProjectId(jobId)
      refreshProjects()
    }
  }, [jobId, setActiveProjectId, setLoaded, refreshProjects])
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

  const applyScript = useCallback(
    (d) => {
      const isDraft = d.script_source === 'import' && !d.media_type
      setScriptForm((f) => ({
        ...f,
        topic: projectTopic(d),
        numScenes: d.scenes.length || f.numScenes,
        language: d.language || f.language,
        style: d.style || f.style,
      }))
      setScript((prev) =>
        d.scenes.length
          ? {
              title: d.title,
              source: d.script_source || 'manual',
              // dự án nháp (nhập JSON, chưa chạy lô ảnh) -> lô kế tiếp sẽ thay thế nó
              project_id: isDraft ? d.project_id : null,
              language: d.language || 'vi',
              character_sheet: d.character_sheet || '',
              warning: prev?.project_id === d.project_id ? prev.warning : null,
              scenes: d.scenes.map((s) => ({
                scene_number: s.index,
                narration: s.narration || '',
                image_prompt: s.image_prompt || '',
              })),
            }
          : null,
      )
    },
    [setScript, setScriptForm],
  )

  const applyPrompts = useCallback(
    (d) => {
      const withPrompt = d.scenes.filter((s) => s.image_prompt)
      setConfig((c) => ({
        ...c,
        text: withPrompt.map((s) => s.image_prompt).join('\n\n'),
        aspectRatio: d.aspect_ratio || c.aspectRatio,
      }))
      // dự án nháp: lô ảnh sắp chạy phải mang theo lời thoại và thay thế bản nháp
      setScriptLink(
        d.script_source === 'import' && !d.media_type
          ? {
              title: d.title,
              topic: projectTopic(d),
              language: d.language || 'vi',
              style: d.style,
              source: 'import',
              character_sheet: d.character_sheet || null,
              narrations: withPrompt.map((s) => s.narration || ''),
              draft_project_id: d.project_id,
            }
          : null,
      )
    },
    [setConfig, setScriptLink],
  )

  /* Đổi dự án đang mở -> nạp kịch bản, chủ đề, prompt và ảnh cũ của dự án đó vào các trang.
     Lô ảnh đang chạy thì trang Tạo ảnh/video giữ nguyên tới khi chạy xong. */
  useEffect(() => {
    if (!activeProjectId) return
    const needScript = loaded.script !== activeProjectId
    const needBatch = !running && (loaded.batch !== activeProjectId || scenesFor.current !== activeProjectId)
    if (!needScript && !needBatch) return
    let alive = true
    fetchProject(activeProjectId)
      .then((d) => {
        if (!alive) return
        if (!d) {
          setActiveProjectId(null)
          return
        }
        if (needScript) applyScript(d)
        if (needBatch) {
          if (loaded.batch !== activeProjectId) applyPrompts(d)
          loadScenes(
            d.scenes
              .filter((s) => s.image_prompt || s.media_url)
              .map((s) => ({
                index: s.index,
                prompt: s.image_prompt || '',
                status: s.media_url ? STATUS.done : s.media_status === 'error' ? STATUS.error : STATUS.pending,
                progress: s.media_url ? 100 : 0,
                media_url: s.media_url,
                media_type: s.media_type,
                error: s.media_error,
              })),
          )
          scenesFor.current = activeProjectId
        }
        setLoaded((l) => ({
          script: needScript ? activeProjectId : l.script,
          batch: needBatch ? activeProjectId : l.batch,
        }))
      })
      .catch(() => {}) // mất kết nối: thử lại khi trạng thái máy chủ đổi
    return () => {
      alive = false
    }
  }, [activeProjectId, loaded, running, backend, applyScript, applyPrompts, loadScenes, setActiveProjectId, setLoaded])

  /* Chọn dự án ở bất kỳ trang nào; trả về false nếu người dùng huỷ */
  const selectProject = (id) => {
    if (id === activeProjectId) return true
    const unsaved = !activeProjectId && (script || config.text.trim())
    if (unsaved && !window.confirm('Nội dung đang soạn chưa được lưu vào dự án nào. Mở dự án khác sẽ thay nội dung này. Tiếp tục?'))
      return false
    setActiveProjectId(id)
    return true
  }

  /* Mở từ Danh sách dự án: nạp lại dữ liệu đã lưu rồi chuyển tới bước còn dang dở */
  const openProject = (p) => {
    if (!selectProject(p.project_id)) return
    if (!running) scenesFor.current = null
    setLoaded((l) => (running ? { ...l, script: null } : {}))
    setTab(p.media_count === 0 ? 'batch' : p.audio_count === 0 ? 'voice' : 'edit')
  }

  /* Rời dự án đang mở: bỏ prompt và ảnh đã nạp từ dự án đó */
  const leaveProject = () => {
    if (!running && activeProjectId && loaded.batch === activeProjectId) {
      setConfig((c) => ({ ...c, text: '' }))
      setScriptLink(null)
      loadScenes([])
      scenesFor.current = null
    }
    setLoaded({})
    setActiveProjectId(null)
  }

  const onDeleted = (id) => {
    if (id !== activeProjectId) return
    leaveProject()
    setScript(null)
    setScriptForm((f) => ({ ...f, topic: '' }))
  }

  const onRenamed = (id, title) => {
    if (id === activeProjectId) setScript((s) => (s ? { ...s, title } : s))
  }

  /* Tạo giọng đọc khi chưa chọn dự án -> máy chủ tạo dự án mới; giữ kịch bản đang soạn */
  const adoptProject = (id) => {
    if (script) {
      scenesFor.current = id
      setLoaded({ script: id, batch: id })
    }
    setActiveProjectId(id)
  }

  const activeProject = projectsApi.projects.find((p) => p.project_id === activeProjectId)
  const picker = (
    <div>
      <ProjectPicker
        value={activeProjectId}
        onChange={selectProject}
        projects={projectsApi.projects}
        onRefresh={refreshProjects}
        loading={projectsApi.loading}
      />
      {projectsApi.error && <p className="mt-1 text-xs text-error">{projectsApi.error}</p>}
    </div>
  )
  const show = (id) => (tab === id ? 'flex-1 min-h-0 flex flex-col' : 'hidden')

  return (
    <div className="h-full flex">
      <Sidebar active={tab} onChange={setTab} />

      <main className="flex-1 min-w-0 flex flex-col">
        <header className="min-h-12 shrink-0 flex items-center justify-between gap-x-6 px-4 py-1.5 bg-white border-b border-neutral-300">
          <h1 className="shrink-0 text-base font-semibold text-neutral-900">{current.label}</h1>
          <div className="flex items-center gap-4 min-w-0 text-neutral-600">
            <span className="min-w-0" title={activeProjectId ? `Mã dự án: ${activeProjectId}` : undefined}>
              Dự án:{' '}
              <span className="text-neutral-900">
                {activeProjectId ? activeProject?.title || activeProjectId : 'chưa chọn'}
              </span>
            </span>
            <span className="whitespace-nowrap">
              Máy chủ: <span className={backend === 'online' ? 'text-primary' : 'text-neutral-900'}>{BACKEND_LABEL[backend]}</span>
            </span>
          </div>
        </header>

        <div className={show('script')}>
          <ScriptPanel
            picker={picker}
            onGenerated={leaveProject}
            form={scriptForm}
            setForm={setScriptForm}
            script={script}
            setScript={setScript}
            onTransfer={transferScript}
            onImported={(d) => {
              setLoaded({})
              setActiveProjectId(d.project_id)
              refreshProjects()
            }}
          />
        </div>

        <div className={show('batch')}>
          {running && jobId && jobId !== activeProjectId && (
            <div className="notice mx-3 mt-3">
              Đang tạo ảnh/video cho dự án khác. Cảnh của dự án đang mở sẽ hiện sau khi chạy xong.
            </div>
          )}
          {scriptLink && (
            <div className={`notice mx-3 mt-3 ${linkMatches ? 'notice-ok' : ''}`}>
              <span className="min-w-0">
                Kịch bản "{scriptLink.title}":{' '}
                {linkMatches
                  ? `${scriptLink.narrations.length} lời thoại sẽ được lưu kèm để tạo giọng đọc.`
                  : `có ${prompts.length} prompt nhưng ${scriptLink.narrations.length} lời thoại, nên lời thoại sẽ không được lưu kèm.`}
              </span>
              <button onClick={() => setScriptLink(null)} disabled={running} className="link shrink-0">
                Bỏ kịch bản
              </button>
            </div>
          )}
          <div className="flex-1 min-h-0 p-3 grid gap-3 grid-cols-[320px_minmax(0,1fr)] grid-rows-[minmax(0,1fr)_180px]">
            {/* Cột giữa: form cấu hình */}
            <div className="row-span-2 min-h-0 flex flex-col">
              <PromptForm
                picker={picker}
                config={config}
                setConfig={setConfig}
                running={running}
                usageKey={finishedAt}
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
            picker={picker}
            projectId={activeProjectId}
            onCreated={adoptProject}
            scriptNarrations={script?.scenes?.map((x) => x.narration) ?? []}
            active={tab === 'voice'}
            onChanged={refreshProjects}
          />
        </div>

        <div className={show('edit')}>
          <RenderPanel
            picker={picker}
            projectId={activeProjectId}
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
            onRenamed={onRenamed}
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
