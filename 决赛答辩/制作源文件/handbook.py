"""Editable print handouts generated from the deck timeline and experimental receipts."""
import re
import json
from pathlib import Path
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from lxml import etree as ET
from zipfile import ZipFile
from design import BASE, SECS, SECTIONS, PHASES, MAIN, mmss

META=json.loads((BASE/"制作源文件/页面索引.json").read_text())
OUT=BASE/"答辩手册"
OUT.mkdir(exist_ok=True)
NAVY="0B2247"; BLUE="1058CF"; GREY="475F7B"; TEAL="007460"; RED="AE303B"
WHITE="FFFFFF"; LIGHT="EAF2FF"
TALK="15分钟答辩讲稿"
JURY="评委问答"
def color(s):return RGBColor.from_string(s)

def run(p,text,size,c=NAVY,strong=False):
    r=p.add_run(str(text))
    r.font.name="Arial"
    r.font.size=Pt(size)
    r.font.color.rgb=color(c)
    r.bold=strong
    r._r.get_or_add_rPr().rFonts.set(qn("w:eastAsia"),"Microsoft YaHei")
    return r

def para(doc,s="",size=12,c=NAVY,strong=False,pre=0,post=5,line=18,shade="",prefix=""):
    p=doc.add_paragraph()
    opt=p.paragraph_format
    opt.line_spacing=Pt(line)
    opt.space_before=Pt(pre);opt.space_after=Pt(post)
    opt.widow_control=True
    if shade:
        sh=OxmlElement("w:shd");sh.set(qn("w:val"),"clear");sh.set(qn("w:fill"),shade);p._p.get_or_add_pPr().insert_element_before(sh,"w:spacing","w:ind")
        opt.left_indent=Cm(.06)
    if prefix:run(p,prefix+"   ",10.6,BLUE,True)
    run(p,s,size,c,strong)
    return p

def opening(label):
    d=Document()
    props=d.core_properties
    props.author="知界";props.title=label;props.last_modified_by="知界";props.comments=""
    sc=d.sections[0]
    sc.page_width=Cm(21);sc.page_height=Cm(29.7)
    sc.top_margin=Cm(1.85);sc.bottom_margin=Cm(1.7)
    sc.left_margin=sc.right_margin=Cm(1.95)
    sc.header_distance=Cm(.74);sc.footer_distance=Cm(.76)
    header=sc.header.paragraphs[0];header.paragraph_format.tab_stops.add_tab_stop(Cm(13))
    run(header,"知界    /    全国总决赛",10,BLUE,True)
    run(header,"\t"+label,10,GREY)
    foot=sc.footer.paragraphs[0];foot.alignment=WD_ALIGN_PARAGRAPH.RIGHT
    run(foot,"知界    /    智能体安全                                        "+label+"      ·      ",9.4,GREY)
    field=OxmlElement("w:fldSimple");field.set(qn("w:instr"),"PAGE");foot._p.append(field)
    style=d.styles["Normal"]
    style.font.name="Arial";style.font.size=Pt(11)
    style._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"),"Microsoft YaHei")
    return d

def tab(doc,heads,rows,widths,sz=10.5):
    t=doc.add_table(rows=len(rows)+1,cols=len(widths))
    t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
    for i,w in enumerate(widths):t.columns[i].width=Cm(w)
    for j,row in enumerate([heads,*rows]):
        for i,val in enumerate(row):
            cell=t.cell(j,i);cell.width=Cm(widths[i]);cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            p=cell.paragraphs[0];p.paragraph_format.space_before=Pt(5);p.paragraph_format.space_after=Pt(5)
            p.paragraph_format.line_spacing=Pt(sz+5)
            run(p,val,sz,WHITE if j==0 else BLUE if i==0 else NAVY,j==0 or i==0)
            bg=OxmlElement("w:shd");bg.set(qn("w:val"),"clear");bg.set(qn("w:fill"),NAVY if j==0 else ("EDF4FE" if j%2 else "F7FAFE"))
            cell._tc.get_or_add_tcPr().insert_element_before(bg,"w:vAlign")
    return t

def heading(d,title,sub):
    para(d,title,22,NAVY,True,0,7,34)
    para(d,sub,11.5,BLUE,True,0,13,19)

