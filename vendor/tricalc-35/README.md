# PCGen-Rust

PCGen-Rust 是围绕统一 Rule IR、`CharacterDraft` / `CharacterSnapshot`
边界和确定性引擎重构的新架构。

本实验项目采用滚动更新；不维护旧版本兼容或备份分支。

## 许可

- **源码**（`crates/`、`scripts/`、文档）：[LGPL-2.1](LICENSE)；
- **游戏数据**（`raw/`、`data/packs/`）：OGL 1.0a + PCGen 数据条款；
- **外部扩展包**（`extensions/pf1_crpg/` 提供可选 11 技能合并透镜 `ext:pf1_crpg:11skill`，`extensions/pf1_eitr/` 提供 Elephant in the Room 专长税减免透镜 `ext:pf1_eitr:feat_tax` 与整合战斗选项，`extensions/pf35e/` 提供旧版 `.lst` 变体示例）：严格隔离于核心代码与 `data/` 之外，Paizo 内容依 OGL / Community Use。

三类许可的范围、必须保留的 OGL 署名片段与商标声明见 [`NOTICE.md`](NOTICE.md)。

## 架构文档

- [`ARCHITECTURE.md`](ARCHITECTURE.md)
- [`MIGRATION.md`](MIGRATION.md)
- [`PRODUCT_SCOPE.md`](PRODUCT_SCOPE.md)
- [`ROADMAP.md`](ROADMAP.md)
- [`docs/TESTING.md`](docs/TESTING.md)
- [`docs/COHORT_MATRIX.md`](docs/COHORT_MATRIX.md)
- [`docs/M9_PACKAGING.md`](docs/M9_PACKAGING.md)
- [`docs/M9_BETA_CHECKLIST.md`](docs/M9_BETA_CHECKLIST.md)
- [`docs/archive/README.md`](docs/archive/README.md)（历史阶段设计 spike 与 sprint 记录归档，含 P4/P5/P6/P7、M9 进度、tag triage/worklist 与 deep-field 记录）
- [`RELEASE_NOTES.md`](RELEASE_NOTES.md)

## 工作区（15 个 crate）

