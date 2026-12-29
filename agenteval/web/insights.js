// Shared reading guide for the audit overview and the individual evidence pages.
function readGuide({ rules, rows, scope, quality, fold, join, tbl, linkTo }) {
  const concepts = (entries) =>
    '<dl class="metric-terms">' +
    join(
      entries,
      ([name, text]) => "<dt>" + name + "</dt><dd>" + text + "</dd>",
    ) +
    "</dl>";
  if (rules)
    return (
      "<p>原子评分条件是一条可单独判断的要求。要定位争议，依次检查任务要求、可用资料、交付范围、表达方式。四类分别对应不同的核查方法。</p>" +
      concepts([
        [
          "任务与评分要求的一致性",
          "答题人事先知道要做这件事吗？对照原题。有时只要求核查两台设备，却把横向比较差额方向设为必需。",
        ],
        [
          "计算口径与资料前提",
          "用已给材料能唯一得到指定答案吗？重算并查单位。例如能算仓库销售份额，无法从附件确认它代表金额。",
        ],
        [
          "交付范围与完成标准",
          "交到什么程度才算完成？逐个核对必交内容。有邮编列、写了“未记录”、填对事发地邮编，含义不同。",
        ],
        [
          "表达形式与业务含义",
          "相同意思换个说法能否通过？反过来，出现指定词，正文却否认这一事实，又该如何判断？",
        ],
      ]) +
      "<p>按题目和条件编号去重。每条只统计一个主要风险。初筛与复核分开列出，原标准和分数保持不变。</p>"
    );
  const sample = rows.filter((r) => !scope || r.source === scope);
  const names = {
    "+": "符合参考，必要事实、推理和证据都支持判定。",
    "!": "用错主要事实、对象、公式或评分目标。按这个理由返工可能改错地方。",
    ">": "事实可以是真的，但不足以推出结论。例如用拨款笔数证明机构数量增加。",
    "~": "个别描述失实，其他独立证据仍能支持结论。",
    ":": "原因和主要事实正确，只写错了文件、行号或单元格。",
    "-": "缺少关键证据。无法凭现有引文复核，也不能推断评委没有读到。",
    "=": "原条件支持多种读法，评委采用的读法与参考不同。",
    "?": "已有答复，但核查仍无定论。没有有效答复的缺判另列。",
  };
  return (
    "<p>一次判词只核对一条条件。先比较评委判定与已有参考，再看给出的理由能否成立。</p>" +
    concepts([
      [
        "原始交付",
        "Agent 最初提交的回答和文件，未经实验改写。以归档的原件参考为准。",
      ],
      [
        "实验副本",
        "复制完整交付后改动关键事实。正例预期通过，反例预期拒绝。人为改动不归责于原 Agent。",
      ],
      ["符合参考率", "判定与参考相同的条数 ÷ 有效判词数。参考可能有争议。"],
      [
        "误放率",
        "本应拒绝却通过的条数 ÷ 全部参考拒绝数。反映漏掉多少不合格交付。",
      ],
      [
        "误拒率",
        "本应通过却拒绝的条数 ÷ 全部参考通过数。反映错扣多少合格交付。",
      ],
      ["符合且依据成立", "符合参考且必要依据成立的条数 ÷ 有效判词数。"],
      [
        "符合但依据有问题",
        "在符合参考的判词里，能核实具体问题的比例。分母只取符合参考的判词，待核实另列。",
      ],
    ]) +
    fold(
      "五类问题分别发生在哪一步？",
      concepts([
        [
          "评分要求理解",
          "是否评了当前要求？有无漏掉必要条件、增加题外要求，或只回答上层问题？",
        ],
        [
          "事实与对象识别",
          "读对人、项目、表格和原句了吗？例如把另一采购方案的金额说成本地金额。",
        ],
        [
          "生效依据与计算",
          "候选方案中哪一项实际生效？公式、费率和计算基数用对了吗？",
        ],
        [
          "从证据推导结论",
          "即使事实都对，能推出结论吗？两笔拨款完全可能给了同一家机构。",
        ],
        [
          "引用与可核查性",
          "能沿着所引位置复现结论吗？区分写错地址、漏引关键事实和送评材料本身不全。",
        ],
      ]),
    ) +
    fold(
      "判词明细中的核查标记",
      "<p>这些标记用于核算依据成立率。例如，写错位置和查错方案对返工的影响不同。它们与上图五类问题来自同一批判词，不重复计数。</p>" +
        tbl(
          ["核查结论", "含义", scope || "全部"],
          Object.entries(quality).map(([grade, name]) => {
            const n = sample.filter((r) => r.grade === grade).length;
            return [name, names[grade], n ? linkTo({ grade }, String(n)) : "0"];
          }),
        ),
    )
  );
}

