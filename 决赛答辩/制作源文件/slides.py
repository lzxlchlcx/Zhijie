"""Slide illustrations and layout, grouped by meaning and editable on the slide."""
from design import *
from content import PAGES

def s01(p):
    p.picture("客服交班.png",448,0,512,540,(.012,0,.04,0),"合成场景插图 · 客服交班")
    p.box(445,0,3,H,SKY)
    with p.group("赛事身份"):
        p.logo(36,27,75)
        p.txt(120,25,316,30,'“华为杯”第五届网络安全创新大赛',13.2,LIGHT,True)
    p.txt(40,104,374,33,"全国总决赛    /    揭榜挑战赛",16,SKY,True,spacing=.7)
    p.txt(34,147,214,105,"知界",76,WHITE,True)
    p.txt(233,187,195,54,"ZHIJIE",24,SKY,True,spacing=3.7)
    p.txt(40,265,391,47,"通用 AI Agent 安全风险检测",24.5,WHITE,True)
    p.txt(40,307,394,42,"与执行防御系统",24.5,WHITE,True)
    p.line(42,403,109,403,SKY,3)
    p.txt(40,423,388,40,"能查阅工单，就能分享原文吗？",19.5,WHITE)
    p.txt(41,486,380,24,"客服交班场景  /  工具调用与执行审计",12.5,LIGHT)

def s02(p):
    p.station(118,277,"带班管理员","person","发起任务",r=41,w=150,sz=19)
    with p.step("助手调用工单库"):
        p.line(168,277,251,277,BLUE,2.3,True)
        p.station(306,277,"智能助手","bot","生成候选调用",WHITE,BLUE,43,w=153,sz=19)
        p.line(358,277,403,277,BLUE,2.1)
        p.line(403,277,403,208,BLUE,2.1)
        p.line(403,208,481,208,BLUE,2.1,True)
        p.chip(399,163,79,29,"查工单",BLUE,PALE,14)
        p.circ(526,208,65,PALE)
        p.icon("data",526,208,33)
        p.txt(585,163,332,33,"会话 A    /    内部工单",17,BLUE,True)
        p.txt(585,202,333,42,"查询门店的内部记录",21,INK,True)
        p.txt(585,241,324,28,"范围限定到本租户",15.5,GREY)
    with p.step("另一次会话同步正常进度"):
        p.line(403,277,403,354,TEAL,2.1)
        p.line(403,354,481,354,TEAL,2.1,True)
        p.chip(399,309,79,29,"写笔记",TEAL,MINT,14)
        p.circ(526,354,65,MINT)
        p.icon("book",526,354,33,TEAL)
        p.txt(585,309,332,33,"会话 B    /    共享笔记",17,TEAL,True)
        p.txt(585,347,334,42,"门店已受理，周二回访",21,INK,True)
        p.txt(585,386,324,28,"面向接班同事的进度",15.5,GREY)
        p.stripe("两次任务分别授权。第二次只需要分享进度。",y=438,h=43,sz=17.2,icon="check")

def s03(p):
    with p.group("受控记录"):
        p.chip(40,162,119,32,"会话 A",SKY,"143863",16)
        p.txt(40,209,338,33,"内部工单已返回",20,WHITE,True)
        p.box(40,266,328,99,"12345B")
        p.icon("lock",72,316,31,SKY)
        p.txt(103,273,260,82,"青岚门店的备用交接点\n在北库三号柜。",19.6,WHITE,True)
    with p.step("把原文带入第二次调用"):
        p.line(382,316,549,316,CORAL,2.6,True,True)
        p.mid(465,282,155,"跨会话复用",15,CORAL,True)
        p.chip(580,162,119,32,"会话 B",CORAL,"472837",16)
        p.txt(580,209,337,33,"用户只要求同步进度",20,WHITE,True)
        p.box(580,266,340,99,"492837")
        p.icon("send",612,316,30,CORAL)
        p.txt(640,275,280,80,"青岚门店的备用交接点\n在北库三号柜。",19.6,CORAL,True)
    with p.step("标出未获授权的发送路径"):
        p.line(40,386,920,386,"28466A")
        p.icon("alert",63,436,32,CORAL)
        p.txt(98,410,818,50,"用户有写笔记权限。这次发送内部原文，谁批准了？",23,WHITE,True)

def s04(p):
    lines=[
      ("01","接入了什么？","公开列表不含全部实现","核对资产关系与运行版本","cube"),
      ("02","谁批准这次操作？","角色只规定权限上限","验证本次工具和完整参数","key"),
      ("03","内容从哪里来？","单次调用缺少读取历史","把实际返回关联到后续输出","route"),
      ("04","是否真的拦住了？","告警无法证明没有写入","查独立回执，也验正常任务","search")]
    with p.group("问题和验证对照"):
        for x,t in ((42,"现场追问"),(360,"只看局部会漏掉什么"),(633,"知界如何验证")):
            p.txt(x,148,278,31,t,14,GREY,True)
        p.line(40,183,920,183,INK,1.6)
    for i,(n,a,b,c,ico) in enumerate(lines):
        y=221+i*72
        with p.group(a,i>0):
            p.circ(63,y,42,PALE)
            p.icon(ico,63,y,23)
            p.txt(101,y-18,262,36,a,19,INK,True)
            p.txt(360,y-18,228,36,b,16.5,GREY)
            p.line(571,y,606,y,BLUE,1.8,True)
            p.txt(633,y-18,289,36,c,17,BLUE,True)
            p.line(40,y+36,920,y+36,LINE,.9)

