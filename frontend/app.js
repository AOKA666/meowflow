const state = {
  presets: [],
  styles: [],
  ideas: [],
  manualMode: false,
  productionMode: "semi_auto",
  projects: [],
  settings: null,
  audioLib: null,
  freeSfxMeta: null,
  freeSfxOffset: 0,
  freeSfxTotal: 0,
  freeSfxModalCtx: null,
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

async function copyTextSafe(text) {
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.focus();
  ta.select();
  document.execCommand("copy");
  document.body.removeChild(ta);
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
    partial_failed: ["部分失败", "pill-red"],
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
      const isSemi = (p.production_mode || "semi_auto") === "semi_auto";
      const modeBadge = isSemi
        ? `<span class="pill pill-green" title="半自动：出配音与首帧图，后期手动上传分镜视频">半自动</span>`
        : `<span class="pill pill-blue" title="全自动：自动调API转视频并合成成片">全自动</span>`;
      // Golden-Split mode: SFX/BGM are handled natively in JianYing Pro, so no noisy missing-SFX badges here!
      const sfxBadge = "";
      const pacingMap = {
        benchmark_10_15s: "10-15s长段",
        happywan_45s: "HappyWan 45s",
        short_5s: "5s切片",
      };
      const pacingLabel = pacingMap[p.pacing_mode] || "长段";
      const runBtnText = isSemi ? "生成首帧与配音" : "全自动生成";
      return `
      <div class="proj-card">
        <div class="proj-top">
          <div>
            <div class="proj-title">${escapeHtml(p.title)}</div>
            <div class="proj-meta">${p.shots.length} 段 · ${p.target_duration_sec}s · ${pacingLabel} · ${escapeHtml(p.style_name || "默认风格")}</div>
          </div>
          <div style="display:flex; gap:5px; align-items:center; flex-shrink:0; flex-wrap:wrap; justify-content:flex-end;">
            ${sfxBadge}
            ${modeBadge}
            ${statusPill(p.status)}
          </div>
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
            <button class="btn btn-ghost btn-sm" onclick="copyProjectHappywan('${p.project_id}', '45s')" title="一键复制完整 HappyWan 45s 提示词">HappyWan词</button>
            <button class="btn btn-ghost btn-sm" onclick="pushProjectToJianyingCard('${p.project_id}', this)" title="一键推送纯净工作稿到本机剪映草稿箱">✂️ 推剪映</button>
            ${
              done && videoUrl
                ? `<button class="btn btn-primary btn-sm" onclick="openVideoModal('${escapeAttr(p.title)}', '${videoUrl}')">播放成片</button>`
                : `<button class="btn btn-ghost btn-sm" onclick="runPipeline('${p.project_id}')">${runBtnText}</button>`
            }
          </div>
          <button class="btn btn-danger-text btn-sm" onclick="deleteProj('${p.project_id}')">删除</button>
        </div>
      </div>`;
    })
    .join("");
}

// ---------------- Step 1: Brainstorm Ideas -> Step 2: Confirm & Generate ----------------

function applyStudioProductionMode(mode, persist = false) {
  state.productionMode = mode === "full_auto" ? "full_auto" : "semi_auto";
  const isSemi = state.productionMode === "semi_auto";
  document.querySelectorAll("#studioModeSwitch .mode-opt").forEach((b) => {
    b.classList.toggle("active", b.dataset.mode === state.productionMode);
  });
  const hint = $("studioModeHint");
  if (hint) {
    hint.textContent = isSemi
      ? "半自动：自动出分镜、配音和首帧图（不扣视频 API 费），后期手动上传分镜视频后一键合成成片"
      : "全自动：分镜 → 配音 → 首帧图 → 自动调 API 图生视频 → 自动合成 9:16 成片与剪映草稿";
  }
  const autoLbl = $("chkAutoRunLabel");
  if (autoLbl) autoLbl.textContent = isSemi ? "确认后自动生成配音与首帧图（留待手动传视频）" : "确认后全自动生图、转视频并合成成片";
  const manLbl = $("chkManualAutoRunLabel");
  if (manLbl) manLbl.textContent = isSemi ? "创建后自动生成配音与首帧图（留待手动传视频）" : "创建后全自动生图、转视频并合成成片";
  const launchBtn = $("launchBatchBtn");
  if (launchBtn && !launchBtn.disabled) {
    launchBtn.textContent = isSemi ? "半自动批量生成（出图+配音）" : "全自动批量生成成片";
  }
  const setSel = $("setDefaultProductionMode");
  if (setSel) setSel.value = state.productionMode;
  updateConfirmBtnLabel();

  if (persist) {
    api("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ settings: { default_production_mode: state.productionMode } }),
    }).catch(() => {});
  }
}

document.querySelectorAll("#studioModeSwitch .mode-opt").forEach((btn) => {
  btn.addEventListener("click", () => {
    applyStudioProductionMode(btn.dataset.mode, true);
    showToast(btn.dataset.mode === "semi_auto" ? "已切为「半自动」：后期手动上传分镜视频" : "已切为「全自动」：一键调用 API 转视频并合成");
  });
});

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
        count: parseInt($("ideaCountSelect").value, 10) || 3,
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
    const modeSuffix = state.productionMode === "semi_auto" ? "半自动生成" : "全自动生成";
    btn.textContent = selectedCount > 0 ? `✓ 确认已选（${selectedCount} 条）并${modeSuffix}` : "请至少勾选 1 条创意";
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
          <button type="button" class="btn btn-ghost btn-sm" onclick="copyIdeaHappywan(${idx}, '45s')" title="一键复制完整 45s HappyWan 剧本，直接去 HappyWan 粘贴生成">📋 HappyWan</button>
          <button type="button" class="btn btn-ghost btn-sm" onclick="copyIdeaHappywan(${idx}, '15s')" title="复制 15s 低成本试测版 HappyWan 提示词">15s</button>
          <button type="button" class="btn btn-danger-text btn-sm" onclick="removeIdea(${idx})" title="移除">移除</button>
        </div>
        <div class="idea-punchline-row">
          <label>核心槽点 / 因果闭环</label>
          <input type="text" value="${escapeAttr(it.punchline || "")}" placeholder="一句话说明：前文埋了什么因、结尾收了什么果、观众为什么会笑/吐槽" oninput="editIdea(${idx}, 'punchline', this.value)" />
        </div>
        <div class="idea-beats">
          <div class="idea-beat-field">
            <label>开场钩子（埋伏笔）</label>
            <textarea rows="2" oninput="editIdea(${idx}, 'hook', this.value)">${escapeHtml(it.hook || "")}</textarea>
          </div>
          <div class="idea-beat-field">
            <label>中段翻车（激化矛盾）</label>
            <textarea rows="2" oninput="editIdea(${idx}, 'conflict', this.value)">${escapeHtml(it.conflict || "")}</textarea>
          </div>
          <div class="idea-beat-field">
            <label>闭环结局（收回伏笔）</label>
            <textarea rows="2" oninput="editIdea(${idx}, 'ending', this.value)">${escapeHtml(it.ending || "")}</textarea>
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

window.copyIdeaHappywan = async (idx, mode = "45s") => {
  const it = state.ideas[idx];
  if (!it) return;
  try {
    const res = await api("/api/ideas/happywan-prompt", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ idea: it, mode }),
    });
    await copyTextSafe(res.prompt || "");
    showToast(`✓ 已复制【${it.dish || "该创意"}】HappyWan ${mode} 完整提示词！去 HappyWan 上传图1胖橘+图2银渐层即可直出`);
  } catch (e) {
    showToast(`复制失败：${e.message}`);
  }
};

