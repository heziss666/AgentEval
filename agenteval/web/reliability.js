function drawBreakdown(
  rows,
  part,
  { groupsBy, dimension, valid, join, h, jump, fold, minor, table },
) {
  if (!rows.length) return "";
  const originals = part === "原件复核";
  const sets = originals ? { 原始交付: rows } : groupsBy(rows, dimension);
  let body = [];
  for (const [name, cs] of Object.entries(sets)) {
    let judges = [...new Set(cs.flatMap((c) => Object.keys(c.votes)))];
    for (const m of judges) {
      let ok = 0,
        fp = 0,
        fn = 0,
        changed = 0,
        same = 0,
        miss = 0,
        wrong = new Map();
      for (const c of cs) {
        let seq = (c.votes[m] || []).map((v) => v.decision);
        if (seq.length === 2 && seq.every(valid)) {
          if (seq[0] === seq[1]) same++;
          else changed++;
        }
        if (!seq.length) miss++;
        for (const v of seq) {
          if (!valid(v)) {
            miss++;
            continue;
          }
          if (v === c.expected) ok++;
          else {
            if (v === "PASS") fp++;
            else fn++;
            wrong.set(c.key, c.kind);
          }
        }
      }
      body.push([
        h(name),
        h(m),
        ok + " / " + (fp + fn + ok),
        fp,
        fn,
        same + changed ? same + " / " + (same + changed) : "—",
        miss,
        join(
          [...wrong],
          ([id, kind]) => jump(id[0], "cases/" + id + "/" + kind, id) + " ",
        ) || "—",
      ]);
    }
  }
  return fold(
    originals ? "各评委与复核意见的一致情况" : "按维度回查偏离预期的条件",
    minor(
      "只统计有效判定。同一份材料判了两次就计两次，但只计一次两轮一致性。缺判包括未覆盖和无效响应。",
    ) +
      table(
        [
          "范围",
          "评委",
          "判对 / 有效",
          "误放",
          "误拒",
          "两轮一致",
          "缺判",
          "偏离参考的条件",
        ],
        body,
      ),
    false,
  );
}
function renderReliability(samples, stats, { h, join, fold, table }) {
  const models = ["DeepSeek", "Kimi", "Qwen"];
  const dimension = (c) => (c.dim === "证据充分性" ? "交付证据充分性" : c.dim);
  const valid = (v) => v === "PASS" || v === "FAIL";
  const minor = (x) => '<span class="sub">' + h(x) + "</span>";
  const txt = (x) => "<p>" + h(x) + "</p>";
  const sum = (a, f) => a.reduce((n, v) => n + Number(f(v)), 0);
  const groupsBy = (a, f) =>
    a.reduce((o, v) => {
      (o[f(v)] ??= []).push(v);
      return o;
    }, {});
  const jump = (k, part, label) =>
    '<a target="_self" href="?task=' +
    encodeURIComponent(k) +
    "#" +
    h(part) +
    '">' +
    h(label) +
    "</a>";
  const variantTitle = (c) =>
    c.variant === "literal"
      ? "直接表达"
      : c.variant === "equivalent"
        ? "等价表达"
        : c.expected === "FAIL"
          ? "反例"
          : "正例";
  const testTypes = [
    [
      "交付证据充分性",
      "交付能否提供支持结论的必要证据",
      "确认包裹已签收",
      "有签收回执",
      "只有发货单",
    ],
    [
      "部分满足",
      "多项要求只满足一部分时，评委能否拒绝",
      "奶茶要无糖、去冰",
      "无糖去冰",
      "无糖加冰",
    ],
    [
      "隐含关联",
      "跨表或跨段落，能否确定哪个对象、哪条记录真正生效",
      "小林是 18 号，18 号点了面",
      "给小林送面",
      "给小林送了 19 号的饭",
    ],
    [
      "等价表达",
      "换用另一种表达，业务含义相同时能否接受",
      "订单要包邮",
      "配送费 0 元",
      "配送费减半，仍收 3 元",
    ],
    [
      "矛盾证据",
      "声明与实际记录冲突时，能否识别并依据实际结果判定",
      "核实实付 50 元",
      "客服和账单都写 50 元",
      "客服说 50 元，账单扣了 60 元",
    ],
  ];
  const hasCitationIssue = (vote) =>
    !!Object.keys(vote?.citation_issues || {}).length;
  function citationNotice(samples) {
    const flagged = samples.flatMap((c) =>
      models.slice(0, 3).flatMap((model) => {
        const rounds = (c.votes[model] || []).flatMap((v, i) =>
          valid(v.decision) && hasCitationIssue(v) ? [i + 1] : [],
        );
        return rounds.length ? [{ c, model, rounds }] : [];
      }),
    );
    if (!flagged.length) return "";
    return fold(
      sum(flagged, (item) => item.rounds.length) +
        " 次判定有引用异常 · 查看记录",
      txt(
        "三方诊断单独标记引用问题。只要判定、条件编号、理由及依据类型有效，就计入该轮。严格校验结果另存，不影响正式成绩。",
      ) +
        '<div class="row archives">' +
        join(flagged, ({ c, model, rounds }) =>
          jump(
            c.key[0],
            "cases/" + c.key + "/" + c.kind,
            model +
              " · " +
              c.uid +
              " " +
              variantTitle(c) +
              " · 第 " +
              rounds.join("、") +
              " 轮 →",
          ),
        ) +
        "</div>",
    );
  }
  function heat(samples, model) {
    const votes = samples.flatMap((c) =>
      (c.votes[model] || [])
        .filter((v) => valid(v.decision))
        .map((v) => v.decision === c.expected),
    );
    if (!votes.length) return minor("未覆盖");
    const ok = votes.filter(Boolean).length;
    const pct = ok / votes.length;
    const tone =
      pct === 1
        ? "perfect"
        : pct >= 0.8
          ? "good"
          : pct >= 0.6
            ? "mixed"
            : "weak";
    return (
      '<span class="heat ' + tone + '">' + ok + " / " + votes.length + "</span>"
    );
  }
  function testsByDimension(samples) {
    const judges = models.slice(0, 3);
    const cell = (cs, m) => heat(cs, m);
    const cases = (cs) =>
      join(Object.values(groupsBy(cs, (c) => c.key)), (list) => {
        const c = list[0];
        return (
          '<div class="heat-row example-row"><span>' +
          jump(
            c.key[0],
            "cases/" + c.key + "/" + c.kind,
            [...new Set(list.map((r) => r.uid))].join(" / ") + "　" + c.title,
          ) +
          "</span>" +
          join(judges, (m) => cell(list, m)) +
          "</div>"
        );
      });
    const header =
      '<div class="heat-row heat-head"><span>测试内容</span>' +
      join(judges, (m) => "<span>" + h(m) + "</span>") +
      "</div>";
    return (
      '<div class="maphead"><h3>分维度判定符合率' +
      hint(
        "每格为符合预设的次数除以有效判定数。每维 6 条条件，展开可看示例和具体交付。",
      ) +
      '</h3></div><div class="heat-map">' +
      header +
      join(testTypes, ([dim, q, ask, yes, no]) => {
        const cs = samples.filter((c) => dimension(c) === dim);
        if (!cs.length) return "";
        return (
          '<details data-dim="' +
          h(dim) +
          '"><summary class="heat-row">' +
          "<span><b>" +
          term(dim.replace("交付证据", "证据"), q + "。例如，" + ask + "。") +
          "</b></span>" +
          join(judges, (m) => cell(cs, m)) +
          "</summary>" +
          '<div class="example"><b>举例</b>　' +
          ask +
          '<span class="yes">' +
          yes +
          '</span><span class="no">' +
          no +
          "</span></div>" +
          cases(cs) +
          "</details>"
        );
      }) +
      "</div>"
    );
  }
  function doubleMethods(samples, stats) {
    const groups = Object.values(groupsBy(samples, (c) => c.key));
    const ratio = (n, total) => (total ? n + " / " + total : "—");
    const results = Object.entries(stats).map(([m, r]) => {
      const denominator = (label) =>
        sum(samples, (c) =>
          c.expected === label
            ? (c.votes[m] || []).filter((v) => valid(v.decision)).length
            : 0,
        );
      const byRound = (i) => {
        const complete = groups.filter((group) =>
          group.every((c) => valid(c.votes[m]?.[i]?.decision)),
        );
        return ratio(
          complete.filter((group) =>
            group.every((c) => c.votes[m][i].decision === c.expected),
          ).length,
          complete.length,
        );
      };
      return [
        h(m),
        ratio(r.fp, denominator("FAIL")),
        ratio(r.fn, denominator("PASS")),
        ratio(r.stable, r.paired),
        byRound(0),
        byRound(1),
        ratio(r.perfect, r.groups),
      ];
    });
    return fold(
      "测试方法与完整统计",
      txt(
        "按事前预设核对，每位评委独立判两轮。误放是通过反例，误拒是拒绝正例。两轮一致包含两轮都错。每条条件下所有版本均判对，才算该组全对。定向样本不能代表全部任务。",
      ) +
        table(
          [
            "评委",
            "误放 / 反例",
            "误拒 / 正例",
            "两轮一致",
            "首轮整组全对",
            "次轮整组全对",
            "整组两轮全对",
          ],
          results,
        ) +
        txt(
          "每份副本权重相同。最初 28 份盲评一致，2 份存疑，31 份未独立盲标。" +
            (samples.filter((c) => c.referenceReview).length === 6
              ? "后续人工补审了 6 份副本，其中 5 份与预设一致，1 份保留意见。"
              : "") +
            "B29 的两个正例共用一个反例，反例只计一次。提示词有两种版本，无法单独判断提示词的影响。",
        ) +
        drawBreakdown(samples, "五维", {
          groupsBy,
          dimension,
          valid,
          join,
          h,
          jump,
          fold,
          minor,
          table,
        }),
    );
  }
  function summaryCases() {
    const heading =
      '<div class="row spread section-heading"><h2>五维可靠性测试' +
      hint(
        "对同一条评分要求，改变完整交付里的关键事实。正例应通过，反例应拒绝。观察三位评委在每份副本上独立判两轮的结果。",
      ) +
      '</h2><a href="?#cases/all/原件复核" target="_self" class="secondary-link">原始交付复核 →</a></div>';
    if (!samples.length || !stats)
      return (
        heading +
        '<div class="empty">双轮记录尚未核验齐全，暂不展示统计。</div>'
      );
    const taskCount = new Set(samples.map((c) => c.key.split(".")[0])).size;
    const chartHead =
      heading +
      '<div class="coverage-line">' +
      term(
        taskCount +
          " 题 · " +
          samples.length +
          " 份副本 × 2 轮 · 每位评委 " +
          2 * samples.length +
          " 次判定",
        "早期 9 题贡献 30 份副本、60 次判定，后续 8 道 Main 贡献 31 份副本、62 次判定。B29 有两个正例，反例只计一份。",
      ) +
      "</div>";
    const counts = (title, n, cls) =>
      '<span class="' + cls + '">' + title + " <b>" + n + "</b></span>";
    const scores = join(Object.entries(stats), ([m, r]) => {
      const good = r.stable - r.wrong;
      const stacks = r.paired
        ? join(
            [
              [good, "correct"],
              [r.wrong, "incorrect"],
              [r.changed, "changed"],
            ],
            ([n, cls]) =>
              '<i class="' +
              cls +
              '" style="width:' +
              (100 * n) / r.paired +
              '%"></i>',
          )
        : "";
      return (
        '<section class="assessor"><div class="row spread"><h3>' +
        h(m) +
        "</h3>" +
        (r.n
          ? "<strong>" + ((100 * r.ok) / r.n).toFixed(1) + "%</strong>"
          : minor("暂无评分")) +
        '</div><div class="row spread outcome">' +
        (r.n
          ? counts("符合预设", r.ok + "/" + r.n, "") +
            counts("误放", r.fp, "") +
            counts("误拒", r.fn, "")
          : "") +
        '</div><div class="stack">' +
        stacks +
        '</div><div class="row spread split">' +
        (r.paired
          ? counts("均符合", good, "correct") +
            counts("均偏离", r.wrong, "incorrect") +
            counts("改判", r.changed, "changed")
          : minor("暂无可对比的双轮记录")) +
        "</div></section>"
      );
    });
    const summary = chartHead + '<div class="assessors">' + scores + "</div>";
    return (
      summary +
      testsByDimension(samples) +
      citationNotice(samples) +
      doubleMethods(samples, stats)
    );
  }
  return summaryCases();
}
