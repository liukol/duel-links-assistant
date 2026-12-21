# DLPRO 0.6 · 国际服单人练牌室

本目录是独立的本地组卡与练习工具，与上层的决斗链接助手分开运行。支持指定起手、测试连招、模拟手坑和一人操作双方。无需连接游戏客户端或对战服务器。

**直接打开**　下载此分支并解压，用新版 Edge 或 Chrome 打开 [DLPRO.html](./DLPRO.html)。也可点开该文件后选择 GitHub 的 Download raw file，把文件保存到本机再打开。若要保存卡组和路线，请固定使用同一路径和浏览器。

1. 在「组卡」里选择或导入卡组，再点「指定手牌」或「随机练牌」。默认青眼预览为 26 张主卡、9 张额外，含三张青眼白龙。新技能与未上线卡片只供预演。
2. 练习抗坑时，选择「抗坑」并指定效果遮蒙者。起手固定青之眼贤士，通常召唤后点「是」。出现「对方响应」时，先点遮蒙者、再点「发动效果」，点场上贤士并确认。撤回到原时点选择「不连锁」即可比较。
3. 点「保存」可以记下当前路线。点「记录」可以跳回任一步继续练习。桌面快捷键为 Ctrl+Z 撤回、Ctrl+Y 重做。详细规则与限制见[操作说明](./src/使用说明.txt)。

规则引擎和卡文可以离线使用。卡图按需从百鸽 CDN 读取，会向服务方发送可见卡片的卡号，右上角可切换离线。此分支不含卡图包、私人截图、存档或已编译的 Windows 程序。

以下构建命令都在 `src` 目录执行。当前可读的卡片数据和 Lua 源码分别保存在 `pool.json` 和 `scripts.json`，无需重新抓取第三方资料。没有内置任何用户存档、外部图包或在线对战服务。

## 选择与确认