window.copyProjectHappywan = async (pid, mode = "45s") => {
  try {
    const txt = await api(`/api/projects/${pid}/prompts/happywan?mode=${encodeURIComponent(mode)}`);
    await copyTextSafe(txt);
    showToast(`✓ 已复制完整 HappyWan ${mode} 提示词！去 HappyWan 上传图1胖橘+图2银渐层直接粘贴生成`);
  } catch (e) {
    showToast(`复制失败：${e.message}`);
  }
};

window.pushProjectToJianyingCard = async (pid, btn) => {
  if (btn) {
    btn.disabled = true;
    btn.textContent = "推送中...";
  }
  try {
    const res = await api(`/api/projects/${pid}/push-jianying`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ clean_mode: true, include_sfx_markers: true }),
    });
    showToast(`✓ ${res.message || "已推送到本机剪映草稿箱！"}`);
  } catch (e) {
    showToast(`推送剪映失败：${e.message}`);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "✂️ 推剪映";
    }
  }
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
    punchline: "",
    hook: "",
    conflict: "",
    ending: "",
    selected: true,
  });
  renderIdeasList();
});

function selectedPacingPayload() {
  const pm = $("batchPacingMode")?.value || "benchmark_10_15s";
  const count = pm === "happywan_45s" ? 2 : pm === "short_5s" ? 10 : 7;
  return { pacing_mode: pm, shot_count: count };
}

$("confirmBatchBtn").addEventListener("click", async () => {
  const confirmed = state.ideas.filter((i) => i.selected && i.dish.trim());
  if (!confirmed.length) return showToast("请至少勾选 1 条有效创意");

  const btn = $("confirmBatchBtn");
  btn.disabled = true;
  btn.textContent = "正在按已选创意启动批量生成...";
  try {
    const pacing = selectedPacingPayload();
    const res = await api("/api/projects/batch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ideas: confirmed,
        style_id: $("batchStyleSelect").value || "builtin_orange_cat_cooking",
        auto_run: $("chkAutoRun").checked,
        production_mode: state.productionMode,
        pacing_mode: pacing.pacing_mode,
        shot_count: pacing.shot_count,
        use_llm: true,
        include_cat_litter_scoop: $("chkCatScoop").checked,
        include_maotai_prop: $("chkCatScoop").checked,
      }),
    });
    // Clear confirmed ideas after launching so workspace stays super clean
    state.ideas = [];
    renderIdeasList();
    showToast(
      state.productionMode === "semi_auto"
        ? `✓ 已启动 ${res.count} 条半自动任务（出首帧图与配音，完成后可一键推剪映）`
        : `✓ 已启动 ${res.count} 条全自动任务`
    );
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
    const pacing = selectedPacingPayload();
    const res = await api("/api/projects/batch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        dishes,
        style_id: $("batchStyleSelect").value || "builtin_orange_cat_cooking",
        auto_run: $("chkManualAutoRun").checked,
        production_mode: state.productionMode,
        pacing_mode: pacing.pacing_mode,
        shot_count: pacing.shot_count,
        use_llm: true,
        include_cat_litter_scoop: true,
        include_maotai_prop: true,
      }),
    });
    $("batchDishesInput").value = "";
    document.querySelectorAll(".chip.active").forEach((c) => c.classList.remove("active"));
    showToast(
      state.productionMode === "semi_auto"
        ? `已创建 ${res.count} 条半自动任务（完成后可一键推剪映）`
        : `已创建 ${res.count} 条全自动视频任务`
    );
    await loadProjects();
  } catch (e) {
    showToast(`创建失败：${e.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = state.productionMode === "semi_auto" ? "半自动批量生成（出图+配音）" : "全自动批量生成成片";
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
  const retryBtn = $("retryFailedBtn");
  const active = ["queued", "scripting", "voicing", "visualizing", "composing"].includes(proj.status);
  const logs = proj.logs || [];
  const lastLog = logs.length ? logs[logs.length - 1] : "";
  const failedCount = (proj.shots || []).filter((s) => s.status === "failed" || Boolean(s.error_message)).length;
  const isPartialOrFailed = proj.status === "failed" || proj.status === "partial_failed" || failedCount > 0;

  if (retryBtn) {
    retryBtn.style.display = !active && failedCount > 0 ? "inline-flex" : "none";
    retryBtn.textContent = `🔄 仅重试失败镜头 (${failedCount})`;
  }

  if (active || isPartialOrFailed || (proj.current_step && (proj.current_step.includes("等待审图") || proj.current_step.includes("等待手动上传")))) {
    banner.style.display = "flex";
    banner.classList.toggle("done", !active && !isPartialOrFailed);
    $("liveStepText").textContent = proj.current_step || "处理中...";
    $("livePctText").textContent = `${proj.progress}%`;
    $("liveProgBar").style.width = `${proj.progress}%`;
    $("liveProgBar").classList.toggle("done", !active && !isPartialOrFailed);
    $("liveLogText").textContent = lastLog;
  } else {
    banner.style.display = "none";
  }
}

$("retryFailedBtn").addEventListener("click", async () => {
  if (!state.currentProjectId) return;
  try {
    await saveAllShotsSilent(state.currentProjectId);
    await api(`/api/projects/${state.currentProjectId}/retry-failed`, { method: "POST" });
    showToast("已启动失败镜头专项重试（跳过已成功镜头）");
    await loadProjects();
  } catch (e) {
    showToast(`启动重试失败：${e.message}`);
  }
});

function updateEditorModeUI(proj) {
  const mode = proj.production_mode === "full_auto" ? "full_auto" : "semi_auto";
  const isSemi = mode === "semi_auto";
  document.querySelectorAll("#editorModeSwitch .mode-opt").forEach((b) => {
    b.classList.toggle("active", b.dataset.mode === mode);
  });
  const imgBtn = $("apiGenImagesTopBtn");
  const semiUpBtn = $("semiUploadVideosTopBtn");
  const vidBtn = $("apiGenVideosTopBtn");
  const compBtn = $("sbRecomposeBtn");
  if (imgBtn) imgBtn.textContent = isSemi ? "① 批量生首帧图" : "① 批量生首帧图（先审图）";
  if (semiUpBtn) semiUpBtn.style.display = isSemi ? "inline-flex" : "none";
  if (vidBtn) vidBtn.style.display = isSemi ? "none" : "inline-flex";
  if (compBtn) {
    compBtn.classList.toggle("btn-primary", isSemi);
    compBtn.classList.toggle("btn-ghost", !isSemi);
    if (!compBtn.disabled) compBtn.textContent = isSemi ? "③ 合成 9:16 成片" : "仅合成成片";
  }
}

document.querySelectorAll("#editorModeSwitch .mode-opt").forEach((btn) => {
  btn.addEventListener("click", async () => {
    if (!state.currentProjectId) return;
    const mode = btn.dataset.mode;
    try {
      const updated = await api(`/api/projects/${state.currentProjectId}/mode`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ production_mode: mode }),
      });
      updateEditorModeUI(updated);
      updateGallerySummary(updated);
      showToast(mode === "semi_auto" ? "本项目已切为「半自动」：上传各镜视频后直接合成" : "本项目已切为「全自动」：可一键调用 API 转视频并合成");
      await loadProjects();
    } catch (e) {
      showToast(`切换失败：${e.message}`);
    }
  });
});

function updateGallerySummary(proj) {
  const realImgs = proj.shots.filter((s) => s.image_path && (s.image_path.includes("_keyframe") || s.image_path.includes("_custom"))).length;
  const realVids = proj.shots.filter((s) => Boolean(s.video_path)).length;
  const el = $("gallerySummary");
  if (el) {
    const isSemi = (proj.production_mode || "semi_auto") === "semi_auto";
    el.textContent = isSemi
      ? `半自动模式 · 首帧图 ${realImgs}/${proj.shots.length} · 已传视频 ${realVids}/${proj.shots.length}（导入各镜分镜视频后点右上角「合成 9:16 成片」）`
      : `全自动模式 · 首帧图 ${realImgs}/${proj.shots.length} · 视频 ${realVids}/${proj.shots.length}（点击分镜图可放大，单张不满意点「重画首帧」）`;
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
  if (s.status === "failed") return `<span class="pill pill-red">生成失败(可重试)</span>`;
  if (s.video_path) return `<span class="pill pill-green">视频已就绪</span>`;
  if (state.settings?.low_cost_hybrid_mode && !s.use_ai_video) {
    return `<span class="pill pill-gray" title="已开启省钱动静混合，该镜跳过视频 API 使用静态运镜">静态运镜（已省视频费）</span>`;
  }
  if (isRealImg) return `<span class="pill pill-orange">首帧图已就绪</span>`;
  return `<span class="pill pill-gray">分镜卡</span>`;
}

function renderSfxMatchPanel(proj) {
  const panel = $("sfxMatchPanel");
  if (!panel) return;
  const sm = proj.sfx_match;
  if (!sm || sm.total_unique === 0) {
    panel.style.display = "none";
    return;
  }
  panel.style.display = "block";
  const isAllOk = sm.missing_count === 0;
  panel.className = `sfx-match-panel ${isAllOk ? "ok" : "warn"}`;

  if (isAllOk) {
    panel.innerHTML = `
      <div class="sfx-match-head">
        <div class="sfx-match-title">✓ 音效库自动匹配完成：本片全部 ${sm.matched_count} 种音效已命中本地真实音效库，直接免 API 复用</div>
        <button type="button" class="btn btn-ghost btn-sm" onclick="openAudioLibraryTab()">管理音效库</button>
      </div>`;
    return;
  }

  const avail = sm.available_real || [];
  const remapOptions = avail
    .map((a) => `<option value="${escapeAttr(a.tag)}">${escapeHtml(a.name)}</option>`)
    .join("");

  const rowsHtml = (sm.missing || [])
    .map((m) => {
      const shotsLabel = (m.shot_ids || []).map((id) => `#${String(id).padStart(2, "0")}`).join(", ");
      const remapHtml = avail.length
        ? `<select class="select-sm sfx-remap-sel" onchange="remapProjectSfx('${proj.project_id}', '${escapeAttr(m.tag)}', this.value, this)" title="或者改用你音效库里已有的音效">
             <option value="">改用已有...</option>
             ${remapOptions}
           </select>`
        : "";
      return `
        <div class="sfx-miss-item">
          <div class="sfx-miss-info">
            <div class="sfx-miss-name">${escapeHtml(m.name)}</div>
            <div class="sfx-miss-meta">${escapeHtml(m.tag)} · 用于镜头 ${shotsLabel}</div>
          </div>
          <div class="sfx-miss-actions">
            ${remapHtml}
            <button type="button" class="btn btn-ghost btn-sm" onclick="openFreeSfxPicker({kind:'sfx', targetTag:'${escapeAttr(m.tag)}', targetName:'${escapeAttr(m.name)}', role:'${escapeAttr(m.role || "spot")}', projectId:'${proj.project_id}', initialQuery:'${escapeAttr(m.tag)}'})">🔍 CC0库</button>
            <label class="btn btn-primary btn-sm" style="cursor:pointer;">
              上传并复用
              <input type="file" accept="audio/*" style="display:none;" onchange="uploadMissingSfx('${proj.project_id}', '${escapeAttr(m.tag)}', '${escapeAttr(m.name)}', '${escapeAttr(m.role || "spot")}', this)" />
            </label>
          </div>
        </div>`;
    })
    .join("");

  panel.innerHTML = `
    <div class="sfx-match-head">
      <div class="sfx-match-title">⚠️ 音效库自动匹配：已命中 ${sm.matched_count} 种，另有 <strong>${sm.missing_count} 种</strong>未在本地音效库找到（可从 7,863 条 CC0 库一键补齐，或上传一次永久复用）</div>
      <div style="display:flex; gap:6px; flex-wrap:wrap;">
        <button type="button" class="btn btn-primary btn-sm" onclick="autofillProjectFreeSfx('${proj.project_id}', this)">🌐 从 7,863 CC0 库一键补齐</button>
        <button type="button" class="btn btn-ghost btn-sm" onclick="openAudioLibraryTab()">打开音效库</button>
      </div>
    </div>
    <div class="sfx-miss-grid">${rowsHtml}</div>`;
}

