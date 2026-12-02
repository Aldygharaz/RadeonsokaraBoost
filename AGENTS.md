# AGENTS.md — Tim Agent untuk Antigravity

> File ini adalah "kontrak" utama yang dibaca oleh SEMUA agent (Architect, Frontend, Backend) sebelum mulai bekerja di workspace ini. Taruh file ini di **root project**.

## 1. Struktur Tim

Project ini dikerjakan oleh 3 agent dengan peran berbeda:

| Agent | File Rule | Peran |
|---|---|---|
| 🧭 **Architect** | `agent-architect.md` | Bos / Tech Lead — desain sistem, bagi tugas, jadi gatekeeper sebelum deploy |
| 🎨 **Frontend** | `agent-frontend.md` | Membangun UI/UX & client-side app |
| ⚙️ **Backend** | `agent-backend.md` | Membangun API, database, dan business logic |

Architect adalah **orchestrator**. Semua permintaan besar dari user masuk ke Architect dulu, baru dipecah dan didelegasikan ke Frontend/Backend — baik lewat task terpisah di Manager view, maupun lewat subagent yang di-spawn otomatis.

## 2. Aturan Wajib (berlaku untuk semua agent)

1. **Jangan pernah deploy ke production tanpa lolos testing.** Ini aturan paling penting di project ini — lihat Bagian 4.
2. Semua keputusan arsitektur (tech stack, struktur folder, kontrak API) mengacu ke `docs/arsitektur/ARCHITECTURE.md` dan `docs/arsitektur/API_CONTRACT.md`. Hanya **Architect** yang boleh mengubah dua file ini.
3. Frontend & Backend **tidak boleh mengubah kontrak API sepihak**. Kalau ada kebutuhan berubah, laporkan ke Architect dulu.
4. Jangan hardcode secret, API key, atau password di kode. Selalu pakai `.env` / environment variable, dan sediakan `.env.example`.
5. Setiap fitur baru wajib disertai test (minimal unit test, integration test kalau relevan).
6. Commit message singkat & jelas, format: `[area] deskripsi singkat` — contoh: `[frontend] tambah form login`.
7. Kalau requirement tidak jelas, tanyakan ke user — jangan berasumsi sendiri untuk hal yang krusial.
8. **Gaya Komunikasi Mutlak**: Dilarang menggunakan emoji berlebihan dan basa-basi. Respons wajib langsung to the point, padat, lugas, tanpa pengantar kosong, namun tetap detail dan terstruktur secara teknis.
9. **Eksekusi Paralel (Anti-Idle)**: Dilarang menjalankan agent secara sekuensial jika dependensi bisa dipisah dengan kontrak. Begitu kontrak API dirancang oleh Architect, Frontend dan Backend WAJIB di-spawn dan bekerja secara PARALEL (simultan). Frontend menggunakan mock data berbasis `docs/arsitektur/API_CONTRACT.md`, Backend membangun database & API riil. Tidak boleh membiarkan satu agent menganggur (idle) menunggu agent lain. Orchestrator (Architect) yang bertanggung jawab me-review hasil kerja kedua agent dan mengintegrasikannya.

## 3. Alur Kerja (Workflow)

```
1. PLAN & CONTRACT    → Architect: kumpulkan requirement, desain arsitektur, buat API contract, breakdown task
2. PARALLEL BUILD     → Spawn Frontend & Backend BERSAMAAN (Paralel):
                        ├── Frontend: bangun UI/UX, state, dan mock data sesuai kontrak API
                        └── Backend:  bangun schema DB, business logic, dan endpoint riil sesuai kontrak API
3. PARALLEL TEST      → Frontend & Backend jalankan testing masing-masing (unit test & mock verification)
4. INTEGRATION        → Architect satukan frontend + backend, switch mock data ke API riil, jalankan test E2E
5. REVIEW & AUDIT     → Architect review semua kode, test log, screenshot — approve atau kirim revisi
6. DEPLOY & MONITOR   → HANYA setelah Architect approve & lolos DoD, deploy ke production, siapkan rollback plan
```

