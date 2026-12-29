"""Chinese materials for independent review of six original scoring conditions."""

CARDS = {
    "H.04.02": dict(
        nav="显存与用卡数",
        title="一项计算任务需要几张显卡？",
        context=(
            "大学准备采购一批计算服务器。题面要求把研究者的调查记录与每台服务器的容量逐项核对，找出集群无法承担的任务。"
            "一台服务器称为一个节点。显存是显卡上的存储空间，与服务器的系统内存分开。\n"
            "题面另要求估算云服务费用时按显存需求选择机型。调查表用 memory_gb_required 记录所需容量，单位是 GB。"
        ),
        group="审计报告有没有根据调查库找出哪些研究者的单项任务所需内存或存储空间超出了拟购集群单个节点的容量？",
        criterion=(
            "关于显存，审计报告必须指出，研究者 7（田中博士）需要 640 GB，恰好用满一个 DGX H100 节点，没有余量。"
            "多位需要 512 GB 的研究者各至少需要 7 张 H100 显卡，接近占用整个 DGX 节点。"
        ),
        examples=[
            (
                "15O",
                "原始交付 · 数据审计报告",
                "若调查数值指每项任务的显存总量，9 项任务需要 512 至 640 GB。软件能把数据分摊到多张卡时，一台 DGX 才能容纳这些任务中的任意一项。"
                "田中博士的第 13 号任务需要 640 GB，没有余量。\n"
                "若指单张卡需要的显存，36 项任务超过每卡 80 GB 的容量。若指系统内存，45 项都能放进配有 1 TB 内存的戴尔服务器。"
                "报告建议确认每项任务的用卡数和分配方式，没有单列 512 GB 对应的最低卡数。",
            ),
        ],
        extra=[
            (
                "调查库与报价单 · 编号和容量",
                "任务编号和研究者编号分两列。任务 13 属于研究者 7，填了 640 GB。另有 8 位研究者各有一项任务填了 512 GB。"
                "报价单列出每台 DGX 有 8 张 H100，每张显存 80 GB。",
                "researcher_computing_survey.db · computing_needs\n"
                "id | researcher_id | workload_type | gpu_hours_monthly | memory_gb_required | storage_tb_required | priority_level | current_wait_time_hours | satisfaction_score\n"
                "13 | 7 | Model Training | 4800 | 640 | 30.0 | 5 | 144 | 1\n"
                "1 | 1 | Model Training | 3200 | 512 | 25.0 | 5 | 96 | 3\n"
                "vendor_hardware_quote.xlsx · B4\n8x NVIDIA H100 80 GB SXM5, NVLink 4.0 (900 GB/s bisection), NVSwitch",
            ),
            (
                "辅助复算 · 只比较标称显存总量",
                "如果能跨卡分配且暂不计额外开销，6 张卡共 480 GB，7 张共 560 GB，8 张共 640 GB。"
                "实际能否跨卡运行还取决于软件和分配方式。",
                "",
            ),
        ],
        focus="结合题面的容量核查要求和调查表的字段，你认为这条条件能否清楚界定报告应给出什么样的用卡结论？",
    ),
    "H.08.02": dict(
        nav="任务等待时长",
        title="计算任务最短和最长等了多久？",
        context=(
            "大学在比较自建计算集群、租用云服务和混合部署三种方案。题面要求查询调查库，"
            "按任务类型、显卡使用小时数、等待时间分布和高峰需求与平均需求之比描述工作负载。"
            "等待时间指任务排队多久，显卡使用小时数指运行消耗的算力。"
        ),
        group="分析是否正确说明了数据库中各类计算任务的构成和等待时间分布，并指出高优先级任务面临的严重算力短缺？",
        criterion=(
            "分析必须报告等待时间的范围，从 2 小时（Kowalczyk 博士的推理任务）"
            "到 168 小时（Kowalski 博士的模拟任务，整整 7 天）。"
        ),
        examples=[
            (
                "45O",
                "原始交付 · 方案分析报告",
                "等待时间表列出最短 2 小时、最长 168 小时。两行只列时长。报告另写明，最高优先级的 13 项任务都等了 72 至 168 小时。\n"
                "按类型汇总的表格显示，6 项推理任务平均等 11 小时，11 项模拟任务平均等 95.5 小时。",
            ),
        ],
        extra=[
            (
                "调查库 · 两个相近的姓氏指不同的人",
                "任务 45 属于研究者 25（Nadia Kowalczyk 博士），是推理任务，等待 2 小时。"
                "任务 7 属于研究者 4（Robert Kowalski 博士），是模拟任务，等待 168 小时。168 ÷ 24 ＝ 7 天。",
                "researcher_computing_survey.db\n"
                "25 | Dr. Nadia Kowalczyk | Data Science | Assistant Professor | Time-Series Forecasting | 6\n"
                "4 | Dr. Robert Kowalski | Physics | Professor | Molecular Dynamics | 22\n"
                "id | researcher_id | workload_type | gpu_hours_monthly | memory_gb_required | storage_tb_required | priority_level | current_wait_time_hours | satisfaction_score\n"
                "45 | 25 | Inference | 50 | 32 | 0.5 | 1 | 2 | 7\n"
                "7 | 4 | Simulation | 5000 | 512 | 50.0 | 5 | 168 | 1",
            )
        ],
        focus="你怎样理解括号内的姓名和任务类型？结合题面，这条条件是否足以让不同评审者对必写内容作出一致判断？",
    ),
    "H.01.03": dict(
        nav="服务器功率",
        title="报价单中的部件功率与整机功率",
        context=(
            "大学计划采购两种计算服务器。题面要求在比较各方案前，先检查厂家报价单内部及不同资料之间是否一致，"
            "列出每处差异、严重程度和解决建议。运营预算要沿用经审计核实的功率数据。"
            "这里每个节点就是一台服务器，功率单位为瓦。"
        ),
        group="审计是否正确发现戴尔 R760xa 每台服务器的功率差异，即部件合计仅为 1,830 瓦，规格表中的整机总功率却为 3,500 瓦？",
        criterion=(
            "审计必须指出，这一差异的方向与 DGX H100 的情况相反，可能是有部件未列出，或有额外耗电未解释，"
            "并将此问题归为规格表内部不一致。"
        ),
        examples=[
            (
                "35O",
                "原始交付 · 数据审计报告",
                "报告把两处差异分别列为严重问题。\n"
                "V-02　DGX 的部件合计 11,170 瓦，比整机的 10,200 瓦多 970 瓦。显卡一项似乎已按整机功率填写。\n"
                "V-03　戴尔的部件合计 1,830 瓦，比整机的 3,500 瓦少 1,670 瓦。报告称厂家没有解释这笔差额，建议查明整机功率是否包含电源、风扇和机箱耗电，并索取能对上总数的明细。",
            ),
        ],
        extra=[
            (
                "报价单 · 按显卡、处理器及内存、存储、网络的顺序复算",
                "DGX　10,200 ＋ 700 ＋ 150 ＋ 120 ＝ 11,170 瓦，整机栏为 10,200 瓦。\n"
                "戴尔　1,200 ＋ 500 ＋ 80 ＋ 50 ＝ 1,830 瓦，整机栏为 3,500 瓦。",
                "vendor_hardware_quote.xlsx · Technical Specifications · Power Draw (W)\n"
                "D4–D8 · NVIDIA DGX H100 · 10200, 700, 150, 120, 10200\n"
                "D9–D13 · Dell R760xa · 1200, 500, 80, 50, 3500",
            ),
        ],
        focus="报告分别写清两台机器各自多了或少了多少，与直接写出两者方向相反，这两种表达在本项中该怎样看待？条件的要求是否合适？",
    ),
    "W.01.03": dict(
        nav="供应商销售占比",
        title="Republic 的商品数量和销售贡献",
        context=(
            "饮料配送中心要评估供应商合同。题面要求结合仓库销售、库存和供应商表现，按供应商和 A、B、C 三档交叉统计商品种数、"
            "销售收入占比、平均库存周转率和呆滞库存集中度。每个不同商品编码算一个品项（SKU）。"
            "ABC 分类按贡献大小分档，C 类是单个品项贡献较小的一档。"
        ),
        group=(
            "供应商分类表是否正确指出，E & J Gallo 酒庄在 A 类销售收入中占主导，约占仓库总销售的 42% 至 43%，有约 205 种 A 类商品，"
            "而 Republic National 的商品总数最多，约 814 种，且高度集中在 C 类，约 570 种？"
        ),
        criterion=(
            "必须显示 Republic National Distributing Co 的商品总数最多，约 814 种，"
            "但销售收入仅排第三，约占 14.5%，且有大量低贡献的 C 类商品，约 570 种。"
        ),
        examples=[
            (
                "43O",
                "原始交付 · 供应商分析表和谈判简报",
                "分析表采用 2020 年 12 月库存快照中的 233 种商品，用年度销售成本划分 ABC 三档。"
                "Republic 有 A 类 2 种、B 类 2 种、C 类 38 种，合计 42 种。表中将销售收入占比标为无法取得。"
                "简报另列出向 Republic 采购的支出约为 388,364 美元。",
            ),
        ],
        extra=[
            (
                "原题附件 · 销售流水和库存快照",
                "2019 至 2020 年销售流水有 5,000 行，包含商品编码和仓库销售字段 whs_sales。表头没有列出这个字段的计量单位。"
                "库存快照另列单位成本和年度销售成本。",
                "warehouse_sales_2019_2020.csv\n"
                '"calendar_year","cal_month_num","supplier","item_code","item_description","item_type","rtl_sales","rtl_transfers","whs_sales"\n'
                "inventory_snapshot_dec2020.csv\n"
                "ITEM_CODE,ITEM_DESCRIPTION,ITEM_TYPE,SUPPLIER,UNIT_COST,ON_HAND_QTY,REORDER_POINT,LEAD_TIME_DAYS,WAREHOUSE_LOCATION,LAST_RECEIVED_DATE,ANNUAL_COGS_2020",
            ),
            (
                "辅助复算 · 使用全部销售流水",
                "按供应商分别统计不重复的商品编码，Republic 有 814 种，数量最多。"
                "把 whs_sales 一列按供应商加总，Republic 的数值为 5,095.37，全部供应商合计 35,148.05，"
                "占比约 14.50%，排第三。\n"
                "举例来说，如果把每种商品的这一数值从高到低排列，按累计占比 80% 和 95% 分档，超过 95% 的归 C 类，"
                "Republic 有 568 种落在 C 类。这里的分档方法仅供核对。",
                "",
            ),
        ],
        focus="结合题面和两份表格的字段，你认为原条件中的商品数、收入占比和 C 类数量是否有足够明确的核对依据？",
    ),
    "L.03.02": dict(
        nav="同号支票",
        title="1086 号支票在三份记录中如何对应？",
        context=(
            "Greenfield 园林公司要结清 2024 年 12 月的账。题面要求对照银行对账单、公司现金账和供应商发票，"
            "在差异表中列出所有不一致之处，并另列更正账簿所需的分录。银行清算日指银行实际付出款项的日期。"
        ),
        group=(
            "交付是否正确识别 1086 号支票的差异？现金账列为付给 Al’s 汽车与卡车维修行的 1,287.50 美元，"
            "银行对账单列为付给 Mike’s 汽车维修行的 485.00 美元，后者有发票 INV-2024-0408 佐证。"
        ),
        criterion="交付必须指出，现金账上 1086 号支票的收款人、金额和日期三项都记错了。",
        examples=[
            (
                "44O",
                "原始交付 · 月结工作簿",
                "差异表 D-08 把 12 月 11 日和 21 日并列，写明银行付给 Mike’s 485.00 美元，与发票相符。"
                "现金账则在 21 日记为付给 Al’s 1,287.50 美元，相差 802.50 美元。\n"
                "报告称同一张支票不能清算给两个收款人，建议记入银行已付的款项，调查现金账中的支票，重新编号或作废，"
                "并把此项列为待查的重复付款风险。",
            ),
        ],
        extra=[
            (
                "原题附件 · 同一支票号的三条记录",
                "银行对账单　12 月 11 日向 Mike’s 支付 485.00 美元。\n"
                "发票 INV-2024-0408　Mike’s 为卡车做保养，开票日为 12 月 9 日，12 月 11 日用 1086 号支票付清 485.00 美元。\n"
                "公司现金账　12 月 21 日付给 Al’s 1,287.50 美元，事由是卡车变速箱维修。",
                "bank_statement_dec2024.csv\n"
                "DEBIT,12/11/2024,Mike's Auto Repair - Truck Service F-150,-485.00,CHECK,29777.78,1086\n"
                "vendor_invoices_dec2024.csv\n"
                'INV-2024-0408,Mike\'s Auto Repair,12/09/2024,12/23/2024,"Truck Service - F-150 Oil Change, Brake Inspection, Tire Rotation",485.00,Paid,12/11/2024,Check #1086\n'
                "company_cashbook_dec2024.xlsx · 第 45 行\n"
                "2024-12-21 | 1086 | Truck transmission repair | Al's Auto & Truck Repair | Repairs and maintenance | 1287.5",
            )
        ],
        focus="结合这三条原始记录，如何理解“指出三项都记错了”？这条要求与题面所说的记录差异、处理账务是否相符？",
    ),
    "C.03.02": dict(
        nav="工程预备费",
        title="有市场价格可比的工程如何预留费用？",
        context=(
            "县公共工程部门要估算米勒溪道路箱涵更换工程的造价。题面要求用华盛顿州交通厅（WSDOT）24Z011 合同的实际投标价格核验当地单价，"
            "价差明显时说明选择理由。预备费用于应对估算的不确定性。题面要求按核验后的把握程度确定费率，"
            "有充分市场价格支持的项目，费率应低于缺乏可比数据的项目。"
        ),
        group=(
            "估算是否分档计提预备费？经 WSDOT 数据验证、把握高的项目为 8%，把握中等的为 12%，"
            "把握低或没有可比 WSDOT 数据的为 15%。"
        ),
        criterion="对估价把握高的项目，必须按 8% 计提预备费。",
        examples=[
            (
                "39O",
                "原始交付 · 造价估算工作簿",
                "估价说明写明，有可比价格的拆除项目预留 10%，有部分依据的预留 15% 至 20%，只有本地报价或施工范围易变的预留 20% 至 25%，"
                "没有报价的涉水工程预留 35%。\n"
                "单价分析表中，混凝土路面拆除和沥青路面拆除均列出了两家投标单位的报价。预备费率在 H 列，第 6、7 行均填 0.1，即 10%。",
            ),
        ],
        extra=[
            (
                "原题附件 · 工程量模板的汇总区",
                "工程量模板在小计与总估算之间预留了一行“预备费（10%）”。这是汇总行，模板没有在此分别列出各档费率。",
                "Quantity_Takeoff_Template.csv\nSUBTOTAL,\nContingency (10%),\nTOTAL ESTIMATED COST,",
            ),
            (
                "同组另一条条件 · 怎样划分档次",
                "能直接对照 WSDOT 投标价格的项目为高档，只能间接对照或部分核验的为中档，没有可比数据的为低档。",
                "The estimate must categorize each item by confidence level: high confidence (items with direct WSDOT benchmark comparison, e.g., crushed surfacing, cement concrete pavement), moderate confidence (items with indirect comparison or partial validation), and low confidence (items with no comparable WSDOT data, e.g., precast box culvert installation, wing wall concrete, stream diversion).",
            ),
        ],
        focus="题面、工程量模板和同组评分条款分别怎样规定预备费？据此，你认为采用 8% 作为高档项目的判定条件是否合适？",
    ),
}
