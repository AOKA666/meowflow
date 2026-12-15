const state = {
  presets: [],
  styles: [],
  ideas: [],
  manualMode: false,
  projects: [],
  settings: null,
  audioLib: null,
  currentProjectId: null,
  renderedEditorPid: null,
  shotSigs: {},
  lastVideoKey: "",
  pollTimer: null,
};

const $ = (id) => document.getElementById(id);

function showToast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.remove("show"), 2600);
}

async function api(url, opts = {}) {
  const res = await fetch(url, opts);
  if (!res.ok) {
    let detail = "";
    try {
      const j = await res.json();
      detail = j.detail || JSON.stringify(j);
    } catch {
      detail = await res.text();
    }
    throw new Error(detail || `HTTP ${res.status}`);
  }
  const ct = res.headers.get("content-type") || "";
  return ct.includes("application/json") ? res.json() : res.text();
}

function escapeHtml(str) {
  return (str || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}
function escapeAttr(str) {
  return escapeHtml(str).replace(/"/g, "&quot;");
}

function projectMediaUrl(absPath, projectId, cacheKey = "") {
  if (!absPath) return "";
  const norm = absPath.replace(/\\/g, "/");
  const marker = `/projects/${projectId}/`;
  const idx = norm.indexOf(marker);
  if (idx >= 0) {
    const suffix = cacheKey ? `?v=${encodeURIComponent(cacheKey)}` : "";
    return `/projects-data/${projectId}/${norm.slice(idx + marker.length)}${suffix}`;
  }
  return "";
}

// ---------------- Navigation ----------------

window.switchTab = function switchTab(tab) {
  document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tab}`));
  if (tab === "library") {
    loadCharacters();
    loadStyles();
    if (!state.audioLib) loadAudioLibrary();
  }
  if (tab === "settings") loadSettings();
};

document.querySelectorAll(".nav-btn").forEach((b) => {
  b.addEventListener("click", () => switchTab(b.dataset.tab));
});

document.querySelectorAll(".subtab-btn").forEach((b) => {
  b.addEventListener("click", () => {
    const t = b.dataset.subtab;
    document.querySelectorAll(".subtab-btn").forEach((x) => x.classList.toggle("active", x.dataset.subtab === t));
    document.querySelectorAll(".subtab-panel").forEach((p) => p.classList.toggle("active", p.id === `subtab-${t}`));
    if (t === "audio" && !state.audioLib) loadAudioLibrary();
  });
});

// ---------------- Character Reference Library ----------------

async function loadCharacters() {
  const chars = await api("/api/characters");
  const grid = $("charsGrid");
  if (!grid) return;
  grid.innerHTML = chars
    .map((c) => {
      const refUrl = c.reference_url ? `${c.reference_url}?t=${Date.now()}` : "";
      const photoHtml = refUrl
        ? `<img src="${refUrl}" alt="${escapeAttr(c.name)}" onclick="openImageModal('${escapeAttr(c.name)}', '${refUrl}')" />`
        : `<span>未传参考图</span>`;
      const dlBtn = refUrl
        ? `<a class="btn btn-ghost btn-sm" style="font-size:11.5px; padding:4px 6px;" href="${refUrl}" download="${escapeAttr(c.name)}.png">下载参考图</a>`
        : "";
      return `
      <div class="char-card" data-char-id="${c.id}">
        <div style="display:flex; flex-direction:column; gap:6px;">
          <div class="char-photo">${photoHtml}</div>
          <label class="btn btn-ghost btn-sm" style="cursor:pointer; font-size:11.5px; padding:4px 6px;">
            上传参考图
            <input type="file" accept="image/*" style="display:none;" onchange="uploadCharRef('${c.id}', this)" />
          </label>
          <button type="button" class="btn btn-ghost btn-sm" style="font-size:11.5px; padding:4px 6px;" onclick="genCharPortrait('${c.id}', this)">AI定妆照</button>
          ${dlBtn}
        </div>
        <div class="char-info">
          <div class="char-head">
            <span class="char-name">${escapeHtml(c.name)}</span>
            <label class="check-pill" style="font-size:11.5px;">
              <input type="checkbox" class="c-use-ref" ${c.use_as_ref !== false ? "checked" : ""} onchange="saveCharCard('${c.id}')" />
              <span>生图参考</span>
            </label>
          </div>
          <textarea rows="3" class="c-app" style="font-size:12px; padding:6px 8px;">${escapeHtml(c.appearance_zh)}</textarea>
          <div class="char-btns">
            <button type="button" class="btn btn-primary btn-sm" onclick="saveCharCard('${c.id}')">保存提示词</button>
            <button type="button" class="btn btn-ghost btn-sm" onclick="copyCharPrompt('${c.id}')">复制定妆词</button>
            <button type="button" class="btn btn-danger-text btn-sm" onclick="deleteChar('${c.id}')">删除</button>
          </div>
        </div>
      </div>`;
    })
    .join("");
}

$("addCharBtn").addEventListener("click", async () => {
  const name = $("newCharName").value.trim();
  const app = $("newCharApp").value.trim();
  if (!name) return showToast("请输入角色名称");
  await api("/api/characters", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, appearance_zh: app || name, use_as_ref: true }),
  });
  $("newCharName").value = "";
  $("newCharApp").value = "";
  showToast(`已新增角色「${name}」，可上传参考图或点 AI 定妆照`);
  await loadCharacters();
});

window.saveCharCard = async (cid) => {
  const card = document.querySelector(`.char-card[data-char-id="${cid}"]`);
  if (!card) return;
  await api("/api/characters", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      id: cid,
      appearance_zh: card.querySelector(".c-app").value.trim(),
      use_as_ref: card.querySelector(".c-use-ref").checked,
    }),
  });
  showToast("角色设定已保存");
};

window.copyCharPrompt = async (cid) => {
  const card = document.querySelector(`.char-card[data-char-id="${cid}"]`);
  if (!card) return;
  await navigator.clipboard.writeText(card.querySelector(".c-app").value.trim());
  showToast("✓ 角色定妆照提示词已复制，可直接去外部工具生图后上传");
};

window.uploadCharRef = async (cid, inputEl) => {
  const file = inputEl.files?.[0];
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file);
  await api(`/api/characters/${cid}/upload-ref`, { method: "POST", body: fd });
  showToast("✓ 角色参考图已上传，后续生图将自动保持该角色外貌");
  await loadCharacters();
};

window.genCharPortrait = async (cid, btn) => {
  btn.disabled = true;
  btn.textContent = "生成中...";
  try {
    await api(`/api/characters/${cid}/generate-portrait`, { method: "POST" });
    showToast("✓ 角色定妆参考图已生成并锁定！");
    await loadCharacters();
  } catch (e) {
    showToast(`生成失败：${e.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = "AI定妆照";
  }
};

window.deleteChar = async (cid) => {
  if (!confirm("删除该角色？")) return;
  await api(`/api/characters/${cid}`, { method: "DELETE" });
  showToast("角色已删除");
  await loadCharacters();
};

// ---------------- Presets & Styles ----------------

async function loadPresets() {
  const data = await api("/api/presets");
  state.presets = data.dishes || [];
  const wrap = $("presetDishChips");
  wrap.innerHTML = "";
  state.presets.slice(0, 8).forEach((dish) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "chip";
    btn.textContent = `+ ${dish}`;
    btn.addEventListener("click", () => {
      const box = $("batchDishesInput");
      const lines = box.value.split("\n").map((s) => s.trim()).filter(Boolean);
      if (lines.includes(dish)) {
        box.value = lines.filter((x) => x !== dish).join("\n");
        btn.classList.remove("active");
      } else {
        lines.push(dish);
        box.value = lines.join("\n");
        btn.classList.add("active");
      }
    });
    wrap.appendChild(btn);
  });
}