| crate | 作用 |
|---|---|
| `pcgen-core` | ID、精确有理数、类型化 `CoreError`/`CoreResult`（48 处，0 生产 `Result<_, String>`）、无坐标抽象值内核（`FacetMask(u64)`、2D `(h, c)` 技能坐标、8 轴 `RuleLens`、`SlotTree`〔含 `chassis.*` / `features.*` / `SlotPartition::Traits` `traits.*` 种族特性槽位与 `⊗` 冲突检测〕、统一 `CreatureBody` 与非交换 `Inherited → Acquired` 时序 `TemplateTransform`〔保留 `Augmented <PriorType>` 亚种、保护 `Living Construct` Warforged、`AbilityRule::Nonability`、`SizeTransform`、`HitDieTransform`、`MovementTransform`〕、参数化怪物进阶底盘代数 `monster_progression`〔`TrueDragonChassis` / 6 类 `MonsterChassisKind`、`MonsterProgressionRef`、`MonsterAdvancement` 体型与生命骰推进算子、确定性展开器与 `RaceBranchAxis::AdvancedVariant`〕、结构化种族谱系〔`species_family`、`branch_axis`、`counts_as`〕、`StatDAG`（含 `ChannelSnapshot` 溯源）、多模态 `WeaponSpec`/`WieldTopology`、`ScalingTrackId`、9 原子 `MechanismIR`、模块化 `encounter_ledger/`（6 个子模块，≤ 766 LOC，8 表 `EncounterLedger`）与 `encounter_ledger_mirrors`、`SubordinateEntity`、`ExtensionPin`）、Rule IR、模块化 `fingerprint/`（`CanonicalHash` + 宏，逐字节等价 `pcgen-rust/rules/v2`）、`build/`、Advancement、Gestalt、图算法、`EntityCategory`/`ChoiceKind`、模块化 `class_play/`（11 个 `PlaySection<T>` 保留非账本构建/法术表/场景几何载荷，累计退役 **65** 项重复遭遇追踪镜像至 `EncounterLedger` 表 2/4/7/8，剩余 **301** 个顶层平铺 JSON 键 + **13** 项已退役嵌套字段；零旧档迁移代码） |
| `pcgen-formula` | 公式解析与求值（0 生产 `unreachable!()` / `Result<_, String>`；含纯 `std` 的 `tests/formula_eval.rs` 集成/边界/随机代数恒等与 fuzz 套件，共 24 项测试） |
| `pcgen-ir` | 源规则编译：RawRecord、PatchOperation、模块化 `rulepack/`（含按谓词家族拆分的 `rulepack/predicate/`）与公式方言转换（0 生产 `.unwrap()`/`.expect()`/`Result<_, String>`） |
| `pcgen-import` | RAW TOML 书籍/透镜/Profile（`data/books/`、`data/lenses/`、`data/profiles/`，**127** 条目录 / **115** 个原创书目目录 / **6** 个战役 Profile，含纯桌面 `pf1_crb` 与 `pf1_advanced`：`pf1_core`/`pf1_unchained` 聚合 `classes=38, feats=169, spells=77, races=25 [7 Core（27 ART）+ 10 Featured + 8 Heritages（48 ART），总计 75 ART], items=64, variants=12`，严格隔离 WotC；全部 **47** 份 `data/books/**/races*.toml` 共 **1,026** 个种族完成 `species_family` 与 `branch_axis` 结构化分类，其中 **224** 项 `MonsterAgeTier` 全部由 `books/expand_monsters.rs` 在编译期从 **28** 组紧凑参数化声明〔**11** 组 `[[true_dragons]]`（132 条）、**16** 组 `[[tiered_species]]`（84 条）、**1** 组 `[[parametric_species]]`（8 条 Hydra）〕确定性展开——`[[races]]` 中平铺 `monster_age_tier` 清零、8 份压缩 TOML 净减 **5,154 LOC（-37.3%）** / **331,992 B（-28.3%）**——并隔离 **7** 项独立进阶怪物 `AdvancedVariant` 与 **46** 项 `PrebakedTemplate`）、**FoundryVTT D35E/PF1 双向 Actor JSON 导入**（`foundry_vtt.rs`：`import_foundry_actor_json -> Result<FoundryImportReport, ImportError>`，fail-closed）、类型化 `ImportError`（0 生产 `Result<_, String>`）、无状态方言提升 `books::lift` 与可选扩展加载器 `extension_loader`（`extensions/<pack_id>/`）、PCGen `.pcc`/`.lst`/`.pcg` 编译，双格式 `.gladpack` 快照缓存（`GLADPK02` / `GLADPK03`，`pcgen-validate --precompile*`） |
| `pcgen-engine-core` | 纯核心求值、跨透镜对比与构建审计引擎（`lens_eval/`、**跨透镜并排对比 `lens_diff`**、**`StatDAG` 加值溯源 `engine/provenance.rs`**〔活跃与抑制非叠加项覆盖 AC/Touch/Flat-Footed/豁免/BAB/先攻/擒抱/CMB/CMD/技能/法术 DC，序列化遵循分域隔离〕、统一 `CreatureBody` 透镜投影〔3.5e 0-CON-HP vs PF1e CHA-to-HP/Fort 与 LA vs CR 投影〕、`advance_draft_creature_body` 与 `CharacterSnapshot::with_monster_advancement` 怪物 HD/体型进阶预览、无自举时序 `audit_build`〔零 `lich` 特判硬编码〕、`PRERACE` `counts_as` / `species_family` / `serves_as` 匹配、`wield_eval`、`subordinate_eval`、`mechanism_eval`、`effects/`、`build/`、`engine/`、`SnapshotDomain`/`DomainValidity`、`progression`、`bab`、`bonuses`、`pools`、`variables`、`bonus_feats`、`native_overrides`、只读 `magic/`、`non_vancian/evaluate.rs` 与 8 域 `play_queries/`；全量类型化 `EngineError`/`EngineResult`，已退役 `From<EngineError> for String` 与 `from_legacy`），供 `pcgen-builder`/`pcgen-save-migrate`/`pcgen-cli`/`pcgen-output`/`pcgen-tex` 独立依赖 |
| `pcgen-engine` | 完整运行时与遭遇动作引擎（15 个领域目录，4 处巨型单文件已拆分为高内聚子模块：`necromancy_parts/` ≤ 839 LOC、`paladin_parts/` ≤ 709 LOC、`class_features_parts/` ≤ 680 LOC、`spirit_shaman_parts/` ≤ 738 LOC；`Engine(CoreEngine)` `Deref` 门面；可挂起 `MechanismVM`、4 钩子检定 / 6 阶段伤害管线、`ArcanistHybrid`、`NotImplemented` 分级收敛〔19 项桌前裁定转为 `EngineError::needs_ruling`，补齐 SRD 9 档武僧徒手伤害表与伙伴专长/感官伏击规则缺口〕、全领域默认 `EncounterLedger` 单一路径——全部 **102 → 0** 个 `*_with_ledger*` 双轨方法直接折叠进主 `Engine` 方法并由源码审计永久锁死、双轨 `foo`/`foo_checked` 兼容壳清零、生产 `Result<_, String>` 清零、直连 `From<CoreError> for EngineError` 并穷尽映射 `DecisionStatus`） |
| `pcgen-engine-cases` | 极端案例（Joker / Shadow Pounce / Warforged Umbral）、78 个 MinMax 构筑结构化断言与 **15 个 PF1/混版黄金构筑**验证（`EngineCasesExt` trait 与独立 `cases_suite`），与核心求值、遭遇动作及 CLI/builder/output/tex 严格解耦 |
| `pcgen-builder` | 100% 纯当前 `SAVE_SCHEMA = 3` 原生存档 envelope 与建卡/升级应用服务（零旧存档迁移垫片，严格隔离于 `pcgen-save-migrate` 之外）：结构化祖先谱系与 `CreatureBody` 预览（`creation/ancestry.rs`：`group_races_by_family`、`group_progression_tiers`、`MonsterProgressionGroup`、`RaceBranchEntry.progression_ref`、`AdvancedVariant` 非可选怪物隔离、`preview_racial_art_stack`、`preview_creature_body`、`CreateRequest`/`LevelUpRequest` 的 `racial_trait_patches` 与 `acquired_templates`）、交互式分数 FCB（`creation/fcb.rs`）、`SlotTree ⊗` 变体冲突预览（`creation/archetypes.rs`）、`ExtensionPin` 诚实抑制隔离与角色仓库（跨进程 `flock` 与 `.history/`；仅依赖 `pcgen-engine-core`） |
| `pcgen-save-migrate` | 外部隔离的旧存档迁移库 + 独立 CLI 二进制 `pcgen-save-migrate`（仅依赖 `pcgen-core` / `pcgen-engine-core` / `pcgen-builder`，严禁核心/引擎/构建/输出/TeX/导入 crate 反向依赖）：集中承载 `SAVE_SCHEMA` `1`/`2`/`3` 无损上升转换（`envelope_upcast.rs`）、全部 **65/65** 项已退役 `ClassPlay` 遭遇镜像向 `EncounterLedger` 无损水合（`class_play_upcast.rs`）与旧版巫妖/祖先模板向 `acquired_templates` 幂等迁移（`ancestry_upcast.rs`），类型化 `MigrateError`/`MigrateResult`（0 生产 `Result<_, String>`） |
| `pcgen-output` | 10 模块透镜感知渲染引擎（`text`/`markdown`/`csv`/`json`/`html`/`statblock`/`foundry_vtt`/`template`/`helpers`/`lib`），仅依赖 `pcgen-engine-core`，全部 7 种格式感知活跃 `RuleLens` 与 `CreatureBody`（`Nonability` 渲染为 `—` 而非 `0`/`-5`、展示参数化 `progression_ref` 摘要与 `AdvancedVariant`、`Augmented` 亚种、激活 ART、`counts_as`、`species_family` 与有序 Inherited/Acquired 模板），支持分域快照渲染、五大非 Vancian 子系统分节、`Statblock` 与 `Foundry VTT`（D35E JSON + PF1 JSON）导出 |
| `pcgen-tex` | 外部只读 LuaLaTeX / PDF 1.7 角色卡叶包（严格仅依赖 `pcgen-core` + `pcgen-engine-core`）：零 TikZ/tcolorbox/eso-pic 自包含 `gladius-sheet.cls` + `gladius-draw.lua`，经 `pcgen-tex::build_sheet_extras` 实时渲染 4+ 页 **Neo-Arcane 暖象牙（`#FAF6EE`，默认）** 与 **Ink-Saver 省墨（`#FFFFFF`）** 矢量角色卡，内置真实 LuaLaTeX **溢出续页附录（`pages/appendix.rs`）**、**CJK/OpenType 字体回退**、**PF1 专用条带**与**第 1 页 `StatDAG` AC/豁免加值溯源**，第 1 页与第 4 页完整呈现 `—`（`Nonability`）、参数化 `progression_ref` / `Advanced` 副标题与徽章、`Augmented` 亚种、激活 ART、`counts_as`、`species_family` 与有序模板，四墙沙箱隔离、`SnapshotDomain` 抑制一致、连续编译 SHA-256 逐字节确定 |
| `pcgen-cli` | `pcgen` 命令行（依赖 `pcgen-engine-core` + `pcgen-tex` + 边界层 `pcgen-save-migrate`，支持 `compare-lenses` 跨透镜对比、`import-foundry` 导入 FoundryVTT D35E/PF1 Actor JSON、`play {status,rest,wield,flex,aura}` 遭遇账本实时操作、`batch-export` 批量多格式导出与 `manifest.json`、`migrate-save`、`list-races`〔按 `species_family`/`branch_axis` 分组，默认仅可选玩家种族，`--include-monsters` 按 `(chassis, species_id)` 聚合参数化档位并标注 `advanced_variant`〕、`--racial-trait`、`--acquired-template <ID>@<LEVEL>`、`--fcb`、`--archetype` / `create --preview` / `level-up --preview`、`--format text\|markdown\|csv\|json\|html\|statblock\|foundry-vtt\|tex\|pdf`、`--theme neo-arcane\|ink-saver`、`--lens` 与 `--extension <dir\|id>`；默认 `data/profiles/wotc_official.toml`，`--demo` 仅显式启用） |
| `pcgen-transpile` | 构建期转译器：将旧版 PCGen 规则包归一化为磁盘中间格式并验证等价性（测试仅依赖 `pcgen-engine-core`） |
| `pcgen-web` | 本地 HTTP API + 零 JS 服务端 HTML 页面（axum；**100%** `form_spec` 收敛、`lens_build_forms_parts/` 拆分为 8 个子模块〔≤ 579 LOC〕、全站生产 `Result<_, String>` 清零、统一 `FormError`/`FormResult` 与全站 `DecisionStatus` UI 徽章、`/` 零 JS `<details>` `StatDAG` 加值溯源条带、`/lens-diff` 零 JS 跨透镜并排对比、FoundryVTT Actor JSON 双向导入〔`POST /api/characters/import-foundry` 与 `/build` 表单〕、`/build` 与 `/editor` 上的零 JS 两级「Species Family → Branch」选择器〔可选开启怪物/预烘焙/进阶变体开关，展示 `True Dragon · Adult` 等参数化底盘标签与 `Advanced` 徽章〕、PF1 ART `SlotTree ⊗` 预览与冲突徽章、有序 Inherited/Acquired 模板控制与实时 `CreatureBody` 卡片、增强版 `/api/options/races`〔含可选 `progression_ref` 元数据〕、`/class-play` 经 `PlayResult::apply_to` 原子提交 `EncounterLedger` 并即时反映至 `/play-cards` 与 `/characters/{id}/export/tex`、`/decisions`〔含 Shaman 每日重绑〕、`/play-cards`〔含 `WieldTopology` 握持切换、Martial Flexibility 专长链选择器与 Skald `AuraConsent` 矩阵〕、`/characters/{id}/export/{tex,pdf}` 4+ 页角色卡导出、`.history/` 撤销/重做、分域告警、ARIA 地标、`@media print`、服务端分页，不直接依赖 `pcgen-ir`） |
| `pcgen-test-support` | 内部 dev-only 测试辅助 crate（`publish = false`）：按 `default`/`import`/`engine-core`/`engine` feature 分层提供 `RawRecord`、`legacy_draft_ext` 与 `OnceLock` 规则包/核心引擎/完整引擎单例 |