window.autofillProjectFreeSfx = async (pid, btn) => {
  if (btn) {
    btn.disabled = true;
    btn.textContent = "正在从 CC0 开源库匹配下载...";
  }
  try {
    const res = await api(`/api/projects/${pid}/autofill-free-sfx`, { method: "POST" });
    state.audioLib = null;
    if (res.project) renderEditor(res.project);
    const hitCnt = (res.filled || []).length;
    const skipCnt = (res.skipped || []).length;
    showToast(
      hitCnt > 0
        ? `✓ 已从 7,863 CC0 库自动下载并永久入库 ${hitCnt} 种音效，重混 ${(res.remixed_shots || []).length} 个镜头${skipCnt ? `（剩余 ${skipCnt} 种可点「🔍 CC0库」手动挑选或上传）` : "！"}`
        : "未自动匹配到可用项，可点每条旁的「🔍 CC0库」自由搜选或上传本地文件"
    );
    loadProjects();
  } catch (e) {
    showToast(`自动补齐失败：${e.message}`);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "🌐 从 7,863 CC0 库一键补齐";
    }
  }
};

function buildShotSfxChipsHtml(proj, shotId) {
  const list = proj.sfx_match?.shot_sfx_status?.[String(shotId)] || [];
  if (!list.length) return "";
  return list
    .map((it) => {
      if (it.matched && it.url) {
        return `<span class="sfx-chip hit" onclick="playSound('${escapeAttr(it.url)}')" title="已匹配本地真实音效（点击试听）">✓ ${escapeHtml(it.name)}</span>`;
      }
      return `<label class="sfx-chip miss" title="本地音效库未找到，点此上传一次即可入库永久复用">
        ⚠ ${escapeHtml(it.name)} · 上传
        <input type="file" accept="audio/*" style="display:none;" onchange="uploadMissingSfx('${proj.project_id}', '${escapeAttr(it.tag)}', '${escapeAttr(it.name)}', '${escapeAttr(it.role || "spot")}', this)" />
      </label>`;
    })
    .join("");
}

window.openAudioLibraryTab = () => {
  switchTab("library");
  const btn = document.querySelector('.subtab-btn[data-subtab="audio"]');
  if (btn) btn.click();
};

