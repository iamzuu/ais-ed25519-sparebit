# ais-ed25519-sparebit

Autentikasi identitas kapal AIS dengan tanda tangan Ed25519 yang dipotong dan disisipkan ke 2 spare bit
pesan AIS Type 1/2/3. Tidak menambah slot TDMA, dan receiver lama membaca spare bit sebagai 00.

Yang ditandatangani adalah MMSI + epoch_id (identitas kapal per epoch), bukan posisi.
Potongan tanda tangan dikumpulkan dari banyak pesan berturut-turut lalu disusun ulang di receiver.

## Eksperimen (`main_experiment.py`)

1. performa sign/verify Ed25519 (200 ulangan)
2. jumlah pesan yang dibutuhkan untuk mengumpulkan tanda tangan (accumulation window)
3. simulasi spare bit dengan packet loss 0%, 5%, 10%, 20%
4. waktu kumpul berdasarkan laju update AIS sungguhan dari data
5. trade-off panjang tanda tangan terpotong vs keamanan

## Menjalankan

Butuh data AIS dalam CSV (dipakai satu hari data, sekitar 700 MB, tidak ikut di repo).
Kolom dideteksi otomatis (`mmsi`, `lat`/`latitude`, `lon`/`longitude`, `sog`, `cog`, `BaseDateTime`, dll).

```
pip install -r requirements.txt
python main_experiment.py <folder_data_ais>
python visualize_results.py        # results/dashboard.html
```

Hasil CSV disimpan di `results/`.

## Keterbatasan

- Tanda tangan Ed25519 yang dipotong tidak bisa diverifikasi dengan `verify()` biasa. Eksperimen 3 hanya
  mengecek apakah byte hasil rekonstruksi sama dengan byte yang dikirim. Keamanan tanda tangan terpotong
  dihitung kasar sebagai trade-off di eksperimen 5.
- Default dipotong jadi 16 byte, yang dengan 2 bit per pesan berarti 64 pesan per tanda tangan.
  Ini lama untuk kapal dengan laju update rendah.
- Simulasi di PC, belum dijalankan di perangkat AIS.