async function loadStyles() {
  state.styles = await api("/api/styles");
  // Populate studio style selector
  const sel = $("batchStyleSelect");
  const prev = sel.value;
  sel.innerHTML = state.styles
    .map((s) => `<option value="${s.style_id}">风格：${escapeHtml(s.name)}</option>`)
    .join("");
  if (prev && state.styles.some((s) => s.style_id === prev)) sel.value = prev;

  // Populate clean styles grid (NO verbose methodology walls)
  const grid = $("stylesGrid");
  if (!grid) return;
  grid.innerHTML = state.styles
    .map(
      (s) => `
      <div class="style-card">
        <div class="style-head">
          <span class="style-name">${escapeHtml(s.name)}</span>
          <span class="pill ${s.is_builtin ? "pill-green" : "pill-orange"}">${s.is_builtin ? "内置" : "已学习"}</span>
        </div>
        <div class="style-meta">已学习 ${s.sample_count} 条样片 · ${s.aspect_ratio} · 均镜 ${s.avg_shot_sec}s</div>
        <div style="display:flex; justify-content:space-between; align-items:center; margin-top:4px;">
          <button class="btn btn-ghost btn-sm" onclick="useStyle('${s.style_id}')">去创作</button>
          ${s.is_builtin ? "" : `<button class="btn btn-danger-text btn-sm" onclick="deleteStyle('${s.style_id}')">删除</button>`}
        </div>
      </div>`
    )
    .join("");
}

window.useStyle = (styleId) => {
  $("batchStyleSelect").value = styleId;
  switchTab("studio");
  showToast("已切换创作风格");
};

window.deleteStyle = async (styleId) => {
  if (!confirm("删除该学习风格？")) return;
  await api(`/api/styles/${styleId}`, { method: "DELETE" });
  showToast("风格已删除");
  await loadStyles();
};

$("styleVideoFiles").addEventListener("change", () => {
  const files = $("styleVideoFiles").files;
  $("styleFilesLabel").textContent = files.length
    ? `已选择 ${files.length} 条参考视频：${Array.from(files).map((f) => f.name).join("、")}`
    : "点击选择或拖入参考视频（支持多选 .mp4 / .mov）";
});

$("importStyleBtn").addEventListener("click", async () => {
  const name = $("newStyleName").value.trim();
  const files = $("styleVideoFiles").files;
  if (!name) return showToast("请先输入风格名称");
  if (!files.length) return showToast("请至少选择 1 条参考视频");

  const btn = $("importStyleBtn");
  btn.disabled = true;
  $("importStyleStatus").textContent = "正在静默分析视频节奏并保存风格...";
  try {
    const fd = new FormData();
    fd.append("style_name", name);
    fd.append("user_note", $("newStyleNote").value.trim());
    Array.from(files).forEach((f) => fd.append("files", f));
    await api("/api/styles/import", { method: "POST", body: fd });
    $("newStyleName").value = "";
    $("newStyleNote").value = "";
    $("styleVideoFiles").value = "";
    $("styleFilesLabel").textContent = "点击选择或拖入参考视频（支持多选 .mp4 / .mov）";
    $("importStyleStatus").textContent = "";
    showToast(`新风格「${name}」已学习完成，可在创作工坊直接选用！`);
    await loadStyles();
  } catch (e) {
    $("importStyleStatus").textContent = "";
    showToast(`学习失败：${e.message}`);
  } finally {
    btn.disabled = false;
  }
});

// ---------------- Projects & Batch Studio ----------------

function statusPill(status) {
  const map = {
    completed: ["已完成", "pill-green"],
    failed: ["失败", "pill-red"],
    draft: ["仅分镜", "pill-gray"],
    queued: ["排队中", "pill-orange"],
    scripting: ["写分镜", "pill-orange"],
    voicing: ["配音中", "pill-orange"],
    visualizing: ["出画面", "pill-orange"],
    composing: ["合成中", "pill-orange"],
  };
  const [label, cls] = map[status] || [status, "pill-gray"];
  return `<span class="pill ${cls}">${label}</span>`;
}

async function loadProjects() {
  state.projects = await api("/api/projects");
  renderProjectsGrid();
  if (state.currentProjectId) {
    const found = state.projects.find((p) => p.project_id === state.currentProjectId);
    if (found) {
      if (state.renderedEditorPid === found.project_id) {
        // Surgical live update ONLY: ZERO full-DOM rebuild, ZERO flashing!
        patchEditorLive(found);
      } else {
        renderEditor(found);
      }
    }
  }
  const active = state.projects.some((p) =>
    ["queued", "scripting", "voicing", "visualizing", "composing"].includes(p.status)
  );
  if (active && !state.pollTimer) {
    state.pollTimer = setInterval(loadProjects, 2000);
  } else if (!active && state.pollTimer) {
    clearInterval(state.pollTimer);
    state.pollTimer = null;
  }
}