window.uploadMissingSfx = async (pid, tag, name, role, inputEl) => {
  const file = inputEl?.files?.[0];
  if (!file) return;
  showToast(`正在将「${name || tag}」存入音效库并自动重混相关镜头...`);
  try {
    const fd = new FormData();
    fd.append("tag", tag);
    fd.append("name", name || tag);
    fd.append("role", role || "spot");
    fd.append("file", file);
    const res = await api(`/api/projects/${pid}/upload-missing-sfx`, { method: "POST", body: fd });
    state.audioLib = null;
    renderEditor(res.project);
    const cnt = (res.remixed_shots || []).length;
    showToast(`✓ 「${name || tag}」已入库永久复用，并自动重混了本片 ${cnt} 个镜头！`);
    loadProjects();
  } catch (e) {
    showToast(`上传音效失败：${e.message}`);
  } finally {
    if (inputEl) inputEl.value = "";
  }
};

window.remapProjectSfx = async (pid, fromTag, toTag, selEl) => {
  if (!toTag) return;
  showToast(`正在替换为库内已有音效并重新混音...`);
  try {
    const res = await api(`/api/projects/${pid}/remap-sfx`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ from_tag: fromTag, to_tag: toTag }),
    });
    renderEditor(res.project);
    showToast(`✓ 已替换为库内音效并重混 ${(res.remixed_shots || []).length} 个镜头！`);
    loadProjects();
  } catch (e) {
    showToast(`替换失败：${e.message}`);
    if (selEl) selEl.value = "";
  }
};

