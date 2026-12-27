from pathlib import Path
import json
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
E = ROOT / "deliverables/evidence"
FONT = Path("C:/Windows/Fonts/msyh.ttc")
BOLD = Path("C:/Windows/Fonts/msyhbd.ttc")


def font(size, bold=False):
    return ImageFont.truetype(str(BOLD if bold else FONT), size)


INK="#143b33"
TEXT="#37594f"
TEAL="#217360"
LINE="#bad6cd"
BG="#f1f7f4"


def centered(draw,xy,value,size=24,bold=False,fill=INK):
    draw.text(xy,value,font=font(size,bold),fill=fill,anchor="mm",align="center")


def box(draw, coord, title, detail):
    left,top,right,bottom=coord
    draw.rounded_rectangle(coord, radius=15,fill="white",outline=LINE,width=2)
    centered(draw,((left+right)/2,top+32),title,25,True)
    centered(draw,((left+right)/2,top+66),detail,18,False,TEXT)


def arrow(draw, a, b):
    import math
    t=math.atan2(a[1]-b[1],a[0]-b[0])
    draw.line([a,b],fill=TEAL,width=4)
    draw.polygon([b, (b[0]+13*math.cos(t-0.47),b[1]+13*math.sin(t-0.47)),
                  (b[0]+13*math.cos(t+0.47),b[1]+13*math.sin(t+0.47))],fill=TEAL)


def architecture():
    image=Image.new("RGB",(1240,348),BG)
    d=ImageDraw.Draw(image)
    box(d,(32,52,311,152),"Vue 3 门诊页面","问答 · 办理 · 审计")
    box(d,(479,52,758,152),"若依 Java 网关","登录鉴权 · SSE 代理")
    box(d,(928,52,1207,152),"FastAPI 与 LangGraph","路由 · 检索 · 人工确认")
    box(d,(144,220,480,312),"Redis","登录态与缓存")
    box(d,(511,220,790,312),"MySQL 8","排班、预约、批次、确认")
    box(d,(928,220,1207,312),"SQLite 与原文","检查点、会话、审计、索引")
    arrow(d,(312,98),(477,98))
    arrow(d,(759,98),(925,98))
    centered(d,(394,80),"请求 / 流",16)
    centered(d,(842,80),"转发身份",16)
    arrow(d,(540,153),(444,218))
    arrow(d,(638,153),(645,218))
    arrow(d,(1068,153),(1068,218))
    image.save(E/"架构图.png")


def flow():
    image=Image.new("RGB",(1240,376),BG)
    d=ImageDraw.Draw(image)
    box(d,(32,44,315,143),"获取登录身份","已认证的若依登录态")
    box(d,(477,44,760,143),"意图与边界判断","问答、查询、办理、拒答")
    box(d,(925,44,1208,143),"读工具与检索","问答引用或实时查询")
    box(d,(32,239,315,338),"执行并发放凭证","服务端事务与幂等")
    box(d,(477,239,760,338),"等待用户确认","保存 LangGraph 检查点")
    box(d,(925,239,1208,338),"校验并生成预览","槽位、余号、归属与时限")
    arrow(d,(315,94),(475,94))
    arrow(d,(761,94),(923,94))
    arrow(d,(720,143),(925,252))
    arrow(d,(924,281),(762,281))
    arrow(d,(476,281),(317,281))
    arrow(d,(645,239),(645,145))
    centered(d,(890,208),"办理",17)
    centered(d,(416,260),"明确确认",17)
    centered(d,(532,189),"改时段或放弃",17)
    image.save(E/"流程图.png")


def chart():
    r=json.loads((E/"retrieval.json").read_text(encoding="utf-8"))
    image=Image.new("RGB",(1240,412),"white")
    d=ImageDraw.Draw(image)
    d.text((38,27),"检索对比  ·  18 个固定问题  ·  Top-3",font=font(27,True),fill=INK)
    colors=["#80aa9f","#4e9585","#227661"]
    rows=[("纯向量","vector"),("混合和重排","hybrid"),("混合、重排及科室过滤","filtered")]
    for i,(label,key) in enumerate(rows):
        row=r["variants"][key]
        y=109+i*85
        d.text((38,y+12),label,font=font(23),fill=TEXT)
        d.rounded_rectangle((390,y,1000,y+30),radius=7,fill=BG)
        d.rounded_rectangle((390,y,390+610*row["average_relevance"]/3,y+30),radius=7,fill=colors[i])
        d.text((1028,y+15),f'{row["average_relevance"]:.2f} / 3',font=font(22,True),fill=INK,anchor="lm")
        d.text((390,y+37),f'Top-3 命中 {row["hits"]}/{row["total"]}   ·   检索中位 {row["median_ms"]:.3f} ms',
               font=font(17),fill=TEXT)
    image.save(E/"检索调优对比.png")


if __name__ == "__main__":
    architecture()
    flow()
    chart()