## 构建与测试

本项目滚动更新，以 raw 语义为准，Java 仅供参考。不默认运行全量测试或规则门禁；按修改范围选择编译检查、定向场景和 Web 操作验证。核心与构建 crate 仅维护纯当前 `SAVE_SCHEMA = 3`，历史存档迁移外置至独立 `pcgen-save-migrate`（及 `pcgen migrate-save`），架构以 [ARCHITECTURE.md](ARCHITECTURE.md) 为准。

```bash
cargo build -p pcgen-web
# 需要验证升级改动时可单独运行：
cargo test -p pcgen-builder --lib level_up
```

本地 Web GUI（使用仓内自包含的 `data/profiles/wotc_official.toml`，无需任何外部数据即可启动与完整运行）：

```bash
cargo run -p pcgen-web -- --data-root . --cohort-root .
# 浏览器打开 http://127.0.0.1:8787
```

### Web 访问与安全

服务没有登录认证，因此默认只接受回环地址（`localhost` / `127.0.0.1` / `::1`）
作为 `Host`；状态修改请求必须同源（防 CSRF 与 DNS 重绑定）。需要从其他地址
打开时（例如 Windows 浏览器访问 WSL 的 IP、局域网主机名）显式放行：

```bash
PCGEN_WEB_ADDR=0.0.0.0:8787 cargo run -p pcgen-web -- \
  --data-root . --cohort-root . --allow-host 172.20.10.5
# 或：PCGEN_WEB_ALLOWED_HOSTS=172.20.10.5,mypc.lan
# `--allow-host '*'` 放行任意主机名（仅限可信网络）
```

- 绑定到具体的非回环 IP 时，该 IP 自动放行；绑定 `0.0.0.0` 时需显式 `--allow-host`。
- 请求中的 `pcc` / `pcg` 与 `/api/curated` 案例/清单路径均经规范化并严格限制在 `--data-root` 或 `--cohort-root` 之内（拒绝路径穿越与越界符号链接）；所有阻塞型 HTML GET/POST 与 JSON API 处理器均通过 `tokio::task::spawn_blocking` 卸载规则编译与文件 I/O。
- `POST /api/characters/{id}/level-up` 可带可选 `revision`；与存档不符时返回 409。