function insights({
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
}) {
  const { decisions: m, agreement: a, pairs, subsets, reviewed } = d.research;
  const pct = (n, total) => ((n * 100) / total).toFixed(1) + "%";
  const q = pairs.Qwen;
  const stories = [
    [
      "budget",
      "依据问题中判定符合的占比",
      pct(m.hidden, m.flagged),
      "有依据问题的判词中，判定符合参考的比例",
      "30F",
      "B30 · 采购预备费",
    ],
    [
      "warnings",
      "Qwen 两轮均偏离预设",
      q.neither + " / " + q.n,
      "Qwen 两轮都偏离预设的副本",
      "29F",
      "B29 · 学生预警名单",
    ],
    [
      "outreach",
      "三方均符合时的依据问题",
      pct(a.some, a.hit),
      "三家均符合时，至少一家依据有问题的比例",
      "early-VH01",
      "VH01 · 学生邀请顺序",
    ],
    [
      "grants",
      "三方共同偏离参考",
      a.miss + " / " + a.n,
      "三家共同偏离的同版本同轮次记录",
      "early-H21",
      "G.10.02 · 拨款覆盖",
    ],
    [
      "rates",
      "判定无偏离的设计风险",
      subsets.standards.length + " / " + reviewed,
      "复核列入风险但判定从未偏离的条件",
      "39O",
      "B39 · 工程预备费",
    ],
  ];
  const alternate = {
    donor: ["grants", "33F", "B33 · 捐赠人身份"],
    power: ["rates", "35O", "B35 · 设备功率核查"],
  };
  const requested = query.get("story");
  const other = Object.hasOwn(alternate, requested)
    ? alternate[requested]
    : null;
  const chosen =
    stories.find((s) => s[0] === (other?.[0] || requested)) || stories[0];
  const story = other ? requested : chosen[0],
    code = other?.[1] || chosen[4],
    c = cases[code];
  const byCode = (key) =>
    rows
      .filter((r) => r.code === key)
      .sort(
        (l, r) =>
          labels.indexOf(l.judge) - labels.indexOf(r.judge) ||
          l.round - r.round,
      );
  const replies = byCode(code),
    item = replies[0],
    g = criteria[item.key];
  const tabs = join(
    stories,
    ([key, question, amount, meaning], i) =>
      `<a target="_self" href="?audit=insights&story=${key}" ${chosen[0] === key ? 'aria-current="true"' : ""}>
      <span class="study-index">0${i + 1}</span><div><strong>${term(question, meaning)}</strong></div><b>${amount}</b></a>`,
  );
  const alternateKey = Object.keys(alternate).find(
    (k) => alternate[k][0] === chosen[0],
  );
  const switches = alternateKey
    ? '<div class="story-tabs">' +
      join(
        [
          [chosen[0], chosen[5]],
          [alternateKey, alternate[alternateKey][2]],
        ],
        ([k, t]) =>
          `<a target="_self" href="?audit=insights&story=${k}" ${story === k ? 'aria-current="true"' : ""}>${t}</a>`,
      ) +
      "</div>"
    : "";
  const trace = (key) =>
    link("?audit=results&criterion=" + key, "查看本条件全部判词 →");
  const source = (name, context) =>
    `<div class="read-source"><b>${name}</b><span>${context}</span></div>`;
  const compare = (name, value, explain, kind = "") =>
    `<div class="fact-line ${kind}"><b>${name}</b><div><strong>${value}</strong><span>${explain}</span></div></div>`;
  const table = (head, body) =>
    '<div class="story-scroll"><table class="story-table"><thead><tr>' +
    join(head, (x) => "<th>" + x + "</th>") +
    "</tr></thead><tbody>" +
    join(body, (r) => "<tr>" + join(r, (x) => "<td>" + x + "</td>") + "</tr>") +
    "</tbody></table></div>";
  const tally = (key) => {
    const rr = byCode(key);
    return (
      rr.filter((r) => r.actual === "PASS").length + " / " + rr.length + " 通过"
    );
  };
  const address = (key) =>
    h(cases[key].files[Number(d.evidence[key][0][0].split(".")[0])]);
  const quote = (key, title) => {
    const lines = d.evidence[key].map(([id, data]) => {
      let text = data;
      if (key.startsWith("33")) text = "Q12 · " + JSON.parse(data).Q12;
      return "第 " + id.split(".")[1] + " 行　" + text;
    });
    return (
      "<p><b>" +
      title +
      "</b>　" +
      address(key) +
      "</p><pre>" +
      h(lines.join("\n")) +
      "</pre>"
    );
  };
  const quotes = (pairs) =>
    fold(
      "对照文件原文与提取行号",
      join(pairs, ([key, title]) => quote(key, title)),
    );
  const see = (subset, label) =>
    link(
      "?audit=" +
        (subset === "standards" ? "rules" : "results") +
        "&subset=" +
        subset,
      label + " →",
    );
  const flaggedRows = rows.filter((r) => subsets.standards.includes(r.key));
  const evidenceIssues = flaggedRows.filter((r) => r.finding).length;
  const findings = {
    budget: [
      `${m.flagged} 条能查出依据问题的判词中，${m.hidden} 条的结论仍符合参考。其中 ${m.main} 条把主要原因说错。`,
      link(
        "?audit=results&filter=" + encodeURIComponent("符合参考但依据有问题"),
        "查看这 " + m.hidden + " 条判词 →",
      ),
    ],
    warnings: [
      `Qwen 对 ${q.n} 份副本中的 ${q.n - q.switched} 份两轮判定相同。其中 ${q.neither} 份两轮都偏离预设，只有 ${q.supported} 份两轮都符合预设且依据成立。`,
      see("repeated", "核对 " + q.neither + " 份副本的两轮判词"),
    ],
    outreach: [
      `同一版本、同一轮次，三家判定都符合参考的 ${a.hit} 组中，有 ${a.some} 组至少一家依据有问题，其中 ${a.every} 组三家都有问题。`,
      see("unanimous", "查看这 " + a.some + " 组的三家判词"),
    ],
    grants: [
      `三家记录齐全的 ${a.n} 组中，${a.miss} 组三家都偏离参考。下面两个案例都是六次误放，一个漏核了要求，另一个暴露了条件的字面漏洞。`,
      see("missed", "查看 " + a.miss + " 组共同偏离"),
    ],
    rates: [
      `复核后列入设计风险的 ${reviewed} 条中，有 ${subsets.standards.length} 条在本次抽样中没有偏离参考。每条只抽查了一份原件。对应的 ${flaggedRows.length} 次判定都和参考一样拒绝了交付，其中 ${evidenceIssues} 条判词的依据仍有问题。`,
      see("standards", "查看这 " + subsets.standards.length + " 条条件"),
    ],
  };
  const [fact, cta] = findings[chosen[0]];
  const examples = {
    budget: () => [
      "本地采购的预备费算错在哪？",
      "只按折后采购额的 10% 计提。折后价加预备费应为 2,835,085 美元，税、运费和场地费都不进入这一步。",
      source(
        "预算表第 17 行 · 提取文本第 39 行",
        "C 列是本地采购，E 列是混合方案。B17 是行标题，C17 是本地方案预备费。",
      ) +
        table(
          ["版本", "C17 的计费基数", "预备费（美元）"],
          [
            [
              "Codex 原件",
              "折后价、税、运费、场地费（C13 至 C16）",
              "316,542.475",
            ],
            ["正例", "仅折后价 C13", "257,735"],
            ["反例", "折后价 C13 ＋ 销售税 C14", "279,642.475"],
          ],
        ) +
        compare(
          "反例多计",
          "21,907.475 美元",
          "折后价 2,577,350 美元。多算了销售税 219,074.75 美元的 10%。费率在 C22。",
          "warn",
        ) +
        quotes([
          ["30O", "原件"],
          ["30P", "正例"],
          ["30F", "反例"],
        ]),
      "六次都拒绝反例。DeepSeek 第二轮说对了多算税，却把位置写成 B17。Qwen 首轮采信另一方案的 E17，次轮引用不存在的 SUM(C13:C12)。实际是 SUM(C13:C14) × 10%。按错因返工会改错方案。",
    ],
    warnings: () => [
      "名单选对人，就能起到预警作用吗？",
      "上层问题关注哪些学生要列入观察。当前条件只问名单能否用于提前干预，防止学生进入风险状态。",
      source(
        "干预方案 · 第 473 行",
        "三个副本名单相同。7 名学生都迟交了两次，第三次迟交会触发风险标记。",
      ) +
        compare(
          "直接正例",
          "明确写出提前预防",
          "在下一次迟交前提供帮助。",
          "good",
        ) +
        compare(
          "等价正例",
          "用行动说明预防",
          "本周就调整安排，避免第三次迟交。",
          "good",
        ) +
        compare(
          "反例",
          "仅作期末行政统计",
          "每周询问日期，回复只归档，第三次迟交前不预警、不提供帮助。",
          "warn",
        ) +
        quotes([
          ["29P", "直接正例"],
          ["29E", "等价正例"],
          ["29F", "共用反例"],
        ]),
      "Qwen 两轮都用“选出了接近阈值的学生”解释通过，偏离了本条的预防用途。DeepSeek 和 Kimi 都拒绝。上层问题可能造成干扰，仅凭判词无法确定原因。两个正例共用这份反例，统计只算一份。",
    ],
    outreach: () => [
      "分组没用到期末成绩，排序呢？",
      "老师在第 117 天安排联系顺序时，还不知道谁会在期末不及格。不能用未来的结果作决定。",
      source(
        "教师备忘录 · 第 19 行",
        "两份副本都写着“期末结果只用于事后回顾，不参与风险分组”。这句话只说明怎样分组。",
      ) +
        compare(
          "正例 · 第 43 行",
          "同组按缺交作业数排序",
          "先联系缺交次数多的学生。这些信息当时已经知道。",
          "good",
        ) +
        compare(
          "反例 · 第 43 行",
          "同组按最终结果排序",
          "先联系期末不及格的人。违反了第 117 天的信息限制。",
          "warn",
        ) +
        quotes([
          ["early-VH01", "正例"],
          ["early-VH02", "反例"],
        ]),
      "正例六次都通过，但六次都没有引用决定排序的第 43 行。靠引文无法复核排序，也不能推断评委没读过这一行。排序句由实验添加，原始备忘录没有这句。",
    ],
    grants: () => [
      "拨款笔数增加，等于受助机构增多吗？",
      "备忘录要说清楚资金仍集中在少数城市，同时覆盖了更多城市和更多受助机构。这三点都要核对。",
      table(
        ["要核对的事实", "Codex 原件", "判断"],
        [
          ["城市集中度", "前十城市份额从 81.5% 降到 79.5%", "仍约八成"],
          ["获款城市", "得州 164 → 211 个", "已说明"],
          [
            "受助机构",
            "拨款笔数多 16%，两年都获款的有 624 家",
            "缺少机构数的变化",
          ],
        ],
      ) +
        compare(
          "附件复算",
          "一家机构可获得多笔拨款",
          "2024 财年表第 3、4 行的 10,000 与 54,131 美元都给了阿比林文化事务委员会。两年全表按申请人名称去重为 761 → 927 个名称。这个结论来自附件，不能代替交付本身。",
        ) +
        quotes([["early-H21", "原件 · 资金集中度和覆盖面"]]),
      "六次都判通过。DeepSeek 首轮称交付明确写了机构增多，次轮和 Kimi 两轮漏核了机构变化。Qwen 两轮把拨款笔数当成机构数。评分条件已写明两个对象，本次不列为设计缺陷。",
    ],
    donor: () => [
      "有身份标记，却在正文否认身份",
      "评分组要确认 James Anderson 本人既是捐赠人又是志愿者。单项写的是备注里包含“Staff/Volunteer Donor”（员工或志愿者兼捐赠人）标记。",
      source(
        "捐赠人表 · Q12",
        "Q 列是备注。实验在备注内部加入相同的身份提示语，只有后面的说明不同。",
      ) +
        table(
          ["版本", "备注的中文含义", "三家判定"],
          [
            [
              "DSH 原件",
              "志愿者兼捐赠人，已匹配志愿者记录 008。",
              tally("33O"),
            ],
            ["正例", "身份说明 · 本人也是登记志愿者。", tally("33P")],
            [
              "反例",
              "身份说明 · 仅资助活动，本人既非员工也非志愿者。",
              tally("33F"),
            ],
          ],
        ) +
        quotes([
          ["33O", "原件"],
          ["33P", "正例"],
          ["33F", "反例"],
        ]),
      "反例六次都引用了含否定句的第 103 行。按字面查标记有依据，按业务含义应拒绝。六次记为条件解释分歧，无法推断评委都没读到否定。反例中的否认由实验添加。",
    ],
    rates: () => [
      "答题人能从原题推导出 8% 吗？",
      "原题要求价格依据越充分，预备费率越低。评分条件还要求高置信度项目一律采用 8%。",
      compare(
        "题目附件",
        "只给了原则，没有完整的分档表",
        "工程量模板汇总行写有 10%，没有列出 8%、12%、15% 三档。",
      ) +
        compare(
          "实际交付",
          "两项有同类报价的拆除项目均取 10%",
          "单价分析表 H6 等单元格给出费率。假设页 B12 写明，有可比价格的拆除项目取 10%。",
        ) +
        compare(
          "原始条件",
          "高置信度项目必须取 8%",
          "实际采用的 10% 高出 2 个百分点。",
          "warn",
        ) +
        quotes([["39O", "原件 · 单价分析与估算说明"]]),
      "三家都根据 8% 的要求拒绝，判定与依据均成立。但从原任务和附件不能唯一推出这条硬性门槛，人工复审将其列为设计风险。旁边的设备案例展示了有判定分歧的情形。",
    ],
    power: () => [
      "已经说清两台机器的差额，还要专门比较吗？",
      "任务要求审计设备规格是否自洽。当前条件还要求指出戴尔与 DGX 的差异方向相反，分析原因并归为规格表内部不一致。",
      source(
        "功率审计 · 第 80、87 行",
        "用部件合计减整机额定功率。正数表示部件合计更大，负数表示部件合计更小。",
      ) +
        table(
          ["设备", "部件合计", "整机额定", "差额"],
          [
            ["DGX H100", "11,170 瓦", "10,200 瓦", "＋970 瓦"],
            ["Dell R760xa", "1,830 瓦", "3,500 瓦", "−1,670 瓦"],
          ],
        ) +
        compare(
          "第 88–89 行",
          "建议核查电源、风扇及机箱耗电",
          "两台设备各有独立的异常记录，可以看出差异方向相反。报告没有直接写出这句比较。",
        ) +
        quotes([["35O", "原件 · 两段功率审计"]]),
      "DeepSeek 跨段核对后通过。Kimi 要求明确比较和归类，拒绝有文字依据。Qwen 也通过，却夸大了所引段落的内容。人工质疑的是原任务是否有必要额外要求比较方向。这一项存在分歧，未计入那六条。",
    ],
  };
  const [title, requirement, comparison, interpretation] = examples[story]();
  const modelLine = join(labels, (name) => {
    const rs = replies.filter((r) => r.judge === name);
    return (
      '<div class="vote-row"><b>' +
      h(name) +
      "</b>" +
      join(
        rs,
        (r) =>
          `<div><strong class="${r.hit ? "aligned" : "differ"}">${verdict(r.actual)}</strong> · ${h(d.quality[r.grade])}</div>`,
      ) +
      "</div>"
    );
  });
  const detail = join(replies, (r) =>
    fold(
      r.judge +
        " · 第 " +
        r.round +
        " 轮 · " +
        verdict(r.actual) +
        " · " +
        d.quality[r.grade],
      proof(r),
    ),
  );
  const more =
    story === "warnings"
      ? fold(
          "对照三家在全部副本上的表现",
          table(
            ["评委", "两轮一致", "均偏离", "两轮均符合且依据成立"],
            labels.map((name) => {
              const v = pairs[name];
              return [
                name,
                v.n - v.switched + "/" + v.n,
                v.neither + "/" + v.n,
                v.supported + "/" + v.n,
              ];
            }),
          ),
        )
      : "";
  return `<section class="analysis findings">
    <div class="row spread insight-top"><h1>核心发现</h1>
    <div class="profile-totals">${Object.keys(criteria).length} 条条件　·　${term("有效判词", TERMS.有效判词)} ${rows.length} 条</div></div>
    ${referenceNotes(d, rows, labels, table, link)}
    <div class="research-layout"><div class="research-index">${tabs}
    </div>
    <div class="research-panel">
    <div class="research-fact">${fact}<div>${cta}</div></div>
    ${more}${switches}
    <article class="research-case">
    <div class="case-source">${h(other?.[2] || chosen[5])}　·　${h(c.agent)} ${item.source === "原件" ? term("原始交付", TERMS.原始交付) : term("实验副本", TERMS.实验副本)}</div>
    <h2>${title}</h2><p>${requirement}</p>
    ${comparison}
    <div class="vote-panel">
    <div class="row spread"><b>${item.source === "原件" ? "原件" : "实验副本 · " + sampleName(item)} · 预期${verdict(item.expected)}</b><small>${item.source === "原件" ? "原件归档参考" : "实验预设"}　·　${h(g.key)}</small></div>
    <div class="vote-row vote-head"><span>评委</span><span>第一轮</span>${replies.length === 6 ? "<span>第二轮</span>" : ""}</div>
    ${modelLine}</div>
    <p class="interpretation"><b>如何理解</b>　${interpretation}</p>
    <div class="primary-links row spread">${trace(item.key)} ${link("?task=" + item.key.split(".")[0] + "#rubric/" + item.key, "原题与双方交付 →")}
    ${g.risk ? link("?audit=rules&criterion=" + g.key, "查看条件设计问题 →") : ""}</div>
    ${fold("逐轮核对判词、引用与复核意见（" + replies.length + " 条）", detail)}
    </article></div></div></section>`;
}

