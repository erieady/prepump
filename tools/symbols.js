import fs from 'fs';
const j=await(await fetch('https://www.tokocrypto.com/open/v1/common/symbols')).json();
const s=(j.data?.list||[]).filter(x=>x.quoteAsset==='USDT').map(x=>x.symbol.replace('_',''));
if(!s.length)throw Error('Daftar kosong, format API mungkin berubah');
fs.writeFileSync('docs/symbols.json',JSON.stringify(s));console.log(s.length+' pair USDT disimpan');