GUI 主导航为 **Character → Build → Spellcasting → Encounter → Rules → Cases**，全部使用英文零 JS 声明式表单（**100%** `form_spec` 收敛），并提供 ARIA 地标、分域快照告警横幅、`@media print` 打印布局以及 `/`, `/build`, `/class-play` 上的 Undo/Redo/History 历史条。

- `/build` 按等级记录取得顺序；没有历史的角色显示 Missing Evidence，不从最终专长反推资格。
- `/spellcasting` 按施法职业选择法术（支持服务端 `?q=&page=&per_page=` 搜索与分页），分开处理已知法术、当天准备和资源支出。
- `/cases` 统一查看三个极端案例，原始构筑与实验假设分开显示。
- `/classes` 分别显示数据、资格检查和效果执行的覆盖情况（支持服务端 `?q=&page=&per_page=` 搜索与分页）。
- `/editor` 用于创建角色；启用取得历史后，职业与选择改在 Build 编辑。高级施法工具保留在 `/workbench`。

API：

```text
GET  /                      # Character 概况（含零 JS <details> StatDAG 加值溯源、分域快照横幅、历史条与直链导出）
POST /undo                  # 零 JS HTML 撤销（回到上一个 .history/ 版本）
POST /redo                  # 零 JS HTML 重做
POST /history/restore       # 零 JS HTML 恢复指定历史版本
GET/POST /build             # 取得历史、逐级资格、RuleLens/HorizonLens 覆写、两级物种谱系选择器、PF1 ART SlotTree ⊗、有序 Inherited/Acquired 模板与 CreatureBody 卡片、FoundryVTT Actor JSON 导入、扩展包挂载
GET  /lens-diff             # 零 JS 跨透镜并排对比（3.5e / PF1 Core / PF1 Unchained / 扩展透镜差异高亮）
GET/POST /decisions         # 零 JS 决策槽位绑定（BuildPermanent / DailyRest / EncounterTimed）
GET/POST /spellcasting      # 施法轨道、准备、预览与执行（支持 ?q=&page=&per_page=）
GET/POST /class-play        # 遭遇动作表单（PlayResult::apply_to 原子提交 EncounterLedger 并即时反映至 /play-cards 与 /export/tex）
GET/POST /play-cards        # 零 JS 机制卡片、弹性租约与 AuraConsent 面板
GET  /characters/{id}/export/tex  # 4+ 页 LuaLaTeX 人物卡源码（?theme=neo-arcane|ink-saver，含溢出续页附录、CJK 回退、PF1 条带与第 1 页溯源）
GET  /characters/{id}/export/pdf  # 沙箱编译 4+ 页矢量 PDF 人物卡（?theme=neo-arcane|ink-saver）
GET  /classes               # 职业与规则表（支持 ?q=&page=&per_page=）
GET  /cases                 # 原案、主张、证据与实验入口
GET  /api/health
GET  /api/curated           # curated cohort 列表 + repeatable abilities
GET  /api/options/races     # 结构化物种族谱与分支元数据（species_family / branch_axis / progression_ref / counts_as / ART 列表）
POST /api/recalculate       # { "pcc", "pcg", "overrides": { choices, abilities,
                            #   active_states, class_subclasses, deity, domains } }
GET/POST /api/export        # 支持按 id 或 pcc+pcg 导出 .pcg、statblock、foundry-vtt
                            # 及全部 OutputFormat（text/markdown/csv/json/html）
GET  /api/characters        # 原生角色列表
                            # 过滤参数：?pcc=…（规则指纹）、?q=…（名称/id）、?class=…、
                            # ?min_level=…、?max_level=…
                            # 页面上有 “only current campaign” 开关与搜索框
                            # 搜索条件会写入地址栏（可分享/刷新保留）
POST /api/characters          # 从 pcc + pcg 保存为原生角色
POST /api/characters/import-foundry  # 导入 FoundryVTT D35E/PF1 Actor JSON 为 SAVE_SCHEMA=3 存档并返回 warnings
GET  /api/characters/bundle   # 导出全部原生角色为一个 JSON bundle
POST /api/characters/bundle   # 导入 bundle（覆盖同 id）；不兼容 schema 返回 400，
                             # 兼容但版本/指纹不同时返回 { imported, warnings }
DELETE /api/characters/bundle # 批量删除 { ids: [...] }，返回 { deleted, missing }
GET  /api/characters/bundle/groups  # 按规则指纹分组列出已存角色
POST /api/characters/create   # 按 CreateRequest 建卡并保存
GET  /api/characters/{id}     # 读取原生角色 + snapshot + HTML sheet
DELETE /api/characters/{id}   # 删除原生角色
POST /api/characters/{id}/level-up  # 升级角色（LevelUpRequest）；preview:true 时只预演不保存
                                   # 支持 archetype / 替代等级 / 子职业 / 模板覆盖，以及 lanes[] 多职业
POST /api/characters/{id}/undo     # 还原到上一个保存版本（可连续回退），返回 undo_depth / redo_depth
POST /api/characters/{id}/redo     # 重做最近一次撤销，返回相同详情
GET  /api/characters/{id}/history  # { id, undo_depth, redo_depth, versions[] }
                                   # versions[] 每项含相对当前版本的 summary（等级/职业/能力差异）
POST /api/characters/{id}/history/{n}/restore  # 跳转到第 n 个历史版本（1-based，最旧起）
GET  /api/pack-options?pcc=…  # 种族 / 职业 / 技能 / 法术 / 装备候选
```

建卡向导对购点预算与技能点预算做实时校验（超支高亮）。
页面功能：curated PCG 下拉列表、choice 覆盖、ability pool 编辑、
active state 输入，并展示分域 snapshot / choices / pools / diagnostics /
HTML 角色卡与 `Statblock` / `Foundry VTT` 导出。角色卡与工作台均提供打印友好的单页布局（`@media print` 隐藏导航/表单/历史条/分页控件并保留清晰黑白边框）。
原生角色面板支持导入 / 打开 / 删除，以及升级：选择职业、
可填 HP、并用模板搜索选择器追加生物模板，升级后立即回写存档并刷新快照。

完整开发检查（fmt → 64 条架构护栏〔含 19 条 `pcgen-save-migrate` 隔离守卫〕→ 零豁免 clippy → RAW TOML 校验〔127 目录 / 115 书目 / 6 Profile〕→ 15 个 crate 全部 **1,432** 项测试 → 打包 smoke〔支持 `--full-smoke` 异地离线包验证〕→ 性能与体积基线 smoke）：