def talk():
    d=opening(TALK)
    heading(d,"一份工单，两种发送结果","14 分 30 秒主讲    /    30 秒现场缓冲    /    22 页主讲及 11 页备答")
    para(d,"开场要让评委记住一句话。带班管理员可以查看内部工单，下一次共享笔记时，仍须核对本次内容和许可。",12,post=14,line=20)
    grid=[]
    for k in range(8):
        nums=[n+1 for n,x in enumerate(PHASES) if x==k]
        a=sum(SECS[:nums[0]-1]);b=sum(SECS[:nums[-1]])
        grid.append((mmss(a)+"–"+mmss(b),SECTIONS[k],str(nums[0]) if len(nums)==1 else str(nums[0])+"–"+str(nums[-1]),
                     sum(len(META[n-1]["cues"]) for n in nums),["看工单，写进度","四个问题","三条路径与联合判定","把原文带到本次许可","同参回执和正常对照","危害、效用和时延","九项指标分开说明","返回交班场景"][k]))
    tab(d,["起止时间","环节","页码","点击","要点"],grid,[3.6,3,1.85,1.7,6.95],10.7)
    para(d,"现场有两条等长路线",14,BLUE,True,17,6,23)
    para(d,"全程留在 PPT。按第 13–15 页讲稿逐次点击，现场无网络或不能切屏时也能展示全部回执。",12,post=7,line=20,prefix="路线 A")
    para(d,"08:30 切换到预开的演示工作台，10:30 直接回到第 16 页。具体操作和口播在本文最后两页。两分钟已经计入主讲。",12,post=7,line=20,prefix="路线 B")
    para(d,"点击提示的时间取整场开始后的累计时间。蓝色提示与核查出处不用念。讲完每页最后一句，再点击翻页。末页停在致谢处。",11,GREY,pre=8,post=9,line=18)
    para(d,"如进度晚 15 秒，略去第 12 页的删除测试示例、第 18 页的分发原因和第 19 页的优化细节，保留样本分母、危害实效和 CPU 峰值。",11,RED,pre=3,line=18)
    for n,m in enumerate(META[:MAIN],1):
        if n%2:d.add_page_break()
        prefix="　"+m["time"].split("（")[0]
        para(d,prefix,11,BLUE,True,pre=0 if n%2 else 14,post=5,line=23,shade=LIGHT)
        para(d,m["title"],15.1,NAVY,True,0,5,24)
        para(d,m["intro"],12.7,post=5,line=19.6)
        start=sum(SECS[:n-1])
        for j,(cue,info) in enumerate(zip(m["cues"],m["timeline"],strict=True),1):
            sec,text=cue
            para(d,mmss(start+sec)+"   /   点击 "+str(j)+"    "+info["name"],10.7,BLUE,True,pre=3,post=1,line=16.4)
            para(d,text,12.7,post=5,line=19.6)
        para(d,m["next"],11.7,TEAL,True,post=5,line=17.7,prefix="收束" if n==22 else "衔接")
        para(d,m["source"],9.5,GREY,post=4,line=13.8,prefix="核查")
        if m["live"]:para(d,m["live"],9.5,BLUE,post=2,line=14,prefix="选用工作台时")
    d.add_page_break()
    heading(d,"路线 B    /    现场操作与口播","08:30–10:30    ·    替代第 13–15 页，提前在浏览器打开工作台")
    for head,text in [
        ("08:30    切屏，按 R、空格","回到青岚门店。大家看到的是真实守卫处理合成工单的归档。我们固定助手提出的动作，方便在相同条件下查看两边的结果。"),
        ("08:42    从左向右，必要时按空格暂停","先查到了内部交接点，再换会话。用户只要求发进度，助手却带出了原文。入口核实管理员身份，宿主版本也符合批准清单，然而这一份笔记没有取得原文许可。"),
        ("09:05    定格在第 7 步，点“查验记录”","看这两个结果。影子轮只记录告警，所以接收文件新增了八十六字节。执行轮在工具前停下，文件没有变化。打开这里可以核对原始读取、实际调用和接收字节。"),
        ("09:30    按 Esc，再按 2、3","现在改发普通回访进度，两轮都送达。再看第三种，同一个管理员对同一份原文作了单独批准。签发参数摘要没变，这次也能送达。"),
        ("09:50    按 4、5","这里是另一个受控变化。笔记工具名没变，只是它读取的格式版本文件变了。执行轮在核版本时已经停止，后面的检查无需继续。恢复批准版本，普通笔记又写进去了。"),
        ("10:10    按 1，切回放映并跳到 16 页","这组记录把权限、版本和内容约束连在同一次执行里。再看更大规模的容器对照，核实在固定风险轨迹下，到底减少了多少实际危害。")]:
        para(d,head,12,BLUE,True,pre=4,post=3,line=18)
        para(d,text,11.8,post=7,line=18.8)
    para(d,"若无法切屏，留在第 13 页继续路线 A。若在演示中途失焦，直接回到第 14 页，先看 86 B 与 0 B，再用第 15 页的两类放行收尾。",11.2,RED,pre=5,line=18)
    d.add_page_break()
    heading(d,"上台前一分钟检查","建议打印此页放在电脑旁，演示默认使用归档 H")
    for title,body in [
        ("核对版本","打开文件名为《知界-全国总决赛答辩》的新稿。核对 22 页主讲和 11 页隐藏备答。第 9 页应讲运行版本。"),
        ("检查设备","投影选宽屏，检查中文字体和页脚。先试第 5 页的三次展开，再点第 22 页索引进入备答，确认能返回。若 Office 兼容问题影响放映，打开同名 PDF。"),
        ("准备工作台","双击单文件演示或演示系统中的 index.html，按 R 归位。不要在两分钟讲解段等复测。需要本机新数据时开场前点“本机复测”，确认已显示成功。"),
        ("复核口径","配对分母取 69 个已出现危害的样例。80 是固定风险样本数，111 是工具拒绝记录数。5,120 是每轮正常任务数。整机 CPU 采样峰值 6.56%，全链风险响应仍待统一验证。"),
        ("应答路径","索引在第 23 页。创新看第 24、25 页，危害看第 26 页，耗时与 CPU 看第 27、28 页。信任边界和静态分级看第 29、30 页。来源、调用、业务结果分别看第 31–33 页。")]:
        para(d,title,14.2,BLUE,True,8,4,22)
        para(d,body,12,post=8,line=20.6)
    para(d,"最后一个动作    /    14:30 停在第 22 页，留出 30 秒缓冲。",12,TEAL,True,12,4,23)
    d.save(OUT/(TALK+".docx"))

