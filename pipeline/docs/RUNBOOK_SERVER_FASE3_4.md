# Runbook Server — Menuntaskan Fase 3 & Menyiapkan Fase 4

*Data/ML + DevOps · 1 Des 2026 · server lokal produksi (`hero-server`, akun `hero` ber-sudo)*

Runbook ini mengaktifkan di produksi semua yang sudah di-merge untuk Fase 3. Ada empat hal:

- kemiripan makna (#67)
- ambang hasil simulasi (#28)
- status keberlakuan dari graf relasi (#53, PR #248)
- profil PoV (Fase 4)

Selain itu runbook ini juga menyiapkan dua lembar validasi: sampling DPEA (M3) dan pilot user (M4).

**Mengapa perlu langkah manual:** deploy otomatis (`hero-watch-deploy.timer`) hanya menyalin
**kode**. Ia tidak memasang extra `semantic` (fastembed), tidak menyalin `config/*.yaml`, dan tidak
memperbarui skrip di `/opt/hero/ci/`. Per 1 Des, `/ml/health` masih menjawab
`harmonisasi_semantik: {"aktif": false, "alasan": "fastembed tidak terpasang"}`.

Konvensi penulisan perintah di bawah:

```bash
# di laptop
ssh hero-server
# di server, sebagai user login (ber-sudo):
H="sudo -u hero -H /opt/hero/.venv/bin/hero"     # jalankan hero sebagai user layanan
cd /opt/hero
```

---

## 0. Prasyarat — merge dulu

1. Merge **PR #248** (status keberlakuan) dan **PR bukti M3 / validasi PoV** di GitHub.
2. Tunggu CI membangun image backend. Watch-deploy memeriksa setiap 5 menit.
3. Pastikan deploy sudah masuk:

```bash
sudo journalctl -u hero-watch-deploy -n 40 --no-pager | grep -E "backend|pipeline"
#   harapan: "pipeline: deploy selesai" dan backend menyebut digest baru
cat /opt/hero/.deploy/pipeline-terakhir          # waktu deploy pipeline terakhir
sudo -u hero /opt/hero/.venv/bin/hero bridge relasi --help | head -3   # perintah baru sudah ada?
```

Kalau `bridge relasi` belum dikenal, deploy pipeline belum jalan. Paksa dengan
`sudo /opt/hero/ci/watch-deploy.sh pipeline`.

## 1. Perbarui skrip deploy di `/opt/hero/ci`

Skrip baru memasang extra `semantic,pg`, sehingga fastembed tidak hilang lagi saat
`pyproject.toml` berubah.

```bash
sudo git -C /opt/hero/src fetch -q origin main
sudo git -C /opt/hero/src show FETCH_HEAD:deploy/vps/deploy-pipeline.sh > /tmp/deploy-pipeline.sh
sudo install -m 755 -o root -g root /tmp/deploy-pipeline.sh /opt/hero/ci/deploy-pipeline.sh
grep -n PIP_EXTRAS /opt/hero/ci/deploy-pipeline.sh      # harapan: api,vector,semantic,pg
```

## 2. Pasang fastembed (kemiripan makna, #67)

```bash
cd /opt/hero
sudo -u hero -H /opt/hero/.venv/bin/pip install -q -e "/opt/hero[api,vector,semantic,pg]"
sudo -u hero /opt/hero/.venv/bin/python -c "import fastembed; print('fastembed', fastembed.__version__)"
```

## 3. Salin konfigurasi terbaru (ambang #28, PoV Fase 4)

Cadangkan dulu dan lihat selisihnya. Kalau ada baris yang sengaja diubah di server, catat sebelum
menimpanya.

```bash
cd /opt/hero
TGL=$(date +%Y%m%d)
for f in harmonisasi.yaml pov.yaml; do
  [ -f config/$f ] && sudo cp -p config/$f config/$f.bak-$TGL
  sudo git -C /opt/hero/src show FETCH_HEAD:pipeline/config/$f > /tmp/$f
  echo "== $f"; diff -u config/$f /tmp/$f | head -40
done
# setelah diff diperiksa:
for f in harmonisasi.yaml pov.yaml; do
  sudo install -m 644 -o hero -g hero /tmp/$f config/$f
done
grep -A3 "^tampil_hibrida" config/harmonisasi.yaml     # harapan: terarah 0.70/0.60, seluruh_kb 0.85/0.70
```

## 4. Unduh model & embed seluruh pasal (sekali, ±5–20 menit)

Model berukuran 0,22 GB dan berjalan lokal. Tidak ada teks yang dikirim ke luar server.
Jalankan di `tmux` supaya tidak putus bila SSH terputus:

```bash
tmux new -s semantik
cd /opt/hero && $H harmonisasi siapkan-semantik --unduh
#   harapan di akhir: jumlah pasal ter-embed (~30 rb) dan lokasi cache harmonisasi_semantik.db
# Ctrl-b d untuk keluar dari tmux; kembali dengan: tmux attach -t semantik
```

## 5. Restart layanan analisa & verifikasi

`MlState` menyimpan konfigurasi di cache, jadi restart wajib.

```bash
sudo systemctl restart hero-ml
sleep 5
curl -s http://172.19.0.1:8100/health | python3 -c \
 "import json,sys; d=json.load(sys.stdin); print(d['status'], d['harmonisasi_semantik'], d['vektor'])"
#   harapan: siap {'aktif': True, ...}
# dari luar (laptop):
curl -s -A curl/8 https://api.mirzafathir.com/api/v1/ml/health | python3 -m json.tool | grep -A3 semantik
```

## 6. Status keberlakuan: kirim graf relasi ke backend (PR #248)

Jalankan uji kering dulu, baru kirim:

```bash
cd /opt/hero
$H bridge relasi --kering
#   harapan (katalog lokal 1 Des): ±1.018 relasi · ±1.415 status node
$H bridge relasi --tanpa-bangun-graf
#   harapan: Backend: {"inserted": ±1018, ..., "documents_status_changed": ratusan}
```

Lalu verifikasi dari laptop:

```bash
curl -s -A curl/8 https://api.mirzafathir.com/api/v1/dashboard/summary \
 | python3 -c "import json,sys; print(json.load(sys.stdin)['kb']['by_status_keberlakuan'])"
#   sebelum: berlaku 1285 · diubah 2 · dicabut 27 · tidak_diketahui 227
#   simulasi sesudah: dicabut ±277 · diubah ±122 · berlaku ±954 · tidak_diketahui ±170
```

Cek satu contoh: SEOJK 45/2017 (dokumen 1371) harus berstatus **dicabut** oleh SEOJK 8/2022.

```bash
curl -s -A curl/8 https://api.mirzafathir.com/api/v1/documents/1371/versi | python3 -m json.tool | head -30
```

**Agar tetap segar:** `hero bridge sekali` (dijalankan `hero-bridge-sinkron.timer`) kini mengirim
relasi setelah setiap sinkron. Periksa apakah timer itu aktif:

```bash
systemctl list-timers 'hero-*' --no-pager
```

Timer ini pernah dihentikan pada 10 Nov karena antre-ulang ikut memproses draft. Kalau
masih nonaktif dan Anda belum ingin menyalakannya, cukup jalankan `$H bridge relasi` setelah
menambah dokumen.

## 7. Dokumen `gagal` (168) dan `perlu_koreksi` (279)

Lihat dulu alasannya. Perintah ini tidak mengubah apa pun:

```bash
sudo docker exec hero_db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "
SELECT a.detail->>'"'"'reason_code'"'"' AS alasan, count(DISTINCT d.id)
FROM documents d JOIN audit_logs a ON a.target_resource = '"'"'document:'"'"' || d.id
WHERE d.is_active AND d.processing_status = '"'"'gagal'"'"' AND a.action = '"'"'EXTRACTION_FAILED'"'"'
GROUP BY 1 ORDER BY 2 DESC;"'
```

Langkah lanjut tergantung alasannya:

- **`ocr_gagal` / `ekstraksi_gagal` / batas waktu:** antre ulang setelah kode terbaru terpasang.
  Daftar ID-nya diambil dari SQL yang sama, dengan `SELECT d.id` per baris.

  ```bash
  IDS=$(sudo docker exec hero_db sh -c 'psql -At -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c \
    "SELECT id FROM documents WHERE is_active AND processing_status='"'"'gagal'"'"' ORDER BY id"')
  ARGS=$(for i in $IDS; do printf -- "-d %s " $i; done)
  $H bridge ulang-ekstraksi $ARGS            # tanpa --yakin = hanya rencana
  $H bridge ulang-ekstraksi $ARGS --yakin    # jalankan
  sudo systemctl start hero-bridge-ekstraksi # bila worker tidak sedang menyala
  ```

- **PDF rusak atau tidak ada:** unduh ulang dari sumber. Ini bukan masalah pipeline.

## 8. Lembar sampling DPEA — validasi manual M3

```bash
# draft yang sudah punya hasil harmonisasi tersimpan
sudo docker exec hero_db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "
SELECT d.id, left(d.title, 70) FROM documents d
WHERE d.document_role = '"'"'draft_kajian'"'"' AND d.is_active
  AND EXISTS (SELECT 1 FROM analysis_results r WHERE r.document_id = d.id AND r.kind = '"'"'harmonisasi'"'"')
ORDER BY d.id DESC;"'
```

Bila kurang dari 5 draft, jalankan Harmonisasi dari layar HERO untuk draft lainnya dulu.
Kemudian buat lembarnya. Ganti ID di bawah dengan 5–10 ID dari daftar tadi:

```bash
sudo docker exec hero_backend python scripts/buat_lembar_sampling.py \
  --document-id 2028 --document-id 2027 --document-id 2026 --document-id 2025 --document-id 2024 \
  --per-dokumen 3 --seed 42 --keluaran /tmp/lembar_sampling_m3.xlsx \
  --base-url https://api.mirzafathir.com
sudo docker cp hero_backend:/tmp/lembar_sampling_m3.xlsx /opt/hero/data/export/
# ke laptop:  scp hero-server:/opt/hero/data/export/lembar_sampling_m3.xlsx .
```

Sebelum mengirim, buka lembarnya dan klik satu tautan PDF. Tautan dibentuk dari `--base-url` +
path PDF tersimpan. Kalau hasilnya 404 (mis. `/api/v1` dobel atau hilang), sesuaikan `--base-url`
lalu ulangi.

Lembar ini memuat kutipan draft non-publik, jadi kirim hanya lewat kanal yang disetujui DPEA.
Kriteria lulus yang diusulkan: ≥ 70% temuan dinilai *Sesuai*.

Setelah DPEA mengembalikan lembar yang sudah diisi, hitung hasilnya. Ini bisa dijalankan di laptop
maupun di server, karena tidak butuh basis data:

```bash
hero harmonisasi nilai-sampling lembar_sampling_m3_terisi.xlsx --md HASIL_VALIDASI_M3.md
#   % "Jenis temuan sesuai" (kriteria utama ≥ 70%), % bunyi pasal sesuai, rincian per jenis & per draf,
#   catatan validator. Kolom dibaca dari nama header; jawaban kosong/ragu tidak dihitung.
```

Tempel angka dan status LULUS/BELUM ke issue #74. Catatan validator yang menyebut kontradiksi
terlewat menjadi contoh konflik nyata (set uji kedua).

## 9. Lembar validasi pilot user PoV — persiapan M4 (13 Des)

M4 mensyaratkan "template tervalidasi pilot user". Lembar ini **buta**: pilot menilai tiap pasal
(berdampak? wajib ditanggapi?) tanpa melihat label sistem. Isinya semua pasal yang ditandai sistem
ditambah sampel acak pasal yang tidak ditandai, sehingga presisi dan recall bisa dihitung.

```bash
cd /opt/hero
# doc_id katalog untuk dokumen backend N adalah be-N. Pilih ≥ 3 draft, utamakan yang bertopik TI
# (mis. 2028 "Penyelenggaraan TI oleh BPR/BPRS").
$H tanggapan lembar be-2028 be-XXXX be-YYYY -o data/export/validasi_pov
#   "dokumen be-N tidak ada di katalog" → $H bridge sinkron -d N --tanpa-graf, lalu ulangi
```

Setelah pilot user mengisi dan mengembalikan berkasnya:

```bash
$H tanggapan nilai data/export/validasi_pov/*.xlsx --md data/export/validasi_pov/HASIL.md
#   presisi & perkiraan recall "pasal berdampak", presisi/recall "wajib ditanggapi",
#   topik yang paling sering salah → bahan penyetelan config/pov.yaml
```

## 10. Rollback

| Langkah | Cara membatalkan |
|---|---|
| 3 config | `sudo cp -p config/harmonisasi.yaml.bak-<TGL> config/harmonisasi.yaml` (juga pov.yaml), lalu `sudo systemctl restart hero-ml` |
| 4–5 makna | di `config/harmonisasi.yaml` set `semantik.metode: mati`, lalu restart hero-ml. Harmonisasi kembali leksikal murni |
| 6 relasi | tidak perlu dibatalkan. Bila ada status salah, perbaiki manual di layar (status_source `manual` selalu menang) dan laporkan kuncinya ke Data/ML |

## Daftar periksa

- [ ] 0 PR #248 + PR M3/PoV ter-deploy
- [ ] 1 skrip `/opt/hero/ci/deploy-pipeline.sh` diperbarui
- [ ] 2 fastembed terpasang
- [ ] 3 `harmonisasi.yaml` & `pov.yaml` tersalin (cadangan ada)
- [ ] 4 model makna + cache embed siap
- [ ] 5 `/ml/health` → `harmonisasi_semantik.aktif: true`
- [ ] 6 relasi terkirim; dicabut ±277 di dashboard
- [ ] 7 alasan dokumen gagal tercatat; yang bisa diulang sudah diantre
- [ ] 8 lembar sampling M3 dikirim ke DPEA
- [ ] 9 lembar validasi PoV dikirim ke pilot user (begitu #29 ditunjuk)
