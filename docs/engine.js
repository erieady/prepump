export const CFG={minVol:3e5,cost:0.9,risk:0.005,hold:48*36e5,minScore:70,maxSpread:0.3};
export const get=async p=>{for(let i=0;;i++){const r=await fetch('https://data-api.binance.vision/api/v3/'+p);if(r.ok)return r.json();if(r.status!==429||i>1)throw Error('API '+r.status);await new Promise(s=>setTimeout(s,5000))}};
const sum=a=>a.reduce((x,y)=>x+y,0),avg=a=>sum(a)/a.length,cl=(x,a=0,b=1)=>Math.max(a,Math.min(b,x));
export function analyze(k,btc24){ // k: candle 1 jam yang sudah tutup
  if(k.length<200)return null;k=k.slice(-200);
  const [h,l,c,q,tb]=[2,3,4,7,10].map(i=>k.map(x=>+x[i]));
  const price=c.at(-1),chg=(price/c.at(-25)-1)*100,vol24=sum(q.slice(-24));
  if(vol24<CFG.minVol||chg>8||chg<-5)return null;
  const vr=avg(q.slice(-4))/(avg(q.slice(-172,-4))||1),buy=sum(tb.slice(-4))/(sum(q.slice(-4))||1),rs=chg-btc24;
  const [b1,b2,b3]=[[-48,-32],[-32,-16],[-16,200]].map(([a,b])=>Math.min(...l.slice(a,b)));
  const day=[0,1,2,3,4,5,6].map(d=>{const a=32+d*24;return(Math.max(...h.slice(a,a+24))-Math.min(...l.slice(a,a+24)))/c[a+23]});
  const sq=day[6]/(avg(day.slice(0,6))||1),gap=(Math.max(...h.slice(-73,-1))/price-1)*100;
  const atr=avg(k.slice(-14).map((_,j)=>{const i=186+j;return Math.max(h[i]-l[i],Math.abs(h[i]-c[i-1]),Math.abs(l[i]-c[i-1]))}))/price*100;
  const pts=20*cl(rs/6)+14*cl((vr-1)/1.5)+6*cl((buy-.5)/.08)+5*(b2>b1)+5*(b3>b2)+5*cl((1.2-sq)/.6)+10*cl((6-gap)/5);
  const stop=cl(atr*2.5,4,8),score=Math.round(pts/65*100);
  const radar=gap<=3&&vr>=1.5?'B':gap>3&&chg<4?'A':null;
  return{score,radar,price,chg,vr,buy:buy*100,rs,gap,stop,target:Math.max(8,stop*1.5),signal:!!radar&&score>=CFG.minScore};
}
// Aturan yang dipakai bot DAN backtest
export function btcState(c){const last=c.at(-1),btc24=(last/c.at(-25)-1)*100;return{btc24,weak:btc24<-2||last<avg(c.slice(-72))}}
export const passes=(r,weak)=>r.signal&&(!weak||r.score>=80);
export const notChased=(r,now)=>now<=r.price*1.03&&now>=r.price*(1-r.stop/200);
export async function scan(symbols,step=()=>{}){
  const allow=new Set(symbols),tick=await get('ticker/24hr');
  const cand=tick.filter(x=>x.symbol.endsWith('USDT')&&(!allow.size||allow.has(x.symbol))&&+x.quoteVolume>CFG.minVol&&+x.priceChangePercent<10&&+x.priceChangePercent>-7&&!/^(USDC|FDUSD|TUSD|USDP|DAI|EUR|USD1)USDT$/.test(x.symbol)).map(x=>x.symbol);
  const bk=await get('klines?symbol=BTCUSDT&interval=1h&limit=201'),closed=bk.slice(0,-1);
  const {btc24,weak}=btcState(closed.map(x=>+x[4]));
  const out=[];let n=0,fail=0;
  await Promise.all(Array.from({length:6},async()=>{while(cand.length){const s=cand.pop();step(++n);try{
    const raw=await get(`klines?symbol=${s}&interval=1h&limit=201`),r=analyze(raw.slice(0,-1),btc24);
    if(!r||!passes(r,weak))continue;
    const now=+raw.at(-1)[4];if(!notChased(r,now))continue;
    const d=await get(`depth?symbol=${s}&limit=20`),bid=+d.bids[0][0],ask=+d.asks[0][0];
    const spread=(ask/bid-1)*100;if(spread>CFG.maxSpread)continue;
    const vol=a=>sum(a.map(x=>x[0]*x[1]));
    out.push({s,...r,price:now,spread,imb:vol(d.bids)/(vol(d.bids)+vol(d.asks))*100});
  }catch(e){fail++}}}));
  return{updated:Date.now(),btc24,weak,scanned:n,fail,filtered:allow.size>0,list:out.sort((a,b)=>b.score-a.score).slice(0,10)};
}
export const size=(modal,stop,weak)=>Math.min(modal*CFG.risk*(weak?.5:1)/((stop+CFG.cost)/100),modal*.33);
export function stats(r){ // r = hasil dalam kelipatan risiko (R)
  let eq=0,peak=0,dd=0;for(const x of r){eq+=x;peak=Math.max(peak,eq);dd=Math.max(dd,peak-eq)}
  const win=sum(r.filter(x=>x>0)),loss=-sum(r.filter(x=>x<0));
  return r.length?`${r.length} sinyal, menang ${(r.filter(x=>x>0).length/r.length*100).toFixed(0)}%, rata-rata ${avg(r).toFixed(2)}R, PF ${(win/(loss||1)).toFixed(2)}, DD ±${(dd*CFG.risk*100).toFixed(1)}% modal`:'belum ada data';
}
// hasil posisi: null jika masih berjalan; stop dianggap kena lebih dulu bila satu candle menyentuh keduanya
export function outcome(g,k,expired){
  for(const x of k){if(+x[3]<=g.price*(1-g.stop/100))return -g.stop-CFG.cost;if(+x[2]>=g.price*(1+g.target/100))return g.target-CFG.cost}
  return expired&&k.length?(+k.at(-1)[4]/g.price-1)*100-CFG.cost:null;
}