- 点额外牌堆选「特殊召唤」，只列当前能出的怪兽。选「列表」可查看整叠卡。选发动效果时同名卡按卡位区分。
- 点下方候选或场上亮起的卡，再点确认。界面显示来源、表示形式和可公开的卡文。滑动、滚轮或箭头可翻看。点「看场地」会保留勾选。右键或 Esc 清空未提交的选择。
- 同调、融合和连接素材按引擎给出的候选逐步确认。下一步只显示仍然合法的选项。个别效果会一次要求多张对象，数量达到要求才可提交。手动选格时点亮起的空格，表示形式则先点攻守再确认。
- 单张可选诱发用「否／是」。连锁时点选响应卡才能点「发动效果」，可选时点允许放弃。抗坑模式可以代对方选择手坑。战斗阶段仍可拖向目标或点攻击再选目标。
- 实操参照[国际服破械体验卡组第一视角](https://www.dailymotion.com/video/x91lp62)。02:05–02:09 可见诱发与连锁的区别，02:24–02:28 选择表示形式，02:40 选择场上对象，02:54–03:00 从额外选怪兽并逐个确认连接素材，04:02–04:09 响应对手并选择两个对象。视频为移动端 Speed 实操，不能据此确认最新桌面版的所有操作或个别卡片的特殊提示。

## 构建

已验证的工具为 Node.js 24、npm、Windows x64、Zig 0.14.1 和 Microsoft Edge。先进入包含 `package.json` 的目录。

```powershell
npm ci --no-audit --no-fund
node build.cjs --pack
node test-all.cjs
```

这样会在上一级目录写入 `DLPRO.html`。平常修改界面只需运行 `node build.cjs`。修改卡片数据、Lua 后需加 `--pack`。测试需要本机安装 Edge，缺少 Edge 时可用 `node test-all.cjs --core` 单独跑引擎测试。`node online.cjs` 和 `node board-views.cjs` 可选，分别检查组卡和练习场的百鸽在线图片。

要重编译 C++ 模块，在 Windows x64 环境把 Zig 0.14.1 加到 PATH 或解压为 `src/zig-x86_64-windows-0.14.1`。然后依次执行以下命令。首次构建 C++ 标准库耗时较长。

```powershell
node webview-sdk.cjs
node compile-ygopro.cjs
node build.cjs --pack
node compile-desktop.cjs
node make-release.cjs
```

`webview-sdk.cjs` 从 NuGet 取固定版本的 WebView2 SDK，校验 SHA-256 后仅提取编译所需的头文件、加载器和许可。已有对应的 nupkg 时，可把路径作为参数传入。网页构建不需要这个步骤。

`desktop` 中是本地应用。把 exe、html、WebView2Loader.dll 保持在同一目录。桌面自检可执行 `Start-Process -FilePath (Resolve-Path desktop/DLPRO.exe) -ArgumentList '--self-test' -WindowStyle Hidden -Wait -PassThru`，退出码 0 表示成功。测试使用隔离的 TestProfile。要验证在线手牌与场上卡图，请在没有本地卡图的解压副本使用 `--check-online`。`make-release.cjs` 只打包明确列出的内容，并对图片来源和压缩文件回读做校验。

## 代码结构

- [Fluorohydride/ygopro](https://github.com/Fluorohydride/ygopro/tree/095d928e80f571ee40cc8867814062c662c2ac6c) 的 `gframe` 已在此包中修改。`DLPRO.patch` 在该提交的根目录用 `git apply` 应用。**包中 ygopro 已经应用过，无需再打补丁**。`make-patch.cjs` 仅供有上游 Git 历史的开发者重新生成补丁。保留 gframe 与 ocgcore 源码，省略原版图像、音频、原始客户端 Lua 等本工具不用的资源。
- `DLPRO_PORTABLE` 分支编译 data_manager、deck_manager、deck_con、dlpro 为 WASI 模块。`gframe.mjs` 使用导出的 C 接口处理收录、增删、移动、排序、限卡与 YDK。上游 gframe.cpp 的 `DLPRO_DESKTOP` 分支启动 WebView2，读取本地数字卡图和 deck 目录。加载器与头文件来自 [Microsoft.Web.WebView2 1.0.4402.50](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4402.50)。
- `engine.mjs` 采用 [ocgcore-wasm 0.1.7](https://github.com/n1xx1/ocgcore-wasm/tree/70003ac4ffc55c32f4061d405a926a693ee2cc6a) 的同步构建。`engine-src` 含绑定、[EDOPro Core](https://github.com/edo9300/ygopro-core/tree/1e3bcfd95560eea7bddd00ef79a13b247d9a6585) 和 [Lua](https://github.com/lua/lua/tree/6e22fedb74cf0c9b6656e9fce8b7331db847c605) 源码。日常编译使用锁文件指定的发行包。要单独重编核心，按上游 engine-src 的构建脚本准备 Emscripten、pnpm 与 LLVM 工具。不附带上游的 llvm-strip 和 llvm-objcopy 可执行文件。
- `skills.mjs` 与 `skill-additions.mjs` 为受限模板，构建本局技能的 Lua 脚本。添加技能时同步更新技能定义、可用条件、次数、提示、校验和测试。不会执行导入数据内的自定义代码。自定义动作使用白名单。
- `decisions.mjs` 保留引擎给出的候选、应答编号、固定素材和可撤销选项。`decisions.css` 负责桌面和触屏选择栏。`app.mjs` 负责编辑器、对战选择、回放、导入和本地保存。撤回和跳转以牌序、随机种子和已执行的应答重建。`odds.mjs` 计算抽牌组合。`pictures.mjs` 负责查卡和本地预览，`image-packs.mjs` 读取用户图库。`assets/previews.json` 在公开分支中为空，仓库不收录卡图。
- `templates.json` 对应默认三副牌。`table.css` 和 `controls.css` 定义练习区。`app.mjs` 根据引擎返回的控制者、位置、序号和卡号绑定每张实体牌的动作。连锁 AUTO 以引擎的 `spe_count` 和现有连锁为依据，手坑练习仍保留手动交坑的选择。录像仅来自保存或导入的实际操作记录。
- `table-test.cjs`、`touch-test.cjs`、`gestures-test.cjs` 覆盖点选、拖放、连锁、格子、表示形式和回退。`battle-test.cjs` 用技能与仪式实测战斗伤害。`combo-test.cjs` 在浏览器中手动操作墓地、额外、同调、融合和抗坑分支。测试从组卡页新开局执行，客户端无预录点击序列。
- `decisions-test.cjs` 在 10 种尺寸下检查连锁、对象选择与候选。`link-test.cjs` 实测两种连接素材顺序、撤回和重新选取。`targets-test.cjs` 用狡猾的落穴检查双目标与里侧信息。操作还参考了[国际服说明](https://www.konami.com/yugioh/duel_links/en/guide/)、[放置选项](https://duellinks.gamea.co/c/r5qnn0cz)和[连锁设置](https://duellinks.gamea.co/c/yuu45q1k)。

## 数据快照

以下原料只用于重新整理数据。常规构建直接使用随附的快照。不同日期的站点响应会有差异。在副本中更新数据，并核对禁限日期、社区卡号和效果伤害。不要连续对一份成品重复运行适配脚本。

1. [百鸽 API](https://ygocdb.com/api) 的 `/api/v0/cards.zip` 解包得到 `cards.json`。按卡片密码关联，CID 用于查阅卡文。在线卡图只按需显示，支持切换为离线。
2. [Project Ignis BabelCDB](https://github.com/ProjectIgnis/BabelCDB) 的 `cards.cdb`、`cards-unofficial.cdb` 分别保存为 `en.cdb` 和 `unofficial.cdb`。[Project Ignis CardScripts](https://github.com/ProjectIgnis/CardScripts) 的 master 源码 ZIP 保存为 `lua.zip`，顶层目录为 `CardScripts-master`。
3. [Duel Links Meta](https://www.duellinksmeta.com/forbidden-limited-list) 用于发行、限制和伤害文本的交叉比对。卡片列表取 `https://www.duellinksmeta.com/api/v1/cards?limit=3000&page=1&fields=name,description,konamiID,gameId,release,rush,banStatus,monsterType,type,atk,def,level,race,attribute,rarity` 的 1–7 页保存为 full1.json 至 full7.json。导入时排除 Rush。周年信息按社区预览处理，实装前需核对。
4. 在原料完整时依次运行 `node data.cjs`、`node damage-scan.cjs`、`node adapt-dl.cjs`、`node build.cjs --pack`。`dl-unique.tsv` 为专属卡中文说明，`notes.json` 为青眼构筑的实战简写。当前适配包含 390 份效果伤害脚本调整，保留 LP 支付和战斗伤害。并未逐卡验证所有组合。

## 权属与限制

YGOPro 改动随原项目 GPL v2 条款，见 `ygopro/LICENSE`。练习界面和本工具新增的训练逻辑按 AGPL v3 提供，见 `libs/COPYING`。EDOPro 与 Project Ignis 脚本按各自上游条款。Wasm 绑定、Lua、fflate、esbuild 和 WebView2 的许可分别随源码或便携版收录。公开 API 提供查询能力，图片、数据与商标的权利归原权利人。发布给他人前需要自行核对图片和数据授权。
