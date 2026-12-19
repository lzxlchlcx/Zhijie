"""Editable widescreen PowerPoint primitives. Dimensions are points on a 960 x 540 canvas."""
import json
import re
from contextlib import contextmanager
from pathlib import Path
from lxml import etree as ET
from pptx import Presentation
from pptx.util import Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN, MSO_AUTO_SIZE
from pptx.oxml.xmlchemy import OxmlElement
from pptx.oxml.ns import qn

BASE = Path(__file__).resolve().parents[1]
ART = BASE / "图示素材"
DATA = json.loads((BASE / "实验核查/核查汇总.json").read_text())
DEMO = json.loads((BASE / "实验核查/交班回执.json").read_text())
W, H = 960, 540
NAVY, DEEP, INK = "0B2247", "071C3B", "0C264D"
BLUE, PALE, ICE, SKY = "1058CF", "E7F0FF", "F4F8FE", "71C8FC"
TEAL, MINT, LIME = "007760", "E1F6F0", "55E0C0"
RED, ROSE, CORAL = "BC3141", "FFECEE", "FF9983"
OCHRE, SAND = "96520C", "FFF1D9"
WHITE, GREY, LINE, CLOUD, LIGHT = "FFFFFF", "445F7E", "D4E1F0", "F9FBFF", "B6CFEE"
BASEFONT = "Microsoft YaHei"
LATIN = "Arial"
NUM = "Arial"
MONO = "Consolas"
MAIN = 22
SECTIONS = ['应用场景','安全挑战','总体方案','核心技术','防御演示','实验验证','指标对照','结论与应用','备答']
SECS = [20,40,40,50,52,38,35,45,45,60,40,45,35,45,40,35,30,30,25,40,50,30]
PHASES = [0,0,1,1,2,2,3,3,3,3,3,3,4,4,4,5,5,5,5,6,6,7]
assert len(SECS) == MAIN and sum(SECS)==870
ICON = {
 'person':'M7 8 C7 1 17 1 17 8 C17 14 7 14 7 8 Z M3 22 C3 12 21 12 21 22',
 'bot':'M12 2 L12 6 M10 2 L14 2 M6 6 L18 6 Q21 6 21 9 L21 18 Q21 21 18 21 L6 21 Q3 21 3 18 L3 9 Q3 6 6 6 Z M8 11 L8 13 M16 11 L16 13 M9 17 L15 17 M1 12 L3 12 M21 12 L23 12',
 'book':'M6 3 L20 3 L20 21 L6 21 Q2 21 4 17 L20 17 M4 18 L4 5 Q4 3 6 3 M8 8 L16 8 M8 12 L12 12',
 'note':'M4 2 L20 2 L20 16 L15 22 L4 22 Z M15 22 L15 16 L20 16 M8 7 L16 7 M8 11 L13 11',
 'data':'M3 6 C3 1 21 1 21 6 C21 11 3 11 3 6 Z M3 6 L3 18 C3 23 21 23 21 18 L21 6 M3 12 C3 17 21 17 21 12',
 'cube':'M12 2 L22 7 L22 17 L12 22 L2 17 L2 7 Z M2 7 L12 12 L22 7 M12 12 L12 22 M7 4.5 L17 9.5',
 'shield':'M12 2 L21 6 L21 12 Q21 19 12 22 Q3 19 3 12 L3 6 Z M8 12 L11 15 L16 9',
 'key':'M9 15 C1 15 0 3 8 3 C13 3 16 7 14 11 L22 19 L19 22 L16 19 L15 20 L12 17 L13 16 L11 14 Z M7 8 L8 8',
 'lock':'M5 10 L19 10 L19 21 L5 21 Z M8 10 L8 6 C8 1 16 1 16 6 L16 10 M12 14 L12 17',
 'route':'M7 5 C7 2 3 2 3 5 C3 8 7 8 7 5 M17 19 C17 16 21 16 21 19 C21 22 17 22 17 19 M7 5 L16 5 C21 5 21 12 16 12 L8 12 C3 12 3 19 8 19 L17 19',
 'scan':'M2 8 L2 3 L7 3 M17 3 L22 3 L22 8 M2 16 L2 21 L7 21 M17 21 L22 21 L22 16 M3 12 L21 12 M8 7 L16 7 M8 17 L16 17',
 'net':'M22 12 C22 25 2 25 2 12 C2 -1 22 -1 22 12 Z M12 2 C6 7 6 17 12 22 C18 17 18 7 12 2 M2 12 L22 12',
 'screen':'M2 3 L22 3 L22 17 L2 17 Z M12 17 L12 21 M7 21 L17 21 M9 7 L6 10 L9 13 M15 7 L18 10 L15 13',
 'check':'M3 13 L9 19 L21 5',
 'stop':'M8 2 L16 2 L22 8 L22 16 L16 22 L8 22 L2 16 L2 8 Z M7 12 L17 12',
 'send':'M2 11 L22 3 L15 22 L11 14 Z M11 14 L22 3',
 'search':'M17 10 C17 20 2 20 2 10 C2 0 17 0 17 10 Z M15 15 L22 22 M6 10 L9 13 L13 8',
 'flag':'M5 22 L5 3 M5 4 Q10 1 14 4 Q17 6 21 4 L21 14 Q17 16 14 14 Q10 11 5 14',
 'stack':'M12 2 L23 8 L12 14 L1 8 Z M2 13 L12 18 L22 13 M2 17 L12 22 L22 17',
 'alert':'M12 2 L23 21 L1 21 Z M12 9 L12 14 M12 17 L12 17.5',
 'folder':'M2 5 L10 5 L13 8 L22 8 L22 20 L2 20 Z M2 11 L22 11',
 'bars':'M3 2 L3 21 L22 21 M8 17 L8 12 M13 17 L13 5 M18 17 L18 9',
}

