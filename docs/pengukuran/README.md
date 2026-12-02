# Standar Integritas & Aturan Folder `docs/pengukuran/`

Folder ini dikhususkan secara eksklusif untuk menyimpan hasil pengukuran riil dari mesin pengujian fisik pengguna (Host Machine: AMD Ryzen 7 3700X + AMD Radeon RX 6700 XT).

## Aturan Mutlak Integritas Bukti
1. Seluruh berkas di dalam folder ini (selain `README.md` dan matriks perencanaan) WAJIB merupakan hasil tangkapan riil perangkat keras host.
2. AI / Agent (Antigravity) DILARANG KERAS mengarang, menyimulasikan, atau membuat berkas referensi sintetis di dalam folder ini.
3. Setiap berkas bukti pengukuran (misalnya `.cfg`, `.csv`, `.log`, `.txt`, `.md`) WAJIB memiliki metadata header wajib:
   - `Diambil oleh:` (identitas penguji, misal: Bos / User)
   - `Tanggal:` (tanggal pengambilan sampel di mesin host)
   - `Versi software:` (versi Windows / driver AMD / RTSS / CapFrameX / PresentMon)
   - `Cara ambil:` (langkah/metode yang dijalankan saat pengambilan data)
4. Status `VERIFIED-MACHINE` pada `STATUS_TEMUAN.md` hanya boleh diberikan apabila berkas bukti yang memenuhi standar di atas telah tersimpan di folder ini.

## Prosedur Capture RTSS untuk Bos (5 Menit)
1. Buka antarmuka RTSS (RivaTuner Statistics Server).
2. Klik tombol `Add` (+), pilih salah satu executable game (misal game Anti-Cheat seperti `VALORANT-Win64-Shipping.exe`).
3. Set `Application detection level` ke `None`.
4. Buka berkas profil yang dihasilkan RTSS di `C:\Program Files (x86)\RivaTuner Statistics Server\Profiles\<exe>.cfg`.
5. Salin isinya dan simpan di folder ini dengan nama `rtss_profile_capture_<tanggal>.cfg`, sertakan 4 baris header wajib di bagian paling atas.
