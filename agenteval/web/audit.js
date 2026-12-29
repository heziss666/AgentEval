export default function ({ parentElement: host, data: d }) {
  const el = document.createElement("div");
  el.className = "reader audit";
  host.appendChild(el);
  const $ = (s) => el.querySelector(s),
    all = (s) => Array.from(el.querySelectorAll(s)),
    h = (s) =>
      String(s ?? "")
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;");
  const button = (label, act, cls = "", disabled = false) =>
    '<button class="' +
    cls +
    '" data-do="' +
    h(act) +
    '" ' +
    (disabled ? "disabled" : "") +
    ">" +
    h(label) +
    "</button>";
  const pill = (text, tone = "") =>
    '<span class="badge ' + tone + '">' + h(text) + "</span>";
  const fold = (summary, html) =>
    "<details><summary>" + h(summary) + "</summary>" + html + "</details>";
  const raw = (title, body) => fold(title, "<pre>" + h(body) + "</pre>");
  const join = (a, f) => a.map(f).join("");
  const links = (pairs) =>
    pairs.length
      ? join(
          pairs,
          ([loc, text]) =>
            '<div class="quote"><b>文件 ' +
            h(loc.replace(".", " · 提取行 ")) +
            "</b><pre>" +
            h(text) +
            "</pre></div>",
        )
      : "<p>这条判词没有提供可定位的引文。判断内容缺失时允许没有引文。</p>";
  const extracts = (xs) =>
    join(
      xs,
      (x) =>
        '<div class="extract">' +
        h(x.zh) +
        fold("核对交付原文与位置", links(x.lines)) +
        "</div>",
    );
  const choice = (name, labels, current) =>
    '<div class="choices">' +
    join(
      labels,
      (v) =>
        '<label><input type="radio" name="' +
        name +
        '" value="' +
        h(v) +
        '" ' +
        (current === v ? "checked" : "") +
        "><span>" +
        h(v) +
        "</span></label>",
    ) +
    "</div>";
  const verdict = (v) => (v === "PASS" ? "通过" : "不通过");
  const link = (url, text) =>
    '<a target="_self" href="' + h(url) + '">' + h(text) + "</a>";
  const header = (body) =>
    '<header><a class="brand" target="_self" href="?"><span class="mark"><i></i><i></i><i></i></span>AgentEval</a><div class="row">' +
    body +
    "</div></header>";
  const nav =
    d.navigation ||
    header(
      link("?#cases", "五维可靠性") +
        "　" +
        link("?audit=results", "判词核查") +
        "　" +
        link("?audit=rules", "原题评分标准") +
        "　" +
        link("?audit=review", "人工复审"),
    );
  const top = () => {
    el.scrollIntoView({ block: "start" });
  };
  const saveFile = (name, obj) => {
    const a = document.createElement("a"),
      url = URL.createObjectURL(
        new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" }),
      );
    a.href = url;
    a.download = name;
    el.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  };
  if (d.cards) {
    const { cards, version } = d,
      previous =
        "c61807273d33e21d77e933299b1dc7d20ec161ce85fe6b23897854866e5c4db6",
      key = "ae-blind330-" + version;
    // Older progress files also contain structured answers. Keep them intact.
    const options = {
      grade: ["通过", "不通过", "信息不足或有歧义"],
      rule: ["条件清楚", "要求有歧义", "条件有缺漏或冲突", "信息不足"],
      judge: ["判定合理", "判定有误", "难以确定"],
      evidence: [
        "依据充分",
        "仅位置写错",
        "证据不够",
        "核心事实或计算有误",
        "局部事实偏差",
        "事实正确但推理不成立",
        "无法核实",
      ],
      cause: [
        "未发现问题",
        "评委判断",
        "评分条件",
        "两者都有",
        "交付提取或样本",
        "暂时无法确定",
      ],
    };
    const tags = [
      "答非所问",
      "漏核一项",
      "对象或编号混淆",
      "未查生效记录",
      "引用定位错误",
      "无依据的事实",
      "计算错误",
      "推理不成立",
      "忽略否定或矛盾",
      "同义表达争议",
      "标准边界不清",
      "其他",
    ];
    const validate = (z) => {
      if (z?.version === previous) z = { ...z, version };
      if (
        !z ||
        z.version !== version ||
        !z.answers ||
        Array.isArray(z.answers) ||
        typeof z.answers !== "object" ||
        !Number.isInteger(z.index) ||
        !cards[z.index]
      )
        throw Error("版本或题号不匹配");
      for (const [id, a] of Object.entries(z.answers)) {
        if (
          !cards.some((c) => c.id === id) ||
          !a ||
          typeof a !== "object" ||
          Array.isArray(a)
        )
          throw Error("题目不匹配");
        for (const [k, v] of Object.entries(a)) {
          if (
            Object.hasOwn(options, k)
              ? !options[k].includes(v)
              : k === "tags"
                ? !Array.isArray(v) || !v.every((t) => tags.includes(t))
                : k === "opened"
                  ? typeof v !== "boolean"
                  : ["note", "rewrite"].includes(k)
                    ? typeof v !== "string"
                    : true
          )
            throw Error("选项无效");
        }
        if (a.opened && !a.grade) throw Error("缺少第一步判断");
      }
      return z;
    };
    let state = { version, index: 0, answers: {} },
      warn = "";
    try {
      const old =
        localStorage.getItem(key) ??
        localStorage.getItem("ae-blind330-" + previous);
      if (old) state = validate(JSON.parse(old));
    } catch {
      warn = "本地进度不可用，请先导出备份。";
    }
    const current = () => (state.answers[cards[state.index].id] ??= {});
    const oldComplete = (a) => Object.keys(options).every((k) => a[k]);
    const done = (c) => {
      const a = state.answers[c.id];
      return !!(a?.opened && a.grade && (a.note?.trim() || oldComplete(a)));
    };
    const priorAnswers = (a) => {
      const old = [
        ["评分条件", a.rule],
        ["条件修改建议", a.rewrite],
        ["评委判定", a.judge],
        ["证据", a.evidence],
        ["问题归属", a.cause],
        ["具体错因", a.tags?.join("、")],
      ].filter(([, value]) => value);
      return old.length
        ? fold(
            "查看之前填写的内容（已保留）",
            join(
              old,
              ([name, value]) => "<p><b>" + name + "</b>　" + h(value) + "</p>",
            ),
          )
        : "";
    };
    const total = () => cards.filter(done).length;
    function save() {
      if (!warn)
        try {
          localStorage.setItem(key, JSON.stringify(state));
        } catch {
          warn = "保存失败，请导出进度。";
        }
      $("#storage").textContent = warn || "已保存在本机浏览器";
      $("#progress").textContent = total() + " / " + cards.length + " 已完成";
      $("#bar").value = total();
      all(".index button").forEach((n, i) =>
        n.classList.toggle("complete", !!done(cards[i])),
      );
      if ($("#unlock")) $("#unlock").disabled = !current().grade;
      if ($("#noteState"))
        $("#noteState").textContent = done(cards[state.index])
          ? "本题已完成，可继续修改原因。"
          : "写下原因后，这题会自动计为已完成。";
    }
    function draw() {
      const i = state.index,
        c = cards[i],
        a = current();
      el.innerHTML =
        header(
          '<span id="storage" class="sub"></span>' +
            button("导入续评", "import") +
            button("导出进度", "export", "active") +
            '<input hidden type="file" id="import" accept=".json">',
        ) +
        '<div class="row spread"><h2>匿名复审　' +
        (i + 1) +
        " / " +
        cards.length +
        '</h2><b id="progress"></b></div><progress id="bar" max="' +
        cards.length +
        '"></progress>' +
        '<div class="index">' +
        join(cards, (x, j) =>
          button(j + 1, "go:" + j, i === j ? "active" : ""),
        ) +
        "</div>" +
        '<div class="row spread"><small>先独立判断交付，再看匿名判词，写下你的理由即可。</small>' +
        button("找未完成题", "todo") +
        "</div>" +
        "<h1>" +
        h(c.title) +
        '</h1><div class="auditgrid"><section><p>' +
        h(c.context) +
        "</p>" +
        '<div class="criterion"><small>本题唯一评分条件</small><h3>' +
        h(c.criterion) +
        '</h3><div class="sub">上层背景　' +
        h(c.group) +
        "</div>" +
        raw("对照英文条件和上层问题", c.en + "\n\n" + c.groupEn) +
        "</div>" +
        "<h3>交付内容 · 中文对照</h3>" +
        extracts(c.excerpt) +
        (c.aid
          ? '<div class="hint"><b>辅助核对</b>　' + h(c.aid) + "</div>"
          : "") +
        '<p class="sub">仅展示相关节选。评委看到了原题、该版交付提取全文、组问题和一条评分条件。辅助复算和原题附件未单独送评。</p></section>' +
        "<aside>" +
        (a.opened
          ? "<h3>① 你的独立判断　" + pill(a.grade) + "</h3>"
          : "<h3>① 按原条件，这份交付能通过吗？</h3>" +
            choice("grade", options.grade, a.grade)) +
        (a.opened
          ? '<div id="verdict"><h3>② 再核查匿名判词</h3><div class="opinion">' +
            pill("评委判为" + verdict(c.actual)) +
            "<p>" +
            h(c.judgeText) +
            "</p>" +
            '<div class="sub">评委提供的定位　' +
            (join(c.refs, ([loc]) =>
              h("文件 " + loc.replace(".", " 第 ") + " 行　"),
            ) || "未提供引文") +
            "</div>" +
            raw("评委原话", c.raw) +
            fold(
              "评委实际引用的原文 · " + c.refs.length + " 处",
              links(c.refs),
            ) +
            "</div>" +
            priorAnswers(a) +
            '<label for="note"><b>你怎么看？写下理由即可</b></label>' +
            '<textarea id="note" rows="5" placeholder="你同意评委的说法吗？为什么？如果评分条件有问题，也可以直接写在这里。">' +
            h(a.note) +
            '</textarea><div class="sub" id="noteState" role="status"></div></div>'
          : '<button id="unlock" class="active" data-do="unlock">确认独立判断，查看匿名判词 →</button><p class="sub">确认后第一步判断会锁定。如果看过判词后改变了看法，可以写在理由里。</p>' +
            priorAnswers(a)) +
        '</aside></div><div class="row spread bottom">' +
        button("← 上一题", "go:" + (i - 1), "", !i) +
        button("跳到下一道未完成", "todo") +
        (i + 1 < cards.length
          ? button("下一题 →", "go:" + (i + 1), "active")
          : button("导出全部进度", "export", "active")) +
        '</div><div class="sub">进度保存在当前浏览器。完成后导出进度，把 JSON 文件交给助手按原文分类。不会改动既有盲评和成绩。</div>';
      save();
    }
    el.oninput = (e) => {
      const n = e.target,
        a = current();
      if (n.name === "grade" && !a.opened) a.grade = n.value;
      if (n.id === "note" && a.opened) a.note = n.value;
      save();
    };
    el.onchange = async (e) => {
      if (e.target.id !== "import") return;
      const picker = e.target,
        f = picker.files[0];
      if (!f) return;
      try {
        const next = validate(JSON.parse(await f.text()));
        if (
          Object.values(state.answers).some((a) => Object.keys(a).length) &&
          !confirm("导入会替换当前浏览器中的这份进度。请确认已有备份。")
        )
          return;
        state = next;
        warn = "";
        draw();
        top();
      } catch {
        alert("导入失败，请选择这一版复审页导出的 JSON。当前进度未修改。");
      } finally {
        picker.value = "";
      }
    };
    el.onclick = (e) => {
      const action = e.target.closest("[data-do]")?.dataset.do;
      if (!action) return;
      if (action === "export")
        return saveFile("AgentEval-匿名复审-" + total() + "题.json", state);
      if (action === "import") return $("#import").click();
      if (action === "unlock") {
        if (!current().grade) return;
        current().opened = true;
        draw();
        $("#verdict").scrollIntoView({ block: "nearest" });
        return;
      }
      if (action === "todo") {
        const j = Array.from(
          { length: cards.length },
          (_, n) => (state.index + n + 1) % cards.length,
        ).find((n) => !done(cards[n]));
        if (j === undefined) {
          alert("全部复审已完成，请导出进度。");
          return;
        }
        state.index = j;
      } else if (action.startsWith("go:"))
        state.index = Number(action.slice(3));
      draw();
      top();
    };
    draw();
    return;
  }
  const releaseHelp = attachHelp(el);
  if (d.overview) {
    const pane = (view, params = null) => audit({ ...d, view }, params);
    el.classList.add("combined-review");
    el.innerHTML =
      nav +
      ["insights", "cases", "results", "rules"]
        .map(
          (section) =>
            '<div class="study-section" id="overview-' +
            section +
            '">' +
            pane(section) +
            "</div>",
        )
        .join("");
    const releasePage = sectionScroll(el, host, d.view, pane);
    return () => {
      releaseHelp();
      releasePage();
      el.remove();
    };
  }
  audit(d);
  return () => {
    releaseHelp();
    el.remove();
  };
  function audit(d, paramsOverride) {
    if (!d.revision?.taxonomy) {
      el.innerHTML =
        nav +
        '<section class="analysis"><p>本机暂时无法读取已复核的分类数据。</p></section>';
      return;
    }
    const { cases, quality } = d;
    // The archive also retains superseded classifications. Keep them out of
    // both the reader and the filtered exports without mutating the archive.
    const rows = d.rows.map(
      ({
        prior,
        reviewGrade,
        previousFinding,
        cause,
        tags,
        coverage,
        ...row
      }) => row,
    );
    const criteria = Object.fromEntries(
      Object.entries(d.criteria).map(([id, { prior, kind, ...g }]) => [id, g]),
    );
    const merged = !!d.revision.merged;
    const missing = merged ? d.missing || [] : [];
    const rules = d.view === "rules";
    const labels = ["DeepSeek", "Kimi", "Qwen"];
    const opts = (id, label, vals, initial = "") =>
      '<select aria-label="' +
      label +
      '" id="' +
      id +
      '"><option value="">' +
      label +
      "</option>" +
      join(
        vals,
        (x) =>
          "<option " +
          (x[0] === initial ? "selected" : "") +
          ' value="' +
          h(x[0]) +
          '">' +
          h(x[1]) +
          "</option>",
      ) +
      "</select>";
    const simple = (id, label, vals, init) =>
      opts(
        id,
        label,
        vals.map((x) => [x, x]),
        init,
      );
    const tbl = (cols, body) =>
      '<div class="scroll"><table><thead><tr>' +
      join(cols, (t) => "<th>" + h(t) + "</th>") +
      "</tr></thead><tbody>" +
      join(
        body,
        (r) => "<tr>" + join(r, (v) => "<td>" + v + "</td>") + "</tr>",
      ) +
      "</tbody></table></div>";
    const rate = (n, total) =>
      total
        ? n + " / " + total + " · " + ((100 * n) / total).toFixed(1) + "%"
        : "—";
    const groups = Object.values(criteria).filter(
      (g) => !rules || g.status !== "暂无建议",
    );
    const view = (key, what = "results") =>
      "?audit=" + what + "&criterion=" + encodeURIComponent(key);
    const target = new URLSearchParams(location.search).get("criterion") || "";
    const init = groups.find((g) => g.key === target)?.key || "";
    const byName = (x) => [...new Set(x)].filter(Boolean);
    const caseUrl = (key, source) =>
      "?task=" +
      encodeURIComponent(key.split(".")[0]) +
      "#cases/" +
      encodeURIComponent(key) +
      "/" +
      (source === "原件" ? "原件复核" : "五维");
    const sampleName = (r) => {
      const c = cases[r.code];
      const version =
        r.source === "原件"
          ? "原件"
          : c.version === "equivalent"
            ? "同义正例"
            : r.expected === "PASS"
              ? "正例"
              : "反例";
      return c.sample ? c.sample + " " + version : version;
    };
    const roundName = (r) =>
      "第 " + r.round + " 轮" + (r.supplement ? "（补评）" : "");
    function countMethod() {
      const originals = rows.filter((r) => r.source === "原件");
      const copies = rows.filter((r) => r.source === "副本");
      const originalCodes = byName(originals.map((r) => r.code));
      const repeated = byName(
        originals.filter((r) => +r.round > 1).map((r) => r.code),
      ).length;
      const copyCodes = byName(copies.map((r) => r.code));
      const reviewed = rows.filter((r) => r.human).length;
      const confirmed = rows.filter((r) => cases[r.code].referenceReview);
      const tasks = byName(
        Object.values(criteria).map((g) => g.key.split(".")[0]),
      );
      return (
        `<p>抽查 ${tasks.length} 道题的 ${Object.keys(criteria).length} 条原子评分条件，共 ${rows.length} 条有效判词。未抽查的条件不计入统计。</p>` +
        `<p>原始交付复核 ${originalCodes.length} 项，共 ${originals.length} 条有效判词，按最终复核意见对照。` +
        (repeated
          ? `其中 ${repeated} 项判了两轮，每轮各计一次，因此比单轮样本占比更高。`
          : "") +
        (missing.length
          ? `另有 ${missing.length} 次未通过校验，单列待核实，不计入判词数和错误率。`
          : "") +
        `实验副本 ${copyCodes.length} 份，覆盖 ${byName(copies.map((r) => r.key)).length} 条条件，共 ${copies.length} 条有效判词，按设计者预设对照。共用反例只计一份。</p>` +
        `<p>人工直接复审了 ${reviewed} 条判词，其余 ${rows.length - reviewed} 条由助手核查。` +
        (confirmed.length
          ? link(
              "?audit=results&human=reference",
              `另有 ${byName(confirmed.map((r) => r.key)).length} 条条件的 ${byName(confirmed.map((r) => r.code)).length} 份样本经人工补审`,
            ) + "，只确认交付是否满足条件，不等于逐条复核了评委的判词。"
          : "") +
        "核查意见不改动原评分或参考。</p>"
      );
    }
    function pending(items) {
      if (!items.length) return "";
      return fold(
        items.length + " 次判定未通过校验，待核实（未计入统计）",
        tbl(
          ["样本与条件", "交付", "评委", "轮次", "情况"],
          items.map((item) => [
            link(caseUrl(item.key, "原件"), item.uid + " · " + item.key + " →"),
            h(item.agent),
            h(item.judge),
            h(roundName(item)),
            '<span class="missing-note">' + h(item.note) + "</span>",
          ]),
        ),
      );
    }
    const field = rules ? "risk" : "finding";
    const types = (rules ? groups : rows).map((r) => r[field]).filter(Boolean);
    const parentTypes = byName(types.map((t) => t.category));
    function typeFilters() {
      return (
        simple(
          "category",
          rules ? "全部设计风险" : "全部判词分类",
          parentTypes,
        ) + simple("detail", "全部二级分类", byName(types.map((t) => t.detail)))
      );
    }
    function typeLine(type) {
      return type
        ? '<div class="type-line"><b>' +
            term(type.category + " › " + type.detail, type.definition) +
            "</b></div>"
        : "";
    }
    const query = paramsOverride || new URLSearchParams(location.search);
    const subsetName = query.get("subset");
    const slices = {
      first: ["可比原件 · 人工初判、只取首轮、三家齐全，共 82 项", "budget"],
      repeated: ["同一副本两次都偏离 · Qwen", "warnings"],
      unanimous: [
        "三家都符合参考，至少一家的依据有问题 · 每组含三家判词",
        "outreach",
      ],
      missed: ["同一版本、同一轮三家都偏离参考", "grants"],
      standards: ["复核后列入设计风险，判定从未偏离参考", "rates"],
    };
    const sliceKeys = d.research?.subsets?.[subsetName];
    const subset =
      Array.isArray(sliceKeys) && rules === (subsetName === "standards")
        ? new Set(sliceKeys)
        : null;
    const scope =
      !rules && ["原件", "副本"].includes(query.get("scope"))
        ? query.get("scope")
        : "";
    const detailView =
      !!subset ||
      query.has("list") ||
      !!init ||
      [
        "category",
        "detail",
        "judge",
        "source",
        "grade",
        "standard",
        "dim",
        "filter",
        "human",
      ].some((k) => query.get(k));
    const routeUrl = (params = {}) => {
      const url = new URLSearchParams({ audit: d.view });
      if (scope) url.set("scope", scope);
      if (query.get("fine") === "1") url.set("fine", "1");
      for (const [key, value] of Object.entries(params)) {
        if (value) url.set(key, value);
        else url.delete(key);
      }
      return "?" + url;
    };
    const drillUrl = (filters = {}) =>
      h(routeUrl({ list: "1", source: scope, ...filters }));
    const linkTo = (filters, body, cls = "", tooltip = "") =>
      `<a target="_self" class="${cls}" href="${drillUrl(filters)}"` +
      (tooltip
        ? ` aria-label="${h(tooltip)}"` +
          (body.includes("data-help") ? "" : ` data-help="${h(tooltip)}"`)
        : "") +
      `>${body}</a>`;
    const grouped = (set, key) => {
      const map = new Map();
      for (const r of set) {
        const name = r[field]?.[key];
        if (!name) continue;
        if (!map.has(name)) map.set(name, []);
        map.get(name).push(r);
      }
      return [...map].sort(([, a], [, b]) => b.length - a.length);
    };
    const design = d.designReview;
    const reviews = Object.values(design?.records || {}).sort(
      (a, b) => a.number - b.number,
    );
    const states = reviews.length
      ? ["复核后列入", "仅初筛"]
      : ["具体建议", "待澄清"];
    const retained = reviews.filter((r) => criteria[r.key].risk);
    const flagsBy = (who) =>
      retained.filter((r) => criteria[r.key].reviewer === who).length;
    const humanURL = (key = "", label = "") =>
      routeUrl({ audit: "rules", panel: "human", criterion: key, label });
    function reviewLink(key) {
      const item = design?.records?.[key];
      return item
        ? '<div class="design-lookup">' +
            link(
              humanURL(key),
              "人工复审 · " +
                item.label +
                (criteria[key].followUp
                  ? "　助手补判 · " + (criteria[key].risk ? "列入" : "不列入")
                  : "") +
                "　查看原话与核对 →",
            ) +
            "</div>"
        : "";
    }
    function reviewStrip() {
      if (!reviews.length) return "";
      return (
        '<div class="human-strip"><strong>人工复审 · ' +
        reviews.length +
        " 条</strong><span>" +
        Object.entries(design.totals)
          .map(([label, n]) => h(label) + " " + n)
          .join("　") +
        "</span>" +
        link(humanURL(), "查看逐条核对 →") +
        "</div>"
      );
    }
    function humanPage() {
      if (!reviews.length) {
        el.innerHTML =
          nav + "<p>完整答卷或资料核对记录未就绪，暂不显示人工统计。</p>";
        return;
      }
      const picks = ["存在设计问题", "不存在设计问题", "难以确定"];
      const single = reviews.find((r) => r.key === target);
      const selectedLabel = picks.includes(query.get("label"))
        ? query.get("label")
        : "";
      const list = single
        ? [single]
        : reviews.filter((r) => !selectedLabel || r.label === selectedLabel);
      const buttons = ["", ...picks]
        .map(
          (label, i) =>
            '<a target="_self" class="' +
            (!single && label === selectedLabel ? "current" : "") +
            '" href="' +
            h(humanURL("", label)) +
            '">' +
            h(label || "全部") +
            " <b>" +
            (label ? design.totals[label] : reviews.length) +
            "</b></a>",
        )
        .join("");
      const card = (r) => {
        const g = criteria[r.key];
        const color = ["concern", "clear", "open"][picks.indexOf(r.label)];
        const disposition = g.risk ? "列入潜在设计问题" : "不列入潜在设计问题";
        return `<details class="human-item" ${single ? "open" : ""}>
          <summary><small>${r.number} · ${h(r.key)}</small><strong>${h(r.topic)}</strong>
            <span class="design-label ${color}">${h(r.label)}</span></summary>
          <div class="decision-note">
            <small>人工原话</small><p>${h(r.reason)}</p>
            <small>资料核对与助手解读</small><p>${h(r.check)}</p>
            ${g.followUp ? "<small>助手补判 · " + disposition + "</small><p>" + h(g.followUp) + "</p>" : ""}
          </div>
          <div class="criterion"><small>原始评分条件 · ${h(r.key)}</small><h3>${h(r.criterion)}</h3>
            ${fold("查看上层组与原文", "<p>" + h(r.group) + "</p><pre>" + h(g.item + "\n" + g.group) + "</pre>")}
          </div>
          ${fold("核对题目与交付示例" + (r.source ? " · " + h(r.source) : ""), "<p>" + h(r.context) + "</p>" + join(r.evidence, (x) => "<b>" + h(x.label) + "</b><p>" + h(x.zh) + "</p>" + (x.raw ? raw("核对原文", x.raw) : "")))}
          <div class="row design-links">
            <span>初筛 · ${h(r.initial)}</span>
            ${g.risk ? link(view(r.key, "rules"), "查看设计问题 →") : "<span>" + disposition + "</span>"}
            ${link(view(r.key), "查看判词与证据 →")}
            ${link("?task=" + r.key.split(".")[0] + "#rubric/" + r.key, "双 Agent 交付 →")}
            ${single ? "" : link(humanURL(r.key), "单条链接 →")}
          </div></details>`;
      };
      const matrix = tbl(
        ["助手初筛", ...picks],
        Object.entries(design.counts).map(([name, counts]) => [
          h(name),
          ...counts,
        ]),
      );
      el.innerHTML =
        nav +
        `<section class="analysis design-human">
        <div class="row spread intro"><h1>评分条件人工复审</h1>${link("?audit=rules", "返回设计问题总览 →")}</div>
        <nav class="human-filters">${buttons}</nav>
        <small>以上保留人工原票。对难以确定的 3 条，助手补判 ${flagsBy("助手补判")} 条列入、1 条不列入。合计 ${retained.length} 条列入潜在设计问题。</small>
        ${single ? "" : fold("与助手初筛对照", matrix + "<p>10 条待澄清全部纳入，8 条具体建议按四类各选两条，另从初筛未列为问题的条件中随机抽 4 条。样本比例不能当作题库缺陷率。</p>")}
        <div class="human-cards">${join(list, card)}</div></section>`;
      el.onkeydown = handleMenuKey;
      el.onclick = closeMenuOutside;
    }
    if (
      rules &&
      (query.get("panel") === "human" ||
        (target && design?.records?.[target] && !criteria[target].risk))
    ) {
      humanPage();
      return;
    }

    function issueMap() {
      const data = rows.filter((r) => !scope || r.source === scope);
      const perModel = labels.map((m) => data.filter((r) => r.judge === m));
      const issues = data.filter((r) => r.finding);
      const fine = query.get("fine") === "1";
      const groupBy = fine ? "detail" : "category";
      const parts = grouped(issues, groupBy).map(([name, set]) => ({
        name,
        set,
        counts: labels.map((m) => set.filter((r) => r.judge === m).length),
      }));
      const max = Math.max(1, ...parts.flatMap((p) => p.counts));
      const toggle = (param, options, current) =>
        '<div class="scope-pick">' +
        join(
          options,
          ([k, name]) =>
            `<a href="${h(routeUrl({ [param]: k }))}#results" target="_self" data-chart="results" ${current === k ? 'aria-current="true"' : ""}>${name}</a>`,
        ) +
        "</div>";
      const buttonRow =
        '<div class="scope-tools">' +
        toggle(
          "scope",
          [
            ["", "全部"],
            ["原件", term("原始交付", TERMS.原始交付)],
            ["副本", term("实验副本", TERMS.实验副本)],
          ],
          scope,
        ) +
        toggle(
          "fine",
          [
            ["", "大类"],
            ["1", "细分"],
          ],
          fine ? "1" : "",
        ) +
        "</div>";
      const header =
        '<div class="issue-row model-totals"><div><b>' +
        term(
          "依据有问题的判词",
          "能核实具体问题的判词数 / 该评委的有效判词数。每条只计一个主因，结论可能符合参考。",
        ) +
        "</b></div>" +
        join(perModel, (rs, i) => {
          const n = rs.filter((r) => r.finding).length;
          return linkTo(
            { judge: labels[i], grade: "issues" },
            `<b>${labels[i]}</b><span><strong>${n}</strong> / ${rs.length}</span>`,
            "model-total m" + i,
            labels[i] +
              " · 核查 " +
              rs.length +
              " 条，查看有具体问题的 " +
              n +
              " 条判词",
          );
        }) +
        "</div>";
      const bars = join(parts, ({ name, set, counts }) => {
        const help = fine ? set[0].finding.definition : TERMS[name];
        const category = set[0].finding.category;
        const filters = { category, detail: fine ? name : "" };
        return (
          '<div class="issue-row">' +
          linkTo(
            filters,
            term(name, help),
            "row-label",
            name + " · " + set.length + " 条",
          ) +
          join(counts, (n, i) => {
            const label = labels[i] + " · " + name + " · " + n + " 条";
            const content = `<span class="bar-track"><i style="width:${(100 * n) / max}%"></i></span><b>${n}</b>`;
            return n
              ? linkTo(
                  { ...filters, judge: labels[i] },
                  content,
                  "model-bar m" + i,
                  label,
                )
              : `<span class="model-bar bar-zero" aria-label="${h(label)}">${content}</span>`;
          }) +
          "</div>"
        );
      });
      const under =
        '<div class="issue-row hidden-issues"><div>' +
        term("符合参考但依据有问题", TERMS["符合参考但依据有问题"]) +
        "</div>" +
        join(perModel, (rs, i) => {
          const matched = rs.filter((r) => r.hit),
            n = matched.filter((r) => r.finding).length;
          return linkTo(
            { judge: labels[i], grade: "issues", filter: "符合参考" },
            rate(n, matched.length),
            "m" + i,
            labels[i] +
              " · 在符合参考的 " +
              matched.length +
              " 条中有 " +
              n +
              " 条依据有问题",
          );
        }) +
        "</div>";
      const validRow = (name, filters, match) =>
        '<div class="issue-row evidence-rate"><div>' +
        term(name, TERMS[name]) +
        "</div>" +
        join(perModel, (rs, i) =>
          linkTo(
            { judge: labels[i], ...filters },
            rate(rs.filter(match).length, rs.length),
            "m" + i,
          ),
        ) +
        "</div>";
      const errorRate = (label, expected) =>
        '<div class="issue-row evidence-rate"><div>' +
        term(label + "率", TERMS[label + "率"]) +
        "</div>" +
        join(perModel, (rs, i) => {
          const base = rs.filter((r) => r.expected === expected);
          const n = base.filter((r) => !r.hit).length;
          const value = rate(n, base.length);
          return n
            ? linkTo({ judge: labels[i], filter: label }, value, "m" + i)
            : "<span>" + value + "</span>";
        }) +
        "</div>";
      const based =
        validRow("判定符合参考", { filter: "符合参考" }, (r) => r.hit) +
        errorRate("误放", "FAIL") +
        errorRate("误拒", "PASS") +
        validRow(
          "符合参考且依据成立",
          { filter: "符合参考", grade: "+" },
          (r) => r.hit && r.grade === "+",
        );
      const limitations = issues.filter(
        (r) => r.finding.detail === "送评材料缺少对照",
      ).length;
      const aside = [
        ["=", "条件有不同解读"],
        ["?", "待核实"],
      ]
        .map(([grade, label]) => {
          const n = data.filter((r) => r.grade === grade).length;
          return n ? linkTo({ grade }, label + " " + n + " 条") : "";
        })
        .join("");
      return (
        `<div class="row spread chart-caption"><span>${term("有效判词", TERMS.有效判词)}　<b>${data.length}</b> 条</span>${buttonRow}</div>` +
        `<div class="model-chart">${header}${bars}${based}${under}</div>` +
        '<div class="chart-tail"><small>' +
        (limitations ? `含 ${limitations} 条送评材料缺少对照的记录。` : "") +
        '</small><div class="row">' +
        aside +
        linkTo({}, "查看全部 " + data.length + " 条判词 →", "all-link") +
        "</div></div>" +
        (scope === "副本" ? "" : pending(missing))
      );
    }
    function riskMap() {
      const concerns = groups.filter((g) => g.risk);
      const statusCount = (rs, k) =>
        rs.filter((g) => g.status === states[k]).length;
      const total = Object.keys(criteria).length;
      const pct = (k) => (100 * statusCount(groups, k)) / Math.max(1, total);
      const ring = `<div class="risk-wheel" style="--first:${pct(0)}%;--both:${pct(0) + pct(1)}%">
        <div><strong>${concerns.length}<small> / ${total}</small></strong><span>有潜在问题</span></div></div>`;
      const key =
        '<div class="risk-legend">' +
        join(states, (s, i) =>
          linkTo(
            { standard: s },
            `<i></i>${term(s, TERMS[s])}<b>${statusCount(groups, i)}</b>`,
            "state-" + i,
          ),
        ) +
        "</div>";
      const kinds = grouped(concerns, "category");
      const max = Math.max(1, ...kinds.map(([, rs]) => rs.length));
      const bars = join(kinds, ([name, rs]) => {
        const n = statusCount(rs, 0),
          p = statusCount(rs, 1);
        return linkTo(
          { category: name },
          `<span class="risk-label"><b>${term(name, TERMS[name])}</b></span>
           <span class="risk-scale"><span style="width:${(100 * rs.length) / max}%">
             <i style="flex:${n}"></i><i style="flex:${p}"></i></span></span>
           <strong>${rs.length} 条</strong><span class="chevron">›</span>`,
          "risk-line",
          name +
            " · " +
            rs.length +
            " 条，其中 " +
            n +
            " 条" +
            states[0] +
            "，" +
            p +
            " 条" +
            states[1],
        );
      });
      return (
        `<div class="chart-caption">${reviews.length ? "" : "当前仅有初筛记录，完整复审归档未加载。"}</div>
        <div class="risk-viz"><div class="risk-count">${ring}${key}</div>
          <div class="risk-rank">${bars}</div></div>
        <div class="chart-tail"><span>${retained.length ? "人工指出 " + flagsBy("人工判断") + " 条　·　助手补判列入 " + flagsBy("助手补判") + " 条" : ""}</span>` +
        linkTo(
          {},
          "分类查看 " + concerns.length + " 条潜在缺陷 →",
          "all-link",
        ) +
        "</div>"
      );
    }
    function typePanel(set) {
      if (!set.length) return "";
      const category = $("#category").value;
      const detail = $("#detail").value;
      if (!category) return "";
      const chips = detail
        ? button("← " + h(category), "detail:" + detail, "topic-link") +
          "<b>" +
          h(detail) +
          "</b>"
        : "<b>" +
          h(category) +
          "</b>" +
          join(grouped(set, "detail"), ([name, rs]) =>
            button(h(name) + " " + rs.length, "detail:" + name, "subtype"),
          );
      return '<div class="row drill">' + chips + "</div>";
    }

    function distribution(set) {
      if (!set.length) return "";
      const issues = set.filter((r) => r[field]);
      if (!issues.length) return "";
      const which = $("#category").value ? "detail" : "category";
      const counts = byName(issues.map((r) => r[field][which])).map((name) => {
        const subset = issues.filter((r) => r[field][which] === name);
        const matches = subset.filter((r) => r.hit).length;
        return [
          h(name),
          ...(rules
            ? [
                h(
                  subset
                    .map((g) => g.uid)
                    .sort()
                    .join("、"),
                ),
              ]
            : [matches, subset.length - matches]),
        ];
      });
      return rules
        ? tbl(["问题", "涉及的评分条件"], counts)
        : tbl(["主要问题", "符合参考", "偏离参考"], counts);
    }

    function summary(list) {
      if (!list.length) return "";
      const n = (grade) => list.filter((r) => r.grade === grade).length;
      const matched = list.filter((r) => r.hit).length;
      const count = (text, value, action) =>
        value
          ? button(text + " " + value, action, "topic-link")
          : "<span>" + text + " 0</span>";
      return (
        '<div class="row counts"><b>判定</b>' +
        count("符合参考", matched, "filter:符合参考") +
        count("偏离参考", list.length - matched, "filter:偏离参考") +
        hint("按原判与既有参考对照，偏离不一定是评委错误。") +
        "</div>" +
        '<div class="row counts"><b>依据</b>' +
        count("依据成立", n("+"), "grade:+") +
        count(
          "有具体问题",
          list.filter((r) => r.finding).length,
          "grade:issues",
        ) +
        count("条件解释分歧", n("="), "grade:=") +
        count("待核实", n("?"), "grade:?") +
        "</div>"
      );
    }

    if (d.overview) {
      el.onkeydown = handleMenuKey;
      el.onclick = closeMenuOutside;
      if (d.view === "cases")
        return renderReliability(d.reliability.samples, d.reliability.stats, {
          h,
          join,
          table: tbl,
          fold,
        });
      if (d.view === "insights")
        return insights({
          d,
          rows,
          cases,
          criteria,
          h,
          link,
          fold,
          join,
          proof,
          verdict,
          sampleName,
          labels,
          query,
        });
      const name = rules ? "Atomic Rubric 的潜在设计缺陷" : "Judge 判词核查";
      const guide =
        '<details class="audit-guide"><summary>' +
        (rules ? "设计风险分类与复审范围" : "指标口径与核查方法") +
        "</summary>" +
        readGuide({ rules, rows, scope, quality, fold, join, tbl, linkTo }) +
        fold("样本范围与复审来源", countMethod()) +
        "</details>";
      return (
        '<section class="analysis' +
        (rules ? " design-study" : "") +
        '"><div class="section-heading row spread"><h2>' +
        name +
        hint(rules ? TERMS["评分条件设计风险"] : TERMS["判词核查"]) +
        "</h2></div>" +
        (rules ? riskMap() + reviewStrip() : issueMap()) +
        guide +
        "</section>"
      );
    }

    el.innerHTML =
      nav +
      '<section class="analysis' +
      (rules ? " design-study" : "") +
      '"><div class="row spread intro"><h1>' +
      (detailView
        ? rules
          ? "原题评分标准 · 潜在设计缺陷"
          : "判词明细"
        : rules
          ? "原题 Atomic Rubric 的潜在设计缺陷"
          : "三位评委的判词有哪些常见问题？") +
      "</h1>" +
      '<details class="method"><summary>' +
      (rules ? "为什么分这四类？" : "指标和分类怎么读？") +
      "</summary><div>" +
      readGuide({ rules, rows, scope, quality, fold, join, tbl, linkTo }) +
      fold("样本范围与复审来源", countMethod()) +
      "</div></details></div>" +
      (subset
        ? '<div class="subset-note row spread"><b>' +
          h(slices[subsetName][0]) +
          "</b>" +
          link(
            "?audit=insights&story=" + slices[subsetName][1],
            "返回核心发现 →",
          ) +
          "</div>"
        : "") +
      (detailView
        ? '<div class="back-chart">' +
          link(routeUrl(), "← 返回问题分布") +
          "</div>"
        : "") +
      '<div class="auditFilters"><div class="tools">' +
      opts(
        "condition",
        "全部评分条件",
        groups.map((g) => [g.key, g.uid + " · " + g.key + " " + g.title]),
        init,
      ) +
      (rules
        ? simple("standard", "全部状态", states)
        : simple("judge", "全部评委", labels) +
          opts("source", "全部来源", [
            ["原件", "原始交付"],
            ["副本", "实验副本"],
          ])) +
      '<button id="extra-filter" type="button" data-do="toggle" aria-expanded="false" aria-controls="extra-options">更多筛选<span id="extra-count"></span></button>' +
      button("重置", "reset", "topic-link") +
      '</div><div id="extra-options" class="tools extra" hidden>' +
      typeFilters() +
      simple("dim", "全部测试维度", byName(groups.map((x) => x.dim))) +
      (rules
        ? ""
        : simple("filter", "全部结果", [
            "偏离参考",
            "符合参考",
            "误放",
            "误拒",
            "需关注",
            "命中但主要归因错误",
            "符合参考但依据有问题",
            "引用格式异常",
          ]) +
          opts("grade", "全部依据分类", [
            ["issues", "有具体问题"],
            ...Object.entries(quality),
          ]) +
          simple("standard", "全部条件状态", states) +
          opts("human", "全部复核方式", [
            ["yes", "人工复审过判词"],
            ["no", "判词仅由助手核查"],
            ...(rows.some((r) => cases[r.code].referenceReview)
              ? [["reference", "人工补审过交付"]]
              : []),
          ])) +
      '</div></div><div id="body"></div></section>';
    if (!detailView) {
      $(".auditFilters").remove();
      $("#body").innerHTML = rules ? riskMap() + reviewStrip() : issueMap();
      el.onkeydown = handleMenuKey;
      el.onclick = closeMenuOutside;
      return;
    }
    function title(g) {
      return (
        '<span class="record-title"><small>' +
        h(g.uid) +
        "</small>" +
        h(g.title) +
        "</span>"
      );
    }
    function recordHead(count, single) {
      return (
        '<div class="row spread record-heading"><h2>' +
        (single && !rules
          ? title(single)
          : count + (rules ? " 条评分条件" : " 条判词")) +
        "</h2>" +
        button("导出结果", "download", "topic-link", !count) +
        "</div>" +
        (count && !single && !rules && !$("#category")?.value
          ? '<div class="record-columns ' +
            "decisions-list" +
            '" aria-hidden="true"><span>评分条件</span>' +
            "<span>判词数</span><span>偏离参考</span><span>依据有问题</span>" +
            "</div>"
          : "")
      );
    }
    function records(list) {
      const byCriterion = new Map();
      for (const r of list) {
        if (!byCriterion.has(r.key)) byCriterion.set(r.key, []);
        byCriterion.get(r.key).push(r);
      }
      return join([...byCriterion], ([id, group]) => {
        const different = group.filter((r) => !r.hit).length;
        const flagged = group.filter((r) => r.finding).length;
        const direct = !!$("#category")?.value && byCriterion.size > 1;
        return (
          (byCriterion.size === 1
            ? '<div class="grouped">'
            : direct
              ? '<div class="grouped expanded-issues"><h3>' +
                title(criteria[id]) +
                "</h3>"
              : '<details class="audit-entry grouped"><summary class="record-columns decisions-list">' +
                title(criteria[id]) +
                "<span>" +
                group.length +
                "<small> 条判词</small></span>" +
                "<span>" +
                different +
                "<small> 条偏离参考</small></span>" +
                '<span class="' +
                (flagged ? "flagged" : "") +
                '">' +
                flagged +
                "<small> 条依据有问题</small></span></summary>") +
          (direct
            ? ""
            : '<div class="record-columns trace-list" aria-hidden="true"><span>评委</span><span>交付</span><span>评委判定</span><span>参考判定</span><span>依据核查</span></div>') +
          join(
            group,
            (r) =>
              '<details class="audit-entry" data-item="' +
              h(r.id) +
              '"><summary class="record-columns trace-list">' +
              '<span class="record-model">' +
              h(r.judge) +
              "</span>" +
              '<span class="record-source">' +
              h(
                cases[r.code].agent +
                  " · " +
                  sampleName(r) +
                  " " +
                  roundName(r),
              ) +
              "</span><span><small>评委 </small>" +
              verdict(r.actual) +
              "</span>" +
              "<span><small>参考 </small>" +
              verdict(r.expected) +
              "</span>" +
              '<span class="record-finding">' +
              h(
                r.finding?.detail ||
                  (r.grade === "+" ? "依据成立" : quality[r.grade]),
              ) +
              "</span>" +
              "</summary><div></div></details>",
          ) +
          (byCriterion.size === 1 || direct ? "</div>" : "</details>")
        );
      });
    }
    function entry(g) {
      return (
        '<div class="criterion"><small>上层组 · ' +
        h(g.key + " · " + g.groupCN) +
        "　权重 " +
        h(g.weight) +
        "</small><h3>" +
        h(g.cn) +
        "</h3>" +
        (g.intent ? "<p><b>业务意图</b>　" + h(g.intent) + "</p>" : "") +
        raw("核对英文条件与上层问题", g.item + "\n" + g.group) +
        "</div>"
      );
    }
    function proposal(g) {
      return (
        typeLine(g.risk) +
        (g.problem ? "<p><b>潜在问题</b>　" + h(g.problem) + "</p>" : "") +
        "<p><b>" +
        (g.status === "待澄清" ? "待确认的边界" : "改进建议") +
        "</b>　" +
        h(g.proposal) +
        "</p>" +
        (g.trigger ? "<p><b>复查依据</b>　" + h(g.trigger) + "</p>" : "")
      );
    }
    const badge = (g) =>
      pill(
        g.status === "复核后列入" ? g.reviewer : g.status,
        g.status === states[0] ? "green" : "gold",
      );
    function proof(r) {
      const g = criteria[r.key],
        c = cases[r.code],
        report = caseUrl(r.key, r.source);
      return (
        '<div class="auditgrid"><section>' +
        entry(g) +
        extracts(c.excerpt) +
        (c.referenceReview
          ? fold(
              "人工补审交付 · " +
                c.referenceReview.label +
                "（" +
                h(c.referenceReview.relation) +
                "）",
              (c.referenceReview.shared
                ? '<p class="sub">甲乙共用一段评语，文字只解释甲。本份为' +
                  h(c.referenceReview.name) +
                  "。</p>"
                : "") +
                "<p>人工原话　" +
                h(c.referenceReview.reason) +
                "</p>" +
                (c.referenceReview.clarification
                  ? "<p>资料核对　" +
                    h(c.referenceReview.clarification) +
                    "</p>"
                  : "") +
                '<p class="sub">这次补审只判断交付是否满足条件。判词复核另计。</p>',
            )
          : "") +
        '<div class="sub">' +
        h(
          c.agent +
            " · " +
            sampleName(r) +
            " · " +
            r.origin +
            " · " +
            roundName(r),
        ) +
        "</div>" +
        raw(
          "运行、样本与文件编号",
          c.run +
            "\n" +
            c.sid +
            "\n" +
            c.files.map((n, i) => i + "　" + n).join("\n"),
        ) +
        "</section><section>" +
        "<h3>评委理由</h3><p>" +
        h(r.zh) +
        "</p>" +
        (r.zh === r.reason ? "" : raw("原判词", r.reason)) +
        fold("核对评委引用 · " + r.refs.length + " 处", links(r.refs)) +
        (Object.keys(r.issues).length
          ? pill("引用提醒 · " + Object.keys(r.issues).join("、"), "gold")
          : "") +
        (r.human
          ? fold(
              "人工复审第 " + r.human.n + " 题 · 查看独立判断与讨论意见",
              "<p>独立判断　" +
                h(r.human.initial) +
                "</p><p>" +
                h(r.human.comment) +
                "</p>" +
                "<p>讨论后意见　" +
                h(r.human.discussed) +
                "（不参与判分）</p>" +
                (r.human.resolution
                  ? "<p>" + h(r.human.resolution) + "</p>"
                  : ""),
            )
          : "") +
        '<div class="opinion"><b>' +
        h(r.state + " · " + quality[r.grade]) +
        "</b>" +
        (r.finding ? typeLine(r.finding) : "") +
        (c.fact === c.excerpt[0]?.zh ? "" : "<p>" + h(c.fact) + "</p>") +
        (c.fact !== r.note ? "<p>" + h(r.note) + "</p>" : "") +
        '<div class="sub">' +
        h(r.impact) +
        "</div></div>" +
        reviewLink(g.key) +
        (g.status === "暂无建议"
          ? ""
          : fold(
              "原题评分标准 · " + g.status,
              proposal(g) +
                link(view(r.key, "rules"), "查看这条标准的设计问题 →"),
            )) +
        '<div class="row">' +
        link(report, "核对交付与判词 →") +
        link(
          "?task=" +
            encodeURIComponent(r.key.split(".")[0]) +
            "#rubric/" +
            encodeURIComponent(r.key),
          "查看双方评分 →",
        ) +
        "</div></section></div>"
      );
    }
    function ruleSections(set, entryHtml) {
      if (set.length < 2) return join(set, entryHtml);
      const ranked = grouped(set, "category");
      return join(
        ranked,
        ([name, rs]) =>
          `<details class="rule-bucket" open><summary><b>${h(name)}</b><span>${rs.length} 条</span></summary>` +
          join(
            grouped(rs, "detail"),
            ([detail, items]) =>
              `<section class="rule-sub"><h3>${h(detail)}</h3>${join(items, entryHtml)}</section>`,
          ) +
          "</details>",
      );
    }
    function paint() {
      let val = (id) => $("#" + id)?.value;
      const extra = all(".extra select").filter((e) => e.value).length;
      $('[data-do="reset"]').hidden = !all(".auditFilters select").some(
        (e) => e.value,
      );
      $("#extra-count").textContent = extra ? " · 已选 " + extra + " 项" : "";
      const byType = (r) =>
        (!val("category") || r[field]?.category === val("category")) &&
        (!val("detail") || r[field]?.detail === val("detail"));
      let set = groups.filter(
        (g) =>
          (!val("condition") || g.key === val("condition")) &&
          (!val("dim") || g.dim === val("dim")) &&
          (!val("standard") || g.status === val("standard")),
      );
      const selected = new Set(set.map((g) => g.key));
      if (rules) {
        set = set.filter((g) => byType(g) && (!subset || subset.has(g.key)));
        set.sort((a, b) => states.indexOf(a.status) - states.indexOf(b.status));
        $("#body").innerHTML =
          recordHead(set.length, set.length === 1 ? set[0] : null) +
          (!set.length ? "<p>当前组合没有记录，请换一项筛选。</p>" : "") +
          ruleSections(
            set,
            (g) =>
              '<details class="audit-entry" data-rule="' +
              h(g.uid) +
              '" ' +
              (set.length === 1 ? "open" : "") +
              '><summary class="record-columns criteria-list">' +
              title(g) +
              "<span>" +
              badge(g) +
              "</span>" +
              "</summary>" +
              entry(g) +
              reviewLink(g.key) +
              proposal(g) +
              tbl(
                ["评委", "原件符合参考", "副本符合预设"],
                labels.map((m) => [
                  m,
                  ...["原件", "副本"].map((s) => {
                    let rs = rows.filter(
                      (r) => r.key === g.key && r.source === s && r.judge === m,
                    );
                    return rate(rs.filter((r) => r.hit).length, rs.length);
                  }),
                ]),
              ) +
              pending(missing.filter((m) => m.key === g.key)) +
              link(view(g.key), "核对全部判词及证据 →") +
              "</details>",
          );
        el.querySelector('[data-do="download"]').onclick = () =>
          saveFile("AgentEval-评分条件设计风险.json", set);
        return;
      }
      const pool = rows.filter(
        (r) =>
          selected.has(r.key) &&
          (!subset || subset.has(r.id)) &&
          (!val("source") || r.source === val("source")) &&
          (!val("human") ||
            (val("human") === "reference"
              ? !!cases[r.code].referenceReview
              : !!r.human === (val("human") === "yes"))) &&
          (!val("judge") || r.judge === val("judge")),
      );
      const attention = (r) =>
        r.grade !== "+" || !r.hit || Object.keys(r.issues).length;
      const list = pool.filter(
        (r) =>
          (!val("grade") ||
            val("grade") === r.grade ||
            (val("grade") === "issues" && r.finding)) &&
          byType(r) &&
          (!val("filter") ||
            {
              需关注: attention(r),
              偏离参考: !r.hit,
              符合参考: r.hit,
              误放: !r.hit && r.expected === "FAIL",
              误拒: !r.hit && r.expected === "PASS",
              命中但主要归因错误: r.hit && r.grade === "!",
              符合参考但依据有问题: r.hit && r.finding,
              引用格式异常: Object.keys(r.issues).length,
            }[val("filter")]),
      );
      const metrics = labels.flatMap((m) =>
        ["原件", "副本"].flatMap((s) => {
          const sub = list.filter((r) => r.judge === m && r.source === s),
            hits = sub.filter((r) => r.hit);
          return sub.length
            ? [
                [
                  m + " · " + s,
                  rate(hits.length, sub.length),
                  rate(hits.filter((r) => r.grade === "+").length, hits.length),
                  rate(hits.filter((r) => r.grade === "!").length, hits.length),
                  ...Object.keys(quality).map(
                    (q) => sub.filter((r) => r.grade === q).length,
                  ),
                ],
              ]
            : [];
        }),
      );
      const table = tbl(
        [
          "评委",
          "符合参考",
          "依据成立 / 符合参考",
          "主因错 / 符合参考",
          ...Object.values(quality),
        ],
        metrics,
      );
      const raw = list.filter((r) => r.source === "原件").length;
      const single =
        list.length && list.every((r) => r.key === list[0].key)
          ? criteria[list[0].key]
          : null;
      const selectedType = val("category") || val("detail");
      const stats =
        list.length > 1
          ? fold(
              "按判定、评委和来源查看统计",
              '<p class="sub">原始交付 ' +
                raw +
                " 条　实验副本 " +
                (list.length - raw) +
                " 条</p>" +
                summary(list) +
                distribution(list) +
                table,
            )
          : "";
      $("#body").innerHTML =
        (single && !selectedType ? "" : typePanel(list)) +
        stats +
        (val("condition") && val("source") !== "副本"
          ? pending(
              missing.filter(
                (m) =>
                  m.key === val("condition") &&
                  (!val("judge") || m.judge === val("judge")),
              ),
            )
          : "") +
        recordHead(list.length, single) +
        records(list) +
        (list.length ? "" : "<p>当前组合没有记录，请换一项筛选。</p>");
      const byId = new Map(list.map((r) => [r.id, r]));
      all("[data-item]").forEach((n) => {
        n.ontoggle = () => {
          if (n.open && !n.lastElementChild.innerHTML)
            n.lastElementChild.innerHTML = proof(byId.get(n.dataset.item));
        };
        if (list.length === 1) n.open = true;
      });
      el.querySelector('[data-do="download"]').onclick = () =>
        saveFile(
          "AgentEval-判词核查.json",
          list.map((r) => ({
            ...r,
            quality: quality[r.grade],
            material: cases[r.code],
            criterion: criteria[r.key],
          })),
        );
    }
    function syncDetails() {
      const parent = $("#category").value;
      const detail = $("#detail");
      const children = types.filter((t) => !parent || t.category === parent);
      for (const opt of detail.options) {
        opt.hidden =
          !!opt.value && !children.some((t) => t.detail === opt.value);
        if (opt.hidden && opt.selected) detail.value = "";
      }
    }
    function showExtra(open) {
      $(".extra").hidden = !open;
      $("#extra-filter").setAttribute("aria-expanded", String(open));
    }
    function redraw() {
      syncDetails();
      const url = new URL(location.href);
      url.search = routeUrl({ list: "1" });
      if (subset) url.searchParams.set("subset", subsetName);
      for (const sel of all("select")) {
        const key = sel.id === "condition" ? "criterion" : sel.id;
        if (sel.value) url.searchParams.set(key, sel.value);
        else url.searchParams.delete(key);
      }
      history.replaceState(history.state, "", url);
      paint();
    }
    function matchParent() {
      const entry = types.find((t) => t.detail === $("#detail").value);
      if (entry) $("#category").value = entry.category;
    }
    el.onchange = (e) => {
      if (e.target.id === "detail") matchParent();
      redraw();
    };
    function handleMenuKey(e) {
      if (e.key !== "Escape") return;
      const menu = $(".tool-menu[open]");
      menu?.removeAttribute("open");
      menu?.querySelector("summary")?.focus();
    }
    function closeMenuOutside(e) {
      if (!e.target.closest(".tool-menu"))
        $(".tool-menu[open]")?.removeAttribute("open");
    }
    el.onkeydown = handleMenuKey;
    el.onclick = (e) => {
      closeMenuOutside(e);
      const action = e.target.closest("[data-do]")?.dataset.do;
      if (!action || action === "download") return;
      if (action === "toggle") return showExtra($(".extra").hidden);
      if (action === "reset") {
        showExtra(false);
        all("select").forEach((n) => (n.value = ""));
      } else {
        const [id, value] = action.split(":");
        if (!["category", "detail", "filter", "grade", "standard"].includes(id))
          return;
        const select = $("#" + id);
        select.value = select.value === value ? "" : value;
        if (id === "category") $("#detail").value = "";
        if (id === "grade" || id === "filter") showExtra(true);
      }
      redraw();
    };
    const params = query;
    all("select").forEach((sel) => {
      const value = params.get(sel.id === "condition" ? "criterion" : sel.id);
      if (value && Array.from(sel.options).some((o) => o.value === value))
        sel.value = value;
    });
    matchParent();
    syncDetails();
    if (
      all(".extra select").some(
        (e) => e.value && !["category", "detail"].includes(e.id),
      )
    )
      showExtra(true);
    paint();
  }
}
