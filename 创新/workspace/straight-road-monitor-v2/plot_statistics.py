"""Draw paired-run statistics and full-road traces in PNG and SVG."""
from pathlib import Path
import json,csv,cairo,math
H=Path(__file__).resolve().parent
D=H/'figures'; D.mkdir(exist_ok=True)
R=json.loads((H/'results.json').read_text())
C=json.loads((H/'calibration.json').read_text())
B=json.loads((H.parent/'straight-road-reception/analysis/metrics.json').read_text())
W,HGT=1200,650
ink='#16364a'; teal='#087f82'; blue='#377cb0'; grey='#637889'; orange='#ba661b'
def rgb(h):return tuple(int(h[i:i+2],16)/255 for i in (1,3,5))
def box(x,y,w,h,color):
    ctx.set_source_rgb(*rgb(color));ctx.rectangle(x,y,w,h);ctx.fill()
def text(x,y,s,sz=20,color=ink):
    ctx.select_font_face('Noto Sans CJK SC');ctx.set_font_size(sz);ctx.set_source_rgb(*rgb(color));ctx.move_to(x,y);ctx.show_text(str(s))
def title(a,b):
    text(48,68,a,37);text(49,110,b,20,grey)
def bars(x,y,w,title_,labels,values,fmt,cols):
    text(x,y,title_,24);maximum=max(values)*1.15
    for i,(label,value,col) in enumerate(zip(labels,values,cols)):
        yy=y+55+i*98;text(x,yy,label,20);box(x,yy+13,w,14,'#e3ebef');box(x,yy+13,w*value/maximum,14,col);text(x+w-95,yy,fmt.format(value),21,col)
def draw1():
    title('短文件传输性能','同一 5.3125 MiB 对象与轨迹；从首个源帧发送到车辆完成交付。')
    ls=['原模型 · 32 帧','新模型 · 单块授权','新模型 · 双块授权']
    bars(55,190,480,'有效吞吐量（Mbps）',ls,[B['transfer_goodput_mbps'],R['single']['goodput_mbps'],R['double']['goodput_mbps']],'{:.2f}',[grey,blue,teal])
    bars(660,190,470,'传输耗时（秒）',ls,[B['transfer_seconds'],R['single']['transfer_s'],R['double']['transfer_s']],'{:.3f}',[grey,blue,teal])
    text(55,585,'本次短文件中，单块与双块授权的吞吐量均约为 53.10 Mbps。',23)
def draw2():
    title('Monitor 注入节奏与留出实测','测试 8 的两条记录未参与拟合；每块 600 个源帧、82 个冗余帧和 2 个尾部探测帧。')
    ls=['实测 · 记录 1','实测 · 记录 2','模型'];cols=[grey,blue,teal]
    bars(55,190,480,'发送端整批提交（ms）',ls,[r['submit_us']*.684 for r in C['holdout']]+[C['profile']['submit_us']*.684],'{:.2f}',cols)
    bars(660,190,470,'接收端首帧至末帧（ms）',ls,[r['first_last_ms'] for r in C['rx_holdout']]+[R['double']['first_block_interval_ms']],'{:.2f}',cols)
    text(55,585,'左图模型值由提交参数折算；右图模型值来自直路运行的第一块接收日志。',21)
def draw3():
    title('注入队列容量与等待时间','同一文件、双块授权。容量是仿真假设；队列满时，生产者推迟提交。')
    ls=['32 帧队列','1024 帧队列'];rs=[R['short-queue'],R['double']]
    bars(55,200,480,'提交至进入 MAC 的平均时间（ms）',ls,[r['mean_submit_release_ms'] for r in rs],'{:.2f}',[blue,teal])
    bars(660,200,470,'因队列满而推迟提交的次数',ls,[r['queue_backpressure'] for r in rs],'{:.0f}',[blue,teal])
    text(55,520,'两组的文件交付耗时均为 0.839 秒。',26)
    text(55,570,'小队列使更多等待发生在提交之前；此处的平均时间仅统计提交之后。',21,grey)
points=[];seen=set()
with (H/'validated/long-contact/packets.csv').open() as f:
    for r in csv.DictReader(f):
        if r['event']=='WIFI_TX':
            key=(int(float(r['time_s'])*50),int(r['src'])-1)
            if key not in seen:seen.add(key);points.append((float(r['time_s']),key[1]))
def draw4():
    title('长文件经过五个 WiFi 节点','每点表示一个 20 ms 时间格中实际发过源帧的节点；横轴为仿真时间。')
    for n in range(1,6):
        y=460-(n-1)*66;text(50,y+6,'WiFi '+str(n));box(155,y,960,1,'#dce5e8')
    for t,n in points:
        x=155+(t-3)/20*960;y=460-(n-1)*66;box(x,y-3,3,6,teal)
    for t in [3,5,10,15,20,23]:text(147+(t-3)/20*960,500,str(t),18)
    text(505,535,'仿真时间（秒）',20)
    text(55,600,'RSU 记录 22 次切换；业务窗口结束时累计收到或恢复 58,130 / 65,536 个源帧。',22)
for name,func in [('01-transfer',draw1),('02-calibration',draw2),('03-queue',draw3),('04-handover',draw4)]:
    for ext in ['png','svg']:
        path=D/f'{name}.{ext}';surface=cairo.ImageSurface(cairo.FORMAT_ARGB32,W,HGT) if ext=='png' else cairo.SVGSurface(str(path),W,HGT)
        ctx=cairo.Context(surface);box(0,0,W,HGT,'#ffffff');func()
        if ext=='png':surface.write_to_png(str(path))
        surface.finish()
