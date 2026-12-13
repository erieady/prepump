# Pre-Pump Hunter v2

## Skema
GitHub Actions (memindai tiap ±15 menit) -> Telegram + docs/data.json -> PWA di HP.
HP membuka aplikasi: harga diperbarui tiap 10 detik, pindai langsung tiap 5 menit.

## A. Laptop (sekali saja)
1. Pasang Node.js LTS dan Git.
2. Ekstrak zip, buka terminal di folder pph.
3. `node tools/symbols.js`
4. `node tools/backtest.js`
5. Buat repo PUBLIC kosong di github.com, lalu:
   git init -b main
   git add -A
   git commit -m awal
   git remote add origin https://github.com/NAMA/REPO.git
   git push -u origin main
6. Repo > Settings > Pages > Deploy from a branch > main, folder /docs.

## B. Telegram
1. Chat @BotFather, /newbot, simpan token.
2. Kirim "halo" ke bot Anda.
3. Buka https://api.telegram.org/bot<TOKEN>/getUpdates, salin angka chat.id.
4. Repo > Settings > Secrets and variables > Actions: TG_TOKEN, TG_CHAT, MODAL (USDT, opsional).
5. Tab Actions > scan > Run workflow, centang "Kirim pesan tes".
Jangan menulis token di file mana pun. Tidak perlu API key Tokocrypto.

## C. HP
Buka https://NAMA.github.io/REPO/ di Chrome > menu > Instal aplikasi. Isi modal USDT.
Alarm datang dari Telegram. Posisi yang dicatat hanya tersimpan di HP dan hanya dipantau saat aplikasi terbuka,
jadi SELALU pasang order stop-limit di Tokocrypto setelah membeli.

## Perhitungan
- Skor = poin / 65 x 100: kekuatan vs BTC 20, volume 4 jam 14, beli agresif 6, higher low 10, rentang menyempit 5, dekat puncak 3 hari 10.
- Filter: volume 24j >= 300 ribu USDT, perubahan -5% s.d. +8%, spread <= 0,3%.
- Radar A: akumulasi awal. Radar B: menjelang breakout (puncak <= 3%, volume >= 1,5x). Sinyal jika skor >= 70 (>= 80 saat BTC lemah).
- "Pump" = target (min 8% atau 1,5x stop) tersentuh sebelum stop, dalam 48 jam.
- Stop = 2,5 x ATR 1 jam, dibatasi 4-8%.
- Ukuran = modal x 0,5% / (stop + biaya 0,9%), maks 33% modal; separuh risiko saat BTC lemah.
  Contoh: modal 1000, stop 6% -> 5 / 0,069 = 72 USDT.
- Maks 3 posisi, batas rugi harian 1,5%.

## Lulus uji sebelum uang penuh
Minimal 100 sinyal, rata-rata R positif, PF > 1,3, DD < 8%, lebih baik dari Pembanding.
Urutan: backtest -> paper trade 2-4 minggu -> modal 10-20% selama 1 bulan -> penuh.
Radar yang gagal jangan dipakai.

## Belum otomatis
Katalis, unlock, on-chain (cek manual saat "Catat beli").