function renderProjectsGrid() {
  $("kpiTotal").textContent = state.projects.length;
  const grid = $("projectsGrid");
  if (!state.projects.length) {
    grid.innerHTML = `<div class="empty-box" style="grid-column:1/-1;">还没有作品，在上方输入菜品或点选推荐题材即可批量生成</div>`;
    return;
  }

  grid.innerHTML = state.projects
    .map((p) => {
      const done = p.status === "completed";
      const videoUrl = p.final_video_path ? projectMediaUrl(p.final_video_path, p.project_id) : "";
      return `
      <div class="proj-card">
        <div class="proj-top">
          <div>
            <div class="proj-title">${escapeHtml(p.title)}</div>
            <div class="proj-meta">${p.shots.length} 镜 · ${p.target_duration_sec}s · ${escapeHtml(p.style_name || "默认风格")}</div>
          </div>
          ${statusPill(p.status)}
        </div>

        <div class="prog-wrap">
          <div class="prog-bar ${done ? "done" : ""}" style="width:${p.progress}%"></div>
        </div>
        <div class="prog-text">
          <span>${escapeHtml(p.current_step)}</span>
          <span>${p.progress}%</span>
        </div>

        <div class="proj-foot">
          <div class="proj-foot-left">
            <button class="btn btn-ghost btn-sm" onclick="openEditor('${p.project_id}')">分镜剪辑</button>
            ${
              done && videoUrl
                ? `<button class="btn btn-primary btn-sm" onclick="openVideoModal('${escapeAttr(p.title)}', '${videoUrl}')">播放成片</button>`
                : `<button class="btn btn-ghost btn-sm" onclick="runPipeline('${p.project_id}')">开始生成</button>`
            }
          </div>
          <button class="btn btn-danger-text btn-sm" onclick="deleteProj('${p.project_id}')">删除</button>
        </div>
      </div>`;
    })
    .join("");
}

// ---------------- Step 1: Brainstorm Ideas -> Step 2: Confirm & Generate ----------------

$("toggleManualModeBtn").addEventListener("click", () => {
  state.manualMode = !state.manualMode;
  $("brainstormPanel").style.display = state.manualMode ? "none" : "block";
  $("manualPanel").style.display = state.manualMode ? "block" : "none";
  $("toggleManualModeBtn").textContent = state.manualMode ? "返回AI想创意" : "手动输入";
});

async function runBrainstorm() {
  const btn = $("brainstormBtn");
  const regenBtn = $("regenIdeasBtn");
  btn.disabled = true;
  if (regenBtn) regenBtn.disabled = true;
  btn.textContent = "思考创意中...";
  try {
    const exclude = state.ideas.map((i) => i.dish).filter(Boolean);
    const res = await api("/api/ideas/brainstorm", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        count: parseInt($("ideaCountSelect").value, 10) || 5,
        topic_hint: $("topicHintInput").value.trim(),
        style_id: $("batchStyleSelect").value || "builtin_orange_cat_cooking",
        exclude_dishes: exclude,
      }),
    });
    state.ideas = res.ideas || [];
    renderIdeasList();
    $("ideasReviewWrap").style.display = "block";
    showToast(`已生成 ${state.ideas.length} 条创意，确认勾选后即可批量生成`);
  } catch (e) {
    showToast(`创意生成失败：${e.message}`);
  } finally {
    btn.disabled = false;
    if (regenBtn) regenBtn.disabled = false;
    btn.textContent = "✨ 帮我想创意";
  }
}

function updateConfirmBtnLabel() {
  const selectedCount = state.ideas.filter((i) => i.selected && i.dish.trim()).length;
  const btn = $("confirmBatchBtn");
  if (btn) {
    btn.textContent = selectedCount > 0 ? `✓ 确认已选（${selectedCount} 条）并批量生成` : "请至少勾选 1 条创意";
    btn.disabled = selectedCount === 0;
  }
}

function renderIdeasList() {
  const list = $("ideasList");
  if (!state.ideas.length) {
    $("ideasReviewWrap").style.display = "none";
    return;
  }
  list.innerHTML = state.ideas
    .map(
      (it, idx) => `
      <div class="idea-card ${it.selected ? "selected" : "unselected"}" data-idx="${idx}">
        <div class="idea-top">
          <input type="checkbox" class="idea-check" ${it.selected ? "checked" : ""} onchange="toggleIdea(${idx}, this.checked)" />
          <input type="text" class="idea-dish-input" value="${escapeAttr(it.dish)}" placeholder="菜品/主题" oninput="editIdea(${idx}, 'dish', this.value)" />
          <input type="text" class="idea-title-input" value="${escapeAttr(it.title)}" placeholder="吸睛标题" oninput="editIdea(${idx}, 'title', this.value)" />
          <button type="button" class="btn btn-danger-text btn-sm" onclick="removeIdea(${idx})" title="移除">移除</button>
        </div>
        <div class="idea-beats">
          <div class="idea-beat-field">
            <label>开场钩子</label>
            <input type="text" value="${escapeAttr(it.hook)}" oninput="editIdea(${idx}, 'hook', this.value)" />
          </div>
          <div class="idea-beat-field">
            <label>中段翻车笑点</label>
            <input type="text" value="${escapeAttr(it.conflict)}" oninput="editIdea(${idx}, 'conflict', this.value)" />
          </div>
          <div class="idea-beat-field">
            <label>神反转结局</label>
            <input type="text" value="${escapeAttr(it.ending)}" oninput="editIdea(${idx}, 'ending', this.value)" />
          </div>
        </div>
      </div>`
    )
    .join("");
  updateConfirmBtnLabel();
}

window.toggleIdea = (idx, checked) => {
  if (!state.ideas[idx]) return;
  state.ideas[idx].selected = checked;
  const card = document.querySelector(`.idea-card[data-idx="${idx}"]`);
  if (card) {
    card.classList.toggle("selected", checked);
    card.classList.toggle("unselected", !checked);
  }
  updateConfirmBtnLabel();
};

window.editIdea = (idx, field, val) => {
  if (!state.ideas[idx]) return;
  state.ideas[idx][field] = val;
  if (field === "dish") updateConfirmBtnLabel();
};

window.removeIdea = (idx) => {
  state.ideas.splice(idx, 1);
  renderIdeasList();
};

$("brainstormBtn").addEventListener("click", runBrainstorm);
$("regenIdeasBtn").addEventListener("click", runBrainstorm);
$("topicHintInput").addEventListener("keydown", (ev) => {
  if (ev.key === "Enter") {
    ev.preventDefault();
    runBrainstorm();
  }
});

$("addBlankIdeaBtn").addEventListener("click", () => {
  state.ideas.push({
    idea_id: `custom_${Date.now()}`,
    dish: "",
    title: "",
    hook: "",
    conflict: "",
    ending: "",
    selected: true,
  });
  renderIdeasList();
});

$("confirmBatchBtn").addEventListener("click", async () => {
  const confirmed = state.ideas.filter((i) => i.selected && i.dish.trim());
  if (!confirmed.length) return showToast("请至少勾选 1 条有效创意");

  const btn = $("confirmBatchBtn");
  btn.disabled = true;
  btn.textContent = "正在按已选创意启动批量生成...";
  try {
    const res = await api("/api/projects/batch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ideas: confirmed,
        style_id: $("batchStyleSelect").value || "builtin_orange_cat_cooking",
        auto_run: $("chkAutoRun").checked,
        shot_count: parseInt($("batchShotCount").value, 10),
        use_llm: true,
        include_cat_litter_scoop: $("chkCatScoop").checked,
        include_maotai_prop: $("chkCatScoop").checked,
      }),
    });
    // Clear confirmed ideas after launching so workspace stays super clean
    state.ideas = [];
    renderIdeasList();
    showToast(`✓ 已确认并启动 ${res.count} 条视频批量生产！`);
    await loadProjects();
  } catch (e) {
    showToast(`批量启动失败：${e.message}`);
  } finally {
    btn.disabled = false;
    updateConfirmBtnLabel();
  }
});

