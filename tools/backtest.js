import fs from 'fs';
import {analyze,outcome,stats,get,CFG,btcState,passes,notChased} from '../docs/engine.js';
const list=JSON.parse(fs.readFileSync('docs/symbols.json'));
if(!list.length)throw Error('Jalankan dulu: node tools/symbols.js');
const k1=async s=>(await get(`klines?symbol=${s}&interval=1h&limit=1000`)).slice(0,-1);
const bk=await k1('BTCUSDT'),closes=bk.map(x=>+x[4]);
const state=new Map(bk.map((x,i)=>[x[0],i<72?null:btcState(closes.slice(i-72,i+1))]));
const all=[];
for(const s of list){try{
  const k=await k1(s);let wait=0;
  for(let i=200;i<k.length-48;i++){
    const m=state.get(k[i-1][0]);if(!m)continue;
    const r=analyze(k.slice(i-200,i),m.btc24);if(!r)continue;
    const g={...r,price:+k[i][1]},ret=outcome(g,k.slice(i,i+48),true),x={t:k[i][0],r:ret/(r.stop+CFG.cost)};
    if(i%4===0)all.push({...x,g:'base'});
    if(passes(r,m.weak)&&notChased(r,g.price)&&i>=wait){all.push({...x,g:r.radar});wait=i+48}
  }
}catch(e){}}
all.sort((a,b)=>a.t-b.t);
const mid=(all[0].t+all.at(-1).t)/2;
for(const [g,n] of [['A','Radar A'],['B','Radar B'],['base','Pembanding']]){
  const a=all.filter(x=>x.g===g);
  console.log(n+' (semua):',stats(a.map(x=>x.r)));
  console.log(n+' (paruh akhir):',stats(a.filter(x=>x.t>mid).map(x=>x.r)));
}