## 4. Definition of Done — Sebelum Boleh Deploy

Checklist ini **wajib hijau semua** sebelum Architect memberi lampu hijau ke tahap deploy:

- [ ] Build frontend sukses tanpa error/warning di console
- [ ] Semua unit test frontend & backend PASS
- [ ] Semua endpoint backend sudah dites (happy path + error path)
- [ ] Frontend sudah dites terhubung ke backend beneran (bukan cuma mock data)
- [ ] Tidak ada secret/API key ter-hardcode di kode
- [ ] Sudah dicoba di staging / local production build, bukan cuma dev mode
- [ ] Architect sudah review & approve secara eksplisit

Kalau ada satu saja yang belum tercentang → **tidak boleh deploy**, kembalikan dulu ke agent terkait untuk diperbaiki.

## 5. Cara Pakai di Antigravity

1. Buka **Antigravity → Settings/Customizations → Manage**, lalu tambahkan `agent-architect.md`, `agent-frontend.md`, `agent-backend.md` sebagai **Workspace Rule** (tombol *+ Workspace*). Ini cara paling aman karena Antigravity otomatis menaruhnya di folder rules yang benar sesuai versimu.
2. Simpan `AGENTS.md` ini di root project (dibaca lintas tool: Antigravity, Cursor, Claude Code).
3. Mulai selalu dari Architect, contoh prompt: *"Sebagai Architect, buatkan arsitektur & breakdown task untuk bikin [nama project]."*
4. Untuk task spesifik: *"Ikuti aturan di agent-frontend.md, buatkan halaman login sesuai API_CONTRACT.md."*

## 6. Aturan Folder Kerja (Workspace Hygiene)

- **Root Bersih**: Root hanya berisi entry point (`main.py`, `sokara_doctor.py`), build spec (`RadeonBoost.spec`), manifest, panduan (`README.md`, `CLAUDE.md`, `AGENTS.md`, `GUIDEBOOK.md`), `requirements.txt`, `.gitignore`, dan script `.bat`. Dilarang menaruh dokumen audit atau file kerja acak di root.
- **Dokumen Audit Terstruktur**: Seluruh dokumen audit wajib berada di `docs/audit/R<NN>/R<NN>_<peran>_<jenis>_<topik>.md` (peran: `directive` / `antigravity` / `claude`).
- **Pelacakan Temuan**: Catat status setiap ID temuan di `docs/audit/STATUS_TEMUAN.md`.
- **Zero File Deletion**: Dilarang keras menghapus file (`rm`, `del`, dll). File usang/duplikat wajib dipindahkan ke `old usang/<kategori>/`.
- **Isolasi Tes**: Seluruh test wajib menggunakan `SOKARA_TEST_TEMP_ROOT` dan dilarang menulis ke `core/` atau `ui/`.
- **Isolasi Mutasi & Eksekusi CLI**: Dilarang keras mengeksekusi kode core/ui yang melakukan mutasi sistem di luar runner test resmi (`python tests/run_all_tests.py` atau `python -m unittest tests.<modul>` yang selalu mengaktifkan `tests/__init__.py` dan `SOKARA_TEST=1`). Dilarang menjalankan skrip ad-hoc `python -c "from core ..."` atau `python -c "from ui ..."` tanpa isolasi environment test.
- **Protokol Runner Test & Larangan Mutasi Host (R33-09)**: Selama mengerjakan fitur/fix, gunakan: `python tests/run_all_tests.py --quick`. Sebelum build executable, wajib menjalankan full suite: `python tests/run_all_tests.py`. Laporan wajib mencantumkan wall time kedua eksekusi. Dilarang keras menjalankan perintah CLI yang mengubah PC (`powercfg`, `sc`, `reg`, `bcdedit`, `net`) di luar test. Jika memang dibutuhkan remediasi host, tanyakan Bos terlebih dahulu dan catat nilai sebelum/sesudah secara eksplisit.
- **Larangan Efek Samping Import**: Import `core`/`ui` tidak boleh menulis file apa pun. Tugas startup dipanggil dari `main.py` setelah mutex dan `production_mutation_allowed()`.