$("launchBatchBtn").addEventListener("click", async () => {
  const dishes = $("batchDishesInput")
    .value.split("\n")
    .map((s) => s.trim())
    .filter(Boolean);
  if (!dishes.length) return showToast("请输入至少一个主题或点选菜品");

  const btn = $("launchBatchBtn");
  btn.disabled = true;
  btn.textContent = "生成中...";
  try {
    const res = await api("/api/projects/batch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        dishes,
        style_id: $("batchStyleSelect").value || "builtin_orange_cat_cooking",
        auto_run: $("chkManualAutoRun").checked,
        shot_count: parseInt($("batchShotCount").value, 10),
        use_llm: true,
        include_cat_litter_scoop: true,
        include_maotai_prop: true,
      }),
    });
    $("batchDishesInput").value = "";
    document.querySelectorAll(".chip.active").forEach((c) => c.classList.remove("active"));
    showToast(`已创建 ${res.count} 条视频任务`);
    await loadProjects();
  } catch (e) {
    showToast(`创建失败：${e.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = "直接批量生成";
  }
});

$("refreshProjectsBtn").addEventListener("click", loadProjects);

window.runPipeline = async (pid) => {
  await api(`/api/projects/${pid}/run`, { method: "POST" });
  showToast("已加入自动化队列");
  await loadProjects();
};

window.deleteProj = async (pid) => {
  if (!confirm("确认删除该作品？")) return;
  await api(`/api/projects/${pid}`, { method: "DELETE" });
  if (state.currentProjectId === pid) {
    state.currentProjectId = null;
    $("sbWorkspace").style.display = "none";
    $("sbEmptyState").style.display = "block";
  }
  showToast("已删除");
  await loadProjects();
};

window.openVideoModal = (title, url) => {
  $("modalTitle").textContent = title;
  $("modalVideo").src = url;
  $("videoModal").style.display = "flex";
};
window.closeVideoModal = () => {
  $("modalVideo").pause();
  $("videoModal").style.display = "none";
};

window.openImageModal = (title, url) => {
  $("imgModalTitle").textContent = title;
  $("imgModalEl").src = url;
  const dl = $("imgModalDownload");
  if (dl) {
    dl.href = url;
    dl.download = `${(title || "image").replace(/[\\/:*?"<>|]/g, "_")}.png`;
  }
  $("imageModal").style.display = "flex";
};
window.closeImageModal = () => {
  $("imageModal").style.display = "none";
};

// ---------------- Storyboard Editor (Zero-Flicker Surgical Rendering) ----------------

function shotSignature(s, updatedAt) {
  return `${s.status}|${s.image_path || ""}|${s.video_path || ""}|${s.mixed_audio_path || ""}|${s.error_message || ""}`;
}

function updateLiveBanner(proj) {
  const banner = $("editorLiveBanner");
  const active = ["queued", "scripting", "voicing", "visualizing", "composing"].includes(proj.status);
  const logs = proj.logs || [];
  const lastLog = logs.length ? logs[logs.length - 1] : "";

  if (active || proj.status === "failed" || (proj.current_step && proj.current_step.includes("等待审图"))) {
    banner.style.display = "flex";
    banner.classList.toggle("done", !active && proj.status !== "failed");
    $("liveStepText").textContent = proj.current_step || "处理中...";
    $("livePctText").textContent = `${proj.progress}%`;
    $("liveProgBar").style.width = `${proj.progress}%`;
    $("liveProgBar").classList.toggle("done", !active && proj.status !== "failed");
    $("liveLogText").textContent = lastLog;
  } else {
    banner.style.display = "none";
  }
}

function updateGallerySummary(proj) {
  const realImgs = proj.shots.filter((s) => s.image_path && (s.image_path.includes("_keyframe") || s.image_path.includes("_custom"))).length;
  const realVids = proj.shots.filter((s) => Boolean(s.video_path)).length;
  const el = $("gallerySummary");
  if (el) {
    el.textContent = `真实首帧图 ${realImgs}/${proj.shots.length} · 真实视频 ${realVids}/${proj.shots.length}（点击分镜图可放大，单张不满意点「重画首帧」）`;
  }
}

function buildShotThumbHtml(s, projectId, bustKey) {
  const imgUrl = s.image_path ? projectMediaUrl(s.image_path, projectId, bustKey) : "";
  const vidUrl = s.video_path ? projectMediaUrl(s.video_path, projectId, bustKey) : "";
  if (s.status === "generating") {
    return `<span style="color:#fdba74;">⏳ 生成中...</span>`;
  }
  if (vidUrl) {
    return `<video src="${vidUrl}" muted loop autoplay playsinline onclick="openVideoModal('#${s.shot_id} ${escapeAttr(s.title)}', '${vidUrl}')"></video>`;
  }
  if (imgUrl) {
    return `<img src="${imgUrl}" alt="shot ${s.shot_id}" onclick="openImageModal('#${s.shot_id} ${escapeAttr(s.title)}', '${imgUrl}')" />`;
  }
  return `待生成`;
}

function buildMediaBadgeHtml(s) {
  const isRealImg = s.image_path && (s.image_path.includes("_custom") || s.image_path.includes("_keyframe"));
  if (s.status === "generating") return `<span class="pill pill-orange">生成中...</span>`;
  if (s.video_path) return `<span class="pill pill-green">视频已就绪</span>`;
  if (isRealImg) return `<span class="pill pill-orange">首帧图已就绪</span>`;
  return `<span class="pill pill-gray">分镜卡</span>`;
}

function patchEditorLive(proj) {
  $("sbProjectMeta").textContent = `${proj.shots.length} 镜 · ${proj.target_duration_sec}s · ${proj.current_step}`;
  updateLiveBanner(proj);
  updateGallerySummary(proj);

  proj.shots.forEach((s) => {
    const sig = shotSignature(s, proj.updated_at);
    if (state.shotSigs[s.shot_id] !== sig) {
      state.shotSigs[s.shot_id] = sig;
      const card = document.querySelector(`.shot-card[data-shot-id="${s.shot_id}"]`);
      if (card) {
        const bust = `${Date.now()}_${s.shot_id}`;
        const thumb = card.querySelector(".shot-thumb");
        if (thumb) thumb.innerHTML = buildShotThumbHtml(s, proj.project_id, bust);
        const badgeSlot = card.querySelector(".shot-badge-slot");
        if (badgeSlot) badgeSlot.innerHTML = buildMediaBadgeHtml(s);
        const errSlot = card.querySelector(".shot-err-slot");
        if (errSlot) errSlot.innerHTML = s.error_message ? `<div class="shot-err-line">${escapeHtml(s.error_message)}</div>` : "";
      }
    }
  });

  const vidKey = `${proj.status}|${proj.final_video_path || ""}|${proj.status === "completed" ? proj.updated_at : ""}`;
  if (proj.status === "completed" && vidKey !== state.lastVideoKey) {
    state.lastVideoKey = vidKey;
    updatePreviewVideo(proj);
  }
}

function updatePreviewVideo(proj) {
  const vBox = $("sbVideoContainer");
  const dlBox = $("sbDownloadActions");
  if (proj.final_video_path) {
    const vUrl = projectMediaUrl(proj.final_video_path, proj.project_id, proj.updated_at);
    vBox.innerHTML = `<video src="${vUrl}" controls playsinline></video>`;
    dlBox.innerHTML = `
      <a class="btn btn-primary btn-sm" href="${vUrl}" download="${escapeAttr(proj.title)}.mp4">下载成片</a>
      <a class="btn btn-ghost btn-sm" href="/api/projects/${proj.project_id}/prompt-pack" target="_blank">提示词包</a>
    `;
  } else {
    vBox.innerHTML = `<span class="muted">等待合成预览</span>`;
    dlBox.innerHTML = "";
  }
}

window.openEditor = async (pid) => {
  state.currentProjectId = pid;
  state.renderedEditorPid = null;
  const proj = await api(`/api/projects/${pid}`);
  renderEditor(proj);
  switchTab("editor");
};

function renderEditor(proj) {
  state.renderedEditorPid = proj.project_id;
  state.shotSigs = {};
  proj.shots.forEach((s) => {
    state.shotSigs[s.shot_id] = shotSignature(s, proj.updated_at);
  });

  $("sbEmptyState").style.display = "none";
  $("sbWorkspace").style.display = "block";
  $("sbProjectTitle").textContent = proj.title;
  $("sbProjectMeta").textContent = `${proj.shots.length} 镜 · ${proj.target_duration_sec}s · ${proj.current_step}`;
  $("sbCoverTitle").textContent = proj.cover_title || "";
  $("sbDouyinCaption").textContent = proj.douyin_caption || "";

  updateLiveBanner(proj);
  updateGallerySummary(proj);
  state.lastVideoKey = `${proj.status}|${proj.final_video_path || ""}|${proj.updated_at}`;
  updatePreviewVideo(proj);

  const renderBust = Date.now();
  $("shotsList").innerHTML = proj.shots
    .map((s) => {
      const mixUrl = s.mixed_audio_path ? projectMediaUrl(s.mixed_audio_path, proj.project_id, renderBust) : "";
      const thumb = buildShotThumbHtml(s, proj.project_id, renderBust);
      const mediaBadge = buildMediaBadgeHtml(s);

      return `
      <div class="shot-card" data-shot-id="${s.shot_id}">
        <div class="shot-left">
          <div class="shot-thumb" title="点击查看大图">${thumb}</div>
          <button class="btn btn-ghost btn-sm" onclick="regenShotImageOnly('${proj.project_id}', ${s.shot_id})">重画首帧</button>
          <label class="btn btn-ghost btn-sm" style="cursor:pointer;">
            替换素材
            <input type="file" accept="video/*,image/*" style="display:none;" onchange="uploadShotMedia('${proj.project_id}', ${s.shot_id}, this)" />
          </label>
        </div>

        <div>
          <div class="shot-head">
            <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
              <span class="shot-num">#${String(s.shot_id).padStart(2, "0")}</span>
              <span class="shot-title">${escapeHtml(s.title)}</span>
              <span class="shot-badge-slot">${mediaBadge}</span>
            </div>
            <div style="display:flex; gap:6px; align-items:center;">
              <input type="number" step="0.5" min="2" max="15" value="${s.duration_sec}" class="f-dur" style="width:62px; padding:4px 6px;" title="秒" />
              <button class="btn btn-primary btn-sm" onclick="saveShot('${proj.project_id}', ${s.shot_id})">保存</button>
            </div>
          </div>
          <div class="shot-err-slot">${s.error_message ? `<div class="shot-err-line">${escapeHtml(s.error_message)}</div>` : ""}</div>

          <div class="shot-fields">
            <div>
              <span class="mini-label">配音台词（留空=哑剧）</span>
              <input type="text" class="f-dialogue" value="${escapeAttr(s.dialogue)}" placeholder="如：有完没完？" />
            </div>
            <div>
              <span class="mini-label">音色</span>
              <select class="f-speaker">
                <option value="orange_cat" ${s.speaker === "orange_cat" ? "selected" : ""}>胖橘</option>
                <option value="silver_cat" ${s.speaker === "silver_cat" ? "selected" : ""}>银渐层</option>
                <option value="rooster" ${s.speaker === "rooster" ? "selected" : ""}>大公鸡</option>
                <option value="narrator" ${s.speaker === "narrator" ? "selected" : ""}>旁白</option>
              </select>
            </div>
            <div>
              <span class="mini-label">花字字幕</span>
              <input type="text" class="f-sub" value="${escapeAttr(s.subtitle_text)}" placeholder="2-6字花字" />
            </div>
          </div>

          <details class="prompt-details">
            <summary>展开生图 / 生视频 Prompt 与音效设置</summary>
            <div class="prompt-grid">
              <div>
                <span class="mini-label">首帧生图 Prompt <a href="javascript:void(0)" onclick="copyCardField(this, '.f-img-zh')" style="color:var(--accent); margin-left:6px;">复制</a></span>
                <textarea rows="3" class="f-img-zh">${escapeHtml(s.image_prompt_zh)}</textarea>
              </div>
              <div>
                <span class="mini-label">图生视频 Prompt <a href="javascript:void(0)" onclick="copyCardField(this, '.f-vid-zh')" style="color:var(--accent); margin-left:6px;">复制</a></span>
                <textarea rows="3" class="f-vid-zh">${escapeHtml(s.video_prompt_zh)}</textarea>
              </div>
            </div>
            <div class="form-row-2" style="margin-top:8px;">
              <div>
                <span class="mini-label">BGM 情绪</span>
                <select class="f-bgm">
                  <option value="chase" ${s.bgm_mood === "chase" ? "selected" : ""}>追逐急鼓</option>
                  <option value="comedy" ${s.bgm_mood === "comedy" ? "selected" : ""}>轻快搞笑</option>
                  <option value="asmr_cook" ${s.bgm_mood === "asmr_cook" ? "selected" : ""}>做饭治愈</option>
                  <option value="awkward" ${s.bgm_mood === "awkward" ? "selected" : ""}>社死萨克斯</option>
                  <option value="dramatic_cry" ${s.bgm_mood === "dramatic_cry" ? "selected" : ""}>痛哭反转</option>
                  <option value="fashion_runway" ${s.bgm_mood === "fashion_runway" ? "selected" : ""}>时尚走秀</option>
                  <option value="none" ${s.bgm_mood === "none" ? "selected" : ""}>无 BGM</option>
                </select>
              </div>
              <div>
                <span class="mini-label">音效标签（逗号分隔）</span>
                <input type="text" class="f-sfx" value="${escapeAttr((s.sfx_tags || []).join(", "))}" />
              </div>
            </div>
          </details>

          <div class="shot-foot">
            <label class="check-pill" style="font-size:12px;">
              <input type="checkbox" class="f-aivid" ${s.use_ai_video ? "checked" : ""} />
              <span>该镜用 AI 视频（取消则仅生图+运镜更省钱）</span>
            </label>
            ${mixUrl ? `<audio src="${mixUrl}" controls style="height:28px; width:220px;"></audio>` : ""}
          </div>
        </div>
      </div>`;
    })
    .join("");
}

window.copyCardField = async (linkEl, selector) => {
  const card = linkEl.closest(".shot-card");
  await navigator.clipboard.writeText(card.querySelector(selector).value);
  showToast("已复制 Prompt");
};

function readShotPayload(card) {
  return {
    duration_sec: parseFloat(card.querySelector(".f-dur").value) || 5.0,
    dialogue: card.querySelector(".f-dialogue").value,
    speaker: card.querySelector(".f-speaker").value,
    subtitle_text: card.querySelector(".f-sub").value,
    bgm_mood: card.querySelector(".f-bgm").value,
    sfx_tags: card.querySelector(".f-sfx").value.split(",").map((x) => x.trim()).filter(Boolean),
    image_prompt_zh: card.querySelector(".f-img-zh").value,
    video_prompt_zh: card.querySelector(".f-vid-zh").value,
    use_ai_video: card.querySelector(".f-aivid").checked,
  };
}

async function saveShotSilent(pid, shotId) {
  const card = document.querySelector(`.shot-card[data-shot-id="${shotId}"]`);
  if (!card) return null;
  return api(`/api/projects/${pid}/shots/${shotId}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(readShotPayload(card)),
  });
}

async function saveAllShotsSilent(pid) {
  const cards = Array.from(document.querySelectorAll(".shot-card[data-shot-id]"));
  for (const card of cards) {
    const sid = parseInt(card.dataset.shotId, 10);
    if (sid) await saveShotSilent(pid, sid);
  }
}

window.saveShot = async (pid, shotId) => {
  const proj = await saveShotSilent(pid, shotId);
  if (proj) patchEditorLive(proj);
  showToast(`镜头 #${shotId} 已保存`);
};

window.regenShot = async (pid, shotId) => {
  showToast(`正在重生成镜头 #${shotId}...`);
  const proj = await api(`/api/projects/${pid}/shots/${shotId}/regenerate?audio=true&visual=true`, { method: "POST" });
  renderEditor(proj);
  showToast(`镜头 #${shotId} 已更新`);
};

window.uploadShotMedia = async (pid, shotId, inputEl) => {
  const file = inputEl.files?.[0];
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file);
  const res = await api(`/api/projects/${pid}/shots/${shotId}/upload`, { method: "POST", body: fd });
  renderEditor(res.project);
  showToast(`镜头 #${shotId} 素材已替换`);
};

// Two-Stage Editor Toolbar Handlers
$("copyImagePromptsBtn").addEventListener("click", async () => {
  if (!state.currentProjectId) return;
  try {
    await saveAllShotsSilent(state.currentProjectId);
    const txt = await api(`/api/projects/${state.currentProjectId}/prompts/images`);
    await navigator.clipboard.writeText(txt);
    showToast("✓ 已同步最新修改并复制【定妆参考图 + 全部生图 Prompt】");
  } catch (e) {
    showToast(`复制失败：${e.message}`);
  }
});

$("copyVideoPromptsBtn").addEventListener("click", async () => {
  if (!state.currentProjectId) return;
  try {
    await saveAllShotsSilent(state.currentProjectId);
    const txt = await api(`/api/projects/${state.currentProjectId}/prompts/videos`);
    await navigator.clipboard.writeText(txt);
    showToast("✓ 已同步最新修改并复制【全部图生视频纯动作 Prompt】");
  } catch (e) {
    showToast(`复制失败：${e.message}`);
  }
});

async function handleBatchMediaUpload(inputEl, kindLabel) {
  if (!state.currentProjectId) return;
  const files = inputEl.files;
  if (!files || !files.length) return;
  const fd = new FormData();
  fd.append("start_shot", "1");
  Array.from(files).forEach((f) => fd.append("files", f));
  showToast(`正在按顺序批量导入 ${files.length} 个${kindLabel}...`);
  try {
    const res = await api(`/api/projects/${state.currentProjectId}/batch-upload-media`, {
      method: "POST",
      body: fd,
    });
    renderEditor(res.project);
    showToast(`✓ 已按顺序填充 ${res.count} 个镜头的${kindLabel}！`);
  } catch (e) {
    showToast(`批量导入失败：${e.message}`);
  } finally {
    inputEl.value = "";
  }
}

$("batchUploadImagesInput").addEventListener("change", (e) => handleBatchMediaUpload(e.target, "首帧图"));
$("batchUploadVideosInput").addEventListener("change", (e) => handleBatchMediaUpload(e.target, "视频素材"));

window.regenShotImageOnly = async (pid, shotId) => {
  const card = document.querySelector(`.shot-card[data-shot-id="${shotId}"]`);
  if (card) {
    const thumb = card.querySelector(".shot-thumb");
    if (thumb) thumb.innerHTML = `<span style="color:#fdba74;">⏳ 重画中...</span>`;
  }
  showToast(`正在按最新提示词重画镜头 #${shotId} 的首帧图...`);
  try {
    // Always persist the user's latest prompt edits from the right-side textarea before regenerating!
    await saveShotSilent(pid, shotId);
    const proj = await api(`/api/projects/${pid}/shots/${shotId}/regenerate-image`, { method: "POST" });
    delete state.shotSigs[shotId];
    patchEditorLive(proj);
    showToast(`✓ 镜头 #${shotId} 已按最新提示词重画完成`);
  } catch (e) {
    showToast(`重画失败：${e.message}`);
  }
};

$("apiGenImagesTopBtn").addEventListener("click", async () => {
  if (!state.currentProjectId) return;
  try {
    await saveAllShotsSilent(state.currentProjectId);
    await api(`/api/projects/${state.currentProjectId}/generate-images?force=true`, { method: "POST" });
    showToast("已同步所有提示词修改并开始批量生首帧图（先审图，不扣视频费）");
    await loadProjects();
  } catch (e) {
    showToast(`启动生图失败：${e.message}`);
  }
});

$("apiGenVideosTopBtn").addEventListener("click", async () => {
  if (!state.currentProjectId) return;
  if (!confirm("确认所有首帧图已检查无误，开始调用图生视频 API 并合成成片？")) return;
  try {
    await saveAllShotsSilent(state.currentProjectId);
    await api(`/api/projects/${state.currentProjectId}/generate-videos?auto_compose=true`, { method: "POST" });
    showToast("已同步所有视频提示词修改并启动批量图生视频与合成");
    await loadProjects();
  } catch (e) {
    showToast(`启动图生视频失败：${e.message}`);
  }
});

$("sbRecomposeBtn").addEventListener("click", async () => {
  if (!state.currentProjectId) return;
  const btn = $("sbRecomposeBtn");
  btn.disabled = true;
  btn.textContent = "合成中...";
  try {
    const proj = await api(`/api/projects/${state.currentProjectId}/compose`, { method: "POST" });
    renderEditor(proj);
    await loadProjects();
    showToast("成片已合成！");
  } catch (e) {
    showToast(`合成失败：${e.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = "合成 9:16 成片";
  }
});

// ---------------- Audio Library ----------------

async function loadAudioLibrary() {
  state.audioLib = await api("/api/audio/library");
  $("bgmGrid").innerHTML = state.audioLib.bgm
    .map(
      (b) => `
      <div class="audio-tile">
        <div class="audio-tile-top">
          <span>${escapeHtml(b.name)}</span>
          <span class="pill ${b.is_custom ? "pill-green" : "pill-gray"}">${b.is_custom ? "自定义" : "内置"}</span>
        </div>
        <div class="audio-tile-btns">
          <button class="btn btn-ghost btn-sm" onclick="playSound('${b.url}')">试听</button>
          <label class="btn btn-ghost btn-sm" style="cursor:pointer;">
            替换
            <input type="file" accept="audio/*" style="display:none;" onchange="uploadAudio('bgm','${b.mood}',this)" />
          </label>
        </div>
      </div>`
    )
    .join("");
  renderSfxList("");
}

function renderSfxList(keyword) {
  const kw = (keyword || "").trim().toLowerCase();
  const list = (state.audioLib?.sfx || []).filter(
    (s) => !kw || s.name.toLowerCase().includes(kw) || s.tag.toLowerCase().includes(kw)
  );
  $("sfxGrid").innerHTML = list
    .map(
      (s) => `
      <div class="audio-tile">
        <div class="audio-tile-top">
          <span>${escapeHtml(s.name)}</span>
          <span class="pill ${s.is_custom ? "pill-green" : "pill-gray"}">${s.is_custom ? "已替换" : "内置"}</span>
        </div>
        <div class="audio-tile-sub">${s.tag}</div>
        <div class="audio-tile-btns">
          <button class="btn btn-ghost btn-sm" onclick="playSound('${s.url}')">试听</button>
          <label class="btn btn-ghost btn-sm" style="cursor:pointer;">
            上传真实音效
            <input type="file" accept="audio/*" style="display:none;" onchange="uploadAudio('sfx','${s.tag}',this)" />
          </label>
        </div>
      </div>`
    )
    .join("");
}

$("sfxSearch").addEventListener("input", (e) => renderSfxList(e.target.value));

let activeAudio = null;
window.playSound = (url) => {
  if (activeAudio) activeAudio.pause();
  activeAudio = new Audio(`${url}?t=${Date.now()}`);
  activeAudio.play();
};

window.uploadAudio = async (kind, tag, inputEl) => {
  const file = inputEl.files?.[0];
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file);
  await api(`/api/audio/upload/${kind}/${tag}`, { method: "POST", body: fd });
  showToast("音效已替换并持久化保存");
  await loadAudioLibrary();
};

$("ttsTestBtn").addEventListener("click", async () => {
  const text = $("ttsTestText").value.trim();
  if (!text) return;
  try {
    const res = await api("/api/audio/tts-preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, speaker: $("ttsTestSpeaker").value }),
    });
    const audio = $("ttsPreviewAudio");
    audio.src = `${res.url}?t=${Date.now()}`;
    audio.style.display = "block";
    audio.play();
  } catch (e) {
    showToast(`试听失败：${e.message}`);
  }
});

// ---------------- Persistent API Settings ----------------

function applySettingsUI(s) {
  state.settings = s;
  $("setLlmProvider").value = s.llm_provider;
  $("setLlmBaseUrl").value = s.llm_base_url || "";
  $("setLlmModel").value = s.llm_model || "";

  $("setImageProvider").value = s.image_provider || "openai_relay";
  $("setUseCharRefs").checked = s.use_character_refs !== false;
  $("setRelayBaseUrl").value = s.relay_base_url || "https://zapi.deuo.top/v1";
  $("setRelayModel").value = s.relay_model || "gpt-6.1-sol";
  $("setRelayWireApi").value = s.relay_wire_api || "responses";
  $("setRelayHeaders").value = s.relay_extra_headers_json || '{"x-openai-actor-authorization": "local-image-extension"}';

  $("setVideoProvider").value = s.video_provider || "volc_seedance";
  $("setLowCostHybrid").checked = Boolean(s.low_cost_hybrid_mode);
  $("setSeedanceBaseUrl").value = s.seedance_base_url || "https://ark.cn-beijing.volces.com/api/v3";
  $("setSeedanceModel").value = s.seedance_model || "doubao-seedance-2-5-flash";
  $("setSeedanceRes").value = s.seedance_resolution || "720p";
  $("setSeedanceAudio").checked = Boolean(s.seedance_generate_audio);
  $("setDashscopeT2i").value = s.dashscope_t2i_model || "wanx2.1-t2i-turbo";
  $("setDashscopeI2v").value = s.dashscope_i2v_model || "wan2.6-i2v-flash";
  $("setWebhookUrl").value = s.custom_webhook_url || "";
  $("setTtsProvider").value = s.tts_provider;
  $("setVoiceVol").value = s.voice_volume;
  $("setSfxVol").value = s.sfx_volume;
  $("setBgmVol").value = s.bgm_volume;
  $("setBurnSubs").checked = Boolean(s.burn_subtitles);
  $("setExportJianying").checked = Boolean(s.auto_export_jianying);

  const st = s.saved_status || {};
  const keyMap = [
    ["llm_api_key", "setLlmKey", "badge-llm_api_key"],
    ["relay_api_key", "setRelayKey", "badge-relay_api_key"],
    ["seedance_api_key", "setSeedanceKey", "badge-seedance_api_key"],
    ["dashscope_api_key", "setDashscopeKey", "badge-dashscope_api_key"],
    ["kling_access_key", "setKlingAk", "badge-kling_access_key"],
    ["kling_secret_key", "setKlingSk", null],
    ["siliconflow_api_key", "setSiliconKey", null],
  ];

  keyMap.forEach(([field, inputId, badgeId]) => {
    const info = st[field] || { saved: false, masked: "" };
    const input = $(inputId);
    if (input) {
      input.value = "";
      input.placeholder = info.saved ? `已保存（${info.masked}）· 留空保持不变` : "未填写，输入后点击保存";
    }
    if (badgeId && $(badgeId)) {
      const b = $(badgeId);
      if (info.saved) {
        b.textContent = `✓ 已保存 (${info.masked})`;
        b.classList.add("ok");
      } else {
        b.textContent = "未配置";
        b.classList.remove("ok");
      }
    }
  });

  if (s.last_saved_at) {
    $("lastSavedLabel").textContent = `✓ 配置已持久化保存在本地（上次保存：${s.last_saved_at}），刷新或重启无需重填`;
  }

  const imgNames = {
    openai_relay: "中转站生图",
    dashscope_wanx: "万相生图",
    siliconflow_image: "硅基生图",
    custom_webhook: "ComfyUI",
    preview_animatic: "分镜卡",
  };
  const vidNames = {
    volc_seedance: "Seedance转视频",
    dashscope_wanx: "万相转视频",
    kling_api: "可灵转视频",
    custom_webhook: "ComfyUI",
    manual_only: "手动视频",
  };
  $("engineStatusText").textContent = `${imgNames[s.image_provider] || s.image_provider} + ${vidNames[s.video_provider] || s.video_provider}`;
}

async function loadSettings() {
  const s = await api("/api/settings");
  applySettingsUI(s);
}

async function saveSettings(clearKeys = []) {
  const btn = $("saveSettingsBtn");
  const prevText = btn ? btn.textContent : "保存配置";
  if (btn) {
    btn.disabled = true;
    btn.textContent = "保存中...";
  }
  try {
    const newLlmKey = $("setLlmKey").value.trim();
    const newRelayKey = $("setRelayKey").value.trim();
    const newSeedanceKey = $("setSeedanceKey").value.trim();
    let llmProvider = $("setLlmProvider").value;
    let imageProvider = $("setImageProvider").value;
    let videoProvider = $("setVideoProvider").value;
    if (newLlmKey && llmProvider === "builtin_template") llmProvider = "openai_compatible";
    if (newRelayKey) imageProvider = "openai_relay";
    if (newSeedanceKey) videoProvider = "volc_seedance";

    const payload = {
      clear_keys: clearKeys,
      settings: {
        llm_provider: llmProvider,
        llm_base_url: $("setLlmBaseUrl").value.trim(),
        llm_model: $("setLlmModel").value.trim(),
        llm_api_key: newLlmKey,
        image_provider: imageProvider,
        use_character_refs: $("setUseCharRefs").checked,
        relay_base_url: $("setRelayBaseUrl").value.trim(),
        relay_model: $("setRelayModel").value.trim(),
        relay_wire_api: $("setRelayWireApi").value,
        relay_api_key: newRelayKey,
        relay_extra_headers_json: $("setRelayHeaders").value.trim(),
        video_provider: videoProvider,
        low_cost_hybrid_mode: $("setLowCostHybrid").checked,
        seedance_base_url: $("setSeedanceBaseUrl").value.trim(),
        seedance_model: $("setSeedanceModel").value.trim(),
        seedance_resolution: $("setSeedanceRes").value,
        seedance_generate_audio: $("setSeedanceAudio").checked,
        seedance_api_key: newSeedanceKey,
        dashscope_api_key: $("setDashscopeKey").value.trim(),
        dashscope_t2i_model: $("setDashscopeT2i").value.trim(),
        dashscope_i2v_model: $("setDashscopeI2v").value.trim(),
        kling_access_key: $("setKlingAk").value.trim(),
        kling_secret_key: $("setKlingSk").value.trim(),
        siliconflow_api_key: $("setSiliconKey").value.trim(),
        custom_webhook_url: $("setWebhookUrl").value.trim(),
        tts_provider: $("setTtsProvider").value,
        voice_volume: parseFloat($("setVoiceVol").value) || 1.25,
        sfx_volume: parseFloat($("setSfxVol").value) || 0.85,
        bgm_volume: parseFloat($("setBgmVol").value) || 0.22,
        burn_subtitles: $("setBurnSubs").checked,
        auto_export_jianying: $("setExportJianying").checked,
      },
    };
    const updated = await api("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    applySettingsUI(updated);
    showToast("✓ 配置已保存到本地，刷新或重启无需再填");
    if (btn) {
      btn.textContent = "✓ 已保存";
      setTimeout(() => { btn.textContent = "保存配置"; }, 1800);
    }
  } catch (e) {
    showToast(`保存失败：${e.message}`);
    if (btn) btn.textContent = prevText;
  } finally {
    if (btn) btn.disabled = false;
  }
}

$("saveSettingsBtn").addEventListener("click", () => saveSettings([]));

["setLlmKey", "setRelayKey", "setSeedanceKey", "setDashscopeKey", "setKlingAk", "setKlingSk", "setSiliconKey", "setWebhookUrl"].forEach((id) => {
  const el = $(id);
  if (el) {
    el.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        saveSettings([]);
      }
    });
  }
});

$("fetchRelayModelsBtn").addEventListener("click", async () => {
  const btn = $("fetchRelayModelsBtn");
  btn.disabled = true;
  btn.textContent = "拉取中...";
  try {
    if ($("setRelayKey").value.trim()) await saveSettings([]);
    const res = await api("/api/settings/relay-models");
    const dl = $("relayModelsDatalist");
    dl.innerHTML = (res.models || []).map((m) => `<option value="${escapeAttr(m)}"></option>`).join("");
    showToast(`✓ 成功拉取 ${res.models.length} 个模型，可在模型框下拉选择`);
  } catch (e) {
    showToast(e.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "拉取可用模型";
  }
});

window.clearSavedKey = async (field) => {
  await saveSettings([field]);
  showToast("已清除该密钥");
};

$("testLlmBtn").addEventListener("click", async () => {
  const btn = $("testLlmBtn");
  btn.disabled = true;
  btn.textContent = "测试中...";
  try {
    // Save first if user typed a new key before clicking test
    if ($("setLlmKey").value.trim()) await saveSettings([]);
    const res = await api("/api/settings/test-llm", { method: "POST" });
    showToast(`✓ 连通成功（${res.model}）：${res.reply}`);
  } catch (e) {
    showToast(e.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "测试连通";
  }
});

// ---------------- Boot ----------------

(async function init() {
  try {
    await Promise.all([loadPresets(), loadStyles(), loadSettings(), loadProjects()]);
  } catch (e) {
    showToast(`初始化失败：${e.message}`);
  }
})();
