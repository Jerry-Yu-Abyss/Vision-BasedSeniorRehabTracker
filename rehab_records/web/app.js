(() => {
  const state = { records: [], subjects: [], reviewable: new Set(), source: "", names: {}, selected: null, view: "start", defaults: null };
  const $ = (selector) => document.querySelector(selector);
  const exerciseKeys = ["knee_extension", "elbow_flexion_extension", "trunk_side_bend"];
  const guides = {
    knee_extension: { camera: "活動側側拍（鏡頭約髖部高度）", tag: "側面取景", points: "頭頂至雙腳；活動側髖、膝、踝清楚可見。", sequence: "屈膝起始 → 小腿伸出 → 到個人目標 → 放回起始", tip: "伸直後停留仍是同一次；只調整腳位不計次。", support: "支援即時鏡頭與本機影片分析；開始後請在分析視窗核對取景。" },
    elbow_flexion_extension: { camera: "活動側側拍", tag: "側面取景", points: "同側肩、肘、腕完整入鏡。", sequence: "手臂放低 → 彎肘朝肩前 → 到個人目標 → 放低伸回", tip: "扶手遮住手腕時保留缺漏，請先調整取景。", support: "支援即時鏡頭與本機影片分析；開始後請核對本人活動側。" },
    trunk_side_bend: { camera: "正面拍攝", tag: "正面取景", points: "雙肩、雙髖完整入鏡。", sequence: "坐正 → 向本人一側彎 → 回中 → 換側", tip: "只歪頭不計次；本人左右不隨鏡像反轉。", support: "支援正面即時鏡頭與本機影片分析；開始後請核對鏡像設定。" },
  };
  const stamp = (value) => {
    if (!value) return "—";
    const date = new Date(value);
    return Number.isNaN(date.valueOf()) ? value : new Intl.DateTimeFormat("zh-TW", { dateStyle: "medium", timeStyle: "short" }).format(date);
  };
  const metric = (value, suffix = "") => value === null || value === undefined ? "—" : `${value}${suffix}`;
  const escapeXml = (text) => String(text).replace(/[<>&"']/g, (char) => ({ "<": "&lt;", ">": "&gt;", "&": "&amp;", '"': "&quot;", "'": "&apos;" })[char]);
  let toastTimer;

  // Render the opened list in the page so its corners can be styled in WebView.
  let openSelect = null;
  let selectPopup = null;
  let activeOption = -1;
  let searchText = "";
  let searchTimer;
  let subjectPopup = null;
  let subjectActive = -1;
  let subjectItems = [];

  function closeSubjectPopup() {
    const input = $("#subject-input");
    if (input) {
      input.removeAttribute("aria-controls");
      input.removeAttribute("aria-activedescendant");
      input.setAttribute("aria-expanded", "false");
    }
    subjectPopup?.remove();
    subjectPopup = null;
    subjectActive = -1;
    subjectItems = [];
  }

  function highlightSubjectOption(index) {
    if (!subjectPopup || index < 0 || index >= subjectPopup.children.length) return;
    subjectPopup.children[subjectActive]?.classList.remove("is-active");
    subjectActive = index;
    const item = subjectPopup.children[index];
    item.classList.add("is-active");
    $("#subject-input")?.setAttribute("aria-activedescendant", item.id);
    if (item.offsetTop < subjectPopup.scrollTop) subjectPopup.scrollTop = item.offsetTop;
    else if (item.offsetTop + item.offsetHeight > subjectPopup.scrollTop + subjectPopup.clientHeight) {
      subjectPopup.scrollTop = item.offsetTop + item.offsetHeight - subjectPopup.clientHeight;
    }
  }

  function chooseSubject(value) {
    const input = $("#subject-input");
    if (!input) return;
    input.value = value;
    closeSubjectPopup();
    setReadiness();
  }

  function positionSubjectPopup() {
    const input = $("#subject-input");
    if (!subjectPopup || !input) return;
    const rect = ($("#subject-combo") || input).getBoundingClientRect();
    const below = window.innerHeight - rect.bottom - 8;
    const above = rect.top - 8;
    const useAbove = below < 160 && above > below;
    const available = Math.max(48, useAbove ? above : below);
    subjectPopup.style.width = `${rect.width}px`;
    subjectPopup.style.maxHeight = `${Math.min(320, available)}px`;
    subjectPopup.style.left = `${Math.max(4, Math.min(rect.left, window.innerWidth - rect.width - 4))}px`;
    subjectPopup.style.top = `${useAbove ? rect.top - subjectPopup.offsetHeight - 4 : rect.bottom + 4}px`;
  }

  function showSubjectPopup(showAll = false) {
    const input = $("#subject-input");
    if (!input) return;
    closeSelect();
    closeSubjectPopup();
    const query = showAll ? "" : input.value.trim().toLocaleLowerCase();
    const matches = state.subjects.filter((subject) => !query || subject.toLocaleLowerCase().includes(query));
    if (!matches.length) {
      if (!showAll) return;
      matches.push("");
    }
    const popup = document.createElement("div");
    popup.id = "subject-select-popup";
    popup.className = "select-popup";
    popup.setAttribute("role", "listbox");
    popup.style.fontSize = getComputedStyle(input).fontSize;
    popup.style.fontFamily = getComputedStyle(input).fontFamily;
    subjectPopup = popup;
    subjectItems = matches[0] === "" ? [] : matches;
    const currentValue = input.value.trim();
    if (!subjectItems.length) {
      const empty = document.createElement("div");
      empty.className = "select-popup-option";
      empty.setAttribute("role", "option");
      empty.setAttribute("aria-disabled", "true");
      empty.textContent = "尚無歷史個案代碼";
      popup.append(empty);
    } else {
      subjectItems.forEach((subject, index) => {
        const item = document.createElement("div");
        item.id = `subject-option-${index}`;
        item.className = "select-popup-option";
        item.setAttribute("role", "option");
        item.setAttribute("aria-selected", String(subject === currentValue));
        item.textContent = subject;
        item.addEventListener("pointerdown", (event) => event.preventDefault());
        item.addEventListener("click", () => chooseSubject(subject));
        popup.append(item);
      });
    }
    document.body.append(popup);
    input.setAttribute("aria-controls", popup.id);
    input.setAttribute("aria-expanded", "true");
    positionSubjectPopup();
    if (subjectItems.length) {
      const selectedIndex = subjectItems.indexOf(currentValue);
      highlightSubjectOption(selectedIndex >= 0 ? selectedIndex : 0);
    }
  }

  function closeSelect() {
    if (openSelect) {
      openSelect.removeAttribute("aria-controls");
      openSelect.removeAttribute("aria-activedescendant");
      openSelect.setAttribute("aria-expanded", "false");
    }
    selectPopup?.remove();
    openSelect = null;
    selectPopup = null;
    activeOption = -1;
    searchText = "";
    clearTimeout(searchTimer);
  }

  function highlightOption(index) {
    if (!selectPopup || index < 0 || index >= selectPopup.children.length) return;
    selectPopup.children[activeOption]?.classList.remove("is-active");
    activeOption = index;
    const item = selectPopup.children[index];
    item.classList.add("is-active");
    openSelect.setAttribute("aria-activedescendant", item.id);
    item.scrollIntoView({ block: "nearest" });
  }

  function chooseOption(index) {
    const select = openSelect;
    if (!select || !select.options[index] || select.options[index].disabled) return;
    const changed = select.selectedIndex !== index;
    select.selectedIndex = index;
    closeSelect();
    if (changed) {
      select.dispatchEvent(new Event("input", { bubbles: true }));
      select.dispatchEvent(new Event("change", { bubbles: true }));
    }
  }

  function showSelect(select) {
    if (select.disabled) return;
    closeSubjectPopup();
    closeSelect();
    openSelect = select;
    select.focus();
    const popup = document.createElement("div");
    popup.id = "records-select-popup";
    popup.className = "select-popup";
    popup.setAttribute("role", "listbox");
    popup.style.fontSize = getComputedStyle(select).fontSize;
    popup.style.fontFamily = getComputedStyle(select).fontFamily;
    selectPopup = popup;
    [...select.options].forEach((option, index) => {
      const item = document.createElement("div");
      item.id = `records-select-option-${index}`;
      item.className = "select-popup-option";
      item.setAttribute("role", "option");
      item.setAttribute("aria-selected", String(index === select.selectedIndex));
      item.setAttribute("aria-disabled", String(option.disabled));
      item.textContent = option.textContent;
      item.addEventListener("pointerdown", (event) => event.preventDefault());
      item.addEventListener("click", () => chooseOption(index));
      popup.append(item);
    });
    document.body.append(popup);
    select.setAttribute("aria-controls", popup.id);
    select.setAttribute("aria-expanded", "true");
    const rect = select.getBoundingClientRect();
    const below = window.innerHeight - rect.bottom - 8;
    const above = rect.top - 8;
    const useAbove = below < 160 && above > below;
    const available = Math.max(48, useAbove ? above : below);
    popup.style.width = `${rect.width}px`;
    popup.style.maxHeight = `${Math.min(320, available)}px`;
    popup.style.left = `${Math.max(4, Math.min(rect.left, window.innerWidth - rect.width - 4))}px`;
    popup.style.top = `${useAbove ? rect.top - popup.offsetHeight - 4 : rect.bottom + 4}px`;
    highlightOption(select.selectedIndex);
  }

  document.addEventListener("pointerdown", (event) => {
    if (!subjectPopup?.contains(event.target) && !$("#subject-combo")?.contains(event.target)) closeSubjectPopup();
    if (selectPopup?.contains(event.target)) return;
    const select = event.target.closest("select");
    if (!select) { closeSelect(); return; }
    if (event.button !== 0 || select.disabled) return;
    event.preventDefault();
    if (openSelect === select) closeSelect();
    else showSelect(select);
  });
  document.addEventListener("click", (event) => {
    const select = event.target.closest("select");
    if (!select) return;
    event.preventDefault();
    // Labels and assistive technology can activate a select without pointerdown.
    if (event.detail === 0 && openSelect !== select) showSelect(select);
  });
  document.addEventListener("keydown", (event) => {
    const select = event.target.closest("select");
    if (!select || select.disabled) return;
    if (event.key === "Tab") { closeSelect(); return; }
    if (event.key === "Escape" && openSelect === select) {
      event.preventDefault(); closeSelect(); return;
    }
    if (["Enter", " "].includes(event.key)) {
      event.preventDefault();
      if (openSelect === select) chooseOption(activeOption);
      else showSelect(select);
      return;
    }
    if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
      event.preventDefault();
      if (openSelect !== select) { showSelect(select); return; }
      let index = activeOption;
      const direction = event.key === "ArrowUp" || event.key === "End" ? -1 : 1;
      if (event.key === "Home") index = -1;
      else if (event.key === "End") index = select.options.length;
      do { index += direction; } while (index >= 0 && index < select.options.length && select.options[index].disabled);
      highlightOption(index);
      return;
    }
    if (openSelect === select && event.key.length === 1 && !event.ctrlKey && !event.altKey && !event.metaKey) {
      event.preventDefault();
      searchText += event.key.toLocaleLowerCase();
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => { searchText = ""; }, 700);
      const index = [...select.options].findIndex((option) => !option.disabled && option.textContent.toLocaleLowerCase().startsWith(searchText));
      highlightOption(index);
    }
  });
  document.addEventListener("focusout", (event) => {
    if (event.target === openSelect) closeSelect();
  });
  window.addEventListener("resize", () => {
    closeSelect();
    positionSubjectPopup();
  });
  window.addEventListener("scroll", (event) => {
    if (event.target !== selectPopup && openSelect) closeSelect();
    if (event.target !== subjectPopup && subjectPopup) closeSubjectPopup();
  }, true);

  document.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    const ripple = document.createElement("span");
    ripple.className = "pointer-ripple";
    ripple.setAttribute("aria-hidden", "true");
    ripple.style.left = `${event.clientX}px`;
    ripple.style.top = `${event.clientY}px`;
    document.body.append(ripple);
    ripple.addEventListener("animationend", () => ripple.remove(), { once: true });
  }, { passive: true });

  function toast(message) {
    const node = $("#toast");
    node.textContent = message;
    node.classList.add("visible");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => node.classList.remove("visible"), 3200);
  }

  function summaryFor(record, side = "") {
    const summaries = (record.summaries || []).filter((item) => !side || item.side === side);
    if (!summaries.length) return null;
    if (summaries.length === 1) return summaries[0];
    return summaries.reduce((acc, item) => {
      for (const key of ["confirmed_complete", "partial", "gap_segments"]) acc[key] += item[key] || 0;
      acc.rom_deg = item.rom_deg;
      return acc;
    }, { confirmed_complete: 0, partial: 0, gap_segments: 0, rom_deg: null });
  }

  function filteredRecords() {
    const subject = $("#filter-subject").value;
    const exercise = $("#filter-exercise").value;
    const side = $("#filter-side").value;
    return state.records.filter((record) => (!subject || record.subject_id === subject)
      && (!exercise || record.exercise === exercise)
      && (!side || (record.sides || []).includes(side)));
  }

  function fillSelect(selector, values, labels, keep = true) {
    const select = $(selector);
    const previous = keep ? select.value : "";
    select.replaceChildren();
    for (const [value, label] of values) {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = label;
      select.append(option);
    }
    if ([...select.options].some((option) => option.value === previous)) select.value = previous;
    else if (labels === "all") select.value = "";
    else if (select.options.length) select.selectedIndex = 0;
  }

  function updateFilters() {
    const currentSubject = $("#filter-subject").value;
    const currentExercise = $("#filter-exercise").value;
    const currentTrendSubject = $("#trend-subject").value;
    const subjects = [...new Set(state.records.map((record) => record.subject_id).filter(Boolean))].sort();
    state.subjects = subjects;
    fillSelect("#filter-subject", [["", "全部個案"], ...subjects.map((value) => [value, value])]);
    fillSelect("#filter-exercise", [["", "全部動作"], ...exerciseKeys.map((key) => [key, state.names.exerciseNames[key]])]);
    $("#filter-subject").value = subjects.includes(currentSubject) ? currentSubject : "";
    $("#filter-exercise").value = exerciseKeys.includes(currentExercise) ? currentExercise : "";
    const subjectOptions = subjects.map((value) => [value, value]);
    fillSelect("#trend-subject", subjectOptions.length ? subjectOptions : [["", "尚無個案"]], null, false);
    fillSelect("#trend-exercise", exerciseKeys.map((key) => [key, state.names.exerciseNames[key]]), null, false);
    const trendExercise = $("#trend-exercise").value;
    const trendSide = $("#trend-side").value;
    const eligibleSubjects = subjects.filter((subject) => state.records.some((record) =>
      record.subject_id === subject && record.exercise === trendExercise && (record.sides || []).includes(trendSide)
      && (record.summaries || []).some((summary) => summary.side === trendSide && summary.rom_deg !== null && summary.rom_deg !== undefined)));
    const trendSelect = $("#trend-subject");
    const preferredSubject = eligibleSubjects.includes(currentTrendSubject) ? currentTrendSubject : (eligibleSubjects[0] || subjects[0] || "");
    if (preferredSubject) trendSelect.value = preferredSubject;
  }

  function updateOverview() {
    const records = filteredRecords();
    $("#record-count").textContent = `${records.length} 筆`;
    $("#records-body").replaceChildren();
    $("#empty-state").classList.toggle("show", records.length === 0);
    const totalComplete = records.reduce((sum, record) => sum + (summaryFor(record)?.confirmed_complete || 0), 0);
    const gaps = records.filter((record) => (summaryFor(record)?.gap_segments || 0) > 0).length;
    const latest = [...records].reverse().map((record) => summaryFor(record)).find((summary) => summary?.rom_deg !== null && summary?.rom_deg !== undefined);
    $("#metric-sessions").textContent = records.length;
    $("#metric-complete").textContent = totalComplete;
    $("#metric-rom").textContent = latest ? latest.rom_deg.toFixed(1) : "—";
    $("#metric-gaps").textContent = gaps;
    for (const record of records) {
      const row = document.createElement("tr");
      row.dataset.id = record.record_id;
      row.classList.toggle("selected", state.selected === record.record_id);
      const values = [stamp(record.started_at), state.names.exerciseNames[record.exercise] || record.exercise,
        (record.sides || []).map((side) => state.names.sideNames[side] || side).join("、"), record.status];
      values.forEach((value, index) => {
        const cell = document.createElement("td");
        if (index === 3) {
          const badge = document.createElement("span");
          badge.className = `state ${record.status}`;
          badge.textContent = state.names.statusNames[record.status] || record.status;
          cell.append(badge);
        } else cell.textContent = value;
        row.append(cell);
      });
      const reviewCell = document.createElement("td");
      if (state.reviewable.has(record.record_id)) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "review-pill";
        button.textContent = "▶ 回看影片";
        button.title = "開啟同步回看視窗（含本機影片與骨架標註）";
        button.addEventListener("click", (event) => {
          event.stopPropagation();
          state.selected = record.record_id;
          updateOverview();
          renderDetail(record);
          openReview(record.record_id);
        });
        reviewCell.append(button);
      } else {
        const empty = document.createElement("span");
        empty.className = "review-none";
        empty.textContent = "無影片";
        reviewCell.append(empty);
      }
      row.append(reviewCell);
      row.addEventListener("click", () => { state.selected = record.record_id; updateOverview(); renderDetail(record); });
      $("#records-body").append(row);
    }
    if (!records.some((record) => record.record_id === state.selected)) state.selected = null;
    const current = records.find((record) => record.record_id === state.selected);
    if (current) renderDetail(current);
    else if (!state.selected) clearDetail();
  }

  function clearDetail() {
    $("#detail-subtitle").textContent = "選取上方場次查看";
    for (const id of ["detail-complete", "detail-partial", "detail-gaps", "detail-rom"]) $("#" + id).textContent = "—";
    $("#event-chart").innerHTML = '<div class="chart-placeholder">選取場次後顯示事件時間分布</div>';
    $("#detail-note").textContent = "「—」代表紀錄未提供該項資料，不代表 0。";
    const reviewButton = $("#review-button");
    if (reviewButton) {
      reviewButton.disabled = true;
      reviewButton.title = "請先選取含有本機影片與逐格證據的場次";
    }
  }

  function renderDetail(record) {
    const summary = summaryFor(record);
    const canReview = state.reviewable.has(record.record_id);
    const reviewButton = $("#review-button");
    if (reviewButton) {
      reviewButton.disabled = !canReview;
      reviewButton.title = canReview
        ? "開啟同步回看視窗（含本機影片與骨架標註）"
        : "此筆紀錄沒有對應的影片與逐格證據，無法同步回看";
    }
    $("#detail-subtitle").textContent = `${state.names.exerciseNames[record.exercise] || record.exercise} · ${stamp(record.started_at)}`;
    $("#detail-complete").textContent = metric(summary?.confirmed_complete, " 次");
    $("#detail-partial").textContent = metric(summary?.partial, " 次");
    $("#detail-gaps").textContent = metric(summary?.gap_segments, " 段");
    $("#detail-rom").textContent = metric(summary?.rom_deg === null || summary?.rom_deg === undefined ? null : summary.rom_deg.toFixed(1), "°");
    const events = record.events || [];
    const chart = $("#event-chart");
    chart.replaceChildren();
    if (!events.length) chart.innerHTML = '<div class="chart-placeholder">此場次沒有已結算事件</div>';
    else {
      const ordered = [...events].sort((a, b) => a.start_ms - b.start_ms);
      let cursor = 0;
      for (const event of ordered) {
        const gapMs = Math.max(0, event.start_ms - cursor);
        if (gapMs > 0) {
          const gap = document.createElement("div");
          gap.className = "event-gap";
          gap.style.flexGrow = gapMs;
          gap.title = `${(cursor / 1000).toFixed(1)}–${(event.start_ms / 1000).toFixed(1)} 秒 · 未結算事件`;
          chart.append(gap);
        }
        const bar = document.createElement("div");
        const side = state.names.sideNames[event.side] || event.side;
        const kind = { complete: "完整", partial: "部分", gap: "缺漏" }[event.kind] || event.kind;
        bar.className = `event-bar ${event.kind === "partial" ? "partial" : event.kind === "gap" ? "gap" : ""}`;
        bar.style.flexGrow = Math.max(1, event.end_ms - event.start_ms);
        bar.title = `${kind} · ${side} · ${(event.start_ms / 1000).toFixed(1)}–${(event.end_ms / 1000).toFixed(1)} 秒`;
        bar.setAttribute("aria-label", bar.title);
        chart.append(bar);
        cursor = Math.max(cursor, event.end_ms);
      }
      const trailingMs = Math.max(0, record.duration_ms - cursor);
      if (trailingMs > 0) {
        const gap = document.createElement("div");
        gap.className = "event-gap";
        gap.style.flexGrow = trailingMs;
        gap.title = `${(cursor / 1000).toFixed(1)}–${(record.duration_ms / 1000).toFixed(1)} 秒 · 未結算事件`;
        chart.append(gap);
      }
    }
    const uncertain = summary && summary.actual_complete_total === null;
    $("#detail-note").textContent = uncertain
      ? "此場次有無法判定片段；實際完整總數未知，請勿把已確認次數視為完整總數。"
      : "事件時間分布依紀錄的開始與結束時間呈現；缺漏事件不會補成成功結果。";
  }

  function renderTrend() {
    const subject = $("#trend-subject").value;
    const exercise = $("#trend-exercise").value;
    const side = $("#trend-side").value;
    const points = state.records.filter((record) => record.subject_id === subject && record.exercise === exercise && (record.sides || []).includes(side))
      .map((record) => ({ record, summary: (record.summaries || []).find((item) => item.side === side) }))
      .filter((item) => item.summary && item.summary.rom_deg !== null && item.summary.rom_deg !== undefined)
      .sort((a, b) => a.record.started_at.localeCompare(b.record.started_at));
    const target = $("#trend-chart");
    if (!points.length) { target.innerHTML = '<div class="chart-empty">目前沒有可繪製的 ROM 數值</div>'; return; }
    const width = 900, height = 270, left = 52, right = 20, top = 24, bottom = 47;
    const vals = points.map(({ summary }) => summary.rom_deg);
    let lo = Math.floor(Math.min(...vals) / 5) * 5, hi = Math.ceil(Math.max(...vals) / 5) * 5;
    if (lo === hi) { lo = Math.max(0, lo - 5); hi += 5; }
    const x = (i) => points.length === 1 ? width / 2 : left + i * (width - left - right) / (points.length - 1);
    const y = (v) => top + (hi - v) * (height - top - bottom) / (hi - lo);
    const lines = Array.from({ length: 5 }, (_, i) => {
      const value = hi - (hi - lo) * i / 4, py = y(value);
      return `<line class="chart-grid" x1="${left}" y1="${py}" x2="${width - right}" y2="${py}"/><text class="chart-label" x="${left - 9}" y="${py + 4}" text-anchor="end">${value.toFixed(0)}°</text>`;
    }).join("");
    const path = points.map((point, i) => `${i ? "L" : "M"} ${x(i)} ${y(point.summary.rom_deg)}`).join(" ");
    const nodes = points.map((point, i) => `<circle class="chart-point" cx="${x(i)}" cy="${y(point.summary.rom_deg)}" r="5"><title>${escapeXml(stamp(point.record.started_at))}: ${point.summary.rom_deg.toFixed(1)}°</title></circle><text class="chart-label" x="${x(i)}" y="${height - 15}" text-anchor="middle">${escapeXml(point.record.started_at.slice(5, 10))}</text>`).join("");
    target.innerHTML = `<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="跨場次活動度 ROM 折線圖">${lines}<path class="chart-line" d="${path}"/>${nodes}</svg>`;
  }

  function receiveRecords(data) {
    state.records = data.records || [];
    state.reviewable = new Set(data.reviewableIds || []);
    state.source = data.source || "本機紀錄庫";
    state.names = data;
    $("#source-label").textContent = state.source;
    updateFilters();
    updateOverview();
    renderTrend();
  }
  window.receiveRecords = receiveRecords;
  window.showError = (message) => toast(`載入失敗：${message}`);

  document.querySelectorAll(".nav-item").forEach((button) => button.addEventListener("click", () => {
    state.view = button.dataset.view;
    document.querySelectorAll(".nav-item").forEach((item) => {
      const active = item === button;
      item.classList.toggle("active", active);
      item.setAttribute("aria-selected", String(active));
    });
    $("#start-view").classList.toggle("hidden", state.view !== "start");
    $("#history-view").classList.toggle("hidden", state.view !== "history");
    $("#trends-view").classList.toggle("hidden", state.view !== "trends");
    $("#page-title").textContent = ({ start: "開始記錄", history: "紀錄小結", trends: "跨日趨勢" })[state.view];
    if (state.view === "trends") renderTrend();
  }));
  ["#filter-subject", "#filter-exercise", "#filter-side"].forEach((selector) => $(selector).addEventListener("change", updateOverview));
  ["#trend-subject", "#trend-exercise", "#trend-side"].forEach((selector) => $(selector).addEventListener("change", renderTrend));
  $("#refresh-button").addEventListener("click", async () => {
    try { receiveRecords(await window.pywebview.api.load_store()); toast("已重新載入本機紀錄。"); }
    catch (error) { toast(`載入失敗：${error.message || error}`); }
  });
  async function openReview(recordId) {
    if (!recordId) return;
    try {
      await window.pywebview.api.open_review(recordId);
      toast("已開啟同步回看視窗。");
    } catch (error) {
      toast(`無法開啟同步回看：${error.message || error}`);
    }
  }
  async function openJson() {
    try { receiveRecords(await window.pywebview.api.open_json()); }
    catch (error) { toast(`無法開啟紀錄：${error.message || error}`); }
  }
  $("#review-button").addEventListener("click", () => openReview(state.selected));
  const subjectInput = $("#subject-input");
  const subjectToggle = $("#subject-toggle");
  subjectInput.addEventListener("focus", () => { if (state.subjects.length) showSubjectPopup(false); });
  subjectInput.addEventListener("click", () => { if (state.subjects.length && !subjectPopup) showSubjectPopup(false); });
  subjectInput.addEventListener("input", () => {
    setReadiness();
    if (state.subjects.length) showSubjectPopup(false);
  });
  subjectInput.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && subjectPopup) { event.preventDefault(); closeSubjectPopup(); return; }
    if (event.key === "Tab") { closeSubjectPopup(); return; }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      if (!state.subjects.length) return;
      event.preventDefault();
      if (!subjectPopup) { showSubjectPopup(false); return; }
      const step = event.key === "ArrowDown" ? 1 : -1;
      highlightSubjectOption(Math.max(0, Math.min(subjectItems.length - 1, subjectActive + step)));
      return;
    }
    if (event.key === "Enter" && subjectPopup && subjectItems[subjectActive]) {
      event.preventDefault();
      chooseSubject(subjectItems[subjectActive]);
    }
  });
  subjectInput.addEventListener("blur", () => {
    setTimeout(() => {
      if (document.activeElement !== subjectInput && !$("#subject-combo")?.contains(document.activeElement)) closeSubjectPopup();
    }, 0);
  });
  subjectToggle.addEventListener("pointerdown", (event) => event.preventDefault());
  subjectToggle.addEventListener("click", () => {
    if (subjectPopup) closeSubjectPopup();
    else { subjectInput.focus({ preventScroll: true }); showSubjectPopup(true); }
  });
  $("#open-button").addEventListener("click", openJson);
  $("#history-open-button").addEventListener("click", openJson);
  $("#export-button").addEventListener("click", async () => {
    try {
      const result = await window.pywebview.api.export_json(filteredRecords().map((record) => record.record_id));
      if (!result.cancelled) toast(`已匯出 ${result.count} 筆紀錄。`);
    } catch (error) { toast(`匯出失敗：${error.message || error}`); }
  });
  function setReadiness() {
    const checked = [...document.querySelectorAll("[data-check]")].filter((input) => input.checked).length;
    const ready = checked === 3 && $("#subject-input").value.trim() && $("#date-input").value && $("#time-input").value;
    $("#check-count").textContent = `${checked}／3 項已核對`;
    $("#readiness-message").textContent = checked === 3 ? "三項準備均已人工核對；可選擇分析方式。" : `尚有 ${3 - checked} 項準備未核對。`;
    $("#readiness-message").classList.toggle("ready", checked === 3);
    $("#live-button").disabled = !ready;
    $("#video-button").disabled = !ready;
  }

  function updateExerciseGuide(resetChecks = true) {
    const exercise = $("#exercise-input").value;
    const guide = guides[exercise];
    const isTrunk = exercise === "trunk_side_bend";
    const side = $("#side-input");
    const previousSide = side.value;
    side.replaceChildren();
    const sideChoices = isTrunk ? [["both", "本人左右側"]] : [["left", "本人左側"], ["right", "本人右側"]];
    for (const [value, label] of sideChoices) {
      const option = document.createElement("option"); option.value = value; option.textContent = label; side.append(option);
    }
    side.value = sideChoices.some(([value]) => value === previousSide) ? previousSide : (isTrunk ? "both" : "right");
    side.disabled = isTrunk;
    if (resetChecks) document.querySelectorAll("[data-check]").forEach((input) => { input.checked = false; });
    $("#guide-title").textContent = guide.camera;
    $("#guide-caption").textContent = guide.camera;
    $("#camera-tag").textContent = guide.tag;
    $("#points-text").textContent = guide.points;
    $("#sequence-text").textContent = guide.sequence;
    $("#tip-text").textContent = guide.tip;
    $("#support-text").textContent = guide.support;
    $("#live-label").textContent = `Camo 即時${({knee_extension:"伸膝",elbow_flexion_extension:"屈伸肘",trunk_side_bend:"軀幹側彎"})[exercise]}分析`;
    $("#video-label").textContent = `使用${({knee_extension:"伸膝",elbow_flexion_extension:"屈伸肘",trunk_side_bend:"軀幹側彎"})[exercise]}影片分析`;
    setReadiness();
  }

  function setupStartForm(defaults) {
    state.defaults = defaults;
    const exercise = $("#exercise-input");
    exercise.replaceChildren();
    for (const [key, label] of Object.entries(state.names.exerciseNames || {})) {
      const option = document.createElement("option"); option.value = key; option.textContent = label; exercise.append(option);
    }
    exercise.value = defaults.exercise || "knee_extension";
    $("#subject-input").value = "";
    $("#date-input").value = defaults.date;
    const time = $("#time-input");
    time.replaceChildren();
    for (let hour = 0; hour < 24; hour++) for (let minute = 0; minute < 60; minute++) {
      const value = `${String(hour).padStart(2,"0")}:${String(minute).padStart(2,"0")}`;
      const option = document.createElement("option"); option.value = value; option.textContent = value; time.append(option);
    }
    time.value = defaults.time;
    updateExerciseGuide(false);
    exercise.addEventListener("change", () => updateExerciseGuide(true));
    $("#side-input").addEventListener("change", () => { document.querySelectorAll("[data-check]").forEach((input) => { input.checked = false; }); setReadiness(); });
    document.querySelectorAll("[data-check]").forEach((input) => input.addEventListener("change", setReadiness));
    ["#date-input", "#time-input"].forEach((selector) => $(selector).addEventListener("input", setReadiness));
    $("#time-input").addEventListener("change", setReadiness);
    $("#live-button").addEventListener("click", () => launchAnalysis("live"));
    $("#video-button").addEventListener("click", () => launchAnalysis("video"));
    setReadiness();
  }

  async function launchAnalysis(mode) {
    const payload = { subject: $("#subject-input").value.trim(), exercise: $("#exercise-input").value,
      side: $("#side-input").value, date: $("#date-input").value, time: $("#time-input").value,
      checks: Object.fromEntries([...document.querySelectorAll("[data-check]")].map((input) => [input.dataset.check, input.checked])) };
    $("#live-button").disabled = true; $("#video-button").disabled = true;
    $("#readiness-message").textContent = "正在開啟分析視窗…";
    try {
      await window.pywebview.api.open_analysis(payload, mode);
      toast(mode === "live" ? "已帶入場次資料並開啟即時分析。" : "已帶入場次資料並開啟影片分析。請在分析視窗選擇影片。");
    } catch (error) { toast(`無法開始分析：${error.message || error}`); }
    finally { setReadiness(); }
  }

  window.addEventListener("pywebviewready", async () => {
    try {
      const [data, defaults] = await Promise.all([window.pywebview.api.load_store(), window.pywebview.api.get_start_defaults()]);
      receiveRecords(data);
      setupStartForm(defaults);
    }
    catch (error) { window.showError(error.message || String(error)); }
  });
})();
