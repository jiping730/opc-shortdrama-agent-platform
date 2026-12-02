# The dashboard is a deliberately self-contained local HTML/JavaScript document.
# Long lines are kept readable in the browser source and are not Python logic.
# ruff: noqa: E501


_DASHBOARD_HTML = r"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>OPC Studio</title>
  <style>
    :root {
      --bg: #0b1020;
      --panel: #121a2d;
      --panel-alt: #18233b;
      --line: #2b3a59;
      --text: #edf3ff;
      --muted: #9aa9c4;
      --accent: #62a0ff;
      --good: #4bd18b;
      --warn: #f4c95d;
      --bad: #ff7185;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      color: var(--text);
      background: var(--bg);
      font: 14px/1.5 system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }
    button, input, textarea { font: inherit; }
    button {
      border: 1px solid var(--line);
      border-radius: 7px;
      padding: 8px 12px;
      color: var(--text);
      background: var(--panel-alt);
      cursor: pointer;
    }
    button.primary { border-color: #4183e4; background: #2367c7; }
    button.good { border-color: #278a5c; background: #176b46; }
    button.danger { border-color: #a74658; background: #762f40; }
    button:disabled { cursor: not-allowed; opacity: .55; }
    a { color: var(--accent); }
    header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 20px;
      padding: 18px 26px;
      border-bottom: 1px solid var(--line);
      background: #0f172a;
    }
    header h1 { margin: 0; font-size: 22px; }
    header p { margin: 2px 0 0; color: var(--muted); }
    nav { display: flex; flex-wrap: wrap; gap: 8px; }
    nav button.active { border-color: var(--accent); color: white; }
    .layout {
      display: grid;
      grid-template-columns: 250px minmax(0, 1fr);
      min-height: calc(100vh - 83px);
    }
    aside {
      padding: 18px;
      border-right: 1px solid var(--line);
      background: #0d1528;
    }
    main { min-width: 0; padding: 22px; }
    .side-title, .section-title {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }
    .side-title h2, .section-title h2 { margin: 0 0 12px; font-size: 16px; }
    .project-list { display: grid; gap: 8px; }
    .project-item {
      width: 100%;
      text-align: left;
      background: transparent;
    }
    .project-item.selected { border-color: var(--accent); background: var(--panel-alt); }
    .project-item small { display: block; color: var(--muted); }
    .view { display: none; }
    .view.active { display: block; }
    .grid { display: grid; gap: 14px; }
    .grid.two { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .grid.three { grid-template-columns: repeat(3, minmax(0, 1fr)); }
    .card {
      margin-bottom: 16px;
      padding: 16px;
      border: 1px solid var(--line);
      border-radius: 10px;
      background: var(--panel);
    }
    .metric { font-size: 24px; font-weight: 700; }
    .muted, .hint { color: var(--muted); }
    .error { color: var(--bad); }
    .success { color: var(--good); }
    label { display: grid; gap: 6px; color: var(--muted); }
    input, textarea, select {
      width: 100%;
      border: 1px solid var(--line);
      border-radius: 7px;
      padding: 9px 10px;
      color: var(--text);
      background: #0c1426;
    }
    textarea { min-height: 170px; resize: vertical; }
    .form-actions, .button-row { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
    table { width: 100%; border-collapse: collapse; }
    th, td { padding: 9px 8px; border-bottom: 1px solid var(--line); text-align: left; vertical-align: top; }
    th { color: var(--muted); font-weight: 600; }
    .scroll { overflow-x: auto; }
    .pill { display: inline-block; padding: 3px 8px; border-radius: 999px; background: #263451; }
    .pill.good { color: var(--good); background: #123d32; }
    .pill.warn { color: var(--warn); background: #4a3b18; }
    .pill.bad { color: var(--bad); background: #4a1f2b; }
    .timeline { display: grid; gap: 8px; }
    .timeline-item { padding: 10px 12px; border-left: 3px solid var(--line); background: #10182a; }
    .timeline-item.good { border-left-color: var(--good); }
    .timeline-item.bad { border-left-color: var(--bad); }
    .source-view { max-height: 360px; overflow: auto; padding: 14px; white-space: pre-wrap; word-break: break-word; line-height: 1.8; background: #0c1426; border: 1px solid var(--line); border-radius: 8px; }
    .source-view mark { color: #111827; background: #f4c95d; border-radius: 3px; padding: 1px 2px; }
    .diff-panel { min-height: 40px; padding: 12px; border: 1px solid var(--line); border-radius: 8px; background: #0c1426; }
    pre { max-height: 360px; overflow: auto; white-space: pre-wrap; word-break: break-word; }
    .empty { padding: 22px; border: 1px dashed var(--line); color: var(--muted); text-align: center; }
    .toast { position: fixed; right: 20px; bottom: 20px; max-width: 420px; padding: 12px 14px; border-radius: 8px; background: #28395c; box-shadow: 0 8px 28px #0008; }
    @media (max-width: 850px) {
      .layout { grid-template-columns: 1fr; }
      aside { border-right: 0; border-bottom: 1px solid var(--line); }
      .grid.two, .grid.three { grid-template-columns: 1fr; }
      header { align-items: flex-start; flex-direction: column; }
    }
  </style>
</head>
<body>
  <header>
    <div>
      <h1>OPC Studio</h1>
      <p>Local script-to-storyboard workbench · Agent Workflow Control Plane</p>
    </div>
    <nav aria-label="Primary navigation">
      <button data-view="projects" class="active">Projects</button>
      <button data-view="scripts">Script Preview</button>
      <button data-view="runs">Runs</button>
      <button data-view="materials">Materials</button>
      <button data-view="inbox">Error Inbox</button>
    </nav>
  </header>
  <div class="layout">
    <aside>
      <div class="side-title">
        <h2>Projects</h2>
        <button id="refresh-projects" title="Refresh projects">↻</button>
      </div>
      <div id="project-list" class="project-list"></div>
      <div class="button-row">
        <button id="new-project" class="primary">New Script</button>
      </div>
    </aside>
    <main>
      <div id="notice" class="hint" role="status"></div>

      <section id="view-projects" class="view active">
        <div class="section-title"><h2>Project Home</h2></div>
        <div id="project-home" class="card empty">Choose a project or create a script preview.</div>
      </section>

      <section id="view-scripts" class="view">
        <div class="section-title"><h2>Script Preview</h2></div>
        <div class="card">
          <form id="preview-form">
            <div class="grid two">
              <label>Project ID<input id="project-id" required placeholder="demo-project"></label>
              <label>Workspace ID<input id="workspace-id" value="default-workspace" required></label>
              <label>Project name<input id="project-name" placeholder="My short drama"></label>
              <label>Script title<input id="script-title" value="Untitled" required></label>
            </div>
            <label>Script text<textarea id="script-text" required placeholder="SCENE 1: ..."></textarea></label>
            <div class="form-actions"><button class="primary" type="submit">Create Preview</button></div>
          </form>
        </div>
        <div id="preview-result" class="card empty">Preview scenes will appear here.</div>
      </section>

      <section id="view-runs" class="view">
        <div class="section-title"><h2>Run Timeline</h2><button id="refresh-runs">Refresh</button></div>
        <div id="run-list" class="card empty">No runs loaded.</div>
      </section>

      <section id="view-run-detail" class="view">
        <div class="section-title"><h2>Run Detail</h2><button id="back-to-runs">Back to Runs</button></div>
        <div id="run-detail" class="card empty">Choose a run.</div>
      </section>

      <section id="view-materials" class="view">
        <div class="section-title"><h2>Materials</h2><button id="refresh-materials">Refresh</button></div>
        <div class="card">
          <div class="grid two">
            <label>Completed Run ID<input id="materials-run-id" placeholder="run_..." autocomplete="off"></label>
            <label>Scene filter<select id="materials-scene-filter"><option value="">All scenes</option></select></label>
          </div>
          <div class="form-actions"><button id="load-materials" class="primary">Load Materials</button></div>
          <p class="hint">Read-only projection from the completed Run. Filtering changes the view only.</p>
        </div>
        <div id="materials-summary" class="card empty">Choose a completed Run to inspect its materials.</div>
        <div id="materials-result" class="card empty">No materials loaded.</div>
      </section>

      <section id="view-inbox" class="view">
        <div class="section-title"><h2>Error Inbox</h2><button id="refresh-inbox">Refresh</button></div>
        <div id="inbox-list" class="card empty">No attention items loaded.</div>
      </section>
    </main>
  </div>
  <script>
    const state = { projectId: null, preview: null, scriptVersionId: null, runId: null, materials: null, materialsSceneId: '' };

    function escapeHtml(value) {
      return String(value ?? '').replace(/[&<>'"]/g, (character) => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;'
      })[character]);
    }

    function showNotice(message, isError = false) {
      const node = document.getElementById('notice');
      node.textContent = message || '';
      node.className = isError ? 'error' : 'hint';
    }

    async function api(path, options = {}) {
      const response = await fetch(path, { headers: { 'Content-Type': 'application/json' }, ...options });
      const text = await response.text();
      let payload = {};
      try { payload = text ? JSON.parse(text) : {}; } catch (_) { payload = { text }; }
      if (!response.ok) {
        const detail = payload.detail || payload.message || payload.code || response.statusText;
        throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail));
      }
      return payload;
    }

    function setView(name) {
      document.querySelectorAll('.view').forEach((node) => node.classList.remove('active'));
      const target = document.getElementById(`view-${name}`);
      if (target) target.classList.add('active');
      document.querySelectorAll('nav button[data-view]').forEach((button) => {
        button.classList.toggle('active', button.dataset.view === name);
      });
    }

    async function loadProjects() {
      try {
        const data = await api('/api/v1/projects');
        const list = document.getElementById('project-list');
        if (!data.items.length) {
          list.innerHTML = '<div class="empty">No projects yet.</div>';
          document.getElementById('project-home').innerHTML = '<div class="empty">Create a script preview to start a project.</div>';
          return;
        }
        list.innerHTML = data.items.map((project) => `
          <button class="project-item ${project.id === state.projectId ? 'selected' : ''}" data-project-id="${escapeHtml(project.id)}">
            ${escapeHtml(project.name)}<small>${escapeHtml(project.id)} · ${project.run_count} runs</small>
          </button>`).join('');
        list.querySelectorAll('[data-project-id]').forEach((button) => {
          button.addEventListener('click', () => selectProject(button.dataset.projectId));
        });
        if (!state.projectId || !data.items.some((item) => item.id === state.projectId)) {
          await selectProject(data.items[0].id);
        }
      } catch (error) { showNotice(error.message, true); }
    }

    async function selectProject(projectId) {
      state.projectId = projectId;
      document.getElementById('project-id').value = projectId;
      await loadProjectHome();
      await loadProjects();
    }

    function statusPill(status) {
      const kind = ['completed', 'succeeded', 'approved'].includes(status) ? 'good' :
        ['failed', 'cancelled', 'unknown', 'rejected'].includes(status) ? 'bad' : 'warn';
      return `<span class="pill ${kind}">${escapeHtml(status)}</span>`;
    }

    async function loadProjectHome() {
      if (!state.projectId) return;
      try {
        const data = await api(`/api/v1/projects/${encodeURIComponent(state.projectId)}`);
        const project = data.project;
        const scripts = data.script_versions;
        const runs = data.runs;
        document.getElementById('project-home').innerHTML = `
          <div class="grid three">
            <div><div class="muted">Project</div><div class="metric">${escapeHtml(project.name)}</div><div class="hint">${escapeHtml(project.id)}</div></div>
            <div><div class="muted">Script versions</div><div class="metric">${data.summary.script_version_count}</div></div>
            <div><div class="muted">Runs</div><div class="metric">${data.summary.run_count}</div></div>
          </div>
          <h3>Script Versions</h3>
          ${scripts.length ? `<div class="scroll"><table><thead><tr><th>Title</th><th>Version</th><th>Status</th><th>Hash</th></tr></thead><tbody>
            ${scripts.map((script) => `<tr><td>${escapeHtml(script.title)}</td><td>v${script.version_no}</td><td>${statusPill(script.status)}</td><td><code>${escapeHtml(script.content_hash)}</code></td></tr>`).join('')}
          </tbody></table></div>` : '<div class="empty">No script versions.</div>'}
          <h3>Recent Runs</h3>
          ${runs.length ? `<div class="scroll"><table><thead><tr><th>Run</th><th>Status</th><th>Current step</th><th>Updated</th></tr></thead><tbody>
            ${runs.slice(0, 10).map((run) => `<tr><td><button data-run-id="${escapeHtml(run.id)}">${escapeHtml(run.id)}</button></td><td>${statusPill(run.status)}</td><td>${escapeHtml(run.current_step || '')}</td><td>${escapeHtml(run.updated_at || '')}</td></tr>`).join('')}
          </tbody></table></div>` : '<div class="empty">No runs.</div>'}`;
        document.querySelectorAll('#project-home [data-run-id]').forEach((button) => {
          button.addEventListener('click', () => openRun(button.dataset.runId));
        });
      } catch (error) { showNotice(error.message, true); }
    }

    function renderPreview(data) {
      state.preview = data;
      const scenes = data.scenes || [];
      document.getElementById('preview-result').innerHTML = `
        <div class="section-title"><h3>${escapeHtml(data.title || 'Preview')}</h3>${statusPill(data.status)}</div>
        <p class="hint">Preview ID: ${escapeHtml(data.preview_id)} · ${scenes.length} scenes</p>
        <div class="scroll"><table><thead><tr><th>Scene</th><th>Source range</th><th>Source text</th></tr></thead><tbody>
          ${scenes.map((scene) => `<tr><td>${escapeHtml(scene.scene_id)}<br><span class="muted">${escapeHtml(scene.title)}</span></td><td>${scene.source_start}–${scene.source_end}</td><td>${escapeHtml(scene.source_text)}</td></tr>`).join('')}
        </tbody></table></div>
        ${data.status === 'draft' ? '<div class="form-actions"><button id="confirm-preview" class="good">Confirm Script Version</button></div>' : ''}
        ${state.scriptVersionId ? `<div class="form-actions"><button id="start-run" class="primary">Start script-to-storyboard Run</button></div>` : ''}`;
      const confirm = document.getElementById('confirm-preview');
      if (confirm) confirm.addEventListener('click', confirmPreview);
      const start = document.getElementById('start-run');
      if (start) start.addEventListener('click', startRun);
    }

    async function createPreview(event) {
      event.preventDefault();
      try {
        const data = await api('/api/v1/script-previews', {
          method: 'POST',
          body: JSON.stringify({
            project_id: document.getElementById('project-id').value,
            workspace_id: document.getElementById('workspace-id').value,
            project_name: document.getElementById('project-name').value || null,
            title: document.getElementById('script-title').value,
            text: document.getElementById('script-text').value,
          }),
        });
        state.projectId = data.project_id;
        state.scriptVersionId = null;
        renderPreview(data);
        showNotice('Preview created. Confirm the scene boundaries before running.');
        await loadProjects();
        setView('scripts');
      } catch (error) { showNotice(error.message, true); }
    }

    async function confirmPreview() {
      try {
        const data = await api(`/api/v1/script-previews/${encodeURIComponent(state.preview.preview_id)}/confirm`, { method: 'POST' });
        state.scriptVersionId = data.script_version.id;
        state.preview.status = 'confirmed';
        renderPreview(state.preview);
        showNotice('Script version confirmed.');
        await loadProjects();
      } catch (error) { showNotice(error.message, true); }
    }

    async function startRun() {
      try {
        const data = await api('/api/v1/runs', {
          method: 'POST',
          body: JSON.stringify({ project_id: state.projectId, script_version_id: state.scriptVersionId }),
        });
        showNotice(`Run ${data.run_id} created: ${data.status}`);
        await openRun(data.run_id);
      } catch (error) { showNotice(error.message, true); }
    }

    async function loadRuns() {
      try {
        const data = await api(state.projectId ? `/api/v1/runs?project_id=${encodeURIComponent(state.projectId)}` : '/api/v1/runs');
        const node = document.getElementById('run-list');
        if (!data.items.length) { node.innerHTML = '<div class="empty">No runs.</div>'; return; }
        node.innerHTML = `<div class="scroll"><table><thead><tr><th>Run</th><th>Project</th><th>Status</th><th>Current step</th><th>Updated</th></tr></thead><tbody>
          ${data.items.map((run) => `<tr><td><button data-run-id="${escapeHtml(run.id)}">${escapeHtml(run.id)}</button></td><td>${escapeHtml(run.project_id)}</td><td>${statusPill(run.status)}</td><td>${escapeHtml(run.current_step || '')}</td><td>${escapeHtml(run.updated_at || '')}</td></tr>`).join('')}
        </tbody></table></div>`;
        node.querySelectorAll('[data-run-id]').forEach((button) => button.addEventListener('click', () => openRun(button.dataset.runId)));
      } catch (error) { showNotice(error.message, true); }
    }

    function materialSceneLabel(sceneId, sceneById) {
      const scene = sceneById[sceneId];
      return scene ? `${scene.scene_no}. ${scene.title}` : sceneId;
    }

    function materialEvidenceList(record) {
      return (record.evidence_ids || []).map((item) => escapeHtml(item)).join('<br>');
    }

    function materialArtifactList(record) {
      return (record.source_artifact_ids || []).map((item) => escapeHtml(item)).join('<br>');
    }

    function renderMaterialsTables() {
      const data = state.materials;
      if (!data) return;
      const sceneById = Object.fromEntries(data.scenes.map((scene) => [scene.scene_id, scene]));
      const sceneFilter = state.materialsSceneId;
      const visible = (sceneIds) => !sceneFilter || sceneIds.includes(sceneFilter);
      const visibleScenes = data.scenes.filter((scene) => visible([scene.scene_id]));
      const visibleCharacters = data.characters.filter((item) => visible(item.scene_ids));
      const visibleLocations = data.locations.filter((item) => visible(item.scene_ids));
      const visibleProps = data.props.filter((item) => visible(item.scene_ids));
      const visibleShots = data.shots.filter((shot) => visible([shot.scene_id]));
      const sceneOptions = data.scenes.map((scene) => `<option value="${escapeHtml(scene.scene_id)}">${escapeHtml(materialSceneLabel(scene.scene_id, sceneById))}</option>`).join('');
      const select = document.getElementById('materials-scene-filter');
      if (select && select.dataset.ready !== 'true') {
        select.innerHTML = `<option value="">All scenes</option>${sceneOptions}`;
        select.dataset.ready = 'true';
      }
      if (select) select.value = sceneFilter;

      document.getElementById('materials-summary').innerHTML = `
        <div class="grid three">
          <div><div class="muted">Run</div><div><code>${escapeHtml(data.source.run_id)}</code></div><div>${statusPill('completed')}</div></div>
          <div><div class="muted">Script version</div><div><code>${escapeHtml(data.source.script_version_id)}</code></div><div class="hint">${escapeHtml(data.source.workflow_version)}</div></div>
          <div><div class="muted">Projection hash</div><div><code>${escapeHtml(data.source.projection_hash)}</code></div><div class="hint">${sceneFilter ? `Filtered: ${escapeHtml(materialSceneLabel(sceneFilter, sceneById))}` : 'All scenes'}</div></div>
        </div>
        <p class="hint">Showing ${visibleScenes.length} scenes · ${visibleCharacters.length} characters · ${visibleLocations.length} locations · ${visibleProps.length} props · ${visibleShots.length} shots.</p>`;

      const namedRows = (items) => items.map((item) => `
        <tr><td><strong>${escapeHtml(item.name)}</strong><br><span class="muted">${escapeHtml(item.normalized_name)}</span></td>
          <td>${item.scene_ids.map((sceneId) => escapeHtml(materialSceneLabel(sceneId, sceneById))).join('<br>')}</td>
          <td><code>${escapeHtml(item.fact_ids.join(', '))}</code></td>
          <td>${materialEvidenceList(item)}</td><td>${materialArtifactList(item)}</td></tr>`).join('');
      const sceneRows = visibleScenes.map((scene) => `
        <tr><td><strong>${escapeHtml(scene.scene_no)} · ${escapeHtml(scene.title)}</strong><br><code>${escapeHtml(scene.scene_id)}</code></td>
          <td>${escapeHtml(scene.source_start)}–${escapeHtml(scene.source_end)}</td><td>${escapeHtml(scene.source_text)}</td>
          <td>${materialEvidenceList(scene)}</td><td>${materialArtifactList(scene)}</td></tr>`).join('');
      const shotRows = visibleShots.map((shot) => `
        <tr><td>${escapeHtml(materialSceneLabel(shot.scene_id, sceneById))}<br><code>${escapeHtml(shot.shot_id)}</code></td>
          <td>${escapeHtml(shot.shot_type)}<br><span class="muted">${escapeHtml(shot.duration_hint)}</span></td>
          <td>${escapeHtml(shot.location)}<br>${escapeHtml(shot.characters.join(', '))}</td><td>${escapeHtml(shot.action)}</td>
          <td>${escapeHtml(shot.camera)}<br><span class="muted">${escapeHtml(shot.visual_intent)}</span></td>
          <td>${escapeHtml(shot.dialogue_or_voiceover || '—')}</td><td>${materialEvidenceList(shot)}</td></tr>`).join('');
      const emptyRow = (columnCount) => `<tr><td colspan="${columnCount}"><div class="empty">No records for this Scene.</div></td></tr>`;
      document.getElementById('materials-result').innerHTML = `
        <div class="section-title"><h3>Scenes</h3><span class="hint">Evidence-backed source ranges</span></div>
        <div class="scroll"><table><thead><tr><th>Scene</th><th>Source range</th><th>Source text</th><th>Evidence</th><th>Artifact</th></tr></thead><tbody>${sceneRows || emptyRow(5)}</tbody></table></div>
        <h3>Characters</h3><div class="scroll"><table><thead><tr><th>Name</th><th>Scenes</th><th>Facts</th><th>Evidence</th><th>Artifact</th></tr></thead><tbody>${namedRows(visibleCharacters) || emptyRow(5)}</tbody></table></div>
        <h3>Locations</h3><div class="scroll"><table><thead><tr><th>Name</th><th>Scenes</th><th>Facts</th><th>Evidence</th><th>Artifact</th></tr></thead><tbody>${namedRows(visibleLocations) || emptyRow(5)}</tbody></table></div>
        <h3>Props</h3><div class="scroll"><table><thead><tr><th>Name</th><th>Scenes</th><th>Facts</th><th>Evidence</th><th>Artifact</th></tr></thead><tbody>${namedRows(visibleProps) || emptyRow(5)}</tbody></table></div>
        <h3>Shots</h3><div class="scroll"><table><thead><tr><th>Scene / Shot</th><th>Type / Duration</th><th>Location / Characters</th><th>Action</th><th>Camera / Intent</th><th>Dialogue / Voiceover</th><th>Evidence</th></tr></thead><tbody>${shotRows || emptyRow(7)}</tbody></table></div>`;
    }

    function renderMaterials(data) {
      state.materials = data;
      state.materialsSceneId = '';
      const runInput = document.getElementById('materials-run-id');
      if (runInput) runInput.value = data.source.run_id;
      const sceneFilter = document.getElementById('materials-scene-filter');
      if (sceneFilter) {
        delete sceneFilter.dataset.ready;
        sceneFilter.innerHTML = '<option value="">All scenes</option>';
      }
      renderMaterialsTables();
    }

    async function loadMaterials(runId = null) {
      const input = document.getElementById('materials-run-id');
      const resolvedRunId = (runId || input?.value || '').trim();
      if (!resolvedRunId) {
        showNotice('Choose a completed Run before loading Materials.', true);
        return;
      }
      try {
        const data = await api(`/api/v1/runs/${encodeURIComponent(resolvedRunId)}/materials`);
        state.runId = resolvedRunId;
        renderMaterials(data);
        showNotice(`Materials loaded for ${resolvedRunId}.`);
      } catch (error) { showNotice(error.message, true); }
    }

    function renderRunDetail(payload) {
      const run = payload.run;
      const steps = payload.steps || [];
      const attempts = payload.attempts || [];
      const reviews = payload.reviews || [];
      const evidence = payload.evidence || [];
      const artifacts = payload.artifacts || [];
      const events = payload.events || [];
      const canCancel = !['completed', 'failed', 'cancelled'].includes(run.status);
      const actions = ['running', 'queued'].includes(run.status) ? `<button data-run-action="pause">Pause</button>` :
        run.status === 'paused' ? '<button data-run-action="resume" class="primary">Resume</button>' : '';
      document.getElementById('run-detail').innerHTML = `
        <div class="grid three">
          <div><div class="muted">Run</div><div><code>${escapeHtml(run.id)}</code></div><div>${statusPill(run.status)}</div></div>
          <div><div class="muted">Current step</div><div class="metric">${escapeHtml(run.current_step || '—')}</div></div>
          <div><div class="muted">Correlation</div><div><code>${escapeHtml(run.correlation_id || '—')}</code></div></div>
        </div>
        <div class="button-row">${actions}${canCancel ? '<button data-run-action="cancel" class="danger">Cancel</button>' : ''}<button data-open-materials class="primary">Materials</button><button data-view="runs">Run List</button></div>
        <h3>Step Timeline</h3>
        <div class="timeline">${steps.map((step) => `<div class="timeline-item ${step.status === 'succeeded' ? 'good' : step.status === 'failed' ? 'bad' : ''}"><strong>${escapeHtml(step.step_name)}</strong> ${statusPill(step.status)}<div class="hint">Attempt ${step.current_attempt || 0} · ${escapeHtml(step.started_at || '')} → ${escapeHtml(step.finished_at || '')}</div>${step.error_code ? `<div class="error">${escapeHtml(step.error_code)}</div>` : ''}</div>`).join('') || '<div class="empty">No steps.</div>'}</div>
        <h3>Reviews</h3>
        ${reviews.length ? `<div class="scroll"><table><thead><tr><th>Scene</th><th>Status</th><th>Comment</th><th>Action</th></tr></thead><tbody>
          ${reviews.map((review) => `<tr><td>${review.status === 'pending' ? `<input type="checkbox" data-review-checkbox="${escapeHtml(review.id)}" aria-label="Select review ${escapeHtml(review.scene_id)}">` : ''} ${escapeHtml(review.scene_id)}</td><td>${statusPill(review.status)}</td><td>${escapeHtml(review.comment || '')}</td><td>${review.status === 'pending' ? `<button data-review-id="${escapeHtml(review.id)}" data-decision="approve" class="good">Approve</button> <button data-review-id="${escapeHtml(review.id)}" data-decision="reject" class="danger">Reject</button>` : review.status === 'rejected' ? `<button data-retry-scene="${escapeHtml(review.scene_id)}" class="primary">Retry Scene</button>` : ''}</td></tr>`).join('')}
        </tbody></table></div><div class="button-row"><button data-batch-review="approve" class="good">Approve Selected</button><button data-batch-review="reject" class="danger">Reject Selected</button><button data-review-diff class="primary">Review Diff</button></div>` : '<div class="empty">No reviews.</div>'}
        <h3>Evidence</h3>
        ${evidence.length ? `<div class="scroll"><table><thead><tr><th>Evidence</th><th>Scene</th><th>Range</th><th>Source text</th></tr></thead><tbody>${evidence.map((item) => `<tr><td><code>${escapeHtml(item.id || item.evidence_id)}</code></td><td>${escapeHtml(item.scene_id)}</td><td>${item.source_start}–${item.source_end}</td><td>${escapeHtml(item.source_text)}</td></tr>`).join('')}</tbody></table></div>` : '<div class="empty">No evidence.</div>'}
        <h3>Evidence Highlight</h3>
        <div id="evidence-highlight" class="source-view">Loading source evidence…</div>
        <h3>Artifacts and Exports</h3>
        <div class="button-row"><button data-export="json">JSON</button><button data-export="csv">CSV</button><button data-export="html">HTML</button><button data-delivery-package class="primary">Download Delivery Package</button></div>
        ${artifacts.length ? `<div class="scroll"><table><thead><tr><th>Artifact</th><th>Type</th><th>Hash</th><th>Created</th></tr></thead><tbody>${artifacts.map((item) => `<tr><td><a target="_blank" href="/api/v1/artifacts/${encodeURIComponent(item.id)}">${escapeHtml(item.id)}</a></td><td>${escapeHtml(item.artifact_type)}</td><td><code>${escapeHtml(item.content_hash)}</code></td><td>${escapeHtml(item.created_at || '')}</td></tr>`).join('')}</tbody></table></div>` : '<div class="empty">No artifacts.</div>'}
        <h3>Attempts</h3>
        ${attempts.length ? `<div class="scroll"><table><thead><tr><th>Step</th><th>Attempt</th><th>Status</th><th>Error</th></tr></thead><tbody>${attempts.map((item) => `<tr><td>${escapeHtml(item.step_id)}</td><td>${item.attempt_no}</td><td>${statusPill(item.status)}</td><td>${escapeHtml(item.error_type || '')}</td></tr>`).join('')}</tbody></table></div><div class="grid two"><label>Attempt left<select id="attempt-left">${attempts.map((item, index) => `<option value="${escapeHtml(item.id)}" ${index === 0 ? 'selected' : ''}>${escapeHtml(item.step_id)} #${item.attempt_no}</option>`).join('')}</select></label><label>Attempt right<select id="attempt-right">${attempts.map((item, index) => `<option value="${escapeHtml(item.id)}" ${index === attempts.length - 1 ? 'selected' : ''}>${escapeHtml(item.step_id)} #${item.attempt_no}</option>`).join('')}</select></label></div><div class="button-row"><button data-attempt-diff class="primary">Compare Attempts</button></div><div id="attempt-diff" class="diff-panel">Choose two attempts to view their input and output Diff.</div>` : '<div class="empty">No attempts.</div>'}
        <div id="review-diff" class="diff-panel">Review Diff will appear here.</div>
        <h3>Run Events</h3>
        <div class="timeline">${events.slice(-30).reverse().map((event) => `<div class="timeline-item"><strong>#${event.sequence} ${escapeHtml(event.event_type)}</strong><div class="hint">${escapeHtml(event.created_at || '')} · ${escapeHtml(event.step_name || '')}</div></div>`).join('') || '<div class="empty">No events.</div>'}</div>`;
      document.querySelectorAll('[data-run-action]').forEach((button) => button.addEventListener('click', () => runAction(button.dataset.runAction)));
      document.querySelectorAll('[data-review-id]').forEach((button) => button.addEventListener('click', () => decideReview(button.dataset.reviewId, button.dataset.decision)));
      document.querySelectorAll('[data-batch-review]').forEach((button) => button.addEventListener('click', () => batchReview(button.dataset.batchReview)));
      document.querySelectorAll('[data-attempt-diff]').forEach((button) => button.addEventListener('click', showAttemptDiff));
      document.querySelectorAll('[data-review-diff]').forEach((button) => button.addEventListener('click', showReviewDiff));
      document.querySelectorAll('[data-retry-scene]').forEach((button) => button.addEventListener('click', () => retryScene(button.dataset.retryScene)));
      document.querySelectorAll('[data-export]').forEach((button) => button.addEventListener('click', () => window.open(`/api/v1/runs/${encodeURIComponent(state.runId)}/export/${button.dataset.export}`, '_blank')));
      document.querySelectorAll('[data-delivery-package]').forEach((button) => button.addEventListener('click', () => window.open(`/api/v1/runs/${encodeURIComponent(state.runId)}/delivery-package`, '_blank')));
      document.querySelectorAll('[data-view="runs"]').forEach((button) => button.addEventListener('click', () => { setView('runs'); loadRuns(); }));
      document.querySelectorAll('[data-open-materials]').forEach((button) => button.addEventListener('click', () => {
        setView('materials');
        loadMaterials(state.runId);
      }));
      loadEvidenceHighlight();
    }

    async function openRun(runId) {
      try {
        state.runId = runId;
        const payload = await api(`/api/v1/runs/${encodeURIComponent(runId)}`);
        renderRunDetail(payload);
        setView('run-detail');
      } catch (error) { showNotice(error.message, true); }
    }

    async function runAction(action) {
      try {
        await api(`/api/v1/runs/${encodeURIComponent(state.runId)}/${action}`, { method: 'POST' });
        await openRun(state.runId);
        showNotice(`Run action completed: ${action}`);
      } catch (error) { showNotice(error.message, true); }
    }

    async function decideReview(reviewId, decision) {
      const comment = window.prompt('Review comment', '') || '';
      try {
        await api(`/api/v1/reviews/${encodeURIComponent(reviewId)}/${decision}`, {
          method: 'POST', body: JSON.stringify({ reviewer: 'local-operator', comment }),
        });
        await openRun(state.runId);
        await loadProjects();
        showNotice(`Review ${decision} recorded.`);
      } catch (error) { showNotice(error.message, true); }
    }

    async function batchReview(decision) {
      const selected = [...document.querySelectorAll('[data-review-checkbox]:checked')].map((node) => node.dataset.reviewCheckbox);
      if (!selected.length) { showNotice('Select at least one pending review.', true); return; }
      const comment = window.prompt(`Batch ${decision} comment`, '') || '';
      try {
        await api(`/api/v1/runs/${encodeURIComponent(state.runId)}/reviews/batch`, {
          method: 'POST',
          body: JSON.stringify({ reviewer: 'local-operator', decisions: selected.map((review_id) => ({ review_id, decision, comment })) }),
        });
        await openRun(state.runId);
        showNotice(`Batch ${decision} recorded for ${selected.length} review(s).`);
      } catch (error) { showNotice(error.message, true); }
    }

    function renderEvidenceSource(source, highlights) {
      let cursor = 0;
      const pieces = [];
      [...highlights].sort((a, b) => a.source_start - b.source_start).forEach((item) => {
        if (item.source_start < cursor) return;
        pieces.push(escapeHtml(source.slice(cursor, item.source_start)));
        pieces.push(`<mark id="evidence-${escapeHtml(item.evidence_id)}" title="${escapeHtml(item.label)}">${escapeHtml(source.slice(item.source_start, item.source_end))}</mark>`);
        cursor = item.source_end;
      });
      pieces.push(escapeHtml(source.slice(cursor)));
      return pieces.join('');
    }

    async function loadEvidenceHighlight() {
      try {
        const data = await api(`/api/v1/runs/${encodeURIComponent(state.runId)}/source`);
        const node = document.getElementById('evidence-highlight');
        if (node) node.innerHTML = renderEvidenceSource(data.source, data.highlights || []);
      } catch (error) { showNotice(error.message, true); }
    }

    async function showAttemptDiff() {
      const left = document.getElementById('attempt-left')?.value;
      const right = document.getElementById('attempt-right')?.value;
      if (!left || !right) return;
      try {
        const data = await api(`/api/v1/runs/${encodeURIComponent(state.runId)}/attempt-diff?left_attempt_id=${encodeURIComponent(left)}&right_attempt_id=${encodeURIComponent(right)}`);
        document.getElementById('attempt-diff').innerHTML = `<strong>Attempt Diff</strong><pre>${escapeHtml(JSON.stringify({ input: data.input_diff, output: data.output_diff }, null, 2))}</pre>`;
      } catch (error) { showNotice(error.message, true); }
    }

    async function showReviewDiff() {
      try {
        const data = await api(`/api/v1/runs/${encodeURIComponent(state.runId)}/review-diff`);
        document.getElementById('review-diff').innerHTML = `<strong>Review Diff</strong><pre>${escapeHtml(JSON.stringify(data.scenes, null, 2))}</pre>`;
      } catch (error) { showNotice(error.message, true); }
    }

    async function retryScene(sceneId) {
      try {
        await api(`/api/v1/runs/${encodeURIComponent(state.runId)}/retry`, {
          method: 'POST', body: JSON.stringify({ scene_ids: [sceneId] }),
        });
        await openRun(state.runId);
        showNotice(`Scene ${sceneId} retry started.`);
      } catch (error) { showNotice(error.message, true); }
    }

    async function loadInbox() {
      try {
        const data = await api('/api/v1/error-inbox');
        const node = document.getElementById('inbox-list');
        if (!data.items.length) { node.innerHTML = '<div class="empty">No pending operator items.</div>'; return; }
        node.innerHTML = `<div class="scroll"><table><thead><tr><th>Kind</th><th>Item</th><th>Run</th><th>Status</th><th>Code</th><th>Created</th></tr></thead><tbody>${data.items.map((item) => `<tr><td>${escapeHtml(item.kind)}</td><td>${escapeHtml(item.item_id)}</td><td><button data-run-id="${escapeHtml(item.run_id)}">${escapeHtml(item.run_id)}</button></td><td>${statusPill(item.status)}</td><td>${escapeHtml(item.error_code || '')}</td><td>${escapeHtml(item.created_at || '')}</td></tr>`).join('')}</tbody></table></div>`;
        node.querySelectorAll('[data-run-id]').forEach((button) => button.addEventListener('click', () => openRun(button.dataset.runId)));
      } catch (error) { showNotice(error.message, true); }
    }

    document.querySelectorAll('nav button[data-view]').forEach((button) => button.addEventListener('click', async () => {
      setView(button.dataset.view);
      if (button.dataset.view === 'runs') await loadRuns();
      if (button.dataset.view === 'materials') await loadMaterials(state.runId);
      if (button.dataset.view === 'inbox') await loadInbox();
    }));
    document.getElementById('preview-form').addEventListener('submit', createPreview);
    document.getElementById('refresh-projects').addEventListener('click', loadProjects);
    document.getElementById('refresh-runs').addEventListener('click', loadRuns);
    document.getElementById('refresh-materials').addEventListener('click', () => loadMaterials(state.runId));
    document.getElementById('refresh-inbox').addEventListener('click', loadInbox);
    document.getElementById('load-materials').addEventListener('click', () => loadMaterials());
    document.getElementById('materials-scene-filter').addEventListener('change', (event) => {
      state.materialsSceneId = event.target.value;
      renderMaterialsTables();
    });
    document.getElementById('back-to-runs').addEventListener('click', () => { setView('runs'); loadRuns(); });
    document.getElementById('new-project').addEventListener('click', () => {
      state.preview = null; state.scriptVersionId = null;
      document.getElementById('preview-form').reset();
      document.getElementById('workspace-id').value = 'default-workspace';
      document.getElementById('script-title').value = 'Untitled';
      document.getElementById('preview-result').innerHTML = '<div class="empty">Preview scenes will appear here.</div>';
      setView('scripts');
    });
    loadProjects();
  </script>
</body>
</html>"""


def dashboard_html() -> str:
    return _DASHBOARD_HTML
