"""Publish a clean Git snapshot to two local, self-contained offline ZIPs.

The full bundle carries only selected defensive runtime sources. The field
kit is for a speaker, with no server, original materials, or source code.
"""
import argparse
import hashlib
from pathlib import Path
import subprocess
import time
import zipfile
from tempfile import TemporaryDirectory

BASE=Path(__file__).resolve().parents[1]
ROOT=BASE.parent
NAME="知界-全国总决赛答辩"
FIELD=[NAME+".pptx", NAME+".pdf", "知界-离线交班演示.html",
       "答辩手册/15分钟答辩讲稿.pdf","答辩手册/评委问答.pdf","答辩手册/报告指标补充说明.pdf"]
HANDOUT="""知界 · 全国总决赛现场版

先将所有文件解压至本机。默认用 PowerPoint 放映《知界-全国总决赛答辩》。
共 22 页主讲，11 页隐藏备答。目标 14 分 30 秒。第 22 页停在致谢处。
问答时点第 22 页右下的「备答索引」，第 23 页点题目或右侧页码进入证据页。
如办公软件不兼容，使用同名 PDF，按页码或书签跳转。PDF 会显示完整图示。

只放 PPT 就能讲完全程。若展示工作台，请提前在浏览器打开「知界-离线交班演示.html」。
08:30 进入第 13 页即切换到浏览器，说明真实守卫、合成工具、固定候选动作、归档回放。
08:42 按 R、空格，等待自动走完七步。空格暂停或继续。方向键前后步进。
09:10 点击「查验记录」看调用号及接收增量。按 Esc 关掉记录。
09:30 在最后一步按 2、3 切换普通进度、批准原文。09:50 按 4、5 看版本变更和恢复。
10:10 按 1 复位，讲完后回放映窗口。点第 13 页的「演示后到 16 页」，10:30 开始第 16 页。
不要重复讲 13–15 页。如演示失焦，直接用第 14 页看 86 B 和 0 B 的对照。
轻量包仅供现场展示。整包另有交互式计时排练、实验明细、演示系统及制作源文件。
向评委提供完整作品报告或检测结果报告时，请同时附上《报告指标补充说明》。
"""
def git(*args):
    return subprocess.check_output(["git","-C",str(ROOT),*args])


def sources():
    allowed={".pptx",".pdf",".html",".py",".css",".js",".md",".csv",".json",".jsonl",".png",".docx",".txt",".cs",".csproj"}
    runtime={"deploy/trusted_entry.py","deploy/runtime_observer.py"}
    scope=[BASE.name,"defender",*sorted(runtime)]
    changed=git("diff","--name-only","HEAD","--",*scope)
    if changed:
        raise RuntimeError("打包范围内存在与本地提交不同的文件，请先检查 git diff。")
    files={}
    for raw in git("ls-files","-z","--",*scope).split(b"\0"):
        if not raw:continue
        key=raw.decode()
        p=Path(key)
        if any(part.startswith((".","~$")) for part in p.parts):continue
        if p.parts[0]==BASE.name:
            if p.suffix not in allowed:raise ValueError(key)
            name=p.relative_to(BASE.name).as_posix()
        elif key in runtime or (p.parts[0]=="defender" and
                               (p.suffix==".py" or key.startswith("defender/schemas/") and key.endswith(".schema.json"))):
            name="演示系统/runtime/"+key
        else:
            continue
        src=ROOT/p
        if src.is_symlink() or not src.is_file() or not src.resolve().is_relative_to(ROOT):
            raise ValueError(key)
        files[name]=src.read_bytes()
    for k in FIELD+["演示系统/runtime/defender/guard/__init__.py","制作源文件/portable_audit.py",
                    "演示系统/runtime/deploy/trusted_entry.py","答辩手册/计时排练.html"]:
        if k not in files:raise FileNotFoundError(k)
    originals=ROOT/"交付文件"
    sums={s.split("  ",1)[1]:s[:64] for s in (originals/"SHA256SUMS.txt").read_text().splitlines()}
    for name in ("完整作品报告.docx","检测结果报告.docx","工具源代码技术说明书.docx"):
        raw=(originals/name).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=sums[name]:
            raise ValueError("旧报告发生变化，请先核实 "+name)
        files["报告配套/"+name]=raw
    files["报告配套/00-报告指标补充说明.pdf"]=files["答辩手册/报告指标补充说明.pdf"]
    return files


def write(destination, label, files, date):
    result=destination/("知界-"+label+".zip")
    body=dict(files)
    body["SHA256SUMS.txt"]="".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n"
                             for name,data in sorted(body.items())).encode("utf-8")
    prefix="决赛答辩" if label=="全国总决赛整包" else "知界现场版"
    with TemporaryDirectory(dir=destination) as temp:
        target=Path(temp)/result.name
        with zipfile.ZipFile(target,"w") as z:
            for name,data in sorted(body.items()):
                info=zipfile.ZipInfo(prefix+"/"+name,date_time=date)
                info.create_system=3
                info.external_attr=0o100644 << 16
                z.writestr(info,data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=7)
        with zipfile.ZipFile(target) as z:
            if z.testzip() or len(z.namelist())!=len(body):raise IOError(result)
        target.replace(result)
    print(result.name, len(body), "files", result.stat().st_size, "bytes", hashlib.sha256(result.read_bytes()).hexdigest())


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,default=BASE)
    args=parser.parse_args()
    args.out.mkdir(exist_ok=True,parents=True)
    commit=git("rev-parse","HEAD").decode().strip()
    stamp=int(git("show","-s","--format=%ct","HEAD"))
    date=time.gmtime(stamp)[:6]
    full=sources()
    brief={k:full[k] for k in FIELD}
    for view in [full,brief]:
        view["00-现场打开.txt"]=("\ufeff"+HANDOUT+"\n本地版本 "+commit+"\n").replace("\n","\r\n").encode()
    write(args.out,"全国总决赛整包",full,date)
    write(args.out,"现场轻量包",brief,date)


if __name__=="__main__":
    main()