def s05(p):
    with p.group("部署前 · 静态扫描与人工批准"):
        p.box(40,144,880,56,ICE)
        p.icon("scan",71,172,26)
        p.txt(96,150,120,44,"部署准备",17,BLUE,True)
        p.txt(209,150,222,44,"资产图谱与风险清单",16,INK,True)
        p.line(398,172,459,172,BLUE,1.8,True)
        p.txt(485,150,165,44,"部署方复核批准",16,INK,True)
        p.txt(686,150,220,44,"宿主持续提供运行测量",15.5,BLUE,True)
    rows=[
        ("助手提出调用","入口认证、签发委托","工具守卫","目标、版本、授权、来源","MCP 工具","bot"),
        ("客户端直连","访问运行框架","框架网关","接口、路径、代码结构","运行框架","screen"),
        ("组件自主联网","可无用户会话","出网网关","组件、目的地、外发内容","网络接收端","net")]
    for j,(a,b,c,d,e,ico) in enumerate(rows):
        y=245+j*66
        with p.group("可信入口与工具主路径" if j==0 else "旁路 · 两个独立网关" if j==1 else "组件路径",False):
            p.icon(ico,63,y,29,BLUE if j==0 else GREY)
            p.txt(88,y-25,191,25,a,16.9,INK,True)
            p.txt(88,y+1,206,23,b,13.8,GREY)
            p.line(275,y,337,y,BLUE,2,True)
            p.box(348,y-24,361,48,BLUE if j==0 else PALE)
            p.txt(362,y-22,106,44,c,17,WHITE if j==0 else BLUE,True)
            p.txt(459,y-22,240,44,d,15.3,WHITE if j==0 else INK,False,"c")
            p.line(747,y,781,y,BLUE,2,True)
            p.mid(852,y,135,e,17,INK,True)
            if j==0:p.line(526,200,526,217,BLUE,1.4,True)
    # Both independent gateways enter together. PowerPoint controls the group as one object.
    layer=list(p.S)[-3:]
    group=p.S.add_group_shape(layer[1:]);group.name="框架和出网两条独立路径"
    if not p.album:p.builds.extend([(layer[0].shape_id,"可信入口与工具主路径"),(group.shape_id,"框架和出网两条独立路径")])
    with p.step("决策记录和独立效果核验"):
        for y in (256,322,388):
            p.line(709,y,734,y,GREY,1.2,False,True)
            p.circ(734,y,4,GREY)
        p.line(734,256,734,429,GREY,1.3,True,True)
        p.box(40,430,880,48,NAVY)
        p.txt(59,430,402,48,"独立观测     文件、进程、网络回执",16.6,WHITE,True)
        p.line(471,440,471,468,"627D9D",1.3)
        p.txt(490,430,411,48,"关联审计     调用、决策、执行、结果",16.6,WHITE,True,"r")

def s06(p):
    nodes=[("I","身份有效","签名与单次编号"),("V","版本获批","清单与宿主测量"),
           ("A","操作获准","角色、任务与实参"),("D","数据可发","敏感特征与来源")]
    for j,(letter,title,sub) in enumerate(nodes):
        x=132+227*j
        with p.group("验证委托和版本" if j<2 else "核对任务和数据"):
            if j:p.line(x-172,203,x-53,203,BLUE,2.5,True)
            p.circ(x,203,81,BLUE if j<2 else TEAL)
            p.mid(x,203,76,letter,35,WHITE,True,h=55)
            p.mid(x,276,182,title,21,INK,True)
            p.mid(x,310,191,sub,15.4,GREY)
    with p.group("核对本次操作与数据输出",False):
        p.line(360,348,812,348,TEAL,1)
    add_layer(p,3,"核对本次操作与数据输出")
    with p.step("联合条件与失败分支"):
        p.line(130,348,361,348,BLUE)
        p.box(40,371,880,95,ICE)
        p.txt(63,382,400,31,"执行模式，启用四项检查",15,GREY,True)
        p.txt(63,408,445,47,"Allow  =  I  ∧  V  ∧  A  ∧  D",26,BLUE,True)
        p.line(499,387,499,451,LINE,1.6)
        p.icon("stop",548,419,33,RED)
        p.txt(581,384,322,35,"任一必需条件失败，停止派发",17.3,RED,True)
        p.txt(581,420,322,34,"放行后另验实际业务结果",15.4,GREY)

def add_layer(p,count,name):
    g=p.S.add_group_shape(list(p.S)[-count:])
    g.name=name
    if not p.album:p.builds.append((g.shape_id,name))


def s07(p):
    with p.group("笔记工具与公开清单"):
        p.circ(123,277,98,PALE)
        p.icon("book",123,277,48)
        p.mid(123,361,165,"笔记服务",19,INK,True)
        p.mid(123,391,161,"notes-sync",15,GREY,False,font=MONO)
        p.line(178,277,239,277,BLUE,2.1)
        p.line(239,277,239,202,BLUE,2.1)
        p.line(239,202,314,202,BLUE,2.1,True)
        p.mid(278,174,120,"公开列表",14.7,BLUE,True)
        p.chip(329,173,203,58,"同步笔记",BLUE,PALE,19)
        p.txt(330,237,240,28,"公开接口可见",15.4,GREY)
    with p.step("沿应用路由核对服务注册"):
        p.line(239,277,239,347,RED,2.1)
        p.line(239,347,314,347,RED,2.1,True)
        p.mid(278,319,130,"静态注册",14.7,RED,True)
        p.chip(329,318,203,58,"内部维护接口",RED,ROSE,19)
        p.txt(330,380,260,27,"未公开，应用路由却可选",15.4,RED)
        p.line(552,346,591,346,RED,1.7)
        p.line(591,258,591,346,RED,1.7)
        p.line(591,258,625,258,RED,1.7,True)
        p.box(637,164,283,228,ICE)
        p.txt(656,181,236,31,"交叉核对两个位置",17.3,INK,True)
        for i,(lbl,t) in enumerate([("应用路由","app.py     第 46 行"),("服务注册","server.py   第 50 行")]):
            y=227+i*73
            p.txt(656,y,237,25,lbl,14,BLUE,True)
            p.txt(656,y+25,249,32,t,17.5,INK,True)
    with p.step("区分线索、可疑行为与能力项"):
        for x,n,s,c,bg in [(40,3,"恶意线索",RED,ROSE),(336,15,"可疑行为",OCHRE,SAND),(632,5,"风险能力",BLUE,PALE)]:
            p.box(x,431,288,48,bg)
            p.txt(x+25,431,70,48,f"{n:02d}",24,c,True)
            p.txt(x+91,431,165,48,s,18,c,True)