function patchEditorLive(proj) {
  $("sbProjectMeta").textContent = `${proj.shots.length} 镜 · ${proj.target_duration_sec}s · ${proj.current_step}`;
  updateEditorModeUI(proj);
  updateLiveBanner(proj);
  renderSfxMatchPanel(proj);
  updateGallerySummary(proj);

  proj.shots.forEach((s) => {
    const card = document.querySelector(`.shot-card[data-shot-id="${s.shot_id}"]`);
    if (card) {
      const sfxBar = card.querySelector(".shot-sfx-bar");
      if (sfxBar) sfxBar.innerHTML = buildShotSfxChipsHtml(proj, s.shot_id);
    }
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

  updateEditorModeUI(proj);
  updateLiveBanner(proj);
  renderSfxMatchPanel(proj);
  updateGallerySummary(proj);
  state.lastVideoKey = `${proj.status}|${proj.final_video_path || ""}|${proj.updated_at}`;
  updatePreviewVideo(proj);

  const renderBust = Date.now();
  $("shotsList").innerHTML = proj.shots
    .map((s) => {
      const mixUrl = s.mixed_audio_path ? projectMediaUrl(s.mixed_audio_path, proj.project_id, renderBust) : "";
      const thumb = buildShotThumbHtml(s, proj.project_id, renderBust);
      const mediaBadge = buildMediaBadgeHtml(s);

      const cuesPreviewHtml = (s.cues && s.cues.length)
        ? `<div style="margin-top:8px; padding:7px 9px; border-radius:8px; background:var(--surface); border:1px solid var(--border); font-size:11.5px; color:var(--muted);">
             <strong style="color:var(--text);">段内多时间点卡点 (${s.cues.length} 个)：</strong>
             ${s.cues.map((c) => `<span style="margin-right:8px;">[${Number(c.at_sec || 0).toFixed(1)}s] ${escapeHtml(c.subtitle_text || c.dialogue || c.sfx_tag || "踩点")}</span>`).join("")}
           </div>`
        : "";

      return `
      <div class="shot-card" data-shot-id="${s.shot_id}">
        <div class="shot-left">
          <div class="shot-thumb" title="点击查看大图">${thumb}</div>
          <button class="btn btn-ghost btn-sm" onclick="regenShotImageOnly('${proj.project_id}', ${s.shot_id})">重画首帧</button>
          <button class="btn btn-ghost btn-sm" onclick="regenShotVideoOnly('${proj.project_id}', ${s.shot_id})">重转视频</button>
          <label class="btn btn-ghost btn-sm" style="cursor:pointer;">
            上传视频/换图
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
              <input type="number" step="0.5" min="2" max="45" value="${s.duration_sec}" class="f-dur" style="width:66px; padding:4px 6px;" title="秒（支持 5-45s）" />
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
            ${cuesPreviewHtml}
          </details>

          <div class="shot-sfx-bar" style="display:none;"></div>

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
async function copyEditorHappywan(mode) {
  if (!state.currentProjectId) return;
  try {
    await saveAllShotsSilent(state.currentProjectId);
    const txt = await api(`/api/projects/${state.currentProjectId}/prompts/happywan?mode=${encodeURIComponent(mode)}`);
    await copyTextSafe(txt);
    showToast(`✓ 已同步最新修改并复制 HappyWan ${mode} 完整提示词（上传图1胖橘 + 图2银渐层即可直出）`);
  } catch (e) {
    showToast(`复制失败：${e.message}`);
  }
}

$("copyHappywan45Btn")?.addEventListener("click", () => copyEditorHappywan("45s"));
$("copyHappywan15Btn")?.addEventListener("click", () => copyEditorHappywan("15s"));

$("pushJianyingBtn")?.addEventListener("click", async () => {
  if (!state.currentProjectId) return;
  const btn = $("pushJianyingBtn");
  const prev = btn.textContent;
  btn.disabled = true;
  btn.textContent = "推送剪映中...";
  try {
    await saveAllShotsSilent(state.currentProjectId);
    const res = await api(`/api/projects/${state.currentProjectId}/push-jianying`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    if (res.project) patchEditorLive(res.project);
    showToast(`✓ ${res.message || "已推送到本机剪映草稿箱！"}`);
  } catch (e) {
    showToast(`推送剪映失败：${e.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = prev;
  }
});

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

$("refreshProjectAudioBtn").addEventListener("click", async () => {
  if (!state.currentProjectId) return;
  const btn = $("refreshProjectAudioBtn");
  btn.disabled = true;
  btn.textContent = "配音与音效刷新中...";
  try {
    await saveAllShotsSilent(state.currentProjectId);
    const res = await api(`/api/projects/${state.currentProjectId}/refresh-audio?foley=true&force_foley=true`, { method: "POST" });
    renderEditor(res.project);
    const extra = res.foley_count > 0 ? `（已按画面生成 ${res.foley_count} 镜自然 Foley）` : "（已按当前配置重混音轨）";
    const warn = res.warnings?.length ? ` · 提示：${res.warnings[0]}` : "";
    showToast(`✓ 全片音轨已刷新${extra}${warn}`);
  } catch (e) {
    showToast(`刷新音效失败：${e.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = "🔊 刷新自然音效";
  }
});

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

window.regenShotVideoOnly = async (pid, shotId) => {
  const card = document.querySelector(`.shot-card[data-shot-id="${shotId}"]`);
  if (card) {
    const thumb = card.querySelector(".shot-thumb");
    if (thumb) thumb.innerHTML = `<span style="color:#fdba74;">⏳ 转视频中...</span>`;
  }
  showToast(`正在按最新视频 Prompt 与时长强制重转镜头 #${shotId}...`);
  try {
    await saveShotSilent(pid, shotId);
    const proj = await api(`/api/projects/${pid}/shots/${shotId}/regenerate-video`, { method: "POST" });
    delete state.shotSigs[shotId];
    patchEditorLive(proj);
    const sh = (proj.shots || []).find((x) => x.shot_id === shotId);
    if (sh?.error_message) {
      showToast(`镜头 #${shotId} 重转异常：${sh.error_message}`);
    } else {
      showToast(`✓ 镜头 #${shotId} 视频已独立重转完成（其他镜头未受影响）`);
    }
  } catch (e) {
    showToast(`重转视频失败：${e.message}`);
  }
};

function estimateVideoCostSummary(proj) {
  const s = state.settings || {};
  const hybrid = Boolean(s.low_cost_hybrid_mode);
  const shots = proj?.shots || [];
  let skipExisting = 0;
  let skipStatic = 0;
  let genCount = 0;
  let genSec = 0;

  shots.forEach((sh) => {
    const card = document.querySelector(`.shot-card[data-shot-id="${sh.shot_id}"]`);
    const dur = card ? (parseFloat(card.querySelector(".f-dur")?.value) || sh.duration_sec || 10) : (sh.duration_sec || 10);
    const useAi = card ? Boolean(card.querySelector(".f-aivid")?.checked) : sh.use_ai_video !== false;
    if (sh.video_path) {
      skipExisting += 1;
    } else if (hybrid && !useAi) {
      skipStatic += 1;
    } else {
      genCount += 1;
      genSec += dur;
    }
  });

  const provider = s.video_provider || "volc_seedance";
  let rateMin = 0.15, rateMax = 0.60, label = provider;
  if (provider === "dashscope_wanx") {
    const isAud = Boolean(s.dashscope_audio);
    const is1080 = (s.dashscope_resolution || "720P").toUpperCase() === "1080P";
    rateMin = (is1080 ? 0.25 : 0.15) * (isAud ? 2 : 1);
    rateMax = rateMin * 1.15;
    label = `阿里百炼 ${s.dashscope_i2v_model || "wan2.6-i2v-flash"} (${s.dashscope_resolution || "720P"} · ${isAud ? "有声" : "无声省半价"})`;
  } else if (provider === "dashscope_happywan") {
    const res = (s.happywan_resolution || "480P").toUpperCase();
    const prime = (s.happywan_model || "").toLowerCase().includes("prime");
    const base = res === "1080P" ? 1.2 : res === "720P" ? 0.6 : 0.3;
    rateMin = base * (prime ? 1.5 : 1.0);
    rateMax = rateMin;
    label = `阿里百炼 ${s.happywan_model || "happywan"} (${res} · 原生音画)`;
  } else if (provider === "volc_seedance") {
    const res = (s.seedance_resolution || "720p").toLowerCase();
    rateMin = res === "480p" ? 0.05 : 0.10;
    rateMax = res === "480p" ? 0.44 : 0.99;
    label = `Seedance ${s.seedance_model || "doubao-seedance-2-5-flash"} (${res})`;
  } else if (provider === "kling_api") {
    rateMin = 0.15; rateMax = 0.65; label = "可灵 Kling API";
  } else {
    rateMin = 0; rateMax = 0; label = provider === "custom_webhook" ? "本地 ComfyUI / Webhook" : "仅手动导入";
  }

  const low = (genSec * rateMin).toFixed(2);
  const high = (genSec * rateMax).toFixed(2);
  const costText = rateMax === 0 ? "¥0（无云端视频 API 费用）" : (low === high ? `约 ¥${low}` : `约 ¥${low} ~ ¥${high}（依渠道折扣浮动）`);
  return { skipExisting, skipStatic, genCount, genSec: Math.round(genSec), label, costText };
}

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
  const proj = state.projects.find((p) => p.project_id === state.currentProjectId);
  const est = estimateVideoCostSummary(proj);
  const staticLine = est.skipStatic > 0 ? `\n• 静态运镜跳过：${est.skipStatic} 镜（不扣视频费）` : "";
  const msg =
    `【转视频账单确认】\n` +
    `• 将跳过已有视频：${est.skipExisting} 镜（不重复扣费）${staticLine}\n` +
    `• 本次新生成视频：${est.genCount} 镜（共约 ${est.genSec} 秒）\n` +
    `• 当前引擎：${est.label}\n` +
    `• 预估费用：${est.costText}\n\n` +
    `确认开始批量转视频并合成 9:16 成片？`;
  if (!confirm(msg)) return;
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
    const cur = state.projects.find((p) => p.project_id === state.currentProjectId);
    btn.textContent = (cur && cur.production_mode === "full_auto") ? "仅合成成片" : "③ 合成 9:16 成片";
  }
});

// ---------------- Audio Library ----------------

async function loadAudioLibrary() {
  state.audioLib = await api("/api/audio/library");
  const badge = $("realSfxCountBadge");
  if (badge) badge.textContent = `已就绪 ${state.audioLib.real_sfx_count || 0} 条`;
  $("bgmGrid").innerHTML = state.audioLib.bgm
    .map(
      (b) => `
      <div class="audio-tile">
        <div class="audio-tile-top">
          <span>${escapeHtml(b.name)}</span>
          <span class="pill ${b.is_custom ? "pill-green" : "pill-gray"}">${b.is_custom ? (b.source === "free_sfx_cc0" ? "CC0真实BGM" : "真实 BGM") : "电子占位(已屏蔽)"}</span>
        </div>
        <div class="audio-tile-btns" style="flex-wrap:wrap;">
          <button class="btn btn-ghost btn-sm" onclick="playSound('${b.url}')">试听</button>
          <button class="btn btn-ghost btn-sm" onclick="openFreeSfxPicker({kind:'bgm', targetTag:'${b.mood}', targetName:'${escapeAttr(b.name)}', initialQuery:'music-beds'})">🔍 CC0库</button>
          <label class="btn btn-ghost btn-sm" style="cursor:pointer;">
            上传真实 BGM
            <input type="file" accept="audio/*" style="display:none;" onchange="uploadAudio('bgm','${b.mood}',this)" />
          </label>
          ${b.is_custom ? `<button class="btn btn-danger-text btn-sm" onclick="deleteRealAudio('bgm','${b.mood}')">移除</button>` : ""}
        </div>
      </div>`
    )
    .join("");
  renderSfxList($("sfxSearch")?.value || "");
  if (!state.freeSfxMeta) {
    loadFreeSfxMetaAndSearch();
  }
}

async function loadFreeSfxMetaAndSearch() {
  try {
    const meta = await api("/api/free-sfx/meta");
    state.freeSfxMeta = meta;
    if ($("freeSfxTotalLabel")) $("freeSfxTotalLabel").textContent = (meta.total_sounds || 0).toLocaleString();
    const srcSel = $("freeSfxSource");
    if (srcSel && srcSel.options.length <= 1) {
      (meta.sources || []).forEach((s) => {
        const opt = document.createElement("option");
        opt.value = s.name;
        opt.textContent = `${s.name} (${s.count})`;
        srcSel.appendChild(opt);
      });
    }
    const catSel = $("freeSfxCat");
    if (catSel && catSel.options.length <= 1) {
      (meta.categories || []).forEach((c) => {
        const opt = document.createElement("option");
        opt.value = c.name;
        opt.textContent = `${c.name} (${c.count})`;
        catSel.appendChild(opt);
      });
    }
    await runFreeSfxExplorerSearch(0);
  } catch (e) {
    if ($("freeSfxResultInfo")) $("freeSfxResultInfo").textContent = `加载开源 CC0 目录失败：${e.message}`;
  }
}

async function runFreeSfxExplorerSearch(offset = 0) {
  const limit = 18;
  state.freeSfxOffset = Math.max(0, offset);
  const q = $("freeSfxQuery")?.value.trim() || "";
  const source = $("freeSfxSource")?.value || "";
  const category = $("freeSfxCat")?.value || "";
  const maxDur = parseFloat($("freeSfxMaxDur")?.value || "0") || 0;
  const qs = new URLSearchParams({ q, source, category, max_dur: String(maxDur), limit: String(limit), offset: String(state.freeSfxOffset) });
  try {
    const res = await api(`/api/free-sfx/search?${qs.toString()}`);
    state.freeSfxTotal = res.total || 0;
    const tokHint = res.expanded_tokens?.length ? `（匹配关键词：${res.expanded_tokens.slice(0, 6).join(", ")}）` : "";
    if ($("freeSfxResultInfo")) {
      $("freeSfxResultInfo").textContent = `共命中 ${state.freeSfxTotal.toLocaleString()} 条 CC0 音效${tokHint}`;
    }
    const grid = $("freeSfxResults");
    if (!grid) return;
    if (!res.items?.length) {
      grid.innerHTML = `<div class="empty-box" style="grid-column:1/-1;">没有找到匹配的 CC0 音效，换个中英文关键词试试（如：slap、whoosh、explosion、music-beds）</div>`;
    } else {
      grid.innerHTML = res.items
        .map(
          (it) => `
          <div class="free-sfx-item">
            <div class="free-sfx-top">
              <div class="free-sfx-name">${escapeHtml(it.name)}</div>
              <span class="pill pill-gray" style="flex-shrink:0;">${it.duration_s}s</span>
            </div>
            <div class="free-sfx-meta">${escapeHtml(it.source)} · ${escapeHtml(it.category)} · ${escapeHtml(it.format.toUpperCase())}</div>
            <div class="audio-tile-btns" style="margin-top:auto;">
              <button type="button" class="btn btn-ghost btn-sm" onclick="playSound('${escapeAttr(it.stream_url)}')">▶ 试听</button>
              <button type="button" class="btn btn-primary btn-sm" onclick="importFreeSfxDirect('${escapeAttr(it.path)}', '${escapeAttr(it.name)}', ${it.duration_s}, this)">+ 入库复用</button>
            </div>
          </div>`
        )
        .join("");
    }
    const pager = $("freeSfxPager");
    if (pager) {
      const totalPages = Math.max(1, Math.ceil(state.freeSfxTotal / limit));
      const curPage = Math.floor(state.freeSfxOffset / limit) + 1;
      pager.style.display = state.freeSfxTotal > limit ? "flex" : "none";
      if ($("freeSfxPageText")) $("freeSfxPageText").textContent = `第 ${curPage} / ${totalPages} 页`;
      if ($("freeSfxPrevBtn")) $("freeSfxPrevBtn").disabled = curPage <= 1;
      if ($("freeSfxNextBtn")) $("freeSfxNextBtn").disabled = curPage >= totalPages;
    }
  } catch (e) {
    showToast(`检索失败：${e.message}`);
  }
}

window.importFreeSfxDirect = async (relPath, name, durSec, btn) => {
  if (btn) {
    btn.disabled = true;
    btn.textContent = "下载入库中...";
  }
  try {
    const res = await api("/api/free-sfx/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        rel_path: relPath,
        kind: "sfx",
        custom_name: name,
        role: durSec >= 3.5 ? "ambient" : "spot",
      }),
    });
    showToast(`✓ 已从 CC0 库永久入库「${res.imported?.name || name}」，以后免 API 直接复用！`);
    await loadAudioLibrary();
  } catch (e) {
    showToast(`入库失败：${e.message}`);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "+ 入库复用";
    }
  }
};