```bash
bash scripts/check.sh
# 或包含异地四二进制离线发布包完整冒烟与 /api/health 检查：
bash scripts/check.sh --full-smoke
```

需要 `../raw/pcgen-master` 的测试在没有该数据时显示为 *ignored*（不会失败）。
CI 包含 `no-data`（push / PR，含异地 `GLADPK03` 预编译往返与 `bench_baseline.py --smoke`）、`windows-check`（Windows 路径/文件锁/`.gladpack` 兼容校验，覆盖 `pcgen-save-migrate`、`pcgen-transpile` 与 `pcgen-tex --lib`）与 `full-data`（手动触发 / 每周，稀疏检出
`PCGen/pcgen` 到 `../raw/pcgen-master` 并以 `PCGEN_REQUIRE_DATA=1` 运行全部测试）
三个 job。细节见 [`docs/TESTING.md`](docs/TESTING.md)。

## 离线发布包构建与 Beta 自检

```bash
# 默认以 [profile.dist]（ThinLTO + opt-level="z" + codegen-units=1 + panic="abort" + strip="symbols"）
# 打出全离线四二进制发布包（pcgen-web / pcgen / pcgen-save-migrate / pcgen-validate），
# 并通过 pcgen-validate --precompile-dir 预编译可移植 GLADPK03 .gladpack 快照（含 wotc_official + pf1_core）
python3 scripts/package_release.py --profile dist --zip
# 快速 dry-run + 离线语料布局检查，以及异地解压 + PCGEN_PACK_CACHE_DIR=off + /api/health 完整冒烟：
python3 scripts/test_package.py
python3 scripts/test_package.py --full-smoke
# 如需额外附带旧版 PCGen RSRD/SRD 数据包：
python3 scripts/package_release.py --profile dist --packs rsrd35,srd30 --zip
# 仅刷新本地滚动二进制（dist/bin/pcgen-web 35.64 MiB、dist/bin/pcgen-validate 12.63 MiB）：
bash scripts/build-web.sh --dist
```

产物：`dist/pcgen-rust-web/`，内含四套离线二进制（`pcgen-web`、`pcgen`、`pcgen-save-migrate`、`pcgen-validate`）、离线启动与自检脚本 `run-offline.sh`（支持 `--check` 校验）与 `run-web.sh` / `run-web.bat`、Evergreen 离线 Beta 自检清单 `BETA_READINESS_CHECKLIST.md`、`LICENSE` / `NOTICE.md`、自包含 RAW TOML（`data/books/`〔含 `pf1_crb` 与 `pf1_advanced`〕、`data/lenses/`、`data/profiles/` 及同目录预编译 `*.gladpack`、`data/catalog/`、`data/conversions/`）与 `characters/`。Linux 与 Windows 双平台发布构建由 `.github/workflows/release.yml` 自动化产出平台标签 zip 与 `SHA256SUMS`。

## CLI 建卡、跨透镜对比、FoundryVTT 双向导入与遭遇命令

求值与建卡命令（`evaluate` / `evaluate-pcg` / `recalculate` / `export` / `create` / `level-up` / `compare-lenses` / `import-foundry` / `play` / `batch-export`）默认加载仓内自包含的 RAW TOML Profile（`data/profiles/wotc_official.toml`），可通过 `--rule-profile <名称|路径>`（含 `pf1_core`、`pf1_unchained`、`pf35_hybrid`）、`--pcc <路径>`、`--lens <id>` 或 `--extension <dir|id>`（如 `pf1_crpg`、`pf1_eitr`）切换；输出格式支持 `text` / `markdown` / `csv` / `json` / `html` / `statblock`（`sb`）/ `foundry-vtt`（`foundry` / `d35e`）/ `tex` / `pdf`（配合 `--theme neo-arcane|ink-saver`）；2 职业内置示例引擎仅在 `evaluate` / `evaluate-pcg` / `export` 中显式传入 `--demo`（或运行 `demo` 子命令）时使用，绝不静默回退。

```bash
# 跨透镜并排对比（支持 --only-changes、--lens-file 与 text|markdown|json）
cargo run -p pcgen-cli -- compare-lenses hero.json --lenses dnd35,pf1_core,pf1_unchained --only-changes

# 双向导入 FoundryVTT D35E/PF1 Actor JSON 为标准 SAVE_SCHEMA = 3 存档
cargo run -p pcgen-cli -- import-foundry actor.json --out hero.json --profile pf1_core

# 实时遭遇账本与握持拓扑命令（原子持久化至 CharacterRepository）
cargo run -p pcgen-cli -- play status hero.json
cargo run -p pcgen-cli -- play wield hero.json --weapon Longsword --topology two-handed
cargo run -p pcgen-cli -- play flex hero.json --acquire "Power Attack"
cargo run -p pcgen-cli -- play aura hero.json --ally valeros --consent accept
cargo run -p pcgen-cli -- play rest hero.json --kind daily

# 批量目录多格式导出（边界自动迁移旧存档并生成 manifest.json）
cargo run -p pcgen-cli -- batch-export characters/ --out-dir exports/ --formats statblock,foundry-vtt,tex --theme neo-arcane
```