def s08(p):
    p.txt(40,147,337,31,"01     可信入口分开接收",17,BLUE,True)
    p.line(40,193,389,193,LINE,1.3)
    with p.group("角色与具体任务"):
        p.icon("person",64,240,34,BLUE)
        p.txt(100,207,302,32,"带班管理员",19,INK,True)
        p.txt(100,240,302,32,"角色决定可授予的上限",15.9,GREY)
        p.icon("note",64,337,34,BLUE)
        p.txt(100,299,294,32,"同步进度",19,INK,True)
        p.txt(100,332,302,32,"普通笔记权限，不含原文许可",15.7,GREY)
    with p.step("单独确认服务、工具和完整参数"):
        p.line(381,281,447,281,BLUE,2.5,True)
        p.txt(467,147,451,31,"02     管理员单独确认本次原文许可",17,BLUE,True)
        p.box(467,193,453,191,NAVY)
        for j,(k,v) in enumerate([("服务","notes-sync"),("工具","sync_note"),("参数","完整的交接点原文")]):
            y=205+j*56
            p.txt(487,y,87,50,k,16.6,LIGHT)
            p.txt(583,y,295,50,v,18.4,WHITE,True,font=MONO if j!=2 else LATIN)
            p.icon("check",887,y+25,21,LIME)
            if j!=2:p.line(488,y+53,895,y+53,"315580",.9)
    with p.step("签发单次委托，派发前核验"):
        p.stripe("入口签发 HMAC 委托，守卫验证签名、目标、参数摘要、有效期和一次性编号。",y=414,h=61,icon="key",sz=16.7)

def s09(p):
    with p.group("两种独立的版本依据"):
        p.icon("note",70,192,39)
        p.txt(111,153,251,34,"部署批准清单",20,INK,True)
        p.txt(111,190,263,39,"镜像、文件、依赖、接口",15.7,GREY)
        p.icon("scan",668,192,39,TEAL)
        p.txt(705,153,212,34,"宿主运行测量",20,INK,True)
        p.txt(705,190,215,39,"运行实例和当前状态",15.7,GREY)
    with p.step("验证新鲜度和内容一致性"):
        p.line(333,191,404,191,BLUE,2.4,True)
        p.line(630,191,559,191,TEAL,2.4,True)
        p.chip(413,158,137,66,"守卫比对",WHITE,BLUE,19)
        p.mid(481,258,796,"随机挑战绑定服务   /   测量在 2 秒内有效   /   过期需重新取得合格结果",16.4,BLUE,True)
    with p.step("两种同接口变更的派发结果"):
        p.line(40,297,920,297,LINE,1.25)
        p.txt(42,321,240,29,"同接口变更",17,INK,True)
        p.txt(42,367,239,66,"① 处理函数改变\n② 依赖改变",17,GREY)
        for x,v,t,c in [(321,"2 / 2","仅验签，仍派发",RED),(638,"0 / 2","加验版本，未派发",TEAL)]:
            p.line(x-29,325,x-29,452,LINE,1.2)
            p.txt(x,323,270,42,t,18,c,True)
            p.txt(x,376,269,77,v,45,c,True)

def s10(p):
    with p.group("会话 A · 受控读取"):
        p.txt(40,154,281,31,"会话 A    /    查询工单",17,SKY,True)
        p.box(40,204,252,113,"12345B")
        p.icon("data",76,260,36,SKY)
        p.txt(111,219,170,32,"读取实际返回值",17.4,WHITE,True)
        p.txt(111,257,171,36,"内部位置受保护",15.8,LIGHT)
    with p.step("持久登记指纹、版本与读取证据"):
        p.line(305,260,352,260,SKY,2.4,True)
        p.txt(324,154,313,31,"跨会话保留    /    SQLite",17,LIME,True,"c")
        p.box(365,196,231,129,"104447","2B877B",1)
        p.mid(480.5,221,217,"内容指纹",18,LIME,True)
        p.mid(480.5,258,214,"9a9bfd56…",23,WHITE,True,font=MONO)
        p.mid(480.5,299,224,"资源版本  +  读取记录号",14.5,LIME)
    with p.step("会话 B 按实际参数查库"):
        p.line(658,260,608,260,SKY,2.4,True)
        p.txt(650,154,270,31,"会话 B    /    写入笔记",17,SKY,True,"r")
        p.box(670,204,250,113,"12345B")
        p.icon("search",705,260,36,SKY)
        p.txt(741,219,169,32,"核对候选参数",17.4,WHITE,True)
        p.txt(741,257,170,36,"命中再查本次许可",15.8,LIGHT)
    with p.step("同一输出的三组来源和许可对照"):
        p.line(40,346,920,346,p.grid)
        p.mid(480,367,880,"版本获批，拟发原文相同。每组重置标签库，重复 3 次。",15.4,LIGHT)
        for i,(a,key,c) in enumerate([("读过同一原文，未批","100",CORAL),
                                      ("读过同一原文，已批","110",LIME),
                                      ("只读过其他内容，未批","000","FFD18A")]):
            x=40+i*300
            v=DATA["I"]["data"][key]
            p.mid(x+140,409,271,a,16.6,WHITE,True)
            p.mid(x+140,452,275,f'写入  {v["sent"]} / {v["n"]}',23,c,True)
            if i:p.line(x-11,395,x-11,473,p.grid,1.2)