window.openFreeSfxPicker = async (ctx) => {
  state.freeSfxModalCtx = ctx || { kind: "sfx", targetTag: "", targetName: "" };
  const titleEl = $("freeSfxModalTitle");
  if (titleEl) {
    titleEl.textContent = ctx?.targetName
      ? `为「${ctx.targetName}」从 7,863 条 CC0 库选用真实音频`
      : "从 7,863 条开源 CC0 音效库选用";
  }
  const qInput = $("modalFreeSfxQuery");
  if (qInput) qInput.value = ctx?.initialQuery || ctx?.targetName || "";
  $("freeSfxModal").style.display = "flex";
  await runModalFreeSfxSearch();
};

window.closeFreeSfxModal = () => {
  $("freeSfxModal").style.display = "none";
};

async function runModalFreeSfxSearch() {
  const q = $("modalFreeSfxQuery")?.value.trim() || "";
  const ctx = state.freeSfxModalCtx || {};
  const listEl = $("modalFreeSfxList");
  const infoEl = $("modalFreeSfxInfo");
  if (infoEl) infoEl.textContent = "正在检索 7,863 条 CC0 音效...";
  try {
    const qs = new URLSearchParams({ q, limit: "30", offset: "0" });
    const res = await api(`/api/free-sfx/search?${qs.toString()}`);
    if (infoEl) {
      const tok = res.expanded_tokens?.length ? ` · 扩展词：${res.expanded_tokens.slice(0, 6).join(", ")}` : "";
      infoEl.textContent = `共命中 ${res.total} 条（显示前 ${res.items.length} 条${tok}），点「▶ 试听」满意后点「✓ 选用并入库」`;
    }
    if (!res.items?.length) {
      listEl.innerHTML = `<div class="empty-box" style="grid-column:1/-1;">没有匹配结果，可以改搜更通用的英文词（如 hit、slap、whoosh、water、fire、laugh、music-beds）</div>`;
      return;
    }
    listEl.innerHTML = res.items
      .map(
        (it) => `
        <div class="free-sfx-item">
          <div class="free-sfx-top">
            <div class="free-sfx-name">${escapeHtml(it.name)}</div>
            <span class="pill pill-gray" style="flex-shrink:0;">${it.duration_s}s</span>
          </div>
          <div class="free-sfx-meta">${escapeHtml(it.source)} · ${escapeHtml(it.category)} · ${escapeHtml(it.format.toUpperCase())}</div>
          <div class="audio-tile-btns" style="margin-top:auto;">
            <button type="button" class="btn btn-ghost btn-sm" onclick="playSound('${escapeAttr(it.stream_url)}')">▶ 试听</button>
            <button type="button" class="btn btn-primary btn-sm" onclick="pickFreeSfxFromModal('${escapeAttr(it.path)}', this)">✓ 选用并入库</button>
          </div>
        </div>`
      )
      .join("");
  } catch (e) {
    if (infoEl) infoEl.textContent = `检索失败：${e.message}`;
  }
}

window.pickFreeSfxFromModal = async (relPath, btn) => {
  const ctx = state.freeSfxModalCtx || {};
  if (btn) {
    btn.disabled = true;
    btn.textContent = "下载入库中...";
  }
  try {
    const res = await api("/api/free-sfx/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        rel_path: relPath,
        kind: ctx.kind || "sfx",
        target_tag: ctx.targetTag || "",
        custom_name: ctx.targetName || "",
        role: ctx.role || "spot",
        project_id: ctx.projectId || null,
      }),
    });
    state.audioLib = null;
    closeFreeSfxModal();
    if (res.project) {
      renderEditor(res.project);
      showToast(`✓ 已选用 CC0 音效入库「${res.imported?.name}」，并自动重混 ${(res.remixed_shots || []).length} 个镜头！`);
      loadProjects();
    } else {
      showToast(`✓ 已永久入库「${res.imported?.name}」，以后直接免 API 复用！`);
      await loadAudioLibrary();
    }
  } catch (e) {
    showToast(`选用失败：${e.message}`);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "✓ 选用并入库";
    }
  }
};

