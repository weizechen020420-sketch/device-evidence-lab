"""Render numerical CT results. The SVG and the HTML viewer are self-contained."""
from base64 import b64encode
from collections import defaultdict
from itertools import groupby
import json
from struct import pack


def pixels(values, n):
    # Each path combines horizontal runs of equal brightness.
    by_color = defaultdict(list)
    for y in range(n):
        row = (min(31, max(0, round(v*31))) for v in values[y*n:(y+1)*n])
        x = 0
        for color, group in groupby(row):
            length = sum(1 for _ in group)
            if color:
                by_color[color].append(f"M{x} {y}h{length}v1h-{length}Z")
            x += length
    paths = [f'<rect width="{n}" height="{n}" fill="black"/>']
    for level, runs in sorted(by_color.items()):
        gray = f"{round(level*255/31):02x}" * 3
        paths.append(f'<path fill="#{gray}" d="{"".join(runs)}"/>')
    return "".join(paths)


def chart(report, truth, images):
    n = report["pixels_per_side"]
    output = ['''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1060 644"
  width="1060" height="644" font-family="system-ui,sans-serif" fill="#e9eef2">
<title>Parallel-beam CT. Hann has lower RMSE at 12 and 36 views, Ram-Lak at 108.</title>
<rect width="1060" height="644" rx="18" fill="#111b24"/>
<text x="32" y="47" font-size="28" font-weight="600">What survives sparse sampling?</text>
<text x="1026" y="46" text-anchor="end" font-size="16" fill="#89e3cc">SYNTHETIC CT  /  193 DETECTORS</text>
<path d="M32 69H1028" stroke="#35414c"/>''']
    for col, label in enumerate(("Reference", "12 views", "36 views", "108 views")):
        output.append(f'<text x="{32+col*256}" y="101" font-size="19">{label}</text>')
    for i, image in enumerate([truth] + images):
        x = 32 if not i else 288+256*((i-1)//2)
        y = 118 if not i else 118+255*((i-1)%2)
        output.append(f'<g transform="translate({x} {y}) scale({210/n:.8f})" shape-rendering="crispEdges">{pixels(image,n)}</g>')
        if i:
            run = report["runs"][i-1]
            output.append(f'<text x="{x}" y="{y+232}" font-size="16">{run["filter"]}</text>'
                          f'<text x="{x+210}" y="{y+232}" text-anchor="end" font-size="16" fill="#89e3cc">{run["rmse"]:.4f}</text>')
    output.append('''<text x="32" y="350" font-size="16" fill="#beced8">113 × 113 pixels</text>
<text x="32" y="414" font-size="21" font-weight="600">Whole-image RMSE</text>
<text x="32" y="450" font-size="17" fill="#beced8">
<tspan x="32">Lower values indicate</tspan><tspan x="32" dy="24">a closer match.</tspan>
<tspan x="32" dy="43">Display range 0–1.</tspan><tspan x="32" dy="24">Errors include negative</tspan>
<tspan x="32" dy="24">values and overshoot.</tspan></text></svg>''')
    return "\n".join(output) + "\n"


def viewer(report, truth, images, dense):
    def encode(values):
        # Quantize for display only. The saved metrics use unrounded samples.
        return b64encode(pack(f"<{len(values)}h", *(round(v*4096) for v in values))).decode()
    data = {"report": report, "planes": [encode(v) for v in [truth]+images],
            "sino": encode([v for row in dense for v in row])}
    return TEMPLATE.replace("__CT_DATA__", json.dumps(data, separators=(",", ":")))


TEMPLATE = r'''<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>平行束 CT · 稀疏投影实验</title>
<style>
*{box-sizing:border-box}body{background:#101921;color:#eaf2f6;font:16px/1.6 system-ui,sans-serif;margin:auto;padding:28px clamp(16px,4vw,56px) 45px;max-width:1190px}
header,nav,.line{display:flex;align-items:center;flex-wrap:wrap;gap:16px;justify-content:space-between}
header{padding-bottom:14px;border-bottom:1px solid #394854;color:#9cdfcc;letter-spacing:.1em;font-size:14px}
h1{font-size:clamp(25px,4vw,40px);margin:20px 0 6px;letter-spacing:.01em}p{margin:0 0 18px;color:#bfced7}
nav{gap:16px;margin:24px 0}select,button{border:1px solid #506777;background:#1b2b37;color:#f1f5f7;border-radius:7px;padding:8px 14px;font:inherit;cursor:pointer}
select{margin-left:6px}button:hover,select:hover{border-color:#9cdfcc}
output{font-variant-numeric:tabular-nums;color:#9cdfcc}#metric{font-size:17px}
section{display:grid;grid-template-columns:repeat(3,1fr);gap:22px}figure{margin:0;min-width:0}
figcaption{display:flex;justify-content:space-between;align-items:center;margin-bottom:8px}small{font-size:14px;color:#b5c6d0}
canvas{width:100%;display:block;border-radius:5px;background:#010304}section canvas{cursor:crosshair;image-rendering:pixelated}
.line{margin:18px 0 10px}input{flex:1;min-width:80px;accent-color:#9cdfcc}
#profile{background:transparent}#sino{image-rendering:pixelated}article{display:grid;grid-template-columns:1.7fr 1fr;gap:26px;margin-top:24px;align-items:start}
b{color:#f5ba86}footer{margin-top:25px;padding-top:17px;border-top:1px solid #394854;color:#b6c4ce}
@media(max-width:720px){article{grid-template-columns:1fr}section{gap:10px;grid-template-columns:1fr 1fr}section figure:last-child{grid-column:span 2;width:64%;margin:auto}section small{display:none}.line{gap:9px}nav{justify-content:flex-start}#metric{width:100%}}
</style>
<header><strong>DEVICE EVIDENCE LAB</strong><span>平行束 CT　/　合成实验</span></header>
<h1>投影角度减少后，还能分清小圆点吗？</h1>
<p>比较同一个体模的六种重建结果。切换投影数量和滤波器，再点选图像中的一行，观察细节与条纹怎样变化。</p>
<nav>
<label>投影数量<select id="views"><option>12</option><option>36</option><option>108</option></select></label>
<label>滤波器<select id="filter"><option>Ram-Lak</option><option>Hann</option></select></label>
<output id="metric" aria-live="polite"></output>
</nav>
<section>
<figure><figcaption>解析体模<small>参考值</small></figcaption><canvas id="truth" aria-label="参考体模"></canvas></figure>
<figure><figcaption>滤波反投影<small>灰度范围 0–1</small></figcaption><canvas id="image" aria-label="重建图"></canvas></figure>
<figure><figcaption>绝对误差<small>橙色上限 0.35</small></figcaption><canvas id="diff" aria-label="绝对误差图"></canvas></figure>
</section>
<div class="line"><label for="row">剖面行 <output id="cursor"></output></label><input id="row" type="range" min="1" max="113" value="57">
<button id="center">回到中心</button><button id="csv">导出剖面 CSV</button></div>
<article><figure><figcaption>横向剖面<small><span style="color:#9cdfcc">参考值</span>　<b>重建值</b></small></figcaption>
<canvas width="720" height="285" id="profile" aria-label="参考与重建剖面"></canvas></figure>
<figure><figcaption>投影图<small>每行对应一个角度</small></figcaption><canvas id="sino" aria-label="当前投影的正弦图"></canvas>
<small>横轴为 193 个探测器，纵轴覆盖 0° 至 180°，不含终点。亮度表示射线积分。</small></figure></article>
<footer><p id="insight"></p>图像为教学模拟，没有患者数据。均方根误差使用未经裁剪的原始数值，背景取半径 0.86 至 0.98 的圆环。网页剖面和导出值以 1/4096 为步长量化，不能用于诊断或设备标定。</footer>
<script>
const data=__CT_DATA__, $=id=>document.getElementById(id), n=data.report.pixels_per_side;
function decode(raw){
 const b=Uint8Array.from(atob(raw),x=>x.charCodeAt(0)), d=new DataView(b.buffer);
 return Array.from({length:b.length/2},(_,i)=>d.getInt16(2*i,true)/4096);
}
const [target,...planes]=data.planes.map(decode), rays=decode(data.sino);
function raster(id,w,h,a,scale,row){
 const node=$(id);node.width=w;node.height=h;
 const ctx=node.getContext('2d'),pixels=ctx.createImageData(w,h);
 a.forEach((v,i)=>{
  let t=Math.min(1,Math.max(0,v/scale)), c=id==='diff'?[255*t,166*t*t,83*t*t]:[255*t,255*t,255*t];
  pixels.data.set([...c,255],4*i)
 });
 ctx.putImageData(pixels,0,0);
 if(row!==undefined){ctx.fillStyle='rgba(57,217,197,.46)';ctx.fillRect(0,row,w,1)}
}
function profile(a,b){
 const ctx=$('profile').getContext('2d'), y=v=>204-132*v;
 ctx.clearRect(0,0,720,285);ctx.font='18px system-ui';
 for(let v of [-.5,0,.5,1,1.5]){
  ctx.fillStyle='#a9bdc9';ctx.fillText(v.toFixed(1),0,y(v)+7);
  ctx.fillStyle='#374858';ctx.fillRect(55,y(v),660,1);
 }
 for(let [series,color] of [[a,'#9cdfcc'],[b,'#f5ba86']]){
  ctx.beginPath();ctx.lineWidth=2.3;ctx.strokeStyle=color;
  series.forEach((v,i)=>ctx.lineTo(55+i*660/(n-1),y(v)));ctx.stroke()
 }
}
let current;
function draw(){
 const count=Number($('views').value),filter=$('filter').value,r=Number($('row').value)-1;
 const i=data.report.runs.findIndex(m=>m.views===count&&m.filter===filter), m=data.report.runs[i], values=planes[i];
 $('cursor').value=(r+1)+' / '+n;
 $('metric').value='全图 RMSE '+m.rmse.toFixed(5)+'　背景 RMS '+m.background_rms.toFixed(5);
 raster('truth',n,n,target,1,r);raster('image',n,n,values,1,r);
 raster('diff',n,n,values.map((x,j)=>Math.abs(x-target[j])),.35,r);
 const w=data.report.detectors,skip=rays.length/(w*count);
 raster('sino',w,count,rays.filter((_,j)=>Math.floor(j/w)%skip===0),1);
 $('sino').style.aspectRatio=w+'/108';
 const slice=a=>a.slice(r*n,(r+1)*n);
 current={count,filter,r,a:slice(target),b:slice(values)};profile(current.a,current.b);
 $('insight').textContent=count===108?'108 个角度时，Hann 滤波压低了背景残差，但其全图误差高于 Ram-Lak。回到中心行，比较最右侧小圆点的峰值。':'在这组稀疏投影中，Hann 滤波减轻了条纹，全图误差也更低。试试 108 个角度，观察排序是否反转。';
}
for(const id of ['views','filter','row']) $(id).addEventListener('input',draw);
$('center').onclick=()=>{$('row').value=(n+1)/2;draw()};
for(const node of document.querySelectorAll('section canvas')){
 node.onclick=e=>{const b=node.getBoundingClientRect();$('row').value=Math.floor((e.clientY-b.top)*n/b.height)+1;draw()}
}
$('csv').onclick=()=>{
 const {count,filter,r,a,b}=current,rows=['row,column,x,y,reference,reconstruction,absolute_error'];
 a.forEach((v,j)=>rows.push([r+1,j+1,(2*j+1-n)/n,(n-1-2*r)/n,v,b[j],Math.abs(b[j]-v)].join(',')));
 const link=document.createElement('a');link.href=URL.createObjectURL(new Blob([rows.join('\n')+'\n'],{type:'text/csv'}));
 link.download='ct-'+count+'-'+filter+'-row-'+(r+1)+'.csv';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
};
draw();
</script></html>'''