```bash
# 使用默认 RAW TOML profile 3.5e 购点建卡，输出 snapshot（或通过 --pcc / --rule-profile 显式指定规则源）
cargo run -p pcgen-cli -- create \
  --name "Hero" --race Human --class Fighter --level 3 --point-buy 25 \
  --stat STR=15 --stat DEX=14 --stat CON=13 --stat INT=12 --stat WIS=10 --stat CHA=8 \
  --skill Climb=4 --ability FEAT=Power Attack --equipment Longsword \
  --template Celestial --starting-gold

# 按 species_family / branch_axis 分组列出可选种族（默认隔离 MonsterAgeTier / PrebakedTemplate / AdvancedVariant，--include-monsters 按底盘聚合参数化怪物档位并标注 advanced_variant）
cargo run -p pcgen-cli -- list-races --rule-profile wotc_official
cargo run -p pcgen-cli -- list-races --rule-profile wotc_official --include-monsters

# PF1 替代种族特性（ART）SlotTree ⊗ 冲突预览与按等级时序应用后天模板（<ID>@<LEVEL>）
cargo run -p pcgen-cli -- create --rule-profile pf1_core \
  --name "Scholar" --race Human --class Fighter --level 1 \
  --racial-trait focused_study --racial-trait silver_tongued --preview
cargo run -p pcgen-cli -- level-up hero.json --rule-profile wotc_official \
  --class Wizard --acquired-template Lich@11 --preview

# 外部旧存档迁移（支持单文件、bundle 或角色目录；同时提供独立 pcgen-save-migrate 二进制）
cargo run -p pcgen-cli -- migrate-save --in legacy-hero.json --out hero-migrated.json --dry-run
cargo run -p pcgen-save-migrate --bin pcgen-save-migrate -- --in characters/ --in-place --json

# 写入原生存档并升级
cargo run -p pcgen-cli -- create ... --out hero.json
cargo run -p pcgen-cli -- level-up hero.json --pcc <pcc> --class Fighter --hp 6 --out hero2.json

# 查询可用生物模板（--search 按 id/名称过滤；--type-tag 按类型过滤；--format json 输出结构化数据）
cargo run -p pcgen-cli -- list-templates --pcc <pcc> --search celestial
cargo run -p pcgen-cli -- list-templates --pcc <pcc> --type-tag Undead --with-details

# 升级时追加模板（可重复）
cargo run -p pcgen-cli -- level-up hero.json --pcc <pcc> --class Fighter --hp 6 \
  --template Celestial --out hero2.json

# 升级到指定职业等级，并选择 archetype / 替代等级 / 子职业
cargo run -p pcgen-cli -- level-up hero.json --pcc <pcc> --class Cleric --hp 6 \
  --archetype "Cloistered Cleric" --substitution-level "Cleric Substitution ~ level 2" \
  --subclass "Weapon Master" --template Celestial --replace-templates --out hero2.json
```

### 升级预览与多职业

```bash
# 只预演、不写盘：打印升级后的 snapshot
cargo run -p pcgen-cli -- level-up hero.json --pcc <pcc> --class Fighter --hp 6 --preview

# Gestalt / 同一角色等级推进第二个职业 lane（可分别指定 archetype/替代等级/子职业）
cargo run -p pcgen-cli -- level-up hero.json --pcc <pcc> --class Fighter --hp 6 \
  --lane Wizard --lane-hp 3 --lane-subclass Evoker --out hero2.json
```

```text
POST /api/characters/{id}/level-up   # { pcc, request, preview? }
  request.lanes: [{ "class": "...", "hp_gained": 3, "archetype": ..., }]  # 多职业
  preview: true -> 返回 { preview, character, snapshot, delta, html }，不写盘
POST /api/characters/{id}/undo       # 无请求体；还原上一次写入前的版本
```

通过 HTML 变更表单（`/build`、`/class-play`、`/spellcasting`、`/editor`、`/workbench/school`，经 `save_with_history`）、JSON API 或 CLI 写入时，旧版本会统一按序号压入 `<characters-root>/.history/<id>/`；
`undo` 弹出最新一份并还原，`redo` 反向重做；任何新的写入都会清空 redo 栈；删除角色会一并删除其历史；Web HTML 页面同时提供零 JS `POST /undo`、`/redo`、`/history/restore` 与历史面板（`CharacterRepository::replace_current` 仅保留作显式无历史覆盖接口，见 `ARCHITECTURE.md` 的 Persistence 一节）。
写入使用临时文件 + fsync + 原子 rename，并同时使用进程内读写锁与基于 `<characters-root>/.repository.lock` 的跨进程文件锁（`std::fs::File::lock` / `lock_shared`），并发 CLI 与 Web 写入会安全串行化。CLI 等价命令：

```bash
cargo run -p pcgen-cli -- undo hero.json            # 还原
cargo run -p pcgen-cli -- undo hero.json --dry-run  # 只打印还原结果
cargo run -p pcgen-cli -- redo hero.json            # 重做最近一次撤销
cargo run -p pcgen-cli -- history hero.json         # 列出可恢复版本（--format json 结构化）

# 批量导出 / 导入
cargo run -p pcgen-cli -- export-all <characters-root> --out bundle.json
cargo run -p pcgen-cli -- import-bundle bundle.json <characters-root>            # 全部导入
cargo run -p pcgen-cli -- import-bundle bundle.json <dir> --list-groups           # 只看指纹分组
cargo run -p pcgen-cli -- import-bundle bundle.json <dir> --pcc <pcc>             # 只导入匹配指纹的角色
cargo run -p pcgen-cli -- delete <characters-root> --id hero [--id other]
cargo run -p pcgen-cli -- delete <characters-root> --all --dry-run
```

`--template` 可重复；模板按 id 或名称解析（大小写不敏感），未知模板会报错。
`create` 与 `level-up` 都支持 `--template`，`level-up` 追加已应用的模板不会重复；
加 `--replace-templates` 会用本次的模板列表替换旧列表。
`level-up` 还支持 `--archetype` / `--substitution-level` / `--subclass`，为本次升级写入
lane 级选择（替代等级会按目标职业等级校验）。

## PF 1e 作为 3.5e 扩展（变体层，ALPHA）

`extensions/pf35e/` 只补 Pathfinder 的 **archetype / 职业变体**（用 3.5e 语法
重写），以扩展形式挂在 RSRD 之上；基础职业复用 RSRD——PF 在这些职业的
HD / BAB / 豁免上与 3.5e 一致，重写没有意义：

```bash
python3 scripts/package_pf35e_extension.py   # 生成可加载 pcc
PCGEN_BIN=target/debug/pcgen python3 scripts/pf35e_extension_gate.py
# -> pf35e extension gate passed (4 variants layered on the RSRD,
#    64 classes unchanged, variants accepted/rejected by level-up)

# 排查某个变体为什么没生效（目标打不中会显示 UNRESOLVED）：
target/debug/pcgen list-variants --pcc <pcc> --class Fighter
```

验收分四层：**layering**（扩展不改动 RSRD 的职业数、叠加后无 pending tag）、
**parsing**（每个变体都进入 `CompiledRulePack.variants`）、**behaviour**
（`level-up --archetype` 接受合法变体、拒绝未知或跨职业的变体）、
**semantics**（每个 `REPLACES` 目标都真的命中职业特性行——解析成功不等于生效）。
`REPLACES` 的寻址方式、CLI 排查工具与有损项见
[`docs/PF35E_EXTENSION.md`](docs/PF35E_EXTENSION.md)。
无 RSRD 数据时 gate 显式 SKIP（退出码 2）。