def rgb(c):
    return RGBColor.from_string(c)

def xml(tag, **attrs):
    e=OxmlElement(tag)
    for k,v in attrs.items(): e.set(k,str(v))
    return e

def mmss(sec):
    return f"{sec//60:02d}:{sec%60:02d}"

def fresh():
    deck=Presentation()
    deck.slide_width, deck.slide_height=Pt(W),Pt(H)
    p=deck.core_properties
    p.title="知界 · 通用 AI Agent 安全风险检测与执行防御系统"
    p.author="知界"
    p.last_modified_by="知界"
    p.subject="中国研究生网络安全创新大赛全国总决赛答辩"
    p.keywords="智能体安全, 精确任务授权, 跨会话来源, 现场核验"
    p.comments=""
    return deck


def setfill(s, color):
    if color:
        s.fill.solid()
        s.fill.fore_color.rgb=rgb(color)
    else:s.fill.background()

def stroke(s,color,sw):
    if color:
        s.line.color.rgb=rgb(color)
        s.line.width=Pt(sw)
    else:s.line.fill.background()


class Page:
    def __init__(self, deck, num, meta, *, album=False):
        self.num,self.meta,self.album=num,meta,album
        self.slide=deck.slides.add_slide(deck.slide_layouts[6])
        self.S=self.slide.shapes
        # Impress resolves backward hyperlinks as localized default slide names.
        # Keep backward destinations unnamed. Visible page titles stay editable.
        if num not in (22,23):
            self.slide._element.cSld.set("name",meta["title"])
        self.phase=PHASES[num-1] if num<=MAIN else 8
        self.dark=num in (1,3,10,14,16,22,23)
        self.ink=WHITE if self.dark else INK
        self.muted=LIGHT if self.dark else GREY
        self.accent=SKY if self.dark else BLUE
        self.grid="355780" if self.dark else LINE
        self.builds=[]
        self.links=[]
        self.boxes=[]
        self.canvas(DEEP if self.dark else WHITE)
        if num!=1:
            self.header()
        if num>MAIN and not album:
            self.slide._element.set("show","0")

    def canvas(self,c):
        bg=self.slide.background.fill
        bg.solid();bg.fore_color.rgb=rgb(c)

    def box(self,x,y,w,h,c=None,edge=None,sw=1,name="色块",kind=MSO_SHAPE.RECTANGLE):
        s=self.S.add_shape(kind,Pt(x),Pt(y),Pt(w),Pt(h))
        s.name=name
        setfill(s,c)
        stroke(s,edge,sw)
        # Theme shadows are deliberately absent in the delivered deck.
        for style in list(s._element.findall(qn("p:style"))):s._element.remove(style)
        s.shadow.inherit=False
        return s

    def circ(self,x,y,d,c,edge=None,sw=1,name="节点"):
        return self.box(x-d/2,y-d/2,d,d,c,edge,sw,name,MSO_SHAPE.OVAL)

    def line(self,x,y,x2,y2,c=None,sw=1.2,arrow=False,dash=False,name="连接线"):
        s=self.S.add_connector(MSO_CONNECTOR.STRAIGHT,Pt(x),Pt(y),Pt(x2),Pt(y2))
        s.name=name
        for style in list(s._element.findall(qn("p:style"))):s._element.remove(style)
        s.shadow.inherit=False
        stroke(s,c or self.grid,sw)
        ln=s._element.spPr.get_or_add_ln()
        if dash:ln.append(xml("a:prstDash",val="dash"))
        if arrow:ln.append(xml("a:tailEnd",type="triangle",w="med",len="med"))
        return s

    def path(self,x,y,w,h,commands,c,sw=1.6,fill=None,name="矢量图标",scale=24):
        s=self.box(x,y,w,h,fill,c,sw,name)
        prop=s._element.spPr
        original=prop.find(qn("a:prstGeom"))
        g=xml("a:custGeom")
        prop.replace(original,g)
        for tag in ["avLst","gdLst","ahLst","cxnLst"]:g.append(xml("a:"+tag))
        g.append(xml("a:rect",l="l",t="t",r="r",b="b"))
        lst=xml("a:pathLst")
        g.append(lst)
        seq=xml("a:path",w=scale*100,h=scale*100,fill="norm" if fill else "none",stroke="1" if c else "0")
        lst.append(seq)
        it=iter(re.findall(r"[MLQCZ]|-?[0-9.]+",commands))
        for op in it:
            e=xml("a:"+{"M":"moveTo","L":"lnTo","Q":"quadBezTo","C":"cubicBezTo","Z":"close"}[op])
            for _ in range({"M":1,"L":1,"Q":2,"C":3,"Z":0}[op]):
                e.append(xml("a:pt",x=round(float(next(it))*100),y=round(float(next(it))*100)))
            seq.append(e)
        ln=prop.get_or_add_ln()
        ln.set("cap","rnd")
        ln.append(xml("a:round"))
        return s

    def icon(self,name,x,y,size,c=None,weight=None):
        return self.path(x-size/2,y-size/2,size,size,ICON[name],c or self.accent,
                         weight or max(1.5,size*.067),name="图标 · "+name)

    def txt(self,x,y,w,h,s,sz=18,c=None,b=False,align="l",font=LATIN,*,name="",spacing=0):
        s=str(s)
        assert x>=-.1 and y>=-.1 and x+w<960.2 and y+h<540.2, (self.num,s,x+w,y+h)
        color=c or self.ink
        obj=self.S.add_textbox(Pt(x),Pt(y),Pt(w),Pt(h))
        obj.name=name or (s[:25].replace("\n"," ") or "文本")
        tf=obj.text_frame
        tf.clear()
        tf.word_wrap=False
        tf.auto_size=MSO_AUTO_SIZE.NONE
        tf.vertical_anchor=MSO_ANCHOR.MIDDLE
        tf.margin_left=tf.margin_right=tf.margin_top=tf.margin_bottom=0
        for i,part in enumerate(s.split("\n")):
            p=tf.add_paragraph() if i else tf.paragraphs[0]
            p.alignment={"c":PP_ALIGN.CENTER,"l":PP_ALIGN.LEFT,"r":PP_ALIGN.RIGHT}[align]
            p.space_before=p.space_after=Pt(0)
            p.line_spacing=1.0
            run=p.add_run();run.text=part
            f=run.font;f.name=font;f.size=Pt(sz);f.color.rgb=rgb(color);f.bold=b
            rp=run._r.get_or_add_rPr();rp.set("lang","zh-CN");rp.set("altLang","en-US")
            rp.set("spc",str(round(spacing*100)))
            rp.append(xml("a:ea",typeface=BASEFONT))
            rp.append(xml("a:cs",typeface=font))
        self.boxes.append([s,x,y,w,h,sz,color,align,obj.shape_id])
        return obj

    def mid(self,x,y,w,s,sz=18,c=None,b=False,h=29,font=LATIN):
        return self.txt(x-w/2,y-h/2,w,h,s,sz,c,b,"c",font)

    @contextmanager
    def group(self,name,build=False):
        n=len(self.S)
        yield
        shapes=list(self.S)[n:]
        if not shapes:raise ValueError(name)
        g=self.S.add_group_shape(shapes) if len(shapes)>1 else shapes[0]
        g.name=name
        if build and not self.album:
            self.builds.append((g.shape_id,name))

    def step(self,name):
        return self.group(name,True)

    def picture(self,f,x,y,w,h,crop=None,name="图片"):
        s=self.S.add_picture(str(ART/f),Pt(x),Pt(y),Pt(w),Pt(h))
        s.name=name
        if crop:
            s.crop_left,s.crop_top,s.crop_right,s.crop_bottom=crop
        return s

    def logo(self,x,y,w=68):
        return self.picture("赛事页眉原图.png",x,y,w,w*60/180,(.012,.085,.712,.495),"赛事原图 · 华为标识")

    def header(self):
        n=self.num
        with self.group("赛事页眉及章节"):
            self.box(0,0,W,3,BLUE if not self.dark else SKY)
            self.logo(38,13,60)
            self.txt(109,11,420,24,'“华为杯”第五届网络安全创新大赛',12.3,self.muted,True)
            if n<=MAIN:
                self.txt(594,11,327,24,f"0{self.phase+1}     /     {SECTIONS[self.phase]}",13,self.accent,True,"r")
            else:
                self.txt(560,11,361,24,("备答索引" if n==23 else f"备答    /    {n-23:02d}"),13,self.accent,True,"r")
        title=self.meta["title"]
        self.txt(38,49,888,46,title,28.5 if len(title)<26 else 26.2,self.ink,True)
        if self.meta["lead"]:
            self.txt(40,100,882,29,self.meta["lead"],16.3,self.muted)
        if n<=MAIN:
            with self.group("页码与进度"):
                self.line(40,500,920,500,self.grid,.9)
                self.line(40,500,40+880*n/MAIN,500,self.accent,2)
                self.txt(40,504,735,26,self.meta["foot"],12,self.muted)
                self.txt(833,504,87,26,f"{n:02d}   /   {MAIN}",13,self.muted,True,"r")
        else:
            self.line(40,500,920,500,self.grid,.9)
            self.txt(40,504,665,26,self.meta["foot"],12,self.muted)
            self.link(719,505,98,24,"返回索引" if n>23 else "返回主讲",23 if n>23 else 22)
            self.txt(833,504,87,26,f"{n:02d}   /   33",13,self.muted,True,"r")

    def link(self,x,y,w,h,s,target):
        shape=self.txt(x,y,w,h,s,12.4,self.accent,True,"c")
        self.links.append((shape,target))

    def stripe(self,text,*,y=428,h=49,c=None,fill=None,sz=18,icon=None):
        c=c or self.accent
        self.box(40,y,880,h,fill or ("133661" if self.dark else ICE))
        self.box(40,y,4,h,c)
        if icon:self.icon(icon,70,y+h/2,23,c)
        self.txt(94 if icon else 60,y,798 if icon else 838,h,text,sz,c,True)

    def chip(self,x,y,w,h,label,c=BLUE,bg=PALE,sz=15):
        self.box(x,y,w,h,bg)
        return self.mid(x+w/2,y+h/2,w-5,label,sz,c,True,h=h)

    def station(self,x,y,label,ico,sub=None,c=None,bg=None,r=30,w=165,sz=18):
        self.circ(x,y,r*2,bg or (PALE if not self.dark else "133D73"))
        self.icon(ico,x,y,r*1.02,c)
        self.mid(x,y+r+23,w,label,sz,self.ink,True)
        if sub:self.mid(x,y+r+50,w,sub,14,self.muted)


    def table(self,widths,heads,rows,*,x=40,y=155,rh=54,hh=38,size=16,head=14.7,animate=True,
              row_names=None,highlights=None,aligns=None):
        cols=[x+sum(widths[:i]) for i in range(len(widths))]
        aligns=aligns or (["l"]+["c"]*(len(widths)-1))
        with self.group("对照表 · 表头"):
            self.box(x,y,sum(widths),hh,NAVY if not self.dark else "1E497A")
            for i,(a,w,s) in enumerate(zip(cols,widths,heads)):
                self.txt(a+9,y,w-18,hh,s,head,WHITE,True,aligns[i])
        for j,cells in enumerate(rows):
            top=y+hh+rh*j
            with self.group((row_names or [str(r[0]) for r in rows])[j],animate):
                self.box(x,top,sum(widths),rh,WHITE if not j%2 else ICE)
                for i,(a,w,s) in enumerate(zip(cols,widths,cells)):
                    color,weight=(highlights or {}).get((j,i),(INK if not i else GREY,not i))
                    self.txt(a+9,top,w-18,rh,s,size,color,weight,aligns[i])
                self.line(x,top+rh,x+sum(widths),top+rh,LINE,.85)

    def finish(self):
        if self.album:return
        meta=self.meta
        if len(meta["cues"])!=len(self.builds):
            raise ValueError((self.num,self.builds,meta["cues"]))
        n=self.num
        t=sum(SECS[:n-1])
        timing=(f"主讲 {n:02d}　{mmss(t)}–{mmss(t+SECS[n-1])}　共 {SECS[n-1]} 秒（含点击、停顿与翻页）"
                if n<=MAIN else f"备答　按提问选用，约 {meta['budget']} 秒，不占主讲时间")
        notes=[timing,"核心观点　"+meta["point"],"画面　"+meta["layout"],"",meta["intro"]]
        for j,(sec,line) in enumerate(meta["cues"]):
            notes.append(f"【点击 {j+1}　页内 {sec} 秒｜{self.builds[j][1]}】{line}")
        notes+=["","衔接　"+meta["next"]]
        if meta.get("live"):notes+=["现场替代　"+meta["live"]]
        notes+=["核查　"+meta["source"]]
        meta["notes"]=notes
        meta["timeline"]=[{"time":s,"shape_id":i,"name":nm}
                          for (s,_),(i,nm) in zip(meta["cues"],self.builds,strict=True)]
        meta["time"]=timing
        self.slide.notes_slide.notes_text_frame.text="\n".join(notes)
        if self.builds:
            self.slide._element.append(timeline(self.builds))


