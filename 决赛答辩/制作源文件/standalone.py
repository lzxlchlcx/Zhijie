"""Create the one-file, no-server version of the experiment reader."""
from pathlib import Path
base=Path(__file__).resolve().parents[1]
demo=base/"演示系统"
doc=(demo/"index.html").read_text()
doc=doc.replace('<link rel="stylesheet" href="ui.css">',"<style>\n"+(demo/"ui.css").read_text()+"\n</style>")
scripts=[]
for key in ('records.js','app.js'):
    doc=doc.replace(f'<script defer src="{key}"></script>',"")
    scripts.append((demo/key).read_text().replace("</script",r"<\/script"))
doc=doc.replace("</body>","<script>\n"+"\n".join(scripts)+"</script>\n</body>")
(base/"知界-离线交班演示.html").write_text(doc,encoding="utf-8")