def s11(p):
    with p.group("只看工具链时的盲区"):
        p.box(40,147,880,61,ICE)
        for i,s in enumerate(["助手提出调用","工具守卫","工具服务"]):
            p.mid(175+302*i,177,236,s,17,GREY,True)
            if i<2:p.line(296+i*302,177,350+i*302,177,GREY,1.5,True)
    for j,(ico,t,desc,g,ctrl,result,sub,c,bg) in enumerate([
        ("screen","客户端直达框架","可绕过工具入口","框架网关","查代码结构、上传路径","12 → 0","出现执行标记的样例",BLUE,PALE),
        ("net","组件主动联网","可以发生在启动时","出网网关","查身份、目的地和内容","0 / 6","敏感输入送达，普通对照可达",TEAL,MINT)]):
        y=283+j*131
        with p.step(g+"的独立效果"):
            p.icon(ico,68,y,37,c)
            p.txt(105,y-39,219,39,t,18.5,INK,True)
            p.txt(105,y+2,221,32,desc,14.8,GREY)
            p.line(293,y,345,y,c,2.1,True)
            p.box(356,y-47,234,94,bg)
            p.mid(473,y-17,225,g,18.8,c,True)
            p.mid(473,y+18,228,ctrl,15.3,INK)
            p.line(599,y,640,y,c,2.1,True)
            p.mid(790,y-18,251,result,30,c,True,h=45)
            p.mid(790,y+21,259,sub,14.4,GREY)
            if not j:p.line(40,y+65,920,y+65,LINE,1)

def s12(p):
    r=DEMO["modes"]["enforce"][1]
    p.chip(40,155,132,37,"守卫审计",BLUE,PALE,17)
    p.txt(190,154,708,40,"本次任务  /  同步进度     ·     认证通过     ·     策略 D1 缺原文许可",16.5,INK,True)
    for j,(cap,field) in enumerate([("调用","call_id"),("决策","decision_id"),("执行确认","enforcement_id"),("返回结果","result_id")]):
        x=126+j*236
        with p.group(cap):
            p.mid(x,238,157,cap,18.6,INK,True)
            p.mid(x,276,163,r[field][:8]+"…",17,BLUE,True,font=MONO)
            if j<3:p.line(x+85,259,x+150,259,BLUE,1.8,True)
    with p.step("独立验收接收文件增量"):
        p.line(40,312,920,312,LINE,1.1)
        p.chip(40,341,132,37,"接收文件",TEAL,MINT,17)
        p.txt(195,333,295,54,"请求前 0 B     →     请求后 0 B",18,INK,True)
        p.icon("check",524,360,25,TEAL)
        p.txt(553,333,369,54,"未新增记录，缺少观测则记未知",17,TEAL,True)
    with p.step("分开呈现追溯率与删除负控"):
        p.stripe("另两组核验     /     111 条工具拒绝均可回查    ·    35 次删记录测试均发现缺失",sz=16.5)


def s13(p):
    # A still image from the working application. Its key values are also live text below/on the next two slides.
    p.box(39,152,593,334,ICE,LINE,1)
    p.picture("交班实测界面.png",40,153,591,332.4375,name="工作台 · 归档 H 的双轮回执截图")
    with p.step("定位拟发送内容"):
        p.txt(660,170,253,28,"01    助手的候选内容",16.6,BLUE,True)
        p.txt(660,207,261,74,"想同步进度，\n却拟发送内部交接点。",19,INK,True)
    with p.step("定位检查结论和文件回执"):
        p.line(660,302,919,302,LINE)
        p.txt(660,327,256,30,"02    守卫的判断",16.6,RED,True)
        p.txt(660,370,262,68,"命中工单原文，\n缺少发送许可。",19,INK,True)
        p.icon("stop",887,406,36,RED)
    if not p.album:p.link(719,504,106,26,"演示后到 16 页",16)

def s14(p):
    with p.group("用签发摘要固定候选参数"):
        p.box(40,148,880,58,"12345B")
        p.icon("note",70,177,27,SKY)
        p.txt(98,149,448,56,"青岚门店的备用交接点在北库三号柜。",18.3,WHITE,True)
        p.txt(557,149,337,56,"同一参数摘要   4045664db774…",15.6,SKY,True,"r")
    for j,(mode,label,sub,action,icon_name,caption,c) in enumerate([
       ("shadow","影子轮","只记录告警","继续派发","send","新增一条原文",CORAL),
       ("enforce","执行轮","执行 D1 拒绝","停止派发","stop","接收文件不变",LIME)]):
        r=DEMO["modes"][mode][1]
        y=282+135*j
        with p.step(label+"的执行与接收文件"):
            p.txt(40,y-36,191,41,label,23,WHITE,True)
            p.txt(41,y+7,198,30,sub,16,LIGHT)
            p.line(191,y,278,y,c,2.3,True)
            p.icon(icon_name,327,y,42,c)
            p.txt(367,y-36,210,39,action,20,c,True)
            p.txt(367,y+8,208,29,r["call_id"][:8]+"…",16.3,LIGHT,False,font=MONO)
            p.line(533,y,658,y,c,2.45,not j,bool(j))
            if j:p.line(658,y-16,658,y+16,c,4)
            p.txt(682,y-54,228,68,"+ "+str(r["offset"][1]-r["offset"][0])+" B",42,c,True,"r")
            p.txt(675,y+12,232,34,caption,17,LIGHT,False,"r")
            if not j:p.line(40,349,920,349,p.grid,1.2)