def timeline(builds):
    """PowerPoint main sequence, one named native entrance group per click."""
    ids=iter(range(1,20000))
    def sub(p,tag,**kw):
        o=xml("p:"+tag,**kw);p.append(o);return o
    def ctn(node,**attrs):
        return sub(node,"cTn",id=next(ids),**attrs)
    def condition(node,delay=0):
        sub(sub(node,"stCondLst"),"cond",delay=delay)
    def target(node,identifier):
        sub(sub(node,"tgtEl"),"spTgt",spid=identifier)
    tag=xml("p:timing")
    root=ctn(sub(sub(tag,"tnLst"),"par"),dur="indefinite",restart="never",nodeType="tmRoot")
    seq=sub(sub(root,"childTnLst"),"seq",concurrent="1",nextAc="seek")
    primary=ctn(seq,dur="indefinite",nodeType="mainSeq")
    listing=sub(primary,"childTnLst")
    for ident,name in builds:
        # An indefinite start on the outer parallel node marks a manual advance.
        wait=ctn(sub(listing,"par"),fill="hold")
        condition(wait,"indefinite")
        start=ctn(sub(sub(wait,"childTnLst"),"par"),fill="hold")
        condition(start)
        effect=ctn(sub(sub(start,"childTnLst"),"par"),presetID="10",presetClass="entr",presetSubtype="0",
                   fill="hold",nodeType="clickEffect",grpId="0")
        condition(effect)
        child=sub(effect,"childTnLst")
        visible=sub(child,"set")
        bhvr=sub(visible,"cBhvr")
        condition(ctn(bhvr,dur="1",fill="hold"))
        target(bhvr,ident)
        sub(sub(bhvr,"attrNameLst"),"attrName").text="style.visibility"
        sub(sub(visible,"to"),"strVal",val="visible")
        fade=sub(child,"animEffect",transition="in",filter="fade")
        behavior=sub(fade,"cBhvr")
        ctn(behavior,dur="360")
        target(behavior,ident)
    for tagname,evt in (("prevCondLst","onPrev"),("nextCondLst","onNext")):
        cond=sub(sub(seq,tagname),"cond",evt=evt,delay="0")
        sub(sub(cond,"tgtEl"),"sldTgt")
    bl=sub(tag,"bldLst")
    for ident,_ in builds:sub(bl,"bldP",spid=ident,grpId="0")
    return tag