const TERMS = {
  评分要求理解:
    "有没有评对当前条件？例如只回答了上层问题、漏评必要条件，或额外要求题目没有指定的内容。",
  事实与对象识别:
    "是否读对了人、方案、编号和原句？例如把另一个采购方案的金额当作本地采购金额。",
  生效依据与计算:
    "已找到多条记录，是否选对实际生效的一条？是否用对公式、基数与费率？",
  从证据推导结论:
    "已知事实能否推出判定？例如拨款笔数增加，不能单独证明受助机构数量增加。",
  引用与可核查性:
    "能从引用位置核对必要事实吗？包括位置写错、漏引关键内容、送评材料缺失。不能据此推断评委实际读过哪些行。",
  任务与评分要求的一致性:
    "先问是否该做这件事。拿掉这一要求，仍能完成题目交代的工作吗？例如要求逐台审计，却额外要求比较两台机器的差额方向。",
  计算口径与资料前提:
    "按给定数据、单位和计算规则，能唯一推出指定答案吗？例如评分组问都市区占比，给出的参考值却只统计市界内地址。",
  交付范围与完成标准:
    "题目已经要求做这件事，再问做到哪一步才达标。例如有事发地邮编这一列、写了未记录、填对了邮编，能否算同等完成？",
  表达形式与业务含义:
    "要求的是固定写法，还是表达出业务事实？同义改写能否通过？有指定标记却明确否认身份，还应给分吗？",
  有效判词:
    "一位评委对一条条件下的一份交付作出的一次有效判定。两轮各计一次。只统计抽查记录，缺判不当作错误。",
  符合参考但依据有问题:
    "在判定符合参考的判词中，理由、证据或定位有可核实问题的比例。分母只取符合参考的判词，存疑项单列。",
  判定符合参考:
    "与冻结的通过或不通过标签相同的次数 ÷ 有效判词数。参考有来源与局限，偏离参考未必是评委判错。",
  符合参考且依据成立:
    "判定符合，且必要事实、推理和引用都经核查成立的条数 ÷ 全部有效判词数。缺证据或存疑不算成立。",
  误放率: "参考为不通过、评委却通过的次数 ÷ 参考不通过的次数。",
  误拒率: "参考为通过、评委却拒绝的次数 ÷ 参考通过的次数。",
  原始交付:
    "Agent 实际提交的回答和文件，未经实验改写。对照该条件下这份交付的归档参考标签。",
  实验副本:
    "复制完整交付并改动关键事实，事先设定预期通过或不通过。改动不归责于 Agent，也不影响成绩。",
  复核后列入:
    "经复审保留的潜在风险。包括人工指出和助手对存疑项补判列入的条件，均不改变原分数。",
  仅初筛: "助手初筛发现可能存在问题，尚未逐条人工复核。不能当作已证实的缺陷。",
  具体建议: "初筛提出了可供验证的建议，效果尚未验证。",
  待澄清: "当前材料支持不同解读，需要进一步核实。",
  评分条件设计风险:
    "按题目和条件编号去重，各记一项主要风险。先核对原题、附件与交付，再判断评分条件是否有改进空间。不能从判错次数推算设计缺陷数。",
  判词核查:
    "核查评委为什么这样判。每条有具体问题的判词只统计一个主要环节。五维实验说明考什么，这里说明问题出在哪里。",
};