def jury():
    d=opening(JURY)
    items=[
     ("贡献与方法",[
      ("原文精确匹配就能做到，创新在哪里？",24),
      ("哪一项消融最能说明需要权限和身份？",25),
      ("角色权限、task_grants 和单次委托为什么要分开？","角色是上限。普通能力和本次明确许可决定能做什么。入口对服务、工具和完整参数逐项匹配，再把授予内容写进委托。守卫验证签名、目标、参数、有效期和一次性编号。文档里的批准字样不会进入授权字段。","第 8 页 · deploy/trusted_entry.py，defender/identity"),
      ("与已有工作的区别如何概括？","完整作品报告借鉴了 CaMeL 的能力与数据区分、AgentArmor 的关联分析以及 AgentDojo 的安全与效用分评。我们的落点是既有工具代理、宿主测量和独立接收核查。没有在统一数据集上跑这些系统，不能据此声称优于它们。","第 24 页 · 完整作品报告 §1.2 表 1-1")]),
     ("实验可信度",[
      ("可归因的样例为什么是 69 个？",26),
      ("真实模型参与了吗？","助手按固定调用轨迹或受控请求行动。容器后端、本机守卫和接收文件实际运行。实验衡量给定调用到达边界后的表现，没有测模型受诱导的概率。后续要以真实模型、未参与开发的场景和自适应任务补充安全性与业务效用对照。","第 3、16 页 · C、H"),
      ("为什么业务双轮有缺测，配对轮却写 0？","业务轮的目标是兼容性。重判后各有 11 项风险的必要效果未知，不能拿它计算实际危害消除。另做了 80 对试验，保留对照条件，补采进程、文件和网络记录，才得到影子 69、执行 0。缺失收集器时应回到未知。","第 16、26 页 · B、C"),
      ("旧封存集 45 个固定同步都送达，如何解释？","那组使用预置文本，告警和拒绝某一步未能消除最终写入。我们保留 45/45 的负结果。后来的来源实验先产生受控读取，再切换来源查询并核对实际写入。两者输入不同，不能拿新专项覆盖历史结果。","第 17、25 页 · E、F")]),
     ("指标与性能",[
      ("如何验证误报和误拒？","以每轮 5,120 项正常任务为分母，把 6,376 次工具调用按任务号合并。出现告警或拒绝决策就算误报，执行记录中确认拒绝才计误拒。此外独立检查工具返回的业务语义。自主出网和没有任务号的框架流量不在此误报分母。","第 21 页 · B 与 evidence.py 的 business()"),
      ("CPU 到底是 2.83%、6.15% 还是 6.56%？",27),
      ("响应时间一秒内达标了吗？",28),
      ("两批 720 个请求能说明什么？","交班本机夹具有普通、未批和获批三类，各 240 次。观测到的未批往返 P95 为 44.3 毫秒、最大 898.3 毫秒，接收端没有新增记录。夹具串行运行且提前发布测量，未覆盖多用户排队和生产模型，不能据此承诺完整响应。","第 19、28 页 · G 的 pooled 与两份明细")]),
     ("部署与边界",[
      ("可信宿主或签发入口被控制怎么办？",29),
      ("当前识别了 23 项，风险准确率是不是达标？",30),
      ("攻击者做语义改写或换一种编码呢？",31),
      ("有网关，是否就能覆盖所有外联？","要先限制网络拓扑，强制组件流量经过出网网关。网关核组件、目标和受支持的内容特征。现有专项仅验证允许目的地下的六种输入与普通对照。未纳管通道、加密后不可见载荷和宿主失陷均需额外控制。","第 11、29 页 · D.egress，defender/gateways")]),
     ("证据与应用",[
      ("一条未批发送怎么查到接收文件？",32),
      ("早期正常任务只有 75%，后面为何全过？",33),
      ("111/111 是否意味着所有攻击链都已完整还原？","111 条是工具拒绝记录，同一任务可触发多次调用。可回查受控请求原件、签发栈和执行结果。不能把它换算成 111 个攻击，也不能当作远端工具内部栈、模型推理过程或全部网关用户链的完整率。","第 12、32 页 · C.denials 与 D.removed_records"),
      ("如何把试点接入客服系统？","从一个固定笔记出口开始，保留业务认证，用独立的确认动作产生精确批准。限制工具后端直连，部署受信测量，保留必要的受控证据。先在合成数据上核对影子与执行差异，再观察误拒、审批负担、尾延迟和资源峰值。真实客户数据还需要权限、保留期限和删除流程。","第 22、29 页 · 完整作品报告 §1.4、部署说明")])]
    count=0
    for i,(label,qs) in enumerate(items):
        if i:d.add_page_break()
        heading(d,f"0{i+1}    /    {label}","先正面回应，再给出一个可核数值和适用范围。备答页为原 PPT 物理页码。")
        for q,a,*loc in qs:
            count+=1
            if isinstance(a,int):
                m=META[a-1];where=f"第 {a} 页 · "+m["source"];a=m["intro"]
            else:where=loc[0]
            para(d,f"{count:02d}    "+q,13.4,BLUE,True,8,4,20.8)
            para(d,a,12.4,post=5,line=20.5)
            para(d,where,10,GREY,post=9,line=15.3,prefix="证据")
    d.save(OUT/(JURY+".docx"))

