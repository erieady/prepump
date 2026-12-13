import fs from 'fs';
import {scan,get,outcome,size,CFG} from './docs/engine.js';
const {TG_TOKEN,TG_CHAT,MODAL}=process.env;
const tg=async text=>{if(!TG_TOKEN)return console.log(text);const r=await fetch(`https://api.telegram.org/bot${TG_TOKEN}/sendMessage`,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({chat_id:TG_CHAT,text})});if(!r.ok)throw Error('Telegram '+r.status)};
const read=f=>JSON.parse(fs.readFileSync(f));
async function run(){
  const history=read('docs/data.json').history||[];
  for(const g of history.filter(g=>g.ret==null)){try{
    const k=await get(`klines?symbol=${g.s}&interval=15m&startTime=${g.t}&endTime=${g.t+CFG.hold}&limit=200`);
    const ret=outcome(g,k,Date.now()>g.t+CFG.hold);
    if(ret!=null){g.ret=ret;g.r=ret/(g.stop+CFG.cost);await tg(`${ret>0?'✅':'❌'} ${g.s} selesai: ${ret.toFixed(1)}% (setelah biaya)`)}
  }catch(e){console.log(g.s,e.message)}}
  const res=await scan(read('docs/symbols.json'));
  const fresh=res.list.filter(x=>!history.some(g=>g.s===x.s&&res.updated-g.t<CFG.hold)).slice(0,3);
  for(const x of fresh){
    history.push({s:x.s,radar:x.radar,score:x.score,t:res.updated,price:x.price,stop:x.stop,target:x.target});
    const usd=MODAL?` (±${size(+MODAL,x.stop,res.weak).toFixed(0)} USDT)`:'';
    await tg(`🎯 ${x.s} Radar ${x.radar} skor ${x.score}\nHarga ${x.price}\nStop ${(x.price*(1-x.stop/100)).toPrecision(5)} (-${x.stop.toFixed(1)}%)\nTarget ${(x.price*(1+x.target/100)).toPrecision(5)} (+${x.target.toFixed(1)}%)\nUkuran maks ${size(100,x.stop,res.weak).toFixed(0)}% modal${usd}\n${res.weak?'⚠️ BTC lemah\n':''}Cek berita, unlock, dan order book Tokocrypto dulu.`);
  }
  fs.writeFileSync('docs/data.json',JSON.stringify({...res,history:history.slice(-600)}));
  console.log(`dipindai ${res.scanned}, gagal ${res.fail}, sinyal baru ${fresh.length}`);
  if(res.scanned&&res.fail>res.scanned/2)throw Error('Sumber data bermasalah');
}
if(process.argv[2]==='test')await tg('Tes Pre-Pump Hunter: Telegram tersambung.');
await run();
if(process.argv[2]==='loop')setInterval(()=>run().catch(e=>console.log(e.message)),3e5);