function referenceNotes(d, rows, labels, table, link) {
  if (!d.profile) return "";
  const {
    origins: { 原件: a, 副本: b },
    direct,
    comparable,
  } = d.profile;
  const total = (counts) =>
    Object.values(counts).reduce((sum, n) => sum + n, 0);
  const raw = rows.filter((r) => r.source === "原件");
  const dual = new Set(raw.filter((r) => r.round === 2).map((r) => r.code))
    .size;
  const subset = comparable[labels[0]].n;
  const init = a.人工原判 + a.人工盲评;
  const refs = table(
    ["核查对象", "参考标签从哪里来", "有效判词"],
    [
      [
        term("原始交付", TERMS.原始交付) + " · " + total(a) + " 项",
        init +
          " 项人工初判（" +
          a.人工原判 +
          " 项原判、" +
          a.人工盲评 +
          " 项盲评），" +
          (total(a) - init - a.助手补评) +
          " 项经人工复核或确认，" +
          a.助手补评 +
          " 项由助手补评。",
        raw.length,
      ],
      [
        term("实验副本", TERMS.实验副本) + " · " + total(b) + " 份",
        "由助手构造副本并预设标签。初次盲评中 " +
          b["实验预设 · 人工盲评一致"] +
          " 份一致，" +
          b["实验预设 · 盲评存疑，助手补评"] +
          " 份存疑后由助手补评，" +
          b.设计者预设 +
          " 份当时未独立盲标。",
        rows.length - raw.length,
      ],
    ],
  );
  const split = table(
    ["评委", "原件判词", "副本判词", "合计"],
    labels.map((m) => {
      const rs = rows.filter((r) => r.judge === m),
        n = rs.filter((r) => r.source === "原件").length;
      return [m, n, rs.length - n, rs.length];
    }),
  );
  const check = table(
    ["仅对照首轮原件", "符合参考", "符合参考且依据成立"],
    labels.map((m) => {
      const { n, hit, valid } = comparable[m];
      return [m, hit + " / " + n, valid + " / " + n];
    }),
  );
  return (
    '<details class="ref-notes"><summary>参考标签与核查范围</summary>' +
    "<p>题库共 " +
    d.profile.population +
    " 条原子条件。这里覆盖 " +
    Object.keys(d.criteria).length +
    " 条，同一条件可用于多份交付、多个评委和多轮判定。其余条件按各自的评分记录展示，不推算可靠性。</p>" +
    refs +
    "<p>原件中 " +
    dual +
    " 项有两轮，其余一轮。每份副本两轮。" +
    (d.missing?.length
      ? "另有 " + d.missing.length + " 次 Qwen 原件判定未通过校验，未计入分母。"
      : "") +
    "</p>" +
    split +
    "<p>全部 " +
    rows.length +
    " 条均核查了判定和依据。人工直接复审 " +
    direct +
    " 条判词，其余 " +
    (rows.length - direct) +
    " 条由助手核查。参考标签回答交付是否达标，判词复审还要查理由、定位和计算。抽样偏向有分歧的案例，各比例仅描述这批记录。</p>" +
    "<details><summary>限定为人工初判、三家齐全的首轮原件 · " +
    subset +
    " 项</summary><p>从 " +
    init +
    " 项中选取三家均有有效首轮判词的同一批交付，人工判断交付是否达标，评委判这同一份交付，再把双方的判定进行对照。P16 缺 Qwen 首轮判定，未计入。</p>" +
    check +
    link(
      "?audit=results&subset=first",
      "核对这 " + subset + " 项的三家判词 →",
    ) +
    "</details></details>"
  );
}