## 当前状态

> 下列清单是历史累积记录。其中提到的 coverage gate、broad oracle、archive
> differential、Java XML 差分等门禁脚本已在提交 `f5682c1` 中删除，目前不再执行；
> 现行测试分层见 [`docs/TESTING.md`](docs/TESTING.md)。

当前实现是架构骨架加核心切片，已经包含：

- 精确有理数与稳定 ID；
- 统一 Effect / Modifier / Predicate IR；
- AdvancementFrame / Gestalt / prestige / archetype / faith / 增量重算；
- 导入层、引擎、输出层、CLI；
- 真实 `.pcc/.lst` source graph 与 lossless Raw AST；
- typed Race/Class/Skill/Spell/Equipment definitions；
- `ClassProgression` 由 import 层生成；
- `import-report` typed counts；
- `.pcg` Draft 读取、`parse-pcg` / `recalculate` / `export` CLI；
- `CharacterSnapshot` 覆盖 HP / BAB / 豁免 / AC / 技能 / 法术 DC /
  caster level / prepared spells / 灵能点字段；
- 9 个 Java XML 差分全部通过；
- archive v1 vs 新 engine snapshot differential；
- 精确 RSRD 灵能点表；
- text / Markdown / CSV / JSON / HTML 输出；
- coverage non-regression gate；
- broad Java differential oracle；
- variant / faith / prestige 诊断；
- 最小 FreeMarker 风格模板；
- EffectApplicator：公式、变量、Grant/AUTO、Choose；
- coverage gate 扩展到 formula/grant/choose/variable；
- external modifiers 接入核心 snapshot；
- 变量依赖图与循环诊断；
- Grant 占位符与内嵌 PRE；
- Deity/Domain typed definitions；
- 执行覆盖率 gate；
- 原生 archetype grants、Faith domain spells/weapon/alignment 校验；
- FreeMarker `#assign` / `#include` / `?size` / `?join` / `?replace` / `?string`；
- broad oracle 区分 data-missing 与真实差异；
- substitution level lowerer；
- FreeMarker `#macro` / `#import as ns`；
- coverage gate 字段级执行覆盖；
- PTS custom class BASEAB/SAVE 公式求值；
- substitution BONUS / ADD:SPELLCASTER variant effect；
- broad oracle per-case PCC 映射；
- coverage gate 字段值级差分；
- class 公式 `var("...")` / `BL=Class`；
- substitution BONUS 真正 lower 为 Effect 并执行；
- FreeMarker macro 默认参数；
- coverage gate 运行 curated Java differential；
- variant Grant / Choose 执行；
- FreeMarker namespace macro；
- Bard 字段值精确门禁；
- macro in #list 精确展开；
- 官方风格 fixture exact golden；
- 真实官方 output sheet smoke（无 FTL 泄漏）；
- Uncanny Dodge flat-footed AC；
- class/class-level 实体激活、无 BASEAB 职业默认 BAB=0、`HP.CURRENTMAX` /
  `TL` modifier 归一化（P4-ENG-1）；
- typed AC 组件与 same-type non-stacking / dodge stacking、默认豁免零值、
  flat-footed 负 DEX、per-level HP minimum、Halfling 种族 trait / ability `.MOD`
  合并、Half-Dragon template stat/AC/HP 接入（P4-BONUS/EQP + P4-RACE/TPL）；
- 装备 `BASEITEM` / `CONTAINS` / `SLOTS` / `CHARGES` typed 导入；
- `EquipSlot` / 冲突诊断 / slot order 排序进入 engine；archive
  `equipment_slot_sort` 意图已有对应测试；
- 统一 `TypedBonus` pipeline：literal 与公式型 `BONUS` 均支持 bonus
  type / stack key，AC / saves / attack / skill 接入；`CharacterSnapshot`
  新增 `attack_bonuses`；
- 法术/领域 `DOMAINS` / `SPELLLEVEL` / `PROHIBITSPELL` / `ADDSPELLLEVEL` /
  `KNOWNSPELLSFROMSPECIALTY` / `SPELLBOOK` 与 `PRESPELL` / `PRESPELLSCHOOL`
  接入（P4-SPELL-1 S1）；`spell_effects` 指标/golden 与 snapshot 汇总完成；
- 未训练技能基础展开、`MOVECLONE` 消费、CompanionMod `FOLLOWER:` 行保全；
- P4-CLASS-2 / P4-STAT-2 / P4-FAITH-2 运行时闭环：`SKILLMULT` /
  `LEVELSPERFEAT` / `HITDIE` / `ADDLEVEL` / `EXCLASS` / `EXCHANGELEVEL`、
  `DEFINESTAT` / `STATMOD` / `SIZENUM`、`VALIDFORDEITY` /
  `VALIDFORFOLLOWER` 均已进入 snapshot / 诊断；
- P4-COMP-1 companion runtime：`PRERACE` 条件匹配 + HD / SR / ABILITY /
  creature traits / `BONUS:AC` / `BONUS:STAT`；
- P4-PSI-1/P4-PSI-2 灵能闭环：`power_points` / `manifester_levels` /
  `powers_known` / 灵能 DC / `spell_power_types` 输出，Psion /
  Psychic Warrior / Wilder golden，PRC `ADD:SPELLCASTER|Psionic` stacking；
- P4-EQP-2：`ALTCRITMULT` / `ALTCRITRANGE` / `ALTDAMAGE` / `ALTEQMOD` /
  `ALTTYPE` / `ARMORTYPE` / `BASEQTY` / `CHANGEPROF` / `WEAPONBONUS`
  typed 化，alternate weapon profile 与 `PREWEAPONPROF` 接入 engine；
- P4-SPELL-2：`ADDDOMAINS` / `PROHIBITCOST` / `DONOTADD` / Spell
  `VARIANTS` 消费，条件领域进入 `domain_spells`，`prohibited_costs`
  进入 snapshot；