$("freeSfxSearchBtn")?.addEventListener("click", () => runFreeSfxExplorerSearch(0));
$("freeSfxQuery")?.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); runFreeSfxExplorerSearch(0); } });
$("freeSfxSource")?.addEventListener("change", () => runFreeSfxExplorerSearch(0));
$("freeSfxCat")?.addEventListener("change", () => runFreeSfxExplorerSearch(0));
$("freeSfxMaxDur")?.addEventListener("change", () => runFreeSfxExplorerSearch(0));
$("freeSfxPrevBtn")?.addEventListener("click", () => runFreeSfxExplorerSearch(Math.max(0, state.freeSfxOffset - 18)));
$("freeSfxNextBtn")?.addEventListener("click", () => runFreeSfxExplorerSearch(state.freeSfxOffset + 18));
$("modalFreeSfxSearchBtn")?.addEventListener("click", runModalFreeSfxSearch);
$("modalFreeSfxQuery")?.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); runModalFreeSfxSearch(); } });

$("installCc0PackBtn")?.addEventListener("click", async () => {
  const btn = $("installCc0PackBtn");
  btn.disabled = true;
  btn.textContent = "正在下载 CC0 精选音效与 BGM...";
  try {
    const res = await api("/api/free-sfx/install-starter-pack", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ include_bgm: true, only_missing: true }),
    });
    if (res.message) {
      showToast(res.message);
    } else {
      const failTxt = res.failed?.length ? `（${res.failed.length} 条下载失败，可稍后重试）` : "";
      showToast(`✓ 已导入 ${res.installed_sfx} 条真实 CC0 音效 + ${res.installed_bgm} 首真实 MP3 BGM，永久本地复用！${failTxt}`);
    }
    await loadAudioLibrary();
    await loadProjects();
  } catch (e) {
    showToast(`导入精选包失败：${e.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = "🎁 一键导入 CC0 精选包（40+真音效 & 6首BGM）";
  }
});

function renderSfxList(keyword) {
  const kw = (keyword || "").trim().toLowerCase();
  const onlyReal = Boolean($("sfxOnlyRealChk")?.checked);
  const list = (state.audioLib?.sfx || []).filter(
    (s) =>
      (!onlyReal || s.is_custom) &&
      (!kw || s.name.toLowerCase().includes(kw) || s.tag.toLowerCase().includes(kw))
  );
  const srcLabels = {
    elevenlabs: "AI真音效(EL)",
    fal_mmaudio: "AI真音效(MM)",
    local_webhook: "AI真音效(本地)",
    free_sfx_cc0: "CC0开源库",
    custom: "已上传·免API",
  };
  if (!list.length) {
    $("sfxGrid").innerHTML = `<div class="empty-box" style="grid-column:1/-1;">${onlyReal ? "还没有真实音效，可点上方「🎁 一键导入 CC0 精选包」或「📁 批量上传常用音效」" : "没有匹配的音效"}</div>`;
    return;
  }
  $("sfxGrid").innerHTML = list
    .map(
      (s) => `
      <div class="audio-tile">
        <div class="audio-tile-top">
          <span>${escapeHtml(s.name)}</span>
          <span class="pill ${s.is_custom ? "pill-green" : "pill-gray"}">${s.is_custom ? (srcLabels[s.source] || "真实音效") : "电子占位(已屏蔽)"}</span>
        </div>
        <div class="audio-tile-sub">${s.tag} · ${s.role === "ambient" ? "环境铺底" : "动作踩点"}${s.is_user_defined ? " · 自定义" : ""}</div>
        <div class="audio-tile-btns" style="flex-wrap:wrap;">
          <button class="btn btn-ghost btn-sm" onclick="playSound('${s.url}')">试听</button>
          <button class="btn btn-ghost btn-sm" onclick="openFreeSfxPicker({kind:'sfx', targetTag:'${escapeAttr(s.tag)}', targetName:'${escapeAttr(s.name)}', role:'${escapeAttr(s.role || "spot")}', initialQuery:'${escapeAttr(s.tag)}'})">🔍 CC0库</button>
          <label class="btn btn-ghost btn-sm" style="cursor:pointer;">
            ${s.is_custom ? "替换" : "上传真实音效"}
            <input type="file" accept="audio/*" style="display:none;" onchange="uploadAudio('sfx','${s.tag}',this)" />
          </label>
          ${s.is_user_defined ? "" : `<button class="btn btn-ghost btn-sm" onclick="aiGenSfx('${s.tag}', this)">AI生成</button>`}
          ${s.is_custom ? `<button class="btn btn-danger-text btn-sm" onclick="deleteRealAudio('sfx','${s.tag}')">${s.is_user_defined ? "删除" : "移除"}</button>` : ""}
        </div>
      </div>`
    )
    .join("");
}

$("batchUploadSfxInput").addEventListener("change", async (e) => {
  const files = e.target.files;
  if (!files || !files.length) return;
  const fd = new FormData();
  Array.from(files).forEach((f) => fd.append("files", f));
  fd.append("auto_match", "true");
  showToast(`正在批量导入 ${files.length} 个真实音效...`);
  try {
    const res = await api("/api/audio/upload-batch", { method: "POST", body: fd });
    const matched = (res.imported || []).filter((x) => x.matched_preset).length;
    const custom = (res.imported || []).length - matched;
    showToast(`✓ 已导入 ${res.count} 条真实音效（匹配内置 ${matched} 条，新增自定义 ${custom} 条），写剧本和混音将直接调用！`);
    await loadAudioLibrary();
  } catch (err) {
    showToast(`批量上传失败：${err.message}`);
  } finally {
    e.target.value = "";
  }
});

$("sfxOnlyRealChk").addEventListener("change", () => renderSfxList($("sfxSearch")?.value || ""));

window.deleteRealAudio = async (kind, tag) => {
  if (!confirm("确认移除该真实音频？")) return;
  await api(`/api/audio/${kind}/${tag}`, { method: "DELETE" });
  showToast("已移除");
  await loadAudioLibrary();
};

window.aiGenSfx = async (tag, btn) => {
  if (btn) {
    btn.disabled = true;
    btn.textContent = "生成中...";
  }
  try {
    await api(`/api/audio/generate-sfx/${tag}?force=true`, { method: "POST" });
    showToast(`✓ 已为「${tag}」生成自然真实音效并永久缓存！`);
    await loadAudioLibrary();
  } catch (e) {
    showToast(e.message);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "AI生成";
    }
  }
};

$("batchGenSfxBtn").addEventListener("click", async () => {
  const btn = $("batchGenSfxBtn");
  btn.disabled = true;
  btn.textContent = "批量生成真实音效中...";
  try {
    const res = await api("/api/audio/generate-sfx-batch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ limit: 12 }),
    });
    await loadAudioLibrary();
    if (res.message) {
      showToast(res.message);
    } else {
      const failTxt = res.failed?.length ? `，失败 ${res.failed.length} 条` : "";
      showToast(`✓ 已批量生成 ${res.generated.length} 条自然真实音效并永久缓存${failTxt}`);
    }
  } catch (e) {
    showToast(e.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "✨ 批量 AI 生成常用真音效";
  }
});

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
  if ($("setDefaultProductionMode")) {
    $("setDefaultProductionMode").value = s.default_production_mode || "semi_auto";
  }
  applyStudioProductionMode(s.default_production_mode || "semi_auto", false);
  $("setSeedanceBaseUrl").value = s.seedance_base_url || "https://ark.cn-beijing.volces.com/api/v3";
  $("setSeedanceModel").value = s.seedance_model || "doubao-seedance-2-5-flash";
  $("setSeedanceRes").value = s.seedance_resolution || "720p";
  $("setSeedanceAudio").checked = Boolean(s.seedance_generate_audio);
  if ($("setDashscopeBaseUrl")) $("setDashscopeBaseUrl").value = s.dashscope_base_url || "https://dashscope.aliyuncs.com";
  $("setDashscopeT2i").value = s.dashscope_t2i_model || "wanx2.1-t2i-turbo";
  $("setDashscopeI2v").value = s.dashscope_i2v_model || "wan2.6-i2v-flash";
  if ($("setDashscopeRes")) $("setDashscopeRes").value = s.dashscope_resolution || "720P";
  if ($("setDashscopeAudio")) $("setDashscopeAudio").checked = Boolean(s.dashscope_audio);
  if ($("setHappywanModel")) $("setHappywanModel").value = s.happywan_model || "happywan";
  if ($("setHappywanRes")) $("setHappywanRes").value = s.happywan_resolution || "480P";
  if ($("batchPacingMode") && s.default_pacing_mode) $("batchPacingMode").value = s.default_pacing_mode;
  $("setWebhookUrl").value = s.custom_webhook_url || "";
  $("setSfxProvider").value = s.sfx_provider || "custom_only";
  $("setSfxApiBaseUrl").value = s.sfx_api_base_url || "";
  $("setPreserveVideoAudio").checked = s.preserve_video_audio !== false;
  $("setVideoAudioVol").value = s.video_audio_volume ?? 0.85;
  $("setUseBuiltinSynthBgm").checked = Boolean(s.use_builtin_synth_bgm);
  $("setTtsProvider").value = s.tts_provider;
  $("setVoiceVol").value = s.voice_volume;
  $("setSfxVol").value = s.sfx_volume;
  $("setBgmVol").value = s.bgm_volume;
  if ($("setBlackFadeTransition")) $("setBlackFadeTransition").checked = s.black_fade_transition !== false;
  if ($("setUpscaleLowRes")) $("setUpscaleLowRes").checked = s.upscale_low_res !== false;
  $("setBurnSubs").checked = Boolean(s.burn_subtitles);
  $("setExportJianying").checked = Boolean(s.auto_export_jianying);
  if ($("setJianyingDraftsDir")) $("setJianyingDraftsDir").value = s.jianying_drafts_dir || "";

  const st = s.saved_status || {};
  const keyMap = [
    ["llm_api_key", "setLlmKey", "badge-llm_api_key"],
    ["relay_api_key", "setRelayKey", "badge-relay_api_key"],
    ["seedance_api_key", "setSeedanceKey", "badge-seedance_api_key"],
    ["dashscope_api_key", "setDashscopeKey", "badge-dashscope_api_key"],
    ["kling_access_key", "setKlingAk", "badge-kling_access_key"],
    ["kling_secret_key", "setKlingSk", null],
    ["siliconflow_api_key", "setSiliconKey", null],
    ["sfx_api_key", "setSfxApiKey", "badge-sfx_api_key"],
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
    dashscope_wanx: "万相2.6转视频",
    dashscope_happywan: "HappyWan直出",
    kling_api: "可灵转视频",
    custom_webhook: "ComfyUI",
    manual_only: "手动视频",
  };
  $("engineStatusText").textContent = `${imgNames[s.image_provider] || s.image_provider} + ${vidNames[s.video_provider] || s.video_provider}`;
}

async function loadJianyingStatus() {
  try {
    const info = await api("/api/jianying/status");
    state.jianyingStatus = info;
    const badge = $("badge-jianying-mcp");
    const hint = $("jianyingDetectedHint");
    const inp = $("setJianyingDraftsDir");
    if (badge) {
      badge.textContent = info.drafts_dir
        ? `✓ 剪映 MCP 已就绪 · 已有 ${info.draft_count} 个草稿`
        : "剪映 MCP 已安装（待填草稿目录）";
      badge.classList.toggle("ok", Boolean(info.drafts_dir));
    }
    if (hint) {
      hint.textContent = info.drafts_dir
        ? `当前目录：${info.drafts_dir}`
        : "未自动检测到剪映草稿目录，请在左侧手动填写";
    }
    if (inp && !inp.value && info.drafts_dir) {
      inp.placeholder = `已自动识别：${info.drafts_dir}`;
    }
  } catch (_) {}
}

$("copyJianyingMcpBtn")?.addEventListener("click", async () => {
  try {
    const info = state.jianyingStatus || (await api("/api/jianying/status"));
    await copyTextSafe(JSON.stringify(info.mcp_config, null, 2));
    showToast("✓ 已复制剪映 MCP 配置 JSON（可粘贴到 Cursor / Claude Desktop / Antigravity）");
  } catch (e) {
    showToast(`复制失败：${e.message}`);
  }
});

async function loadSettings() {
  const s = await api("/api/settings");
  applySettingsUI(s);
  loadJianyingStatus();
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
        default_production_mode: $("setDefaultProductionMode") ? $("setDefaultProductionMode").value : state.productionMode,
        seedance_base_url: $("setSeedanceBaseUrl").value.trim(),
        seedance_model: $("setSeedanceModel").value.trim(),
        seedance_resolution: $("setSeedanceRes").value,
        seedance_generate_audio: $("setSeedanceAudio").checked,
        seedance_api_key: newSeedanceKey,
        dashscope_api_key: $("setDashscopeKey").value.trim(),
        dashscope_base_url: $("setDashscopeBaseUrl")?.value.trim() || "https://dashscope.aliyuncs.com",
        dashscope_t2i_model: $("setDashscopeT2i").value.trim(),
        dashscope_i2v_model: $("setDashscopeI2v").value.trim(),
        dashscope_resolution: $("setDashscopeRes")?.value || "720P",
        dashscope_audio: Boolean($("setDashscopeAudio")?.checked),
        happywan_model: $("setHappywanModel")?.value.trim() || "happywan",
        happywan_resolution: $("setHappywanRes")?.value || "480P",
        default_pacing_mode: $("batchPacingMode")?.value || "benchmark_10_15s",
        kling_access_key: $("setKlingAk").value.trim(),
        kling_secret_key: $("setKlingSk").value.trim(),
        siliconflow_api_key: $("setSiliconKey").value.trim(),
        custom_webhook_url: $("setWebhookUrl").value.trim(),
        sfx_provider: $("setSfxProvider").value,
        sfx_api_key: $("setSfxApiKey").value.trim(),
        sfx_api_base_url: $("setSfxApiBaseUrl").value.trim(),
        preserve_video_audio: $("setPreserveVideoAudio").checked,
        video_audio_volume: parseFloat($("setVideoAudioVol").value) || 0.85,
        use_builtin_synth_bgm: $("setUseBuiltinSynthBgm").checked,
        tts_provider: $("setTtsProvider").value,
        voice_volume: parseFloat($("setVoiceVol").value) || 1.25,
        sfx_volume: parseFloat($("setSfxVol").value) || 0.85,
        bgm_volume: parseFloat($("setBgmVol").value) || 0.22,
        black_fade_transition: $("setBlackFadeTransition") ? $("setBlackFadeTransition").checked : true,
        upscale_low_res: $("setUpscaleLowRes") ? $("setUpscaleLowRes").checked : true,
        burn_subtitles: $("setBurnSubs").checked,
        auto_export_jianying: $("setExportJianying").checked,
        jianying_drafts_dir: $("setJianyingDraftsDir")?.value.trim() || "",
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

["setLlmKey", "setRelayKey", "setSeedanceKey", "setDashscopeKey", "setKlingAk", "setKlingSk", "setSiliconKey", "setWebhookUrl", "setSfxApiKey"].forEach((id) => {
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
