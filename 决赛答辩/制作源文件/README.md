# 制作、核查与重新打包

## 只看成品

正式放映、离线交班、计时排练和逐项查证不需要安装开发工具。答辩用的 HTML 分别在「决赛答辩」根目录、「答辩手册」和「实验核查」。本目录的两个 HTML 为制作模板。

以下命令从「决赛答辩」目录运行。便携核查只读文件，使用 Python 3.10 以上标准库。

```bash
python3 -B 制作源文件/portable_audit.py
python3 -B 制作源文件/recheck.py
```

第一条检查整包内的清单摘要、幻灯片媒体、可见页和点击数，并用随包明细重算读数。第二条单独从留证复测重做跨表关联。完整仓库可给第一条加 `--originals` 核对 A–J 的 56 份原件。整包仅带其中 24 份及 K 的独立留证，未打包整个 AgentRange、历史靶场或历史全部日志。请保留一份原始解压目录用于比对。

## 演示与留证

详见 [启动与操作](../演示系统/启动与操作.md)。默认入口双击即用。可选复测使用 Linux 或 WSL2、Python 3.12 与 FastAPI，调用原有的认证、守卫、测量和网关代码。原仓库从上层加载源码，整包从 `演示系统/runtime` 加载。系统 Python 的 FastAPI 0.119.0 和项目隔离环境的 0.133.1 都完成过交班验证。

- `trial.py` 的默认方法只做合成任务回环。传入 `--benchmark` 才做重复计时。`matrix.py`、`boundary_timing.py` 对应 I、J。
- `retain.py` 与留证方案在 `d222d1e` 固定，成功生成独立 K 批。恢复历史版本依赖字节摘要，请勿直接覆盖这些文件。
- 今后需要留存异常单元的最小记录时，用 `python3 -B 演示系统/retain_next.py --save-dir /tmp/zhijie-next-01`。输出目录必须不存在。这个入口只扩展临时目录清理前的异常处理。对已写出日志保存识别号、动作、规则编号和原行摘要，截断行只保留行号及摘要。成功另附采集脚本版本，失败时总清单标为不完整。强制终止、磁盘故障或还没产生记录时，无法保证留证。
- `python3 -B 制作源文件/check_integrity.py` 在临时副本里测试 7 种缺失或不一致，并用假日志模拟两个失败单元。测试不启动对外服务。需要能导入演示程序和 FastAPI。

## 内容修改

| 入口 | 内容 |
|---|---|
| `content.py` | 33 页观点、讲述、衔接、脚注、点击秒数和证据。主讲点击用相对本页的秒数 |
| `design.py` | 页面尺寸、字体色板、手绘矢量图标、时长、原生 XML 动画。按 `SECS` 控制全套目标 870 秒 |
| `slides.py` | 每页一个绘图函数，`step` 把同一步的原生对象编成单独入场组 |
| `build.py` | 同时输出正式稿、图册和页面索引。讲稿、排练读取同一份页面索引 |
| `handbook.py` | 生成逐页讲稿、评委问答、配套补充说明 Word 和 Markdown 分镜 |
| `evidence.py` | 只读重扫原靶场并读取固定历史记录，生成汇总、明细与工作台数据。必须位于完整项目内 |
| `audit_view.py`、`audit_template.html` | 生成可筛选的查证页，从脱敏行表建立索引 |
| `standalone.py` | 组合工作台的 HTML、CSS、数据与脚本，写成根目录单文件 |
| `rehearse.py`、`rehearse.html` | 按动画组计算每次点击可见对象，重建 67 个静态状态，并加入切换工作台和计时记录导出 |

直接在 PowerPoint 编辑文字、形状及图表时，建议保留编辑副本。源码重新生成会替换同名成品。图表可在图表设计中编辑数据。原生图组可在选择窗格内展开单独编辑，取消组合后请复查动画对象。图片插图、标识和静态界面请参看 [图示来源](../图示素材/插图说明.md)。

## 重制步骤

制作环境为 Linux、Python 3.12、python-pptx 1.0.2、python-docx 1.2.0、lxml 6.0.2、XlsxWriter 3.3.7、PyMuPDF 1.27.2、Pillow 11.0.0。完整原件扫描另用 PyYAML。渲染使用 LibreOffice 24.2.7.2、python3-uno，字体为 Microsoft YaHei、Arial、Consolas。字体不随包分发。缺字体会改变占位与换行，现场优先使用已导出的 PDF。若项目虚拟环境不含 UNO，请用带 UNO 的系统解释器单独执行 `render.py`。

