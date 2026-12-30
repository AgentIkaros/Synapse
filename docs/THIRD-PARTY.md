# 第三方材料与分发说明

## 来源及归属

Synapse v0.4.5 基于同版工程模板整理。模板与架构图设计署名为 [AgentIkaros](https://github.com/AgentIkaros)，范围见发行包的 `engineering-kit/0.4.5/kit/architecture/CREDITS.md`。该署名不代表全部组件的权属或授权，也不替使用者的项目署名。图谱示例使用通用样式，示例中的合成数据不能作为事实依据。

AgentIkaros 仅对有权许可的自有部分采用 [Synapse Restricted Source License 1.0](../LICENSE)（`LicenseRef-Synapse-Restricted-1.0`），[中文对照](LICENSE.zh-CN.md)供阅读，以完整英文条文为准。使用前请特别核对第 1、10 和 11 条。许可保留 Apache License 2.0 中未受影响的通用条文，不提供标准 Apache License 2.0 备选授权。

第 10 条禁止指定集团、其关联企业及代表它们或为其利益行事者使用本项目、参考本项目或从中获益。任何人均不得借禁用技术处理、控制或监看本项目，或向禁用方或禁用技术开放材料、访问权限或操作。通过第三方接入、只读一次或启用禁用回退路径也受限制。在无关项目中使用这些产品本身不影响资格。合格用户可以按照许可独立使用、修改、商用、收费分发和提供支持。违禁后的终止与恢复适用第 11 条，切换工具不自动恢复许可。

再分发时按第 4 条和第 10.8 条附上完整英文许可，提醒接收者查阅第 10 条，向下游传递限制及适用声明。第三方材料沿用各自条款，不能凭单项许可使用整个项目。请保留本页、对应的版权与署名、许可、免责条款和来源说明。第三方名称与商标归各自权利人，列名仅说明来源或适配关系。

**Redistribution.** AgentIkaros applies the [Synapse Restricted Source License 1.0](../LICENSE) only to the parts of v0.4.5 that AgentIkaros owns and may license. Section 10 bars use by or for the excluded group and the use of excluded technology for this project, even for read-only access through a third party. Use on unrelated projects alone does not disqualify a user. See Section 11 for termination and restoration. Follow Sections 4 and 10.8. Include the complete English license, draw attention to Section 10 and pass the restrictions on to recipients. Keep this notice and all applicable third-party licenses, attributions, copyright notices and disclaimers. Third-party rights remain independent.

## 阅读与随骨架携带

以下组件与资料路径均相对于**完整发行包中含 `README.md` 和 `tools/` 的目录**。生成工程的 `licenses/synapse/` 下保留 `LICENSE`、`docs/LICENSE.zh-CN.md` 和 `docs/THIRD-PARTY.md`。复制这三份文件不表示接受许可，也不改变第三方权利。

工程骨架不会自动附带全部模块和参考资料。查找下列文件时请回到完整发行包。安装或另行分发组件时应保留相应的 `vendor/` 目录及许可，不能用本页替代随组件提供的声明。

## 可选界面模块

- [Bootstrap 5.3.3](https://github.com/twbs/bootstrap/releases/tag/v5.3.3) 由 The Bootstrap Authors 维护。发行包附 `modules/uiux/vendor/bootstrap.min.css` 和 `modules/uiux/vendor/LICENSE`。[固定版上游许可](https://github.com/twbs/bootstrap/blob/v5.3.3/LICENSE) 为 MIT。按原版核对记录，样式与该标签的 `dist/css/bootstrap.min.css` 及同版 npm 包相比，仅移除了文件末尾的调试映射指令。保留原文件头及 23 处内嵌 SVG 数据网址。未另附字体、图标库、Bootstrap JavaScript、Popper 或源码映射，无需 CDN。演示、规则、控制脚本和检查器由本项目适配。
- [Reboot 源文件](https://github.com/twbs/bootstrap/blob/v5.3.3/scss/_reboot.scss) 注明手动派生自 Normalize.css，未指明分叉提交。所附 [Normalize.css 8.0.1 许可](https://github.com/necolas/normalize.css/blob/8.0.1/LICENSE.md) 作为归属参照，保留 Nicolas Gallagher 与 Jonathan Neal 的署名。没有证据确认 8.0.1 为实际分叉版本。
- 按原版核对记录，Bootstrap 的 [RFS 源文件](https://github.com/twbs/bootstrap/blob/v5.3.3/scss/vendor/_rfs.scss) 与 [RFS v10.0.0](https://github.com/twbs/rfs/tree/v10.0.0) 的 `scss.scss` 字节一致。RFS 署名 Martijn Cuppens。两项许可均已收录于 `modules/uiux/vendor/LICENSE`，未另附两套库。

## 可选知识图谱

[Cytoscape.js 3.33.1](https://github.com/cytoscape/cytoscape.js/tree/v3.33.1) 位于 `modules/kbviz/root/knowledge/tools/vendor/`。分发时请一并保留以下文件。

- `cytoscape.min.js` 和 `CYTOSCAPE-LICENSE.txt`。原版核对记录显示，两件与 npm 3.33.1 对应文件字节一致，许可另与[上游 MIT 原文](https://github.com/cytoscape/cytoscape.js/blob/v3.33.1/LICENSE)核对。脚本许可注释保留 The Cytoscape Consortium、Ralf S. Engelschall、Gaetan Renaudeau 与 Koen Bok 的署名。
- `manifest.json` 和 `BUNDLE-NOTICES.txt`。组合声明依上游源码导入和[构建锁文件](https://github.com/cytoscape/cytoscape.js/blob/v3.33.1/package-lock.json)列出 lodash 4.17.21、heap 0.2.7、gl-matrix 3.4.3 的许可。相应 npm 压缩包的完整性信息与锁文件一致。未另附这三个安装包，也未从源码重建上游压缩脚本，无法据此确认每个组件实际编入的范围。

### 单页图谱的许可证

导出的 `index.html` 内嵌脚本、原许可注释和组合声明。单独分享该页也要保留其中的版权、许可与免责条款。压缩、拆分或迁移后请重新核对。网页可能含使用者自己的知识条目，分享前须另行审查内容。

## 参考与适配

- 图件生成说明见 `engineering-kit/0.4.5/kit/architecture/GRAPHICS-SOURCES.md`，方法出处见 `engineering-kit/0.4.5/kit/architecture/sources/README.md`。图件使用本项目数据和渲染程序，未附操作系统字体。能够复现图形并不授予版权。
- 双语工具的引用与第三方说明见 `supplements/bilingual/REFERENCES.md`、`supplements/bilingual/THIRD_PARTY.md`。
- 研究迭代与构思竞赛见 `engineering-kit/0.4.5/kit/research/README.md`、`modules/autoloop/root/ops/autoloop/FIXED_ROUND.md` 和 `docs/co-scientist-对照.md`。记忆评测见 `engineering-kit/0.4.5/kit/memory/README.md`。

以上题录供追溯方法和背景，未逐项重新核验上游授权。摘要和待核题录不能证明已核对全文或复现实验。未随附论文全文、外部评测数据、参考项目仓库或模型。列出来源不会授予原文、素材或标识的再分发权。

## 外置工具与服务

浏览器、Node.js、Playwright、TeX、LaTeX、字体、图像处理环境、宿主适配、模型、账户、外部检索与其他服务均按需另备并核对许可。可选依赖不会自动安装。适配说明不代表厂商认可，也不附带服务访问权。看板演示可在本地查看，读取实时状态另需获授权的宿主接口。

涉及真实研究、外部服务、个人数据或项目贡献时，发布者须另核数据来源、隐私、作者授权、第三方权利及整体条款。未获授权不得发布。