- P4-ABILITY-1：`AbilityDefinition` / `AbilityCategoryDefinition`、
  `ABILITYLIST` / `POOL` / `STACK` / `MULT` / `CHOICE` typed 化；
  `draft.choices` 优先解析 `CHOOSE`，`unresolved_choices` 输出 diagnostics；
  `ability_lists` / `ability_pools` / `ability_pool_usage` /
  `repeatable_abilities` 进入 snapshot；
- P4-BONUS/EQP 残留：`PREEQUIP*` primary/secondary/both、EquipMod `DR`/`SR`
  trait、`PRECHECKBASE` base-save 谓词；
- P4-TEMP-1 active-state：`TEMPBONUS` / `TEMPVALUE` typed 化，
  `CharacterDraft.active_states` 显式激活临时加值，`CharacterSnapshot`
  输出 `active_states`；
- Race/Template `CreatureTraits` 进入 `CharacterSnapshot`：
  `vision` / `damage_reduction` / `spell_resistance` / `natural_attacks` /
  `reach_feet` / `reach_mult` / `unarmed_damage` / `unarmed_mult`；
  active ClassLevel / Ability / Feat / Equipment 也会汇入 snapshot；
  `creature_trait_records` 作为 metadata catalog；`MOVECLONE`、EquipMod
  `DR`/`SR` 与 CompanionMod 条件行选择均已消费；
- 残余 `BONUS` unsupported 清零；broad oracle 全部字段 23/23（100%），
  known-diverging 0；
- KIT / STARTPACK 声明式 typed 导入（P4-KIT-1，见
  [`docs/archive/P4_KIT0_DESIGN.md`](docs/archive/P4_KIT0_DESIGN.md)）；DS-3E / DS-35E /
  DS-PSI 的 legacy 与 unsupported pending 均为 0，completion 100.0%；
  KIT runtime / Pathfinder 决策见 [`docs/archive/P4_DECISIONS.md`](docs/archive/P4_DECISIONS.md)；
- P5-1：`.pcg` `APPLIEDTO` / `SUBCLASS` 进入 `draft.choices` / `class_subclasses`，
  engine 按 source entity 解析 `CHOOSE`，支持 `CLASS|ALL` / `CLASS|PC`，
  curated PCG 已无 unresolved choices；
- P5-2：`CLASSABILITIESLEVEL` 内嵌 `ADD:...CHOICE`、`SPECIALTIES`、
  `.pcg DEITY` / `DOMAIN` 进入 draft / divine tracks；能力池超支写入 diagnostics；
- P5-4：choice 绑定到 source entity，`%CHOICE%` / `%LIST%` 精确替换；
  `ability_pool_usage.selection_counts` 计数重复选择并诊断非法 MULT；
- P5-5：`CHOSENTEMPLATE` 嵌套选择、`DEITYDOMAINS` catalog 与选定 domain
  分离、信仰 domain 校验、cleric/specialist/template case 选择基线；
- P5-6：broad `choice_state` 覆盖 choice_bindings / ability_pool_usage /
  domain_spells / deity_domains；
- P5-7：prepared/domain spell 的 AC/save/stat/skill `BONUS` 进入
  `applied_spell_effects`；
- 227 个测试（最新数字与门禁状态见 [`ROADMAP.md`](ROADMAP.md)）。

真实 PCGen 数据解析与完整角色计算正在按 [`MIGRATION.md`](MIGRATION.md) 从
archive 迁移。

### Static local workbench

Build and clean intermediate compiler files with `scripts/build-web.sh`, then run:

```sh
./dist/bin/pcgen-web --data-root . --cohort-root . --characters-root characters
```

Open `/classes` for paginated class-level reference tables, `/editor` for the static
character studio, `/class-play` for committed casting, class resources, tapestry, Air, non-Vancian and spell-control actions, and
`/` for character overview, domain-granular validity banners, direct exports (`statblock`, `foundry-vtt`, etc.) and casting previews. These pages use ordinary HTML
forms (100% declarative `form_spec`) and do not request browser scripts. Mutating HTML forms persist via `save_with_history` (`CharacterRepository::save`) into `.history/<id>/`, sharing the Undo/Redo/History stack via zero-JS `POST /undo`, `/redo`, `/history/restore` as well as the JSON API and CLI. Feat, skill, spell, equipment and class-choice inputs use ordinary form rows.
Noncleric Air-domain effective levels require an explicit table ruling; the
resource pool itself is implemented. See `ARCHITECTURE.md` for model boundaries.

Scene actors now use named recipients, positions, footprint, touch reach and environmental paths. Tapestry legality and spell-trigger CL/DC/charge calculations run on the server through static forms; no blanket target-legality checkbox is used.

Multi-power staffs share one charge pool. Static item forms support SRD presets, custom powers and combined Incantatrix metamagic. Ordinary casts and item activations record CL/DC for atomic save/SR, energy defenses, evasion and encounter HP resolution. Acid Arrow now advances through bounded damage rounds; seized concentration responds to damage; see `ARCHITECTURE.md` for current effect boundaries.


The shared class library now includes all eleven SRD core base classes, Beguiler and Dread Necromancer, alongside the existing Warmage and prestige classes. Beguiler has 111 printed list entries; Dread Necromancer has 84 distinct entries and no cantrips. The editor reads this registry directly. RAW sources, tested mechanics and remaining encounter-action boundaries are documented in `ARCHITECTURE.md`.

PHB II expansion adds Dragon Shaman, Duskblade and Knight (21 registered classes).
The encounter desk has static, atomic forms for negative-energy touch/burst,
fear aura, Surprise Casting, class healing and Rage; Duskblade Quick Cast shares
normal casting and resource payment. Early-entry reports distinguish strict RAW
qualification from an explicit virtual-slot ruling. See `ARCHITECTURE.md` for
which rules execute and which still need state transitions.

当前单职业动作增量：Dread Necromancer 的 Scabrous/Enervating Touch、疾病与负向等级生命周期、亡灵创建/控制和巫妖转化；Dragon Shaman 吐息；Duskblade 引导；Knight 三类挑战。页面使用英文静态普通表单。具体支持边界见 [ARCHITECTURE.md](ARCHITECTURE.md#persistent-afflictions-and-tactical-actions)。

The [class transcription audit](docs/CORE_CLASS_AUDIT.md) records 131 Core I summaries across 11 classes, Core II Dragon Shaman and Knight additions, source corrections, and implementation boundaries. The source does not specify a duration for Daunting Challenge; execution requires the campaign's duration and adjudication reason.
