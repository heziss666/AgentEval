export default function ({ parentElement: host, data: d }) {
  const root = document.createElement("div");
  host.appendChild(root);
  const $ = (q) => root.querySelector(q),
    $$ = (q) => Array.from(root.querySelectorAll(q));
  const h = (x) =>
    String(x ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  const key = d.selected,
    t = d.tasks[key],
    all = Object.values(d.tasks),
    agents = ["Codex", "DSH"],
    models = ["DeepSeek", "Kimi", "Qwen", "Astra", "Terra"];
  const join = (arr, f) => arr.map(f).join(""),
    sum = (a, f) => a.reduce((n, v) => n + Number(f(v)), 0);
  const pill = (x, c = "") =>
      '<span class="badge ' + c + '">' + h(x) + "</span>",
    txt = (x) => '<div class="plain">' + h(x) + "</div>",
    pre = (x) => "<pre>" + h(x) + "</pre>",
    minor = (x) => '<span class="sub">' + h(x) + "</span>";
  const fold = (title, body, open = false) =>
    "<details " +
    (open ? "open" : "") +
    "><summary>" +
    title +
    "</summary>" +
    body +
    "</details>";
  const dual = (cn, en) =>
    txt(cn || "暂无可核对的译文") +
    (en && en !== cn ? fold("查看原文", pre(en)) : "");
  const table = (header, rows) =>
    '<div class="scroll"><table><thead><tr>' +
    join(header, (a) => "<th>" + a + "</th>") +
    "</tr></thead><tbody>" +
    join(rows, (r) => "<tr>" + join(r, (v) => "<td>" + v + "</td>") + "</tr>") +
    "</tbody></table></div>";
  const btn = (text, act, c = "") =>
    '<button class="' +
    c +
    '" data-act="' +
    h(act) +
    '">' +
    h(text) +
    "</button>";
  const option = (v, text, on) =>
    '<option value="' +
    h(v) +
    '" ' +
    (on ? "selected" : "") +
    ">" +
    h(text) +
    "</option>";
  const select = (id, values, val, aria) =>
    '<select aria-label="' +
    h(aria) +
    '" id="' +
    id +
    '">' +
    join(values, ([v, label]) => option(v, label, String(val) === String(v))) +
    "</select>";
  const valid = (v) => v === "PASS" || v === "FAIL";
  const verdict = (x) =>
    pill(
      {
        PASS: "通过",
        FAIL: "未通过",
        ERROR: "评分异常",
        REVIEW: "待复核",
        UNSURE: "未确定",
        DISPUTED: "有争议",
      }[x] || "未评分",
      x || "",
    );
  const state = (x) =>
    ({
      succeeded: "已完成",
      failed: "执行失败",
      cancelled: "已取消",
      interrupted: "中断",
      timed_out: "超时",
      running: "运行中",
      awaiting: "待导入",
      queued: "排队中",
      error: "异常",
      finished: "已完成",
    })[x] || "未运行";

  const jump = (k, part, label) =>
    '<a href="' +
    (k === key ? "" : "?task=" + encodeURIComponent(k)) +
    "#" +
    h(part) +
    '" target="_self">' +
    h(label) +
    "</a>";
  const local = (part, label) => jump(key, part, label);
  const storeKey = "ae-v3-" + key;
  let stateObj = JSON.parse(sessionStorage.getItem(storeKey) || "{}");
  const runs = d.currentRuns || [];
  const entries = () => d.groups.flatMap((g) => g.items.map((i) => [g, i]));
  const byId = (id) => entries().find(([g, i]) => i.id === id)?.[1];
  const refs = () => d.cases.filter((c) => c.kind === "五维");
  const dimension = (c) => (c.dim === "证据充分性" ? "交付证据充分性" : c.dim);
  const groupsBy = (items, fn) =>
    items.reduce((r, c) => {
      (r[fn(c)] ??= []).push(c);
      return r;
    }, {});
  function top(part) {
    const main = d.navigation.replace(
      'data-page="' + (key ? "home" : part) + '"',
      '$& class="active" aria-current="page"',
    );
    if (key)
      return (
        main +
        '<div class="crumb"><a target="_self" href="?' +
        '#home">题目库</a>　/　' +
        h(t.role) +
        "</div><h1>" +
        h(t.title) +
        " " +
        pill(t.level, t.level === "Easy" ? "green" : "") +
        hint(
          "译文优先采用已有对照，其余为离线辅助翻译。专业术语与数值请核对原文。",
          "翻译说明",
        ) +
        "</h1>"
      );
    if (part === "cases") return main + d.analysisNav;
    if (part === "home") return main;
    const done = sum(
      all,
      (x) => x.runs.filter((r) => r?.state === "succeeded").length,
    );
    return (
      main +
      '<div class="row spread intro"><div><h1>职业任务评测</h1>' +
      "</div>" +
      '<div class="totals">' +
      join(
        [
          [all.length, "道任务"],
          [
            done + (done < all.length * 2 ? "/" + all.length * 2 : ""),
            "份交付",
          ],
          [sum(all, (x) => x.n), "条评分条件"],
        ],
        ([n, label]) => "<span><b>" + n + "</b>" + label + "</span>",
      ) +
      "</div></div>"
    );
  }
  function nav(part) {
    if (!key) return "";
    return (
      "<nav>" +
      join(
        [
          ["overview", "题目与附件"],
          ["files", "对比交付"],
          ["rubric", "评分与证据"],
          ["cases", "诊断案例"],
        ],
        ([k, n]) =>
          '<a class="' +
          (k === part ? "active" : "") +
          '" href="#' +
          k +
          '">' +
          n +
          "</a>",
      ) +
      "</nav>"
    );
  }
  const flagCount = (x, f) => Object.values(x.flags).filter((v) => v[f]).length;
  // The same Qwen judge covered disjoint tasks. Keep its scores per task;
  // average the paired tasks once each, never the means of the two batches.
  const sourceId = (s) => s.name;
  const visibleScore = (s) =>
    !s.kind.startsWith("单独") && (s.name !== "本地规则" || s.done > 0);
  const hasPartial = (x) =>
    x.runs.some((r) => r?.scores.some((s) => visibleScore(s) && s.done < x.n));
  function scopeText(items) {
    return ["Easy", "Main"]
      .map((level) => {
        const n = [...items].filter((x) => x.level === level).length;
        return n ? n + " " + level : "";
      })
      .filter(Boolean)
      .join(" + ");
  }
  const poolTitle = (c) => c.name + " · " + scopeText(c.available);
  const pools = new Map();
  if (!key)
    for (const x of all)
      for (const r of x.runs)
        for (const s of r?.scores || []) {
          if (!visibleScore(s)) continue;
          const id = sourceId(s);
          if (!pools.has(id))
            pools.set(id, {
              id,
              name: s.name,
              available: new Set(),
              paired: [],
              included: new Set(),
            });
          pools.get(id).available.add(x);
        }
  const lookup = (r, id) =>
    r?.scores.find((s) => visibleScore(s) && sourceId(s) === id);
  const cohorts = [...pools.values()];
  for (const c of cohorts) {
    for (const x of c.available) {
      const pair = x.runs.map((r) => lookup(r, c.id));
      if (
        pair.length === agents.length &&
        pair.every((s) => s?.done === x.n && Number.isFinite(s.score)) &&
        pair[0].kind === pair[1].kind
      ) {
        c.paired.push(pair.map((s) => s.score));
        c.included.add(x);
      }
    }
    c.means = agents.map((_, i) =>
      c.paired.length ? sum(c.paired, (p) => p[i]) / c.paired.length : null,
    );
  }
  cohorts.sort(
    (a, b) =>
      b.paired.length - a.paired.length ||
      models.indexOf(a.name) - models.indexOf(b.name),
  );
  if (!key && stateObj.cohort) stateObj.cohort = stateObj.cohort.split("|")[0];
  function meter(n, cls = "") {
    return (
      '<span class="track"><i class="' +
      cls +
      '" style="width:' +
      Math.min(100, Math.max(0, n)) +
      '%"></i></span>'
    );
  }
  function qwenFootnote(c) {
    if (!c) return "";
    const pending = [...c.available]
      .map((x) => ({
        x,
        changes: x.runs.map((r) => r?.qwenReport?.changes || {}),
      }))
      .filter((p) => p.changes.some((v) => Object.keys(v).length));
    const decisions = pending.flatMap((p) => p.changes.flatMap(Object.values));
    if (!decisions.length) return "";
    const pass = decisions.filter((v) => v === "PASS").length;
    return fold(
      "Qwen 补评 " +
        decisions.length +
        " 项　" +
        pass +
        " 通过 · " +
        (decisions.length - pass) +
        " 未通过",
      minor("只补齐缺失判定，引用超限或含空行时单独标记。点击编号核对。") +
        table(
          ["题目", "Codex", "DSH"],
          pending.map(({ x, changes }) => [
            h(x.title),
            ...changes.map(
              (v) =>
                join(
                  Object.keys(v),
                  (id) => jump(x.key, "rubric/" + id, id) + " ",
                ) || "—",
            ),
          ]),
        ),
    );
  }
  function ring(ok, n, colour = "var(--brand)") {
    if (!n) return minor("无数据");
    const pct = (100 * ok) / n;
    return (
      '<span class="ring" style="--fill:' +
      pct +
      "%;--ring:" +
      colour +
      '"><b>' +
      pct.toFixed(1) +
      "<small>%</small></b></span>"
    );
  }
  function cross() {
    const rows = join(
      cohorts,
      (c, i) =>
        '<button class="chartrow" data-act="cohort:' +
        i +
        '" aria-label="按题查看 ' +
        h(poolTitle(c)) +
        "，计入均分 " +
        c.paired.length +
        ' 题">' +
        '<span class="judge-scope"><b>' +
        h(c.name) +
        "</b><small>" +
        (scopeText(c.included) || "暂无完整成绩") +
        "</small></span>" +
        join(
          c.means,
          (v, j) =>
            '<span class="bar">' +
            (v == null
              ? "—"
              : meter(v, j ? "blue" : "") + "<b>" + v.toFixed(1) + "</b>") +
            "</span>",
        ) +
        '<span class="arrow" aria-hidden="true">›</span></button>',
    );
    const reliability = Object.entries(d.combinedStats || {}).filter(
      ([, s]) => s.n,
    );
    const picks = all
      .filter((x) => flagCount(x, "diff"))
      .sort((a, b) => flagCount(b, "diff") / b.n - flagCount(a, "diff") / a.n)
      .slice(0, 3);
    return (
      '<section class="dashboard"><div class="chart"><div class="row spread"><h2>Agent 平均得分' +
      hint(
        "满分 100。每行只比较该评委完整评过的两份交付。点击评委看各题成绩。",
      ) +
      "</h2>" +
      "</div>" +
      '<div class="chartrow legends"><span>评委与题数</span><span><i class="dot"></i>Codex</span><span><i class="dot blue"></i>DSH</span><span></span></div>' +
      (rows || minor("暂无双方都完成评分的任务。")) +
      '</div><div class="chart judge-rings"><div class="row spread"><h2>实验副本判定符合率' +
      hint(
        "覆盖全部 17 题。早期 9 题有 30 份副本，后续 8 道 Main 有 31 份副本。每位评委独立判两轮，共 60 + 62 = 122 次。",
      ) +
      "</h2>" +
      (d.auditReady
        ? '<a href="?audit=insights" target="_self">查看核心发现 →</a>'
        : local("cases", "查看分析 →")) +
      "</div>" +
      (reliability.length
        ? '<div class="ring-grid">' +
          join(
            reliability,
            ([m, s]) =>
              "<div><b>" +
              h(m) +
              "</b>" +
              ring(s.ok, s.n, "#6955b7") +
              minor(s.ok + " / " + s.n + " 次符合预设") +
              "</div>",
          ) +
          "</div>"
        : minor("17 题的双轮记录尚未完整核验，暂不显示汇总。")) +
      "</div></section>" +
      fold(
        "均分怎么算？",
        txt(
          "每位评委只统计两份交付都评完的题，每题权重相同。Qwen 的成绩包含少量规则判定和已核验的补评。Astra 和 Terra 的成绩包含已保存的人工复核。",
        ) + qwenFootnote(pools.get("Qwen")),
      ) +
      '<section class="discover"><div class="row spread"><h2>评委分歧占比较高的题目</h2>' +
      local("home", "浏览全部 " + all.length + " 题 →") +
      "</div>" +
      (join(picks, (x) => {
        const n = flagCount(x, "diff");
        return (
          '<div class="pick-row">' +
          jump(x.key, "rubric/diff", x.title) +
          minor(x.role) +
          '<span class="bar">' +
          meter((n * 100) / x.n, "amber") +
          "<span>" +
          n +
          " / " +
          x.n +
          " 项有分歧</span></span></div>"
        );
      }) || minor("当前没有可比较的分歧记录。")) +
      "</section>"
    );
  }
  function home() {
    return (
      '<div class="row spread"><h1>题目库</h1>' +
      hint("点题目看交付，点分数查依据。") +
      "</div>" +
      '<div class="tools"><input id="search" aria-label="搜索题目" placeholder="搜索题目、职业或关键词" value="' +
      h(stateObj.search) +
      '">' +
      select(
        "level",
        [
          ["", "全部难度"],
          ["Easy", "Easy"],
          ["Main", "Main"],
        ],
        stateObj.level,
        "难度",
      ) +
      select(
        "filter",
        [
          ["", "全部题目"],
          ["diff", "评委有分歧"],
          ["between", "两端表现不同"],
          ...(all.some(hasPartial) ? [["partial", "有未判齐项"]] : []),
        ],
        stateObj.filter,
        "范围",
      ) +
      '<details class="more-filters"' +
      (stateObj.order || stateObj.cohort ? " open" : "") +
      '><summary>更多筛选</summary><div class="row">' +
      select(
        "cohort",
        [["", "全部评委"], ...cohorts.map((c) => [c.id, poolTitle(c)])],
        stateObj.cohort,
        "按评委筛选",
      ) +
      select(
        "order",
        [
          ["", "题库顺序"],
          ["diff", "评委分歧最多"],
          ["between", "两端差异最多"],
        ],
        stateObj.order,
        "排序",
      ) +
      "</div></details>" +
      btn("重置", "reset") +
      '</div><div id="homeList"></div>'
    );
  }
  function cards() {
    const text = $("#search").value.trim().toLowerCase(),
      level = $("#level").value,
      f = $("#filter").value,
      order = $("#order").value;
    const c = pools.get($("#cohort").value);
    const chosen = all.filter(
      (x) =>
        (!level || x.level === level) &&
        (!c || c.available.has(x)) &&
        (!text ||
          [x.key, x.title, x.role, x.brief, x.goal].some((s) =>
            s.toLowerCase().includes(text),
          )) &&
        (!f || (f === "partial" ? hasPartial(x) : flagCount(x, f) > 0)),
    );
    if (order) chosen.sort((a, b) => flagCount(b, order) - flagCount(a, order));
    const cells = (x) => {
      const sources = c ? [c] : cohorts.filter((k) => k.available.has(x));
      const sub = (text) => '<div class="sline">' + text + "</div>";
      return [
        (c
          ? pill(
              c.included.has(x) ? "计入均分" : "未计入",
              c.included.has(x) ? "green" : "gold",
            )
          : join(sources, (k) => sub(h(k.name)))) || "—",
        ...x.runs.map(
          (r) =>
            join(sources, (k) => {
              const score = lookup(r, k.id);
              return sub(
                score
                  ? jump(
                      x.key,
                      "rubric/" +
                        (score.score == null ? "gap" : "all") +
                        "/" +
                        k.name,
                      score.score == null
                        ? "已判 " + score.done + "/" + x.n
                        : score.score.toFixed(2),
                    )
                  : "—",
              );
            }) || "—",
        ),
      ];
    };
    const flag = (x, k) =>
      flagCount(x, k)
        ? jump(x.key, "rubric/" + k, flagCount(x, k) + " / " + x.n)
        : "0 / " + x.n;
    $("#homeList").innerHTML =
      '<div class="listline">' +
      minor(
        "显示 " +
          chosen.length +
          " / " +
          all.length +
          " 题" +
          (c
            ? "　·　" +
              poolTitle(c) +
              "，均分计入 " +
              c.included.size +
              " 道双方都评完的题"
            : ""),
      ) +
      hint(
        "分歧指不同评委的判定不一致，差异指两位 Agent 的表现不同。同一条件在每一列只计一次。",
      ) +
      "</div>" +
      (chosen.length
        ? '<div class="tasks' +
          (c ? " selected" : "") +
          '">' +
          table(
            [
              "任务与职业",
              c ? "是否计入均分" : "评委",
              "Codex",
              "DSH",
              "评委分歧",
              "两份交付不同",
            ],
            chosen.map((x) => [
              '<a class="topic" target="_self" href="?task=' +
                x.key +
                '">' +
                pill(x.level, x.level === "Easy" ? "green" : "") +
                " <b>" +
                h(x.title) +
                "</b> " +
                minor(x.role) +
                "<small>" +
                h(x.brief) +
                "</small></a>" +
                '<div class="deliverylinks">' +
                jump(x.key, "files", "对比交付 →") +
                join(x.runs, (r, i) =>
                  minor(
                    agents[i] +
                      " " +
                      (r?.state === "succeeded"
                        ? r.count > 1
                          ? r.count - 1 + " 个附件"
                          : "仅回答"
                        : state(r?.state)),
                  ),
                ) +
                "</div>",
              ...cells(x),
              flag(x, "diff"),
              flag(x, "between"),
            ]),
          ) +
          "</div>"
        : '<div class="empty">没有符合条件的题目。' +
          btn("清除筛选", "reset", "link") +
          "</div>") +
      fold(
        "统计口径与缺失说明",
        txt(
          "每题选取两位 Agent 最近成功的交付。每位评委各列一行，缺少判定时显示进度，不记零分。评委分歧指不同评委对同一份交付给出相反判定，排除规则判定。两份交付不同指同一评委对两位 Agent 给出相反判定。两列都按该题全部评分条件计算，每条条件最多计一次。",
        ),
      );
  }
  function reliabilityBreakdown(rows, part) {
    return drawBreakdown(rows, part, {
      groupsBy,
      dimension,
      valid,
      join,
      h,
      jump,
      fold,
      minor,
      table,
    });
  }
  function overview() {
    return (
      '<div class="call"><b>应交成果　</b>' +
      h(t.goal) +
      "</div>" +
      '<div class="overview-grid"><section><h2>任务要求</h2>' +
      "<p>" +
      h(t.cn.split("\n")[0]) +
      "</p>" +
      (t.cn.includes("\n")
        ? fold(
            "完整中文要求",
            join(t.cn.split("\n").slice(1), (p) => "<p>" + h(p) + "</p>"),
            t.cn.length < 370,
          )
        : "") +
      fold("对照英文原题", pre(d.prompt)) +
      "</section><aside>" +
      "<h3>评分差异</h3>" +
      minor(t.ng + " 个评分组 · " + t.n + " 条原子条件") +
      '<div class="row">' +
      local("rubric/diff", flagCount(t, "diff") + " 条评委分歧") +
      "　" +
      local("rubric/between", flagCount(t, "between") + " 条双端差异") +
      "</div>" +
      join(
        t.priorities,
        (p) =>
          '<div class="pick">' +
          local("rubric/" + p.id, p.zh + " →") +
          "</div>",
      ) +
      "</aside></div>" +
      "<h2>输入与参考资料</h2>" +
      table(
        ["内容", "文件名", "操作"],
        Object.entries(d.sources).map(([n, v], i) => [
          h(v.title),
          h(n),
          btn("预览", "view:input:" + i + ":1", "link") +
            "　" +
            download("input", i),
        ]),
      )
    );
  }
  function getDocs(scope) {
    return scope === "input"
      ? d.sources
      : scope.startsWith("case")
        ? d.cases[+scope.slice(4)].docs
        : runs[+scope]?.docs || {};
  }
  function download(scope, j) {
    const doc = Object.values(getDocs(scope))[j];
    return doc?.raw
      ? btn("下载原件", "save:" + scope + ":" + j, "link")
      : minor("原件不可用");
  }
  const filesState = {};
  function fileReader(scope, j = 0, line = 1) {
    const names = Object.keys(getDocs(scope)),
      n = names[j],
      doc = getDocs(scope)[n];
    if (!doc) return '<div class="empty">此运行没有已归档的可读交付。</div>';
    filesState[scope] = {
      j,
      line,
      mode: "zh",
      highlight: arguments.length >= 3,
    };
    return (
      '<div class="filebox" data-scope="' +
      scope +
      '"><div class="chooser">' +
      select(
        "pick" + scope,
        names.map((name, i) => [
          i,
          (name === "final.txt" ? "最终回答 · " : i + " · ") + name,
        ]),
        j,
        "选择文件",
      ) +
      download(scope, j) +
      "</div>" +
      (doc.note ? minor(doc.note) : "") +
      (doc.manual?.length ? hint("绿色行号表示已核对摘译。") : "") +
      '<div class="tools">' +
      select(
        "mode" + scope,
        [
          ["zh", "中文优先"],
          ["both", "中英对照"],
          ["raw", "原文"],
        ],
        null,
        "阅读模式",
      ) +
      '<input placeholder="行号、单元格或关键词" aria-label="查找行或文字" id="go' +
      scope +
      '">' +
      btn("查找", "find:" + scope) +
      '</div><div class="filebody" tabindex="0" id="lines' +
      scope +
      '"></div><div class="row">' +
      btn("上一段", "prev:" + scope) +
      btn("下一段", "next:" + scope) +
      '<span id="range' +
      scope +
      '" class="sub"></span></div></div>'
    );
  }
  function draw(scope) {
    let st = filesState[scope],
      doc = Object.values(getDocs(scope))[st.j],
      start = Math.max(0, st.line - 5),
      end = Math.min(doc.lines.length, start + 65);
    $("#lines" + scope).innerHTML = join(
      doc.lines.slice(start, end),
      (line, i) => {
        let n = start + i + 1,
          cn = doc.cn[n - 1],
          x = st.mode === "raw" ? line : cn || line;
        const hit = st.highlight && n === st.line;
        if (
          st.mode === "zh" &&
          !hit &&
          (!x.trim() || /^\s*\|[\s|:-]+\|\s*$/.test(line))
        )
          return "";
        return (
          '<div class="line ' +
          (hit ? "hit" : "") +
          '"><span class="num' +
          (st.mode !== "raw" && doc.manual?.includes(n)
            ? ' checked" title="已核对摘译'
            : "") +
          '">' +
          n +
          "</span><div>" +
          h(x) +
          (st.mode === "both" && line !== cn ? pre(line) : "") +
          "</div></div>"
        );
      },
    );
    $("#range" + scope).textContent =
      start + 1 + "–" + end + " / " + doc.lines.length;
    const container = $("#lines" + scope),
      hit = container.querySelector(".hit");
    container.scrollTop = hit
      ? Math.max(
          0,
          hit.getBoundingClientRect().top -
            container.getBoundingClientRect().top -
            48,
        )
      : 0;
  }
  function files() {
    return (
      '<div class="two">' +
      join(
        runs,
        (r, i) =>
          '<div class="box"><h3>' +
          agents[i] +
          "　" +
          pill(state(r?.state), r?.state === "succeeded" ? "green" : "red") +
          "</h3>" +
          (r?.warnings.length
            ? '<div class="hint">以下文件未收录为送评正文 ' +
              h(r.warnings.join("、")) +
              "</div>"
            : "") +
          (r?.count
            ? minor(
                "最终回答" +
                  (r.count > 1 ? " · " + (r.count - 1) + " 个附件" : ""),
              )
            : minor("未找到交付。")) +
          (r?.excluded
            ? fold(
                "提取说明",
                minor(
                  "行号按提取文本计算。排除 " + r.excluded + " 个过程文件。",
                ),
              )
            : "") +
          fileReader(String(i)) +
          "</div>",
      ) +
      "</div>"
    );
  }
  function evidence(e, scope) {
    const j = Object.keys(getDocs(scope)).indexOf(e.file),
      where =
        e.file +
        (e.sheet ? " · " + e.sheet : "") +
        " · 第 " +
        e.lo +
        (e.hi !== e.lo ? "–" + e.hi : "") +
        " 行";
    return (
      '<div class="evidence">' +
      (e.linked && j >= 0
        ? btn(where, "view:" + scope + ":" + j + ":" + e.lo, "link")
        : minor(where + " · 仅归档引文")) +
      dual(e.cn, e.quote) +
      "</div>"
    );
  }
  function explain(v, scope) {
    if (!v) return minor("此版本未存该项判定。");
    return (
      (v.replacement ? pill("此复核记录使用补评", "gold") : "") +
      (v.decision === "ERROR" &&
      v.attempts?.length &&
      v.attempts.every((x) => typeof x === "string")
        ? '<div class="hint">' +
          txt(
            "历次尝试记录　" +
              v.attempts.join(" → ") +
              "。旧档案未保留完整响应，不能据此确定具体失败原因。",
          ) +
          "</div>"
        : "") +
      (v.reviews?.length
        ? join(
            v.reviews,
            (r) =>
              '<div class="call">人工复核 ' +
              verdict(r.decision) +
              txt(r.reason) +
              " " +
              txt(r.evidence) +
              "</div>",
          ) + minor("评委给出的理由与引用")
        : "") +
      (v.citation_issues
        ? pill(
            "引用异常 · " + Object.keys(v.citation_issues).join("、"),
            "gold",
          )
        : "") +
      dual(v.cn || "此项未存理由。", v.reason) +
      (v.evidence.length
        ? join(v.evidence, (e) => evidence(e, scope))
        : minor(
            v.basis === "omission"
              ? "归档理由为缺少所需内容，没有可引用原句。"
              : "没有保存可核对的引文。",
          ))
    );
  }
  function scores(r) {
    return r?.same ? [...r.formal, ...r.scores] : [];
  }
  function title(s) {
    return s.name + (s.kind.startsWith("单独") ? " · 单独补评" : "");
  }
  function sides(k) {
    const per = runs.map(scores),
      names = [...new Set(per.flat().filter(showScore).map(title))].filter(
        (n) => !source || n === title(source),
      );
    return (
      join(names, (name) => {
        let versions = per.map((list) => list.find((x) => title(x) === name)),
          vs = versions.map((s) => s?.rows[k]);
        if (!vs.some(Boolean)) return "";
        return (
          '<div class="judge"><b>' +
          h(name) +
          '</b><div class="two">' +
          join(
            vs,
            (v, i) =>
              '<div class="side"><h4>' +
              agents[i] +
              " " +
              verdict(v?.decision) +
              (v?.route === "Rule" ? pill("规则") : "") +
              "</h4>" +
              explain(v, String(i)) +
              "</div>",
          ) +
          "</div></div>"
        );
      }) || '<p class="empty">所选运行未保存这条条件的判定。</p>'
    );
  }
  function showScore(s) {
    return (
      s.name !== "本地规则" ||
      s.summary.done > 0 ||
      $("#only")?.value === "gap" ||
      source === s
    );
  }
  function scoreRows() {
    const both = runs.map(scores);
    const names = [...new Set(both.flat().map(title))];
    const rows = names.filter((name) =>
      both.some((list) =>
        list.some(
          (s) => title(s) === name && (s.summary.done || s.name !== "本地规则"),
        ),
      ),
    );
    return rows.length
      ? rows.map((name) => [
          h(name),
          ...both.map((ls, i) => {
            const j = ls.findIndex((s) => title(s) === name);
            if (j < 0)
              return minor(
                name.includes("单独补评") ? "无补评记录" : "无此评分",
              );
            const s = ls[j],
              v = s.summary;
            const total = s.version.startsWith("extra-")
              ? Object.keys(s.rows).length
              : t.n;
            const label =
              v.score == null
                ? v.done < total
                  ? "已判 " + v.done + "/" + total
                  : "补评完成"
                : v.score.toFixed(2);
            return (
              '<button class="score-cell" data-act="source:' +
              i +
              ":" +
              j +
              '" aria-label="' +
              h(name + " · " + agents[i] + " " + label) +
              '">' +
              "<b>" +
              label +
              "</b>" +
              (v.score != null ? meter(v.score, i ? "blue" : "") : "") +
              (v.done ? minor(v.passed + " / " + v.done + " 通过") : "") +
              "</button>"
            );
          }),
        ])
      : [[minor("尚无判定"), "—", "—"]];
  }
  function rubric(filter, focus) {
    let v = filter || stateObj.only || "all";
    if (focus) v = "all";
    return (
      '<div class="row spread"><b>得分对比</b>' +
      hint("同组所有条件均通过才得分。点分数查评委判词。") +
      "</div>" +
      '<div class="scoreboard">' +
      table(["评分来源", "Codex", "DSH"], scoreRows()) +
      "</div>" +
      fold(
        "计分说明",
        txt(
          "每组所有条件都通过才得到整组权重，最终折算成百分制。缺失判定不计零分。",
        ) +
          join(runs, (r, i) => {
            const missing = models.filter(
              (m) => !scores(r, i).some((s) => s.name === m && s.summary.done),
            );
            return missing.length
              ? '<p class="sub">' +
                  agents[i] +
                  " 没有以下评委的完整评分记录　" +
                  missing.join("、") +
                  "</p>"
              : "";
          }) +
          (runs.some(
            (r) => r?.qwenReport && Object.keys(r.qwenReport.changes).length,
          )
            ? "<p>Qwen 成绩包含已核验的补评。</p>"
            : "") +
          (runs.some((r, i) =>
            scores(r, i).some((s) => s.name === "本地规则" && !s.summary.done),
          )
            ? '<p class="sub">本地规则没有已完成的逐项判定。</p>'
            : ""),
      ) +
      '<div class="tools">' +
      select(
        "only",
        [
          ["all", "全部条件"],
          ["fail", "不通过项"],
          ["diff", "评委分歧"],
          ["between", "两端表现不同"],
          ["gap", "存在待判或异常"],
          ["supplement", "只看 Qwen 补评"],
          ["diag", "有关联诊断"],
        ],
        v,
        "条件过滤",
      ) +
      '<input id="item" aria-label="搜索评分条件" placeholder="条件编号或文字" value="' +
      h(focus || filter ? "" : stateObj.item) +
      '">' +
      btn("清除筛选", "clear") +
      '</div><div id="results"></div>'
    );
  }
  let source = null;
  function voteMatrix(per, id) {
    const seen = new Map();
    for (const s of per.flat()) {
      if (!showScore(s) || (source && title(s) !== title(source))) continue;
      if (s.rows[id]) seen.set(title(s), s);
    }
    if (!seen.size) return minor("暂无判定");
    const names = [...seen.keys()];
    const cols = 'style="--judges:' + names.length + '"';
    return (
      '<span class="votes" ' +
      cols +
      "><span></span>" +
      join(names, (name) => {
        const s = seen.get(name);
        return (
          '<span title="' +
          h(name) +
          '">' +
          h(s.name) +
          (s.version.startsWith("extra-") ? " 补评" : "") +
          "</span>"
        );
      }) +
      join(
        per,
        (list, i) =>
          "<b>" +
          agents[i] +
          "</b>" +
          join(names, (name) => {
            const r = list.find((s) => title(s) === name)?.rows[id];
            const symbol =
              r?.decision === "PASS"
                ? "✓"
                : r?.decision === "FAIL"
                  ? "×"
                  : r
                    ? "!"
                    : "—";
            const text =
              { PASS: "通过", FAIL: "未通过", ERROR: "异常", REVIEW: "待复核" }[
                r?.decision
              ] || (r ? "未确定" : "无判定");
            const hint =
              agents[i] +
              " · " +
              name +
              " · " +
              text +
              (r?.route === "Rule" ? "（规则）" : "");
            return (
              '<span class="vote ' +
              (valid(r?.decision) ? r.decision : "") +
              '" title="' +
              h(hint) +
              '" aria-label="' +
              h(hint) +
              '">' +
              symbol +
              "</span>"
            );
          }),
      ) +
      "</span>"
    );
  }
  function riskLink(id) {
    if (d.reviewedKeys?.includes(id))
      return (
        '<a target="_self" href="?audit=rules&amp;panel=human&amp;criterion=' +
        h(id) +
        '">条件人工复审 →</a>'
      );
    return d.riskKeys?.includes(id)
      ? '<a target="_self" href="?audit=rules&amp;criterion=' +
          h(id) +
          '">原题标准的设计问题 →</a>'
      : "";
  }
  function proofBody(id) {
    const cases = d.cases.filter((c) => c.key === id);
    const links = join([...new Set(cases.map((c) => c.kind))], (kind) =>
      local("cases/" + id + "/" + kind, kind === "五维" ? "正反例对比" : kind),
    );
    const audit = d.auditKeys?.includes(id);
    return (
      '<div class="row archives">' +
      links +
      (audit
        ? '<a target="_self" href="?audit=results&amp;criterion=' +
          h(id) +
          '">判词核查</a>' +
          riskLink(id)
        : "") +
      "</div>" +
      fold("对照英文评分条件", pre(byId(id).text)) +
      sides(id)
    );
  }
  function listRubric(focus) {
    let only = $("#only").value,
      query = $("#item").value.trim().toLowerCase(),
      n = 0;
    let per = runs.map(scores);
    let content = join(d.groups, (g) => {
      let hits = [];
      for (let it of g.items) {
        let id = it.id,
          raw = per.map((list) =>
            list
              .filter((s) => !s.version.startsWith("extra-"))
              .map((s) => [title(s), s.rows[id], s.engine]),
          );
        let votes = raw.flat().map((a) => a[1]?.decision),
          diff = raw.some(
            (side) =>
              new Set(
                side
                  .filter(
                    (a) => a[1]?.route !== "Rule" && valid(a[1]?.decision),
                  )
                  .map((a) => a[1].decision),
              ).size > 1,
          );
        let between = raw[0].some(
          ([a, v, e]) =>
            valid(v?.decision) &&
            raw[1].some(
              ([b, z, f]) =>
                a === b &&
                e === f &&
                valid(z?.decision) &&
                v.decision !== z.decision,
            ),
        );
        let cases = d.cases.filter((c) => c.key === id);
        if (
          source &&
          !per.flat().some((s) => title(s) === title(source) && s.rows[id])
        )
          continue;
        if (
          query &&
          !(id + it.zh + (it.detail || "") + it.text + g.cn)
            .toLowerCase()
            .includes(query)
        )
          continue;
        if (
          !{
            all: true,
            diff,
            between,
            diag: cases.length,
            supplement: runs.some((r) => r?.same && r.qwenReport?.changes[id]),
            fail: (source
              ? per
                  .flat()
                  .filter((s) => title(s) === title(source))
                  .map((s) => s.rows[id]?.decision)
              : votes
            ).includes("FAIL"),
            gap: source
              ? per.some(
                  (list) =>
                    !valid(
                      list.find((s) => title(s) === title(source))?.rows[id]
                        ?.decision,
                    ),
                )
              : !votes.length || votes.some((v) => !valid(v)),
          }[only]
        )
          continue;
        n++;
        hits.push(
          '<article class="jump atom" id="atom-' +
            id.replaceAll(".", "-") +
            '">' +
            '<div class="atom-meta"><a class="num" href="#rubric/' +
            id +
            '">' +
            id +
            " ↗</a>" +
            (diff ? pill("评委分歧", "gold") : "") +
            (between ? pill("两份交付不同", "green") : "") +
            (cases.length ? minor("有复核案例") : "") +
            "</div>" +
            '<details class="proof" data-id="' +
            id +
            '"><summary><span class="condition-text">' +
            h(it.detail || it.zh) +
            "</span>" +
            voteMatrix(per, id) +
            '<span class="chevron" aria-label="查看证据">›</span></summary><div></div></details></article>',
        );
      }
      return hits.length
        ? "<h2>" +
            g.id +
            "　" +
            h(g.cn) +
            "　" +
            pill("权重 " + g.weight) +
            "</h2>" +
            fold(
              "评分组原文及各端组内得分",
              pre(g.question) +
                table(
                  ["交付端", "来源", "全组状态", "组内通过", "权重"],
                  per.flatMap((ls, i) =>
                    ls.map((s) => {
                      let g1 = s.summary.groups.find((x) => x.id === g.id);
                      return [
                        agents[i],
                        title(s),
                        verdict(g1.state),
                        g1.passed + "/" + g1.n,
                        g1.state === "PASS"
                          ? g1.weight
                          : g1.state === "FAIL"
                            ? 0
                            : "—",
                      ];
                    }),
                  ),
                ),
            ) +
            hits.join("")
        : "";
    });
    $("#results").innerHTML =
      '<div class="sub">' +
      (source ? "范围 · " + title(source) + "　" : "") +
      "显示 " +
      n +
      " / " +
      t.n +
      " 条　·　点击条件看证据　　✓ 通过　× 未通过　— 缺失　! 异常或待核实</div>" +
      (content || '<div class="empty">没有符合当前筛选的评分项。</div>');
    $$(".proof").forEach((el) => {
      el.ontoggle = () => {
        if (el.open && !el.lastElementChild.innerHTML)
          el.lastElementChild.innerHTML = proofBody(el.dataset.id);
      };
      if (
        el.dataset.id === focus ||
        stateObj.expanded?.includes(el.dataset.id)
      ) {
        el.open = true;
        el.ontoggle();
      }
    });
    if (focus) {
      const atom = root.getElementById
        ? root.getElementById("atom-" + focus.replaceAll(".", "-"))
        : $$("article").find(
            (e) => e.id === "atom-" + focus.replaceAll(".", "-"),
          );
      if (atom) scrollToNode(atom);
    }
  }
  const hasCitationIssue = (vote) =>
    !!Object.keys(vote?.citation_issues || {}).length;
  function summaryCases() {
    return renderReliability(refs(), d.combinedStats, { h, join, fold, table });
  }
  function taskCases(active) {
    const groups = Object.values(groupsBy(active, (c) => c.key));
    return (
      (active.some((c) => c.kind !== "原件复核")
        ? ""
        : '<p class="sub">本题没有五维测试副本。</p>') +
      (groups.length
        ? '<div class="task-cases">' +
          join(groups, (cs) => {
            const v = cs.find((c) => c.kind === "五维");
            const original = cs.find((c) => c.kind === "原件复核");
            const c = v || original;
            return (
              '<div class="case-line"><div><b>' +
              h(c.title) +
              "</b>" +
              minor(c.key + (c.dim ? " · " + c.dim : "")) +
              '</div><div class="row">' +
              (original
                ? local("cases/" + c.key + "/原件复核", "原件复核")
                : "") +
              (v ? local("cases/" + c.key + "/五维", "正反例对比") : "") +
              "</div></div>"
            );
          }) +
          "</div>"
        : minor("暂无原件复核。"))
    );
  }
  const hasPairTable = (c) => c.kind === "五维";
  function variantTitle(c) {
    if (c.variant === "literal") return "直接表达";
    if (c.variant === "equivalent") return "等价表达";
    return c.expected === "FAIL" ? "反例" : "正例";
  }
  function caseCard(c) {
    let i = d.cases.indexOf(c),
      scope = c.docs ? "case" + i : String(agents.indexOf(c.agent)),
      tag = variantTitle(c);
    let evidenceText = c.delta
      ? join(Object.entries(c.delta), ([fi, ns]) => {
          let [name, doc] = Object.entries(c.docs)[+fi];
          return (
            '<div class="sub">' +
            h(name) +
            " · 文件 " +
            fi +
            "</div>" +
            join(
              ns,
              (n) =>
                '<div class="evidence">' +
                btn(
                  "第 " + n + " 行 · 查看上下文",
                  "view:" + scope + ":" + fi + ":" + n,
                  "link",
                ) +
                dual(doc.cn[n - 1], doc.lines[n - 1]) +
                "</div>",
            )
          );
        })
      : "";
    const voteTable = hasPairTable(c)
      ? ""
      : table(
          ["评委", "首轮或单轮", "第二轮", "与参考对照"],
          Object.entries(c.votes).map(([name, vs]) => [
            h(name),
            verdict(vs[0]?.decision),
            vs.length > 1 ? verdict(vs[1]?.decision) : "—",
            vs
              .map((v) =>
                !valid(v.decision)
                  ? "缺判"
                  : v.decision === c.expected
                    ? "一致"
                    : v.decision === "PASS"
                      ? "误放"
                      : "误拒",
              )
              .join(" / "),
          ]),
        );
    return (
      (hasPairTable(c)
        ? '<div class="variant"><h3>' +
          h(tag) +
          (c.blind ? "　" + minor(c.uid) : "") +
          "</h3>" +
          (c.blind && !c.referenceReview
            ? '<div class="row reference-line">' +
              (c.blind ? "人工盲评 " + verdict(c.blind) : minor("未存盲评")) +
              (c.review && c.review !== c.blind
                ? "　助手补评 " + verdict(c.review)
                : "") +
              "</div>"
            : "")
        : '<div class="box"><h3>' +
          h(c.agent || tag) +
          "</h3><div>" +
          minor(c.origin) +
          (c.blind ? "　盲评 " + verdict(c.blind) : "") +
          (c.review ? "　复核 " + verdict(c.review) : "") +
          (c.kind === "原件复核" ? "　最终参考 " : "　预期 ") +
          verdict(c.expected) +
          "</div>") +
      (c.referenceReview
        ? fold(
            "人工补审 · " +
              c.referenceReview.label +
              "（" +
              c.referenceReview.relation +
              "）",
            (c.blind && c.kind === "五维"
              ? "<p>最初盲评 " +
                verdict(c.blind) +
                (c.review && c.review !== c.blind
                  ? "　助手补评 " + verdict(c.review)
                  : "") +
                "</p>"
              : "") +
              (c.referenceReview.shared
                ? txt(
                    "本份为" +
                      c.referenceReview.name +
                      "。甲乙共用评语，文字只解释甲。",
                  )
                : "") +
              txt("人工原话　" + c.referenceReview.reason) +
              (c.referenceReview.clarification
                ? txt("资料核对　" + c.referenceReview.clarification)
                : ""),
          )
        : "") +
      txt(c.desc) +
      (c.comparison
        ? table(
            c.comparison[0].map(h),
            c.comparison.slice(1).map((r) => r.map(h)),
          )
        : "") +
      (c.pairs?.length
        ? c.translated
          ? join(
              c.pairs,
              ([loc, x, y]) =>
                '<div class="evidence">' + minor(loc) + dual(y, x) + "</div>",
            )
          : table(
              ["要求", "实际交付"],
              c.pairs.map(([loc, x, y]) => [
                h(x),
                h(y) + "<br>" + minor("文件号.提取行 " + loc),
              ]),
            )
        : "") +
      (c.blindNote ? txt("盲评备注　" + c.blindNote) : "") +
      (c.note && (c.blind || c.kind !== "五维")
        ? hasPairTable(c)
          ? fold("参考标签说明", txt(c.note))
          : '<div class="call">' + txt(c.note) + "</div>"
        : "") +
      (evidenceText ? fold("核对修改处与原文", evidenceText, false) : "") +
      voteTable +
      fold(
        "逐轮判词与引用",
        join(Object.entries(c.votes), ([name, vs]) =>
          join(
            vs,
            (v, n) =>
              '<div class="judge"><b>' +
              h(name) +
              " · 第 " +
              (n + 1) +
              " 轮" +
              "</b> " +
              verdict(v.decision) +
              explain(v, scope) +
              "</div>",
          ),
        ) + (c.run ? fold("取材运行编号", minor(c.run)) : ""),
      ) +
      "</div>"
    );
  }
  function rounds(v, m) {
    const entries = v.votes[m] || [];
    const show = (z, prefix) => {
      if (!valid(z.decision)) return prefix + verdict(z.decision);
      const pass = z.decision === "PASS",
        correct = z.decision === v.expected;
      return pill(
        prefix +
          (pass ? "通过" : "未通过") +
          (correct ? "" : pass ? " · 误放" : " · 误拒"),
        correct ? "green" : "red",
      );
    };
    const marked = entries.some(hasCitationIssue)
      ? "<br>" + pill("引用异常", "gold")
      : "";
    if (
      entries.length === 2 &&
      valid(entries[0].decision) &&
      entries[0].decision === entries[1].decision
    )
      return show(entries[0], "两轮均") + marked;
    return (
      entries.map((z, i) => show(z, "第 " + (i + 1) + " 轮")).join("<br>") +
        marked || "未覆盖"
    );
  }
  function archiveIndex(part) {
    const taskRows = all.map((a) => {
      const matching = d.cases.filter(
        (c) => c.key.startsWith(a.key + ".") && c.kind === part,
      );
      const unique = Object.values(groupsBy(matching, (c) => c.key));
      return unique.length
        ? fold(
            h(a.title) + "　" + minor(unique.length + " 条条件"),
            join(
              unique,
              ([c]) =>
                '<div class="pick">' +
                jump(
                  a.key,
                  "cases/" + c.key + "/" + part,
                  c.uid + " · " + (c.title || c.key),
                ) +
                "</div>",
            ),
          )
        : "";
    });
    const missing = all.filter((_, i) => !taskRows[i]);
    return (
      taskRows.join("") +
      (missing.length
        ? fold("未覆盖的题目", minor(missing.map((x) => x.title).join("、")))
        : "")
    );
  }
  function caseView(focus, kind) {
    const x = d.cases;
    if (key && !focus && !kind) return taskCases(x);
    // Old bookmarks resolve to the current condition or the one combined summary.
    if (!key && kind !== "原件复核") return summaryCases();
    const part =
      kind === "原件复核"
        ? kind
        : x.some((c) => c.key === focus && c.kind === "五维")
          ? "五维"
          : "原件复核";
    const visible = x.filter(
      (c) => c.kind === part && (!focus || focus === c.key),
    );
    const groups = groupsBy(visible, (c) => c.key);
    const label = part === "原件复核" ? "原始交付复核" : "正反例对比";
    return (
      '<div class="navline">' +
      local("cases", key ? "← 本题案例" : "← 可靠性测试") +
      "　/　" +
      h(label) +
      "</div>" +
      (!focus && !key
        ? txt(
            "共复核 " +
              visible.length +
              " 条原始交付的评分条件。以最终复核为参考，逐项注明人工或助手来源。",
          )
        : "") +
      (!focus ? reliabilityBreakdown(visible, part) : "") +
      (focus && part === "五维"
        ? '<div class="row archives">' +
          jump("", "cases", "查看全部 17 题统计 →") +
          "</div>"
        : "") +
      (!key
        ? archiveIndex(part)
        : visible.length
          ? join(Object.entries(groups), ([id, cs]) => {
              const c = cs[0],
                u = c.uid;
              return (
                '<article><div class="row spread">' +
                local("rubric/" + id, id + " · 对比原评分") +
                minor(
                  (c.blind ? cs.map((v) => v.uid).join(" / ") : u) +
                    (c.dim ? " · " + c.dim : ""),
                ) +
                "</div><h2>" +
                h(c.title) +
                "</h2>" +
                txt(c.rule || byId(id)?.zh) +
                (c.audit || part === "五维"
                  ? fold(
                      "案例说明",
                      (part === "五维" ? minor(c.origin) : "") +
                        (c.audit ? txt(c.audit) : "") +
                        (part === "五维" && !c.blind && c.note
                          ? txt(c.note)
                          : ""),
                    )
                  : "") +
                (d.auditKeys?.includes(id) &&
                ["五维", "原件复核"].includes(part)
                  ? '<div class="row archives"><a target="_self" href="?audit=results&amp;criterion=' +
                    h(id) +
                    '">判词核查 →</a>' +
                    riskLink(id) +
                    "</div>"
                  : "") +
                (hasPairTable(c)
                  ? table(
                      ["交付版本", "预期", ...models.slice(0, 3)],
                      cs.map((v) => [
                        (v.blind ? h(v.uid) + " · " : "") + variantTitle(v),
                        verdict(v.expected),
                        ...models.slice(0, 3).map((m) => rounds(v, m)),
                      ]),
                    )
                  : "") +
                (hasPairTable(c)
                  ? '<div class="variants">' + join(cs, caseCard) + "</div>"
                  : join(cs, caseCard)) +
                "</article>"
              );
            })
          : '<div class="empty">本题在这一来源没有覆盖。可切换其他来源，缺失不会记为错误。</div>')
    );
  }
  let current = "",
    panel = "";
  function viewport() {
    let node = host.host || host;
    while (node && node !== document.body) {
      if (["auto", "scroll"].includes(getComputedStyle(node).overflowY))
        return node;
      node = node.parentElement;
    }
    return document.scrollingElement;
  }
  function scrollToNode(node) {
    requestAnimationFrame(() =>
      requestAnimationFrame(() => node.scrollIntoView({ block: "start" })),
    );
  }
  function persist() {
    sessionStorage.setItem(storeKey, JSON.stringify(stateObj));
  }
  function remember() {
    if (!current) return;
    if (panel === "cases" && !key && $(".heat-map"))
      stateObj.testOpen = $$(".heat-map details[open]").map(
        (el) => el.dataset.dim,
      );
    if (panel === "rubric")
      stateObj.expanded = $$(".proof[open]").map((el) => el.dataset.id);
    stateObj.scroll ??= {};
    stateObj.scroll[current] = viewport().scrollTop;
    persist();
  }
  function paint(restore = false) {
    let [part = "", arg = "", kind = ""] = decodeURIComponent(
      location.hash.slice(1),
    ).split("/");
    if (
      !(
        key
          ? ["overview", "files", "rubric", "cases"]
          : ["home", "summary", "cases"]
      ).includes(part)
    )
      part = key ? "overview" : "summary";
    const focus = /^[A-Z]\.\d{2}\.\d{2}$/.test(arg) ? arg : "";
    if (!key && part === "cases" && !kind && d.auditReady) {
      location.replace("?audit=insights#cases");
      return;
    }
    current = location.hash || "top";
    panel = part;
    source = null;
    root.innerHTML =
      '<div class="reader">' +
      top(part) +
      nav(part) +
      {
        home,
        summary: cross,
        overview,
        files,
        rubric: () => rubric(focus ? "" : arg, focus),
        cases: () => caseView(focus, kind),
      }[part]() +
      "<dialog></dialog>" +
      btn("↑ 顶部", "top", "pin") +
      "</div>";
    if (!key && part === "home") cards();
    if (part === "cases" && !key) {
      for (const el of $$(".heat-map details"))
        el.open = !!stateObj.testOpen?.includes(el.dataset.dim);
    }
    if (part === "files") $$(".filebox").forEach((x) => draw(x.dataset.scope));
    if (part === "rubric") {
      if (kind && models.includes(kind))
        source =
          runs
            .flatMap(scores)
            .find((s) => s.name === kind && !s.version.startsWith("extra-")) ||
          null;
      listRubric(focus);
    }
    if (!(focus && part === "rubric"))
      requestAnimationFrame(() =>
        requestAnimationFrame(() => {
          const old = restore && stateObj.scroll?.[current];
          viewport().scrollTop = old || 0;
          updatePin();
        }),
      );
  }
  function route() {
    remember();
    paint(true);
  }
  function click(e) {
    if (!e.target.closest(".tool-menu"))
      $(".tool-menu[open]")?.removeAttribute("open");
    const node = e.target.closest("button,a");
    if (!node) return;
    if (node.tagName === "A") {
      if (!key && node.closest(".mainnav")) {
        const next = node.hash;
        if (stateObj.scroll) delete stateObj.scroll[next];
        if (next === location.hash) {
          viewport().scrollTop = 0;
          return;
        }
      }
      remember();
      return;
    }
    if (!node.dataset.act) return;
    let [act, x, y, z] = node.dataset.act.split(":");
    if (act === "top") {
      viewport().scrollTop = 0;
      return;
    }
    if (act === "cohort" || act === "reset") {
      for (const id of ["search", "level", "filter", "order", "cohort"]) {
        stateObj[id] =
          act === "cohort" && id === "cohort" ? cohorts[+x].id : "";
        if ($("#" + id)) $("#" + id).value = stateObj[id];
      }
      if (stateObj.scroll) delete stateObj.scroll["#home"];
      persist();
      if (act === "cohort") location.hash = "home";
      else {
        $(".more-filters").open = false;
        cards();
      }
      return;
    }
    if (act === "source") {
      source = scores(runs[+x], +x)[+y];
      $("#only").value = "all";
      $("#item").value = "";
      listRubric();
      scrollToNode($("#only").closest(".tools"));
      return;
    }
    if (act === "clear") {
      source = null;
      history.replaceState(
        history.state,
        "",
        location.pathname + location.search + "#rubric",
      );
      $("#only").value = "all";
      $("#item").value = "";
      stateObj.only = "all";
      stateObj.item = "";
      persist();
      listRubric();
      return;
    }
    const dlg = $("dialog");
    if (act === "close") {
      dlg.close();
      dlg.innerHTML = "";
      return;
    }
    if (act === "view") {
      dlg.innerHTML =
        '<div class="row spread"><b>原文核对 · ' +
        h(
          x === "input"
            ? "输入资料"
            : x.startsWith("case")
              ? "实验副本"
              : agents[+x],
        ) +
        "</b>" +
        btn("关闭", "close") +
        "</div>" +
        fileReader(x, +y, +z);
      dlg.showModal();
      draw(x);
      return;
    }
    if (act === "save") {
      let [name, doc] = Object.entries(getDocs(x))[+y];
      let url = URL.createObjectURL(
        new Blob([Uint8Array.from(atob(doc.raw), (c) => c.charCodeAt(0))], {
          type: "application/octet-stream",
        }),
      );
      let a = document.createElement("a");
      a.download = name.split("/").pop();
      a.href = url;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 20000);
      return;
    }
    let st = filesState[x];
    if (!st) return;
    const doc = Object.values(getDocs(x))[st.j];
    if (act === "find") {
      let query = $("#go" + x)
          .value.trim()
          .toLowerCase(),
        i = Number(query);
      if (!Number.isInteger(i) || i < 1 || i > doc.lines.length) {
        const yes = (s, j) =>
          s.toLowerCase().includes(query) ||
          doc.cn[j].toLowerCase().includes(query);
        i =
          doc.lines.findIndex((s, j) => j >= st.line && yes(s, j)) + 1 ||
          doc.lines.findIndex(yes) + 1;
      }
      if (!i) {
        $("#range" + x).textContent = "未找到该内容";
        return;
      }
      st.line = i;
      st.highlight = true;
    } else
      st.line = Math.min(
        doc.lines.length,
        Math.max(1, st.line + (act === "next" ? 60 : -60)),
      );
    draw(x);
  }
  function change(e) {
    let id = e.target.id,
      v = e.target.value;
    if (e.type === "change" && e.target.tagName === "INPUT") return;
    if (id === "only" && ["diff", "between", "gap", "supplement"].includes(v))
      source = null;
    if (
      ["search", "level", "filter", "order", "cohort", "only", "item"].includes(
        id,
      )
    ) {
      stateObj[id] = v;
      persist();
      if (!key) cards();
      else listRubric();
      return;
    }
    if (id.startsWith("pick")) {
      let scope = id.slice(4);
      e.target.closest(".filebox").outerHTML = fileReader(scope, +v);
      draw(scope);
    }
    if (id.startsWith("mode")) {
      let scope = id.slice(4);
      filesState[scope].mode = v;
      draw(scope);
    }
  }
  function typing(e) {
    if (e.target.tagName === "INPUT" && !e.isComposing) change(e);
  }
  function enter(e) {
    if (e.key === "Escape") {
      const menu = $(".tool-menu[open]");
      menu?.removeAttribute("open");
      menu?.querySelector("summary")?.focus();
    }
    if (e.key === "Enter" && e.target.id.startsWith("go"))
      e.target.nextElementSibling.click();
  }
  const releaseHelp = attachHelp(root);
  const scrollHost = viewport();
  function updatePin() {
    const pin = $(".pin");
    if (pin) pin.hidden = scrollHost.scrollTop < 320;
  }
  scrollHost.addEventListener("scroll", updatePin, { passive: true });
  root.addEventListener("click", click);
  root.addEventListener("change", change);
  root.addEventListener("input", typing);
  root.addEventListener("keydown", enter);
  window.addEventListener("hashchange", route);
  window.addEventListener("pagehide", remember);
  paint(true);
  return () => {
    scrollHost.removeEventListener("scroll", updatePin);
    releaseHelp();
    root.remove();
    root.removeEventListener("click", click);
    root.removeEventListener("change", change);
    root.removeEventListener("input", typing);
    root.removeEventListener("keydown", enter);
    window.removeEventListener("hashchange", route);
    window.removeEventListener("pagehide", remember);
  };
}