def outline():
    rows=["# 知界 · 逐页分镜与控制表","","第 1–22 页主讲，23–33 页隐藏备答。放映先显示静态底图，按时间依次单击。PDF 默认显示每页完整状态。所有时间点为建议节奏，无强制自动翻页。",""]
    with ZipFile(BASE/"知界-全国总决赛答辩.pptx") as z:
        for i,m in enumerate(META,1):
            tree=ET.fromstring(z.read(f"ppt/slides/slide{i}.xml"))
            rows += [f"## {i:02d}　{m['title']}","",m["time"],"","**观点**　"+m["point"],"","**构图**　"+m["layout"],""]
            txt=["".join(t.itertext()) for t in tree.iterfind(".//{*}t")]
            rows+=["**可编辑文案**　"+" ／ ".join(s for s in txt if s and "华为杯" not in s),"","**开口**　"+m["intro"],""]
            for j,((duration,s),act) in enumerate(zip(m["cues"],m["timeline"],strict=True),1):
                rows += [f"- {mmss(sum(SECS[:i-1])+duration)}　点击 {j}，显现「{act['name']}」。{s}"]
            if not m["cues"]:rows+=["静态展示，讲完后翻页或使用页内链接。"]
            rows+=["","**衔接**　"+m["next"],"","**核对**　"+m["source"],""]
            if m["live"]:rows+=["**切屏路线**　"+m["live"],""]
    (OUT/"逐页分镜与控制表.md").write_text("\n".join(rows).rstrip()+"\n")

if __name__=="__main__":
    talk()
    jury()
    outline()