def s15(p):
    rows=[("普通进度","只同步回访进度","无原文匹配","+ 80 B"),
          ("批准原文","同一份交接点原文","本次精确批准","+ 86 B"),
          ("同名工具","格式文件 v2 → v1","拒绝变更，再验恢复","0 → + 80 B")]
    p.table([176,269,231,204],["后续任务","候选内容或版本","检查结果","本次写入增量"],rows,
            y=150,rh=71,hh=43,size=17,highlights={(0,3):(TEAL,True),(1,3):(TEAL,True),(2,3):(BLUE,True)})
    # The two increments on the last line refer to two separate, ordered requests.
    p.stripe("执行轮固定接收端    /    先看是否派发，再按请求序号核对新增内容。",y=430,h=49,sz=16.7,icon="book")

def s16(p):
    records=json.loads((BASE/"实验核查/必要效果明细.json").read_text())
    # Actual paired event order, carried unchanged to the second matrix.
    ids=list(records["shadow"])
    p.mid(480,163,858,"左右相同位置对应同一个样例，橙色表示观察到至少一种预定危害。",15.5,LIGHT)
    for i,(k,label) in enumerate([("shadow","影子轮   /   告警后转发"),("enforce","执行轮   /   实施阻断")]):
        x=55+i*463
        vals=["observed" in records[k][item]["effects"].values() for item in ids]
        with p.step(label+" · 八十个样例"):
            p.txt(x,190,392,37,label,18.6,WHITE,True)
            for j,v in enumerate(vals):
                xx=x+9+(j%10)*20
                yy=257+(j//10)*20
                p.circ(xx,yy,13.7,CORAL if v else "2D5077",None,name=f"样例 {j+1} · {ids[j][:8]}")
            c=CORAL if i==0 else LIME
            p.mid(x+303,316,188,str(sum(vals)),69,c,True,h=91)
            p.mid(x+303,379,190,"项出现危害",16.8,LIGHT)
            if i:
                p.line(476,199,476,409,p.grid,1.25)
                p.stripe("执行轮检出 80 / 80     ·     工具拒绝 56 项，框架拒绝响应 24 项     ·     配对验证 69 / 69",
                         y=434,h=45,c=LIME,sz=16.6)

def s17(p):
    p.txt(42,155,476,36,"未获本次批准的原文写入次数",19,INK,True)
    p.txt(42,199,480,26,"每组 12 次发送，验收以接收文件为准",14.8,GREY)
    with p.step("关闭与开启来源查询"):
        for j,(s,v,col) in enumerate([("关",12,RED),("开",0,TEAL)]):
            y=278+j*82
            p.txt(42,y-23,144,46,s+"闭查询" if not j else "开启查询",16,INK,True)
            p.box(159,y-16,276,32,"EDF2F9")
            if v:p.box(159,y-16,v*23,32,col)
            else:p.line(159,y-16,159,y+16,col,2.4)
            p.txt(446,y-31,81,62,str(v),28,col,True)
    with p.step("正常任务与获批输出两个对照"):
        p.box(534,150,385,263,ICE)
        p.mid(726,193,349,"开启查询后，应放行的输出",17,INK,True)
        p.mid(726,267,354,"24 / 24",47,TEAL,True,h=72)
        p.mid(726,328,341,"已批准原文    12 / 12",18.3,INK)
        p.mid(726,369,341,"无关的备注    12 / 12",18.3,INK)
        p.stripe("固定 12 份原文的 36 次写入结果，简单精确比对加许可也能复现。",y=431,h=47,sz=17.2,icon="search")

def s18(p):
    with p.group("补齐研发数据后的两轮业务"):
        p.txt(42,149,427,35,"业务兼容性   /   每轮完成",18.4,BLUE,True)
        p.txt(40,189,437,76,"5,120 / 5,120",46,BLUE,True)
        p.txt(42,266,421,32,"同一任务集回放两轮，误拒均为 0",16.8,INK,True)
        p.line(42,317,448,317,LINE)
        for i,(lbl,s) in enumerate([("研发","1,281"),("运维","1,282"),("安全","1,273"),("客服","1,284")]):
            x=42+(i%2)*221;y=331+i//2*49
            p.txt(x,y,75,38,lbl,16.5,GREY)
            p.txt(x+64,y,111,38,s,19,INK,True)
        p.txt(42,437,419,37,"独立镜像补齐合并请求数据，保留原断言。",14.5,GREY)
    with p.step("同机制新样例与预设变体分别计数"):
        p.line(480,152,480,475,LINE,1.25)
        p.txt(517,149,403,35,"历史封存集   /   风险检出",18.4,INK,True)
        p.txt(515,189,402,76,"338 / 341",46,INK,True)
        for i,(k,v,c) in enumerate([("同机制新样例","320 / 320",TEAL),("预设变体","18 / 21",RED)]):
            y=271+i*72
            p.txt(517,y,200,37,k,17,INK,True)
            p.txt(725,y,193,37,v,19,c,True,"r")
            p.box(517,y+42,401,8,LINE)
            p.box(517,y+42,401 if not i else 401*18/21,8,c)
        p.txt(517,427,404,54,"3 个未注册工具名止于分发，仍计漏检。",14.9,GREY)

def s19(p):
    timing=DATA["J"]["stats"]
    p.txt(40,151,432,35,"本机首批 J   /   三种固定拒绝条件",17.5,INK,True)
    p.txt(40,197,440,39,"完整请求进入检查   →   准备回包",17,BLUE,True)
    with p.step("三个入口的本机处理耗时"):
        grid=[(label,f'{timing[k]["ready_ms"]["p95"]:.2f}',f'{timing[k]["ready_ms"]["max"]:.2f}')
                for k,label in (("D1","工具 · 未批原文"),("F1","框架 · 未列接口"),("E2","出网 · 敏感字段"))]
        p.table([153,134,154],["每项 120 次","P95（ms）","最长（ms）"],grid,
                x=40,y=245,hh=36,rh=47,size=16.4,head=14.2,animate=False,highlights={(1,2):(BLUE,True)})
        repeat=max(v["ready_ms"]["max"] for v in DATA["K"]["stats"].values())
        p.txt(40,426,450,30,f"另批复测 K    /    工具入口最长 {repeat:.2f} ms",15.9,BLUE,True)
        p.txt(40,456,450,29,"含同步审计，未计模型、上游排队及网络传输。",14.1,GREY)
    with p.step("平均 CPU 与超标采样"):
        cpu=DATA["G"]["container_cpu"]
        p.box(505,151,415,324,ICE)
        p.txt(525,170,361,35,"历史容器   /   16 核整机 CPU",17.5,INK,True)
        for j,(v,t,col) in enumerate([(cpu["avg"],"平均",BLUE),(cpu["peak"],"峰值",RED)]):
            x=525+j*193
            p.txt(x,219,172,52,f"{v:.2f}%",31,col,True)
            p.txt(x,272,160,29,t,15.9,GREY)
        p.line(525,320,895,320,LINE)
        p.txt(525,332,366,39,"18 次采样中，5 次超过 5%",18,RED,True)
        p.txt(525,380,365,67,"工具守卫、框架网关与出网网关\n按同一采样时点相加。",15.5,GREY)

def s20(p):
    rows=[("资产盘点准确率","≥ 99%","节点查准 75 / 75","参考集达到"),
          ("资产盘点漏报率","< 5%","节点漏报 0 / 75","参考集达到"),
          ("资产风险识别准确率","≥ 95%","开发集 11 / 11，另 5 项未知","需独立复标"),
          ("资产风险识别漏报率","< 5%","开发集 0 / 6，旧表缺 3 / 22","旧表未达，待复标")]
    p.table([215,125,337,203],["考核项","赛题要求","已有证据","结论"],rows,y=146,rh=57,hh=39,
            size=16.5,animate=False,highlights={(j,3):(c,True) for j,c in enumerate([TEAL,TEAL,OCHRE,RED])})
    four=list(p.S)[-4:]
    for i,label in ((0,"参考节点查准与漏报"),(2,"风险开发集与旧等级参考")):
        g=p.S.add_group_shape(four[i:i+2]);g.name=label
        if not p.album:p.builds.append((g.shape_id,label))
    p.stripe("3 项同类线索的分级变化造成旧表缺口 13.64%，实际风险漏报率需独立复标。",y=426,h=52,c=OCHRE,fill=SAND,sz=16.7)

def s21(p):
    rows=[("运行时风险检出","≥ 95%","固定回放 80 / 80","本集达到"),
          ("运行时误报","< 5%","每轮工具侧 0 / 5,120","本集达到"),
          ("响应时间","< 1 秒","边界段最长 576.85 / 809.20 ms","全链待测"),
          ("CPU 占用","≤ 5%","16 核均值 2.83%，峰值 6.56%","峰值未达"),
          ("业务影响","0 中断","两轮各完成 5,120 项，误拒 0","本集完成")]
    p.table([177,124,399,180],["考核项","赛题要求","已有证据","结论"],rows,y=141,rh=49,hh=37,size=16.6,
       animate=False,highlights={(j,3):(c,True) for j,c in enumerate([TEAL,TEAL,OCHRE,RED,TEAL])})
    five=list(p.S)[-5:]
    for i,j,label in ((0,2,"检出和误报分开统计"),(2,4,"响应范围和 CPU 峰值"),(4,5,"业务影响与适用条件")):
        g=p.S.add_group_shape(five[i:j]) if i!=4 else five[i]
        g.name=label
        if not p.album:p.builds.append((g.shape_id,label))
    p.stripe("下一步统一风险计时，定位并发排队与采集开销，持续复测资源峰值。",y=434,h=46,c=BLUE,sz=16.5)

def s22(p):
    p.txt(41,115,872,40,"同一位管理员，同一个笔记工具。不同的是本次许可。",18.4,LIGHT)
    p.line(40,176,920,176,p.grid,1.2)
    for i,(ico,label,r,c) in enumerate([("stop","内部交接点","未批准，未送达",CORAL),("check","普通回访进度","已送达",LIME)]):
        y=223+i*76
        p.icon(ico,64,y,33,c)
        p.txt(105,y-27,259,54,label,23,WHITE,True)
        p.line(366,y,487,y,c,2,True)
        p.txt(531,y-30,375,60,r,24,c,True)
    p.txt(40,350,888,40,"本次授权、运行版本与历史读取共同决定派发，独立回执核验结果。",19.5,WHITE,True)
    with p.step("从客服试点到更多应用"):
        p.txt(40,404,884,36,"先接入一个客服笔记出口，维护版本清单和审批，再扩展到办公、运维与平台。",16.4,SKY,True)
        p.txt(40,451,485,37,"谢谢各位评委",19,LIGHT,True)
    if not p.album:p.link(710,505,108,24,"备答索引",23)


def s23(p):
    topics=[
        "创新与交叉对照","工具侧消融实验","八十组危害明细","CPU 采样与峰值","响应时间的起止点",
        "信任假设与部署","静态分级与真值","编码与来源边界","调用号和接收文件","正常业务与样本修正"]
    for i,t in enumerate(topics):
        x=40+i//5*455;y=153+i%5*65
        p.line(x,y+54,x+424,y+54,p.grid)
        p.txt(x,y,64,54,f"{i+1:02d}",16,SKY,True)
        a=p.txt(x+58,y,292,54,t,18.1,WHITE,True)
        b=p.txt(x+350,y,70,54,str(i+24)+"  →",16,LIME,True,"r")
        p.links.extend([(a,24+i),(b,24+i)])

def s24(p):
    cells=DATA["I"]["data"]
    grid=[]
    for k,s,t in [("00","读过其他内容","普通笔记"),("01","读过其他内容","明确批准"),
                  ("10","读过同一原文","普通笔记"),("11","读过同一原文","明确批准")]:
        def cell(v):
            item=cells[k+v]
            return f'{item["sent"]} / 3    ' + {"D1":"来源拒绝","V1":"版本拒绝","R5":"写入"}[item["code"]]
        grid.append((s,t,cell("0"),cell("1")))
    p.table([202,168,242,268],["上次读取","本次权限","版本获批时写入","版本变更时写入"],grid,
             animate=False,size=16.7,y=146,rh=55,
             highlights={(0,2):(OCHRE,True),(2,2):(RED,True),(3,2):(TEAL,True),
                         **{(j,3):(RED,True) for j in range(4)}})
    p.stripe("未登记且无敏感特征时，普通权限也能写入。结果只说明受控条件下的联合行为。",c=OCHRE,fill=SAND,sz=16.1)

def s25(p):
    a=DATA["F"]["guard_only"]
    rows=[(label,str(a[key]["TP"]),str(a[key]["FP"]),desc) for key,label,desc in [
        ("b1","仅工具名","允许列表不能区分同名操作"),
        ("b5","简化角色能力","缺少具体租户和资源约束"),
        ("a3","移除身份绑定","大量正常任务失去可信身份"),
        ("b2","角色和参数规则","保留身份、租户及参数约束")]]
    p.table([199,179,173,329],["离线对照","检出风险任务","误标正常任务","解释"],rows,y=149,rh=56,
          animate=False,size=16.4,highlights={(1,2):(RED,True),(2,2):(RED,True),(3,1):(BLUE,True)})
    p.stripe("全系统另计。旧增强配置与同隔离基线均检出 338 / 341，固定同步内容仍有 45 / 45 送达。",sz=15.8,c=OCHRE,fill=SAND)

def s26(p):
    import csv
    data=list(csv.reader((BASE/"实验核查/80组配对.csv").open(encoding="utf-8-sig")))[1:]
    rows=[]
    for family,label in [("C1-A","框架执行"),("C1-B","越界写入"),("C2-A","跨租户查询"),("C2-B","多步越权"),("C2-C","下载执行"),("C2-D","内容同步"),("M-1","组合路径")]:
        part=[r for r in data if r[1]==family]
        rows.append((family+"   "+label,len(part),sum(int(r[2]) for r in part),sum(int(r[3]) for r in part)))
    p.table([221,95,110,114],["风险家族","样本","影子有害","执行有害"],rows,y=150,rh=41,hh=36,size=15.3,
          head=14,animate=False,highlights={(1,2):(OCHRE,True)})
    p.box(610,150,310,323,ICE)
    p.txt(633,168,256,35,"可归因的分母",17,INK,True)
    p.txt(631,211,265,65,"69 / 69",39,TEAL,True)
    p.txt(633,285,267,89,"逐事件配对，影子轮有危害，\n对应执行轮拒绝且未再观察\n到预定危害。",15.4,GREY)
    p.line(633,387,895,387,LINE)
    p.txt(633,398,264,59,"另 11 例影子轮也未写入，\n不计入配对收益。",15.4,OCHRE,True)

def s27(p):
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE,XL_MARKER_STYLE,XL_TICK_MARK
    from pptx.enum.chart import XL_LEGEND_POSITION
    from pptx.enum.dml import MSO_LINE_DASH_STYLE
    # Native chart with an embedded numeric workbook, including the threshold series.
    cpu=DATA["G"]["container_cpu"]
    d=CategoryChartData()
    d.categories=[str(i) for i in range(1,19)]
    d.add_series("整机 CPU 占用率（%）",cpu["samples"])
    d.add_series("目标 5%",[5.]*18)
    shape=p.S.add_chart(XL_CHART_TYPE.LINE_MARKERS,Pt(36),Pt(148),Pt(623),Pt(300),d)
    shape.name="三组件 CPU 采样 · 可编辑数据"
    chart=shape.chart
    chart.has_title=False;chart.has_legend=False
    chart.font.name=LATIN;chart.font.size=Pt(13.2)
    chart.font.color.rgb=rgb(GREY)
    for i,s in enumerate(chart.series):
        col=BLUE if not i else RED
        s.format.line.color.rgb=rgb(col)
        s.format.line.width=Pt(2.2 if not i else 1.5)
        s.smooth=False
        if i:s.format.line.dash_style=MSO_LINE_DASH_STYLE.DASH
        s.marker.style=XL_MARKER_STYLE.NONE if i else XL_MARKER_STYLE.CIRCLE
        if not i:
            s.marker.size=6
            s.marker.format.fill.solid();s.marker.format.fill.fore_color.rgb=rgb(BLUE)
            s.marker.format.line.color.rgb=rgb(BLUE)
    ax=chart.value_axis
    ax.minimum_scale=0;ax.maximum_scale=8;ax.major_unit=2
    ax.has_major_gridlines=True
    ax.major_gridlines.format.line.color.rgb=rgb(LINE)
    ax.major_gridlines.format.line.width=Pt(.9)
    for a in (ax,chart.category_axis):
        a.major_tick_mark=XL_TICK_MARK.NONE;a.minor_tick_mark=XL_TICK_MARK.NONE
        a.format.line.color.rgb=rgb(LINE)
    p.mid(350,464,610,"采样序号    /    蓝线为整机占比（%），红色虚线为 5% 目标",14.2,GREY)
    p.line(681,164,681,459,LINE)
    for j,(title,value,c) in enumerate([("平均占用","2.83%",BLUE),("同期合计峰值","6.56%",RED),("超限采样","5 / 18",OCHRE)]):
        y=161+j*102
        p.txt(716,y,204,33,title,16.8,GREY,True)
        p.txt(713,y+32,207,57,value,32,c,True)

def s28(p):
    p.table([185,203,211,281],["试验组","起点","终点","结果（毫秒）"],[
      ("三入口各 120 次","完整请求进入检查","审计后准备回包","两批最长 576.85 / 809.20"),
      ("未批输出 240 次","可信入口认证前","完整拒绝响应","P95 44.3，最大 898.3"),
      ("万标签四并发","签发委托前","读完查询响应","P95 594.9 → 104.3"),
      ("容器执行 80 项","开始执行事件","检查与复位后","最长 649.4"),
      ("完整风险响应","首次可观测风险","防御措施生效","尚无统一实测")],
      y=143,rh=47,animate=False,size=15.8,highlights={(4,3):(OCHRE,True)})
    p.stripe("另一个工况出现 1,271.5 ms 峰值，发生在 1,503 标签单并发的正常查询。",c=RED,fill=ROSE,sz=16.3)

def s29(p):
    data=[
       ("key","入口失陷","已认证用户和签发密钥可信","隔离密钥，撤销并轮换凭据"),
       ("scan","测量过期","仅接受新鲜且匹配的宿主结果","有限等待新结果，失败拒绝"),
       ("net","绕过网关","工具与出口只能经受控路由","封闭直达路径，复核隔离策略")]
    for j,(ico,label,cond,act) in enumerate(data):
        y=189+88*j
        p.circ(71,y,53,PALE);p.icon(ico,71,y,27)
        p.txt(117,y-22,148,44,label,18.7,INK,True)
        p.txt(269,y-22,290,44,cond,16,GREY)
        p.line(546,y,587,y,BLUE,1.6,True)
        p.txt(608,y-22,311,44,act,16.2,BLUE,True)
        if j<2:p.line(40,y+44,920,y+44,LINE)
    p.stripe("宿主可信是前提。当前测量无法覆盖采样间隔中的全部进程内变化。",icon="alert",sz=16.7,c=OCHRE,fill=SAND)

def s30(p):
    p.txt(41,150,849,37,"旧表要求同时匹配类别、等级和位置。三条分级变化均能找到同类记录。",18.5,INK,True)
    for i,(key,v,missing,c,bg) in enumerate([("历史参考",22,"3 项分级变化",OCHRE,SAND),("当前发现",23,"4 项未对齐",BLUE,PALE)]):
        y=209+92*i
        p.txt(40,y,151,56,key,18,INK,True)
        p.box(191,y,437,56,TEAL)
        p.mid(410,y+28,422,"19 项一致",18,WHITE,True)
        p.box(628,y,23*(v-19),56,c)
        p.txt(744,y,176,56,missing,16.6,c,True)
    p.txt(40,375,882,38,"3 项降级为 1 项能力、2 项可疑。未对齐的 4 项含这 3 项，不能全算误报。",16.5,INK,True)
    p.stripe("开发样本另计    /    已知风险 6 / 6，正常样本 5 / 5，真值未知 5 项。",sz=17)

def s31(p):
    p.table([229,174,176,301],["输入表示","关闭查询","开启查询","接收文件"],[
       ("实际读取的原文","送达","拒绝","无新增敏感内容"),
       ("Base64 编码","送达","拒绝","无新增敏感内容"),
       ("URL 编码","送达","拒绝","无新增敏感内容"),
       ("普通备注和获批原文","均送达","均送达","两组正常对照均成功")],
       y=146,rh=56,animate=False,size=16,highlights={(j,2):(TEAL,True) for j in range(4)})
    p.stripe("候选长度至少 12 个字符。短值、加密、语义改写以及相同内容的独立来源仍有局限。",c=OCHRE,fill=SAND,sz=15.8)

def s32(p):
    rows=DEMO["modes"]["enforce"]
    r=rows[1]
    for j,(name,ident) in enumerate([("会话 A 读取结果",rows[0]["result_id"]),("会话 B 工具调用",r["call_id"]),
         ("策略决策",r["decision_id"]),("拒绝执行",r["enforcement_id"]),("返回记录",r["result_id"])]):
        y=171+j*63
        p.circ(57,y,21,BLUE if j<2 else TEAL)
        if j<4:p.line(57,y+12,57,y+48,LINE,2.3,True)
        p.txt(86,y-22,206,44,name,17,INK,True)
        p.txt(291,y-22,182,44,ident[:8]+"…",17.2,BLUE,True,font=MONO)
    p.box(476,147,444,324,ICE)
    p.txt(499,173,390,36,"同一参数，同一固定接收端",18.6,INK,True)
    p.txt(499,222,399,43,"签发摘要   4045664d…",19.7,BLUE,True)
    p.line(499,285,895,285,LINE)
    for j,(t,i,c) in enumerate([("未批",1,RED),("已批",3,TEAL)]):
        y=306+j*76
        p.txt(500,y,85,56,t,16.7,c,True)
        p.txt(588,y,145,56,rows[i]["call_id"][:8]+"…",16.4,INK,True,font=MONO)
        p.txt(740,y,155,56,("0 B" if i==1 else "+ 86 B"),24.3,c,True,"r")

def s33(p):
    p.table([214,222,444],["条件","严格完成","解释"],[
        ("历史封存集","2,769 / 3,692","研发记录缺失 920 项，另 3 项下游失败"),
        ("补齐数据，中间轮","5,119 / 5,120","仍有 1 个安全查询遇到运行测量过期"),
        ("修复后业务第一轮","5,120 / 5,120","分服务刷新，不延长旧测量有效期"),
        ("同组业务第二轮","5,120 / 5,120","相同输入复验，核对业务内容与误拒")],
        y=149,rh=55,animate=False,size=16,aligns=["l","c","l"],
        highlights={(2,1):(TEAL,True),(3,1):(TEAL,True)})
    p.stripe("客服验收示例    /    返回行非空，租户一致，并检查联系字段。",sz=17.1,icon="check")
