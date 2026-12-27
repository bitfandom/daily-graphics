"""The look and movement of the story Reel: the styles and the script of the page that gets filmed."""
CSS = r"""
[data-lines]{text-wrap:balance}
body{margin:0;width:1080px;height:1920px;overflow:hidden;background:#080A10;color:#fff;font-family:BC,'Barlow Condensed',sans-serif;font-weight:800;font-style:italic;text-align:center;position:relative}
#bg,#fx{position:absolute;left:0;top:0}#fx{z-index:5;pointer-events:none}#stamp{position:absolute;left:240px;width:600px;top:1110px;font-size:90px;color:#FF453A;border:10px solid #FF453A;border-radius:20px;background:#080A10}#mvp{position:absolute;left:170px;width:740px;top:1100px;font-size:96px;background:#E8B23D;color:#080A10;border-radius:20px}#stage{position:absolute;left:0;top:0;width:1080px;height:1920px;transform-origin:50% 45%}
.s{display:none}.a{position:absolute;left:40px;width:1000px;line-height:1.03}.art{position:absolute;left:0;width:100%;display:flex;justify-content:center}
.w{display:inline-block;white-space:pre}
.sil{position:relative;width:700px;height:600px;transform-origin:50% 100%}.sil img{object-position:50% 100%;position:absolute;left:0;top:0;width:100%;height:100%;object-fit:contain;filter:drop-shadow(0 0 10px #E8B23D) drop-shadow(0 0 34px #E8B23D)}
.qm{position:absolute;width:100%;top:90px;font-size:320px;color:#E8B23D}.orb{position:absolute;font-size:90px;left:0;top:0}
#days{position:absolute;left:50px;top:1200px;width:980px;display:flex;gap:12px}#days b{flex:1;font-size:40px;padding:8px 0;border-radius:12px;background:#141724;color:#7D8395}
#one{font-size:500px;line-height:1;color:#E8B23D;text-shadow:0 0 60px #E8B23D88}#age{position:absolute;left:340px;width:400px;top:1110px;font-size:90px;border:6px solid #E8B23D;border-radius:80px;background:#141724}
#price{position:absolute;left:50px;top:645px;font-size:120px}#badge{position:absolute;right:60px;top:655px;font-size:90px;background:#30D158;color:#06210F;border-radius:22px;padding:0 28px}
.tiles{position:absolute;left:60px;top:550px;width:960px;display:flex;gap:20px}.tile{flex:1;background:#141724;border-radius:24px;padding:14px 0 18px;border:3px solid #E8B23D55}.tile b{display:block;font-size:120px;line-height:1}.tile small{font-size:44px;color:#B9BECE}
.chart{position:absolute;left:60px;top:930px;width:960px;height:480px}
.box{position:absolute;left:80px;width:860px;padding:24px 30px 28px;border:5px solid;border-radius:30px;background:#141724;font-size:58px;line-height:1.08}.box h{display:block;font-size:52px;color:#FF453A;margin-bottom:8px}
.btn{position:absolute;top:855px;width:420px;height:170px;line-height:170px;font-size:110px;border-radius:40px}#tap{position:absolute;font-size:110px;top:945px}
#cta{position:absolute;left:90px;width:900px;top:1240px;padding:22px 0 30px;border:6px solid #E8B23D;border-radius:40px;background:#141724;overflow:hidden}
.url{display:flex;justify-content:center;align-items:flex-end;margin:34px 0 8px}.url img{width:620px;display:block}.url span{font-size:104px;line-height:.74;margin-left:8px}
#shine{position:absolute;top:-60px;width:120px;height:450px;background:linear-gradient(90deg,transparent,#ffffff55,transparent);transform:rotate(18deg)}
#tick{display:none;position:absolute;left:0;top:96px;width:100%;height:72px;line-height:72px;background:#141724;overflow:hidden;white-space:nowrap;text-align:left;font-size:42px}#tick div{display:inline-block}#tick span{margin-right:70px}#tick i{font-style:italic}
#prog{position:absolute;left:0;top:0;height:14px;background:#E8B23D;z-index:6}
#fine{display:none;position:absolute;left:0;width:100%;top:1740px;font:700 24px IN,Inter,sans-serif;font-style:normal;color:#7D8395}

.ic{position:relative;width:1000px;height:560px}.ic span{position:absolute;left:50%;top:46%;line-height:1;font-style:normal}
.emain{font-size:330px;z-index:1}.eorb{font-size:120px}.ic .stamp{left:250px;top:440px;width:500px;font-style:italic;font-size:80px;line-height:1.25;color:#FF453A;border:9px solid #FF453A;border-radius:20px;background:#080A10;z-index:3}
.numbox{display:flex;flex-direction:column;align-items:center}.num{font-size:330px;line-height:1.25;color:#E8B23D;text-shadow:0 0 60px #E8B23D88;white-space:nowrap}
.numlab{font-size:80px;padding:0 50px;border:6px solid #E8B23D;border-radius:80px;background:#141724}
.ic,.vs,.score,.numbox{position:relative}.numbox{width:1000px}
.halo,.rays,.wave{position:absolute;left:500px;top:260px;border-radius:50%;pointer-events:none}
.halo{width:640px;height:640px;margin:-320px;background:radial-gradient(circle,#ffd66b88 0,#e8b23d33 40%,transparent 68%)}
.rays{width:760px;height:760px;margin:-380px;background:repeating-conic-gradient(#ffffff26 0 8deg,transparent 8deg 24deg);-webkit-mask:radial-gradient(circle,#000 20%,transparent 68%)}
.wave{width:300px;height:300px;margin:-150px;border:10px solid #E8B23D}
.emain{filter:drop-shadow(0 24px 22px #000a) drop-shadow(0 0 30px #ffd66b88)}
.eorb{width:184px;height:184px;line-height:184px;border-radius:50%;text-align:center;background:radial-gradient(circle at 35% 30%,#3a4062,#141724 70%);border:7px solid #E8B23D;box-shadow:0 0 34px #E8B23D88,0 16px 20px #000a;font-size:104px!important}
.num,.numlab{position:relative}
.vs{width:1000px;height:560px}.card{position:absolute;top:60px;width:400px;height:430px;border-radius:40px;border:9px solid;box-shadow:0 24px 40px #000c}
.card b{display:block;font-size:220px;line-height:1.35;font-style:normal}.card small{display:block;font-size:72px}
.card.l{left:40px;background:linear-gradient(160deg,#155e34,#0b1f14);border-color:#30D158}.card.r{right:40px;background:linear-gradient(160deg,#7a1c18,#240b0a);border-color:#FF453A}
.vs em{position:absolute;left:380px;top:190px;width:240px;height:150px;line-height:150px;font-size:130px;background:#E8B23D;color:#080A10;border-radius:30px;box-shadow:0 0 70px #E8B23D}
.score{width:1000px;height:560px}.board{position:absolute;left:30px;width:940px;top:40px;display:flex;gap:24px}
.side{flex:1;background:#0b0d14;border:8px solid;border-radius:34px;padding:16px 0 4px;box-shadow:0 24px 40px #000c}.side.l{border-color:#30D158}.side.r{border-color:#FF453A}
.side small{display:block;font-size:56px;color:#B9BECE}.side b{display:block;font-size:250px;line-height:1.15;color:#E8B23D;text-shadow:0 0 40px #E8B23D99;font-variant-numeric:tabular-nums}
.score em{position:absolute;left:250px;width:500px;top:430px;font-size:92px;line-height:1.25;color:#FF453A;border:9px solid #FF453A;border-radius:20px;background:#080A10}
.prop{position:absolute;width:210px;height:210px;line-height:210px;border-radius:50%;font-size:122px;font-style:normal;background:radial-gradient(circle at 35% 30%,#3a4062,#141724 70%);border:8px solid #E8B23D;box-shadow:0 0 44px #E8B23D99,0 20px 26px #000b;z-index:3}
#tag{position:absolute;left:190px;width:700px;top:1070px;font-size:76px;line-height:1.3;background:#FF453A;color:#fff;border:7px solid #fff;border-radius:18px;box-shadow:0 18px 30px #000b;z-index:4;white-space:nowrap}
.beam{position:absolute;top:-80px;left:450px;width:180px;height:1500px;transform-origin:50% 0;background:linear-gradient(#ffffff3a,transparent);clip-path:polygon(40% 0,60% 0,100% 100%,0 100%)}
"""
JS = r"""
const $=i=>document.getElementById(i), Q=s=>[...document.querySelectorAll(s)], cl=x=>Math.min(Math.max(x,0),1);
const ease=x=>1-Math.pow(1-cl(x),3), back=x=>{x=cl(x);const c=2.2;return 1+(c+1)*Math.pow(x-1,3)+c*Math.pow(x-1,2)};
const rnd=i=>{const v=Math.sin(i*127.1+311.7)*43758.5453;return v-Math.floor(v)};
AT.s2x=AT.s2; L.s2x=1.2;
// split every line into words, each timed to the voice
Q('[data-say],[data-kar]').forEach(el=>{
  const nodes=[],tw=document.createTreeWalker(el,NodeFilter.SHOW_TEXT); while(tw.nextNode())nodes.push(tw.currentNode);
  const ws=[]; nodes.forEach(n=>{const f=document.createDocumentFragment(); n.textContent.split(/(\s+)/).forEach(p=>{if(!p)return; if(!p.trim()){f.append(p);return} const s=document.createElement('span');s.className='w';s.textContent=p;f.append(s);ws.push(s)});n.replaceWith(f)});
  const k=el.dataset.say||el.dataset.kar, tot=ws.reduce((a,w)=>a+w.textContent.length+1,0); let c=0;
  ws.forEach(w=>{w._t=AT[k]+L[k]*0.86*c/tot; c+=w.textContent.length+1});
});
// shrink any block that wraps more than its own line breaks, or runs wider than the screen
Q('.a[data-fit]').forEach(el=>{el.parentNode.style.display='block';const br=el.querySelectorAll('br').length,lines=br?br+1:+(el.dataset.lines||1);let f=parseFloat(el.style.fontSize);
  const big=()=>[...el.querySelectorAll('span[style]')];
  for(let i=0;i<60&&(el.offsetHeight>lines*f*1.2+8||el.scrollWidth>el.clientWidth+2||el.offsetHeight>+el.dataset.fit);i++){f*=0.97;el.style.fontSize=f+'px'}
  el.parentNode.style.display=''});
const posts=$('posts'); if(posts)posts.innerHTML=[0,1,2].map(i=>'<g class="post"><path d="M0 368 V40 h50" stroke="#ffffff55" stroke-width="12" fill="none"/><circle cx="55" cy="44" r="20" fill="#FFD60A"/></g>').join('');
const bg=$('bg').getContext('2d'), fx=$('fx').getContext('2d');
const COL=['232,178,61','255,59,48','232,178,61','232,178,61',MC,'232,178,61',VCR,'232,178,61'];
function background(t,n){
  const c=(n===6&&t<SELL)?'232,178,61':(ALT&&COL[n]==='232,178,61'&&n<4)?'48,209,88':COL[n];
  bg.fillStyle='#080A10'; bg.fillRect(0,0,1080,1920);
  const g=bg.createRadialGradient(540,900,0,540,900,820); g.addColorStop(0,`rgba(${c},${0.34+0.08*Math.sin(t*4)})`); g.addColorStop(1,`rgba(${c},0)`); bg.fillStyle=g; bg.fillRect(0,0,1080,1920);
  bg.save(); bg.translate(540,900); bg.rotate(t*(ALT?-0.22:0.16)); bg.fillStyle=`rgba(${c},0.055)`;
  for(let i=0;i<14;i++){bg.rotate(Math.PI/7);bg.beginPath();bg.moveTo(0,0);bg.lineTo(1500,-120);bg.lineTo(1500,120);bg.fill()} bg.restore();
  bg.strokeStyle=`rgba(${c},0.3)`; bg.lineWidth=3;                       // moving court floor
  for(let i=-8;i<=8;i++){bg.beginPath();bg.moveTo(540+i*40,1480);bg.lineTo(540+i*300,1920);bg.stroke()}
  for(let i=0;i<8;i++){const p=((i+t*1.3)%8)/8,y=1480+440*p*p;bg.beginPath();bg.moveTo(0,y);bg.lineTo(1080,y);bg.stroke()}
  for(let i=0;i<60;i++){const y=1920-((rnd(i)*1920+t*(60+160*rnd(i+1)))%1920),x=rnd(i+2)*1080+30*Math.sin(t+i);bg.fillStyle=`rgba(${c},${0.25+0.5*rnd(i+3)})`;bg.beginPath();bg.arc(x,y,2+5*rnd(i+4),0,7);bg.fill()}
}
function burst(t,t0,x,y,seed){const u=t-t0; if(u<0||u>1.6)return; const C=['#FFD60A','#30D158','#FF453A','#fff','#E8B23D'];
  for(let i=0;i<110;i++){const a=rnd(seed+i)*6.283,v=250+900*rnd(seed+i+7),px=x+Math.cos(a)*v*u,py=y+Math.sin(a)*v*u+700*u*u;
    fx.save();fx.translate(px,py);fx.rotate(u*9+i);fx.globalAlpha=1-u/1.6;fx.fillStyle=C[i%5];fx.fillRect(-10,-6,20,12);fx.restore()}}
function flare(n,t,u){
  const root=$('s'+n), r=root.querySelector('.rays'); if(!r)return;
  r.style.transform=`rotate(${t*(ALT?-26:22)}deg)`; r.style.opacity=cl(u/0.4);
  root.querySelector('.halo').style.transform=`scale(${back(u/0.5)*(1+0.08*Math.sin(t*5))})`;
  root.querySelectorAll('.wave').forEach((w,i)=>{const p=((u*0.8+i/3)%1);w.style.transform=`scale(${0.4+2.3*p})`;w.style.opacity=(u*0.8>=i/3?1:0)*(1-p)*0.7});
  burst(t,SC[n]+0.3,540,900,17*n+3);
}
function art(n,t,u){
  const root=$('s'+n), spec=ARTS[n-1], q=s=>root.querySelector(s), qa=s=>[...root.querySelectorAll(s)];
  flare(n,t,u);
  if(spec.type==='versus'){
    const k=back(u/0.55), hit=Math.max(0,1-Math.abs(u-0.55)/0.25), bob=Math.sin(t*6);
    q('.card.l').style.transform=`translateX(${-800*(1-k)+14*Math.max(0,bob)}px) rotate(${-6-2*bob}deg)`;
    q('.card.r').style.transform=`translateX(${800*(1-k)-14*Math.max(0,bob)}px) rotate(${6+2*bob}deg)`;
    const v=cl((u-0.55)/0.2); q('em').style.opacity=v; q('em').style.transform=`scale(${(3-2*ease(v))*(1+0.08*Math.sin(t*10))}) rotate(${8*hit*Math.sin(t*60)-4}deg)`;
    burst(t,SC[n]+0.6,540,900,91); burst(t,SC[n]+1.7,540,900,404);
  }
  if(spec.type==='score'){
    qa('.side').forEach((e,i)=>{const b=e.querySelector('b');b.textContent=Math.round(+b.dataset.n*ease((u-0.2)/1.9));e.style.transform=`translateY(${-600*(1-back((u-i*0.12)/0.5))}px)`});
    const k=cl((u-2.1)/0.25); q('em').style.opacity=k; q('em').style.transform=`rotate(-6deg) scale(${(2.4-1.4*ease(k))*(1+0.05*Math.sin(t*10))})`;
    burst(t,SC[n]+2.25,540,1130,63);
  }
  if(spec.type==='icons'){
    q('.emain').style.transform=`translate(-50%,-50%) scale(${back(u/0.45)*(1+0.06*Math.sin(t*5))}) rotate(${6*Math.sin(t*3)+(ALT?360*(1-ease(u/0.7)):0)}deg)`;
    qa('.eorb').forEach((o,i)=>{const a=(ALT?-1.9:1.5)*t+i*2.094;o.style.transform=`translate(-50%,-50%) translate(${390*Math.cos(a)}px,${150*Math.sin(a)}px) scale(${(1+0.28*Math.sin(a))*cl((u-0.2-i*0.15)/0.3)})`;o.style.zIndex=Math.sin(a)>0?2:0});
    const st=q('.stamp'); if(st){const k=cl((u-1.3)/0.25);st.style.opacity=k;st.style.transform=`rotate(-7deg) scale(${(2.2-1.2*ease(k))*(1+0.03*Math.sin(t*8))})`}
  }
  if(spec.type==='number'){
    const k=ease(u/1.4), v=Math.round(spec.from+(spec.to-spec.from)*k), o=q('.num'), p=cl((u-1.4)/0.35);
    o.textContent=spec.prefix+v+spec.suffix; o.style.transform=`scale(${k<1?0.9+0.05*Math.sin(u*40):1+0.3*Math.sin(Math.PI*p)+0.04*Math.sin(t*6)})`;
    const l=q('.numlab'); if(l){l.style.opacity=cl((u-1.1)/0.3);l.style.transform=`scale(${1+0.05*Math.sin(t*7)})`}
    burst(t,SC[n]+1.4,540,860,11*n); burst(t,SC[n]+1.8,540,860,501)
  }
  if(spec.type==='trip'){
    const k=ease((u-0.4)/2.6), x=170+740*k, y=330-260*Math.sin(Math.PI*k), m=q('.mover');
    m.setAttribute('x',x);m.setAttribute('y',y+30+8*Math.sin(t*9));
    q('.trail').style.strokeDashoffset=-t*90;
    qa('.end').forEach((e,i)=>e.setAttribute('font-size',i===0?150-20*k:120+70*k+10*Math.sin(t*6)*k));
    burst(t,SC[n]+3.1,910,n===1?950:900,31)
  }
  if(spec.type==='hoop'){
    const c=1.5,p=(u%c)/c,b=q('#ball');let x,y;
    if(p<0.62){const z=p/0.62;x=60+390*z;y=520-270*z-1000*z*(1-z)}else{const z=(p-0.62)/0.38;x=450;y=250+400*z*z}
    b.setAttribute('transform',`translate(${x} ${y}) rotate(${t*420})`);
    const s=Math.max(0,1-Math.abs(p-0.74)/0.14);q('#net').setAttribute('transform',`translate(0 ${-265*0.3*s}) scale(1 ${1+0.3*s})`);
    const w=cl((p-0.68)/0.08)*(1-cl((p-0.9)/0.1));q('#swish').style.opacity=w;q('#swish').setAttribute('font-size',80+40*back(w))
  }
  if(spec.type==='car'){
    q('#body').setAttribute('transform',`translate(0 ${5*Math.sin(t*19)})`);qa('.spk').forEach(e=>e.setAttribute('transform',`rotate(${t*640})`));
    q('#road').style.strokeDashoffset=t*620;q('#streak').style.opacity=0.4+0.6*Math.abs(Math.sin(t*9));
    qa('.post').forEach((p,i)=>p.setAttribute('transform',`translate(${1150-((t*520+i*480)%1400)} 0)`));
    const m=Math.round(spec.minutes*ease(u/3.2));q('#clock').textContent=Math.floor(m/60)+':'+String(m%60).padStart(2,'0');
    const day=Math.floor(u*4.5)%7;qa('#days b').forEach((e,i)=>{e.style.background=i<=day?'#E8B23D':'#141724';e.style.color=i<=day?'#080A10':'#7D8395';e.style.transform=`scale(${i===day?1.18:1})`})
  }
}
function render(t){
  let n=0; while(n<7&&t>=SC[n+1])n++; const u=t-SC[n], d=(n<7?SC[n+1]:END)-SC[n];
  for(let i=0;i<8;i++)$('s'+i).style.display=i===n?'block':'none';
  background(t,n); fx.clearRect(0,0,1080,1920);
  const hit=n?Math.max(0,1-u/0.3):0, sh=Math.max(0,1-Math.abs(t-SELL)/0.3)*(t>=SELL);
  $('stage').style.transform=`translateX(${14*hit*Math.sin(u*90)+26*sh*Math.sin(t*95)}px) scale(${1+0.07*hit+0.045*cl(u/d)})`;
  Q('#s'+n+' [data-say] .w').forEach(w=>{const k=cl((t-w._t)/0.16);w.style.opacity=k;w.style.transform=ALT?`translateX(${-70*(1-back(k))}px) scale(${0.6+0.4*back(k)})`:`translateY(${40*(1-back(k))}px) scale(${1.45-0.45*ease(k)})`});
  Q('#s'+n+' [data-kar] .w').forEach(w=>{const k=cl((t-w._t)/0.3),b=Math.sin(Math.PI*k);w.style.transform=`translateY(${-6*b}px) scale(${1+0.05*b})`});
  if(n!==0&&n!==7)Q('#s'+n+' .art').forEach(e=>e.style.transform=`translateY(${10*Math.sin(t*2.6)}px)`);
  if(n===0){$('sil0').style.transform=`scale(${1+0.05*Math.sin(t*5)})`;document.querySelector('.qm').style.transform=`rotateY(${t*200}deg) scale(${1+0.12*Math.sin(t*7)})`;
    Q('.orb').forEach((o,i)=>{const a=(ALT?-1.6:1.9)*t+i*2.094;o.style.transform=`translate(${495+430*Math.cos(a)}px,${890+170*Math.sin(a)}px) rotate(${t*300}deg) scale(${1+0.3*Math.sin(a)})`})}
  if(n===0){
    // the pictures slam in one after another, then float; spotlights sweep behind
    const spots=[[40,640],[830,740],[40,875]];
    Q('.prop').forEach((e,i)=>{const t0=0.25+i*0.45,k=back((t-t0)/0.4),[x,y]=spots[i];
      e.style.left=x+'px';e.style.top=(y+18*Math.sin(t*4+i*2))+'px';e.style.opacity=cl((t-t0)/0.12);
      e.style.transform=`scale(${k<=0?0:3-2*Math.min(k,1)+0.06*Math.sin(t*7+i)}) rotate(${(i%2?12:-12)+6*Math.sin(t*3+i)}deg)`;
      burst(t,t0+0.15,x+105,y+105,7+i*13)});
    Q('.beam').forEach((b,i)=>b.style.transform=`rotate(${(i?-1:1)*(24+16*Math.sin(t*2.2+i*2))}deg)`);
    const g=$('tag'); if(g){const k=cl((t-1.7)/0.22);g.style.opacity=k;g.style.transform=`rotate(-5deg) scale(${(2.6-1.6*ease(k))*(1+0.035*Math.sin(t*9))})`;burst(t,1.85,540,1200,222)}
  }
  if(n>=1&&n<=3)art(n,t,u);
  if(n===4){const g=4*ease((t-AT.a4-0.5)/3.0), i=Math.min(3,Math.floor(g)), f=g-i, P=PTS;
    const x=P[i][0]+(P[i+1][0]-P[i][0])*f, y=P[i][1]+(P[i+1][1]-P[i][1])*f, v=P[i][2]+(P[i+1][2]-P[i][2])*f;
    const path=P.slice(0,i+1).map(p=>p[0]+','+p[1]).concat([x+','+y]).join(' ');$('line').setAttribute('points',path);$('area').setAttribute('points',path+` ${x},440 ${P[0][0]},440`);
    for(const id of ['rider','ring']){$(id).setAttribute('cx',x);$(id).setAttribute('cy',y)}
    $('ring').setAttribute('r',24+40*((t*1.6)%1));$('ring').style.opacity=1-((t*1.6)%1);
    Q('.pt').forEach((e,j)=>e.style.opacity=g>=j-0.01?1:0);
    $('price').textContent='$'+v.toFixed(2);$('price').style.color=g>=3.99?MOVE:'#fff';$('price').style.transform=`scale(${1+(g>=3.99?0.06*Math.sin(t*9):0)})`;
    const b=cl((t-AT.a4-3.5)/0.25);$('badge').style.opacity=b;$('badge').style.transform=`scale(${(2-back(b))*(1+0.07*Math.sin(t*9))}) rotate(-4deg)`;
    if(g>=3.99){fx.font='800 48px BC';fx.fillStyle=UP?'#FFD60A':'#FF453A';for(let j=0;j<16;j++){const p=((t*0.55+rnd(j))%1);fx.globalAlpha=1-p;fx.fillText(UP?'$':'▼',j%2?6+14*rnd(j+9):1036+6*rnd(j+9),UP?1500-800*p:700+800*p)}fx.globalAlpha=1}}
  if(n===5){const times=[0.34,0.5,0.66,0.82];
    Q('.tile').forEach((e,i)=>{const t0=AT.s1+L.s1*times[i],k=cl((t-t0)/0.3);e.style.opacity=cl((t-SC[5]-0.3-i*0.1)/0.2);e.querySelector('b').textContent=Math.round(+e.dataset.n*ease((t-t0)/0.5));e.style.transform=`scale(${1+0.22*Math.sin(Math.PI*k)})`;e.style.background=k>0&&k<1?'#4A3B14':'#141724'});
    Q('.br').forEach((r,i)=>{const h=+r.dataset.h*back((t-SC[5]-0.5-i*0.22)/0.6);r.setAttribute('height',Math.max(0,h));r.setAttribute('y',420-Math.max(0,h));r.style.opacity=i===4?0.75+0.25*Math.sin(t*8):0.75});
    Q('.bv').forEach((e,i)=>e.textContent='$'+(+e.dataset.v*ease((t-SC[5]-0.5-i*0.22)/0.7)).toFixed(2));
    $('avg').style.strokeDashoffset=-t*60;
    const g=ease((t-AT.s2-0.9)/1.0),e=$('trend');e.style.opacity=g>0?1:0;e.setAttribute('y1',Y0);e.setAttribute('x2',95+768*g);e.setAttribute('y2',Y0+(Y1-Y0)*g);e.setAttribute('marker-end',g>0?'url(#head)':'');e.style.filter=`drop-shadow(0 0 ${14+10*Math.sin(t*8)}px #FFD60A)`;
    if(FORMUP)burst(t,AT.s2+1.9,900,1180,77)}
  if(n===6){const a=cl((t-AT.e3)/0.2);$('ittt').style.opacity=a;$('ittt').style.transform=`scale(${1.4-0.4*ease(a)})`;
    const m=cl((t-SELL)/0.14);$('sellw').style.opacity=m;$('sellw').style.transform=`scale(${(2.2-1.2*ease(m))*(1+0.035*Math.sin(t*11))})`;
    if(t>=SELL){fx.fillStyle=`rgba(${VCR},${0.45*(1-cl((t-SELL)/0.35))})`;fx.fillRect(0,0,1080,1920);
      fx.fillStyle=VC;for(let j=0;j<14;j++){const p=((t*0.45+rnd(j+3))%1),x=j%2?15+40*rnd(j+20):1015+40*rnd(j+20),y=BUY?1500-1250*p:250+1250*p;fx.globalAlpha=0.8*Math.sin(Math.PI*p);fx.font='800 70px BC';fx.fillText(BUY?'▲':'▼',x,y)}fx.globalAlpha=1}
    for(const [id,off,dir] of [['w1',0,-1],['w2',2.6,1]]){const k=cl((t-AT.e2-off)/0.4);$(id).style.opacity=k;$(id).style.transform=`translateX(${dir*900*(1-back(k))}px)`}}
  if(n===7){const beat=Math.sin(t*7);$('bsell').style.transform=`scale(${1+0.09*Math.max(0,beat)})`;$('bbuy').style.transform=`scale(${1+0.09*Math.max(0,-beat)})`;
    $('bsell').style.boxShadow=`0 0 ${50*Math.max(0,beat)}px #FF453A`;$('bbuy').style.boxShadow=`0 0 ${50*Math.max(0,-beat)}px #30D158`;
    $('tap').style.left=(515-240*Math.tanh(3*beat)-40)+'px';$('tap').style.transform=`translateY(${18*Math.abs(Math.cos(t*7))}px)`;
    const k=cl((t-AT.c1)/0.3);$('cta').style.opacity=k;$('cta').style.transform=`scale(${(0.7+0.3*back(k))*(1+0.015*beat)})`;$('shine').style.left=(-300+((t*900)%1500))+'px';
    burst(t,AT.c1+0.2,540,1100,900)}
  $('tick').style.display=n>=4?'block':'none';$('tick').firstElementChild.style.transform=`translateX(${-((t-SC[4])*150%2600)}px)`;
  $('fine').style.display=n>=4?'block':'none';
  $('prog').style.width=(1080*t/END)+'px';
  if(u<0.22&&n){const x=-500+2100*(ALT?1-u/0.22:u/0.22);fx.fillStyle=`rgb(${COL[n]})`;fx.beginPath();fx.moveTo(x,0);fx.lineTo(x+260,0);fx.lineTo(x-140,1920);fx.lineTo(x-400,1920);fx.fill()}
}
"""
