export default function ({ parentElement: host, data: d }) {
  const { cards, version } = d;
  const design = d.mode === "design";
  const key = (design ? "ae-design-v1-" : "ae-clarify-v1-") + version;
  const choices = design ? d.choices : ["通过", "不通过", "有歧义"];
  const el = document.createElement("div");
  el.className = "reader audit clarify" + (design ? " design-review" : "");
  host.appendChild(el);
  const $ = (s) => el.querySelector(s);
  const h = (s) =>
    String(s ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  const record = (v) => v && typeof v === "object" && !Array.isArray(v);
  const only = (v, keys) =>
    record(v) && Object.keys(v).every((k) => keys.includes(k));
  function parse(text) {
    const z = JSON.parse(text);
    if (
      !only(z, ["version", "index", "answers"]) ||
      z.version !== version ||
      !Number.isInteger(z.index) ||
      !cards[z.index] ||
      !only(
        z.answers,
        cards.map((c) => c.id),
      )
    )
      throw Error();
    for (const c of cards) {
      if (!Object.hasOwn(z.answers, c.id)) continue;
      const a = z.answers[c.id];
      if (
        !only(a, ["variants", "reason"]) ||
        typeof a.reason !== "string" ||
        !only(
          a.variants,
          c.variants.map((v) => v.id),
        ) ||
        Object.values(a.variants).some((v) => !choices.includes(v))
      )
        throw Error();
    }
    return z;
  }

  let state = { version, index: 0, answers: {} };
  let lastSaved = null,
    resumed = false,
    warning = "";
  try {
    lastSaved = localStorage.getItem(key);
    if (lastSaved !== null) state = parse(lastSaved);
    if (
      design &&
      d.resume &&
      !Object.values(state.answers).some(
        (a) => a.reason || Object.keys(a.variants).length,
      )
    ) {
      state = parse(JSON.stringify(d.resume));
      resumed = true;
    }
  } catch {
    warning = "无法读取本地进度，已暂停自动保存。请导出备份。";
  }
  const current = () => cards[state.index];
  const subject = (v) => v.label;
  const answer = () =>
    (state.answers[current().id] ??= { variants: {}, reason: "" });
  function done(c) {
    const a = state.answers[c.id];
    return !!a?.reason.trim() && c.variants.every((v) => a.variants[v.id]);
  }
  const count = () => cards.filter(done).length;
  function sync(save) {
    if (save && !warning) {
      try {
        if (localStorage.getItem(key) !== lastSaved) {
          warning = "其他页面已更新进度。已暂停自动保存，请先导出本页备份。";
        } else {
          const text = JSON.stringify(state);
          localStorage.setItem(key, text);
          lastSaved = text;
          resumed = false;
        }
      } catch {
        warning = "浏览器保存失败，请导出备份。";
      }
    }
    $("#storage").textContent =
      warning ||
      (resumed
        ? "已接续你上传的进度，填写后在本机自动保存。"
        : lastSaved === null
          ? "填写后自动保存在本机浏览器"
          : "已保存在本机浏览器");
    $("#storage").classList.toggle("hint", !!warning);
    $("#progress").textContent = `${count()} / ${cards.length} 题完成`;
    el.querySelectorAll("[data-page]").forEach((b, i) => {
      b.querySelector("span").textContent = done(cards[i])
        ? "✓"
        : String(i + 1);
    });
    if (design) {
      $("#meter").value = count();
      cards.forEach((card, i) => {
        $("#pick").options[i].textContent =
          (done(card) ? "✓ " : "") + (i + 1) + ". " + card.nav;
      });
    }
    $("#export").textContent =
      count() === cards.length
        ? design
          ? "导出条件复审结果"
          : "导出补审结果"
        : "导出进度";
    $("#next").textContent =
      count() === cards.length
        ? "完成并导出结果"
        : state.index + 1 < cards.length
          ? "下一题 →"
          : done(current())
            ? "回到未完成的题目"
            : "完成本题";
    $("#feedback").textContent = done(current())
      ? "本题已完成，可继续修改。"
      : "";
  }
  function download() {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(
      new Blob([JSON.stringify(state, null, 2)], { type: "application/json" }),
    );
    a.download = `AgentEval-${design ? "评分条件复审" : "补审"}${cards.length}题-已完成${count()}题.json`;
    el.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }
  const fold = (title, body) =>
    `<details><summary>${h(title)}</summary>${body}</details>`;
  const raw = (s) => (s ? fold("核对原文", `<pre>${h(s)}</pre>`) : "");
  const extracts = (list) =>
    list
      .map(
        (x) =>
          `<div class="extract"><b>${h(x.label)}</b><p>${h(x.zh)}</p>${raw(x.raw)}</div>`,
      )
      .join("");
  function navigation() {
    return design
      ? `<div class="jump"><button id="back" ${state.index === 0 ? "disabled" : ""}>← 上一题</button>
          <select id="pick" aria-label="选择评分条件">${cards.map((_, i) => `<option value="${i}" ${state.index === i ? "selected" : ""}></option>`).join("")}</select>
          <button id="skip">跳到未评题 →</button></div>`
      : `<div class="row">${cards.map((x, i) => `<button data-page="${i}" aria-pressed="${state.index === i}" title="${h(x.title)}"><span></span>${h(x.nav ?? x.title)}</button>`).join("")}</div>`;
  }
  function designMaterial(c) {
    return `
      <div class="row item-id"><small>${h(c.id)} · 第 ${state.index + 1} 题</small>
      ${c.source ? "<small>与交付补审使用同一份材料</small>" : ""}</div>
      <h1>${h(c.title)}</h1>
      <p class="task-context">${h(c.context)}</p>
      <div class="criterion">
        <p><b>上层评分组</b>　${h(c.group)}</p>
        <small>本组共 ${c.size} 条条件，全部满足得 ${h(c.weight)} 分，否则本组不得分。</small>
        <h3><span>请评审这条条件</span>${h(c.criterion)}</h3>
        ${fold("核对原题与评分条件原文", `<b>本项英文条件</b><pre>${h(c.en)}</pre><b>上层评分组</b><pre>${h(c.groupEn)}</pre><b>原题中文对照</b><p class="task-context">${h(c.taskCN)}</p><b>英文原题</b><pre>${h(c.taskEN)}</pre>`)}
      </div>
      ${extracts(c.references)}
      <h3 class="example-heading">交付示例${c.source ? " · " + h(c.source) : ""}</h3>
      ${extracts(c.excerpts)}
      ${c.extra.length ? fold("查看更多交付内容", extracts(c.extra)) : ""}
      ${c.aid.length ? fold("核对原题附件", extracts(c.aid)) : ""}
      <small>原始交付来自实际任务。实验副本只用来展示可能出现的写法，修改内容不归于原答题者。</small>`;
  }
  function guide(c) {
    const g = d.guides?.[c.id];
    if (!g) return `<p>${h(c.boundary)}</p>`;
    return `<div class="design-guide">
      <p class="focus-question">${h(g.question)}</p>
      <details><summary>看具体例子，理解这题在问什么</summary>
        <p>${h(g.facts)}</p><p>${h(g.compare)}</p>
      </details></div>`;
  }
  function draw() {
    const c = current(),
      a = answer(),
      pair = c.variants.length > 1;
    el.innerHTML = `
      <header>
        <div class="row"><a class="brand" target="_self" href="?"><span class="mark"><i></i><i></i><i></i></span>AgentEval</a>
        <a target="_self" href="?">返回首页</a><a target="_self" class="sibling" href="${design ? "?audit=review" : "?audit=design"}">${design ? "交付补审 · 4 题" : "条件复审 · 22 题"} ↗</a></div>
        <div class="row"><button id="load">导入续评</button><input type="file" hidden accept=".json,application/json" id="file">
        <button id="export"></button></div>
      </header>
      ${d.finalized ? '<p class="criterion">22 题完整答卷已归档。下方是本地表单，编辑不会改动归档。<a href="?audit=rules&amp;panel=human" target="_self">查看复审结果与资料核对 →</a></p>' : ""}
      ${d.submitted ? '<p class="criterion">已收到这 4 题的完整答卷，无需重填。下方显示当前浏览器的本地进度。<a href="?audit=design" target="_self">查看评分条件复审 →</a></p>' : ""}
      <div class="row spread review-head">
        <div class="row"><strong>${design ? "评分条件复审" : "交付补审"}</strong><small id="progress"></small></div>
        ${navigation()}
      </div>
      ${design ? `<progress id="meter" aria-label="已完成" max="${cards.length}" value="0"></progress>` : ""}
      <div class="review-grid"><section>
        ${
          design
            ? designMaterial(c)
            : `
        <h1>${h(c.title)}</h1>
        <p>${h(c.context)}</p>
        <div class="criterion"><h3>${h(c.criterion)}</h3>
        ${fold("查看上层评分组与英文原文", `<p>${h(c.group)}</p><b>本项条件</b><pre>${h(c.en)}</pre><b>评分组</b><pre>${h(c.groupEn)}</pre>`)}
        </div>
        ${pair ? `<div class="review-pair">${c.variants.map((v) => `<div class="extract"><b>${h(v.label)}</b><p>${h(v.zh)}</p>${raw(v.raw)}</div>`).join("")}</div>` : ""}
        <h3>${pair ? "两份交付共有的内容" : "交付内容"}</h3>
        ${extracts(c.excerpts)}
        ${c.extra.length ? fold("查看更多交付内容", extracts(c.extra)) : ""}
        ${c.aid.length ? fold("核对原题附件（未提供给评委）", extracts(c.aid)) : ""}
        <small>评委看到了原题、上层评分组、本项条件和这份交付的完整提取文本。这里节选与本项有关的内容。</small>`
        }
      </section>
      <aside class="box">
        <h2>${design ? "评分条件本身有问题吗？" : "你的判断"}</h2>
        ${design ? guide(c) + '<p class="brief">不必每题都找出问题。若标准已写清，只有交付没做到，可以选“不存在设计问题”。</p>' : `<p>${h(c.boundary)}</p>`}
        ${c.variants.map((v) => `<fieldset><legend>${h(subject(v))}</legend><div class="choices">${choices.map((value) => `<label><input type="radio" name="${h(v.id)}" value="${value}" ${a.variants[v.id] === value ? "checked" : ""}><span>${value}</span></label>`).join("")}</div></fieldset>`).join("")}
        <label for="reason"><b>判断理由</b> <small>必填</small></label>
        <textarea id="reason" rows="4" required placeholder="${design ? "哪句话让你能确定怎么判？若无法确定，缺少什么信息？" : pair ? "两份合写一段即可。哪些依据影响了你的判断？" : "哪条信息支持你的判断？有歧义也可以直接写。"}"></textarea>
        <div class="sub" id="feedback" role="status"></div>
        <button id="next" class="active"></button>
        <div class="sub" id="storage" role="status"></div>
        <small>完成后请在会话中上传导出的 JSON 文件。补审不会改动原有标签或分数。</small>
      </aside></div>`;
    $("#reason").value = a.reason;
  }
  function nextIncomplete() {
    return cards
      .map((_, offset) => (state.index + offset + 1) % cards.length)
      .find((i) => !done(cards[i]));
  }
  function show(index) {
    state.index = index;
    draw();
    sync(true);
    el.scrollIntoView({ block: "start" });
  }
  el.oninput = (e) => {
    if (e.target.id === "reason") answer().reason = e.target.value;
    else if (e.target.type === "radio")
      answer().variants[e.target.name] = e.target.value;
    else return;
    sync(true);
  };
  el.onchange = async (e) => {
    if (e.target.id === "pick") return show(Number(e.target.value));
    if (e.target.id !== "file") return;
    const f = e.target.files[0];
    if (!f) return;
    e.target.value = "";
    let incoming;
    try {
      incoming = parse(await f.text());
    } catch {
      alert(
        "文件格式或题目版本不匹配。请选择本页导出的 JSON，现有进度已保留。",
      );
      return;
    }
    if (
      Object.values(state.answers).some(
        (a) => a.reason || Object.keys(a.variants).length,
      ) &&
      !confirm("导入将替换本页的本地进度。请先确认已导出备份，是否继续？")
    )
      return;
    state = incoming;
    show(state.index);
  };
  el.onclick = (e) => {
    const button = e.target.closest("button");
    if (!button) return;
    if (button.id === "back") return show(Math.max(0, state.index - 1));
    if (button.id === "skip") {
      const pos = nextIncomplete();
      if (pos === undefined || pos === state.index) {
        $("#feedback").textContent =
          pos === undefined ? "全部完成，可导出结果。" : "只剩这一题未完成。";
        return;
      }
      return show(pos);
    }
    if (button.id === "load") return $("#file").click();
    if (button.id === "export") return download();
    if (button.hasAttribute("data-page"))
      return show(Number(button.dataset.page));
    if (button.id !== "next") return;
    const missing = current().variants.find((v) => !answer().variants[v.id]);
    if (missing || !answer().reason.trim()) {
      $("#feedback").textContent = missing
        ? `请为“${subject(missing)}”选择判断。`
        : "请先填写判断理由。";
      (missing ? $("input[name='" + missing.id + "']") : $("#reason")).focus();
      return;
    }
    const next = nextIncomplete();
    return next === undefined ? download() : show(next);
  };
  draw();
  sync(false);
}