1. **按需复算**。已有归档可直接制作。仅完整项目在需要重新提取时执行 `python3 -B 制作源文件/evidence.py`，不启动靶场。重扫会重写提取件和汇总，不会覆盖冻结试验原件。
2. **生成并导出**。下面按顺序执行。`render.py` 在独立临时配置读入，导出时仅在内存中显示备答。`pdf_links.py` 按 PPT 形状目标恢复所有返回链接及目录。请在副本或独立分支制作。

```bash
set -e
work=$(mktemp -d)
python3 -B 制作源文件/standalone.py
python3 -B 制作源文件/audit_view.py
python3 -B 制作源文件/build.py
/usr/bin/python3 -B 制作源文件/render.py 知界-全国总决赛答辩.pptx 知界-全国总决赛答辩.pdf --tree "$work/timing.json"
python3 -B 制作源文件/pdf_links.py
python3 -B 制作源文件/handbook.py
for label in 15分钟答辩讲稿 评委问答 报告指标补充说明
do
    /usr/bin/python3 -B 制作源文件/render.py "答辩手册/$label.docx" "答辩手册/$label.pdf"
done
python3 -B 制作源文件/rehearse.py "$work"
/usr/bin/python3 -B 制作源文件/render.py "$work/states.pptx" "$work/states.pdf"
python3 -B 制作源文件/rehearse.py "$work" --html
python3 -B 制作源文件/verify.py --tree "$work/timing.json" --write
```

3. **复查**。`verify.py` 核对 OOXML 关系、原生动画目标及顺序、备注、隐藏页、嵌入媒体、PDF 全文及跳转、讲稿正文与分页。可在安装 .NET 8、Open XML SDK 3.3.0 后补验 Office 2016 格式。浏览器脚本使用 Playwright 1.66.1、Chromium 161。`--live` 额外启动只绑定 127.0.0.1 的本机合成任务。

```bash
dotnet run --project 制作源文件/Office校验/verify.csproj -- 知界-全国总决赛答辩.pptx 图示素材/技术图解-可编辑.pptx 答辩手册/*.docx
python3 -B 制作源文件/check_ui.py --out "$work" --live
python3 -B 制作源文件/check_audit.py --out "$work"
python3 -B 制作源文件/check_rehearsal.py --out "$work"
python3 -B 制作源文件/check_timed_route.py --output "$work/route-b.json"
python3 -B 制作源文件/check_timed_route.py --virtual --output "$work/virtual-b.json"
```

4. **实际放映抽查与按时序检查**。仅在专用 Xvfb 虚拟显示器中运行，需 xvfb-run、X11、Xtst、可在该解释器导入的 UNO 与 Pillow，以及 LibreOffice 图形界面。试验窗口使用 1440×810 的无窗口管理器会话，按本次实测的放映区域与页脚坐标点选，其他版本如有偏移需按实际窗口校准。检查仅写入像素摘要、索引和时间，不录屏。原生放映与真实 PowerPoint、WPS 在最终设备上的表现需要分别确认。

```bash
ZJ_TEST_LINKS=1 xvfb-run -a -s "-screen 0 1440x810x24 -nolisten tcp" /usr/bin/python3 -B 制作源文件/check_show.py 知界-全国总决赛答辩.pptx "$work/links.json"
ZJ_PACED=1 xvfb-run -a -s "-screen 0 1440x810x24 -nolisten tcp" /usr/bin/python3 -B 制作源文件/check_show.py 知界-全国总决赛答辩.pptx "$work/route-a.json"
```

5. **重新打包**。在完整项目中提交需要交付的变更后运行 `python3 -B 制作源文件/package.py`。脚本按 git ls-files 选择受管文件，检查交付范围与 HEAD 是否一致，再逐项核对三份原始报告。默认产生整包和轻量包，压缩包自身不入库。时间戳按提交时间固定，目录内的 SHA256SUMS.txt 用于校验解压副本。手工改过成品后不要继续使用旧验收摘要、计时结果或旧压缩包。



## 对照已提交验收记录

在解压出的整包或本仓库的「决赛答辩」目录执行以下命令。第一条将两条定时路线、跳转、Office 与 HTML 文件摘要对照起来。第二条是独立评审用于 K 的另一份重算脚本，仅将评审临时路径换成相对路径、兼容整包的运行目录并指定 UTF-8，脚本头部记录改路径前的摘要。

```bash
python3 -B 制作源文件/check_delivery.py
python3 -B 审阅与验收/independent.py
```

带 --virtual 的浏览器检查使用模拟时钟，单独存为「交互路线模拟检查.json」，只验证操作顺序。重新生成演示稿或排练页后，原验收记录不再适用。确认新放映检查完整通过，再分别将 links.json、route-a.json、route-b.json 按「审阅与验收」目录下的「放映逐步与跳转」「主讲计时」「交互路线计时」同名文件保存。