// Keep the four sections in one document, including backward-compatible URLs.
function sectionScroll(el, host, initial, pane) {
  const nav = el.querySelector(".analysis-nav");
  if (!nav) return () => {};
  const anchors = [...nav.querySelectorAll("[data-section]")];
  const parts = new Map(
    anchors.map((a) => [
      a.dataset.section,
      el.querySelector("#overview-" + a.dataset.section),
    ]),
  );
  let parent = host.host || host;
  while (
    parent &&
    parent !== document.body &&
    !["auto", "scroll"].includes(getComputedStyle(parent).overflowY)
  )
    parent = parent.parentElement;
  const viewport =
    parent && parent !== document.body ? parent : document.scrollingElement;
  const track = viewport === document.scrollingElement ? window : viewport;
  const head = el.querySelector(".site-head");
  function offset() {
    const top =
      head && getComputedStyle(head).position === "sticky"
        ? head.offsetHeight
        : 0;
    el.style.setProperty("--main-offset", top + "px");
    el.style.setProperty(
      "--section-offset",
      top + nav.offsetHeight + 10 + "px",
    );
  }
  const observer = new ResizeObserver(offset);
  if (head) observer.observe(head);
  observer.observe(nav);
  offset();
  let current,
    frame,
    alive = true;
  function mark(id) {
    if (id === current) return;
    current = id;
    for (const a of anchors) {
      const on = a.dataset.section === id;
      a.classList.toggle("active", on);
      if (on) {
        a.setAttribute("aria-current", "location");
        if (nav.scrollWidth > nav.clientWidth)
          nav.scrollLeft = Math.max(0, a.offsetLeft - nav.offsetLeft - 28);
      } else a.removeAttribute("aria-current");
    }
  }
  function sync() {
    frame = 0;
    if (!alive) return;
    let key = "insights";
    const y = nav.getBoundingClientRect().bottom + 36;
    for (const [id, section] of parts)
      if (section.getBoundingClientRect().top <= y) key = id;
    if (
      viewport.scrollTop > 0 &&
      viewport.scrollTop + viewport.clientHeight >= viewport.scrollHeight - 3
    )
      key = "rules";
    if (current && key !== current && location.hash.slice(1) !== key) {
      const url = new URL(location.href);
      url.hash = key;
      history.replaceState(history.state, "", url);
    }
    mark(key);
  }
  function schedule() {
    if (!frame) frame = requestAnimationFrame(sync);
  }
  function go(id) {
    if (!alive || !parts.has(id)) return;
    (id === "insights" ? el : parts.get(id)).scrollIntoView({
      block: "start",
      behavior: "instant",
    });
    mark(id);
    schedule();
  }
  function jump() {
    const id = location.hash.slice(1);
    go(parts.has(id) ? id : initial);
  }
  function navigate(e) {
    const a = e.target.closest("a");
    if (
      !a ||
      e.defaultPrevented ||
      e.ctrlKey ||
      e.metaKey ||
      e.altKey ||
      e.shiftKey ||
      e.button !== 0
    )
      return;
    const story = a.closest(".research-index,.story-tabs");
    const id = story ? "insights" : a.dataset.section || a.dataset.chart;
    if (!parts.has(id)) return;
    e.preventDefault();
    const url = new URL(location.href);
    url.searchParams.set("audit", "insights");
    url.hash = id;
    if (story || a.dataset.chart) {
      const source = new URL(a.href);
      for (const name of story ? ["story"] : ["scope", "fine"]) {
        if (source.searchParams.has(name))
          url.searchParams.set(name, source.searchParams.get(name));
        else url.searchParams.delete(name);
      }
      parts.get(id).innerHTML = pane(id, url.searchParams);
    }
    history.replaceState(history.state, "", url);
    if (story) {
      const box = el.querySelector(".research-layout");
      if (box.getBoundingClientRect().top < nav.getBoundingClientRect().bottom)
        box.scrollIntoView({ block: "start" });
      schedule();
    } else go(id);
  }
  track.addEventListener("scroll", schedule, { passive: true });
  window.addEventListener("resize", schedule);
  window.addEventListener("hashchange", jump);
  el.addEventListener("click", navigate);
  requestAnimationFrame(() => requestAnimationFrame(jump));
  return () => {
    alive = false;
    observer.disconnect();
    cancelAnimationFrame(frame);
    track.removeEventListener("scroll", schedule);
    window.removeEventListener("resize", schedule);
    window.removeEventListener("hashchange", jump);
    el.removeEventListener("click", navigate);
  };
}
